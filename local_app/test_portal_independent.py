"""A circle works from bare-camera state, independent of cloak calibration."""
import unittest
from unittest.mock import Mock
import numpy as np

from local_app.mystic_gesture import MysticMotion,MagicGesture
from local_app.mystic_sequence import DoctorStrange
from local_app.test_mystic_sequence import hand
from local_app import test_mystic_runtime as fixture


class IndependentPortalTests(unittest.TestCase):
    def test_nearly_closed_sparse_circle_completes_instead_of_stalling(self):
        # A natural circle sampled at low FPS: the last fifth is lost to blur.
        path = ((.0, .5275, .3051), (.1, .5688, .2039), (.7, .4175, .2588),
                (.8, .4425, .1673), (1.1, .6404, .0746), (1.2, .6368, .0727),
                (1.3, .7584, .1647), (1.4, .7571, .2275), (1.5, .6797, .3332))
        motion = MysticMotion()
        mask = np.zeros((180,320),np.float32); mask[40:,100:200] = 1
        effect = DoctorStrange(mask, wear_cloak=False)
        # The stationary anchor hand remains visible during drawing-hand gaps.
        points = dict((round(t,1),(x,y)) for t,x,y in path)
        for i in range(16):
            t = round(i*.1,1)
            hands = [hand(.18,.6)]
            if t in points:
                x,y = points[t]
                h = hand(x,y/.5625+.05); h[8] = (x,y/.5625)
                hands.append(h)
            event = motion.update(hands, 1+t, effect.stage, (540,960,3))
            effect.gesture(event,t)
        self.assertEqual(effect.stage,'portal')
        frame = np.full((180,320,3),100,np.uint8); clean = np.full_like(frame,30)
        np.testing.assert_array_equal(effect.render(frame,clean,mask,5.), clean)

    def test_half_circle_and_back_and_forth_waves_never_open_portal(self):
        for angles in (np.linspace(0,np.pi*1.5,18), np.sin(np.linspace(0,8,40))*1.5):
            motion = MysticMotion(); events = []
            for i,a in enumerate(angles):
                e = motion.update([hand(.6+.11*np.cos(a),.4+.11*np.sin(a)/.5625)],
                                  1+i*.07,'ready',(540,960,3))
                if e: events.append(e.kind)
            self.assertNotIn('circle', events)

    def test_circle_is_recognized_before_a_cloak_is_summoned(self):
        for direction in (-1,1):
            motion=MysticMotion();stage='ready';events=[]
            for i,a in enumerate(np.linspace(0,direction*np.pi*2,24)):
                event=motion.update([hand(.6+.11*np.cos(a),.45+.11*np.sin(a)/.5625)],
                                    1+i*.06,stage,(540,960,3))
                if event:
                    events.append(event.kind)
                    if event.kind=='drawing':stage='drawing'
            self.assertIn('circle',events)
            self.assertNotIn('flick',events)

    def test_pipeline_draws_then_opens_without_body_measurement_or_clap(self):
        runtime,owner,face,encoder,frame=fixture.MysticRuntimeTests().setup_runtime(measured=False)
        runtime.recognizer.recognize_mystic.return_value=MagicGesture('drawing',.5,center=(.7,.5),radius=.1)
        runtime.process(frame,[owner],1.6,1600,now=1.6)
        self.assertIsNotNone(runtime.magic)
        self.assertFalse(runtime.magic.wear_cloak)
        self.assertEqual(runtime.magic.stage,'drawing')
        runtime.recognizer.recognize_mystic.return_value=MagicGesture('circle',1.,center=(.7,.5),radius=.1)
        runtime.process(frame,[owner],1.7,1700,now=1.7)
        self.assertEqual(runtime.magic.stage,'portal')
        self.assertFalse(runtime.body_calibration.ready)

    def test_manual_portal_has_no_cloak_measurement_dependency(self):
        runtime,owner,face,encoder,frame=fixture.MysticRuntimeTests().setup_runtime(measured=False)
        runtime.sound=Mock()
        self.assertTrue(runtime.open_mystic_portal(1.6))
        self.assertFalse(runtime.magic.wear_cloak)
        self.assertEqual(runtime.magic.stage,'portal')
        self.assertEqual(runtime.pending_magic_cue,'portal')
        runtime.process(frame,[owner],1.7,1700,now=1.7)
        runtime.process(frame,[owner],1.8,1800,now=1.8)
        runtime.sound.play.assert_called_once_with('portal')

    def test_bare_portal_never_renders_or_plays_a_cloak(self):
        mask=np.zeros((180,320),np.float32);mask[20:175,100:190]=1.
        frame=np.full((180,320,3),80,np.uint8);clean=np.full_like(frame,30)
        effect=DoctorStrange(mask,wear_cloak=False)
        effect._cloak=Mock(side_effect=AssertionError('Unexpected cloak'))
        effect.gesture(MagicGesture('drawing',.4,center=(.72,.5),radius=.1),0.)
        effect.render(frame,clean,mask,.2)
        self.assertEqual(effect.gesture(MagicGesture('circle',1.),.3),'portal')
        effect.render(frame,clean,mask,1.)
        np.testing.assert_array_equal(effect.render(frame,clean,mask,4.),clean)
        effect._cloak.assert_not_called()

    def test_abandoned_bare_trace_returns_to_camera_without_equipping_a_cloak(self):
        runtime,owner,face,encoder,frame=fixture.MysticRuntimeTests().setup_runtime(measured=False)
        runtime.recognizer.recognize_mystic.return_value=MagicGesture('drawing',.4)
        runtime.process(frame,[owner],1.6,1600,now=1.6)
        runtime.magic._cloak=Mock(side_effect=AssertionError('Unexpected cloak'))
        runtime.recognizer.recognize_mystic.return_value=None
        runtime.process(frame,[owner],4.,4000,now=4.)
        self.assertIsNone(runtime.magic)
        self.assertEqual(runtime.phase,'ready')

    def test_unverified_owner_cannot_use_the_independent_manual_portal(self):
        runtime,owner,face,encoder,frame=fixture.MysticRuntimeTests().setup_runtime(measured=False)
        runtime.tracker.clear()
        self.assertFalse(runtime.open_mystic_portal(1.6))
        self.assertIsNone(runtime.magic)
