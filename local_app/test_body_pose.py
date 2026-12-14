"""Cropped-body sizing, owner association, missing joints and time-bounded reuse."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import cv2
import numpy as np

from local_app.body_pose import BodyPose, BodyPoseTracker, from_landmarks, silhouette_shoulders
from local_app.mystic_gesture import MysticGestureRecognizer
from local_app.mystic_sequence import DoctorStrange
from local_app.person_instances import PersonInstance
from local_app.gestures import target_context_image


def pose_points():
    points = [SimpleNamespace(x=.5, y=.5, visibility=1., presence=1.) for _ in range(33)]
    for index, x, y in ((0, .5, .3), (11, .75, .82), (12, .25, .80),
                        (15, .8, .55), (16, .2, .55), (23, .6, 1.5), (24, .4, 1.5)):
        points[index].x, points[index].y = x, y
    return points


class BodyPoseTests(unittest.TestCase):
    def test_partial_body_uses_visible_shoulders_without_requiring_hips(self):
        pose = from_landmarks(pose_points(), (0, 0, 960, 540), (540, 960, 3), np.ones((540, 960), np.float32))
        self.assertIsInstance(pose, BodyPose)
        self.assertAlmostEqual(pose.left[0], 240)
        self.assertAlmostEqual(pose.right[0], 720)
        self.assertGreater(pose.neck_y, 300)
        self.assertLess(pose.neck_y, 440)
        self.assertEqual(len(pose.wrists), 2)

    def test_pose_from_another_person_is_rejected(self):
        mask = np.ones((540, 960), np.float32)
        mask[140:200, 430:530] = 0
        self.assertIsNone(from_landmarks(pose_points(), (0, 0, 960, 540), (540, 960, 3), mask))

    def test_low_confidence_shoulders_do_not_resize_the_cloak(self):
        points = pose_points()
        points[11].visibility = .1
        self.assertIsNone(from_landmarks(points, (0, 0, 960, 540), (540, 960, 3)))

    def test_crop_to_camera_mapping_preserves_joints(self):
        pose = from_landmarks(pose_points(), (100, 20, 500, 320), (540, 960, 3))
        np.testing.assert_allclose(pose.left, (200, 260), atol=.001)
        np.testing.assert_allclose(pose.right, (400, 266), atol=.001)

    def test_pose_reuse_expires_and_reset_clears_it(self):
        detector = Mock()
        detector.detect_for_video.return_value = SimpleNamespace(pose_landmarks=[pose_points()])
        tracker = BodyPoseTracker(detector)
        self.assertIsNotNone(tracker.update(Mock(), 1000, (0, 0, 960, 540), (540, 960, 3)))
        detector.detect_for_video.return_value = SimpleNamespace(pose_landmarks=[])
        self.assertIsNotNone(tracker.update(Mock(), 1200, (0, 0, 960, 540), (540, 960, 3)))
        self.assertIsNone(tracker.update(Mock(), 1900, (0, 0, 960, 540), (540, 960, 3)))
        tracker.reset()
        self.assertIsNone(tracker.pose)

    def test_fallback_neck_transition_does_not_anchor_on_a_cropped_head(self):
        mask = np.zeros((540, 960), np.float32)
        cv2.ellipse(mask, (450, 210), (102, 158), 0, 0, 360, 1., -1)
        cv2.rectangle(mask, (393, 330), (507, 466), 1., -1)
        cv2.fillPoly(mask, [np.int32(((250, 432), (650, 432), (770, 540), (130, 540)))], 1.)
        pose = silhouette_shoulders(mask)
        self.assertGreater(pose.left[1], 400)
        self.assertGreater(pose.span, 300)
        self.assertGreater(pose.neck_y, 350)

    def test_cloak_scale_follows_shoulder_spacing_with_the_same_person_mask(self):
        mask = np.zeros((540, 960), np.float32)
        mask[30:540, 260:700] = 1.
        frame = np.full((540, 960, 3), 70, np.uint8)
        narrow = BodyPose((340., 400.), (620., 400.), 360.)
        wide = BodyPose((260., 400.), (700., 400.), 360.)
        a = DoctorStrange(mask).render(frame, frame, mask, 1.1, body_pose=narrow)
        b = DoctorStrange(mask).render(frame, frame, mask, 1.1, body_pose=wide)
        a_width = cv2.boundingRect(np.any(a != frame, axis=2).astype(np.uint8))[2]
        b_width = cv2.boundingRect(np.any(b != frame, axis=2).astype(np.uint8))[2]
        self.assertGreater(b_width, a_width*1.15)
        # The upper face stays clear for either body size.
        np.testing.assert_array_equal(b[:300, 300:660], frame[:300, 300:660])


class GestureOwnershipTests(unittest.TestCase):
    def test_recent_owned_hand_survives_matte_lag_but_never_overrides_bystander(self):
        detector = MysticGestureRecognizer(Mock(), Mock())
        mask = np.zeros((180, 320), np.float32)
        mask[30:170, 110:210] = 1
        previous = np.full((21, 2), (.60, .5), np.float32)
        moving = np.full((21, 2), (.70, .5), np.float32)
        detector.motion.update([previous], 1., "cloaked", (180, 320, 3))
        self.assertEqual(len(detector._owned_hands([moving], mask, [], (180, 320, 3), now=1.1)), 1)
        self.assertEqual(detector._owned_hands([moving], mask, [], (180, 320, 3), now=1.6), [])
        blocked = np.zeros_like(mask)
        blocked[60:120, 215:260] = 1
        other = PersonInstance(blocked, (215, 60, 260, 120), .95)
        self.assertEqual(detector._owned_hands([moving], mask, [other], (180, 320, 3), now=1.1), [])

    def test_context_preserves_owner_fast_hand_pixels_but_masks_bystanders(self):
        frame = np.full((180, 320, 3), (40, 80, 180), np.uint8)
        mask = np.zeros((180, 320), np.float32)
        mask[:, 60:180] = 1
        other = np.zeros_like(mask)
        other[40:100, 210:250] = 1
        owner = PersonInstance(mask, (60, 0, 180, 180), .95)
        bystander = PersonInstance(other, (210, 40, 250, 100), .95)
        image, rect = target_context_image(frame, owner, [bystander])
        rgb = image.numpy_view()
        # Owner context left of the old matte remains real input.
        self.assertTrue(np.any(rgb[:, 0] != 114))
        x = min(rect[2]-1, 220)-rect[0]
        if 0 <= x < rgb.shape[1]:
            self.assertTrue(np.all(rgb[60-rect[1], x] == 114))

    def test_wrist_support_recovers_owner_hand_without_authorizing_bystander(self):
        detector = MysticGestureRecognizer(Mock(), Mock())
        mask = np.zeros((180, 320), np.float32)
        mask[30:170, 110:210] = 1
        hand = np.full((21, 2), (.22, .5), np.float32)
        detector.body_pose = BodyPose((110, 100), (210, 100), 90., ((70, 90),))
        self.assertEqual(len(detector._owned_hands([hand], mask, [], (180, 320, 3))), 1)
        blocked = np.zeros_like(mask)
        blocked[60:120, 40:95] = 1
        other = PersonInstance(blocked, (40, 60, 95, 120), .95)
        self.assertEqual(detector._owned_hands([hand], mask, [other], (180, 320, 3)), [])
        detector.body_pose = None
        self.assertEqual(detector._owned_hands([hand], mask, [], (180, 320, 3)), [])


if __name__ == "__main__":
    unittest.main()
