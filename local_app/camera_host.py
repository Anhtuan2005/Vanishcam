"""Bounded Windows capture host. Native driver calls never block the UI process."""
from __future__ import annotations

from contextlib import redirect_stdout
from pathlib import Path
import platform
import struct
import subprocess
import sys
import threading
import time
import numpy as np

HEADER = struct.Struct("<4sIIId")
MAX_FRAME_BYTES = 3840*2160*3


def read_exact(stream, count):
    parts = []
    remaining = count
    while remaining:
        part = stream.read(remaining)
        if not part:
            raise EOFError("Camera ngừng trả dữ liệu.")
        parts.append(part)
        remaining -= len(part)
    return b"".join(parts)


def read_packet(stream):
    kind, width, height, size, stamp = HEADER.unpack(read_exact(stream, HEADER.size))
    if kind not in (b"VFRM", b"VINF", b"VERR") or not 0 < size <= MAX_FRAME_BYTES:
        raise RuntimeError("Dữ liệu camera không hợp lệ.")
    if kind == b"VFRM" and (not width or not height or width*height*3 != size):
        raise RuntimeError("Kích thước camera không hợp lệ.")
    return kind, width, height, stamp, read_exact(stream, size)


class CameraClient:
    def __init__(self, index, mode):
        if getattr(sys, "frozen", False):
            command = [sys.executable, "--capture-host", mode, str(index)]
        else:
            command = [sys.executable, "-B", str(Path(__file__).with_name("vanish_cam.py")), "--capture-host", mode, str(index)]
        # A detached Windows child cannot inherit a parent's console stderr
        # handle (WinError 50). Errors travel through the framed VERR packet.
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            bufsize=0, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.condition = threading.Condition()
        self.sequence = self.seen = 0
        self.frame = None
        self.stamp = self.captured_at = 0.
        self.backend, self.error = "Đang mở camera…", None
        self.closed = False
        self.reader = threading.Thread(target=self._receive, name="VanishCam-camera-pipe", daemon=True)
        self.reader.start()

    def _receive(self):
        try:
            while True:  # Drain until EOF, including while a graceful stop is pending.
                kind, w, h, stamp, payload = read_packet(self.process.stdout)
                if kind == b"VINF":
                    self.backend = payload.decode("utf-8")
                elif kind == b"VERR":
                    raise RuntimeError(payload.decode("utf-8"))
                else:
                    frame = np.frombuffer(payload, np.uint8).reshape(h, w, 3)
                    with self.condition:
                        self.sequence += 1
                        self.frame, self.stamp = frame, stamp
                        self.condition.notify_all()
        except Exception as error:
            with self.condition:
                self.error = str(error)
                self.condition.notify_all()

    def read(self, timeout=2.):
        with self.condition:
            ready = self.condition.wait_for(lambda: self.sequence != self.seen or self.error or self.closed, timeout)
            if self.sequence != self.seen:
                self.seen = self.sequence
                self.captured_at = self.stamp
                return True, self.frame
            if self.error and not self.closed:
                raise RuntimeError(self.error)
            return False, None

    def release(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.process.stdin.write(b"x")
            self.process.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.process.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=2)
        self.reader.join(timeout=1)
        self.process.stdout.close()
        with self.condition:
            self.condition.notify_all()

    interrupt = release


def open_desktop_camera(index, width, height, quality="auto", client_factory=None, cancel=None):
    if platform.system() != "Windows":
        try:
            from .vanish_cam import open_camera
        except ImportError:
            from vanish_cam import open_camera
        return open_camera(index, width, height)
    factory = client_factory or CameraClient
    reasons = []
    for mode in (("hd", "native") if quality == "auto" else ("native",)):
        if cancel is not None and cancel.is_set():
            break
        camera = None
        try:
            camera = factory(index, mode)
            deadline = time.perf_counter()+5.
            while time.perf_counter() < deadline:
                if cancel is not None and cancel.is_set():
                    raise RuntimeError("Đã hủy mở camera.")
                ok, frame = camera.read(timeout=.1)
                if ok:
                    if mode == "native" and reasons:
                        camera.backend = "Tương thích · " + camera.backend
                    return camera, frame
            raise RuntimeError("Camera chưa trả hình trong 5 giây.")
        except Exception as error:
            reasons.append(f"{mode}: {error}")
            if camera is not None:
                camera.release()
    raise RuntimeError("Không mở được camera. Đóng ứng dụng khác đang dùng webcam rồi thử lại. " + "; ".join(reasons))


def hd_format(formats):
    return next((f for f in formats if f["media_type_str"] == "MJPG"
        and (f["width"], abs(f["height"])) == (1280, 720)
        and max(f["min_framerate"], f["max_framerate"]) >= 24), None)


