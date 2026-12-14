"""Deterministic safety/quality tests without a camera, network or virtual driver."""
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from local_app import vanish_cam as effects
from local_app.background import BackgroundState, BackgroundManager, SceneGuard, build_background, image_background
from local_app.camera_io import LatestSlot, VirtualOutput
from local_app.gestures import target_image, filter_owned_result
from local_app.matte import MatteRefiner, replace_region
from local_app.person_instances import PersonInstance, preprocess, decode
from local_app.pipeline import Pipeline
from local_app.settings import Settings, load_settings, save_settings
from local_app.target_tracker import TargetTracker
from local_app.desktop_worker import DesktopWorker
from local_app.pipeline import OutputFrame


def person(box, shape=(180, 320), color=None):
    mask = np.zeros(shape, np.float32)
    x1, y1, x2, y2 = box
    mask[y1:y2, x1:x2] = 1
    return PersonInstance(mask, box, .95)


def scene(people, colors=None):
    frame = np.full((180, 320, 3), 85, np.uint8)
    for p, color in zip(people, colors or [(20, 80, 200)] * len(people)):
        frame[p.mask > .5] = color
    return frame


class BackgroundTests(unittest.TestCase):
    def test_full_foreground_never_becomes_a_clean_plate(self):
        frame = np.full((40, 60, 3), 120, np.uint8)
        with self.assertRaises(ValueError):
            build_background([frame], [np.ones((40, 60), np.float32)])

    def test_provenance_distinguishes_inpainted_pixels(self):
        p = person((100, 40, 160, 150))
        state = build_background([scene([p])], [p.mask])
        self.assertTrue(state.observed[5, 5])
        self.assertFalse(state.observed[80, 120])
        self.assertLess(state.observed_fraction, 1)
        self.assertFalse(np.array_equal(state.image[80, 120], (20, 80, 200)))

    def test_median_rejects_a_transient_object(self):
        frames = [np.full((40, 60, 3), 60, np.uint8) for _ in range(3)]
        frames[1][10:15, 10:15] = 255
        state = build_background(frames, [np.zeros((40, 60), np.float32)] * 3)
        self.assertTrue((state.image == 60).all())

    def test_learning_excludes_every_person_and_learns_revealed_pixels(self):
        p, q = person((20, 20, 70, 150)), person((220, 20, 270, 150))
        manager = BackgroundManager()
        manager.install(BackgroundState(np.full((180, 320, 3), 10, np.uint8), np.zeros((180, 320), bool)))
        for _ in range(6):
            manager.update(scene([p, q]), np.maximum(p.mask, q.mask))
        self.assertTrue(manager.state.observed[5, 5])
        self.assertFalse(manager.state.observed[60, 30])
        self.assertFalse(manager.state.observed[60, 240])
        for _ in range(6):
            manager.update(scene([q]), q.mask)
        self.assertTrue(manager.state.observed[60, 30])
        self.assertEqual(manager.state.image[60, 30, 0], 85)

    def test_import_keeps_aspect_and_supports_unicode(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "phòng.png"
            image = np.full((80, 160, 3), 90, np.uint8)
            ok, encoded = cv2.imencode(".png", image)
            self.assertTrue(ok)
            encoded.tofile(str(path))
            state = image_background(path, (180, 320, 3))
            self.assertEqual(state.image.shape, (180, 320, 3))
            self.assertEqual(state.source, "image")

    def test_global_camera_translation_invalidates_but_foreground_motion_does_not(self):
        rng = np.random.default_rng(8)
        frame = rng.integers(0, 255, (180, 320, 3), np.uint8)
        guard = SceneGuard()
        zero = np.zeros((180, 320), np.float32)
        self.assertFalse(guard.check(frame, zero, now=0))
        moved = cv2.warpAffine(frame, np.float32([[1, 0, 7], [0, 1, 4]]), (320, 180))
        reasons = [guard.check(moved, zero, now=t) for t in (.1, .25, .4)]
        self.assertTrue(any("Camera" in reason for reason in reasons))
        guard.reset()
        p = person((80, 10, 220, 170))
        guard.check(frame, p.mask)
        changed = frame.copy()
        changed[p.mask > .5] = 220
        self.assertFalse(guard.check(changed, p.mask))

    def test_large_light_change_invalidates(self):
        guard = SceneGuard()
        zero = np.zeros((180, 320), np.float32)
        guard.check(np.full((180, 320, 3), 60, np.uint8), zero)
        reason = ""
        for _ in range(3):
            reason = guard.check(np.full((180, 320, 3), 120, np.uint8), zero)
        self.assertIn("Ánh sáng", reason)


class TrackerTests(unittest.TestCase):
    def test_order_changes_do_not_switch_target(self):
        a, b = person((20, 20, 80, 160)), person((220, 20, 280, 160))
        frame = scene([a, b], [(0, 0, 200), (200, 0, 0)])
        tracker = TargetTracker()
        self.assertTrue(tracker.select([a, b], frame, 50, 80, 1))
        self.assertIs(tracker.update([b, a], frame, 1.1), a)

    def test_crossing_clears_selection_and_never_auto_reacquires(self):
        a, b = person((20, 20, 100, 160)), person((220, 20, 280, 160))
        tracker = TargetTracker()
        tracker.select([a, b], scene([a, b]), 50, 80, 1)
        overlapping = person((70, 20, 150, 160))
        self.assertIsNone(tracker.update([a, overlapping], scene([a, overlapping]), 1.1))
        self.assertEqual(tracker.state, "UNCERTAIN")
        self.assertIsNone(tracker.update([a, b], scene([a, b]), 1.2))

    def test_exit_does_not_select_the_remaining_person(self):
        a, b = person((20, 20, 80, 160)), person((220, 20, 280, 160))
        tracker = TargetTracker()
        tracker.select([a, b], scene([a, b]), 50, 80, 1)
        self.assertIsNone(tracker.update([b], scene([b]), 1.1))
        self.assertEqual(tracker.state, "LOST")

    def test_same_location_different_appearance_is_rejected(self):
        a = person((20, 20, 80, 160))
        tracker = TargetTracker()
        tracker.select([a], scene([a], [(0, 0, 200)]), 50, 80, 1)
        self.assertIsNone(tracker.update([a], scene([a], [(200, 0, 0)]), 1.1))

    def test_timeout_and_ambiguous_click_fail_open(self):
        a = person((20, 20, 80, 160))
        tracker = TargetTracker()
        self.assertFalse(tracker.select([a, a], scene([a]), 50, 80, 1))
        tracker.select([a], scene([a]), 50, 80, 1)
        self.assertIsNone(tracker.update([a], scene([a]), 2))


class RenderingTests(unittest.TestCase):
    def test_dissolve_preserves_live_room_at_every_progress(self):
        frame = np.full((180, 320, 3), 180, np.uint8)
        background = np.full_like(frame, 40)
        p = person((120, 30, 180, 150))
        field, noise = effects.make_dissolve_fields(180, 320)
        for progress in (0, .2, .7, 1):
            output = effects.apply_dissolve(frame, background, p.mask, progress, field, noise)
            np.testing.assert_array_equal(output[0:10], frame[0:10])
        np.testing.assert_array_equal(output[80, 150], background[80, 150])

    def test_teleport_and_naruto_keep_room_live(self):
        frame, bg = np.full((180, 320, 3), 180, np.uint8), np.full((180, 320, 3), 40, np.uint8)
        p = person((120, 30, 180, 150))
        field, noise = effects.make_dissolve_fields(180, 320)
        for progress in (.2, .7, 1):
            output = effects.render_teleport(frame, bg, p.mask, progress, True, field, noise)
            np.testing.assert_array_equal(output[0, 0], frame[0, 0])
        sprite = effects.load_log()
        for age in (.04, .5, 2):
            output = effects.render_substitution(frame, bg, p.mask, sprite, (160, 90, 40), age)
            np.testing.assert_array_equal(output[0, 0], frame[0, 0])

    def test_matte_has_opaque_core_and_protects_bystanders(self):
        a, b = person((80, 30, 160, 150)), person((155, 30, 200, 150))
        frame = scene([a, b])
        alpha = MatteRefiner().refine(frame, a.mask, b.mask)
        self.assertEqual(alpha[80, 100], 1)
        self.assertTrue((alpha[b.mask > .5] == 0).all())

    def test_motion_history_does_not_leave_old_silhouette(self):
        refiner = MatteRefiner()
        a, b = person((20, 20, 80, 160)), person((180, 20, 240, 160))
        refiner.refine(scene([a]), a.mask)
        moved = refiner.refine(scene([b]), b.mask)
        self.assertEqual(moved[80, 50], 0)
        self.assertEqual(moved[80, 210], 1)

    def test_gesture_image_contains_no_bystander_pixels(self):
        a, b = person((20, 20, 80, 160)), person((85, 20, 110, 160))
        frame = scene([a, b], [(0, 0, 200), (200, 0, 0)])
        image = target_image(frame, a, [b])  # Keep the MediaPipe buffer owner alive.
        rgb = image.numpy_view()
        self.assertFalse(np.any(np.all(rgb == (0, 0, 200), axis=2)))
        self.assertTrue(np.any(np.all(rgb == (200, 0, 0), axis=2)))

    def test_neutralized_bystander_or_stale_hand_cannot_authorize_a_gesture(self):
        image = effects.mp.Image(image_format=effects.mp.ImageFormat.SRGB,
                                 data=np.full((100, 100, 3), 114, np.uint8))
        hand = [SimpleNamespace(x=.5, y=.5, z=0) for _ in range(21)]
        result = SimpleNamespace(hand_landmarks=[hand], hand_world_landmarks=[hand],
                                 gestures=[[SimpleNamespace(category_name="Open_Palm", score=.99)]])
        filtered = filter_owned_result(image, result)
        self.assertEqual(filtered.hand_landmarks, [])
        self.assertEqual(filtered.gestures, [])
        detector = effects.MultiViewGestureRecognizer(
            SimpleNamespace(recognize_for_video=lambda image, t: result),
            SimpleNamespace(recognize=lambda image: result))
        detector.ownership_required = True
        self.assertEqual(detector.recognize_gesture(image, 1000)[0], "No_Hand")

    def test_mixed_owner_hands_are_not_retained_as_a_pair(self):
        rgb = np.full((100, 100, 3), 114, np.uint8)
        rgb[:, :60] = (200, 70, 10)
        image = effects.mp.Image(image_format=effects.mp.ImageFormat.SRGB, data=rgb)
        owned = [SimpleNamespace(x=.3, y=.5, z=0) for _ in range(21)]
        other = [SimpleNamespace(x=.9, y=.5, z=0) for _ in range(21)]
        result = SimpleNamespace(hand_landmarks=[owned, other], hand_world_landmarks=[], gestures=[])
        self.assertEqual(len(filter_owned_result(image, result).hand_landmarks), 1)


class PipelineTests(unittest.TestCase):
    def pipeline(self, mode="normal"):
        settings = Settings(mode=mode)
        pipeline = Pipeline(settings, Mock(), Mock(), clock=lambda: 1)
        pipeline.shape = (180, 320, 3)
        pipeline.field, pipeline.noise = effects.make_dissolve_fields(180, 320)
        pipeline.background.install(BackgroundState(np.full((180, 320, 3), 30, np.uint8), np.ones((180, 320), bool), "empty"))
        pipeline._gesture = Mock()
        pipeline._background_mask = lambda frame, union, timestamp, now: union
        return pipeline

    def test_manual_trigger_requires_selection_and_valid_plate(self):
        pipeline = self.pipeline()
        self.assertFalse(pipeline.vanish())
        a = person((30, 20, 100, 160))
        frame = scene([a])
        pipeline.select([a], frame, 60, 80, 1)
        pipeline.background.invalidate("moved")
        self.assertFalse(pipeline.vanish())

    def test_teleport_audio_follows_one_accepted_disappearance_not_each_held_pose(self):
        pipeline = self.pipeline("teleport")
        pipeline.sound = Mock()
        a = person((30, 20, 100, 160))
        frame = scene([a])
        self.assertFalse(pipeline.vanish(1))
        pipeline.sound.play.assert_not_called()
        pipeline.select([a], frame, 60, 80, 1)
        pipeline._gesture = Pipeline._gesture.__get__(pipeline, Pipeline)
        pipeline.recognizer.recognize_teleport.return_value = True
        for now in (2, 2.2, 2.4, 2.6, 2.8, 3, 3.2, 3.5):
            pipeline._gesture(frame, a, [], now, round(now*1000))
        self.assertEqual(pipeline.phase, "vanishing")
        pipeline.sound.play.assert_not_called()
        pipeline.tracker.last_at = 3.5
        pipeline.process(frame, [a], 3.5, 3501, now=3.5)
        pipeline.sound.play.assert_called_once()
        self.assertFalse(pipeline.vanish(3.6))
        pipeline.phase = "vanished"
        pipeline._gesture(frame, a, [], 4, 4000)
        pipeline.recognizer.recognize_teleport.return_value = False
        pipeline.recognizer.last_hand_count = 1
        pipeline.recognizer.last_near_forehead = False
        for now in (4.2, 4.4, 4.6):
            pipeline._gesture(frame, a, [], now, round(now*1000))
        pipeline.recognizer.recognize_teleport.return_value = True
        for now in (5, 5.2, 5.4, 5.6, 5.8, 6):
            pipeline._gesture(frame, a, [], now, round(now*1000))
        self.assertEqual(pipeline.phase, "appearing")
        pipeline.sound.play.assert_called_once()
        pipeline.reveal()
        self.assertTrue(pipeline.vanish(7))  # Same sound for the desktop button.
        pipeline.tracker.last_at = 7.05
        pipeline.process(frame, [a], 7.05, 7050, now=7.05)
        self.assertEqual(pipeline.sound.play.call_count, 2)

    def test_void_audio_starts_with_the_first_rendered_portal_frame(self):
        pipeline = self.pipeline("void")
        pipeline.sound = Mock()
        a = person((30, 20, 100, 160))
        frame = scene([a])
        pipeline.select([a], frame, 60, 80, 1.)
        self.assertTrue(pipeline.vanish(1.))
        pipeline.sound.play.assert_not_called()
        pipeline.process(frame, [a], 1.1, 1100, now=1.1)
        pipeline.sound.play.assert_called_once()
        pipeline.process(frame, [a], 1.2, 1200, now=1.2)
        pipeline.sound.play.assert_called_once()

    def test_missing_image_is_not_reported_as_camera_motion(self):
        pipeline = self.pipeline("naruto")
        pipeline.settings.background_source = "image"
        pipeline.settings.background_path = ""
        pipeline.prepare()
        a = person((30, 20, 100, 160))
        frame = scene([a])
        pipeline.process(frame, [a], 1, 1000, now=1)
        self.assertIn("Chưa chọn ảnh", pipeline.message)
        pipeline.scene.check = Mock(return_value="Camera đã di chuyển")
        output = pipeline.process(frame, [a], 1.1, 1100, now=1.1)
        pipeline.scene.check.assert_not_called()
        self.assertIn("Chưa chọn ảnh", pipeline.message)
        self.assertFalse(pipeline.can_hide())
        np.testing.assert_array_equal(output.image, frame)

    def test_selection_without_background_explains_the_missing_step(self):
        pipeline = self.pipeline()
        pipeline.background.state = None
        pipeline.settings.background_source = "image"
        pipeline.settings.background_path = ""
        a = person((30, 20, 100, 160))
        self.assertFalse(pipeline.select([a], scene([a]), 60, 80, 1))
        self.assertNotEqual(pipeline.tracker.state, "LOCKED")
        self.assertIn("nền", pipeline.message)

    def test_single_person_selection_requires_exactly_one_target(self):
        pipeline = self.pipeline()
        a, b = person((30, 20, 100, 160)), person((230, 20, 290, 160))
        self.assertFalse(pipeline.select_only([a, b], scene([a, b]), 1))
        self.assertNotEqual(pipeline.tracker.state, "LOCKED")
        self.assertTrue(pipeline.select_only([a], scene([a]), 1))
        self.assertTrue(pipeline.can_hide())

    def test_automatic_recovery_then_explicit_selection_enables_manual_effect(self):
        pipeline = self.pipeline("naruto")
        pipeline.background.state = None
        pipeline.settings.background_source = "image"
        pipeline.settings.background_path = ""
        a = person((30, 20, 100, 160))
        frame = scene([a])
        pipeline.prepare("automatic")
        for i, now in enumerate((1, 1.4, 1.8, 2.3)):
            pipeline.process(frame, [a], now, 1000 + i * 400, now=now)
        self.assertFalse(pipeline.calibrating)
        self.assertTrue(pipeline.background.state.valid)
        self.assertFalse(pipeline.can_hide(), "Wait for stable observations after background calibration")
        self.assertTrue(pipeline.select([a], frame, 60, 80, 2.3))
        self.assertTrue(pipeline.vanish(2.3))
        output = pipeline.process(frame, [a], 2.4, 2400, now=2.4)
        self.assertEqual(pipeline.phase, "vanishing")
        self.assertFalse(np.array_equal(output.image, frame))

    def test_two_people_only_target_is_hidden_in_all_modes(self):
        a, b = person((30, 20, 100, 160)), person((230, 20, 290, 160))
        frame = scene([a, b], [(0, 0, 200), (200, 0, 0)])
        for mode in ("normal", "naruto", "teleport"):
            pipeline = self.pipeline(mode)
            pipeline.select([a, b], frame, 60, 80, 1)
            pipeline.phase = "vanished"
            output = pipeline.process(frame, [b, a], 1, 1, now=1.1)
            np.testing.assert_array_equal(output.image[b.mask > .5], frame[b.mask > .5])
            np.testing.assert_array_equal(output.image[80, 60], (30, 30, 30))

    def test_mystic_modes_render_then_finish_with_only_the_clean_room(self):
        a = person((30, 20, 100, 160))
        frame = scene([a])
        for mode in ("cloak", "void"):
            with self.subTest(mode=mode):
                pipeline = self.pipeline(mode)
                pipeline.select([a], frame, 60, 80, 1.)
                self.assertTrue(pipeline.vanish(1.))
                duration = getattr(pipeline.settings, f"{mode}_seconds")
                # Keep detector observations fresh while placing the visual
                # clock halfway through the effect.
                middle_at = 1.1
                pipeline.started = middle_at-duration*.55
                middle = pipeline.process(frame, [a], middle_at, round(middle_at*1000), now=middle_at)
                self.assertIsNotNone(pipeline.magic)
                self.assertFalse(np.array_equal(middle.image, frame))
                end_at = 1.2
                pipeline.started = end_at-duration-.02
                finished = pipeline.process(frame, [a], end_at, round(end_at*1000), now=end_at)
                self.assertEqual(pipeline.phase, "vanished")
                np.testing.assert_array_equal(finished.image[a.mask > .5],
                                              np.full((int((a.mask > .5).sum()), 3), 30, np.uint8))

    def test_lost_tracking_reveals_and_resets_gesture_hold(self):
        a, b = person((30, 20, 100, 160)), person((230, 20, 290, 160))
        pipeline = self.pipeline("teleport")
        pipeline.select([a, b], scene([a, b]), 60, 80, 1)
        pipeline.phase, pipeline.hold_at = "vanished", .2
        output = pipeline.process(scene([b]), [b], 1, 1, now=1.1)
        np.testing.assert_array_equal(output.image, scene([b]))
        self.assertIsNone(pipeline.hold_at)
        self.assertEqual(pipeline.phase, "ready")

    def test_stale_result_cannot_hide_or_trigger(self):
        a = person((30, 20, 100, 160))
        pipeline = self.pipeline()
        pipeline.select([a], scene([a]), 60, 80, 1)
        pipeline.phase = "vanished"
        output = pipeline.process(scene([a]), [a], .5, 1, now=1.1)
        np.testing.assert_array_equal(output.image, scene([a]))
        pipeline._gesture.assert_not_called()


class ModelAdapterTests(unittest.TestCase):
    def test_preprocess_is_bgr_and_aspect_preserving(self):
        frame = np.full((540, 960, 3), (10, 20, 30), np.uint8)
        tensor, scale, nw, nh = preprocess(frame)
        self.assertEqual(tensor.shape, (1, 3, 640, 640))
        self.assertEqual((nw, nh), (640, 360))
        np.testing.assert_allclose(tensor[0, :, 0, 0], (np.array([10, 20, 30]) - (103.53, 116.28, 123.675)) / (57.375, 57.12, 58.395), atol=1e-6)

    def test_decode_filters_nonpeople_and_duplicate_masks(self):
        dets = np.array([[[20, 20, 100, 160, .9], [20, 20, 100, 160, .8], [200, 20, 280, 160, .9]]], np.float32)
        labels = np.array([[0, 0, 2]])
        masks = np.zeros((1, 3, 640, 640), np.float32)
        masks[0, :2, 20:160, 20:100] = 1
        masks[0, 2, 20:160, 200:280] = 1
        decoded = decode(dets, labels, masks, (640, 640, 3), 1, 640, 640)
        self.assertEqual(len(decoded), 1)
        self.assertEqual(decoded[0].box, (20, 20, 100, 160))


class PreferencesTests(unittest.TestCase):
    def test_roundtrip_and_corrupt_file_fallback(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            save_settings(Settings(camera=2, mode="teleport"), path)
            self.assertEqual(load_settings(path).camera, 2)
            self.assertNotIn("identity", path.read_text())
            path.write_text("broken", encoding="utf-8")
            self.assertEqual(load_settings(path), Settings())

    def test_invalid_numbers_and_version_are_rejected(self):
        for settings in (Settings(fps=float("nan")), Settings(camera=-1), Settings(version=99), Settings(mirror="yes")):
            with self.assertRaises(ValueError):
                settings.validate()


class TransportTests(unittest.TestCase):
    def test_latest_slot_is_bounded(self):
        slot = LatestSlot()
        for i in range(100):
            slot.put(i)
        self.assertEqual(slot.get(), 99)

    def test_sender_uses_rendered_frame_and_closes_on_error(self):
        camera = Mock(device="OBS Virtual Camera")
        options = SimpleNamespace(virtual_camera=True, virtual_backend=None, virtual_device=None, fps=30)
        sender = Mock(side_effect=RuntimeError("send failed"))
        output = VirtualOutput(lambda *a: camera, sender, options, 320, 180)
        output.run()
        camera.close.assert_called_once()
        self.assertIn("send failed", output.error)

    def test_paced_sender_uses_the_exact_rendered_frame(self):
        import time
        camera = Mock(device="OBS Virtual Camera")
        options = SimpleNamespace(virtual_camera=True, virtual_backend=None, virtual_device=None, fps=30)
        rendered = np.full((180, 320, 3), (10, 70, 200), np.uint8)
        sender = Mock()
        output = VirtualOutput(lambda *a: camera, sender, options, 320, 180)
        output.slot.put(OutputFrame(1, time.perf_counter(), time.perf_counter(), rendered))
        sender.side_effect = lambda camera, frame: output.stop()
        output.run()
        self.assertIs(sender.call_args.args[1], rendered)
        camera.close.assert_called_once()


class DesktopWorkerTests(unittest.TestCase):
    def test_delayed_click_is_associated_through_every_intermediate_frame(self):
        worker = DesktopWorker(Settings(), SimpleNamespace())
        pipeline = Pipeline(Settings(), Mock(), Mock())
        a = person((30, 20, 100, 160))
        frame = scene([a])
        pipeline.background.install(BackgroundState(np.full_like(frame, 30), np.ones(frame.shape[:2], bool), "empty"))
        for frame_id, captured_at in ((1, 10), (2, 10.2), (3, 10.4)):
            worker.selection_frames.append((frame_id, captured_at, frame, [a]))
        self.assertTrue(worker.select_preview(pipeline, 1, 10.55))
        self.assertEqual(pipeline.tracker.state, "LOCKED")
        self.assertAlmostEqual(pipeline.tracker.last_at, 10.4)

    def test_delayed_click_cannot_skip_an_intermediate_tracking_loss(self):
        worker = DesktopWorker(Settings(), SimpleNamespace())
        pipeline = Pipeline(Settings(), Mock(), Mock())
        a = person((30, 20, 100, 160))
        frame = scene([a])
        pipeline.background.install(BackgroundState(np.full_like(frame, 30), np.ones(frame.shape[:2], bool), "empty"))
        worker.selection_frames.extend(((1, 10, frame, [a]), (2, 10.2, frame, []), (3, 10.4, frame, [a])))
        self.assertFalse(worker.select_preview(pipeline, 1, 10.55))
        self.assertIsNone(pipeline.tracker.person)
        self.assertNotEqual(pipeline.tracker.state, "LOCKED")

    def test_delayed_click_cannot_skip_an_overlap_or_unsafe_detection(self):
        a = person((30, 20, 100, 160))
        b = person((60, 20, 130, 160))
        frame = scene([a])
        for intermediate in ((2, 10.2, frame, [a, b]), (2, 10.2, frame, [a], False)):
            worker = DesktopWorker(Settings(), SimpleNamespace())
            pipeline = Pipeline(Settings(), Mock(), Mock())
            pipeline.background.install(BackgroundState(np.full_like(frame, 30), np.ones(frame.shape[:2], bool), "empty"))
            worker.selection_frames.extend(((1, 10, frame, [a]), intermediate, (3, 10.4, frame, [a])))
            self.assertFalse(worker.select_preview(pipeline, 1, 10.55))
            self.assertIsNone(pipeline.tracker.person)

    def test_expired_or_unknown_click_never_uses_the_latest_person(self):
        worker = DesktopWorker(Settings(), SimpleNamespace())
        pipeline = Mock()
        frame = scene([])
        a, b = person((30, 20, 100, 160)), person((230, 20, 290, 160))
        worker.selection_frames.append((1, 10, frame, [a]))
        worker.preview.put((OutputFrame(2, 10.5, 10.5, frame), frame, [b], None))
        for frame_id, now in ((1, 10.6), (99, 10.1), (1, 9.9)):
            self.assertFalse(worker.select_preview(pipeline, frame_id, now, (60, 80)))
        pipeline.select.assert_not_called()
        pipeline.select_only.assert_not_called()
        self.assertEqual(pipeline.lose_target.call_count, 3)

    def test_recent_click_retains_the_age_of_its_original_frame(self):
        worker = DesktopWorker(Settings(), SimpleNamespace())
        pipeline = Mock()
        frame = scene([])
        a = person((30, 20, 100, 160))
        worker.selection_frames.append((1, 10, frame, [a]))
        worker.select_preview(pipeline, 1, 10.39, (60, 80))
        self.assertEqual(pipeline.select.call_args.args[-1], 10)

    def test_video_frames_continue_while_inference_is_blocked(self):
        import time
        import threading
        settings = Settings(width=320, height=180, mirror=False)
        worker = DesktopWorker(settings, SimpleNamespace())
        segmenter, recognizer, detector = Mock(), Mock(), Mock()
        entered, release = threading.Event(), threading.Event()
        capture = Mock(error=None, frames=0)
        capture.slot = LatestSlot()
        virtual = Mock(error=None, required=False, status="preview", sent=0, repeated=0)
        virtual.slot = LatestSlot()
        detector.capacity_limited = False
        def detect(current_frame):
            entered.set()
            release.wait(2)
            return []
        detector.detect.side_effect = detect
        with patch("local_app.desktop_worker.InstanceSegmenter", return_value=detector), \
             patch("local_app.desktop_worker.legacy.create_tasks", return_value=(segmenter, recognizer)), \
             patch("local_app.desktop_worker.CapturePump", return_value=capture), \
             patch("local_app.desktop_worker.VirtualOutput", return_value=virtual):
            worker.start()
            try:
                frame = np.full((180, 320, 3), 75, np.uint8)
                capture.slot.put((1, time.perf_counter(), frame.copy()))
                self.assertTrue(entered.wait(1))
                for i in range(2, 12):
                    frame[0, 0, 0] = i
                    capture.frames = i
                    capture.slot.put((i, time.perf_counter(), frame.copy()))
                    time.sleep(.015)
                end = time.perf_counter()+1
                while worker.preview.get()[0].image[0, 0, 0] != 11 and time.perf_counter() < end:
                    time.sleep(.005)
                self.assertGreaterEqual(worker.preview.get()[0].frame_id, 6)
                self.assertEqual(worker.preview.get()[0].image[0, 0, 0], 11)
                self.assertFalse(release.is_set())
            finally:
                worker.stop()
                release.set()
                worker.join(3)
        self.assertFalse(worker.failed)
        self.assertFalse(worker.is_alive())
        detector.close.assert_called_once()

    def test_worker_publishes_identical_clean_output_and_releases_resources(self):
        for mode in ("teleport", "spider", "void"):
            with self.subTest(mode=mode):
                self.verify_worker_publish_and_cleanup(mode)

    def verify_worker_publish_and_cleanup(self, mode):
        import time
        settings = Settings(mode=mode, virtual_camera=True, width=320, height=180)
        args = SimpleNamespace(virtual_backend=None, virtual_device=None, diagnostics=False)
        worker = DesktopWorker(settings, args)
        capture = Mock()
        capture.error = None
        capture.frames = 1
        capture.slot = LatestSlot()
        capture.slot.put((1, time.perf_counter(), np.full((180, 320, 3), 75, np.uint8)))
        virtual = Mock()
        virtual.error = None
        virtual.required = True
        virtual.status = "OBS"
        virtual.sent, virtual.repeated = 0, 0
        virtual.slot = LatestSlot()
        detector, segmenter, recognizer, sound = Mock(), Mock(), Mock(), Mock()
        detector.capacity_limited = False
        detector.detect.side_effect = lambda frame: worker.stop() or []
        with patch("local_app.desktop_worker.InstanceSegmenter", return_value=detector), \
             patch("local_app.desktop_worker.legacy.create_tasks", return_value=(segmenter, recognizer)), \
             patch("local_app.desktop_worker.legacy.VanishSound", return_value=sound) as audio_factory, \
             patch("local_app.desktop_worker.CapturePump", return_value=capture), \
             patch("local_app.desktop_worker.VirtualOutput", return_value=virtual), \
             patch("local_app.pipeline.effects.person_mask", return_value=np.zeros((180, 320), np.float32)):
            worker.run()
        self.assertIs(virtual.slot.get(), worker.preview.get()[0])
        if mode == "spider":
            audio_factory.assert_called_once_with(effects.SPIDER_SOUND_PATH, trim_leading=True)
        elif mode == "teleport":
            audio_factory.assert_called_once_with(effects.TELEPORT_SOUND_PATH, trim_leading=True)
        else:
            audio_factory.assert_called_once_with(effects.MYSTIC_PORTAL_SOUND_PATH)
        self.assertFalse(worker.failed)
        capture.stop.assert_called_once()
        virtual.stop.assert_called_once()
        for resource in (detector, segmenter, recognizer, sound):
            resource.close.assert_called_once()

    def test_model_load_failure_is_actionable_without_opening_camera(self):
        worker = DesktopWorker(Settings(), SimpleNamespace())
        with patch("local_app.desktop_worker.InstanceSegmenter", side_effect=RuntimeError("Thiếu model; chạy SETUP_MODELS.bat")), \
             patch("local_app.desktop_worker.CapturePump") as capture:
            worker.run()
        capture.assert_not_called()
        self.assertTrue(worker.status.get()["error"])
        self.assertIn("SETUP_MODELS", worker.status.get()["message"])


if __name__ == "__main__":
    unittest.main()
