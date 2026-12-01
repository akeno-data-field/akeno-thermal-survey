import base64
import csv
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request,urlopen
import uuid
import zipfile
import zlib

from app import Survey,Server,ROOT
from storage import Storage
from thermal import Clock,normalize,make_png,PALETTE,INVALID
from scripts.export_csv import export


def png_pixels(png):
    assert png[:8]==b'\x89PNG\r\n\x1a\n'
    off=8; compressed=b''; size=None
    while off<len(png):
        length=struct.unpack('>I',png[off:off+4])[0];kind=png[off+4:off+8];data=png[off+8:off+8+length]
        crc=struct.unpack('>I',png[off+8+length:off+12+length])[0]
        assert crc==zlib.crc32(kind+data)&0xffffffff
        if kind==b'IHDR':size=struct.unpack('>II',data[:8])
        if kind==b'IDAT':compressed+=data
        off+=12+length
    w,h=size;lines=zlib.decompress(compressed)
    return w,h,lines


class CoreTests(unittest.TestCase):
    def test_invalid_pixels(self):
        vals=[20.0]*768;vals[0]=-273.1;vals[1]=float('nan');vals[2]=301;vals[3]=-41
        raw,mask,stats=normalize(vals)
        self.assertEqual(raw[0],-273.1);self.assertIsNone(raw[1]);self.assertEqual(mask[:4],[False]*4)
        self.assertEqual(stats['invalid_pixels'],4);self.assertEqual(stats['min_c'],20);self.assertEqual(stats['center_c'],20)
        self.assertEqual(len(raw),768)
    def test_png_palette_and_flip(self):
        raw,mask,_=normalize([-273.1]+[30.0]*767)
        w,h,lines=png_pixels(make_png(raw,mask,10,30,scale=1))
        self.assertEqual((w,h),(32,24));self.assertEqual(tuple(lines[1:4]),INVALID);self.assertEqual(tuple(lines[4:7]),PALETTE[-1])
        _,_,flip=png_pixels(make_png(raw,mask,10,30,flip_x=True,scale=1))
        self.assertEqual(tuple(flip[1:4]),PALETTE[-1]);self.assertEqual(tuple(flip[94:97]),INVALID)
    def test_clock(self):
        c=Clock();self.assertFalse(c.status()['synced']);self.assertIsNone(c.stamp(None,time.monotonic()))
        c.sync(1795564800000,540,'Asia/Tokyo');a=c.snapshot();t=dt.datetime.fromisoformat(c.stamp(a,a['monotonic_s']))
        self.assertEqual(t.utcoffset(),dt.timedelta(hours=9));self.assertAlmostEqual(t.timestamp(),1795564800,places=3)
        with self.assertRaises(ValueError):c.sync(float('nan'),540,'Asia/Tokyo')
    def test_dataset_separation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'dataset';Storage(root,ROOT/'presets.default.json','demo')
            with self.assertRaises(ValueError):Storage(root,ROOT/'presets.default.json','hardware')


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name)/'dataset'
        cls.s=Survey(cls.root,'demo',{'username':'survey','password':'test-password-123456'})
        cls.server=Server(('127.0.0.1',0),cls.s);cls.port=cls.server.server_address[1]
        cls.s.reader.start();cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.port}'
        cls.auth='Basic '+base64.b64encode(b'survey:test-password-123456').decode()
        deadline=time.monotonic()+4
        while not cls.s.reader.live()['frame'] and time.monotonic()<deadline:time.sleep(.1)
    @classmethod
    def tearDownClass(cls):
        cls.s.reader.stop.set();cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.s.reader.thread.join(timeout=3);cls.temp.cleanup()
    def req(self,path,body=None,auth=True,client=True,origin=None):
        headers={}
        if auth:headers['Authorization']=self.auth
        data=None
        if body is not None:
            headers['Content-Type']='application/json'
            if client:headers['X-Survey-Client']='1'
            if origin:headers['Origin']=origin
            data=json.dumps(body).encode()
        try:
            with urlopen(Request(self.base+path,data=data,headers=headers),timeout=10) as r:
                return r.status,r.headers,r.read()
        except HTTPError as e:
            return e.code,e.headers,e.read()
    def get(self,path):
        code,_,b=self.req(path);self.assertEqual(code,200,b);return json.loads(b)
    def post(self,path,body,expected=200,**kw):
        code,_,b=self.req(path,body,**kw);self.assertEqual(code,expected,b);return json.loads(b)
    def test_01_auth_csrf_and_static(self):
        c,h,_=self.req('/api/live',auth=False);self.assertEqual(c,401);self.assertIn('Basic',h['WWW-Authenticate'])
        self.assertEqual(self.req('/api/clock',{},client=False)[0],403)
        self.assertEqual(self.req('/api/clock',{},origin='http://example.com')[0],403)
        c,h,b=self.req('/');self.assertEqual(c,200);self.assertIn(b'Thermal Survey',b);self.assertIn("script-src 'self'",h['Content-Security-Policy'])
        self.assertEqual(self.req('/credentials.json')[0],404)
        self.assertEqual(self.req('/api/captures/../../credentials.json')[0],404)
    def test_02_clock_required(self):
        self.assertFalse(self.get('/api/status')['clock']['synced'])
        self.post('/api/sessions',{'survey_date':'2026-11-25','time_slot':'DAY'},400)
        result=self.post('/api/clock',{'epoch_ms':1795564800000,'utc_offset_min':540,'timezone':'Asia/Tokyo'})
        self.assertTrue(result['synced']);self.assertEqual(result['anchor']['source'],'browser_unverified')
    def test_03_capture_and_immutability(self):
        presets=self.get('/api/presets');p=next(v for v in presets if v['id']=='U01')
        s=self.post('/api/sessions',{'survey_date':'2026-11-25','time_slot':'DAY','name':'床下比較','heating':'停止','fan':'強','conditions':'晴れ'},201)
        s2=self.post('/api/sessions',{'survey_date':'2026-11-25','time_slot':'NIGHT'},201)
        frame=self.get('/api/live')['frame'];self.assertEqual(len(frame['temperature_c']),768);self.assertFalse(frame['valid_mask'][0])
        ident=uuid.uuid4().hex;body={'request_id':ident,'frame_id':frame['frame_id'],'preset_id':'U01','preset_revision':p['revision'],'session_id':s['id'],'low_c':10,'high_c':30,'flip_x':True,'flip_y':False,'distance_m':1.25,'memo':'入口から撮影'}
        r=self.post('/api/captures',body,201);self.assertEqual(r['frame_id'],frame['frame_id'])
        same=self.post('/api/captures',body,201);self.assertEqual(same,r)
        self.post('/api/captures',dict(body,memo='different'),400)
        self.post('/api/captures',dict(body,request_id=uuid.uuid4().hex,frame_id='missing'),400)
        self.post('/api/captures',dict(body,request_id=uuid.uuid4().hex,high_c=5),400)
        record=json.loads(self.req(f'/api/captures/{ident}/record.json')[2]);self.assertEqual(record['temperature_c'],frame['temperature_c']);self.assertEqual(record['valid_mask'],frame['valid_mask']);self.assertEqual(record['preset'],p)
        self.assertEqual(record['session'],s);self.assertTrue(record['captured_at'].endswith('+09:00'));self.assertEqual(record['capture_conditions']['distance_m_manual'],1.25)
        c,h,b=self.req(f'/api/captures/{ident}/thermal.png');self.assertEqual(c,200);self.assertEqual(h['Content-Type'],'image/png');self.assertEqual(png_pixels(b)[:2],(320,240));self.assertEqual(b,make_png(frame['temperature_c'],frame['valid_mask'],10,30,True,False))
        # Edit the preset after capture; revision and historical record must remain intact.
        updated=self.post('/api/presets',dict(p,name='更新後',position='1m奥',expected_revision=p['revision']));self.assertEqual(updated['revision'],p['revision']+1)
        self.post('/api/presets',dict(p,name='衝突',expected_revision=p['revision']),400)
        self.post('/api/captures',dict(body,request_id=uuid.uuid4().hex),400)
        hist=self.get('/api/captures?session_id='+s['id']);self.assertEqual(hist['total'],1);self.assertEqual(hist['items'][0]['preset']['name'],p['name'])
        self.assertEqual(self.get('/api/captures?session_id='+s2['id'])['total'],0)
        c,h,zdata=self.req('/api/export.zip?session_id='+s['id']);self.assertEqual(c,200)
        with zipfile.ZipFile(io.BytesIO(zdata)) as z:
            self.assertEqual(z.testzip(),None);self.assertIn(f'captures/{ident}/record.json',z.namelist());self.assertEqual(len(json.loads(z.read('sessions.json'))),1)
            self.assertEqual(json.loads(z.read(f'captures/{ident}/record.json')),record)
        export_path=Path(self.temp.name)/'export.zip';export_path.write_bytes(zdata);output=Path(self.temp.name)/'csv';self.assertEqual(export(export_path,output),1)
        with (output/'pixels.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f));self.assertEqual(len(rows),768);self.assertEqual(rows[0]['valid'],'0');self.assertEqual(rows[0]['temperature_c_raw'],'-273.1')
        with (output/'captures.csv').open(encoding='utf-8-sig') as f:self.assertEqual(list(csv.DictReader(f))[0]['preset_id'],'U01')
    def test_04_shutdown_disabled_and_status(self):
        self.assertFalse(self.get('/api/status')['allow_shutdown']);self.post('/api/shutdown',{'confirm':'POWEROFF'},403)

if __name__=='__main__':unittest.main(verbosity=2)
