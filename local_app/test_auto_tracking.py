"""Automatic single-person acquisition and camera-jitter regression cases."""
import unittest
from unittest.mock import Mock, patch
import cv2
import numpy as np

from local_app.background import SceneGuard, BackgroundState
from local_app.pipeline import Pipeline
from local_app.settings import Settings
from local_app.test_desktop_pipeline import person, scene


class SceneStabilityTests(unittest.TestCase):
    def texture(self):
        return np.random.default_rng(30).integers(20, 230, (180, 320, 3), np.uint8)

    def test_a_small_transient_shake_does_not_invalidate_the_plate(self):
        frame = self.texture()
        zero = np.zeros(frame.shape[:2], np.float32)
        guard = SceneGuard()
        guard.check(frame, zero)
        jitter = cv2.warpAffine(frame, np.float32([[1, 0, 2], [0, 1, 0]]), (320, 180))
        self.assertFalse(guard.check(jitter, zero))
        for _ in range(5):
            self.assertFalse(guard.check(frame, zero))

    def test_small_fit_errors_are_not_accumulated_into_camera_motion(self):
        frame = self.texture()
        zero = np.zeros(frame.shape[:2], np.float32)
        guard = SceneGuard()
        guard.check(frame, zero)
        def slightly_biased_fit(a, b, **kwargs):
            return np.float64([[1, 0, .06], [0, 1, 0]]), np.ones((len(a), 1), np.uint8)
        with patch("local_app.background.cv2.estimateAffinePartial2D", side_effect=slightly_biased_fit):
            for _ in range(40):
                self.assertFalse(guard.check(frame, zero))

    def test_sustained_global_motion_still_invalidates(self):
        frame = self.texture()
        zero = np.zeros(frame.shape[:2], np.float32)
        guard = SceneGuard()
        guard.check(frame, zero, now=0)
        moved = cv2.warpAffine(frame, np.float32([[1, 0, 7], [0, 1, 4]]), (320, 180))
        reasons = [guard.check(moved, zero, now=t) for t in (.1, .25, .4, .55)]
        self.assertFalse(reasons[0])
        self.assertTrue(any("Camera" in reason for reason in reasons))

    def test_global_rotation_and_zoom_still_invalidate(self):
        frame = self.texture()
        zero = np.zeros(frame.shape[:2], np.float32)
        for angle, scale in ((2, 1), (0, 1.04)):
            guard = SceneGuard()
            guard.check(frame, zero, now=0)
            moved = cv2.warpAffine(frame, cv2.getRotationMatrix2D((160, 90), angle, scale), (320, 180))
            reasons = [guard.check(moved, zero, now=t) for t in (.1, .25, .4, .55)]
            self.assertTrue(any("Camera" in reason for reason in reasons))

    def test_motion_inside_the_body_bounding_region_is_not_room_motion(self):
        frame = self.texture()
        mask = np.zeros(frame.shape[:2], np.float32)
        cv2.circle(mask, (160, 30), 24, 1, -1)
        mask[40:180, 135:185] = 1
        mask[140:180, 65:255] = 1
        guard = SceneGuard()
        guard.check(frame, mask, now=0)
        for i in range(1, 8):
            changed = frame.copy()
            changed[10:170, 70:250] = np.roll(frame[10:170, 70:250], i*3, axis=1)
            self.assertFalse(guard.check(changed, mask, now=i*.15))


class AutoTrackingTests(unittest.TestCase):
    def pipeline(self):
        p = Pipeline(Settings(), Mock(), Mock(), clock=lambda: 1)
        p.shape = (180, 320, 3)
        from local_app.vanish_cam import make_dissolve_fields
        p.field, p.noise = make_dissolve_fields(180, 320)
        p.background.install(BackgroundState(np.full(p.shape, 30, np.uint8), np.ones(p.shape[:2], bool), "empty"))
        p._background_mask = lambda frame, union, timestamp, now: union
        p._gesture = Mock()
        return p

    def observe(self, p, people, t):
        return p.process(scene(people), people, t, round(t * 1000), now=t)

    def acquire(self, p, a):
        for t in (1, 1.15, 1.3, 1.5):
            self.observe(p, [a], t)

    def test_one_stable_person_is_acquired_without_a_command(self):
        p = self.pipeline()
        a = person((100, 20, 200, 160))
        self.observe(p, [a], 1)
        self.assertFalse(p.can_hide(), "A single detection is not enough")
        for t in (1.15, 1.3, 1.5):
            self.observe(p, [a], t)
        self.assertTrue(p.can_hide())
        self.assertIs(p.tracker.person, a)

    def test_multiple_people_are_not_chosen_automatically(self):
        p = self.pipeline()
        a, b = person((20, 20, 90, 160)), person((230, 20, 300, 160))
        for t in (1, 1.2, 1.4, 1.6, 1.8):
            self.observe(p, [a, b], t)
        self.assertFalse(p.can_hide())
        self.assertIsNone(p.tracker.person)

    def test_after_target_exits_another_person_is_never_auto_selected(self):
        p = self.pipeline()
        a, b = person((20, 20, 90, 160)), person((230, 20, 300, 160))
        self.acquire(p, a)
        self.assertTrue(p.can_hide())
        for t in (1.6, 1.8, 2, 2.2, 2.4):
            self.observe(p, [b], t)
        self.assertIsNone(p.tracker.person)
        self.assertFalse(p.can_hide())

    def test_auto_target_stays_selected_when_a_bystander_enters(self):
        p = self.pipeline()
        a, b = person((20, 20, 90, 160)), person((230, 20, 300, 160))
        self.acquire(p, a)
        p.phase = "vanished"
        output = self.observe(p, [b, a], 1.6)
        self.assertIs(p.tracker.person, a)
        np.testing.assert_array_equal(output.image[b.mask > .5], scene([b, a])[b.mask > .5])

    def test_effect_finishes_through_a_small_camera_shake(self):
        p = self.pipeline()
        a = person((120, 20, 200, 160))
        rng = np.random.default_rng(40)
        base = rng.integers(20, 230, p.shape, np.uint8)
        base[a.mask > .5] = (20, 80, 200)
        for t in (1, 1.15, 1.3, 1.5):
            p.process(base, [a], t, round(t * 1000), now=t)
        self.assertTrue(p.vanish(1.6))
        for index in range(1, 39):
            t = 1.6 + index * .1
            frame = cv2.warpAffine(base, np.float32([[1, 0, 2], [0, 1, 0]]), (320, 180)) if index == 10 else base
            p.process(frame, [a], t, round(t * 1000), now=t)
            self.assertTrue(p.background_ready())
        self.assertEqual(p.phase, "vanished")
