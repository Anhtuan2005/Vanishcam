"""Testable desktop pipeline. Selection, effect and background are independent states."""
from __future__ import annotations

from dataclasses import dataclass
import copy
import time
import cv2
import numpy as np

try:
    from . import vanish_cam as effects
    from .background import BackgroundManager, SceneGuard, RoomScan, build_background, image_background
    from .gestures import target_image, target_context_image, reset_recognizer
    from .matte import MatteRefiner, replace_region
    from .target_tracker import TargetTracker, SinglePersonAcquirer, target_point, box_iou
    from .spider_effect import SpiderWeb, POSE_HOLD_SECONDS
    from .mystic_effect import MysticCloak, VoidPortal
    from .mystic_sequence import DoctorStrange, model_assets
    from .mystic_gesture import MagicGesture
    from .session_identity import OWNER_OCCLUSION_GRACE
    from .body_pose import BodyPose
    from .cloak_fit import BodyCalibrator
except ImportError:
    import vanish_cam as effects
    from background import BackgroundManager, SceneGuard, RoomScan, build_background, image_background
    from gestures import target_image, target_context_image, reset_recognizer
    from matte import MatteRefiner, replace_region
    from target_tracker import TargetTracker, SinglePersonAcquirer, target_point, box_iou
    from spider_effect import SpiderWeb, POSE_HOLD_SECONDS
    from mystic_effect import MysticCloak, VoidPortal
    from mystic_sequence import DoctorStrange, model_assets
    from mystic_gesture import MagicGesture
    from session_identity import OWNER_OCCLUSION_GRACE
    from body_pose import BodyPose
    from cloak_fit import BodyCalibrator


@dataclass
class OutputFrame:
    frame_id: int
    captured_at: float
    completed_at: float
    image: np.ndarray


