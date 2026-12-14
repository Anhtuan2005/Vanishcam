"""Hardware/model worker with bounded preview state, no Qt dependency."""
from __future__ import annotations

from dataclasses import replace
from collections import deque
from queue import Queue, Empty, Full
from types import SimpleNamespace
import threading
import time
import sys
import traceback
import cv2
import numpy as np

try:
    from . import vanish_cam as legacy
    from .camera_io import CapturePump, InferencePump, LatestSlot, VirtualOutput, fit_frame
    from .mask_projection import MaskProjector
    from .camera_host import open_desktop_camera
    from .diagnostics import Diagnostics
    from .person_instances import InstanceSegmenter
    from .pipeline import Pipeline
    from .session_identity import FaceEncoder, SessionIdentity
    from .cloak_mesh import release_renderer
    from .async_mystic import AsyncMysticRecognizer
    from .async_naruto import AsyncNarutoRecognizer
except ImportError:
    import vanish_cam as legacy
    from camera_io import CapturePump, InferencePump, LatestSlot, VirtualOutput, fit_frame
    from mask_projection import MaskProjector
    from camera_host import open_desktop_camera
    from diagnostics import Diagnostics
    from person_instances import InstanceSegmenter
    from pipeline import Pipeline
    from session_identity import FaceEncoder, SessionIdentity
    from cloak_mesh import release_renderer
    from async_mystic import AsyncMysticRecognizer
    from async_naruto import AsyncNarutoRecognizer


