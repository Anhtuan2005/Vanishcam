"""Capture regressions: native camera mode, no FPS setter, fitted shared output."""
import unittest
from unittest.mock import Mock
import numpy as np
from local_app.camera_io import CapturePump, fit_frame
from local_app.settings import Settings


class CaptureRegressions(unittest.TestCase):
    def test_native_four_by_three_is_letterboxed_without_stretching(self):
        frame = np.full((480, 640, 3), (10, 70, 200), np.uint8)
        fitted = fit_frame(frame, 960, 540, "contain")
        self.assertEqual(fitted.shape, (540, 960, 3))
        self.assertTrue((fitted[:, :120] == 0).all())
        self.assertTrue((fitted[:, 840:] == 0).all())
        np.testing.assert_array_equal(fitted[270, 480], (10, 70, 200))

    def test_matching_output_size_needs_no_resize(self):
        frame = np.full((540, 960, 3), 42, np.uint8)
        self.assertIs(fit_frame(frame, 960, 540), frame)

    def test_first_frame_does_not_require_driver_accepting_fps_changes(self):
        capture = Mock()
        capture.set.side_effect = RuntimeError("Driver rejects FPS configuration")
        native = np.full((480, 640, 3), 42, np.uint8)
        pump = CapturePump(lambda *args: (capture, native), Settings())
        publish = pump.slot.put

        def first_frame(value):
            publish(value)
            pump.stop()

        pump.slot.put = first_frame
        pump.run()
        self.assertIsNone(pump.error)
        self.assertIs(pump.slot.get()[2], native)
        capture.set.assert_not_called()
        capture.release.assert_called_once()


if __name__ == "__main__":
    unittest.main()
