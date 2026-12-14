import unittest
from types import SimpleNamespace

import numpy as np
import mediapipe as mp

from local_app.vanish_cam import (
    AppState, MultiViewGestureRecognizer, build_automatic_background,
    live_vanish_composite, recognize_gesture, start_teleport_on_pose, start_vanish_on_gesture,
    teleport_pose_from_landmarks, victory_landmark_score,
)


def hand_points(extended=(True, True, False, False)):
    points = np.zeros((21, 3))
    for base, x, opened, spread in zip(
        (5, 9, 13, 17), (-0.45, 0.0, 0.4, 0.75), extended, (-0.35, 0.25, 0.0, 0.0)
    ):
        if opened:
            points[base : base + 4] = [
                (x, 1.0, 0.0), (x + spread * 0.45, 1.7, 0.0),
                (x + spread * 0.75, 2.15, 0.0), (x + spread, 2.5, 0.0),
            ]
        else:
            points[base : base + 4] = [
                (x, 1.0, 0.0), (x, 1.5, 0.2),
                (x, 1.3, 0.5), (x, 0.95, 0.3),
            ]
    return points


def landmarks(points):
    return [SimpleNamespace(x=x, y=y, z=z) for x, y, z in points]


def teleport_hand_points():
    points = np.zeros((21, 3), dtype=np.float32)
    points[0] = (50, 72, 0)
    points[5:9] = ((30, 50, 0), (35, 40, 0), (40, 30, 0), (46, 20, 0))
    points[9:13] = ((45, 50, 0), (48, 40, 0), (51, 30, 0), (54, 20, 0))
    points[13:17] = ((58, 50, 0), (64, 47, 0), (63, 55, 0), (59, 52, 0))
    points[17:21] = ((70, 50, 0), (76, 47, 0), (75, 55, 0), (71, 52, 0))
    return points / 100