class Pipeline:
    def __init__(self, settings, segmenter, recognizer, sound=None, clock=time.perf_counter, identity=None):
        self.settings = settings
        self.segmenter, self.recognizer = segmenter, recognizer
        self.recognizer.ownership_required = True
        self.sound, self.clock = sound, clock
        self.identity = identity
        self.resume_state = None
        self.web = self.resume_web = None
        self.magic = self.resume_magic = None
        self.last_people = []
        self.background = BackgroundManager()
        self.room_scan = None
        self.render_background_covered = True
        self.scene = SceneGuard()
        self.tracker = TargetTracker()
        self.auto_target = SinglePersonAcquirer()
        self.matte = MatteRefiner()
        self.phase = "ready"
        self.message = "Đang chuẩn bị camera."
        self.frames, self.masks = [], []
        self.calibrating = False
        self.calibration_at = 0.0
        self.last_sample = -float("inf")
        self.started = None
        self.pending_sound = False
        self.pending_magic_cue = None
        self.last_gesture = -float("inf")
        self.mystic_observed_ms = None
        self.pending_mystic_event = None
        self.mask_current = True
        self.mask_paused_at = None
        self.stable_output = None
        self.mystic_parts = set()
        self.body_calibration = BodyCalibrator()
        self.hand_cache_key = None
        self.hand_cache = None
        self.hold_at = None
        self.teleport_observation = None
        self.teleport_consumed_ms = None
        self.teleport_match_at = None
        self.teleport_release_at = None
        self.latched = False
        self.log_anchor = None
        self.log_cache = {}
        self.log = effects.load_log() if settings.mode == "naruto" else None
        if settings.mode == "spider":
            # Prepare geometry while loading models, never on the trigger frame.
            SpiderWeb.template(settings.width, settings.height)
        if settings.mode == "mystic":
            model_assets()
        self.field = self.noise = None
        self.shape = None
        self.frame_id = 0
        self.last_semantic = None
        self.last_semantic_at = -float("inf")
        self.last_background_update = -float("inf")
        self.last_scene_check = -float("inf")

    def reveal(self, reset_gestures=True):
        self.hand_cache_key = self.hand_cache = None
        if self.settings.mode == "mystic" and self.sound is not None:
            self.sound.stop()
        self.resume_state = None
        self.web = self.resume_web = None
        self.magic = self.resume_magic = None
        self.phase, self.started, self.log_anchor = "ready", None, None
        self.hold_at, self.latched = None, False
        self.teleport_observation = None
        self.teleport_consumed_ms = None
        self.teleport_match_at = self.teleport_release_at = None
        self.pending_sound = False
        self.pending_magic_cue = None
        self.mask_paused_at = None
        self.stable_output = None
        self.matte.reset()
        if reset_gestures:
            reset_recognizer(self.recognizer)
            self.pending_mystic_event = None
            self.mystic_observed_ms = None

    def interrupt_effect(self, now=None):
        remembered = self.resume_state
        remembered_web = self.resume_web
        remembered_magic = self.resume_magic
        if self.identity is not None and self.phase in ("vanishing", "vanished"):
            now = self.clock() if now is None else now
            remembered = (self.phase, max(0, now-self.started) if self.started is not None else 0, self.log_anchor)
            remembered_web = self.web
            remembered_magic = self.magic
        self.reveal(reset_gestures=not (self.settings.mode == "mystic" and self.identity is not None))
        self.resume_state = remembered
        self.resume_web = remembered_web
        self.resume_magic = remembered_magic
        if self.identity is not None:
            self.identity.pause()

    def lose_target(self, reason, now=None):
        self.interrupt_effect(now)
        self.tracker.clear(reason, "LOST")
        self.auto_target.block()

    def prepare(self, source=None):
        if source:
            self.settings.background_source = source
        self.reveal()
        self.room_scan = None
        self.body_calibration.reset()
        self.tracker.clear()
        self.auto_target.reset()
        if self.identity is not None:
            self.identity.pause()
        self.scene.reset()
        self.last_semantic = None
        self.last_semantic_at = -float("inf")
        self.last_background_update = -float("inf")
        self.last_scene_check = -float("inf")
        self.background.state = None
        self.frames.clear()
        self.masks.clear()
        self.calibrating = True
        self.calibration_at = self.clock()
        self.last_sample = -float("inf")
        self.message = "Đang lấy mẫu nền. Bạn có thể ở trong hình." if self.settings.background_source == "automatic" else "Giữ phòng trống trong lúc chụp nền."

    def background_ready(self):
        return self.background.state is not None and self.background.state.valid

    def start_room_scan(self, now=None):
        if self.tracker.state != "LOCKED" or not self.mask_current or self.shape is None:
            self.message = "Đợi khung theo dõi màu xanh rồi bấm Quét nền sạch."
            return False
        self.reveal()
        self.room_scan = RoomScan(self.shape, self.tracker.person.mask,
                                  self.clock() if now is None else now)
        self.message = self.room_scan.hint
        return True

    def background_covers_owner(self):
        if not self.background_ready() or self.tracker.person is None:
            return False
        state = self.background.state
        if state.source != "scanned":
            return True
        owner = self.tracker.person
        protected = np.zeros_like(owner.mask)
        for p in self.last_people:
            if p is not owner and id(p) not in self.mystic_parts:
                np.maximum(protected, p.mask, out=protected)
        return self.render_background_covered and state.covers(owner.mask, protected)

    def _background_key(self):
        s = self.settings
        return (s.camera, s.camera_quality, s.width, s.height, s.mirror,
                s.framing, s.background_source, s.background_path)

    def save_background(self, memory):
        memory.clear()
        if self.background_ready() and self.background.state.source == "scanned" and self.room_scan is None:
            memory.update(key=self._background_key(), state=copy.deepcopy(self.background.state),
                          scene=copy.deepcopy(self.scene), saved_at=self.clock())

    def restore_background(self, memory, shape):
        state = memory.get("state")
        if (memory.get("key") != self._background_key() or state is None or not state.valid
                or state.image.shape != shape or self.clock()-memory.get("saved_at", 0) > 30):
            return False
        self.background.install(copy.deepcopy(state))
        self.scene = copy.deepcopy(memory["scene"])
        self.shape = shape
        self.field, self.noise = effects.make_dissolve_fields(*shape[:2])
        self.calibrating = False
        return True

    def background_help(self):
        if self.background.state is not None and self.background.state.reason:
            return self.background.state.reason
        if self.settings.background_source == "image" and not self.settings.background_path.strip():
            return "Chưa chọn ảnh nền. Bấm Dùng nền tự tạo hoặc chọn ảnh rồi bấm Tạo / xác nhận lại nền."
        return "Chưa có nền hợp lệ. Bấm Dùng nền tự tạo hoặc tạo / xác nhận lại nguồn nền đã chọn."

    def next_step(self):
        if self.room_scan is not None:
            return self.room_scan.hint
        if self.calibrating:
            return "Bước 1: Đợi nền sẵn sàng để AI nhận người."
        if not self.background_ready():
            return "Bước 1: " + self.background_help()
        if self.tracker.state != "LOCKED":
            if self.identity is not None:
                return "Bước 2: " + self.identity.reason
            return "Bước 2: AI tự theo dõi khi chỉ có một người ổn định. Nếu có nhiều người, nhấp vào áo/ngực người cần ẩn. " + self.tracker.reason
        if self.phase == "ready":
            if self.settings.mode == "mystic" and not self.body_calibration.ready:
                return "Vẽ một vòng tròn để mở portal ngay. " + self.body_calibration.hint
            gesture = {"normal": "giơ lòng bàn tay hoặc ngón cái",
                       "naruto": "chắp hai lòng bàn tay, ngón tay cùng hướng, để thấy cả hai tay",
                       "teleport": "giữ hai ngón tay sát trán",
                       "spider": "mở ngón trỏ và ngón út, co hai ngón giữa như bắn tơ",
                       "mystic": "vẽ vòng tròn để mở portal, hoặc đập hai tay để gọi áo choàng",
                       "cloak": "giơ lòng bàn tay hoặc ngón cái để gọi áo choàng",
                       "void": "giơ lòng bàn tay hoặc ngón cái để mở cổng hư không"}[self.settings.mode]
            return f"Bước 3: Bấm Biến mất hoặc {gesture}."
        if self.settings.mode == "mystic" and self.magic is not None:
            return {"summoning": "Áo choàng đang bay đến vai bạn.",
                    "cloaked": "Xoay tay vẽ vòng tròn để mở portal, hoặc hất tay trái/phải để áo choàng kéo đi.",
                    "drawing": "Tiếp tục vẽ đủ một vòng tròn để mở portal hút bạn vào.",
                    "portal": "Portal đang hút bạn vào hố đen.",
                    "escaping": "Áo choàng đang kéo bạn ra khỏi khung hình.",
                    "vanished": "Bấm Hiện lại để trở về và gọi áo choàng lần nữa."}.get(self.magic.stage, "")
        return "Đang ẩn người đã chọn. Bấm Hiện lại để trở về video trực tiếp."

    def can_hide(self):
        return (not self.calibrating and self.room_scan is None and self.tracker.state == "LOCKED" and
                self.background_covers_owner() and self.mask_current)

    def can_summon_cloak(self):
        if self.settings.mode == "mystic" and self.phase == "ready" and self.can_hide():
            pose = getattr(self.recognizer, "body_pose", None)
            pose_at = getattr(getattr(self.recognizer, "pose_tracker", None), "last_good", None)
            current = (isinstance(pose, BodyPose) and isinstance(pose_at, (int, float))
                       and 0 <= (self.mystic_observed_ms/1000.
                                 if self.mystic_observed_ms is not None else pose_at)-pose_at <= .35)
            return self.body_calibration.ready and current
        return False

    def recalibrate_body(self):
        if self.settings.mode == "mystic":
            self.reveal()
            self.body_calibration.reset()
            self.message = self.body_calibration.hint

    def vanish(self, now=None, web_origin=None):
        if not self.can_hide():
            if self.room_scan is not None or (self.background_ready() and self.background.state.source == "scanned"
                                             and not self.background_covers_owner()):
                self.message = (self.room_scan.hint if self.room_scan is not None else
                                "Trở về vùng đã quét nền hoặc bấm Quét nền sạch để lấy thêm nền.")
                return False
            if (self.settings.mode == "mystic" and self.background_ready()
                    and self.tracker.state == "LOCKED"):
                self.message = (self.body_calibration.hint if not self.body_calibration.ready else
                                "Để rõ cả hai vai trong hình trước khi gọi áo choàng.")
                return False
            self.message = (self.background_help() if not self.background_ready() else
                            self.identity.reason if self.identity is not None else
                            "Đợi AI theo dõi người trước khi biến mất." if self.auto_target.armed else
                            "Nhấp vào thân người để xác nhận mục tiêu trước khi biến mất.")
            return False
        if self.phase != "ready" and self.settings.mode == "mystic" and self.magic is not None:
            elapsed = (self.clock() if now is None else now)-self.started
            cue = self.magic.open_portal(self.tracker.person.mask, elapsed)
            if cue:
                self.pending_magic_cue = cue
            return cue is not None
        if self.phase != "ready":
            return False
        if self.settings.mode == 'mystic' and not self.can_summon_cloak():
            self.message = (self.body_calibration.hint if not self.body_calibration.ready else
                            'Để rõ cả hai vai trước khi gọi áo choàng. Bạn vẫn có thể vẽ portal.')
            return False
        if self.settings.mode == "spider":
            h, w = self.tracker.person.mask.shape
            if web_origin is None:
                x1, y1, x2, y2 = self.tracker.person.box
                web_origin = ((x1+x2)/2/w, (y1+.68*(y2-y1))/h)
            self.web = SpiderWeb(w, h, web_origin)
        elif self.settings.mode == "mystic":
            self.magic = DoctorStrange(self.tracker.person.mask, body_profile=self.body_calibration.profile)
            self.pending_magic_cue = "cloak"
        elif self.settings.mode == "cloak":
            self.magic = MysticCloak.from_mask(self.tracker.person.mask)
        elif self.settings.mode == "void":
            self.magic = VoidPortal.from_mask(self.tracker.person.mask)
        self.phase = "vanishing"
        self.started = self.clock() if now is None else now
        self.log_anchor = None
        # Teleport and the void both have a sharp onset; release audio with the
        # first rendered frame rather than ahead of the visible effect.
        self.pending_sound = self.settings.mode in ("teleport", "void") and self.sound is not None
        if not self.pending_sound and self.settings.mode != "mystic":
            self._play_sound()
        return True

    def open_mystic_portal(self, now=None, event=None):
        """Start a bare portal or use the currently worn cloak; no fit dependency."""
        if self.settings.mode != 'mystic' or not self.can_hide() or self.phase == 'vanished':
            return False
        now = self.clock() if now is None else now
        if self.phase == 'ready':
            self.magic = DoctorStrange(self.tracker.person.mask, wear_cloak=False)
            self.phase,self.started = 'vanishing',now
            self.pending_sound = False
            self.pending_magic_cue = None
        if self.magic is None:
            return False
        elapsed = now-self.started
        cue = (self.magic.gesture(event,elapsed) if event is not None else
               self.magic.open_portal(self.tracker.person.mask,elapsed))
        if cue:
            self.pending_magic_cue = cue
        return cue is not None or (event is not None and event.kind=='drawing' and self.magic.stage=='drawing')

    def _play_sound(self, cue=None):
        if self.sound is not None:
            try:
                self.sound.play(cue) if cue is not None else self.sound.play()
            except RuntimeError as error:
                self.message = f"Video vẫn hoạt động; âm thanh lỗi: {error}"

    def select(self, people, frame, x, y, now):
        self.reveal()
        self.auto_target.block()
        if self.calibrating:
            self.message = "Đợi nền sẵn sàng rồi chọn người."
            return False
        if not self.background_ready():
            self.tracker.clear()
            self.message = self.background_help()
            return False
        result = self.tracker.select(people, frame, x, y, now)
        self.message = self.tracker.reason
        return result

    def select_only(self, people, frame, now):
        """Select an unambiguous single instance; acquisition policy is separate."""
        if len(people) != 1:
            self.lose_target("Cần thấy đúng một người để tự theo dõi. Nếu có nhiều người, nhấp vào thân người muốn chọn.")
            self.message = self.tracker.reason
            return False
        point = target_point(people[0])
        if point is None:
            self.lose_target("Chưa thấy rõ người. Đứng rõ trong hình rồi chọn lại.")
            self.message = self.tracker.reason
            return False
        # Use an actual foreground pixel nearest its center, including silhouettes
        # where a bounding-box center happens to lie outside the person mask.
        return self.select(people, frame, *point, now)

    def _background_mask(self, frame, union, timestamp_ms, now):
        # The semantic model is only a conservative exclusion guard, never a selectable instance.
        if self.last_semantic is None or now - self.last_semantic_at > .35:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = effects.mp.Image(image_format=effects.mp.ImageFormat.SRGB, data=rgb)
            self.last_semantic = effects.person_mask(self.segmenter, image, timestamp_ms, frame.shape[1], frame.shape[0])
            self.last_semantic_at = now
        return np.maximum(union, self.last_semantic)

    def _calibrate(self, frame, union, people, timestamp_ms, now):
        source = self.settings.background_source
        if source == "image":
            if not self.settings.background_path.strip():
                self.message = self.background_help()
                self.calibrating = False
                return
            try:
                self.background.install(image_background(self.settings.background_path, frame.shape, self.settings.mirror))
                self.message = "Ảnh nền đã sẵn sàng (cắt giữa, giữ tỉ lệ). AI đang nhận người trong hình."
            except ValueError as error:
                self.message = str(error)
            self.calibrating = False
            return
        if now - self.last_sample >= .09:
            guarded = self._background_mask(frame, union, timestamp_ms, now)
            if source == "empty" and (people or np.mean(guarded > .5) > .015):
                self.frames.clear()
                self.masks.clear()
                self.calibration_at = now
                self.message = "Vẫn thấy người. Ra khỏi khung hình hoặc chuyển sang nền tự động."
            else:
                self.frames.append(frame.copy())
                self.masks.append(guarded.copy())
                self.frames, self.masks = self.frames[-12:], self.masks[-12:]
            self.last_sample = now
        if len(self.frames) >= 4 and now - self.calibration_at >= 1.2:
            try:
                if source == "empty":
                    stack = np.stack(self.frames)
                    if float(np.mean(np.std(stack.astype(np.float32), axis=0))) > 5:
                        raise ValueError("Phòng còn chuyển động. Giữ phòng yên rồi chụp lại.")
                state = build_background(self.frames, self.masks, source)
                self.background.install(state)
                self.message = (f"Nền sẵn sàng: {state.observed_fraction:.0%} từng được quan sát; vùng còn lại là ước lượng. AI đang nhận người."
                                if source == "automatic" else "Nền phòng trống sẵn sàng. AI đang nhận người.")
            except ValueError as error:
                self.message = str(error)
            self.calibrating = False
            self.frames.clear()
            self.masks.clear()
            self.scene.reset()

    def _gesture(self, frame, person, others, now, timestamp_ms):
        if self.settings.mode == "mystic":
            if not self.can_hide() or self.phase == "vanished":
                return
            self._observe_mystic(frame, person, others, now, timestamp_ms)
            event = None
            if self.pending_mystic_event is not None:
                candidate, expires = self.pending_mystic_event
                if now <= expires:
                    event = candidate
                self.pending_mystic_event = None
            if event is not None:
                if event.kind in ('drawing','circle'):
                    self.open_mystic_portal(now,event)
                elif event.kind == "clap" and self.phase == "ready":
                    self.vanish(now)
                elif self.magic is not None:
                    cue = self.magic.gesture(event, now-self.started)
                    if cue:
                        self.pending_magic_cue = cue
            return
        if not self.can_hide() or self.phase not in ("ready", "vanished"):
            return
        if self.phase == "vanished" and self.settings.mode != "teleport":
            return
        if self.settings.mode == "teleport":
            self._observe_teleport(frame, person, others, now, timestamp_ms)
            sample = self.teleport_observation
            if sample is None or sample[0] != timestamp_ms or sample[0] == self.teleport_consumed_ms:
                return
            self.teleport_consumed_ms = sample[0]
            self._teleport_hold(sample[2], sample[3])
            return
        interval = .1 if self.settings.mode == "spider" else .08 if self.settings.mode == "naruto" else .14
        if now - self.last_gesture < interval:
            return
        self.last_gesture = now
        image, rect = target_image(frame, person, others, with_rect=True)
        mode = self.settings.mode
        if mode in ("normal", "cloak", "void"):
            name, score = effects.recognize_gesture(self.recognizer, image, timestamp_ms)
            if name in effects.NORMAL_VANISH_GESTURES and score >= self.settings.sensitivity:
                self.vanish(now)
        elif mode == "naruto":
            self.recognizer.tolerance = float(np.clip(.62 / self.settings.sensitivity, .75, 1.1))
            if self.recognizer.recognize_joined_hands(image, timestamp_ms):
                if (self.identity is not None and
                        self.identity.observation_target(frame, [person, *others]) is not person):
                    # Async hands belong to an earlier image. A positive event
                    # must not slip through the periodic identity-probe interval
                    # after another face has entered the same body location.
                    self.identity.state = "VERIFYING"
                    self.identity.reason = "Để rõ mặt để AI xác nhận đúng bạn trước khi biến mất."
                    self.lose_target(self.identity.reason, now)
                    return
                self.vanish(now)
        elif mode == "spider":
            point = self.recognizer.recognize_web(image, timestamp_ms, self.settings.sensitivity)
            if point is None:
                self.hold_at = None
            elif self.hold_at is None:
                self.hold_at = now
            elif now-self.hold_at >= POSE_HOLD_SECONDS:
                x1, y1, x2, y2 = rect
                origin = ((x1+point[0]*(x2-x1))/frame.shape[1],
                          (y1+point[1]*(y2-y1))/frame.shape[0])
                self.vanish(now, web_origin=origin)

    def _observe_teleport(self, frame, person, others, now, timestamp_ms):
        if self.teleport_observation is not None and self.teleport_observation[0] == timestamp_ms:
            return
        if now-self.last_gesture < .14:
            return
        self.last_gesture = now
        image = target_image(frame, person, others)
        # Crop coordinates change with the body. Never reuse an old forehead.
        self.recognizer.last_forehead = None
        self.recognizer.last_face_at = -float("inf")
        self.recognizer.tolerance = float(np.clip(.62/self.settings.sensitivity, .75, 1.1))
        matched = self.recognizer.recognize_teleport(image, timestamp_ms)
        # Identity checks use this frame's observation time; the animation
        # starts after native inference. Comparing now to completion would
        # otherwise reject every fresh occlusion observation as "in the future".
        self.teleport_observation = (timestamp_ms, now, bool(matched), max(now,self.clock()))

    def _teleport_occluded(self, now):
        return (self.settings.mode == "teleport" and self.teleport_observation is not None
                and 0 <= now-self.teleport_observation[1] <= .35
                and getattr(self.recognizer,"face_occluded",False) is True)

    def _teleport_hold(self, matched, now):
        if not matched:
            if self.teleport_match_at is None or now-self.teleport_match_at > .45:
                self.hold_at = None
            near = getattr(self.recognizer,"last_near_forehead",None)
            if near is True or near is None:
                self.teleport_release_at = None
            else:
                if self.teleport_release_at is None:
                    self.teleport_release_at = now
                # An observed lowered hand is clearer evidence than missing
                # landmarks, which can also mean blur or forehead occlusion.
                count = getattr(self.recognizer,"last_hand_count",0)
                release_seconds = .30 if isinstance(count,int) and count > 0 else .65
                if now-self.teleport_release_at >= release_seconds:
                    self.latched = False
                    self.hold_at = self.teleport_match_at = None
            return
        self.teleport_release_at = None
        if self.teleport_match_at is not None and now-self.teleport_match_at > .45:
            self.hold_at = None
        self.teleport_match_at = now
        if self.latched:
            return
        if self.hold_at is None:
            self.hold_at = now
        elif now-self.hold_at >= self.settings.teleport_hold:
            if self.phase == "ready":
                self.vanish(now)
            else:
                self.phase, self.started = "appearing", now
            self.latched = True

    def teleport_hold_progress(self):
        if (self.settings.mode != 'teleport' or self.hold_at is None or self.latched
                or self.teleport_match_at is None or self.phase not in ('ready','vanished')):
            return None
        return float(np.clip((self.teleport_match_at-self.hold_at)/self.settings.teleport_hold,0,1))

    def teleport_hint(self):
        if self.latched:
            return "Hạ tay khỏi trán rồi đưa hai ngón lên lại để dùng Teleport lần tiếp theo."
        if self.teleport_hold_progress() is not None:
            return "Đã nhận cử chỉ. Giữ hai ngón sát trán thêm một chút."
        return "Đặt ngón trỏ và ngón giữa sát nhau ở bên trán, để camera thấy hai ngón và mắt. Giữ khoảng một giây."

    def _observe_mystic(self, frame, person, others, now, timestamp_ms):
        """Observe fresh owner pixels independently of body-mask readiness.

        Events are consumed only by _gesture after identity and matte checks.
        """
        interval = (.025 if hasattr(self.recognizer,'thread') else
                    .080 if getattr(self.recognizer,'last_hand_count',None) == 0 else .045)
        if self.mystic_observed_ms == timestamp_ms or now-self.last_gesture < interval:
            return
        active = self.magic or self.resume_magic
        stage = active.stage if active is not None else "ready"
        self.last_gesture, self.mystic_observed_ms = now, timestamp_ms
        others = [p for p in others if id(p) not in self.mystic_parts]
        if self.identity is not None and len(self.identity.faces) == 1:
            # Weak, face-less detector labels on raised hands must not blank
            # their pixels before the hand/pose models can associate them.
            # This only changes observation input. Render protection is lifted
            # later only for a freshly owned hand, never just from a low score.
            others = [p for p in others if p.score >= .50 or self.identity.members.get(id(p), ())]
        image, rect = target_context_image(frame, person, others)
        faces = self.identity.members.get(id(person), ()) if self.identity is not None else ()
        face_boxes = [face.box for face in faces] if isinstance(faces, (list, tuple)) else ()
        event = self.recognizer.recognize_mystic(image, timestamp_ms, rect, frame.shape, stage,
            owner=person, others=others, sensitivity=self.settings.sensitivity, face_boxes=face_boxes)
        if stage == "ready" and not self.body_calibration.ready:
            pose = getattr(self.recognizer, "body_pose", None)
            pose_at = getattr(getattr(self.recognizer, "pose_tracker", None), "last_good", None)
            self.body_calibration.observe(pose, person.mask, pose_at, timestamp_ms/1000., face_boxes)
            # Measurement and gesture are separate decisions. A clap made while
            # measuring cannot unexpectedly summon later when the fit completes.
            if event is not None:
                if event.kind == 'clap':
                    return
        if event is None or not isinstance(getattr(event, "kind", None), str):
            return
        previous = self.pending_mystic_event
        if previous and now <= previous[1] and previous[0].kind == "circle" and event.kind != "circle":
            return
        self.pending_mystic_event = (event, now+(1.8 if event.kind in ("clap", "circle") else .35))
        if active is not None and event.kind in ("drawing", "circle") and not self.can_hide():
            # Preserve the visible trace as well as the recognition evidence;
            # commit suction only after a verified fresh matte becomes available.
            elapsed = (max(0., (self.mask_paused_at or now)-self.started) if self.started is not None
                       else self.resume_state[1] if self.resume_state is not None else 0.)
            trace = event if event.kind == "drawing" else MagicGesture(
                "drawing", .99, center=event.center, radius=event.radius)
            active.gesture(trace, elapsed)

    def raw_live(self, frame, captured_at):
        self.frame_id += 1
        self.last_people = []
        return OutputFrame(self.frame_id, captured_at, self.clock(), frame.copy())

    def _current_single_person_matte(self, frame, now, timestamp_ms):
        """A synchronous fresh matte for the already-verified single owner.

        Instance/identity tracking still decides WHO. This avoids revealing the
        person whenever the slower asynchronous instance mask misses a deadline.
        Callers isolate the owner-connected component and preserve unresolved
        bodies. Multiple faces always disable this fallback.
        """
        try:
            if self.last_semantic_at != now:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = effects.mp.Image(image_format=effects.mp.ImageFormat.SRGB, data=rgb)
                self.last_semantic = effects.person_mask(self.segmenter, image, timestamp_ms,
                                                        frame.shape[1], frame.shape[0])
                self.last_semantic_at = now
            mask = self.last_semantic
            if not isinstance(mask, np.ndarray) or mask.shape != frame.shape[:2] or not np.isfinite(mask).all():
                return None
            fraction = float(np.mean(mask > .5))
            return mask if .01 < fraction < .85 else None
        except (AttributeError, TypeError, ValueError, RuntimeError, cv2.error):
            return None

    def _current_owned_hand_matte(self, shape, timestamp_ms):
        matte = np.zeros(shape[:2], np.float32)
        hands = getattr(self.recognizer, "owned_hands", ())
        stamp = getattr(self.recognizer, "owned_hands_ms", -1)
        if (not isinstance(hands, (list, tuple)) or not isinstance(stamp, (int, float))
                or not 0 <= timestamp_ms-stamp <= 150):
            return matte
        for hand in hands:
            points = np.asarray(hand, np.float32)
            if points.shape != (21, 2) or not np.isfinite(points).all():
                continue
            pixels = np.rint(points*np.float32([shape[1], shape[0]])).astype(np.int32)
            # Landmarks lie along finger centers, not their silhouette. Padding
            # must grow with a hand brought close to the camera.
            extent = float(np.linalg.norm(pixels.max(axis=0)-pixels.min(axis=0)))
            radius = max(5, round(min(shape[:2])*.016), round(extent*.14)) | 1
            pad = radius//2+2
            x0, y0 = np.maximum(0, pixels.min(axis=0)-pad)
            x1, y1 = np.minimum([shape[1], shape[0]], pixels.max(axis=0)+pad+1)
            if x1 <= x0 or y1 <= y0:
                continue
            patch = np.zeros((y1-y0, x1-x0), np.float32)
            cv2.fillConvexPoly(patch, cv2.convexHull(pixels-np.int32([x0,y0])), 1., cv2.LINE_AA)
            np.maximum(matte[y0:y1,x0:x1], cv2.dilate(patch, cv2.getStructuringElement(
                cv2.MORPH_ELLIPSE, (radius, radius))), out=matte[y0:y1,x0:x1])
        return matte

    def _mystic_hands(self, frame, timestamp_ms):
        key = (timestamp_ms, getattr(self.recognizer, 'owned_hands_ms', None))
        if self.hand_cache_key != key:
            self.hand_cache = self._owned_hand_edges(frame,
                self._current_owned_hand_matte(frame.shape, timestamp_ms), timestamp_ms)
            self.hand_cache_key = key
        return self.hand_cache

    def _owned_hand_edges(self, frame, matte, timestamp_ms):
        """Recover blurred/clipped fingers against already observed room pixels."""
        state = self.background.state
        if state is None or not state.valid or state.source not in ("automatic", "empty"):
            return matte
        seed = (matte > .5).astype(np.uint8)
        pose = getattr(self.recognizer, "body_pose", None)
        pose_at = getattr(getattr(self.recognizer, "pose_tracker", None), "last_good", None)
        if pose is not None and isinstance(pose_at, (int, float)) and 0 <= timestamp_ms/1000.-pose_at <= .25:
            for x, y in pose.wrists:
                cv2.circle(seed, (round(x), round(y)), 10, 1, -1)
        if not np.any(seed):
            return matte
        changed = (np.max(cv2.absdiff(frame, state.image), axis=2) > 24) & state.observed
        changed = cv2.morphologyEx(changed.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        count, labels, stats, _ = cv2.connectedComponentsWithStats(changed)
        for label in np.unique(labels[seed > 0]):
            if label and stats[label, cv2.CC_STAT_AREA] < frame.shape[0]*frame.shape[1]*.30:
                matte[labels == label] = 1.
        return matte

    def process(self, frame, people, captured_at, timestamp_ms, now=None, detection_at=None):
        now = self.clock() if now is None else now
        detection_at = captured_at if detection_at is None else detection_at
        mask_fresh = 0 <= now-detection_at <= .25
        self.mask_current = mask_fresh
        self.render_background_covered = True
        self.mystic_parts = set()
        if self.identity is not None and not self.calibrating:
            people = self.identity.filter_instances(frame, people)
        self.last_people = people
        self.frame_id += 1
        if self.shape != frame.shape:
            self.shape = frame.shape
            self.field, self.noise = effects.make_dissolve_fields(*frame.shape[:2])
            self.prepare()
        union = np.zeros(frame.shape[:2], np.float32)
        for p in people:
            np.maximum(union, p.mask, out=union)
        previous = self.tracker.state
        previous_person, previous_at = self.tracker.person, self.tracker.last_at
        held_output = None
        render_mask = None
        face_owner = None
        tracking_people = people
        if (self.settings.mode == 'mystic' and self.identity is not None
                and self.tracker.person is not None and len(self.identity.faces) == 1
                and now-self.identity.last_verified <= OWNER_OCCLUSION_GRACE and people):
            primary = max(people,key=lambda p:box_iou(p.box,self.tracker.person.box))
            hands = self._mystic_hands(frame,timestamp_ms) > .5
            hand_area = max(1,int(hands.sum()))
            for other in people:
                if other is primary or self.identity.members.get(id(other),()):
                    continue
                child = other.mask > .35
                area=max(1,int(child.sum()))
                overlap=np.count_nonzero(child & hands)
                weak_hand = other.score < .5 and overlap/max(1,min(area,hand_area)) > .25
                confirmed_hand = (overlap/area >= .85 and area < np.count_nonzero(primary.mask>.35)*.4)
                if weak_hand or confirmed_hand:
                    self.mystic_parts.add(id(other))
            tracking_people = [p for p in people if id(p) not in self.mystic_parts]
        if self.settings.mode == "mystic" and self.identity is not None and self.background_ready():
            candidate = self.identity.observation_target(frame, people)
            face_owner = candidate if any(candidate is p for p in people) else None
        if previous == "LOCKED" and face_owner is not None:
            # A raised hand changes histogram/box shape and may be split into
            # a false extra instance. A fresh owner face is stronger continuity
            # evidence; overlapping other masks still protect their pixels below.
            person = self.tracker.confirm_verified(face_owner, frame, now)
        else:
            hand_occlusion = ((self.settings.mode == "mystic" or self._teleport_occluded(now)) and self.identity is not None
                and getattr(self.recognizer, "face_occluded", False) is True
                and getattr(self.identity, "unsafe_faces", False) is not True
                and now-getattr(self.identity, "last_verified", -float("inf")) <= OWNER_OCCLUSION_GRACE)
            person = self.tracker.update(tracking_people, frame, now, appearance_occluded=hand_occlusion)
            if (person is None and previous == "LOCKED" and self.identity is not None
                    and now-previous_at <= .4 and self.background_ready()):
                # A minor detector overlap or clothing change need not restart
                # enrollment when a fresh face still verifies the same body.
                candidate = self.identity.observation_target(frame, people)
                if (candidate is not None and box_iou(previous_person.box, candidate.box) >= .35
                        and self.identity.tracking_separated(candidate, people)):
                    person = self.tracker.confirm_verified(candidate, frame, now)
        occluded_owner = (person is not None and self.identity is not None and
            getattr(self.recognizer, "face_occluded", False) is True and
            getattr(self.identity, "unsafe_faces", False) is not True and
            now-getattr(self.identity, "last_verified", -float("inf")) <= OWNER_OCCLUSION_GRACE)
        matte_owner = face_owner or (person if occluded_owner else None)
        if ((not mask_fresh or len(people) > 1) and self.settings.mode == "mystic"
                and matte_owner is not None and person is matte_owner
                and len(self.identity.faces) == 1 and (self.phase in ("vanishing", "vanished")
                    or self.pending_mystic_event is not None)):
            current = self._current_single_person_matte(frame, now, timestamp_ms)
            if current is not None:
                face = self.identity.faces[0]
                fx1, fy1, fx2, fy2 = face.box
                cx, cy = round((fx1+fx2)*.5), round((fy1+fy2)*.5)
                if 0 <= cy < current.shape[0] and 0 <= cx < current.shape[1] and current[cy, cx] > .4:
                    # Isolate the current semantic body that contains the fixed
                    # owner's face. Separate bodies remain outside this component.
                    count, labels, stats, _ = cv2.connectedComponentsWithStats((current > .35).astype(np.uint8))
                    label = int(labels[cy, cx])
                    component = labels == label
                    core = matte_owner.mask > .65
                    # Cropped hands can be disconnected at the camera edge while
                    # still strongly supported by the owner's instance silhouette.
                    for item in range(1, count):
                        if item == label:
                            continue
                        candidate = labels == item
                        area = int(stats[item, cv2.CC_STAT_AREA])
                        if np.count_nonzero(candidate & core) > area*.5:
                            component |= candidate
                    area = max(1, int(component.sum()))
                    remaining = []
                    for other in people:
                        if other is matte_owner:
                            continue
                        child = other.mask > .5
                        child_area = int(child.sum())
                        has_face = bool(self.identity.members.get(id(other), ()))
                        if (not has_face and 0 < child_area < area*.40 and
                                np.count_nonzero(child & component)/child_area >= .90):
                            self.mystic_parts.add(id(other))
                        else:
                            remaining.append(other)
                    render_mask = current*component.astype(np.float32)
                    if remaining:
                        # Do not extend removal into a separate unresolved body.
                        local = cv2.dilate((matte_owner.mask > .35).astype(np.uint8), np.ones((5, 5), np.uint8))
                        render_mask *= local
                    mask_fresh = self.mask_current = True
        if previous == "LOCKED" and person is None:
            self.interrupt_effect(now)
            self.auto_target.block()
            self.message = self.tracker.reason
        if (self.settings.mode == "mystic" and self.identity is not None and person is not None
                and self.background_ready() and
                (face_owner is not None or now-getattr(self.identity, "last_verified", -float("inf")) <= OWNER_OCCLUSION_GRACE)):
            # Observe before a late matte can suppress this frame. A clap often
            # occludes the face at exactly the frame its hands make contact.
            self._observe_mystic(frame, person, [p for p in people if p is not person], now, timestamp_ms)
        if (self.settings.mode == 'teleport' and person is not None and mask_fresh
                and not self.calibrating and self.room_scan is None and self.background_ready()):
            # Observe the owner's actual hand before a covered face can reject
            # that same frame. Identity, mask freshness and can_hide still gate
            # consuming the pose and any disappearance below.
            self._observe_teleport(frame, person, [p for p in people if p is not person], now, timestamp_ms)
        # An old result may be displayed as video, but must never drive hiding or gestures.
        if not mask_fresh:
            self.auto_target.reset_candidate()
            if self.settings.mode == "mystic" and self.tracker.person is not None:
                # Fresh camera landmarks remain useful while asynchronous body
                # masks lag. Mask readiness pauses removal, rather than erasing
                # the logical body lock. Fresh identity is checked again before
                # any queued event may hide pixels.
                if self.phase == "vanishing" and self.mask_paused_at is None:
                    self.mask_paused_at = now
            elif self.tracker.person is not None:
                candidate = (self.identity.observation_target(frame, people)
                             if self.identity is not None else None)
                if (candidate is person and candidate is not None
                        and self.identity.tracking_separated(candidate, people)):
                    # Keep identity across a short inference gap. Do not apply an
                    # old mask to new pixels: repeat the last rendered frame for
                    # at most 180 ms, without extending that original deadline.
                    if self.phase in ("vanishing", "appearing") and self.mask_paused_at is None:
                        self.mask_paused_at = now
                    if self.stable_output is not None and now-self.stable_output[0] <= .18:
                        held_output = self.stable_output[1]
                else:
                    self.lose_target("AI đang cập nhật mask mới; sẽ tự xác minh lại người đang dùng.", now)
            person = None
        elif self.mask_paused_at is not None:
            if self.started is not None:
                self.started += max(0., now-self.mask_paused_at)
            self.mask_paused_at = None
        if self.settings.mode == "mystic":
            np.maximum(union, self._mystic_hands(frame, timestamp_ms), out=union)
        if self.calibrating:
            if mask_fresh:
                self._calibrate(frame, union, people, timestamp_ms, now)
            output = frame.copy()
        else:
            # A scene guard protects an existing plate. With no valid plate it
            # must not replace the actionable setup error with camera warnings.
            reason = ""
            if mask_fresh and self.background_ready() and now-self.last_scene_check >= .12:
                reason = self.scene.check(frame, union, now=now)
                self.last_scene_check = now
            if reason:
                self.background.invalidate(reason)
                self.room_scan = None
                self.lose_target(reason)
                self.message = reason
                person = None
            learning = self.room_scan is None and not (self.settings.mode == "mystic" and self.phase != "ready")
            if learning and mask_fresh and self.background_ready() and now-self.last_background_update >= .12:
                guard = self._background_mask(frame, union, timestamp_ms, now)
                self.background.update(frame, guard)
                self.last_background_update = now
            if self.identity is not None and self.background_ready() and self.settings.mode == "mystic":
                # A fresh face can still anchor hand observations while the
                # asynchronous body mask is temporarily too old for removal.
                observation_target = person or face_owner
                if any(observation_target is p for p in people):
                    self._observe_mystic(frame, observation_target,
                        [p for p in people if p is not observation_target], now, timestamp_ms)
            if self.identity is not None and self.background_ready() and mask_fresh:
                if self.settings.mode in ("mystic", "teleport"):
                    verified = self.identity.resolve(frame, people, now, person,
                        owned_hand_occlusion=(getattr(self.recognizer,"face_occluded",False) is True
                                              if self.settings.mode == "mystic" else self._teleport_occluded(now)))
                else:
                    verified = self.identity.resolve(frame, people, now, person)
                if (self.settings.mode == "mystic" and verified is None and
                        (getattr(self.identity, "unsafe_faces", False) is True or
                         (face_owner is None and getattr(self.recognizer, "face_occluded", False) is not True))):
                    self.pending_mystic_event = None
                if verified is None and person is not None:
                    self.lose_target(self.identity.reason, now)
                    person = None
                elif verified is not None and person is None:
                    if self.identity.tracking_separated(verified, people):
                        person = self.tracker.confirm_verified(verified, frame, now)
                        if self.resume_state is not None:
                            self.phase, elapsed, self.log_anchor = self.resume_state
                            self.started = now-elapsed
                            self.resume_state = None
                            self.web, self.resume_web = self.resume_web, None
                            self.magic, self.resume_magic = self.resume_magic, None
                            # Recovery is not a new pose. Require the hand to be
                            # lowered before Teleport can toggle appearance again.
                            self.latched = self.settings.mode == "teleport"
                    else:
                        self.tracker.clear("Vùng người chưa được tách rõ. AI đang chờ xác minh lại.", "UNCERTAIN")
                        self.identity.state, self.identity.reason = "VERIFYING", self.tracker.reason
                self.message = self.identity.reason if self.tracker.state == "LOCKED" else self.tracker.reason if self.tracker.state == "UNCERTAIN" else self.identity.reason
            elif (self.identity is None and person is None and self.tracker.state == "UNSELECTED" and self.background_ready()
                    and mask_fresh):
                point = self.auto_target.observe(people, frame, now)
                if point is not None:
                    self.reveal()
                    if self.tracker.select(people, frame, *point, now):
                        person = self.tracker.person
                        self.message = "AI đang theo dõi người trong hình. Dùng cử chỉ hoặc bấm Biến mất."
            others = [p for p in people if p is not person and id(p) not in self.mystic_parts]
            if self.room_scan is not None and mask_fresh:
                guard = self._background_mask(frame, union, timestamp_ms, now)
                self.room_scan.update(frame, guard, person.mask if person is not None else None, now)
                self.message = self.room_scan.hint
                if self.room_scan.done:
                    self.background.install(self.room_scan.finish())
                    self.room_scan = None
                    self.reveal()
            if person is not None:
                self._gesture(frame, person, others, now, timestamp_ms)
            if (self.settings.mode == "mystic" and person is not None and self.identity is not None
                    and len(self.identity.faces) == 1):
                hand_matte = self._mystic_hands(frame, timestamp_ms)
                for part in people:
                    if id(part) in self.mystic_parts:
                        hand_matte = np.maximum(hand_matte, part.mask)
                pose = getattr(self.recognizer, "body_pose", None)
                pose_at = getattr(getattr(self.recognizer, "pose_tracker", None), "last_good", None)
                wrists = (pose.wrists if pose is not None and isinstance(pose_at, (int, float))
                          and 0 <= timestamp_ms/1000.-pose_at <= .25 else ())
                hand_area = max(1, int(np.count_nonzero(hand_matte)))
                owner_area = max(1, int(np.count_nonzero(person.mask > .35)))
                for other in others:
                    child = other.mask > .35
                    area = int(child.sum())
                    wrist_support = any(0 <= round(x) < child.shape[1] and 0 <= round(y) < child.shape[0]
                                        and child[round(y), round(x)] for x, y in wrists)
                    hand_support = np.count_nonzero(child & (hand_matte > .5))/max(1, min(area, hand_area)) > .25
                    if (other.score < .50 and not self.identity.members.get(id(other), ())
                            and (hand_support or (area < owner_area*.40 and wrist_support))):
                        self.mystic_parts.add(id(other))
                        hand_matte = np.maximum(hand_matte, other.mask)
                if np.any(hand_matte):
                    render_mask = np.maximum(render_mask if render_mask is not None else person.mask, hand_matte)
                    others = [p for p in others if id(p) not in self.mystic_parts]
            if person is not None and render_mask is not None and self.background_ready():
                protected = np.zeros_like(union)
                for p in others:
                    np.maximum(protected, p.mask, out=protected)
                self.render_background_covered = self.background.state.covers(render_mask, protected)
            output = frame.copy()
            if person is not None and self.can_hide() and self.phase != "ready":
                protected = np.zeros_like(union)
                for p in others:
                    np.maximum(protected, p.mask, out=protected)
                decorative = (self.settings.mode == "mystic" and self.magic is not None
                              and self.magic.stage in ("summoning", "cloaked", "drawing"))
                current_mask = render_mask if render_mask is not None else person.mask
                if decorative:
                    # Wearing/drawing does not remove the person. Full removal
                    # refinement, optical flow and a clean frame are unnecessary.
                    alpha = np.clip(current_mask, 0., 1.).copy()
                    alpha[protected > .15] = 0.
                else:
                    alpha = self.matte.refine(frame, current_mask, protected)
                background = self.background.state.image
                # Keep modest exposure compensation restricted to real observed background samples.
                # Robust color adjustment needs a representative sample, not
                # float64 copies/median of the entire frame on every output.
                sample = frame[::8, ::8]
                plate_sample = background[::8, ::8]
                eligible = (union[::8, ::8] < .1) & self.background.state.observed[::8, ::8]
                if not decorative and eligible.sum() > 200:
                    delta = np.median(sample[eligible].astype(np.float32) - plate_sample[eligible], axis=0)
                    magnitude = np.max(np.abs(delta))
                    if .5 <= magnitude < 20:
                        background = cv2.add(background, (float(delta[0]), float(delta[1]), float(delta[2]), 0))
                clean = frame if decorative else replace_region(frame, background, alpha)
                mode = self.settings.mode
                if self.phase == "vanished":
                    output = clean
                    if mode == "spider" and self.web is not None:
                        output = self.web.render(frame, clean, 1.)
                    if mode == "naruto" and self.log_anchor is not None:
                        effects.overlay_log(output, self.log, effects.landed_log_anchor(self.log_anchor, frame.shape[0]), cache=self.log_cache)
                else:
                    duration = getattr(self.settings, f"{mode}_seconds", 1.)
                    render_at = max(now, self.clock()) if mode == "teleport" else now
                    progress = min(1, max(0, (render_at - self.started) / duration))
                    if mode == "mystic":
                        self.magic.hand_mask = self._mystic_hands(frame, timestamp_ms)
                        faces = self.identity.members.get(id(person), ()) if self.identity is not None else ()
                        if isinstance(faces, (list,tuple)) and len(faces) == 1:
                            self.magic.face_box = faces[0].box
                        output = self.magic.render(frame, clean, alpha, max(0., now-self.started),
                                                  self.settings.void_seconds, self.settings.cloak_seconds,
                                                  body_pose=getattr(self.recognizer, "body_pose", None))
                        progress = 1. if self.magic.done else 0.
                        if self.magic.done and self.sound is not None:
                            self.sound.fadeout(120)
                        if self.magic.stage == 'ready' and not self.magic.wear_cloak:
                            # Abandoning a bare trace returns to the camera; it
                            # never implicitly summons or equips a garment.
                            self.magic = None
                            self.phase,self.started = 'ready',None
                    elif mode == "spider":
                        output = self.web.render(frame, clean, progress) if self.web is not None else clean
                    elif mode == "naruto":
                        if self.log_anchor is None:
                            self.log_anchor = effects.substitution_anchor(person.mask)
                        output = effects.render_substitution(frame, background, alpha, self.log, self.log_anchor,
                                                             max(.001, progress * effects.EFFECT_SECONDS), self.log_cache)
                    elif mode == "cloak":
                        if self.magic is None:
                            self.magic = MysticCloak.from_mask(person.mask)
                        output = self.magic.render(frame, clean, alpha, progress)
                    elif mode == "void":
                        if self.magic is None:
                            self.magic = VoidPortal.from_mask(person.mask)
                        output = self.magic.render(frame, clean, alpha, progress)
                    else:
                        survival = 1 - progress if self.phase == "appearing" else progress
                        output = effects.apply_dissolve(frame, background, alpha, survival, self.field, self.noise)
                        if mode == "teleport" and .02 < progress < .94:
                            output = effects.overlay_teleport_streaks(output, alpha, progress)
                    # Protect bystanders even from smoke/log/glow outside the subject matte.
                    output[protected > .15] = frame[protected > .15]
                    if progress >= 1:
                        self.phase = "ready" if self.phase == "appearing" else "vanished"
                output[protected > .15] = frame[protected > .15]
            elif self.settings.mode == "mystic" and face_owner is not None:
                active = self.magic or self.resume_magic
                if active is not None and not active.done:
                    elapsed = (max(0., (self.mask_paused_at or now)-self.started) if self.started is not None
                               else self.resume_state[1] if self.resume_state is not None else 0.)
                    output = active.preview(frame, face_owner.mask, elapsed,
                                            body_pose=getattr(self.recognizer, "body_pose", None))
                    for other in people:
                        if other is not face_owner:
                            output[other.mask > .15] = frame[other.mask > .15]
        if held_output is not None and self.background_ready() and self.phase != "ready":
            output = held_output
        elif (self.identity is not None and person is not None and self.can_hide()
              and self.phase != "ready"):
            self.stable_output = (now, output.copy())
        else:
            self.stable_output = None
        if (self.pending_sound and person is not None and self.can_hide()
                and self.phase in ("vanishing", "vanished")
                and not np.array_equal(output, frame)):
            # Publish the first visible cue and start its preloaded sound together,
            # after masking/rendering work, rather than during command handling.
            self.pending_sound = False
            self._play_sound()
        if (self.pending_magic_cue and person is not None and self.can_hide()
                and self.phase == "vanishing" and not np.array_equal(output, frame)
                and (self.pending_magic_cue != "portal" or now-self.started-self.magic.stage_at > 0)):
            cue, self.pending_magic_cue = self.pending_magic_cue, None
            self._play_sound(cue)
        return OutputFrame(self.frame_id, captured_at, self.clock(), np.ascontiguousarray(output))
