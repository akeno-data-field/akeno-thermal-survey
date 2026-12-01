#!/usr/bin/env python3
import argparse
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from thermal import MLXSensor, FrameGate, normalize

p=argparse.ArgumentParser()
p.add_argument('--refresh',type=float,choices=[0.5,1,2,4],default=1)
p.add_argument('--i2c-hz',type=int,choices=[100000,400000,800000],default=400000)
p.add_argument('--sensor-config',type=Path,default=Path(__file__).resolve().parents[1]/'sensor.json')
p.add_argument('--frames',type=int,default=3)
a=p.parse_args()
if not 1 <= a.frames <= 30: p.error('frames must be 1..30')
s=MLXSensor(a.refresh,a.i2c_hz,a.sensor_config)
gate=FrameGate()
try:
    print('Sensor:',s.info,flush=True)
    accepted=0
    for attempt in range(a.frames+20):
        t=time.monotonic()
        raw,mask,stats=normalize(s.read())
        verdict=gate.evaluate(stats)
        print(f'Attempt {attempt+1}: {verdict} {time.monotonic()-t:.2f}s {stats}',flush=True)
        if verdict=='accept':
            accepted+=1
            if accepted==a.frames: break
    if accepted!=a.frames: raise RuntimeError('Not enough accepted frames')
    print(f'PASS: {accepted} accepted frames',flush=True)
finally:
    s.close()
