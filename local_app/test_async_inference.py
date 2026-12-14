"""Async inference must keep video fresh without trusting old or ambiguous masks."""
import threading
import time
import unittest
from unittest.mock import Mock
import cv2
import numpy as np

from local_app.camera_io import InferencePump, InferenceFrame
from local_app.mask_projection import MaskProjector
from local_app.session_identity import SessionIdentity, FaceSample
from local_app.test_desktop_pipeline import person, scene
from local_app.pipeline import Pipeline
from local_app.background import BackgroundState
from local_app.settings import Settings
from local_app.vanish_cam import make_dissolve_fields


class AsyncTests(unittest.TestCase):
    def test_inference_discards_intermediate_inputs_instead_of_building_latency(self):
        entered, release = threading.Event(), threading.Event()
        seen = []
        def detect(frame):
            seen.append(int(frame[0, 0, 0]))
            if len(seen) == 1:
                entered.set()
                release.wait(2)
            return []
        detector = Mock(capacity_limited=False)
        detector.detect.side_effect = detect
        pump = InferencePump(detector)
        pump.input.put((1, 1., np.full((20, 30, 3), 1, np.uint8)))
        pump.start()
        try:
            self.assertTrue(entered.wait(1))
            for i in range(2, 21):
                pump.input.put((i, float(i), np.full((20, 30, 3), i, np.uint8)))
            release.set()
            deadline = time.perf_counter()+2
            while (pump.output.get() is None or pump.output.get().frame_id != 20) and time.perf_counter() < deadline:
                time.sleep(.005)
            self.assertEqual(pump.output.get().frame_id, 20)
            self.assertEqual(seen, [1, 20])
        finally:
            release.set()
            pump.stop()
            pump.join(2)
        self.assertFalse(pump.is_alive())

    def test_flow_projects_a_moving_body_without_modifying_model_output(self):
        rng = np.random.default_rng(5)
        frame = cv2.GaussianBlur(rng.integers(0, 255, (180, 320, 3), np.uint8), (5, 5), 0)
        a = person((70, 25, 170, 160))
        original = a.mask.copy()
        result = InferenceFrame(1, 0, .03, frame, [a], False)
        moved = cv2.warpAffine(frame, np.float32([[1, 0, 8], [0, 1, 0]]), (320, 180), borderMode=cv2.BORDER_REFLECT)
        projected, reliable = MaskProjector().project(result, moved)
        expected = cv2.warpAffine(original, np.float32([[1, 0, 8], [0, 1, 0]]), (320, 180)) > .5
        actual = projected[0].mask > .5
        self.assertTrue(reliable)
        self.assertGreater((actual & expected).sum()/(actual | expected).sum(), .94)
        np.testing.assert_array_equal(a.mask, original)

    def test_fresh_camera_frame_does_not_make_an_old_ai_mask_safe(self):
        a = person((30, 10, 120, 170))
        frame = scene([a])
        p = Pipeline(Settings(), Mock(), Mock(), clock=lambda: 2.)
        p.shape = frame.shape
        p.field, p.noise = make_dissolve_fields(180, 320)
        p.background.install(BackgroundState(np.full_like(frame, 10), np.ones(frame.shape[:2], bool), "empty"))
        p._background_mask = lambda frame, union, timestamp, now: union
        p.background.update = Mock()
        p.tracker.select([a], frame, 50, 80, 1.9)
        p.phase, p.started = "vanished", 1.
        output = p.process(frame, [a], 2., 2000, now=2., detection_at=1.7)
        self.assertFalse(p.can_hide())
        np.testing.assert_array_equal(output.image, frame)
        p.background.update.assert_not_called()

    def test_bad_projection_stays_unreliable_until_new_model_output(self):
        a = person((70, 25, 170, 160))
        frame = np.zeros((180, 320, 3), np.uint8)
        changed = np.full_like(frame, 255)
        result = InferenceFrame(1, 0, .03, frame, [a], False)
        projector = MaskProjector()
        self.assertFalse(projector.project(result, changed)[1])
        self.assertFalse(projector.project(result, changed)[1])
        fresh = InferenceFrame(2, .1, .13, changed, [a], False)
        self.assertTrue(projector.project(fresh, changed)[1])

    def test_new_unassigned_bystander_face_pauses_hiding_before_next_instance_result(self):
        identity = SessionIdentity(Mock())
        a = person((30, 10, 120, 170))
        identity.memory.owner = np.float32([1, 0, 0])
        identity.encoder.detect.return_value = [FaceSample(0, (45, 20, 95, 65)), FaceSample(1, (200, 20, 250, 65))]
        people = identity.filter_instances(scene([a]), [a])
        self.assertIsNone(identity.resolve(scene([a]), people, 2., a))
        self.assertEqual(identity.state, "VERIFYING")

    def test_two_faces_in_one_mask_cannot_authorize_hiding(self):
        identity = SessionIdentity(Mock())
        a = person((20, 10, 290, 170))
        identity.memory.owner = np.float32([1, 0, 0])
        identity.encoder.detect.return_value = [FaceSample(0, (45, 20, 95, 65)), FaceSample(1, (200, 20, 250, 65))]
        people = identity.filter_instances(scene([a]), [a])
        self.assertIsNone(identity.resolve(scene([a]), people, 2., a))
        self.assertEqual(identity.state, "VERIFYING")
