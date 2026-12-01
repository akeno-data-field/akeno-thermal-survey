#!/usr/bin/env python3
"""Akeno Thermal Survey: private, offline LAN/AP web application."""
import argparse
import base64
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
from pathlib import Path
import re
import secrets
import signal
import threading
import shutil
import subprocess
import time
from urllib.parse import urlsplit, parse_qs

from storage import Storage, SLOTS, atomic_json, read_json
from thermal import Clock, DemoSensor, MLXSensor, Reader, PALETTE, INVALID, PALETTE_ID

ROOT = Path(__file__).resolve().parent
LOG = logging.getLogger('akeno')
from runtime_info import VERSION
WIFI_HELPER = '/usr/local/sbin/akeno-thermal-wifi'
WIFI_ACTIONS = {'status','to-ap','to-home','confirm'}

def wifi_action(action):
    if action not in WIFI_ACTIONS:
        raise ValueError('Invalid Wi-Fi action')
    try:
        result = subprocess.run(['/usr/bin/sudo','-n',WIFI_HELPER,action],capture_output=True,text=True,timeout=12,check=True)
        return json.loads(result.stdout)
    except subprocess.CalledProcessError as exc:
        raise ValueError('Wi-Fi: '+exc.stderr.strip()[:400]) from exc
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError('Wi-Fi helper unavailable or timed out') from exc

MAX_BODY = 64*1024


def credentials(path, reset=False):
    path = Path(path)
    if reset or not path.exists():
        atomic_json(path, {'username':'survey', 'password':secrets.token_urlsafe(18)})
    if os.name == 'posix':
        path.chmod(0o600)
    c = read_json(path)
    if c.get('username') != 'survey' or not isinstance(c.get('password'),str) or len(c['password']) < 12 or not c['password'].isascii():
        raise ValueError('Invalid credentials file; run --reset-password')
    return c


def health(root):
    info = {'uptime_s':None,'cpu_temp_c':None,'throttled_hex':None,'undervoltage_now':None,
            'undervoltage_since_boot':None,'storage_free_bytes':shutil.disk_usage(root).free}
    try:
        info['uptime_s'] = float(Path('/proc/uptime').read_text().split()[0])
    except (OSError,ValueError,IndexError):
        pass
    try:
        info['cpu_temp_c'] = int(Path('/sys/class/thermal/thermal_zone0/temp').read_text())/1000
    except (OSError,ValueError):
        pass
    try:
        p = subprocess.run(['vcgencmd','get_throttled'],capture_output=True,text=True,timeout=2,check=True)
        value = int(p.stdout.strip().split('=')[1],16)
        info.update({'throttled_hex':hex(value),'undervoltage_now':bool(value & 1),
                     'undervoltage_since_boot':bool(value & (1<<16))})
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):
        pass
    return info


class Survey:
    def __init__(self, root, mode, creds, refresh=2, i2c=400000, allow_shutdown=False, sensor_config=None):
        self.storage = Storage(root, ROOT/'presets.default.json', mode)
        self.clock = Clock()
        self.mode = mode
        self.credentials = creds
        self.allow_shutdown = allow_shutdown and mode == 'hardware'
        self.shutdown_pending = threading.Event()
        self.reader = Reader(DemoSensor if mode=='demo' else lambda:MLXSensor(refresh,i2c,sensor_config),mode)

    def status(self):
        l = self.reader.live()
        return {'version':VERSION,'mode':self.mode,'clock':self.clock.status(),
                'sensor':{k:v for k,v in l.items() if k!='frame'},
                'health':health(self.storage.root),'allow_shutdown':self.allow_shutdown}