class HDSource:
    def __init__(self, index):
        from pygrabber.dshow_graph import FilterGraph
        self.graph = FilterGraph()
        self.condition = threading.Condition()
        self.sequence = self.seen = 0
        self.frame, self.captured_at, self.latest_stamp = None, 0., 0.
        self.graph.add_video_input_device(index)
        selected = hd_format(self.graph.get_input_device().get_formats())
        if selected is None:
            raise RuntimeError("Camera không công bố chế độ MJPEG 1280×720 từ 24 FPS.")
        # Apply exactly one advertised media type, before connecting the graph.
        # Never step through unsupported OpenCV width/height property pairs.
        self.graph.get_input_device().set_format(selected["index"])
        self.graph.add_sample_grabber(self._frame)
        self.graph.add_null_render()
        self.graph.prepare_preview_graph()
        self.graph.run()
        self.graph.grab_frame()
        self.backend = "HD 1280×720 · MJPEG · DirectShow"

    def _frame(self, frame):
        stamp = time.perf_counter()
        owned = np.ascontiguousarray(frame)
        with self.condition:
            self.latest_stamp, self.frame = stamp, owned
            self.sequence += 1
            self.condition.notify_all()
        self.graph.grab_frame()  # Keep capturing, independently of IPC/render work.

    def read(self):
        with self.condition:
            if not self.condition.wait_for(lambda: self.sequence != self.seen, 3. if not self.seen else 1.):
                raise RuntimeError("Camera HD ngừng trả khung hình.")
            self.seen = self.sequence
            self.captured_at = self.latest_stamp
            if self.frame.shape != (720, 1280, 3):
                raise RuntimeError("Camera không trả đúng chế độ HD đã chọn.")
            return True, self.frame

    def release(self):
        self.graph.stop()
        self.graph.remove_filters()


class NativeSource:
    def __init__(self, index):
        import cv2
        self.capture = None
        for name, backend in (("Media Foundation", cv2.CAP_MSMF), ("Tự động", cv2.CAP_ANY), ("DirectShow", cv2.CAP_DSHOW)):
            camera = cv2.VideoCapture(index, backend)
            if camera.isOpened():
                self.capture, self.backend = camera, name + " · chế độ gốc"
                return
            camera.release()
        raise RuntimeError("Không mở được webcam ở chế độ tương thích.")

    def read(self):
        ok, frame = self.capture.read()
        self.captured_at = time.perf_counter()
        return ok, frame

    def release(self):
        self.capture.release()


def run_host(mode, index):
    """Small hidden child entry point, before MediaPipe/Qt imports in the EXE."""
    output = sys.stdout.buffer
    stopped = threading.Event()
    def stop_on_input():
        sys.stdin.buffer.read(1)
        stopped.set()
    threading.Thread(target=stop_on_input, daemon=True).start()
    def packet(kind, data, width=0, height=0, stamp=0.):
        output.write(HEADER.pack(kind, width, height, len(data), stamp))
        output.write(data)
        output.flush()
    source = None
    try:
        if mode == "probe":
            packet(b"VINF", b"Capture host self-test")
            frame = np.full((6, 8, 3), (7, 31, 203), np.uint8)
            packet(b"VFRM", memoryview(frame).cast("B"), 8, 6, time.perf_counter())
            stopped.wait(2)
            return
        with redirect_stdout(sys.stderr):
            source = HDSource(index) if mode == "hd" else NativeSource(index)
        packet(b"VINF", source.backend.encode("utf-8"))
        failures = 0
        while not stopped.is_set():
            with redirect_stdout(sys.stderr):
                ok, frame = source.read()
            if stopped.is_set():
                break
            if not ok or frame is None:
                failures += 1
                if failures >= 12:
                    raise RuntimeError("Camera ngừng trả hình.")
                stopped.wait(.04)
                continue
            failures = 0
            frame = np.ascontiguousarray(frame)
            h, w = frame.shape[:2]
            packet(b"VFRM", memoryview(frame).cast("B"), w, h, source.captured_at)
    except (BrokenPipeError, OSError):
        pass
    except Exception as error:
        packet(b"VERR", str(error).encode("utf-8"))
    finally:
        if source is not None:
            with redirect_stdout(sys.stderr):
                source.release()


def check_host():
    camera = CameraClient(0, "probe")
    try:
        ok, frame = camera.read(timeout=5.)
        if not ok or frame.shape != (6, 8, 3) or not np.all(frame == (7, 31, 203)):
            raise RuntimeError("Camera host self-test failed")
    finally:
        camera.release()
    if camera.process.poll() is None or camera.reader.is_alive():
        raise RuntimeError("Camera host did not stop")
