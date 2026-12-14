"""Gesture trajectories, branch priority and owner-safe combined effect checks."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import cv2
import numpy as np

from local_app.mystic_gesture import MagicGesture, MysticMotion, MysticGestureRecognizer
from local_app.mystic_sequence import DoctorStrange, model_assets
from local_app.settings import Settings, load_settings
from local_app.pipeline import Pipeline
from local_app.background import BackgroundState
from local_app.body_pose import BodyPose
from local_app.cloak_fit import BodyProfile
from local_app.test_desktop_pipeline import person, scene


def hand(x, y):
    points = np.full((21, 2), (x, y), np.float32)
    points[5] += (-.025, -.02)
    points[17] += (.025, -.02)
    points[8] += (0, -.05)
    return points


class MotionTests(unittest.TestCase):
    shape = (540, 960, 3)

    def test_clap_survives_contact_occluding_one_hand_at_ten_fps(self):
        motion = MysticMotion()
        motion.update([hand(.27, .5), hand(.73, .5)], 1., "ready", self.shape)
        event = motion.update([hand(.48, .5)], 1.2, "ready", self.shape)
        self.assertIsNotNone(event, "Contact can merge the two detected hands")
        self.assertEqual(event.kind, "clap")

    def test_hand_disappearing_at_its_original_position_is_not_a_clap(self):
        motion = MysticMotion()
        motion.update([hand(.27, .5), hand(.73, .5)], 1., "ready", self.shape)
        self.assertIsNone(motion.update([hand(.27, .5)], 1.2, "ready", self.shape))

    def test_one_second_circle_works_at_ten_fps(self):
        motion, events = MysticMotion(), []
        for i, angle in enumerate(np.linspace(0, 2*np.pi, 11)):
            event = motion.update([hand(.5+.11*np.cos(angle), .5+.11*np.sin(angle)/.5625)],
                                  1+i*.1, "cloaked", self.shape)
            if event:
                events.append(event.kind)
        self.assertIn("circle", events)

    def test_irregular_circle_allows_uneven_samples_from_low_fps_video(self):
        motion, events = MysticMotion(), []
        path = ((.64, .53), (.54, .54), (.50, .40), (.53, .24), (.56, .09),
                (.73, .13), (.76, .17), (.75, .31), (.66, .46))
        for i, (x, y) in enumerate(path):
            event = motion.update([hand(x, y)], 1+i*.1, "cloaked", self.shape)
            if event:
                events.append(event.kind)
        self.assertIn("circle", events)

    def test_moving_hand_keeps_history_when_anchor_hand_is_still_visible(self):
        motion, events = MysticMotion(), []
        for i, angle in enumerate(np.linspace(0, 2*np.pi, 19)):
            moving = hand(.65+.10*np.cos(angle), .45+.10*np.sin(angle)/.5625)
            hands = [hand(.18, .55)] + ([] if i in (5, 10, 14) else [moving])
            event = motion.update(hands, 1+i*.075, "cloaked", self.shape)
            if event:
                events.append(event.kind)
        self.assertIn("circle", events)

    def test_clap_needs_approach_and_both_hands_not_a_static_prayer(self):
        motion = MysticMotion()
        for t in np.arange(0, 1, .06):
            self.assertIsNone(motion.update([hand(.48, .5), hand(.52, .5)], t, "ready", self.shape))
        motion.reset()
        self.assertIsNone(motion.update([hand(.25, .5), hand(.75, .5)], 1., "ready", self.shape))
        result = motion.update([hand(.48, .5), hand(.52, .5)], 1.18, "ready", self.shape)
        self.assertEqual(result.kind, "clap")
        self.assertIsNone(motion.update([hand(.48, .5), hand(.52, .5)], 1.24, "ready", self.shape))

    def test_circles_both_directions_and_portrait_keep_portal_priority(self):
        for shape in (self.shape, (960, 540, 3)):
            for direction in (-1, 1):
                motion = MysticMotion()
                stage, events = "cloaked", []
                for i, angle in enumerate(np.linspace(0, direction*2*np.pi, 36)):
                    x, y = .5+.12*np.cos(angle), .5+.12*np.sin(angle)*shape[1]/shape[0]
                    event = motion.update([hand(x, y)], 2+i*.06, stage, shape)
                    if event:
                        events.append(event)
                        if event.kind == "drawing":
                            stage = "drawing"
                        if event.kind == "circle":
                            break
                self.assertTrue(any(e.kind == "drawing" for e in events))
                self.assertTrue(any(e.kind == "circle" for e in events))
                self.assertFalse(any(e.kind == "flick" for e in events))

    def test_lateral_flick_both_directions_but_not_slow_wave(self):
        for direction in (-1, 1):
            for dt, expected in ((.06, True), (.18, False)):
                motion, events = MysticMotion(), []
                for i in range(7):
                    result = motion.update([hand(.5+direction*.045*i, .5)], 1+i*dt, "cloaked", self.shape)
                    if result:
                        events.append(result)
                flicks = [e for e in events if e.kind == "flick"]
                self.assertEqual(bool(flicks), expected)
                if flicks:
                    self.assertEqual(flicks[0].direction, direction)

    def test_repeated_claps_toward_body_center_do_not_pull_the_cloak_away(self):
        path = ((.268, .621), (.342, .501), (.322, .497), (.418, .590), (.415, .626),
                (.495, .676), (.533, .699))
        for scale in (.30, .42):
            motion, events = MysticMotion(), []
            for i, (x, y) in enumerate(path):
                result = motion.update([hand(x, y)], 1+i/15, "cloaked", self.shape,
                                       body_scale=scale, body_center=.41)
                if result:
                    events.append(result.kind)
            self.assertNotIn("flick", events)

    def test_prolonged_missing_hands_and_tracking_gap_cannot_join_two_strokes(self):
        for gap in ([], [hand(.45, .5)]):
            motion = MysticMotion()
            motion.update([hand(.25, .5), hand(.75, .5)], 1., "ready", self.shape)
            motion.update(gap, 1.6, "ready", self.shape)
            self.assertIsNone(motion.update([hand(.48, .5), hand(.52, .5)], 1.8, "ready", self.shape))
        motion = MysticMotion()
        motion.update([hand(.25, .5), hand(.75, .5)], 1., "ready", self.shape)
        self.assertIsNone(motion.update([hand(.48, .5), hand(.52, .5)], 2., "ready", self.shape))

    def test_owner_reset_invalidates_even_a_recent_clap_approach(self):
        motion = MysticMotion()
        motion.update([hand(.25, .5), hand(.75, .5)], 1., "ready", self.shape)
        motion.reset()
        self.assertIsNone(motion.update([hand(.48, .5), hand(.52, .5)], 1.18, "ready", self.shape))

    def test_hidden_owner_keeps_hand_tracks_without_emitting_more_gestures(self):
        motion = MysticMotion()
        for i, angle in enumerate(np.linspace(0, 2*np.pi, 24)):
            event = motion.update([hand(.5+.12*np.cos(angle), .5+.12*np.sin(angle)/.5625)],
                                  1+i*.06, "vanished", self.shape)
            self.assertIsNone(event)
            self.assertEqual(len(motion.tracks), 1)
            self.assertAlmostEqual(motion.tracks[0]["finger"][-1][0], 1+i*.06)

    def test_crop_coordinates_are_remapped_before_tracking(self):
        detector = Mock()
        detector.detect_for_video.return_value = SimpleNamespace(hand_landmarks=[
            [SimpleNamespace(x=.5, y=.5, z=0) for _ in range(21)]])
        recognizer = MysticGestureRecognizer(detector, Mock())
        recognizer.motion = Mock()
        recognizer.recognize_mystic(Mock(), 1000, (100, 50, 300, 250), (500, 800, 3), "cloaked")
        points = recognizer.motion.update.call_args.args[0][0]
        np.testing.assert_allclose(points[0], (.25, .3))


class SequenceTests(unittest.TestCase):
    def setUp(self):
        self.mask = np.zeros((180, 320), np.float32)
        cv2.ellipse(self.mask, (135, 92), (36, 75), 0, 0, 360, 1., -1)
        self.clean = np.full((180, 320, 3), 40, np.uint8)
        self.frame = self.clean.copy()
        self.frame[self.mask > .5] = (160, 110, 80)

    def test_seated_cropped_body_does_not_put_front_collar_on_forehead(self):
        mask = np.zeros((540, 960), np.float32)
        cv2.ellipse(mask, (450, 210), (102, 158), 0, 0, 360, 1., -1)
        cv2.rectangle(mask, (393, 330), (507, 466), 1., -1)
        cv2.fillPoly(mask, [np.int32(((250, 432), (650, 432), (770, 540), (130, 540)))], 1.)
        frame = np.full((540, 960, 3), (60, 80, 100), np.uint8)
        frame[mask > .5] = (140, 165, 190)
        effect = DoctorStrange(mask)
        output = effect.render(frame, frame, mask, 1.1)
        np.testing.assert_array_equal(output[110:310, 370:530], frame[110:310, 370:530],
                                      err_msg="A cropped torso must keep the face opening clear")

    def test_summon_waits_indefinitely_for_a_decision(self):
        effect = DoctorStrange(self.mask)
        output = effect.render(self.frame, self.clean, self.mask, 1.1)
        self.assertEqual(effect.stage, "cloaked")
        self.assertFalse(effect.done)
        self.assertFalse(np.array_equal(output, self.frame))
        effect.render(self.frame, self.clean, self.mask, 80.)
        self.assertEqual(effect.stage, "cloaked")

    def test_portal_priority_and_completion(self):
        effect = DoctorStrange(self.mask)
        effect.render(self.frame, self.clean, self.mask, 1.)
        trace = MagicGesture("drawing", .4, center=(.7, .5), radius=.12)
        effect.gesture(trace, 1.1)
        self.assertIsNone(effect.gesture(MagicGesture("flick", direction=-1), 1.2))
        self.assertEqual(effect.stage, "drawing")
        self.assertEqual(effect.gesture(replace(trace, kind="circle", progress=1), 2.), "portal")
        self.assertIsNone(effect.gesture(MagicGesture("flick", direction=1), 2.1))
        middle = effect.render(self.frame, self.clean, self.mask, 3.)
        self.assertFalse(np.array_equal(middle, self.frame))
        end = effect.render(self.frame, self.clean, self.mask, 5.)
        np.testing.assert_array_equal(end, self.clean)
        self.assertTrue(effect.done)

    def test_flick_selects_the_exit_and_leaves_a_clean_room(self):
        outputs = []
        for direction in (-1, 1):
            effect = DoctorStrange(self.mask)
            effect.render(self.frame, self.clean, self.mask, 1.)
            self.assertEqual(effect.gesture(MagicGesture("flick", direction=direction), 2.), "pull")
            outputs.append(effect.render(self.frame, self.clean, self.mask, 3.1))
            np.testing.assert_array_equal(effect.render(self.frame, self.clean, self.mask, 5.), self.clean)
        self.assertFalse(np.array_equal(*outputs))

    def test_partial_circle_can_be_abandoned_then_flicked(self):
        effect = DoctorStrange(self.mask)
        effect.render(self.frame, self.clean, self.mask, 1.)
        effect.gesture(MagicGesture("drawing", .3, center=(.7, .5), radius=.1), 1.1)
        effect.render(self.frame, self.clean, self.mask, 3.4)
        self.assertEqual(effect.stage, "cloaked")
        self.assertEqual(effect.gesture(MagicGesture("flick", direction=1), 3.5), "pull")

    def test_real_glb_assets_have_transparency_and_animated_sparks(self):
        cloak, portal = model_assets()
        self.assertEqual(cloak.shape, (3, 384, 320, 4))
        self.assertTrue(np.any(cloak[..., 3] == 0))
        self.assertTrue(np.any(cloak[..., 3] == 255))
        self.assertEqual(len(portal), 84)
        self.assertFalse(np.array_equal(portal[40], portal[55]))


class PipelineSequenceTests(unittest.TestCase):
    def pipeline(self, identity=None):
        pipeline = Pipeline(Settings(mode="mystic"), Mock(), Mock(), Mock(), clock=lambda: 1., identity=identity)
        pipeline.shape = (180, 320, 3)
        pipeline.background.install(BackgroundState(np.full((180, 320, 3), 30, np.uint8), np.ones((180, 320), bool), "empty"))
        pipeline._background_mask = lambda frame, union, timestamp, now: union
        pipeline.recognizer.recognize_mystic.return_value = None
        pipeline.body_calibration.profile = BodyProfile()
        pipeline.recognizer.body_pose = BodyPose((60., 95.), (120., 95.), 70.)
        pipeline.recognizer.pose_tracker.last_good = 1.
        pipeline.mystic_observed_ms = 1000
        return pipeline

    def test_clap_then_circle_sound_once_and_bystanders_are_protected(self):
        pipeline = self.pipeline()
        owner, other = person((50, 20, 130, 165)), person((215, 20, 280, 165))
        frame = scene([owner, other])
        pipeline.select([owner, other], frame, 80, 80, 1.)
        pipeline.recognizer.recognize_mystic.return_value = MagicGesture("clap")
        pipeline.process(frame, [owner, other], 1., 1000, now=1.)
        self.assertEqual(pipeline.magic.stage, "summoning")
        pipeline.recognizer.recognize_mystic.return_value = None
        pipeline.started = .1
        pipeline.process(frame, [owner, other], 1.1, 1100, now=1.1)
        pipeline.sound.play.assert_called_once_with("cloak")
        pipeline.recognizer.recognize_mystic.return_value = MagicGesture("circle", 1., center=(.6, .5), radius=.1)
        result = pipeline.process(frame, [owner, other], 1.2, 1200, now=1.2)
        self.assertEqual(pipeline.magic.stage, "portal")
        pipeline.sound.play.assert_called_once_with("cloak")
        np.testing.assert_array_equal(result.image[other.mask > .5], frame[other.mask > .5])
        pipeline.recognizer.recognize_mystic.return_value = None
        pipeline.process(frame, [owner, other], 1.3, 1300, now=1.3)
        self.assertEqual([c.args[0] for c in pipeline.sound.play.call_args_list], ["cloak", "portal"])
        pipeline.started = 1.4-pipeline.magic.stage_at-pipeline.settings.void_seconds-.01
        finished = pipeline.process(frame, [owner, other], 1.4, 1400, now=1.4)
        self.assertEqual(pipeline.phase, "vanished")
        pipeline.sound.fadeout.assert_called_once_with(120)
        np.testing.assert_array_equal(finished.image[other.mask > .5], frame[other.mask > .5])
        pipeline.reveal()
        self.assertIsNone(pipeline.magic)
        self.assertIsNone(pipeline.pending_magic_cue)

    def test_manual_buttons_summon_then_open_portal(self):
        pipeline = self.pipeline()
        owner = person((50, 20, 130, 165))
        frame = scene([owner])
        pipeline.select([owner], frame, 80, 80, 1.)
        self.assertTrue(pipeline.vanish(1.))
        pipeline.magic.render(frame, pipeline.background.state.image, owner.mask, 1.)
        self.assertTrue(pipeline.vanish(2.))
        self.assertEqual(pipeline.magic.stage, "portal")
        self.assertFalse(pipeline.vanish(2.1))

    def test_interruption_restores_stage_without_replaying_audio(self):
        pipeline = self.pipeline(identity=Mock())
        owner = person((50, 20, 130, 165))
        frame = scene([owner])
        pipeline.tracker.select([owner], frame, 80, 80, 1.)
        pipeline.vanish(1.)
        effect = pipeline.magic
        effect.render(frame, frame, owner.mask, 1.1)
        effect.gesture(MagicGesture("flick", direction=-1), 1.2)
        pipeline.interrupt_effect(2.3)
        self.assertIs(pipeline.resume_magic, effect)
        self.assertEqual(pipeline.resume_magic.stage, "escaping")
        self.assertEqual(pipeline.resume_magic.direction, -1)
        self.assertIsNone(pipeline.pending_magic_cue)
        pipeline.sound.play.assert_not_called()
        pipeline.reveal()
        self.assertIsNone(pipeline.resume_magic)

    def test_old_modes_migrate_to_one_mode_without_losing_preferences(self):
        for mode in ("cloak", "void"):
            with TemporaryDirectory() as folder:
                path = Path(folder)/"settings.json"
                path.write_text('{"version":4,"mode":"'+mode+'","camera":2,"void_seconds":3.5}')
                settings = load_settings(path)
                self.assertEqual(settings.mode, "mystic")
                self.assertEqual(settings.camera, 2)
                self.assertEqual(settings.void_seconds, 3.5)


if __name__ == "__main__":
    unittest.main()
