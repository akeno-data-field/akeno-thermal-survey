#!/usr/bin/env python3
"""Convert an exported ZIP's capture records into analysis-ready UTF-8 CSVs."""
import argparse
import csv
import json
from pathlib import Path
import re
import zipfile


def records(source):
    if source.is_dir():
        for p in sorted((source/'captures').glob('*/record.json')):
            yield json.loads(p.read_text(encoding='utf-8'))
    else:
        with zipfile.ZipFile(source) as z:
            for name in sorted(z.namelist()):
                if re.fullmatch(r'captures/[a-f0-9]{32}/record\.json',name):
                    yield json.loads(z.read(name).decode('utf-8'))


def export(source, output):
    output.mkdir(parents=True,exist_ok=True)
    metadata=['capture_id','mode','captured_at','session_id','survey_date','time_slot','heating','fan','conditions','preset_id','preset_revision','preset_name','area','target','position','direction','distance_m_manual','memo','min_c','max_c','mean_c','center_c','valid_pixels','invalid_pixels','low_c','high_c','flip_x','flip_y','frame_id']
    count=0
    with (output/'captures.csv').open('w',encoding='utf-8-sig',newline='') as cf, (output/'pixels.csv').open('w',encoding='utf-8-sig',newline='') as pf:
        cw=csv.DictWriter(cf,fieldnames=metadata);cw.writeheader()
        pw=csv.writer(pf);pw.writerow(['capture_id','mode','x','y','temperature_c_raw','valid'])
        for r in records(source):
            if r['schema_version']!=1 or len(r['temperature_c'])!=768 or len(r['valid_mask'])!=768:
                raise ValueError('Unsupported record: '+r.get('capture_id','?'))
            s,p=r['session'],r['preset']; st=r['stats']; d=r['display']; c=r['capture_conditions']
            row={k:r[k] for k in ('capture_id','mode','captured_at','frame_id')}
            row.update({'session_id':s['id'],'survey_date':s['survey_date'],'time_slot':s['time_slot']['id'],'heating':s['heating'],'fan':s['fan'],'conditions':s['conditions'],'preset_id':p['id'],'preset_revision':p['revision'],'preset_name':p['name']})
            row.update({k:p[k] for k in ('area','target','position','direction')});row.update(c);row.update({k:st[k] for k in ('min_c','max_c','mean_c','center_c','valid_pixels','invalid_pixels')});row.update({k:d[k] for k in ('low_c','high_c','flip_x','flip_y')})
            cw.writerow(row)
            for i,(t,ok) in enumerate(zip(r['temperature_c'],r['valid_mask'])):
                pw.writerow([r['capture_id'],r['mode'],i%32,i//32,t,int(ok)])
            count+=1
    return count

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    print('Exported',export(a.source,a.output),'captures to',a.output)
