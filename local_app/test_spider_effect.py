"""Web holes, live compositing, owner-only trigger and recovery contracts."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import mediapipe as mp
import numpy as np

from local_app.spider_effect import SpiderWeb
from local_app.spider_gesture import web_pose_score, unrotate, SpiderGestureRecognizer
from local_app.settings import Settings, load_settings, save_settings
from local_app.pipeline import Pipeline
from local_app.background import BackgroundState
from local_app.test_desktop_pipeline import person, scene
from local_app.test_vanish_cam import hand_points


class SpiderTests(unittest.TestCase):
    def test_pose_survives_rotation_mirror_and_scale_but_rejects_other_gestures(self):
        pose = hand_points((True, False, False, True))
        for angle in (0, .6, 1.57, 3.14):
            c, s = np.cos(angle), np.sin(angle)
            rotation = np.array(((c, -s, 0), (s, c, 0), (0, 0, 1)))
            for mirror in (-1, 1):
                transformed = (pose*([mirror, 1, 1])) @ rotation
                self.assertGreater(web_pose_score(transformed*.05+(.5, .2, 0)), .62)
        for extended in ((True, True, True, True), (False, False, False, False), (True, True, False, False), (True, False, False, False)):
            self.assertEqual(web_pose_score(hand_points(extended)), 0)
        self.assertEqual(web_pose_score(np.full((21, 3), np.nan)), 0)

    def test_fallback_origin_is_unrotated_to_the_original_video(self):
        point = (.2, .7)
        for rotated, k in (((.2, .7), 0), ((.7, .8), 1), ((.8, .3), 2), ((.3, .2), 3)):
            np.testing.assert_allclose(unrotate(rotated, k), point)

    def test_neutralized_bystander_hand_cannot_fire_and_retries_are_bounded(self):
        points = hand_points((True, False, False, True))*.1+(.5, .3, 0)
        hand = [SimpleNamespace(x=x, y=y, z=z) for x, y, z in points]
        result = SimpleNamespace(hand_landmarks=[hand], hand_world_landmarks=[])
        primary = Mock()
        primary.detect_for_video.return_value = result
        alternate = Mock()
        alternate.detect.return_value = result
        recognizer = SpiderGestureRecognizer(primary, alternate)
        recognizer.ownership_required = True
        neutral = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.full((200, 320, 3), 114, np.uint8))
        self.assertIsNone(recognizer.recognize_web(neutral, 1000))
        self.assertIsNone(recognizer.recognize_web(neutral, 1050))
        alternate.detect.assert_called_once()

    def test_web_has_real_holes_spreads_to_edges_and_does_not_freeze_video(self):
        web = SpiderWeb(960, 540)
        # Actual zero/near-zero alpha holes, not a transparent full-frame sheet.
        # Single-center orb topology is deliberately more open than the former
        # three overlapping sheets. Threads still reach every side of the lens.
        self.assertGreater((web.alpha < .02).mean(), .35)
        self.assertGreater((web.alpha > .1).mean(), .15)
        self.assertLess((web.alpha > .1).mean(), .60)
        self.assertTrue((web.alpha[:15] > .1).any())
        self.assertTrue((web.alpha[-15:] > .1).any())
        self.assertTrue((web.alpha[:, :15] > .1).any())
        self.assertTrue((web.alpha[:, -15:] > .1).any())
        a = np.full((540, 960, 3), 20, np.uint8)
        b = np.full_like(a, 180)
        first, next_frame = web.render(a, a, 1), web.render(b, b, 1)
        holes = web.alpha < .02
        self.assertGreater((next_frame[holes].astype(int)-first[holes]).mean(), 150)
        np.testing.assert_array_equal(web.render(a, b, 0), a)
        np.testing.assert_array_equal(web.render(a, b, 1), web.render(b, b, 1))

    def pipeline(self, identity=None):
        p = Pipeline(Settings(mode="spider", width=320, height=180), Mock(), Mock(), identity=identity, clock=lambda: 1.)
        p.shape = (180, 320, 3)
        p.field, p.noise = np.zeros((180, 320), np.float32), np.zeros((180, 320), np.float32)
        p.background.install(BackgroundState(np.full(p.shape, 30, np.uint8), np.ones(p.shape[:2], bool), "empty"))
        p._background_mask = lambda frame, union, timestamp, now: union
        return p

    def test_trigger_holds_briefly_and_origin_maps_from_the_owner_crop(self):
        p = self.pipeline()
        a = person((30, 20, 100, 160))
        p.select([a], scene([a]), 60, 80, 1.)
        p.recognizer.recognize_web.return_value = (.4, .7)
        p._gesture(scene([a]), a, [], 1., 1000)
        self.assertIsNone(p.web)
        p._gesture(scene([a]), a, [], 1.11, 1110)
        self.assertEqual(p.phase, "vanishing")
        self.assertAlmostEqual(p.web.origin[0], (18+.4*94)/320)
        self.assertAlmostEqual(p.web.origin[1], (8+.7*164)/180)
        original = p.web
        p._gesture(scene([a]), a, [], 1.5, 1500)
        self.assertIs(p.web, original)

    def test_web_keeps_bystander_pixels_and_reveal_clears_it(self):
        p = self.pipeline()
        a, b = person((30, 20, 100, 160)), person((230, 20, 290, 160))
        frame = scene([a, b])
        p.select([a, b], frame, 60, 80, 1.)
        self.assertTrue(p.vanish(1.))
        p._gesture = Mock()
        for now in np.arange(1., 3.41, .2):
            output = p.process(frame, [b, a], float(now), round(now*1000), now=float(now))
            np.testing.assert_array_equal(output.image[b.mask > .15], frame[b.mask > .15])
        self.assertEqual(p.phase, "vanished")
        self.assertIsNotNone(p.web)
        p.reveal()
        output = p.process(frame, [a, b], 3.5, 3500, now=3.5)
        np.testing.assert_array_equal(output.image, frame)
        self.assertIsNone(p.web)

    def test_tracking_pause_remembers_web_but_explicit_reveal_cancels_recovery(self):
        p = self.pipeline(identity=Mock())
        a = person((30, 20, 100, 160))
        p.tracker.select([a], scene([a]), 60, 80, 1.)
        p.vanish(1.)
        original = p.web
        p.interrupt_effect(1.4)
        self.assertIsNone(p.web)
        self.assertIs(p.resume_web, original)
        self.assertIsNotNone(p.resume_state)
        p.reveal()
        self.assertIsNone(p.resume_state)
        self.assertIsNone(p.resume_web)

    def test_new_setting_migrates_old_preferences_and_roundtrips(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"settings.json"
            path.write_text('{"version":1,"mode":"normal"}')
            self.assertEqual(load_settings(path).spider_seconds, .65)
            path.write_text('{"version":1,"mode":"spider","camera":2,"spider_seconds":2.0,"normal_seconds":4.2}')
            migrated = load_settings(path)
            self.assertEqual(migrated.version, 4)
            self.assertEqual(migrated.spider_seconds, .65)
            self.assertEqual(migrated.cloak_seconds, 2.25)
            self.assertEqual(migrated.void_seconds, 2.65)
            self.assertEqual(migrated.camera, 2)
            self.assertEqual(migrated.normal_seconds, 4.2)
            path.write_text('{"version":1,"mode":"spider","spider_seconds":1.2}')
            self.assertEqual(load_settings(path).spider_seconds, 1.2)
            save_settings(Settings(mode="spider", spider_seconds=2.8), path)
            self.assertEqual(load_settings(path).mode, "spider")
            self.assertEqual(load_settings(path).spider_seconds, 2.8)
            save_settings(Settings(mode="spider", spider_seconds=2.), path)
            self.assertEqual(load_settings(path).spider_seconds, 2., "Migration must not repeat on current settings")

    def test_spider_sound_fires_once_for_a_shot_and_again_after_explicit_reveal(self):
        p = self.pipeline()
        p.sound = Mock()
        a = person((30, 20, 100, 160))
        p.tracker.select([a], scene([a]), 60, 80, 1.)
        p.recognizer.recognize_web.return_value = (.4, .7)
        for now in (1., 1.11, 1.3, 1.5):
            p._gesture(scene([a]), a, [], now, round(now*1000))
        p.sound.play.assert_called_once()
        p.phase = "vanished"
        p._gesture(scene([a]), a, [], 2., 2000)
        p.sound.play.assert_called_once()
        p.interrupt_effect(2.1)
        p.sound.play.assert_called_once()
        p.reveal()
        self.assertTrue(p.vanish(3.))
        self.assertEqual(p.sound.play.call_count, 2)

    def test_actual_mp3_is_trimmed_in_ram_and_plays_without_a_physical_audio_device(self):
        from local_app.vanish_sound import SPIDER_SOUND_PATH, VanishSound
        original = SPIDER_SOUND_PATH.read_bytes()
        with patch.dict("os.environ", {"SDL_AUDIODRIVER": "dummy"}):
            sound = VanishSound(SPIDER_SOUND_PATH, trim_leading=True)
            try:
                self.assertGreater(sound.trimmed_ms, 140)
                self.assertLess(sound.trimmed_ms, 200)
                self.assertLess(sound.sound.get_length(), .7)
                sound.play()
            finally:
                sound.close()
        self.assertEqual(SPIDER_SOUND_PATH.read_bytes(), original)
