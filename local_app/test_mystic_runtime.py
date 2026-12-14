"""Runtime regressions: face occlusion, delayed masks, and retained gestures."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import cv2
import numpy as np

from local_app.background import BackgroundState
from local_app.body_pose import BodyPose
from local_app.cloak_fit import BodyProfile
from local_app.mystic_gesture import MagicGesture
from local_app.mystic_sequence import DoctorStrange
from local_app.pipeline import Pipeline
from local_app.session_identity import SessionIdentity, FaceSample
from local_app.settings import Settings
from local_app.test_desktop_pipeline import person, scene


class MysticRuntimeTests(unittest.TestCase):
    def setup_runtime(self, measured=True):
        owner = person((30, 10, 125, 170))
        face = FaceSample(0, (45, 20, 95, 65), feature=np.float32([1, 0, 0]))
        encoder = Mock()
        encoder.detect.return_value = [face]
        encoder.feature.side_effect = lambda frame, sample: sample.feature
        identity = SessionIdentity(encoder)
        frame = scene([owner])
        for now in (1., 1.2, 1.4):
            people = identity.filter_instances(frame, [owner])
            identity.resolve(frame, people, now)
        recognizer = Mock()
        recognizer.recognize_mystic.return_value = None
        recognizer.face_occluded = False
        runtime = Pipeline(Settings(mode="mystic"), Mock(), recognizer, clock=lambda: 1.5, identity=identity)
        runtime.shape = frame.shape
        runtime.background.install(BackgroundState(np.full_like(frame, 30), np.ones(frame.shape[:2], bool), "empty"))
        runtime._background_mask = lambda frame, union, timestamp, now: union
        runtime.tracker.select([owner], frame, 70, 80, 1.4)
        if measured:
            runtime.body_calibration.profile = BodyProfile()
            runtime.recognizer.body_pose = BodyPose((40., 100.), (115., 100.), 70.)
            runtime.recognizer.pose_tracker.last_good = 1.4
            runtime.mystic_observed_ms = 1400
        return runtime, owner, face, encoder, frame

    def test_clap_is_observed_before_its_hand_occlusion_can_reject_the_face(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        encoder.detect.return_value = [FaceSample(0, face.box, feature=np.float32([0, 1, 0]))]
        def clap(*args, **kwargs):
            runtime.recognizer.face_occluded = True
            return MagicGesture("clap")
        runtime.recognizer.recognize_mystic.side_effect = clap
        runtime.process(frame, [owner], 1.6, 1600, now=1.6)
        self.assertEqual(runtime.tracker.state, "LOCKED")
        self.assertEqual(runtime.magic.stage, "summoning")
        self.assertEqual(runtime.recognizer.recognize_mystic.call_count, 1)

    def test_hand_occlusion_grace_expires_and_does_not_change_the_owner(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        encoder.detect.return_value = [FaceSample(0, face.box, feature=np.float32([0, 1, 0]))]
        reference = runtime.identity.memory.owner.copy()
        people = runtime.identity.filter_instances(frame, [owner])
        self.assertIs(runtime.identity.resolve(frame, people, 1.7, owner, owned_hand_occlusion=True), owner)
        runtime.identity.next_probe = 0
        self.assertIsNone(runtime.identity.resolve(frame, people, 4.6, owner, owned_hand_occlusion=True))
        np.testing.assert_array_equal(runtime.identity.memory.owner, reference)

    def test_contact_frame_is_kept_when_hand_occlusion_and_a_late_mask_coincide(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        encoder.detect.return_value = [FaceSample(0, face.box, feature=np.float32([0, 1, 0]))]
        def clap(*args, **kwargs):
            runtime.recognizer.face_occluded = True
            return MagicGesture("clap")
        runtime.recognizer.recognize_mystic.side_effect = clap
        late = runtime.process(frame, [owner], 1.6, 1600, now=1.6, detection_at=1.25)
        self.assertEqual(runtime.tracker.state, "LOCKED")
        self.assertFalse(runtime.can_hide())
        self.assertEqual(runtime.pending_mystic_event[0].kind, "clap")
        np.testing.assert_array_equal(late.image, frame)
        runtime.recognizer.recognize_mystic.side_effect = None
        runtime.recognizer.recognize_mystic.return_value = None
        runtime.process(frame, [owner], 1.7, 1700, now=1.7)
        self.assertEqual(runtime.magic.stage, "summoning")

    def test_owned_hand_skin_changes_do_not_erase_continuous_body_tracking(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        runtime.recognizer.face_occluded = True
        encoder.detect.return_value = [FaceSample(0, face.box, feature=np.float32([0, 1, 0]))]
        moved = frame.copy()
        moved[owner.mask > .5] = (170, 145, 110)
        runtime.process(moved, [owner], 1.6, 1600, now=1.6)
        self.assertEqual(runtime.tracker.state, "LOCKED")

    def test_owned_hand_fragment_does_not_break_tracking_before_clap_is_consumed(self):
        runtime,owner,face,encoder,frame=self.setup_runtime()
        fragment=person((85,95,145,160));fragment.score=.32
        points=np.float32([(x/320,y/180) for x,y in ((90,100),(140,100),(140,150),(90,150))])
        runtime.recognizer.owned_hands=[points[np.arange(21)%4]]
        runtime.recognizer.owned_hands_ms=1600
        runtime.recognizer.face_occluded=True
        runtime.recognizer.recognize_mystic.return_value=MagicGesture('clap')
        encoder.detect.return_value=[FaceSample(0,face.box,feature=np.float32([0,1,0]))]
        runtime.process(frame,[owner,fragment],1.6,1600,now=1.6)
        self.assertEqual(runtime.tracker.state,'LOCKED')
        self.assertIn(id(fragment),runtime.mystic_parts)
        self.assertEqual(runtime.magic.stage,'summoning')

    def test_hidden_state_keeps_hand_occlusion_observations_current(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        runtime.phase, runtime.started = "vanished", 1.5
        runtime.process(frame, [owner], 1.6, 1600, now=1.6)
        runtime.recognizer.recognize_mystic.assert_called_once()

    def test_wearing_a_cloak_does_not_refine_removal_or_relearn_the_room(self):
        runtime,owner,face,encoder,frame=self.setup_runtime()
        runtime.vanish(1.5)
        runtime.magic.render(frame,frame,owner.mask,1.1)
        runtime.matte.refine=Mock(side_effect=AssertionError('Unneeded removal matte'))
        runtime.background.update=Mock()
        runtime._owned_hand_edges=Mock(side_effect=lambda frame,matte,stamp:matte)
        runtime.process(frame,[owner],1.6,1600,now=1.6)
        runtime.matte.refine.assert_not_called()
        runtime.background.update.assert_not_called()
        self.assertEqual(runtime._owned_hand_edges.call_count,1)

    def test_fresh_owned_hand_is_removed_even_when_both_body_models_miss_it(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        points = np.float32([(x/320, y/180) for x, y in
                            ((175, 90), (205, 90), (205, 125), (175, 125))])
        runtime.recognizer.owned_hands = [points[np.arange(21) % 4]]
        runtime.recognizer.owned_hands_ms = 1600
        runtime.phase, runtime.started = "vanished", 1.5
        raw = frame.copy()
        raw[95:120, 180:200] = (160, 180, 200)
        result = runtime.process(raw, [owner], 1.6, 1600, now=1.6)
        np.testing.assert_array_equal(result.image[95:120, 180:200],
                                      np.full((25, 20, 3), 30, np.uint8))

    def test_blurred_fingers_grow_only_from_owned_hand_seeds_on_observed_background(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        runtime.background.state.image[:] = 30
        raw = np.full_like(frame, 30)
        raw[50:130, 175:200] = 160  # Fingertips extend beyond landmark hull.
        raw[70:130, 240:260] = 160  # Separate moving object is not owned.
        seeds = np.zeros(frame.shape[:2], np.float32)
        seeds[115:125, 180:190] = 1.
        result = runtime._owned_hand_edges(raw, seeds.copy(), 1600)
        self.assertEqual(result[55, 185], 1.)
        self.assertEqual(result[85, 250], 0.)
        runtime.background.state.observed[50:90, 175:200] = False
        result = runtime._owned_hand_edges(raw, seeds.copy(), 1600)
        self.assertEqual(result[55, 185], 0., "Inpainted room guesses are not foreground evidence")

    def test_weak_hand_label_needs_fresh_owned_landmarks_to_join_the_owner(self):
        for score, age, removed in ((.32, 0, True), (.95, 0, False), (.32, 300, False)):
            with self.subTest(score=score, age=age):
                runtime, owner, face, encoder, frame = self.setup_runtime()
                phantom = person((175, 90, 210, 145))
                phantom.score = score
                points = np.float32([(x/320, y/180) for x, y in
                                    ((178, 95), (205, 95), (205, 125), (178, 125))])
                runtime.recognizer.owned_hands = [points[np.arange(21) % 4]]
                runtime.recognizer.owned_hands_ms = 1600-age
                runtime.phase, runtime.started = "vanished", 1.5
                runtime._current_single_person_matte = Mock(return_value=owner.mask)
                raw = scene([owner, phantom])
                result = runtime.process(raw, [owner, phantom], 1.6, 1600, now=1.6)
                self.assertEqual(id(phantom) in runtime.mystic_parts, removed)
                expected = np.full((30, 25, 3), 30, np.uint8) if removed else raw[110:140, 180:205]
                np.testing.assert_array_equal(result.image[110:140, 180:205], expected)

    def test_fresh_pose_wrist_recovers_a_hand_label_during_native_hand_dropout(self):
        for age, removed in ((0., True), (.5, False)):
            with self.subTest(age=age):
                runtime, owner, face, encoder, frame = self.setup_runtime()
                hand = person((175, 90, 210, 145))
                hand.score = .32
                runtime.recognizer.body_pose = BodyPose((40., 90.), (120., 90.), 65., ((190., 130.),))
                runtime.recognizer.pose_tracker.last_good = 1.6-age
                runtime.recognizer.owned_hands = []
                runtime.phase, runtime.started = "vanished", 1.5
                runtime._current_single_person_matte = Mock(return_value=owner.mask)
                raw = scene([owner, hand])
                result = runtime.process(raw, [owner, hand], 1.6, 1600, now=1.6)
                self.assertEqual(id(hand) in runtime.mystic_parts, removed)
                expected = np.full((30, 25, 3), 30, np.uint8) if removed else raw[110:140, 180:205]
                np.testing.assert_array_equal(result.image[110:140, 180:205], expected)

    def test_pending_clap_can_start_with_a_fresh_fallback_when_instance_masks_stay_late(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        runtime._current_single_person_matte = Mock(return_value=owner.mask)
        runtime.recognizer.recognize_mystic.return_value = MagicGesture("clap")
        runtime.process(frame, [owner], 1.6, 1600, now=1.6, detection_at=1.25)
        self.assertEqual(runtime.phase, "ready")
        runtime.recognizer.recognize_mystic.return_value = None
        runtime.process(frame, [owner], 1.7, 1700, now=1.7, detection_at=1.35)
        self.assertTrue(runtime.can_hide())
        self.assertEqual(runtime.magic.stage, "summoning")

    def test_delayed_mask_keeps_circle_evidence_but_defers_removal_until_fresh(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        runtime.vanish(1.5)
        runtime.magic.render(frame, frame, owner.mask, 1.1)
        runtime.recognizer.recognize_mystic.return_value = MagicGesture("circle", 1., center=(.65, .5), radius=.1)
        waiting = runtime.process(frame, [owner], 1.6, 1600, now=1.6, detection_at=1.25)
        self.assertEqual(runtime.tracker.state, "LOCKED")
        self.assertFalse(runtime.can_hide())
        self.assertEqual(runtime.magic.stage, "drawing")
        self.assertEqual(runtime.pending_mystic_event[0].kind, "circle")
        # Decoration can remain visible, but the original face/body is not
        # translated, dissolved or removed using an out-of-date matte.
        np.testing.assert_array_equal(waiting.image[20:65, 45:95], frame[20:65, 45:95])
        runtime.recognizer.recognize_mystic.return_value = None
        runtime.process(frame, [owner], 1.7, 1700, now=1.7)
        self.assertTrue(runtime.can_hide())
        self.assertEqual(runtime.magic.stage, "portal")

    def test_explicit_reveal_discards_queued_gestures_and_resume_state(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        runtime.pending_mystic_event = (MagicGesture("clap"), 3.)
        runtime.reveal()
        self.assertIsNone(runtime.pending_mystic_event)
        self.assertIsNone(runtime.resume_magic)
        runtime.process(frame, [owner], 1.6, 1600, now=1.6)
        self.assertIsNone(runtime.magic)

    def test_fresh_semantic_matte_prevents_reappearing_on_late_instance_frames(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        runtime.phase, runtime.started = "vanished", 1.5
        runtime._current_single_person_matte = Mock(return_value=owner.mask)
        result = runtime.process(frame, [owner], 1.6, 1600, now=1.6, detection_at=1.25)
        self.assertEqual(runtime.phase, "vanished")
        self.assertTrue(runtime.can_hide())
        np.testing.assert_array_equal(result.image[owner.mask > .5],
                                      np.full((int((owner.mask > .5).sum()), 3), 30, np.uint8))

    def test_semantic_fallback_is_not_used_for_a_multi_person_scene(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        other = person((190, 10, 275, 170))
        encoder.detect.return_value = [face, FaceSample(1, (205, 20, 255, 65), feature=np.float32([0, 1, 0]))]
        runtime.phase, runtime.started = "vanished", 1.5
        runtime._current_single_person_matte = Mock(return_value=np.maximum(owner.mask, other.mask))
        raw = scene([owner, other])
        result = runtime.process(raw, [owner, other], 1.6, 1600, now=1.6, detection_at=1.25)
        runtime._current_single_person_matte.assert_not_called()
        np.testing.assert_array_equal(result.image[other.mask > .5], raw[other.mask > .5])

    def test_current_owner_component_recovers_a_split_hand_without_restoring_the_face(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        hand = person((115, 100, 155, 150))
        semantic = np.maximum(owner.mask, hand.mask)
        runtime.phase, runtime.started = "vanished", 1.5
        runtime._current_single_person_matte = Mock(return_value=semantic)
        raw = scene([owner, hand])
        result = runtime.process(raw, [owner, hand], 1.6, 1600, now=1.6, detection_at=1.25)
        self.assertIn(id(hand), runtime.mystic_parts)
        np.testing.assert_array_equal(result.image[semantic > .5],
                                      np.full((int((semantic > .5).sum()), 3), 30, np.uint8))

    def test_separate_face_less_body_is_not_absorbed_into_owner_semantic_component(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        other = person((185, 95, 220, 155))
        semantic = np.maximum(owner.mask, other.mask)
        runtime.phase, runtime.started = "vanished", 1.5
        runtime._current_single_person_matte = Mock(return_value=semantic)
        raw = scene([owner, other])
        result = runtime.process(raw, [owner, other], 1.6, 1600, now=1.6, detection_at=1.25)
        self.assertNotIn(id(other), runtime.mystic_parts)
        np.testing.assert_array_equal(result.image[other.mask > .5], raw[other.mask > .5])

    def test_large_disconnected_near_camera_hand_stays_part_of_the_owner(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        hand = np.zeros_like(owner.mask)
        hand[75:175, 150:245] = 1.
        # The hand is separated at the camera edge but the instance model
        # already assigns its pixels to this same person's silhouette.
        owner.mask = np.maximum(owner.mask, hand)
        owner.box = (30, 10, 245, 175)
        runtime.tracker.person = owner
        runtime._current_single_person_matte = Mock(return_value=owner.mask)
        runtime.phase, runtime.started = "vanished", 1.5
        raw = frame.copy()
        raw[hand > .5] = (145, 170, 190)
        result = runtime.process(raw, [owner], 1.6, 1600, now=1.6, detection_at=1.25)
        np.testing.assert_array_equal(result.image[hand > .5],
                                      np.full((int((hand > .5).sum()), 3), 30, np.uint8))

    def test_fresh_owner_face_keeps_lock_when_detector_splits_an_overlapping_fragment(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        fragment = person((85, 110, 140, 165))
        runtime.process(frame, [owner, fragment], 1.6, 1600, now=1.6)
        self.assertEqual(runtime.tracker.state, "LOCKED")
        runtime.vanish(1.6)
        result = runtime.process(frame, [owner, fragment], 1.7, 1700, now=1.7)
        np.testing.assert_array_equal(result.image[fragment.mask > .5], frame[fragment.mask > .5])

    def test_unknown_face_cannot_use_a_buffered_circle_to_hide_someone_else(self):
        runtime, owner, face, encoder, frame = self.setup_runtime()
        encoder.detect.return_value = [FaceSample(0, face.box, feature=np.float32([0, 1, 0]))]
        runtime.pending_mystic_event = (MagicGesture("circle", 1.), 3.)
        result = runtime.process(frame, [owner], 1.6, 1600, now=1.6)
        self.assertFalse(runtime.can_hide())
        self.assertIsNone(runtime.pending_mystic_event)
        np.testing.assert_array_equal(result.image, frame)


class ClothAndPortalRuntimeTests(unittest.TestCase):
    def test_glb_shoulder_panels_span_both_sides_and_keep_the_face_clear(self):
        mask = np.zeros((540, 960), np.float32)
        mask[50:540, 210:750] = 1.
        frame = np.full((540, 960, 3), 70, np.uint8)
        result = DoctorStrange(mask).render(frame, frame, mask, 1.1,
                                           body_pose=BodyPose((300., 350.), (650., 350.), 320.))
        red = (result[:, :, 2] > result[:, :, 0]*1.4)&(result[:, :, 2] > result[:, :, 1]*1.4)
        # The supplied 3D mesh has asymmetric open front panels. Their shape
        # comes from its triangles rather than two painted rectangular strips.
        self.assertGreater(float(red[355:425, 270:395].mean()), .18)
        self.assertGreater(float(red[355:425, 555:680].mean()), .30)
        np.testing.assert_array_equal(result[:300, 300:650], frame[:300, 300:650])

    def test_partial_portal_survives_an_inference_gap_then_commits_without_a_button(self):
        mask = np.zeros((180, 320), np.float32)
        mask[20:175, 100:190] = 1.
        frame = np.full((180, 320, 3), 80, np.uint8)
        clean = np.full_like(frame, 30)
        effect = DoctorStrange(mask)
        effect.render(frame, clean, mask, 1.)
        effect.gesture(MagicGesture("drawing", .6, center=(.72, .5), radius=.1), 1.2)
        effect.render(frame, clean, mask, 2.3)
        self.assertEqual(effect.stage, "drawing")
        self.assertEqual(effect.gesture(MagicGesture("circle", 1., center=(.72, .5), radius=.1), 2.4), "portal")
        np.testing.assert_array_equal(effect.render(frame, clean, mask, 5.2), clean)
        self.assertTrue(effect.done)


if __name__ == "__main__":
    unittest.main()