class VictoryGestureTests(unittest.TestCase):
    def test_victory_with_back_palm_rotation_mirror_and_scale(self):
        points = hand_points()
        for angle in (0.0, 0.7, 1.57, 2.6, np.pi):
            c, s = np.cos(angle), np.sin(angle)
            rotation = np.array(((c, -s, 0), (s, c, 0), (0, 0, 1)))
            tilt = np.array(((1, 0, 0), (0, c, -s), (0, s, c)))
            for mirror in (1, -1):
                for scale in (0.02, 1.0, 100.0):
                    with self.subTest(angle=angle, mirror=mirror, scale=scale):
                        transformed = points @ rotation @ tilt
                        transformed[:, 0] *= mirror
                        transformed = transformed * scale + (0.5, 0.3, 0.1)
                        self.assertGreater(victory_landmark_score(transformed), 0.62)

    def test_other_gestures_do_not_trigger(self):
        for fingers in (
            (False, False, False, False),  # Pugno.
            (True, True, True, True),  # Palmo aperto.
            (True, False, False, False),  # Solo indice.
            (True, False, False, True),  # Corna.
            (True, True, True, False),  # Tre dita.
        ):
            with self.subTest(fingers=fingers):
                self.assertEqual(victory_landmark_score(hand_points(fingers)), 0.0)

    def test_invalid_or_degenerate_landmarks(self):
        for points in (np.zeros((21, 3)), np.zeros((20, 3)), np.full((21, 3), np.nan)):
            self.assertEqual(victory_landmark_score(points), 0.0)

    def test_landmarks_trigger_without_classifier_category(self):
        result = SimpleNamespace(
            hand_world_landmarks=[landmarks(hand_points())], hand_landmarks=[], gestures=[]
        )
        recognizer = SimpleNamespace(recognize_for_video=lambda image, timestamp: result)
        name, score = recognize_gesture(recognizer, None, 1000)
        self.assertEqual(name, "Victory")
        self.assertGreater(score, 0.62)

    def test_normalized_landmark_fallback_handles_video_aspect_ratio(self):
        image = SimpleNamespace(width=960, height=540)
        points = hand_points() * 40 + (480, 200, 0)
        normalized = points / (image.width, image.height, image.width)
        result = SimpleNamespace(
            hand_world_landmarks=[], hand_landmarks=[landmarks(normalized)], gestures=[]
        )
        recognizer = SimpleNamespace(recognize_for_video=lambda image, timestamp: result)
        self.assertEqual(recognize_gesture(recognizer, image, 1000)[0], "Victory")

    def test_existing_classifier_still_works(self):
        result = SimpleNamespace(
            hand_world_landmarks=[], hand_landmarks=[],
            gestures=[[SimpleNamespace(category_name="Victory", score=0.9)]],
        )
        recognizer = SimpleNamespace(recognize_for_video=lambda image, timestamp: result)
        self.assertEqual(recognize_gesture(recognizer, None, 1000), ("Victory", 0.9))

    def test_thumbs_up_and_open_palm_trigger_normal_vanish(self):
        for name in ("Thumb_Up", "Open_Palm"):
            with self.subTest(name=name):
                result = SimpleNamespace(
                    hand_world_landmarks=[], hand_landmarks=[],
                    gestures=[[SimpleNamespace(category_name=name, score=0.9)]],
                )
                recognizer = SimpleNamespace(
                    recognize_for_video=lambda image, timestamp: result
                )
                self.assertEqual(recognize_gesture(recognizer, None, 1000), (name, 0.9))

    def test_occluded_folded_fingers_can_appear_short_and_straight(self):
        points = hand_points()
        for base in (13, 17):
            points[base : base + 4] = [
                (0.4, 1.0, 0.0), (0.4, 1.1, 0.0),
                (0.4, 1.2, 0.0), (0.4, 1.3, 0.0),
            ]
        self.assertGreater(victory_landmark_score(points), 0.62)

    def test_hidden_fingers_with_coincident_landmarks(self):
        points = hand_points()
        points[13:16] = points[13]
        points[16] = points[13]
        points[17:20] = points[17]
        points[20] = points[17]
        self.assertGreater(victory_landmark_score(points), 0.62)

    def test_visible_geometry_is_used_even_with_inaccurate_world_landmarks(self):
        image = SimpleNamespace(width=960, height=540)
        points = hand_points() * 40 + (480, 200, 0)
        world = hand_points()
        world[8] = world[6]
        self.assertEqual(victory_landmark_score(world), 0.0)
        result = SimpleNamespace(
            hand_world_landmarks=[landmarks(world)],
            hand_landmarks=[landmarks(points / (960, 540, 960))], gestures=[],
        )
        recognizer = SimpleNamespace(recognize_for_video=lambda image, timestamp: result)
        self.assertEqual(recognize_gesture(recognizer, image, 1000)[0], "Victory")

    def test_diagnostics_distinguish_missing_hand_and_rejected_gesture(self):
        for hands, expected in (([], "No_Hand"), ([landmarks(hand_points((False,) * 4))], "Hand_Detected")):
            result = SimpleNamespace(hand_world_landmarks=hands, hand_landmarks=[], gestures=[])
            recognizer = SimpleNamespace(recognize_for_video=lambda image, timestamp: result)
            self.assertEqual(recognize_gesture(recognizer, None, 1000)[0], expected)


class ImmediateAnimationTests(unittest.TestCase):
    def test_first_recognized_v_starts_animation_immediately(self):
        state = AppState(phase="ready")
        self.assertTrue(start_vanish_on_gesture(state, "Victory", 0.9, 12.5))
        self.assertEqual(state.phase, "vanishing")
        self.assertEqual(state.vanish_started, 12.5)

    def test_other_or_weak_gestures_do_not_vanish(self):
        for name, score in (("No_Hand", 0.0), ("Hand_Detected", 0.0), ("Victory", 0.61)):
            with self.subTest(name=name, score=score):
                state = AppState(phase="ready")
                self.assertFalse(start_vanish_on_gesture(state, name, score, 12.5))
                self.assertEqual(state.phase, "ready")
                self.assertIsNone(state.vanish_started)

    def test_thumbs_up_and_open_palm_start_animation(self):
        for name in ("Thumb_Up", "Open_Palm"):
            with self.subTest(name=name):
                state = AppState(phase="ready")
                self.assertTrue(start_vanish_on_gesture(state, name, 0.9, 12.5))
                self.assertEqual(state.phase, "vanishing")
                self.assertEqual(state.vanish_started, 12.5)

    def test_only_ready_phase_responds(self):
        for phase in ("calibrating", "vanishing", "vanished"):
            state = AppState(phase=phase)
            self.assertFalse(start_vanish_on_gesture(state, "Victory", 0.9, 12.5))
            self.assertEqual(state.phase, phase)