class Handler(BaseHTTPRequestHandler):
    server_version = 'AkenoThermal/'+VERSION
    sys_version = ''
    protocol_version = 'HTTP/1.0'

    @property
    def survey(self):
        return self.server.survey

    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def log_message(self, fmt, *args):
        # Keep frequent polling out of SD-card/systemd logs. Never log credentials.
        pass

    def send_headers(self, status, content_type, length, extra=None):
        self.send_response(status)
        self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(length))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for key,val in (extra or {}).items():
            self.send_header(key,val)
        self.end_headers()

    def reply(self,obj,status=200,extra=None):
        payload = json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
        self.send_headers(status,'application/json; charset=utf-8',len(payload),extra)
        self.wfile.write(payload)

    def authorized(self):
        if self.survey.credentials is None:
            return True
        expected = (self.survey.credentials['username']+':'+self.survey.credentials['password']).encode('ascii')
        try:
            value = self.headers.get('Authorization','')
            scheme,b64 = value.split(' ',1)
            provided = base64.b64decode(b64,validate=True) if scheme.lower()=='basic' else b''
        except (ValueError,TypeError):
            provided = b''
        if hmac.compare_digest(expected,provided):
            return True
        self.reply({'error':'Login required'},401,{'WWW-Authenticate':'Basic realm="Akeno Thermal Survey", charset="UTF-8"'})
        return False

    def body(self):
        # Custom header + same-origin check; no CORS; blocks simple cross-site form POSTs.
        if self.headers.get('X-Survey-Client')!='1':
            raise PermissionError('Missing client header')
        origin = self.headers.get('Origin')
        if origin and (urlsplit(origin).scheme!='http' or urlsplit(origin).netloc!=self.headers.get('Host')):
            raise PermissionError('Cross-origin request denied')
        if self.headers.get_content_type()!='application/json':
            raise ValueError('Expected application/json')
        try:
            length = int(self.headers.get('Content-Length','0'))
        except ValueError:
            raise ValueError('Invalid Content-Length')
        if not 0 < length <= MAX_BODY:
            raise ValueError('Request body empty or too large')
        def invalid_constant(v):
            raise ValueError('Non-finite JSON number')
        obj = json.loads(self.rfile.read(length).decode('utf-8'),parse_constant=invalid_constant)
        if not isinstance(obj,dict):
            raise ValueError('Expected a JSON object')
        return obj

    def send_path(self,path,kind,download=None):
        with path.open('rb') as f:
            extra = {'Content-Disposition':'attachment; filename="'+download+'"'} if download else None
            self.send_headers(200,kind,path.stat().st_size,extra)
            shutil.copyfileobj(f,self.wfile)

    def do_GET(self):
        self.dispatch('GET')

    def do_POST(self):
        self.dispatch('POST')

    def dispatch(self,method):
        try:
            if not self.authorized():
                return
            parsed = urlsplit(self.path)
            if parsed.scheme or parsed.netloc:
                raise ValueError('Invalid request path')
            path,query = parsed.path,parse_qs(parsed.query)
            if method=='GET':
                self.route_get(path,query)
            else:
                self.route_post(path,self.body())
        except (BrokenPipeError,ConnectionResetError,TimeoutError):
            pass
        except PermissionError as exc:
            self.reply({'error':str(exc)},403)
        except FileNotFoundError:
            self.reply({'error':'Not found'},404)
        except (ValueError,TypeError,UnicodeError,OverflowError) as exc:
            self.reply({'error':str(exc)},400)
        except Exception:
            LOG.exception('Request failed')
            try:
                self.reply({'error':'Internal error; inspect server logs'},500)
            except (OSError,ConnectionError):
                pass

    def route_get(self,path,query):
        s = self.survey
        static = {'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','application/javascript; charset=utf-8'),
                  '/style.css':('style.css','text/css; charset=utf-8')}
        if path in static:
            file,kind = static[path]
            self.send_path(ROOT/'static'/file,kind)
        elif path=='/api/config':
            self.reply({'version':VERSION,'mode':s.mode,'time_slots':SLOTS,'palette':PALETTE,'invalid_color':INVALID,'palette_id':PALETTE_ID})
        elif path=='/api/live':
            self.reply(s.reader.live())
        elif path=='/api/status':
            self.reply(s.status())
        elif path=='/api/wifi':
            if s.mode!='hardware' or not Path(WIFI_HELPER).is_file():
                self.reply({'enabled':False,'message':'Wi-Fi control is not installed (hardware only)'})
            else:
                self.reply(wifi_action('status'))
        elif path=='/api/presets':
            self.reply(s.storage.presets())
        elif path=='/api/sessions':
            self.reply(s.storage.sessions())
        elif path=='/api/captures':
            sid = query.get('session_id',[None])[0]
            self.reply(s.storage.history(sid))
        elif path=='/api/export.zip':
            sid = query.get('session_id',[None])[0]
            with s.storage.export(sid) as f:
                f.seek(0,os.SEEK_END)
                size=f.tell()
                f.seek(0)
                self.send_headers(200,'application/zip',size,{'Content-Disposition':'attachment; filename="akeno-thermal-'+s.mode+'.zip"'})
                shutil.copyfileobj(f,self.wfile)
        else:
            m = re.fullmatch(r'/api/captures/([a-f0-9]{32})/(record\.json|thermal\.png)',path)
            if m:
                ident,name=m.groups()
                self.send_path(s.storage.capture_file(ident,name),'image/png' if name.endswith('.png') else 'application/json; charset=utf-8',
                               ident+'.json' if name.endswith('.json') else None)
            else:
                self.reply({'error':'Not found'},404)

    def route_post(self,path,body):
        s=self.survey
        if path=='/api/clock':
            if not s.clock.snapshot() or body.get('force') is True:
                self.reply(s.clock.sync(body.get('epoch_ms'),body.get('utc_offset_min'),body.get('timezone','')))
            else:
                self.reply(s.clock.status())
        elif path=='/api/presets':
            self.reply(s.storage.put_preset(body))
        elif path=='/api/sessions':
            self.reply(s.storage.create_session(body,s.clock),201)
        elif path=='/api/captures':
            with s.storage.lock:
                if s.shutdown_pending.is_set():
                    raise ValueError('Shutdown in progress')
                self.reply(s.storage.capture(body,s.reader,s.clock),201)
        elif path=='/api/wifi':
            if s.mode!='hardware' or not Path(WIFI_HELPER).is_file():
                raise PermissionError('Wi-Fi control is not installed (hardware only)')
            action=body.get('action')
            if not isinstance(action,str) or action not in WIFI_ACTIONS-{'status'} or body.get('confirm')!='WIFI':
                raise ValueError('Invalid or unconfirmed Wi-Fi action')
            self.reply(wifi_action(action))
        elif path=='/api/shutdown':
            if not s.allow_shutdown or body.get('confirm')!='POWEROFF':
                raise PermissionError('Shutdown is not enabled or not confirmed')
            # Fixed command only. Never run user-provided shell arguments.
            with s.storage.lock:
                if s.shutdown_pending.is_set():
                    raise ValueError('Shutdown already requested')
                s.shutdown_pending.set()
                try:
                    p=subprocess.run(['sudo','-n','/usr/bin/systemctl','poweroff'],capture_output=True,text=True,timeout=10)
                except (OSError,subprocess.SubprocessError) as exc:
                    s.shutdown_pending.clear()
                    raise ValueError('Shutdown command failed: '+str(exc))
                if p.returncode:
                    s.shutdown_pending.clear()
                    raise ValueError('Shutdown permission or systemctl failure: '+p.stderr.strip()[:200])
            self.reply({'ok':True,'message':'Shutdown requested; wait until the device has halted before disconnecting power.'})
        else:
            self.reply({'error':'Not found'},404)


