"""Body measurement must precede a cloak summon at the real pipeline boundary."""
import unittest
import numpy as np
import cv2

from local_app.mystic_gesture import MagicGesture
from local_app import test_mystic_runtime as fixture
from local_app.cloak_fit import BodyProfile, BodyCalibrator, measure_body
from local_app.body_pose import BodyPose
from local_app.mystic_sequence import fitted_cloth


def body_sample():
    mask = np.zeros((540, 960), np.float32)
    cv2.ellipse(mask, (475, 130), (65, 105), 0, 0, 360, 1., -1)
    cv2.rectangle(mask, (425, 215), (525, 285), 1., -1)
    cv2.fillPoly(mask, [np.int32([(425, 260), (300, 315), (220, 539),
                                (740, 539), (650, 315), (525, 260)])], 1.)
    return BodyPose((300., 360.), (650., 360.), 250.), mask


class BodyMeasurementTests(unittest.TestCase):
    def test_measures_neck_and_visible_shoulder_surface_above_the_joints(self):
        pose, mask = body_sample()
        profile = measure_body(pose, mask)
        self.assertIsInstance(profile, BodyProfile)
        self.assertTrue(.24 < profile.neck_width < .36)
        self.assertTrue(.22 < profile.neck_rise < .34)
        self.assertTrue(.10 < profile.shoulder_lift < .20)
        self.assertEqual(profile.length, 2.1, "A cropped torso must retain an offscreen hem")

    def test_requires_multiple_fresh_stable_samples_over_time(self):
        pose, mask = body_sample()
        fit = BodyCalibrator()
        for i in range(6):
            fit.observe(pose, mask, i*.2, i*.2)
            self.assertFalse(fit.ready)
        fit.observe(pose, mask, 1., 1.1)
        self.assertFalse(fit.ready, "Cached pose cannot count as another measurement")
        fit.observe(pose, mask, 1.2, 1.2)
        self.assertTrue(fit.ready)

    def test_raised_hands_and_missing_pose_do_not_finish_measurement(self):
        pose, mask = body_sample()
        raised = BodyPose(pose.left, pose.right, pose.neck_y, ((250., 170.),))
        for current in (None, raised):
            fit = BodyCalibrator()
            for i in range(12):
                fit.observe(current, mask, i*.2, i*.2)
            self.assertFalse(fit.ready)

    def test_moving_away_resets_the_hold_instead_of_averaging_two_body_sizes(self):
        pose, mask = body_sample()
        fit = BodyCalibrator()
        for i in range(5):
            fit.observe(pose, mask, i*.2, i*.2)
        moved = BodyPose((240., 360.), (710., 360.), 250.)
        fit.observe(moved, mask, 1., 1.)
        self.assertFalse(fit.ready)
        self.assertLess(fit.progress, .3)

    def test_surface_maps_neck_and_shoulder_seam_to_independent_measured_anchors(self):
        pose, mask = body_sample()
        profile = measure_body(pose, mask)
        sprite = np.full((384, 320, 4), 255, np.uint8)
        _, (x0, y0, x1, y1), u, v, _ = fitted_cloth(
            sprite, np.float32(pose.left), np.float32(pose.right), profile, mask.shape)
        mid = (np.float32(pose.left)+pose.right)*.5
        anchors = ((mid[0]+(profile.neck_offset+profile.neck_width*.5)*pose.span,
                    mid[1]-profile.neck_rise*pose.span, .575, .105),
                   (pose.left[0], pose.left[1]-profile.shoulder_lift*pose.span, .31, .18))
        for x, y, expected_u, expected_v in anchors:
            self.assertAlmostEqual(float(u[round(y)-y0, round(x)-x0]), expected_u, delta=.01)
            self.assertAlmostEqual(float(v[round(y)-y0, round(x)-x0]), expected_v, delta=.01)


class CalibrationGateTests(unittest.TestCase):
    def runtime(self):
        return fixture.MysticRuntimeTests().setup_runtime(measured=False)

    def test_manual_summon_waits_for_body_measurement(self):
        runtime, owner, face, encoder, frame = self.runtime()
        self.assertFalse(runtime.vanish(1.5), "The manual button must not bypass body measurement")
        self.assertIsNone(runtime.magic)

    def test_clap_waits_for_body_measurement(self):
        runtime, owner, face, encoder, frame = self.runtime()
        runtime.recognizer.recognize_mystic.return_value = MagicGesture("clap")
        runtime.process(frame, [owner], 1.6, 1600, now=1.6)
        self.assertIsNone(runtime.magic, "A clap must not dress an unmeasured body")

    def test_remeasure_removes_the_old_garment_and_discards_pending_input(self):
        runtime, owner, face, encoder, frame = fixture.MysticRuntimeTests().setup_runtime()
        runtime.vanish(1.5)
        reference = runtime.identity.memory.owner.copy()
        runtime.pending_mystic_event = (MagicGesture("circle", 1.), 3.)
        runtime.recalibrate_body()
        self.assertFalse(runtime.body_calibration.ready)
        self.assertIsNone(runtime.magic)
        self.assertIsNone(runtime.pending_mystic_event)
        self.assertFalse(runtime.can_summon_cloak())
        self.assertTrue(runtime.can_hide(), "Portal is independent of garment measurement")
        np.testing.assert_array_equal(runtime.identity.memory.owner, reference)


if __name__ == "__main__":
    unittest.main()