class TeleportGestureTests(unittest.TestCase):
    def test_two_close_fingers_at_forehead_match_teleport_pose(self):
        self.assertTrue(
            teleport_pose_from_landmarks(
                landmarks(teleport_hand_points()), (50, 20), 60, 100, 100
            )
        )

    def test_two_fingers_away_from_forehead_do_not_match(self):
        self.assertFalse(
            teleport_pose_from_landmarks(
                landmarks(teleport_hand_points()), (50, 85), 60, 100, 100
            )
        )

    def test_partly_occluded_fingers_at_forehead_still_match(self):
        points = teleport_hand_points() * 100
        # When fingertips touch the forehead, the hand model can estimate them
        # farther apart than they appear in the camera image.
        points[8, 0] = 32
        points[12, 0] = 68
        self.assertTrue(
            teleport_pose_from_landmarks(
                landmarks(points / 100), (50, 20), 60, 100, 100
            )
        )

    def test_holding_then_releasing_the_pose_toggles_teleport(self):
        state = AppState(phase="ready")
        self.assertFalse(start_teleport_on_pose(state, True, 10.0))
        self.assertFalse(start_teleport_on_pose(state, True, 10.9))
        self.assertTrue(start_teleport_on_pose(state, True, 11.0))
        self.assertEqual(state.phase, "teleport_vanishing")
        self.assertFalse(start_teleport_on_pose(state, True, 12.0))
        self.assertFalse(start_teleport_on_pose(state, False, 12.1))
        state.phase = "vanished"
        self.assertFalse(start_teleport_on_pose(state, True, 13.0))
        self.assertTrue(start_teleport_on_pose(state, True, 14.0))
        self.assertEqual(state.phase, "teleport_appearing")


class AutomaticBackgroundTests(unittest.TestCase):
    def test_uses_revealed_background_pixels_from_multiple_frames(self):
        background = np.full((40, 60, 3), (36, 84, 132), dtype=np.uint8)
        first = background.copy()
        second = background.copy()
        first[10:30, 8:28] = (0, 0, 255)
        second[10:30, 32:52] = (0, 0, 255)
        first_mask = np.zeros((40, 60), dtype=np.float32)
        second_mask = np.zeros((40, 60), dtype=np.float32)
        first_mask[10:30, 8:28] = 1.0
        second_mask[10:30, 32:52] = 1.0

        result = build_automatic_background(
            [first, second], [first_mask, second_mask]
        )

        self.assertEqual(result.dtype, np.uint8)
        self.assertEqual(result.shape, background.shape)
        self.assertTrue(np.array_equal(result, background))

    def test_inpaints_an_area_covered_in_every_frame(self):
        frame = np.full((40, 60, 3), (50, 100, 150), dtype=np.uint8)
        frame[12:28, 22:38] = (0, 0, 255)
        mask = np.zeros((40, 60), dtype=np.float32)
        mask[12:28, 22:38] = 1.0

        result = build_automatic_background([frame], [mask])

        self.assertEqual(result.dtype, np.uint8)
        self.assertEqual(result.shape, frame.shape)
        self.assertFalse(np.any(np.all(result[16:24, 26:34] == (0, 0, 255), axis=2)))


class LiveVanishTests(unittest.TestCase):
    def test_keeps_the_room_live_outside_the_current_person_mask(self):
        background = np.full((80, 100, 3), (12, 34, 56), dtype=np.uint8)
        live_frame = np.full((80, 100, 3), (180, 140, 100), dtype=np.uint8)
        mask = np.zeros((80, 100), dtype=np.float32)
        mask[28:52, 38:62] = 1.0

        result = live_vanish_composite(live_frame, background, mask)

        # A moving object elsewhere in the room remains live.
        np.testing.assert_array_equal(result[5, 5], live_frame[5, 5])
        # The person is replaced by clean background. The matte around it is
        # intentionally feathered, so it blends instead of leaving a hard edge.
        np.testing.assert_array_equal(result[40, 50], background[40, 50])
        self.assertLess(
            np.linalg.norm(result[25, 50].astype(float) - background[25, 50]),
            np.linalg.norm(live_frame[25, 50].astype(float) - background[25, 50]),
        )

    def test_rejects_incompatible_frame_dimensions(self):
        frame = np.zeros((20, 30, 3), dtype=np.uint8)
        background = np.zeros((20, 31, 3), dtype=np.uint8)
        mask = np.zeros((20, 30), dtype=np.float32)
        with self.assertRaisesRegex(ValueError, "same dimensions"):
            live_vanish_composite(frame, background, mask)


