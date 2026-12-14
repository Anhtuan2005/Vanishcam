"""Real room capture must not infer a missing body-sized patch."""
import unittest
from unittest.mock import Mock
import numpy as np

from local_app.background import RoomScan, BackgroundState
from local_app.pipeline import Pipeline
from local_app.settings import Settings
from local_app import test_desktop_pipeline as fixtures
from local_app.test_desktop_pipeline import person


class RoomScanTests(unittest.TestCase):
    def setUp(self):
        y, x = np.mgrid[:180, :320]
        self.room = np.stack((x % 251, y % 251, (x+y) % 251), axis=2).astype(np.uint8)
        self.center = person((110, 35, 210, 180))
        self.left = person((0, 35, 100, 180))
        self.right = person((220, 35, 320, 180))

    def feed(self, scan, owner, start, other=None):
        mask = owner.mask.copy()
        if other is not None:
            mask = np.maximum(mask, other.mask)
        frame = self.room.copy()
        frame[mask > .5] = (11, 250, 10)
        for i in range(10):
            scan.update(frame, mask, owner.mask, start+i*.15)

    def test_staying_in_frame_then_moving_both_sides_captures_exact_room(self):
        scan = RoomScan(self.room.shape, self.center.mask, 0.)
        self.feed(scan, self.center, 0.)
        self.assertFalse(scan.done)
        self.assertLess(scan.progress, .1)
        self.feed(scan, self.left, 1.5)
        self.feed(scan, self.right, 3.)
        self.assertFalse(scan.done, 'Return to the original position before finishing')
        self.feed(scan, self.center, 4.5)
        self.assertTrue(scan.done)
        state = scan.finish()
        self.assertEqual(state.source, 'scanned')
        np.testing.assert_array_equal(state.image[scan.required], self.room[scan.required])
        self.assertTrue(state.observed[scan.required].all())

    def test_bystander_and_missing_segmentation_cannot_become_background(self):
        scan = RoomScan(self.room.shape, self.center.mask, 0.)
        other = person((145, 60, 175, 150))
        self.feed(scan, self.center, 0.)
        self.feed(scan, self.left, 1.5, other)
        # One detector miss is insufficient to bake the other person into the plate.
        frame = self.room.copy(); frame[other.mask > .5] = 255
        scan.update(frame, self.left.mask, self.left.mask, 3.)
        self.feed(scan, self.right, 3.2, other)
        self.feed(scan, self.center, 5., other)
        self.assertFalse(scan.done)
        self.assertFalse(scan.observed[100, 160])
        with self.assertRaises(ValueError):
            scan.finish()

    def test_long_frame_gap_restarts_stability_evidence(self):
        scan = RoomScan(self.room.shape, self.center.mask, 0.)
        self.feed(scan, self.center, 0.)
        for at in (2., 3., 4., 5.):
            scan.update(self.room, self.left.mask, self.left.mask, at)
        self.assertFalse(scan.observed[100, 160])

    def test_pipeline_blocks_unscanned_pixels_and_retains_plate_across_modes(self):
        scan = RoomScan(self.room.shape, self.center.mask, 0.)
        self.feed(scan, self.center, 0.)
        self.feed(scan, self.left, 1.5)
        self.feed(scan, self.right, 3.)
        self.feed(scan, self.center, 4.5)
        pipe = Pipeline(Settings(), Mock(), Mock())
        pipe.shape = self.room.shape
        pipe.background.install(scan.finish())
        pipe.tracker.person, pipe.tracker.state = self.center, 'LOCKED'
        pipe.mask_current = True
        self.assertTrue(pipe.can_hide())
        pipe.background.state.observed[90:120,140:170] = False
        self.assertFalse(pipe.can_hide(), 'Never fall back to inferred pixels in scanned mode')
        pipe.background.state.observed[90:120,140:170] = True
        memory = {}
        pipe.save_background(memory)
        resumed = Pipeline(Settings(mode='mystic'), Mock(), Mock())
        self.assertTrue(resumed.restore_background(memory, self.room.shape))
        np.testing.assert_array_equal(resumed.background.state.image, pipe.background.state.image)
        resumed.settings.mirror = False
        self.assertFalse(resumed.restore_background(memory, self.room.shape))

    def test_scan_through_pipeline_stays_live_and_ignores_vanish_commands(self):
        pipe = fixtures.PipelineTests().pipeline()
        owner = self.center
        frame = self.room.copy(); frame[owner.mask > .5] = (10,250,10)
        pipe.tracker.select([owner],frame,160,90,0.)
        self.assertTrue(pipe.start_room_scan(0.))
        self.assertFalse(pipe.vanish(0.))
        for i in range(12):
            output = pipe.process(frame,[owner],i*.15,round(i*150),now=i*.15)
            np.testing.assert_array_equal(output.image,frame)
        self.assertIsNotNone(pipe.room_scan)
        self.assertFalse(np.array_equal(pipe.room_scan.preview(frame),frame))
        np.testing.assert_array_equal(output.image,frame)
        self.assertEqual(pipe.phase,'ready')

    def test_scanned_room_replaces_body_opaquely_and_preserves_bystander(self):
        for mode in ('normal','teleport','naruto','spider','mystic'):
            with self.subTest(mode=mode):
                pipe = fixtures.PipelineTests().pipeline(mode)
                owner, other = self.center, person((20,40,65,150))
                frame = self.room.copy()
                frame[owner.mask > .5] = (10,250,10)
                frame[other.mask > .5] = (220,25,80)
                pipe.background.install(BackgroundState(self.room.copy(),np.ones(self.room.shape[:2],bool),'scanned'))
                pipe.tracker.select([owner,other],frame,160,90,1.)
                pipe.phase, pipe.started = 'vanished', 0.
                output = pipe.process(frame,[owner,other],1.1,1100,now=1.1)
                np.testing.assert_array_equal(output.image[owner.mask > .5],self.room[owner.mask > .5])
                np.testing.assert_array_equal(output.image[other.mask > .5],frame[other.mask > .5])
                pipe.background.state.observed[80:110,140:180] = False
                output = pipe.process(frame,[owner,other],1.2,1200,now=1.2)
                np.testing.assert_array_equal(output.image,frame)

    def test_invalid_plate_is_not_cached_after_camera_movement(self):
        pipe = fixtures.PipelineTests().pipeline()
        pipe.background.state.source = 'scanned'
        memory = {}
        pipe.save_background(memory)
        pipe.background.invalidate('Camera moved')
        pipe.save_background(memory)
        self.assertEqual(memory,{})