class DesktopWorker(threading.Thread):
    def __init__(self, settings, args, identity_memory=None, background_memory=None):
        super().__init__(name="VanishCam-processing", daemon=True)
        self.settings, self.args = replace(settings), args
        self.identity_memory = identity_memory
        self.background_memory = background_memory
        self.stopping = threading.Event()
        self.failed = False
        self.commands = Queue(maxsize=32)
        self.preview = LatestSlot()
        # Keep a few recent, exact hit-test frames for clicks emitted while Qt
        # and processing publish the next preview. Never hit-test a newer scene.
        self.selection_frames = deque(maxlen=8)
        self.status = LatestSlot()
        self.status.put({"message": "Đang tải model…", "model": "Đang tải", "tracking": "UNSELECTED", "virtual": "Chưa kết nối"})
        self.diagnostics = Diagnostics()

    def command(self, name, value=None):
        try:
            self.commands.put_nowait((name, value))
            return True
        except Full:
            return False

    def stop(self):
        self.stopping.set()

    def select_preview(self, pipeline, preview_id, now, point=None, current=None):
        history = list(self.selection_frames)
        index = next((i for i, item in enumerate(history) if item[0] == preview_id), None)
        chain = [] if index is None else history[index:]
        if chain and current is not None:
            captured_at, frame, people, safe = current
            chain.append((None, captured_at, frame, people, safe))
        times = [item[1] for item in chain]
        continuous = (bool(chain) and 0 <= now - times[0] <= 1.0
                      and 0 <= now - times[-1] <= .4
                      and all(0 <= b - a <= .4 for a, b in zip(times, times[1:]))
                      and all(len(item) < 5 or item[4] for item in chain))
        if not continuous:
            reason = "Khung hình chọn đã cũ. Nhấp lại vào thân người trong preview."
            pipeline.lose_target(reason)
            pipeline.message = reason
            return False
        _, captured_at, frame, people, *_ = chain[0]
        # The press chooses its exact displayed subject. Replay every subsequent
        # observation with original capture times; never jump to the latest person.
        accepted = (pipeline.select_only(people, frame, captured_at) if point is None
                    else pipeline.select(people, frame, *point, captured_at))
        if not accepted:
            return False
        for _, captured_at, frame, people, *_ in chain[1:]:
            if pipeline.tracker.update(people, frame, captured_at) is None:
                reason = pipeline.tracker.reason
                pipeline.lose_target(reason)
                pipeline.message = reason
                return False
        return True

    def run(self):
        instance = segmenter = recognizer = sound = capture = virtual = identity = inference = None
        pipeline = None
        try:
            cv2.setNumThreads(2)
            instance = InstanceSegmenter()
            if self.identity_memory is not None:
                identity = SessionIdentity(FaceEncoder(), self.identity_memory)
            segmenter, recognizer = legacy.create_tasks(self.settings.mode)
            if self.settings.mode == 'mystic':
                recognizer = AsyncMysticRecognizer(recognizer)
            elif self.settings.mode == 'naruto':
                recognizer = AsyncNarutoRecognizer(recognizer)
            sound_warning = ""
            if self.settings.mode in ("naruto", "teleport", "spider", "mystic", "void"):
                try:
                    sound = (legacy.MysticSounds() if self.settings.mode == "mystic" else
                             legacy.VanishSound(legacy.SPIDER_SOUND_PATH, trim_leading=True)
                             if self.settings.mode == "spider" else legacy.VanishSound(legacy.TELEPORT_SOUND_PATH, trim_leading=True)
                             if self.settings.mode == "teleport" else legacy.VanishSound(legacy.MYSTIC_PORTAL_SOUND_PATH)
                             if self.settings.mode == "void" else legacy.VanishSound())
                except RuntimeError as error:
                    sound_warning = f"Âm thanh chưa sẵn sàng: {error}"
            pipeline = Pipeline(self.settings, segmenter, recognizer, sound, identity=identity)
            inference = InferencePump(instance)
            inference.start()
            projector = MaskProjector()
            self.status.put({"message": "Đang mở camera thật…", "model": "Sẵn sàng", "tracking": "UNSELECTED", "virtual": "Chưa kết nối"})
            opener = lambda index, width, height: open_desktop_camera(index, width, height,
                self.settings.camera_quality, cancel=self.stopping)
            capture = CapturePump(opener, self.settings)
            capture.start()
            last_id = last_ms = skipped_total = 0
            frame_shape = None
            session_started = time.perf_counter()
            last_report = 0
            report = {}
            last_capture_count = 0
            last_capture_report = session_started
            last_inference_id = None
            last_inference_count = 0
            restore_attempted = False
            while not self.stopping.is_set():
                if capture.error:
                    raise RuntimeError(capture.error)
                if inference.error:
                    raise RuntimeError(inference.error)
                item = capture.slot.get()
                if item is None or item[0] == last_id:
                    if item is None and time.perf_counter() - session_started > 16:
                        raise RuntimeError("Camera chưa trả hình. Đóng ứng dụng khác đang dùng webcam rồi thử lại; có thể chọn chế độ Tương thích trong Video và cử chỉ.")
                    self.stopping.wait(.005)
                    continue
                capture_id, captured_at, frame = item
                skipped = max(0, capture_id - last_id - 1)
                skipped_total += skipped
                last_id = capture_id
                if self.settings.mirror:
                    frame = cv2.flip(frame, 1)
                if frame_shape is not None and frame_shape != frame.shape:
                    raise RuntimeError("Camera đổi độ phân giải. Dừng và mở lại để khớp preview / webcam ảo.")
                frame_shape = frame.shape
                capture_resolution = f"{frame.shape[1]} × {frame.shape[0]}"
                frame = fit_frame(frame, self.settings.width, self.settings.height, self.settings.framing)
                if not restore_attempted:
                    if self.background_memory is not None:
                        pipeline.restore_background(self.background_memory, frame.shape)
                    restore_attempted = True
                if virtual is None:
                    options = SimpleNamespace(virtual_camera=self.settings.virtual_camera,
                        virtual_backend=getattr(self.args, "virtual_backend", None),
                        virtual_device=getattr(self.args, "virtual_device", None), fps=self.settings.fps)
                    virtual = VirtualOutput(legacy.open_virtual_camera, legacy.send_virtual_frame, options, frame.shape[1], frame.shape[0])
                    virtual.start()
                if virtual.error and virtual.required:
                    raise RuntimeError(virtual.status)
                inference.input.put((capture_id, captured_at, frame))
                result = inference.output.get()
                if result is None and time.perf_counter()-session_started > 12:
                    raise RuntimeError("AI chưa trả kết quả. Dừng camera và mở lại; kiểm tra driver GPU nếu lỗi lặp lại.")
                if result is not None and result.frame_id != last_inference_id:
                    self.diagnostics.record("instance", result.inference_seconds)
                    last_inference_id = result.frame_id
                limited = result.capacity_limited if result is not None else False
                people, reliable = projector.project(result, frame) if result is not None and not limited else ([], False)
                now = time.perf_counter()
                timestamp_ms = max(last_ms + 1, round((now - session_started) * 1000))
                last_ms = timestamp_ms
                while True:
                    try:
                        name, value = self.commands.get_nowait()
                    except Empty:
                        break
                    if name == "select":
                        preview_id, x, y = value
                        self.select_preview(pipeline, preview_id, now, (x, y),
                            (captured_at, frame, people, reliable and not limited))
                    elif name == "reveal":
                        pipeline.reveal()
                    elif name == "measure_body":
                        pipeline.recalibrate_body()
                    elif name == "vanish":
                        pipeline.vanish(now)
                    elif name == "portal":
                        pipeline.open_mystic_portal(now)
                    elif name == "background":
                        source, path = value
                        self.settings.background_path = path
                        pipeline.prepare(source)
                    elif name == "scan_room":
                        if pipeline.room_scan is not None:
                            pipeline.room_scan = None
                            pipeline.message = "Đã dừng quét nền."
                        else:
                            pipeline.start_room_scan(now)
                    elif name == "clear":
                        pipeline.lose_target("Đã bỏ chọn. Nhấp vào người muốn ẩn.")
                    elif name == "reset_identity" and identity is not None:
                        pipeline.reveal()
                        pipeline.body_calibration.reset()
                        identity.memory.clear()
                        identity.pause()
                        pipeline.tracker.clear()
                render_at = time.perf_counter()
                if limited:
                    pipeline.lose_target("Cảnh có quá nhiều đối tượng. Đã ngừng ẩn; AI sẽ tự xác minh khi cảnh bớt phức tạp.")
                    pipeline.message = pipeline.tracker.reason
                output = (pipeline.raw_live(frame, captured_at) if result is None else
                    pipeline.process(frame, people, captured_at, timestamp_ms,
                        detection_at=result.captured_at if reliable else captured_at-1))
                people = pipeline.last_people
                self.diagnostics.record("pipeline", time.perf_counter() - render_at)
                self.diagnostics.record("read_to_output", output.completed_at - captured_at)
                self.diagnostics.frame(output.completed_at)
                output.image.setflags(write=False)
                while self.selection_frames and now - self.selection_frames[0][1] > 1.0:
                    self.selection_frames.popleft()
                self.selection_frames.append((output.frame_id, captured_at, frame, people,
                    reliable and not limited and pipeline.background_ready() and not pipeline.calibrating))
                control_frame = pipeline.room_scan.preview(frame) if pipeline.room_scan is not None else frame
                self.preview.put((output, control_frame, people, pipeline.tracker.person))
                virtual.slot.put(output)
                if now - last_report > 1:
                    report = self.diagnostics.summary()
                    report["capture_fps"] = round((capture.frames-last_capture_count)/max(.001, now-last_capture_report), 1)
                    last_capture_count, last_capture_report = capture.frames, now
                    report["inference_fps"] = round((inference.frames-last_inference_count)/max(.001, now-last_report), 1) if last_report else 0
                    last_inference_count = inference.frames
                    if getattr(self.args, "diagnostics", False):
                        print("[VanishCam]", report)
                    last_report = now
                # Interaction state must follow every output; only resource
                # sampling is throttled to once per second.
                background = pipeline.background.state
                effect_progress = None
                if pipeline.phase in ("vanishing", "appearing") and pipeline.started is not None:
                    if self.settings.mode == "mystic" and pipeline.magic is not None:
                        magic = pipeline.magic
                        duration = self.settings.void_seconds if magic.stage == "portal" else self.settings.cloak_seconds
                        effect_progress = (float(np.clip((now-pipeline.started-magic.stage_at)/duration, 0, 1))
                                           if magic.stage in ("portal", "escaping") else None)
                    else:
                        duration = getattr(self.settings, f"{self.settings.mode}_seconds")
                        effect_progress = float(np.clip((now - pipeline.started) / duration, 0, 1))
                self.status.put({"message": pipeline.message + ("\n" + sound_warning if sound_warning else ""),
                    "model": f"RTMDet-Ins tiny · {instance.backend}", "backend": instance.backend, "tracking": pipeline.tracker.state,
                    "tracking_hint": pipeline.next_step(), "virtual": virtual.status,
                    "auto_tracking_armed": pipeline.auto_target.armed,
                    "identity_state": identity.state if identity is not None else "BODY_ONLY",
                    "identity_hint": identity.reason if identity is not None else "",
                    "identity_initialized": identity.memory.owner is not None if identity is not None else False,
                    "phase": pipeline.phase, "can_hide": pipeline.can_hide(),
                    "can_summon_cloak": pipeline.can_summon_cloak(),
                    "magic_has_cloak": bool(pipeline.magic and pipeline.magic.wear_cloak) if self.settings.mode == 'mystic' else False,
                    "magic_stage": pipeline.magic.stage if self.settings.mode == "mystic" and pipeline.magic else None,
                    "gesture_hint": (recognizer.last_hint if self.settings.mode == "mystic" else
                                     pipeline.teleport_hint() if self.settings.mode == "teleport" else ""),
                    "teleport_hold_progress": pipeline.teleport_hold_progress(),
                    "hands_seen": recognizer.last_hand_count if self.settings.mode == "mystic" else 0,
                    "body_pose_ready": recognizer.body_pose is not None if self.settings.mode == "mystic" else False,
                    "body_fit_ready": pipeline.body_calibration.ready,
                    "body_fit_progress": pipeline.body_calibration.progress,
                    "body_fit_hint": pipeline.body_calibration.hint,
                    "cloak_renderer": (pipeline.magic.renderer_backend if self.settings.mode == "mystic" and pipeline.magic and pipeline.magic.wear_cloak else ""),
                    "effect_progress": effect_progress,
                    "background_ready": pipeline.background_ready(), "calibrating": pipeline.calibrating or result is None,
                    "room_scanning": pipeline.room_scan is not None,
                    "room_scan_progress": pipeline.room_scan.progress if pipeline.room_scan is not None else None,
                    "room_scan_hint": pipeline.room_scan.hint if pipeline.room_scan is not None else "",
                    "background_scanned": background is not None and background.source == "scanned",
                    "background_covers_owner": pipeline.background_covers_owner(),
                    "background": (f"{background.source} · {background.observed_fraction:.0%} quan sát được" if background and background.valid else "Chưa có nền hợp lệ"),
                    "resolution": f"{frame.shape[1]} × {frame.shape[0]}", "diagnostics": report,
                    "capture_resolution": capture_resolution,
                    "capture_backend": getattr(capture, "backend", "Chế độ gốc"),
                    "capture_frames": capture.frames, "capture_skipped": skipped_total,
                    "virtual_sent": virtual.sent, "virtual_repeated": virtual.repeated})
        except Exception as error:
            self.failed = True
            print(f"[VanishCam] Camera pipeline stopped: {error}", file=sys.stderr, flush=True)
            traceback.print_exc(file=sys.stderr)
            self.status.put({"message": str(error), "error": True, "model": "Kiểm tra model / thiết bị", "tracking": "LOST", "virtual": "Đã dừng"})
            # Clear both sinks together rather than exposing raw video on a hardware failure.
            old = self.preview.get()
            if old:
                try:
                    from dataclasses import replace as clone
                    black = clone(old[0], frame_id=old[0].frame_id + 1, completed_at=time.perf_counter(), image=np.zeros_like(old[0].image))
                    self.preview.put((black, black.image, [], None))
                    if virtual:
                        virtual.slot.put(black)
                        self.stopping.wait(.1)
                except Exception:
                    pass
        finally:
            if self.background_memory is not None:
                self.background_memory.clear()
                if pipeline is not None and not self.failed:
                    pipeline.save_background(self.background_memory)
            release_renderer()
            if inference:
                inference.stop()
                inference.join(timeout=3)
            self.selection_frames.clear()
            if not self.failed:
                old = self.preview.get()
                if old:
                    from dataclasses import replace as clone
                    black = clone(old[0], frame_id=old[0].frame_id + 1, completed_at=time.perf_counter(), image=np.zeros_like(old[0].image))
                    self.preview.put((black, black.image, [], None))
                    if virtual:
                        virtual.slot.put(black)
                        time.sleep(.05)  # Allow one paced black frame before releasing the driver.
            if capture:
                capture.stop()
                capture.join(timeout=2)
            if virtual:
                virtual.stop()
                virtual.join(timeout=2)
            for resource in (sound, recognizer, segmenter, instance, identity):
                if resource is instance and inference is not None and inference.is_alive():
                    continue  # Never dispose a native session still executing in its thread.
                if resource is not None:
                    try:
                        resource.close()
                    except Exception:
                        pass
            if not self.failed:
                self.status.put({"message": "Camera đã dừng. Có thể đổi thiết lập và mở lại.",
                                 "model": "Đã giải phóng", "tracking": "UNSELECTED", "virtual": "Đã dừng"})
