"""Forehead occlusion is not a release or a fresh Teleport gesture."""
import unittest
import numpy as np

from local_app.pipeline import Pipeline
from local_app import test_desktop_pipeline as fixture
from local_app import test_mystic_runtime as identity_fixture
from local_app.test_vanish_cam import landmarks
from local_app.vanish_cam import teleport_pose_from_landmarks


class TeleportReliabilityTests(unittest.TestCase):
    def runtime(self):
        pipe = fixture.PipelineTests().pipeline('teleport')
        owner = fixture.person((30,20,100,160)); frame = fixture.scene([owner])
        pipe.select([owner],frame,60,80,0.)
        pipe._gesture = Pipeline._gesture.__get__(pipe,Pipeline)
        pipe.recognizer.last_near_forehead = True
        pipe.recognizer.last_hand_count = 1
        return pipe,owner,frame

    def sample(self,pipe,owner,frame,t,matched,near=True,hands=1):
        pipe.recognizer.recognize_teleport.return_value = matched
        pipe.recognizer.last_near_forehead = near
        pipe.recognizer.last_hand_count = hands
        pipe._gesture(frame,owner,[],t,round(t*1000))

    def test_one_missing_hand_sample_does_not_restart_the_hold(self):
        pipe,owner,frame=self.runtime()
        for t,match in ((1.,True),(1.2,True),(1.4,False),(1.6,True),(1.8,True),(2.,True)):
            self.sample(pipe,owner,frame,t,match,hands=1 if match else 0)
        self.assertEqual(pipe.phase,'vanishing')

    def test_failed_pose_geometry_does_not_rearm_while_hand_remains_at_forehead(self):
        pipe,owner,frame=self.runtime()
        for t in (1.,1.2,1.4,1.6,1.8,2.):self.sample(pipe,owner,frame,t,True)
        self.assertEqual(pipe.phase,'vanishing')
        pipe.phase='vanished'
        for t in (2.4,2.6,2.8,3.,3.2):self.sample(pipe,owner,frame,t,False)
        for t in (3.4,3.6,3.8,4.,4.2,4.4,4.6):self.sample(pipe,owner,frame,t,True)
        self.assertEqual(pipe.phase,'vanished')
        for t in (5.,5.2,5.4):self.sample(pipe,owner,frame,t,False,near=False)
        for t in (5.6,5.8,6.,6.2,6.4,6.6,6.8):self.sample(pipe,owner,frame,t,True)
        self.assertEqual(pipe.phase,'appearing')

    def test_long_observation_gap_cannot_finish_old_hold(self):
        pipe,owner,frame=self.runtime()
        self.sample(pipe,owner,frame,1.,True)
        self.sample(pipe,owner,frame,1.2,True)
        self.sample(pipe,owner,frame,3.,True)
        self.assertEqual(pipe.phase,'ready')

    def test_missing_forehead_is_unknown_not_a_lowered_hand(self):
        pipe,owner,frame=self.runtime()
        pipe.phase,pipe.latched='vanished',True
        for t in (1.,1.2,1.4,1.6,1.8,2.):
            self.sample(pipe,owner,frame,t,False,near=None,hands=1)
        self.assertTrue(pipe.latched)

    def test_partly_hidden_fingers_need_prior_confirmed_pose(self):
        # Measured foreshortening pattern: camera sees the back of the hand.
        p=np.array([[0,0,0],[1.46,-47.93,9.43],[-22.72,-79.92,12.95],[-50.68,-83.85,14.54],
                    [-73.11,-70.27,15],[-38.27,-106.49,7.11],[-67.37,-93.48,4.02],[-65.24,-74.09,-.49],
                    [-53.43,-64.27,-4.07],[-67.85,-95.12,.04],[-95.4,-82.88,2.09],[-89.94,-63.84,1.89],
                    [-73.66,-53.99,1.1],[-90.07,-72.6,-6.01],[-108.68,-53.7,-4.62],[-95.64,-38.25,-4.51],
                    [-77.46,-35.49,-6.09],[-105.89,-44.48,-11.42],[-112.02,-21.94,-15.01],
                    [-96.07,-10.1,-14.73],[-79.98,-9.29,-13.31]],np.float32)
        points=landmarks((p+(200,200,0))/500)
        forehead=(136,140)
        self.assertFalse(teleport_pose_from_landmarks(points,forehead,230,500,500))
        self.assertTrue(teleport_pose_from_landmarks(points,forehead,230,500,500,occluded=True))
        self.assertFalse(teleport_pose_from_landmarks(points,(136,400),230,500,500,occluded=True))

    def test_current_owned_hand_occlusion_preserves_existing_identity_lock(self):
        pipe,owner,face,encoder,frame=identity_fixture.MysticRuntimeTests().setup_runtime()
        pipe.settings.mode='teleport'
        encoder.detect.return_value=[type(face)(0,face.box,feature=np.float32([0,1,0]))]
        pipe.recognizer.face_occluded=False
        def observe(*args):
            pipe.recognizer.face_occluded=True
            pipe.recognizer.last_near_forehead=True
            return True
        pipe.recognizer.recognize_teleport.side_effect=observe
        pipe.clock=lambda:1.8  # Native inference finishes after this frame's 1.6 timestamp.
        pipe.process(frame,[owner],1.6,1600,now=1.6)
        self.assertEqual(pipe.tracker.state,'LOCKED')

    def test_teleport_occlusion_cannot_extend_identity_grace_indefinitely(self):
        pipe,owner,face,encoder,frame=identity_fixture.MysticRuntimeTests().setup_runtime()
        pipe.settings.mode='teleport'
        encoder.detect.return_value=[type(face)(0,face.box,feature=np.float32([0,1,0]))]
        pipe.recognizer.face_occluded=True
        pipe.recognizer.recognize_teleport.return_value=True
        pipe.tracker.last_at=4.5
        pipe.process(frame,[owner],4.6,4600,now=4.6)
        self.assertNotEqual(pipe.tracker.state,'LOCKED')
        self.assertEqual(pipe.phase,'ready')

    def test_release_reveal_clears_partial_hold_and_occlusion(self):
        pipe,owner,frame=self.runtime()
        self.sample(pipe,owner,frame,1.,True)
        pipe.reveal()
        self.sample(pipe,owner,frame,1.8,True)
        self.assertEqual(pipe.phase,'ready')

    def test_hold_progress_and_release_instruction_follow_actual_state(self):
        from local_app.ui_state import journey
        pipe,owner,frame=self.runtime()
        for t in (1.,1.2,1.4):self.sample(pipe,owner,frame,t,True)
        progress = pipe.teleport_hold_progress()
        self.assertAlmostEqual(progress,.4)
        view=journey(dict(background_ready=True,can_hide=True,phase='ready',
                          teleport_hold_progress=progress,gesture_hint=pipe.teleport_hint()),
                     True,True,1,True,'teleport')
        self.assertIn('40%',view.title)
        self.assertTrue(view.busy)
        for t in (1.6,1.8,2.):self.sample(pipe,owner,frame,t,True)
        self.assertIsNone(pipe.teleport_hold_progress())
        self.assertIn('Hạ tay',pipe.teleport_hint())