class Server(ThreadingHTTPServer):
    daemon_threads = False
    allow_reuse_address = True
    def __init__(self,address,survey):
        self.survey=survey
        super().__init__(address,Handler)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--demo',action='store_true',help='Synthetic frames, separate dataset; no hardware fallback')
    p.add_argument('--host',default='127.0.0.1',help='Use 0.0.0.0 for trusted LAN or hotspot')
    p.add_argument('--port',type=int,default=8080)
    p.add_argument('--refresh',type=float,choices=[0.5,1,2,4],default=1)
    p.add_argument('--i2c-hz',type=int,choices=[100000,400000,800000],default=400000)
    p.add_argument('--sensor-config',type=Path,default=ROOT/'sensor.json')
    p.add_argument('--data-dir',type=Path)
    p.add_argument('--credentials',type=Path,default=ROOT/'credentials.json')
    p.add_argument('--show-login',action='store_true')
    p.add_argument('--reset-password',action='store_true')
    p.add_argument('--allow-shutdown',action='store_true')
    p.add_argument('--require-auth',action='store_true')
    args=p.parse_args()
    c=credentials(args.credentials,args.reset_password) if (args.require_auth or args.show_login or args.reset_password) else None
    if args.show_login or args.reset_password:
        print('Username:',c['username'],'\nPassword:',c['password'])
        return
    mode='demo' if args.demo else 'hardware'
    root=(args.data_dir or ROOT/('data-demo' if args.demo else 'data')).resolve()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    root.mkdir(parents=True,exist_ok=True)
    # Linux/Pi: one writer per dataset, preventing concurrent process corruption.
    lock_file=(root/'.writer.lock').open('a')
    if os.name=='posix':
        import fcntl
        try:
            fcntl.flock(lock_file,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Another survey server is already using this dataset')
    survey=Survey(root,mode,c,args.refresh,args.i2c_hz,args.allow_shutdown,args.sensor_config)
    server=Server((args.host,args.port),survey)
    def terminate(signum, frame):
        survey.reader.stop.set()
        threading.Thread(target=server.shutdown,daemon=True).start()
    signal.signal(signal.SIGTERM,terminate)
    survey.reader.start()
    LOG.info('Mode=%s data=%s listening at http://%s:%d (private network only)',mode,root,args.host,args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        survey.reader.stop.set()
        server.server_close()
        lock_file.close()

if __name__=='__main__':
    main()
