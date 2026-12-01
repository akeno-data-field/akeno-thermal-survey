"""Run with PYTHONPATH pointing to the updated original project."""
import json
import tempfile
from pathlib import Path
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch
import app


class WifiApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.s=app.Survey(Path(self.temp.name),'demo',None)
        self.server=app.Server(('127.0.0.1',0),self.s)
        self.t=threading.Thread(target=self.server.serve_forever,daemon=True);self.t.start()
        self.addCleanup(self.close)
        self.base='http://127.0.0.1:'+str(self.server.server_address[1])
    def close(self):
        self.server.shutdown();self.server.server_close();self.t.join()
    def req(self,body=None,client=True):
        headers={};data=None
        if body is not None:
            headers['Content-Type']='application/json';data=json.dumps(body).encode()
            if client:headers['X-Survey-Client']='1'
        try:
            with urlopen(Request(self.base+'/api/wifi',data=data,headers=headers),timeout=5) as r:return r.status,json.load(r)
        except HTTPError as e:return e.code,json.load(e)
    def test_no_auth_demo_has_no_wifi_control(self):
        self.assertEqual(self.req()[0],200);self.assertFalse(self.req()[1]['enabled'])
        self.assertEqual(self.req({'action':'to-ap','confirm':'WIFI'})[0],403)
    def test_hardware_actions_are_allowlisted(self):
        self.s.mode='hardware' # fake hardware mode, no sensor or actual network access
        with patch.object(app,'WIFI_HELPER',__file__),patch.object(app,'wifi_action',return_value={'enabled':True,'phase':'switching'}) as call:
            self.assertEqual(self.req()[0],200);call.assert_called_once_with('status');call.reset_mock()
            for body in ({'action':'to-ap','confirm':'WRONG'},{'action':'worker','confirm':'WIFI'},{'action':['to-ap'],'confirm':'WIFI'},{'action':'status','confirm':'WIFI'}):
                self.assertEqual(self.req(body)[0],400)
            self.assertEqual(self.req({'action':'to-ap','confirm':'WIFI'},client=False)[0],403)
            call.assert_not_called()
            self.assertEqual(self.req({'action':'to-ap','confirm':'WIFI'})[0],200);call.assert_called_once_with('to-ap')

if __name__=='__main__':unittest.main()
