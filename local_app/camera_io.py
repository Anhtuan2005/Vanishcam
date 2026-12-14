"""Single-slot camera capture and independent paced virtual-camera output."""
from __future__ import annotations

import threading
import time
import numpy as np
from dataclasses import dataclass


def fit_frame(frame, width, height, framing="cover"):
    """Keep aspect ratio: crop to fill, or explicitly contain with side bars."""
    if frame.shape[:2] == (height, width):
        return np.ascontiguousarray(frame)
    import cv2
    h, w = frame.shape[:2]
    if framing == "cover":
        if w*height > h*width:
            cropped_w = max(1, round(h*width/height))
            x = (w-cropped_w)//2
            frame = frame[:, x:x+cropped_w]
        elif w*height < h*width:
            cropped_h = max(1, round(w*height/width))
            y = (h-cropped_h)//2
            frame = frame[y:y+cropped_h]
        interpolation = cv2.INTER_AREA if frame.shape[1] > width or frame.shape[0] > height else cv2.INTER_CUBIC
        return np.ascontiguousarray(cv2.resize(frame, (width, height), interpolation=interpolation))
    if framing != "contain":
        raise ValueError("Unknown framing mode")
    scale = min(width / w, height / h)
    nw, nh = max(1, min(width, round(w * scale))), max(1, min(height, round(h * scale)))
    interpolation = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    resized = cv2.resize(frame, (nw, nh), interpolation=interpolation)
    output = np.zeros((height, width, 3), np.uint8)
    x, y = (width - nw) // 2, (height - nh) // 2
    output[y:y + nh, x:x + nw] = resized
    return output


class LatestSlot:
    def __init__(self):
        self.lock = threading.Lock()
        self.value = None

    def put(self, value):
        with self.lock:
            self.value = value

    def get(self):
        with self.lock:
            return self.value


@dataclass(frozen=True)
class InferenceFrame:
    frame_id: int
    captured_at: float
    completed_at: float
    frame: np.ndarray
    people: list
    capacity_limited: bool
    inference_seconds: float = 0


class InferencePump(threading.Thread):
    """One in-flight inference and one latest input, never an accumulating queue."""
    def __init__(self, detector):
        super().__init__(name="VanishCam-inference", daemon=True)
        self.detector = detector
        self.input, self.output = LatestSlot(), LatestSlot()
        self.stopping = threading.Event()
        self.error = None
        self.frames = 0

    def run(self):
        previous = None
        try:
            while not self.stopping.is_set():
                item = self.input.get()
                if item is None or item[0] == previous:
                    self.stopping.wait(.002)
                    continue
                frame_id, captured_at, frame = item
                started = time.perf_counter()
                people = self.detector.detect(frame)
                previous = frame_id
                self.frames += 1
                if not self.stopping.is_set():
                    self.output.put(InferenceFrame(frame_id, captured_at, time.perf_counter(), frame,
                        people, self.detector.capacity_limited, time.perf_counter()-started))
        except Exception as error:
            self.error = str(error)

    def stop(self):
        self.stopping.set()


class CapturePump(threading.Thread):
    def __init__(self, opener, settings):
        super().__init__(name="VanishCam-capture", daemon=True)
        self.opener, self.settings = opener, settings
        self.slot = LatestSlot()
        self.stopping = threading.Event()
        self.error = None
        self.frames = 0
        self.capture = None
        self.backend = "Đang mở camera…"

    def run(self):
        capture = None
        try:
            capture, frame = self.opener(self.settings.camera, self.settings.width, self.settings.height)
            self.capture = capture
            self.backend = getattr(capture, "backend", "Chế độ gốc")
            while not self.stopping.is_set():
                self.frames += 1
                stamp = getattr(capture, "captured_at", 0.)
                self.slot.put((self.frames, stamp if isinstance(stamp, (int, float)) and stamp > 0 else time.perf_counter(), frame))
                for _ in range(12):
                    if self.stopping.is_set():
                        return
                    ok, frame = capture.read()
                    if ok and frame is not None and frame.size:
                        break
                    self.stopping.wait(.04)
                else:
                    raise RuntimeError("Camera ngừng trả hình. Kiểm tra cáp, quyền camera và bấm Khởi động lại.")
        except Exception as error:
            self.error = str(error)
        finally:
            if capture is not None:
                capture.release()

    def stop(self):
        self.stopping.set()
        interrupt = getattr(self.capture, "interrupt", None)
        if callable(interrupt):
            interrupt()


class VirtualOutput(threading.Thread):
    def __init__(self, opener, sender, args, width, height):
        super().__init__(name="VanishCam-output", daemon=True)
        self.opener, self.sender, self.args = opener, sender, args
        self.width, self.height = width, height
        self.slot = LatestSlot()
        self.stopping = threading.Event()
        self.status = "Đang kết nối webcam ảo…"
        self.error = None
        self.sent = self.repeated = 0
        self.required = args.virtual_camera is True or bool(args.virtual_backend or args.virtual_device)

    def run(self):
        camera = None
        try:
            camera = self.opener(self.args, self.width, self.height)
            if camera is None:
                self.status = "Chỉ preview. Cài OBS rồi khởi động lại để dùng webcam ảo."
                return
            self.status = f"Đang phát: {camera.device}"
            deadline, previous_id = time.perf_counter(), None
            blank = np.zeros((self.height, self.width, 3), np.uint8)
            while not self.stopping.is_set():
                output = self.slot.get()
                if output is None or time.perf_counter() - output.completed_at > .75:
                    frame = blank
                else:
                    frame = output.image
                    if output.frame_id == previous_id:
                        self.repeated += 1
                    previous_id = output.frame_id
                self.sender(camera, frame)
                self.sent += 1
                deadline += 1 / self.args.fps
                now = time.perf_counter()
                if deadline < now:
                    deadline = now
                self.stopping.wait(max(0, deadline - now))
        except Exception as error:
            self.error = str(error)
            self.status = "Webcam ảo lỗi. Dừng Virtual Camera trong OBS rồi kết nối lại. " + str(error)
        finally:
            if camera is not None:
                camera.close()

    def stop(self):
        self.stopping.set()