class MultiViewTests(unittest.TestCase):
    def setUp(self):
        self.empty = SimpleNamespace(hand_world_landmarks=[], hand_landmarks=[], gestures=[])
        self.victory = SimpleNamespace(
            hand_world_landmarks=[], hand_landmarks=[],
            gestures=[[SimpleNamespace(category_name="Victory", score=0.9)]],
        )
        self.image = mp.Image(
            image_format=mp.ImageFormat.SRGB, data=np.zeros((32, 48, 3), dtype=np.uint8)
        )

    def test_rotated_detection_and_preferred_view_are_used(self):
        calls = []

        def recognize(image):
            calls.append((image.width, image.height))
            return self.victory if image.width == 32 else self.empty

        detector = MultiViewGestureRecognizer(
            SimpleNamespace(recognize_for_video=lambda image, timestamp: self.empty),
            SimpleNamespace(recognize=recognize),
        )
        self.assertEqual(recognize_gesture(detector, self.image, 1000)[0], "Victory")
        self.assertEqual(calls, [(48, 32), (32, 48)])
        self.assertEqual(detector.preferred_rotation, 1)
        calls.clear()
        self.assertEqual(recognize_gesture(detector, self.image, 1140)[0], "Victory")
        self.assertEqual(calls, [(32, 48)])

    def test_failed_search_is_throttled_without_reusing_old_positive(self):
        calls = []
        alternate = SimpleNamespace(recognize=lambda image: calls.append(image) or self.empty)
        detector = MultiViewGestureRecognizer(
            SimpleNamespace(recognize_for_video=lambda image, timestamp: self.empty), alternate
        )
        self.assertEqual(recognize_gesture(detector, self.image, 1000)[0], "No_Hand")
        self.assertEqual(len(calls), 3)  # Work is bounded per frame.
        recognize_gesture(detector, self.image, 1100)
        self.assertEqual(len(calls), 3)  # Retry cooldown.
        recognize_gesture(detector, self.image, 1140)
        self.assertEqual(len(calls), 6)  # Continue searching on a later frame.
        alternate.recognize = lambda image: self.victory
        self.assertEqual(recognize_gesture(detector, self.image, 1420)[0], "Victory")
        alternate.recognize = lambda image: self.empty
        self.assertEqual(recognize_gesture(detector, self.image, 1560)[0], "No_Hand")

    def test_primary_victory_avoids_extra_inference(self):
        calls = []
        detector = MultiViewGestureRecognizer(
            SimpleNamespace(recognize_for_video=lambda image, timestamp: self.victory),
            SimpleNamespace(recognize=lambda image: calls.append(image) or self.empty),
        )
        self.assertEqual(recognize_gesture(detector, self.image, 1000)[0], "Victory")
        self.assertEqual(calls, [])

    def test_lower_hand_crop_recovers_a_small_sideways_v(self):
        calls = []

        def recognize(image):
            calls.append((image.width, image.height))
            return self.victory if (image.width, image.height) == (37, 24) else self.empty

        detector = MultiViewGestureRecognizer(
            SimpleNamespace(recognize_for_video=lambda image, timestamp: self.empty),
            SimpleNamespace(recognize=recognize),
        )
        self.assertEqual(recognize_gesture(detector, self.image, 1000)[0], "No_Hand")
        self.assertEqual(recognize_gesture(detector, self.image, 1140)[0], "Victory")
        self.assertEqual(detector.preferred_crop, "lower_left")
        self.assertEqual(detector.preferred_rotation, 0)
        calls.clear()
        self.assertEqual(recognize_gesture(detector, self.image, 1280)[0], "Victory")
        self.assertEqual(calls, [(37, 24)])


if __name__ == "__main__":
    unittest.main()
