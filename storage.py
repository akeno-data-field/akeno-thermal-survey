"""Durable local storage. Immutable capture records with preset/session snapshots."""
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile

from thermal import Clock, LIMITS, PALETTE_ID, make_png

SLOTS = {'AM':'早朝・日射前','DAY':'日中・日射中','DUSK':'夕方・日射終了付近','NIGHT':'夜間','OTHER':'その他'}
PRESET_ID = re.compile(r'[A-Za-z0-9_-]{1,32}\Z')
HEX_ID = re.compile(r'[a-f0-9]{32}\Z')


def json_bytes(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2).encode('utf-8') + b'\n'


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def fsync_dir(path):
    # Linux/Pi: make directory entries durable too. Windows demo: best effort.
    if os.name == 'posix':
        fd = os.open(str(path), os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic_bytes(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.tmp-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        fsync_dir(path.parent)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_json(path, obj):
    atomic_bytes(path, json_bytes(obj))


def text(body, key, maxlen=200, required=False):
    v = body.get(key, '')
    if not isinstance(v, str) or len(v) > maxlen:
        raise ValueError('Invalid ' + key)
    v = v.strip()
    if required and not v:
        raise ValueError('Required: ' + key)
    return v


def valid_id(v, pattern=HEX_ID):
    if not isinstance(v, str) or not pattern.fullmatch(v):
        raise ValueError('Invalid ID')
    return v


def date_string(value):
    try:
        return dt.date.fromisoformat(value).isoformat()
    except (ValueError, TypeError):
        raise ValueError('Invalid date (YYYY-MM-DD)')


def number(v, lo, hi, name):
    if type(v) not in (int,float) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError('Invalid ' + name)
    return float(v)


def boolean(v, name):
    if type(v) is not bool:
        raise ValueError('Invalid ' + name)
    return v


class Storage:
    def __init__(self, root, defaults_path, mode):
        self.root, self.mode = Path(root), mode
        self.root.mkdir(parents=True, exist_ok=True)
        marker = self.root/'dataset.json'
        if marker.exists():
            if read_json(marker).get('mode') != mode:
                raise ValueError('Dataset mode mismatch; use different data directory')
        else:
            # Do not accidentally adopt an existing unrelated directory.
            if any(p.name != '.writer.lock' for p in self.root.iterdir()):
                raise ValueError('Data directory is not empty and has no dataset marker')
            atomic_json(marker, {'schema_version': 1, 'mode': mode})
        self.captures = self.root/'captures'
        self.captures.mkdir(exist_ok=True)
        self.presets_path = self.root/'presets.json'
        self.sessions_path = self.root/'sessions.json'
        self.lock = threading.RLock()
        if not self.presets_path.exists():
            defaults = read_json(defaults_path)
            for p in defaults:
                p.update({'revision':1, 'archived':False})
            atomic_json(self.presets_path, defaults)
        if not self.sessions_path.exists():
            atomic_json(self.sessions_path, [])

    def presets(self):
        with self.lock:
            return read_json(self.presets_path)

    def sessions(self):
        with self.lock:
            return read_json(self.sessions_path)

    def put_preset(self, body):
        ident = valid_id(body.get('id'), PRESET_ID)
        p = {'id': ident, 'name': text(body,'name',100,True),
             'area':text(body,'area'), 'target':text(body,'target'),
             'position':text(body,'position'), 'direction':text(body,'direction'),
             'distance_m': None if body.get('distance_m') is None else number(body['distance_m'],0.01,100,'distance_m'),
             'archived':boolean(body.get('archived',False),'archived')}
        with self.lock:
            records = self.presets()
            prior = next((v for v in records if v['id']==ident), None)
            expected = body.get('expected_revision',0)
            if type(expected) is not int or expected != (prior['revision'] if prior else 0):
                raise ValueError('Preset changed or ID already used; reload before editing')
            p['revision'] = expected+1
            if prior:
                records[records.index(prior)] = p
            else:
                records.append(p)
            atomic_json(self.presets_path, records)
        return p

    def create_session(self, body, clock):
        anchor = clock.snapshot()
        if not anchor:
            raise ValueError('Sync browser clock first')
        slot = body.get('time_slot')
        if slot not in SLOTS:
            raise ValueError('Invalid time slot')
        s = {'id':uuid.uuid4().hex, 'name':text(body,'name',100),
             'survey_date':date_string(body.get('survey_date')),
             'time_slot':{'id':slot, 'name':SLOTS[slot]},
             'heating':text(body,'heating'), 'fan':text(body,'fan'),
             'conditions':text(body,'conditions',500),
             'created_at':Clock.stamp(anchor,time.monotonic()),
             'clock_source':anchor['source']}
        if not s['name']:
            s['name'] = s['survey_date'] + ' ' + SLOTS[slot]
        with self.lock:
            records = self.sessions()
            records.append(s)
            atomic_json(self.sessions_path, records)
        return s

    def capture(self, body, reader, clock):
        ident = valid_id(body.get('request_id'))
        fingerprint = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        with self.lock:
            destination = self.captures/ident
            if destination.exists():
                record = read_json(destination/'record.json')
                if record['request_sha256'] != fingerprint:
                    raise ValueError('Capture request ID reused with different options')
                return self.summary(record)
            anchor = clock.snapshot()
            if not anchor:
                raise ValueError('Sync browser clock first')
            f = reader.get(text(body,'frame_id',100,True))
            if f['sensor']['source'] != self.mode:
                raise ValueError('Sensor mode mismatch')
            pid = valid_id(body.get('preset_id'),PRESET_ID)
            sid = valid_id(body.get('session_id'))
            p = next((v for v in self.presets() if v['id']==pid and not v['archived']),None)
            s = next((v for v in self.sessions() if v['id']==sid),None)
            if not p or not s:
                raise ValueError('Select an active preset and session')
            if body.get('preset_revision') != p['revision']:
                raise ValueError('Preset changed; reload and reselect')
            low = number(body.get('low_c'), -40, 300, 'low_c')
            high = number(body.get('high_c'), -40, 300, 'high_c')
            if high-low < 1:
                raise ValueError('Display range must be at least 1 C')
            flip_x = boolean(body.get('flip_x',False),'flip_x')
            flip_y = boolean(body.get('flip_y',False),'flip_y')
            d = body.get('distance_m')
            distance = None if d is None else number(d,0.01,100,'distance_m')
            record = {'schema_version':1, 'capture_id':ident, 'request_sha256':fingerprint,
                      'mode':self.mode, 'frame_id':f['frame_id'],
                      'captured_at':Clock.stamp(anchor,f['sample_ended_monotonic_s']),
                      'sample_started_at':Clock.stamp(anchor,f['sample_started_monotonic_s']),
                      'recorded_at':Clock.stamp(anchor,time.monotonic()),
                      'clock':anchor, 'session':s, 'preset':p,
                      'capture_conditions':{'distance_m_manual':distance, 'memo':text(body,'memo',1000)},
                      'display':{'low_c':low, 'high_c':high, 'flip_x':flip_x, 'flip_y':flip_y,
                                 'palette':PALETTE_ID, 'interpolation':'nearest'},
                      'sensor':f['sensor'], 'sample_duration_s':f['sample_ended_monotonic_s']-f['sample_started_monotonic_s'],
                      'sample_started_monotonic_s':f['sample_started_monotonic_s'],
                      'sample_ended_monotonic_s':f['sample_ended_monotonic_s'],
                      'pixel_order':'row-major, sensor-native (x 0..31, y 0..23)',
                      'validity_policy':{'finite':True, 'min_c':LIMITS[0], 'max_c':LIMITS[1],
                                         'non_finite_encoding':'null', 'interpolated':False},
                      'stats':f['stats'], 'temperature_c':f['temperature_c'], 'valid_mask':f['valid_mask']}
            stage = Path(tempfile.mkdtemp(prefix='.capture-', dir=str(self.captures)))
            try:
                atomic_json(stage/'record.json',record)
                atomic_bytes(stage/'thermal.png',make_png(f['temperature_c'],f['valid_mask'],low,high,flip_x,flip_y))
                os.replace(stage,destination)
                fsync_dir(self.captures)
            finally:
                if stage.exists():
                    shutil.rmtree(stage)
            return self.summary(record)

    def summary(self,r):
        return {k:r[k] for k in ('capture_id','mode','captured_at','recorded_at','frame_id','session','preset','capture_conditions','display','stats')}

    def capture_dirs(self):
        return [p for p in self.captures.iterdir() if HEX_ID.fullmatch(p.name) and p.is_dir() and (p/'record.json').is_file() and (p/'thermal.png').is_file()]

    def history(self, session_id=None, limit=100):
        if session_id:
            valid_id(session_id)
        with self.lock:
            records = []
            for p in self.capture_dirs():
                r = read_json(p/'record.json')
                if not session_id or r['session']['id']==session_id:
                    records.append(self.summary(r))
        records.sort(key=lambda r:(dt.datetime.fromisoformat(r['captured_at']),r['capture_id']),reverse=True)
        return {'total':len(records),'items':records[:limit]}

    def capture_file(self, ident, name):
        valid_id(ident)
        if name not in ('record.json','thermal.png'):
            raise ValueError('Invalid file')
        return self.captures/ident/name

    def export(self, session_id=None):
        if session_id:
            valid_id(session_id)
        # Immutable records; copy the list under lock, then stream zip to a temp file on disk.
        with self.lock:
            paths = list(self.capture_dirs())
            presets, sessions = self.presets(), self.sessions()
        tmp = tempfile.TemporaryFile(mode='w+b', dir=str(self.root))
        try:
            with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
                z.writestr('dataset.json',json_bytes({'schema_version':1,'mode':self.mode,'session_filter':session_id}))
                z.writestr('presets.json',json_bytes(presets))
                z.writestr('sessions.json',json_bytes([s for s in sessions if not session_id or s['id']==session_id]))
                for p in paths:
                    r = read_json(p/'record.json')
                    if session_id and r['session']['id'] != session_id:
                        continue
                    for name in ('record.json','thermal.png'):
                        z.write(p/name,'captures/'+p.name+'/'+name)
            tmp.seek(0)
            return tmp
        except Exception:
            tmp.close()
            raise
