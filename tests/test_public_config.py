import json
from pathlib import Path
import platform
import sys
import tempfile
import unittest
from unittest.mock import patch
from thermal import sensor_config
from runtime_info import check_platform

ROOT = Path(__file__).resolve().parents[1]

class PublicConfigTests(unittest.TestCase):
    def test_unknown_board_and_fov_remain_unknown(self):
        # Do not depend on the user's device-specific sensor.json.
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'sensor.json'
            for config in ({}, {'breakout_vendor': None, 'breakout_model': None,
                                'fov_deg_nominal': None, 'i2c_address': '0x33'}):
                with self.subTest(config=config):
                    p.write_text(json.dumps(config), encoding='utf-8')
                    c = sensor_config(p)
                    self.assertIsNone(c['breakout'])
                    self.assertIsNone(c['fov_deg_nominal'])
                    self.assertEqual(c['i2c_address'], '0x33')
    def test_reference_profiles(self):
        for model, fov in [('pim366', [110,75]), ('pim365', [55,35])]:
            c = sensor_config(ROOT/'config'/f'sensor.{model}.json')
            self.assertEqual(c['breakout_model'],model.upper())
            self.assertEqual(c['fov_deg_nominal'], fov)
    def test_reject_invalid_fov_and_address(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'sensor.json'
            for c in [{'fov_deg_nominal':[190,35]}, {'i2c_address':'0x00'}, {'breakout_vendor':4}]:
                p.write_text(json.dumps(c))
                with self.assertRaises(ValueError): sensor_config(p)
    def test_profile_is_not_hardwired_to_arm(self):
        profile={'id':'test-profile','machine':platform.machine(),'python':f'{sys.version_info.major}.{sys.version_info.minor}'}
        with patch('runtime_info.runtime_profile',return_value=profile):
            self.assertEqual(check_platform(),profile)
        with patch('runtime_info.runtime_profile',return_value=dict(profile,machine='incompatible')):
            with self.assertRaises(RuntimeError): check_platform()

if __name__ == '__main__': unittest.main()
