"""No physical capture: exercise framing, bounded IPC and safe HD fallback."""
import io
import threading
import subprocess
import sys
import time
import unittest
from unittest.mock import Mock, patch
import cv2
import numpy as np

from local_app.camera_host import HEADER, MAX_FRAME_BYTES, read_packet, hd_format, open_desktop_camera, check_host, CameraClient, HDSource
from local_app.camera_io import fit_frame


class CameraHostTests(unittest.TestCase):
    def test_four_by_three_fills_without_bars_or_stretching(self):
        frame = np.full((480, 640, 3), (10, 70, 200), np.uint8)
        frame[:60] = (20, 30, 40)
        frame[420:] = (50, 60, 70)
        frame[200:280, 280:360] = (240, 240, 240)
        actual = fit_frame(frame, 960, 540)
        expected = cv2.resize(frame[60:420], (960, 540), interpolation=cv2.INTER_CUBIC)
        np.testing.assert_array_equal(actual, expected)
        self.assertTrue(actual.flags.c_contiguous)
        self.assertFalse(np.any(np.all(actual == 0, axis=2)))

    def test_wide_input_crops_sides_and_hd_downsamples_once(self):
        rng = np.random.default_rng(12)
        frame = rng.integers(1, 255, (720, 1280, 3), np.uint8)
        np.testing.assert_array_equal(fit_frame(frame, 960, 540), cv2.resize(frame, (960, 540), interpolation=cv2.INTER_AREA))
        np.testing.assert_array_equal(fit_frame(frame, 640, 480), cv2.resize(frame[:, 160:1120], (640, 480), interpolation=cv2.INTER_AREA))

    def test_partial_pipe_reads_preserve_bgr_and_shape(self):
        class Partial(io.BytesIO):
            def read(self, n):
                return super().read(min(3, n))
        image = np.full((4, 6, 3), (7, 31, 203), np.uint8)
        data = HEADER.pack(b"VFRM", 6, 4, image.nbytes, 2.)+image.tobytes()
        kind, w, h, stamp, payload = read_packet(Partial(data))
        self.assertEqual((kind, w, h, stamp), (b"VFRM", 6, 4, 2.))
        np.testing.assert_array_equal(np.frombuffer(payload, np.uint8).reshape(h, w, 3), image)

    def test_broken_or_oversized_packets_are_rejected_before_allocation(self):
        for packet in (HEADER.pack(b"NOPE", 1, 1, 3, 0.),
                       HEADER.pack(b"VFRM", 5, 5, 3, 0.),
                       HEADER.pack(b"VFRM", 1, 1, MAX_FRAME_BYTES+1, 0.)):
            with self.assertRaises(RuntimeError):
                read_packet(io.BytesIO(packet))
        with self.assertRaises(EOFError):
            read_packet(io.BytesIO(b"VFR"))

    def test_hd_selects_only_advertised_mjpeg_not_slow_yuy2_or_unsupported_size(self):
        formats = [dict(index=i, media_type_str=codec, width=w, height=h, min_framerate=fps, max_framerate=fps)
            for i, codec, w, h, fps in ((0, "YUY2", 1280, 720, 10), (2, "MJPG", 640, 480, 30), (4, "MJPG", 1280, 720, 30))]
        self.assertEqual(hd_format(formats)["index"], 4)
        self.assertIsNone(hd_format(formats[:2]))

    def test_failed_hd_releases_child_and_falls_back_to_native(self):
        hd, native = Mock(), Mock()
        hd.read.side_effect = RuntimeError("Unsupported HD")
        native.read.return_value = (True, np.ones((480, 640, 3), np.uint8))
        native.backend = "Native"
        factory = Mock(side_effect=[hd, native])
        with patch("local_app.camera_host.platform.system", return_value="Windows"):
            camera, frame = open_desktop_camera(0, 960, 540, client_factory=factory)
        self.assertIs(camera, native)
        self.assertEqual(frame.shape, (480, 640, 3))
        hd.release.assert_called_once()
        self.assertEqual([c.args[1] for c in factory.call_args_list], ["hd", "native"])

    def test_cancelled_open_does_not_start_another_host(self):
        cancel = threading.Event()
        cancel.set()
        factory = Mock()
        with patch("local_app.camera_host.platform.system", return_value="Windows"):
            with self.assertRaises(RuntimeError):
                open_desktop_camera(0, 960, 540, client_factory=factory, cancel=cancel)
        factory.assert_not_called()

    def test_real_host_bootstrap_and_cleanup_without_camera_access(self):
        check_host()

    def test_stalled_child_is_killed_and_reader_is_released(self):
        launch = subprocess.Popen
        def stalled(command, **options):
            return launch([sys.executable, "-B", "-c", "import time; time.sleep(30)"], **options)
        with patch("local_app.camera_host.subprocess.Popen", side_effect=stalled):
            camera = CameraClient(0, "probe")
        start = time.perf_counter()
        camera.release()
        camera.release()  # Idempotent cleanup from stop and finally.
        self.assertLess(time.perf_counter()-start, 4)
        self.assertIsNotNone(camera.process.poll())
        self.assertFalse(camera.reader.is_alive())

    def test_frame_timestamp_is_not_replaced_by_a_newer_callback(self):
        source = HDSource.__new__(HDSource)
        source.condition = threading.Condition()
        source.sequence = source.seen = 0
        source.captured_at = source.latest_stamp = 0.
        source.graph = Mock()
        frame = np.full((720, 1280, 3), 70, np.uint8)
        with patch("local_app.camera_host.time.perf_counter", side_effect=[1., 2.]):
            source._frame(frame)
            ok, first = source.read()
            source._frame(frame+1)
        self.assertTrue(ok)
        self.assertEqual(source.captured_at, 1.)
        self.assertEqual(first[0, 0, 0], 70)
