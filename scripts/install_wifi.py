#!/usr/bin/env python3
"""Optional NetworkManager Wi-Fi helper setup; no application update or network switch."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import tempfile
import uuid

HERE=Path(__file__).resolve().parents[1]
HELPER='/usr/local/sbin/akeno-thermal-wifi'
CONFIG='/etc/akeno-thermal-wifi.json'
SUDOERS='/etc/sudoers.d/akeno-thermal-wifi'


def run(*args, capture=False):
    return subprocess.run(args,check=True,text=True,stdout=subprocess.PIPE if capture else None,
                          env={**os.environ,'LC_ALL':'C'}).stdout


def nm_field(profile, field):
    return run('/usr/bin/nmcli','-e','no','-g',field,'connection','show',profile,capture=True).rstrip('\n')


def profile_info(profile, expected):
    ident=str(uuid.UUID(nm_field(profile,'connection.uuid')))
    kind=nm_field(ident,'connection.type')
    if kind not in ('802-11-wireless','wifi'):
        raise ValueError(f'{profile}: not Wi-Fi')
    iface=nm_field(ident,'connection.interface-name')
    if iface not in ('','--','wlan0'):
        raise ValueError(f'{profile}: not configured for wlan0')
    mode=nm_field(ident,'802-11-wireless.mode')
    if mode!=expected and not(expected=='infrastructure' and mode in ('','--')):
        raise ValueError(f'{profile}: expected {expected}, got {mode}')
    ssid=nm_field(ident,'802-11-wireless.ssid')
    if not ssid or ssid=='--':
        raise ValueError('Missing SSID')
    result={'uuid':ident,'ssid':ssid}
    if expected=='ap':
        if nm_field(ident,'ipv4.method')!='shared':
            raise ValueError('AP must use ipv4.method shared')
        ips=nm_field(ident,'ipv4.addresses').split(',')
        if len(ips)!=1:
            raise ValueError('AP must have exactly one explicit IPv4 address')
        result['ip']=str(ipaddress.IPv4Interface(ips[0]).ip)
        result['open']=nm_field(ident,'802-11-wireless-security.key-mgmt') in ('','--','none')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--home',required=True,help='Existing working home Wi-Fi profile UUID or name')
    p.add_argument('--ap',required=True,help='Existing tested AP profile UUID or name')
    p.add_argument('--allow-open-ap',action='store_true',help='Explicitly accept open AP for private tests only')
    a=p.parse_args()
    if os.geteuid()==0: raise SystemExit('Run as your normal Pi service user, not sudo.')
    user=pwd.getpwuid(os.getuid()).pw_name
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]*',user): raise SystemExit('Unsupported user name')
    for cmd in ('/usr/bin/nmcli','/usr/bin/busctl','/usr/bin/systemd-run','/usr/bin/sudo','/usr/sbin/visudo'):
        if not Path(cmd).is_file(): raise SystemExit(f'Missing {cmd}')
    c={'home':profile_info(a.home,'infrastructure'),'ap':profile_info(a.ap,'ap')}
    if c['home']['uuid']==c['ap']['uuid']: raise SystemExit('Profiles must differ')
    if c['ap']['open'] and not a.allow_open_ap:
        raise SystemExit('AP has no WPA password. For controlled private tests only, explicitly use --allow-open-ap.')
    # Verify that NetworkManager exposes the checkpoint interface before installing.
    out=run('/usr/bin/sudo','/usr/bin/busctl','--system','introspect','org.freedesktop.NetworkManager','/org/freedesktop/NetworkManager','org.freedesktop.NetworkManager',capture=True)
    if not all(word in out for word in ('CheckpointCreate','CheckpointDestroy','CheckpointRollback','Checkpoints','GetDeviceByIpIface')):
        raise SystemExit('NetworkManager checkpoint API unavailable; no changes made.')
    # Never touch data, NetworkManager profiles, credentials, or service flags.
    if any(Path(f).exists() for f in (HELPER, CONFIG, SUDOERS)):
        raise SystemExit('Wi-Fi helper or config already exists; preserve it. No changes made.')
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp); cfg=tmp/'config.json'; cfg.write_text(json.dumps(c,ensure_ascii=False)+'\n')
        rule=tmp/'sudoers'; rule.write_text(user+' ALL=(root) NOPASSWD: '+', '.join(HELPER+' '+verb for verb in ('status','to-ap','to-home','confirm'))+'\n')
        run('/usr/bin/sudo','/usr/sbin/visudo','-cf',str(rule))
        # Install the isolated executable as root, not a privileged import of project code.
        run('/usr/bin/sudo','/usr/bin/install','-o','root','-g','root','-m','0755',str(HERE/'wifi_control.py'),HELPER)
        run('/usr/bin/sudo','/usr/bin/install','-o','root','-g','root','-m','0600',str(cfg),CONFIG)
        run('/usr/bin/sudo','/usr/bin/install','-o','root','-g','root','-m','0440',str(rule),SUDOERS)
        run('/usr/bin/sudo','/usr/sbin/visudo','-c')
    # Status must work as the normal user without a password before updating the web app.
    run('/usr/bin/sudo','-n',HELPER,'status')
    print('Installed optional Wi-Fi helper. No network switch performed.')


if __name__=='__main__': main()
