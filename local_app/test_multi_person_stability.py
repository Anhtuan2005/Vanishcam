"""Temporal regressions for crowded enrollment, tracking and short inference gaps."""
import unittest
from unittest.mock import Mock
import numpy as np

from local_app.background import BackgroundState
from local_app.pipeline import Pipeline
from local_app.session_identity import FaceSample, SessionIdentity
from local_app.settings import Settings
from local_app.test_desktop_pipeline import person, scene
from local_app.vanish_cam import make_dissolve_fields


class MultiPersonStabilityTests(unittest.TestCase):
    def runtime(self, mode="naruto", fragment=False):
        owner = person((115, 10, 300, 180))
        other = person((10, 100, 80, 180))
        tiny = person((110, 100, 122, 120))
        tiny.score = .32
        encoder = Mock()
        face = FaceSample(0, (150, 20, 240, 100), feature=np.float32([1, 0, 0]))
        encoder.detect.return_value = [face]
        encoder.feature.side_effect = lambda frame, face: face.feature
        p = Pipeline(Settings(mode=mode), Mock(), Mock(), clock=lambda: 0.,
                     identity=SessionIdentity(encoder))
        p.shape = (180, 320, 3)
        p.field, p.noise = make_dissolve_fields(180, 320)
        p.background.install(BackgroundState(np.full(p.shape, 30, np.uint8),
                                            np.ones(p.shape[:2], bool), "empty"))
        p.background.update = Mock()
        p.scene.check = Mock(return_value="")
        p._background_mask = lambda frame, union, timestamp, now: union
        p._gesture = Mock()
        people = [owner, other, tiny] if fragment else [owner, other]
        for now in (1., 1.2, 1.4):
            self.observe(p, people, now)
        return p, owner, other, tiny

    def observe(self, p, people, now, age=0., frame=None):
        return p.process(scene(people) if frame is None else frame, people, now,
                         round(now*1000), now=now, detection_at=now-age)

    def hidden_runtime(self, mode="naruto"):
        p, owner, other, tiny = self.runtime(mode)
        self.assertTrue(p.can_hide())
        p.phase, p.started = "vanished", 1.5
        output = self.observe(p, [owner, other], 1.6)
        return p, owner, other, tiny, output

    def test_tiny_overlap_does_not_block_initial_face_enrollment(self):
        p, owner, other, tiny = self.runtime(fragment=True)
        self.assertIs(p.tracker.person, owner)
        self.assertTrue(p.can_hide())
        self.assertTrue(any(p is tiny for p in p.last_people), "Keep unresolved small people protected")

    def test_alternating_small_overlap_does_not_flash_the_owner(self):
        for mode in ("normal", "naruto", "teleport", "spider"):
            with self.subTest(mode=mode):
                p, owner, other, tiny, _ = self.hidden_runtime(mode)
                for i in range(1, 41):
                    people = [other, tiny, owner] if i % 2 else [owner, other]
                    output = self.observe(p, people, 1.6+i/30)
                    self.assertEqual(p.tracker.state, "LOCKED")
                    self.assertEqual(p.phase, "vanished")
                    self.assertLess(output.image[50, 200].mean(), 40)
                    for bystander in people:
                        if bystander is not owner:
                            np.testing.assert_array_equal(output.image[bystander.mask > .5],
                                                          scene(people)[bystander.mask > .5])

    def test_owner_face_keeps_tracking_through_an_appearance_change(self):
        p, owner, other, _, _ = self.hidden_runtime()
        frame = scene([owner, other], [(200, 80, 20), (20, 80, 200)])
        output = self.observe(p, [owner, other], 1.65, frame=frame)
        self.assertEqual(p.tracker.state, "LOCKED")
        self.assertLess(output.image[50, 200].mean(), 40)

    def test_one_late_mask_holds_output_then_resumes_on_the_next_fresh_frame(self):
        p, owner, other, _, previous = self.hidden_runtime()
        p._gesture.reset_mock()
        waiting = self.observe(p, [owner, other], 1.65, age=.30)
        self.assertEqual(p.tracker.state, "LOCKED")
        self.assertFalse(p.can_hide())
        p._gesture.assert_not_called()
        np.testing.assert_array_equal(waiting.image, previous.image)
        frame = scene([owner, other], [(20, 80, 200), (70, 110, 150)])
        resumed = self.observe(p, [owner, other], 1.69, frame=frame)
        self.assertTrue(p.can_hide(), "Fresh mask must resume without another enrollment delay")
        self.assertEqual(p.phase, "vanished")
        self.assertLess(resumed.image[50, 200].mean(), 40)
        np.testing.assert_array_equal(resumed.image[other.mask > .5], frame[other.mask > .5])

    def test_output_hold_expires_instead_of_extending_itself(self):
        p, owner, other, _, previous = self.hidden_runtime()
        for now in (1.64, 1.68, 1.72):
            output = self.observe(p, [owner, other], now, age=.30)
            np.testing.assert_array_equal(output.image, previous.image)
        expired = self.observe(p, [owner, other], 1.85, age=.55)
        self.assertFalse(p.can_hide())
        np.testing.assert_array_equal(expired.image, scene([owner, other]))

    def test_unmatched_or_unassigned_face_cancels_a_pending_hold(self):
        for unknown in (False, True):
            with self.subTest(unknown=unknown):
                p, owner, other, _, _ = self.hidden_runtime()
                if unknown:
                    p.identity.encoder.detect.return_value = [FaceSample(0, (150, 20, 240, 100),
                                                              feature=np.float32([0, 1, 0]))]
                else:
                    p.identity.encoder.detect.return_value.append(FaceSample(1, (5, 10, 55, 55)))
                output = self.observe(p, [owner, other], 1.65, age=.30)
                self.assertFalse(p.can_hide())
                np.testing.assert_array_equal(output.image, scene([owner, other]))

    def test_explicit_reveal_discards_the_held_output(self):
        p, owner, other, _, _ = self.hidden_runtime()
        self.observe(p, [owner, other], 1.65, age=.30)
        p.reveal()
        output = self.observe(p, [owner, other], 1.69, age=.30)
        self.assertEqual(p.phase, "ready")
        np.testing.assert_array_equal(output.image, scene([owner, other]))

    def test_substantial_body_overlap_still_interrupts_the_effect(self):
        p, owner, other, _, _ = self.hidden_runtime()
        overlapping = person((70, 90, 200, 180))
        output = self.observe(p, [owner, other, overlapping], 1.65)
        self.assertFalse(p.can_hide())
        np.testing.assert_array_equal(output.image, scene([owner, other, overlapping]))

    def test_background_body_overlap_uses_owner_coverage_not_bystander_size(self):
        # Recording: a background region overlaps heavily relative to itself,
        # but covers only a small portion of the verified foreground owner.
        p, owner, other, _, _ = self.hidden_runtime()
        behind = person((90, 100, 140, 180))
        for index in range(12):
            people = [owner, other, behind] if index % 2 else [owner, other]
            output = self.observe(p, people, 1.7+index/30)
            self.assertEqual(p.tracker.state, "LOCKED")
            self.assertEqual(p.phase, "vanished")
            self.assertLess(output.image[50, 200].mean(), 40)
            if index % 2:
                np.testing.assert_array_equal(output.image[behind.mask > .15],
                                              scene(people)[behind.mask > .15])

    def test_enrollment_with_a_background_body_touching_the_owner(self):
        p, owner, other, _ = self.runtime()
        p.identity.memory.clear()
        p.identity.pause()
        p.tracker.clear()
        behind = person((90, 100, 140, 180))
        for now in (2., 2.2, 2.4):
            self.observe(p, [behind, owner, other], now)
        self.assertIs(p.tracker.person, owner)
        self.assertTrue(p.can_hide())

    def test_combined_overlap_is_bounded_across_multiple_bystanders(self):
        p, owner, other, _, _ = self.hidden_runtime()
        left = person((90, 100, 140, 180))
        right = person((270, 90, 320, 180))
        people = [owner, other, left, right]
        output = self.observe(p, people, 1.7)
        self.assertFalse(p.can_hide())
        np.testing.assert_array_equal(output.image, scene(people))
