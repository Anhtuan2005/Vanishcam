"""Teleport cue timing must survive native gesture inference and old preferences."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import numpy as np

from local_app.pipeline import Pipeline
from local_app.settings import Settings, load_settings, save_settings
from local_app.test_desktop_pipeline import person, scene
from local_app.background import BackgroundState
from local_app import vanish_cam as effects
from local_app.vanish_sound import VanishSound, TELEPORT_SOUND_PATH


class TeleportTimingTests(unittest.TestCase):
    def test_default_and_old_default_migrate_to_a_fast_teleport(self):
        self.assertEqual(Settings().teleport_seconds, .25)
        with TemporaryDirectory() as folder:
            path = Path(folder)/"settings.json"
            for version in (1, 2):
                path.write_text('{"version":%d,"camera":2,"mode":"teleport","teleport_seconds":0.8,"teleport_hold":1.4,"spider_seconds":1.2}' % version)
                settings = load_settings(path)
                self.assertEqual(settings.teleport_seconds, .25)
                self.assertEqual(settings.camera, 2)
                self.assertEqual(settings.teleport_hold, 1.4)
                self.assertEqual(settings.spider_seconds, 1.2)
            path.write_text('{"version":2,"teleport_seconds":0.5}')
            self.assertEqual(load_settings(path).teleport_seconds, .5)
            save_settings(Settings(teleport_seconds=.8), path)
            self.assertEqual(load_settings(path).teleport_seconds, .8)

    def test_slow_gesture_inference_cannot_start_visual_clock_before_the_sound(self):
        clock = [10.]
        sounds = []
        sound = Mock()
        sound.play.side_effect = lambda: sounds.append(clock[0])
        recognizer = Mock()
        def recognized(*args):
            clock[0] += .12  # Native inference consumed 120 ms in this frame.
            return True
        recognizer.recognize_teleport.side_effect = recognized
        p = Pipeline(Settings(mode="teleport"), Mock(), recognizer, sound, clock=lambda: clock[0])
        a = person((30, 20, 100, 160))
        p.shape = scene([a]).shape
        p.background.install(BackgroundState(np.full(p.shape, 30, np.uint8), np.ones(p.shape[:2], bool), "empty"))
        p.tracker.select([a], scene([a]), 60, 80, 10.)
        p.hold_at = 8.5
        p._gesture(scene([a]), a, [], 10., 10000)
        self.assertEqual(p.phase, "vanishing")
        self.assertEqual(sounds, [], "Do not play a cue before its first image is rendered")
        self.assertAlmostEqual(p.started, 10.12, places=6,
                               msg="The effect clock must start after native inference")
        p.field, p.noise = effects.make_dissolve_fields(180, 320)
        def background_mask(frame, union, timestamp_ms, now):
            clock[0] += .04
            return union
        p._background_mask = background_mask
        output = p.process(scene([a]), [a], 10., 10001, now=10.)
        self.assertFalse(np.array_equal(output.image, scene([a])),
                         "Fresh render time must show the cue rather than a stale zero-progress frame")
        self.assertEqual(len(sounds), 1)
        self.assertAlmostEqual(output.completed_at, sounds[0], places=6,
                               msg="Rendering must complete before its matching sound begins")

    def test_goku_clip_starts_audibly_within_one_video_frame_after_trim(self):
        original = TELEPORT_SOUND_PATH.read_bytes()
        with patch.dict("os.environ", {"SDL_AUDIODRIVER": "dummy"}):
            sound = VanishSound(TELEPORT_SOUND_PATH, trim_leading=True)
            try:
                from pygame import sndarray
                samples = sndarray.array(sound.sound).astype(np.float32)
                level = np.max(np.abs(samples), axis=1)
                first = np.flatnonzero(level > 64)[0]/sound.mixer.get_init()[0]
                self.assertLess(first, 1/30)
                self.assertGreater(sound.trimmed_ms, 750)
                self.assertLess(sound.trimmed_ms, 850)
                sound.play()
            finally:
                sound.close()
        self.assertEqual(TELEPORT_SOUND_PATH.read_bytes(), original)

    def test_stale_mask_cancels_a_queued_cue_without_playing_sound(self):
        sound = Mock()
        p = Pipeline(Settings(mode="teleport"), Mock(), Mock(), sound, clock=lambda: 10.3)
        a = person((30, 20, 100, 160))
        frame = scene([a])
        p.shape = frame.shape
        p.field, p.noise = effects.make_dissolve_fields(180, 320)
        p.background.install(BackgroundState(np.full(frame.shape, 30, np.uint8), np.ones(frame.shape[:2], bool), "empty"))
        p.tracker.select([a], frame, 60, 80, 10.)
        self.assertTrue(p.vanish(10.))
        sound.play.assert_not_called()
        output = p.process(frame, [a], 10., 10000, now=10.3)
        sound.play.assert_not_called()
        self.assertFalse(p.pending_sound)
        np.testing.assert_array_equal(output.image, frame)
