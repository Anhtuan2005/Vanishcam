"""Inference may block, while callers return and only the newest input survives."""
import threading
import time
import unittest
from unittest.mock import Mock
from types import SimpleNamespace

from local_app.async_mystic import AsyncMysticRecognizer
from local_app.mystic_gesture import MagicGesture


class AsyncMysticTests(unittest.TestCase):
    def native(self):
        n=Mock();n.body_pose=None;n.owned_hands=[];n.owned_hands_ms=-1
        n.last_hand_count=n.last_detected_count=0;n.face_occluded=False;n.last_hint='ready'
        n.pose_tracker=SimpleNamespace(last_good=0.)
        return n

    def test_does_not_wait_for_inference_and_drops_superseded_input(self):
        native=self.native();started=threading.Event();release=threading.Event();jobs=[]
        def recognize(image,stamp,*args,**kwargs):
            jobs.append(stamp)
            if stamp==1000:started.set();release.wait(2.)
            native.owned_hands_ms=stamp
            return MagicGesture('clap') if stamp==1000 else None
        native.recognize_mystic.side_effect=recognize
        worker=AsyncMysticRecognizer(native)
        try:
            self.assertIsNone(worker.recognize_mystic(None,1000,(),(), 'ready'))
            self.assertTrue(started.wait(1.))
            worker.recognize_mystic(None,1100,(),(),'ready')
            worker.recognize_mystic(None,1200,(),(),'ready')
            self.assertEqual(jobs,[1000], 'Rendering calls returned while inference was blocked')
            release.set()
            deadline=time.perf_counter()+1.
            while len(jobs)<2 and time.perf_counter()<deadline:time.sleep(.005)
            self.assertEqual(jobs[:2],[1000,1200])
            event=worker.recognize_mystic(None,1250,(),(),'ready')
            self.assertEqual(event.kind,'clap')
            self.assertIsNone(worker.recognize_mystic(None,1260,(),(),'ready'))
        finally:
            release.set();worker.close()
        native.close.assert_called_once()

    def test_reset_discards_an_event_from_inflight_old_generation(self):
        native=self.native();started=threading.Event();release=threading.Event()
        def recognize(*args,**kwargs):started.set();release.wait(2.);return MagicGesture('clap')
        native.recognize_mystic.side_effect=recognize
        worker=AsyncMysticRecognizer(native)
        try:
            worker.recognize_mystic(None,1000,(),(),'ready');self.assertTrue(started.wait(1.))
            worker.reset();release.set();time.sleep(.03)
            self.assertIsNone(worker.recognize_mystic(None,1100,(),(),'ready'))
        finally:release.set();worker.close()
