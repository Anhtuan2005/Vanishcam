import unittest
from unittest.mock import Mock
import numpy as np

from local_app.session_identity import FaceSample, SessionIdentity, IdentityMemory, deduplicate_people
from local_app.target_tracker import TargetTracker
from local_app.test_desktop_pipeline import person, scene
from local_app.matte import replace_region
from local_app.pipeline import Pipeline
from local_app.background import BackgroundState
from local_app.settings import Settings
from local_app.vanish_cam import make_dissolve_fields


class IdentityTests(unittest.TestCase):
    def test_reference_survives_model_restart_but_explicit_reset_erases_it(self):
        memory = IdentityMemory()
        memory.owner = np.float32([1, 0, 0])
        old = memory.owner
        identity = SessionIdentity(Mock(), memory)
        identity.close()
        restarted = SessionIdentity(Mock(), memory)
        np.testing.assert_array_equal(restarted.memory.owner, [1, 0, 0])
        restarted.memory.clear()
        self.assertIsNone(memory.owner)
        np.testing.assert_array_equal(old, [0, 0, 0])

    def setup_identity(self):
        encoder = Mock()
        encoder.feature.side_effect = lambda frame, face: face.feature
        identity = SessionIdentity(encoder)
        a = person((30, 10, 120, 170))
        face = FaceSample(0, (45, 20, 95, 65), feature=np.float32([1, 0, 0]))
        encoder.detect.return_value = [face]
        return encoder, identity, a, face

    def enroll(self, identity, a):
        result = None
        for now in (1, 1.2, 1.4):
            frame = scene([a])
            people = identity.filter_instances(frame, [a])
            result = identity.resolve(frame, people, now)
        self.assertIs(result, a)

    def test_original_person_is_verified_again_without_a_click(self):
        encoder, identity, a, face = self.setup_identity()
        self.enroll(identity, a)
        identity.pause()
        result = None
        for now in (2, 2.2, 2.4):
            frame = scene([a])
            people = identity.filter_instances(frame, [a])
            result = identity.resolve(frame, people, now)
        self.assertIs(result, a)

    def foreground_scene(self):
        encoder = Mock()
        encoder.feature.side_effect = lambda frame, face: face.feature
        identity = SessionIdentity(encoder)
        owner = person((115, 10, 300, 180))
        other = person((10, 100, 80, 180))
        face = FaceSample(0, (150, 20, 240, 100), feature=np.float32([1, 0, 0]))
        encoder.detect.return_value = [face]
        return encoder, identity, owner, other, face

    def test_foreground_owner_enrolls_with_back_turned_bystanders(self):
        encoder, identity, owner, other, face = self.foreground_scene()
        frame = scene([owner, other])
        p = Pipeline(Settings(mode="teleport"), Mock(), Mock(), clock=lambda: 1., identity=identity)
        p.shape = frame.shape
        p.field, p.noise = make_dissolve_fields(*frame.shape[:2])
        p.background.install(BackgroundState(np.full(frame.shape, 30, np.uint8),
                                           np.ones(frame.shape[:2], bool), "empty"))
        p._background_mask = lambda frame, union, timestamp, now: union
        p._gesture = Mock()
        for index, now in enumerate((1., 1.2, 1.4)):
            people = [other, owner] if index % 2 else [owner, other]
            p.process(frame, people, now, round(now*1000), now=now)
        self.assertTrue(p.can_hide(), "Background people must not block a clear foreground owner")
        self.assertIs(p.tracker.person, owner)
        p.phase = "vanished"
        output = p.process(frame, [other, owner], 1.6, 1600, now=1.6)
        np.testing.assert_array_equal(output.image[other.mask > .5], frame[other.mask > .5])
        self.assertLess(output.image[140, 200].mean(), frame[140, 200].mean())

    def test_larger_foreground_face_enrolls_among_smaller_faces(self):
        encoder, identity, owner, other, face = self.foreground_scene()
        encoder.detect.return_value = [FaceSample(1, (25, 105, 55, 135),
                                                feature=np.float32([0, 1, 0])), face]
        frame = scene([owner, other])
        result = None
        for now in (1., 1.2, 1.4):
            people = identity.filter_instances(frame, [other, owner])
            result = identity.resolve(frame, people, now)
        self.assertIs(result, owner)
        np.testing.assert_array_equal(identity.memory.owner, face.feature)

    def test_similar_size_people_do_not_establish_an_arbitrary_owner(self):
        for visible_face in (False, True):
            with self.subTest(visible_face=visible_face):
                encoder, identity, owner, _, face = self.foreground_scene()
                other = person((5, 10, 110, 180))
                encoder.detect.return_value = [face]
                if visible_face:
                    encoder.detect.return_value.append(FaceSample(1, (15, 20, 100, 100),
                                                                  feature=np.float32([0, 1, 0])))
                frame = scene([owner, other])
                for now in (1., 1.2, 1.4, 2., 60.):
                    people = identity.filter_instances(frame, [owner, other])
                    self.assertIsNone(identity.resolve(frame, people, now))
                self.assertIsNone(identity.memory.owner)

    def test_a_small_distant_face_does_not_establish_a_group_owner(self):
        encoder, identity, _, _, _ = self.foreground_scene()
        owner, other = person((150, 90, 215, 180)), person((10, 140, 45, 180))
        encoder.detect.return_value = [FaceSample(0, (165, 95, 185, 115),
                                                feature=np.float32([1, 0, 0]))]
        frame = scene([owner, other])
        for now in (1., 1.2, 1.4):
            people = identity.filter_instances(frame, [owner, other])
            self.assertIsNone(identity.resolve(frame, people, now))
        self.assertIsNone(identity.memory.owner)

    def test_an_ambiguous_frame_clears_partial_enrollment_samples(self):
        encoder, identity, owner, other, face = self.foreground_scene()
        frame = scene([owner, other])
        for now in (1., 1.2):
            people = identity.filter_instances(frame, [owner, other])
            self.assertIsNone(identity.resolve(frame, people, now))
        self.assertEqual(len(identity.samples), 2)
        encoder.detect.return_value = [face, FaceSample(1, (80, 20, 120, 70))]
        people = identity.filter_instances(frame, [owner, other])
        self.assertIsNone(identity.resolve(frame, people, 1.3))
        self.assertEqual(len(identity.samples), 0)
        encoder.detect.return_value = [face]
        for now in (1.4, 1.6):
            people = identity.filter_instances(frame, [owner, other])
            self.assertIsNone(identity.resolve(frame, people, now))
        people = identity.filter_instances(frame, [owner, other])
        self.assertIs(identity.resolve(frame, people, 1.8), owner)

    def test_a_dominant_new_person_never_replaces_the_session_owner(self):
        encoder, identity, owner, other, face = self.foreground_scene()
        identity.memory.owner = np.float32([0, 1, 0])
        frame = scene([owner, other])
        for now in (1., 1.2, 1.4, 60.):
            people = identity.filter_instances(frame, [owner, other])
            self.assertIsNone(identity.resolve(frame, people, now))
        np.testing.assert_array_equal(identity.memory.owner, [0, 1, 0])

    def test_remaining_different_face_does_not_replace_the_owner(self):
        encoder, identity, a, face = self.setup_identity()
        self.enroll(identity, a)
        reference = identity.memory.owner.copy()
        identity.pause()
        encoder.detect.return_value = [FaceSample(0, face.box, feature=np.float32([0, 1, 0]))]
        for now in (2, 2.2, 2.4, 2.6):
            frame = scene([a])
            people = identity.filter_instances(frame, [a])
            self.assertIsNone(identity.resolve(frame, people, now))
        np.testing.assert_array_equal(identity.memory.owner, reference)

    def test_duplicate_masks_with_one_face_merge_without_losing_the_body(self):
        a = person((30, 10, 120, 170))
        duplicate = person((40, 15, 110, 100))
        duplicate.score = .99
        face = FaceSample(0, (45, 20, 95, 65))
        kept = deduplicate_people([duplicate, a], [face])
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].mask[150, 80], 1)

    def test_distinct_faces_are_never_merged(self):
        a, b = person((20, 10, 210, 170)), person((80, 10, 280, 170))
        faces = [FaceSample(0, (25, 20, 65, 65)), FaceSample(1, (225, 20, 265, 65))]
        self.assertEqual(len(deduplicate_people([a, b], faces)), 2)

    def test_soft_duplicate_face_core_does_not_leave_a_phantom_protection_mask(self):
        owner = person((30, 10, 150, 170))
        duplicate = person((35, 15, 145, 168))
        duplicate.mask[20:65, 45:95] = .42
        face = FaceSample(0, (45, 20, 95, 65))
        merged = deduplicate_people([owner, duplicate], [face])
        self.assertEqual(len(merged), 1)

    def test_soft_overlap_outside_the_face_core_does_not_claim_the_owner_face(self):
        owner = person((30, 10, 150, 170))
        other = person((155, 15, 240, 170))
        other.box = (30, 10, 240, 170)
        other.mask[20:65, 45:95] = .05
        face = FaceSample(0, (45, 20, 95, 65))
        self.assertEqual(len(deduplicate_people([owner, other], [face])), 2)

    def test_nearly_contained_hand_detection_is_not_an_independent_person(self):
        owner = person((30, 10, 170, 170))
        hand = person((40, 95, 90, 165))
        face = FaceSample(0, (60, 20, 110, 65))
        result = deduplicate_people([owner, hand], [face])
        self.assertEqual(result, [owner])

    def test_disjoint_face_less_body_remains_protected(self):
        owner = person((30, 10, 150, 170))
        other = person((170, 95, 220, 165))
        face = FaceSample(0, (60, 20, 110, 65))
        self.assertEqual(len(deduplicate_people([owner, other], [face])), 2)

    def test_overlapping_boxes_with_disjoint_body_masks_are_not_two_person_occlusion(self):
        a, b = person((20, 20, 100, 160)), person((180, 20, 260, 160))
        a.box, b.box = (20, 20, 200, 160), (80, 20, 260, 160)
        tracker = TargetTracker()
        self.assertTrue(tracker.select([a, b], scene([a, b]), 50, 80, 1))
        self.assertIs(tracker.update([a, b], scene([a, b]), 1.1), a)

    def test_sparse_compositor_matches_the_full_blend(self):
        rng = np.random.default_rng(4)
        frame = rng.integers(0, 256, (40, 60, 3), np.uint8)
        bg = rng.integers(0, 256, frame.shape, np.uint8)
        alpha = rng.choice(np.float32([0, .1, .5, .9, 1]), (40, 60))
        expected = np.rint(frame.astype(np.float32)*(1-alpha[:, :, None]) + bg.astype(np.float32)*alpha[:, :, None]).clip(0, 255).astype(np.uint8)
        np.testing.assert_array_equal(replace_region(frame, bg, alpha), expected)

    def test_lost_effect_resumes_only_after_the_original_face_returns(self):
        encoder, identity, a, face = self.setup_identity()
        clock = [1.0]
        p = Pipeline(Settings(), Mock(), Mock(), clock=lambda: clock[0], identity=identity)
        p.shape = (180, 320, 3)
        p.field, p.noise = make_dissolve_fields(180, 320)
        p.background.install(BackgroundState(np.full(p.shape, 30, np.uint8), np.ones(p.shape[:2], bool), "empty"))
        p._background_mask = lambda frame, union, timestamp, now: union
        p._gesture = Mock()
        def observe(people, now):
            clock[0] = now
            return p.process(scene(people), people, now, round(now*1000), now=now)
        for now in (1, 1.2, 1.4):
            observe([a], now)
        self.assertTrue(p.vanish(1.5))
        observe([a], 1.6)
        encoder.detect.return_value = []
        observe([], 1.8)
        self.assertIsNotNone(p.resume_state)
        encoder.detect.return_value = [FaceSample(0, face.box, feature=np.float32([0, 1, 0]))]
        for now in (2, 2.2, 2.4):
            output = observe([a], now)
            np.testing.assert_array_equal(output.image, scene([a]))
            self.assertFalse(p.can_hide())
        encoder.detect.return_value = [face]
        for now in np.arange(2.6, 7, .2):
            observe([a], float(now))
        self.assertEqual(p.phase, "vanished")
        self.assertTrue(p.can_hide())

    def test_overlap_reveals_everyone_then_automatically_resumes_same_owner(self):
        encoder, identity, a, face = self.setup_identity()
        clock = [1.0]
        p = Pipeline(Settings(), Mock(), Mock(), clock=lambda: clock[0], identity=identity)
        p.shape = (180, 320, 3)
        p.field, p.noise = make_dissolve_fields(180, 320)
        p.background.install(BackgroundState(np.full(p.shape, 30, np.uint8), np.ones(p.shape[:2], bool), "empty"))
        p._background_mask = lambda frame, union, timestamp, now: union
        p._gesture = Mock()
        def observe(people, now):
            clock[0] = now
            return p.process(scene(people), people, now, round(now*1000), now=now)
        for now in (1., 1.2, 1.4):
            observe([a], now)
        p.settings.mode = "teleport"
        p.phase, p.started = "vanished", 1.4
        b = person((80, 10, 175, 170))
        encoder.detect.return_value = [face, FaceSample(1, (130, 20, 170, 65), feature=np.float32([0, 1, 0]))]
        output = observe([a, b], 1.6)
        self.assertFalse(p.can_hide())
        np.testing.assert_array_equal(output.image, scene([a, b]))
        b = person((190, 10, 285, 170))
        encoder.detect.return_value = [face, FaceSample(1, (215, 20, 255, 65), feature=np.float32([0, 1, 0]))]
        for now in (1.8, 2., 2.2, 2.4):
            output = observe([b, a], now)
        self.assertTrue(p.can_hide())
        self.assertEqual(p.phase, "vanished")
        self.assertIs(p.tracker.person, a)
        self.assertTrue(p.latched, "A held Teleport pose must not toggle again after automatic recovery")
        np.testing.assert_array_equal(output.image[b.mask > .5], scene([b, a])[b.mask > .5])
        self.assertLess(output.image[100, 60].mean(), scene([a])[100, 60].mean())
        p._gesture = Pipeline._gesture.__get__(p, Pipeline)
        p.recognizer.recognize_teleport.return_value = True
        for now in np.arange(2.6, 4.3, .2):
            observe([b, a], float(now))
        self.assertEqual(p.phase, "vanished", "A held pose is not a fresh return gesture")
