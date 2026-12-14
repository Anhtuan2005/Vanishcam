"""Slow hand inference must not block video or leak events across owner resets."""
import threading
import unittest
from unittest.mock import Mock

from local_app.async_naruto import AsyncNarutoRecognizer


class AsyncNarutoTests(unittest.TestCase):
    def wait_completed(self, worker, stamp):
        with worker.condition:
            self.assertTrue(worker.condition.wait_for(lambda: worker.completed_ms == stamp, timeout=2))

    def test_render_calls_continue_and_only_the_latest_pending_image_is_processed(self):
        native = Mock(last_hand_count=0)
        entered, release = threading.Event(), threading.Event()
        stamps=[]
        def detect(image, stamp):
            stamps.append(stamp)
            if stamp == 1000:
                entered.set()
                release.wait(2)
            return stamp == 1000
        native.recognize_joined_hands.side_effect = detect
        worker = AsyncNarutoRecognizer(native)
        try:
            self.assertFalse(worker.recognize_joined_hands(None, 1000))
            self.assertTrue(entered.wait(1))
            self.assertFalse(worker.recognize_joined_hands(None, 1050))
            self.assertFalse(worker.recognize_joined_hands(None, 1100))
            self.assertEqual(stamps, [1000])
            release.set()
            self.wait_completed(worker, 1100)
            self.assertEqual(stamps, [1000, 1100])
            self.assertTrue(worker.recognize_joined_hands(None, 1150))
            self.assertFalse(worker.recognize_joined_hands(None, 1160), "Consume an event only once")
        finally:
            release.set()
            worker.close()
        native.close.assert_called_once()

    def test_reset_discards_an_inflight_positive_from_the_previous_owner(self):
        native = Mock(last_hand_count=0)
        entered, release = threading.Event(), threading.Event()
        def detect(image, stamp):
            if stamp == 1000:
                entered.set()
                release.wait(2)
            return stamp == 1000
        native.recognize_joined_hands.side_effect = detect
        worker = AsyncNarutoRecognizer(native)
        try:
            worker.recognize_joined_hands(None, 1000)
            self.assertTrue(entered.wait(1))
            worker.reset()
            self.assertFalse(worker.recognize_joined_hands(None, 1100))
            release.set()
            self.wait_completed(worker, 1100)
            self.assertFalse(worker.recognize_joined_hands(None, 1150))
        finally:
            release.set()
            worker.close()

    def test_expired_positive_cannot_start_a_late_disappearance(self):
        native = Mock(last_hand_count=2)
        native.recognize_joined_hands.return_value = True
        worker = AsyncNarutoRecognizer(native)
        try:
            worker.recognize_joined_hands(None, 1000)
            self.wait_completed(worker, 1000)
            self.assertFalse(worker.recognize_joined_hands(None, 1400))
        finally:
            worker.close()

    def test_native_error_is_reported_and_worker_can_close(self):
        native = Mock(last_hand_count=0)
        native.recognize_joined_hands.side_effect = ValueError("hand model failed")
        worker = AsyncNarutoRecognizer(native)
        try:
            worker.recognize_joined_hands(None, 1000)
            with worker.condition:
                self.assertTrue(worker.condition.wait_for(lambda: worker.error is not None, timeout=2))
            with self.assertRaisesRegex(RuntimeError, "hand model failed"):
                worker.recognize_joined_hands(None, 1100)
        finally:
            worker.close()

    def test_fresh_async_gesture_starts_the_verified_owners_effect(self):
        from local_app.test_multi_person_stability import MultiPersonStabilityTests
        from local_app.pipeline import Pipeline
        helper = MultiPersonStabilityTests()
        p, owner, other, _ = helper.runtime()
        native = Mock(last_hand_count=2)
        native.recognize_joined_hands.side_effect = lambda image, stamp: stamp == 1600
        worker = AsyncNarutoRecognizer(native)
        p.recognizer = worker
        p._gesture = Pipeline._gesture.__get__(p, Pipeline)
        try:
            helper.observe(p, [owner, other], 1.6)
            self.assertEqual(p.phase, "ready")
            self.wait_completed(worker, 1600)
            helper.observe(p, [owner, other], 1.7)
            self.assertEqual(p.phase, "vanishing")
            self.assertIs(p.tracker.person, owner)
        finally:
            worker.close()

    def test_identity_loss_cancels_buffered_gesture_before_owner_returns(self):
        import numpy as np
        from local_app.test_multi_person_stability import MultiPersonStabilityTests
        from local_app.pipeline import Pipeline
        from local_app.session_identity import FaceSample
        helper = MultiPersonStabilityTests()
        p, owner, other, _ = helper.runtime()
        original = p.identity.encoder.detect.return_value
        native = Mock(last_hand_count=2)
        native.recognize_joined_hands.side_effect = lambda image, stamp: stamp == 1600
        worker = AsyncNarutoRecognizer(native)
        p.recognizer = worker
        p._gesture = Pipeline._gesture.__get__(p, Pipeline)
        try:
            helper.observe(p, [owner, other], 1.6)
            self.wait_completed(worker, 1600)
            p.identity.encoder.detect.return_value = [FaceSample(0, original[0].box,
                                                      feature=np.float32([0, 1, 0]))]
            helper.observe(p, [owner, other], 1.8)
            self.assertFalse(p.can_hide())
            self.assertEqual(p.phase, "ready")
            p.identity.encoder.detect.return_value = original
            for now in (2., 2.2, 2.4, 2.6):
                helper.observe(p, [owner, other], now)
            self.assertTrue(p.can_hide())
            self.assertEqual(p.phase, "ready")
        finally:
            worker.close()
