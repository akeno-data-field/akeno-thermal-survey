#!/usr/bin/python3 -I
"""Root-owned Wi-Fi helper. Only configured profiles and four public verbs."""
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import socket
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager

CONFIG = Path('/etc/akeno-thermal-wifi.json')
RUNTIME = Path('/run/akeno-thermal-wifi')
HELPER = '/usr/local/sbin/akeno-thermal-wifi'
NM = '/usr/bin/nmcli'
BUS = '/usr/bin/busctl'
RUN = '/usr/bin/systemd-run'
SERVICE = 'org.freedesktop.NetworkManager'
OBJECT = '/org/freedesktop/NetworkManager'
IFACE = 'wlan0'
TIMEOUT = 180
ENV = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}
PENDING = {'switching', 'confirm'}


def command(*args, timeout=5):
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=ENV)
    if p.returncode:
        raise RuntimeError(f'{Path(args[0]).name}: {p.stderr.strip()[:300] or p.returncode}')
    return p.stdout.strip()


def nm(*args, timeout=5):
    return command(NM, *args, timeout=timeout)


def dbus(*args):
    return command(BUS, '--system', 'call', SERVICE, OBJECT, SERVICE, *args)


def read(path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return default


def write(path, obj):
    temp = path.with_suffix('.tmp')
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(temp, path)


def config():
    c = read(CONFIG)
    if not c:
        raise RuntimeError('Wi-Fi control is not configured')
    for key in ('home', 'ap'):
        if str(uuid.UUID(c[key]['uuid'])) != c[key]['uuid']:
            raise RuntimeError('Invalid profile UUID')
    if c['home']['uuid'] == c['ap']['uuid']:
        raise RuntimeError('Profiles must be different')
    ipaddress.IPv4Address(c['ap']['ip'])
    return c


def active(c):
    for line in nm('-t', '-f', 'UUID,DEVICE', 'connection', 'show', '--active').splitlines():
        for key in ('home', 'ap'):
            if line == c[key]['uuid'] + ':' + IFACE:
                return key
    return 'other'


def ip():
    text = nm('-g', 'IP4.ADDRESS', 'device', 'show', IFACE)
    for line in text.splitlines():
        try:
            return str(ipaddress.IPv4Interface(line).ip)
        except ValueError:
            continue
    return None


def checkpoint_path(value):
    if not re.fullmatch(r'/org/freedesktop/NetworkManager/Checkpoint/[0-9]+', value):
        raise RuntimeError('Invalid checkpoint path')
    return value


def create_checkpoint():
    words = shlex.split(dbus('GetDeviceByIpIface', 's', IFACE))
    if len(words) != 2 or words[0] != 'o' or not re.fullmatch(r'/org/freedesktop/NetworkManager/Devices/[0-9]+', words[1]):
        raise RuntimeError('Cannot resolve wlan0')
    out = shlex.split(dbus('CheckpointCreate', 'aouu', '1', words[1], str(TIMEOUT), '0'))
    if len(out) != 2 or out[0] != 'o':
        raise RuntimeError('Invalid checkpoint response')
    return checkpoint_path(out[1])


def checkpoints():
    words = shlex.split(command(BUS, '--system', 'get-property', SERVICE, OBJECT, SERVICE, 'Checkpoints'))
    if len(words) < 2 or words[0] != 'ao' or int(words[1]) != len(words)-2:
        raise RuntimeError('Invalid checkpoint list')
    return set(words[2:])


def rollback(s, reason):
    path = checkpoint_path(s['checkpoint'])
    if path in checkpoints():
        dbus('CheckpointRollback', 'o', path)
    s['phase'] = 'rollback_requested'
    s['message'] = reason
    write(RUNTIME/'state.json', s)


def current_state():
    s = read(RUNTIME/'state.json', {})
    if s.get('phase') in PENDING and checkpoint_path(s['checkpoint']) not in checkpoints():
        s['phase'] = 'expired'
        s['message'] = 'Confirmation window ended; check current network.'
        write(RUNTIME/'state.json', s)
    return s


@contextmanager
def locked():
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    with (RUNTIME/'lock').open('a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def status(c, s=None):
    s = current_state() if s is None else s
    mode = active(c)
    address = ip()
    home_ip = s.get('home_ip')
    if mode == 'home' and address:
        home_ip = address
    host = socket.gethostname().split('.')[0]
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,62}', host):
        host = None
    return {'enabled': True, 'mode': mode, 'ip': address, 'home_ssid':c['home']['ssid'],
            'ap_ssid':c['ap']['ssid'], 'ap_ip':c['ap']['ip'], 'home_ip':home_ip,
            'home_host':host+'.local' if host else None, 'open_ap':c['ap']['open'],
            'phase':s.get('phase','idle'), 'target':s.get('target'), 'previous':s.get('previous'),
            'remaining_s':max(0,int(s.get('deadline',0)-time.monotonic())) if s.get('phase') in PENDING else 0,
            'message':s.get('message',''), 'can_confirm':s.get('phase')=='confirm' and mode==s.get('target')}


def begin(c, target):
    s = current_state()
    if s.get('phase') in PENDING:
        raise RuntimeError('A switch is already pending')
    previous = active(c)
    if previous not in ('home','ap'):
        raise RuntimeError('wlan0 is not on either configured profile; use local console')
    if previous == target:
        raise RuntimeError('Already on requested network')
    home_ip = ip() if previous == 'home' else s.get('home_ip')
    checkpoint = create_checkpoint()  # rollback timer belongs to NetworkManager
    s = {'phase':'switching','target':target,'previous':previous,'checkpoint':checkpoint,
         'token':secrets.token_hex(8),'deadline':time.monotonic()+TIMEOUT,'home_ip':home_ip}
    write(RUNTIME/'state.json',s)
    try:
        command(RUN, '--quiet', '--collect', '--unit=akeno-wifi-'+s['token'],
                '--on-active=4s', '--timer-property=AccuracySec=1s', HELPER, 'worker', s['token'])
    except Exception:
        rollback(s, 'Failed to schedule network switch')
        raise
    return status(c,s)


def worker(c, token):
    # Do not hold the lock while nmcli waits for activation: status must remain responsive.
    with locked():
        s = current_state()
        if s.get('token') != token or s.get('phase') != 'switching':
            return
        target = s['target']
    try:
        nm('--wait','35','connection','up','uuid',c[target]['uuid'],'ifname',IFACE,timeout=40)
        if active(c) != target or not ip():
            raise RuntimeError('Requested Wi-Fi profile did not become active with IPv4')
    except Exception:
        with locked():
            s = current_state()
            if s.get('token') == token and s.get('phase') == 'switching':
                rollback(s,'Activation failed; rollback requested')
        raise
    with locked():
        s = current_state()
        if s.get('token') == token and s.get('phase') == 'switching':
            s['phase'] = 'confirm'
            if target == 'home':
                s['home_ip'] = ip()
            write(RUNTIME/'state.json',s)


def confirm(c):
    s = current_state()
    if s.get('phase') != 'confirm' or active(c) != s['target'] or not ip():
        raise RuntimeError('Target Wi-Fi is not ready for confirmation')
    dbus('CheckpointDestroy', 'o', checkpoint_path(s['checkpoint']))
    s['phase'] = 'confirmed'
    s['message'] = 'Switch confirmed'
    write(RUNTIME/'state.json',s)
    return status(c,s)


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Root helper must be run via sudo')
    args = sys.argv[1:]
    c = config()
    if len(args)==2 and args[0]=='worker' and re.fullmatch(r'[a-f0-9]{16}',args[1]):
        worker(c,args[1]); return
    if len(args)!=1 or args[0] not in ('status','to-ap','to-home','confirm'):
        raise RuntimeError('Unsupported action')
    with locked():
        action=args[0]
        result = status(c) if action=='status' else confirm(c) if action=='confirm' else begin(c,action[3:])
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':
    try:
        main()
    except Exception as e:
        print(str(e),file=sys.stderr)
        sys.exit(1)
