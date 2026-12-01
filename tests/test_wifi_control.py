import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wifi_control as w

HOME='11111111-1111-4111-8111-111111111111'
AP='22222222-2222-4222-8222-222222222222'
CP='/org/freedesktop/NetworkManager/Checkpoint/5'
DEVICE='/org/freedesktop/NetworkManager/Devices/2'
CONFIG={'home':{'uuid':HOME,'ssid':'Home'},'ap':{'uuid':AP,'ssid':'AKENO-TEST','ip':'10.42.0.1','open':True}}


class WifiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.runtime=Path(self.tmp.name)
        self.mode='home';self.cp=False;self.fail=False;self.schedule_fail=False;self.calls=[];self.prev=None
        self.patches=[patch.object(w,'RUNTIME',self.runtime),patch.object(w,'command',self.command)]
        for p in self.patches:p.start();self.addCleanup(p.stop)
    def command(self,*a,timeout=5):
        self.calls.append(a)
        if a[0]==w.NM:
            if 'show' in a and '--active' in a:return {'home':HOME+':wlan0','ap':AP+':wlan0','other':''}[self.mode]
            if 'IP4.ADDRESS' in a:return {'home':'192.168.1.11/24','ap':'10.42.0.1/24','other':''}[self.mode]
            if 'up' in a:
                if self.fail:raise RuntimeError('Activation failed')
                self.mode='ap' if AP in a else 'home';return 'activated'
        if a[0]==w.RUN:
            if self.schedule_fail:raise RuntimeError('schedule failed')
            self.assertIn('--on-active=4s',a);return ''
        if a[0]==w.BUS:
            if 'GetDeviceByIpIface' in a:return f'o "{DEVICE}"'
            if 'CheckpointCreate' in a:
                self.assertEqual(a[-5:],('aouu','1',DEVICE,'180','0'));self.cp=True;self.prev=self.mode;return f'o "{CP}"'
            if 'Checkpoints' in a:return f'ao 1 "{CP}"' if self.cp else 'ao 0'
            if 'CheckpointDestroy' in a:self.cp=False;return ''
            if 'CheckpointRollback' in a:self.cp=False;self.mode=self.prev;return f'a{{su}} 1 "{DEVICE}" 0'
        raise AssertionError(a)
    def start(self,target='ap'):
        r=w.begin(CONFIG,target);self.assertEqual(r['phase'],'switching');return w.read(self.runtime/'state.json')['token']
    def test_round_trip_and_confirm(self):
        token=self.start();self.assertEqual(self.mode,'home');self.assertTrue(self.cp)
        w.worker(CONFIG,token);s=w.status(CONFIG);self.assertEqual(s['mode'],'ap');self.assertTrue(s['can_confirm']);self.assertEqual(s['home_ip'],'192.168.1.11')
        self.assertEqual(w.confirm(CONFIG)['phase'],'confirmed');self.assertFalse(self.cp)
        token=self.start('home');w.worker(CONFIG,token);self.assertEqual(w.confirm(CONFIG)['mode'],'home')
    def test_timeout_status_reflects_actual_connection(self):
        token=self.start();w.worker(CONFIG,token);self.cp=False;self.mode='home' # simulate NM automatic rollback
        s=w.status(CONFIG);self.assertEqual(s['phase'],'expired');self.assertEqual(s['mode'],'home');self.assertFalse(s['can_confirm'])
    def test_activation_failure_rolls_back(self):
        token=self.start();self.fail=True
        with self.assertRaises(RuntimeError):w.worker(CONFIG,token)
        self.assertFalse(self.cp);self.assertEqual(w.status(CONFIG)['phase'],'rollback_requested');self.assertEqual(self.mode,'home')
    def test_schedule_failure_rolls_back(self):
        self.schedule_fail=True
        with self.assertRaises(RuntimeError):w.begin(CONFIG,'ap')
        self.assertFalse(self.cp);self.assertEqual(self.mode,'home')
    def test_concurrent_switch_and_early_confirm_rejected(self):
        token=self.start()
        with self.assertRaises(RuntimeError):w.begin(CONFIG,'ap')
        with self.assertRaises(RuntimeError):w.confirm(CONFIG)
        w.worker(CONFIG,'0000000000000000');self.assertEqual(self.mode,'home')
        w.worker(CONFIG,token);self.mode='home'
        with self.assertRaises(RuntimeError):w.confirm(CONFIG)
    def test_unknown_or_same_active_profile_rejected(self):
        with self.assertRaises(RuntimeError):w.begin(CONFIG,'home')
        self.mode='other'
        with self.assertRaises(RuntimeError):w.begin(CONFIG,'ap')
        self.assertFalse(self.cp)
    def test_checkpoint_path_validation(self):
        for path in ('/','/org/freedesktop/NetworkManager/Checkpoint/5;command',''):
            with self.assertRaises(RuntimeError):w.checkpoint_path(path)

if __name__=='__main__':unittest.main()
