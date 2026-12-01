import threading
import time
import unittest
from thermal import FrameGate, Reader, normalize


def stats(temp, invalid=1):
    return normalize([-273.15]*invalid+[temp]*(768-invalid))[2]


class GateTests(unittest.TestCase):
    def test_first_abnormal_discarded(self):
        g=FrameGate()
        self.assertEqual(g.evaluate(stats(143.41)), 'discard_first')
        self.assertEqual(g.evaluate(stats(23.9)), 'warming_up')
        self.assertEqual(g.evaluate(stats(23.86)), 'accept')
    def test_first_normal_discarded_and_high_temperature_allowed(self):
        g=FrameGate()
        self.assertEqual(g.evaluate(stats(23)), 'discard_first')
        self.assertEqual(g.evaluate(stats(140)), 'warming_up')
        self.assertEqual(g.evaluate(stats(141)), 'accept')
        self.assertEqual(g.evaluate(stats(20)), 'accept')
    def test_incomplete_requires_new_warmup(self):
        g=FrameGate();g.evaluate(stats(143));g.evaluate(stats(24));g.evaluate(stats(24))
        with self.assertRaises(ValueError):g.evaluate(stats(24,384))
        self.assertEqual(g.evaluate(stats(143)), 'discard_first')
        self.assertEqual(g.evaluate(stats(24)), 'warming_up')
        self.assertEqual(g.evaluate(stats(24)), 'accept')
    def test_unstable_means_wait(self):
        g=FrameGate();g.evaluate(stats(143))
        for t in (24,80,24):self.assertEqual(g.evaluate(stats(t)), 'warming_up')
        self.assertEqual(g.evaluate(stats(25)), 'accept')
    def test_reader_never_publishes_initial_frames(self):
        release=threading.Event();entered=threading.Event()
        class Fake:
            info={'source':'hardware'}
            n=0
            def read(self):
                self.n+=1
                if self.n==3:
                    entered.set();release.wait(3)
                if self.n>3:time.sleep(.05)
                return [-273.15]+([143.41] if self.n==1 else [23.9])*767
            def close(self):pass
        r=Reader(Fake,'hardware');r.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertIsNone(r.live()['frame']);self.assertEqual(r.live()['discarded_first'],1)
            release.set();deadline=time.monotonic()+2
            while r.live()['frame'] is None and time.monotonic()<deadline:time.sleep(.01)
            f=r.live()['frame'];self.assertIsNotNone(f);self.assertAlmostEqual(f['stats']['mean_c'],23.9)
            r.set_error(ValueError('test'))
            self.assertIsNone(r.live()['frame'])
            with self.assertRaises(ValueError):r.get(f['frame_id'])
        finally:
            release.set();r.stop.set();r.thread.join(3)

if __name__=='__main__':unittest.main()
