"""Background provenance and conservative scene-change detection, entirely in RAM."""
from __future__ import annotations

from dataclasses import dataclass
import warnings
import time
from pathlib import Path
import cv2
import numpy as np


@dataclass
class BackgroundState:
    image: np.ndarray
    observed: np.ndarray
    source: str = "automatic"
    valid: bool = True
    reason: str = ""

    @property
    def observed_fraction(self):
        return float(self.observed.mean())

    def covers(self, mask, protected=None):
        """A scanned plate never substitutes inferred or unobserved pixels."""
        if self.source != "scanned":
            return True
        region = replacement_region(mask)
        if protected is not None:
            region &= protected <= .15
        return bool(np.all(self.observed[region]))


def replacement_region(mask):
    # Include the opaque expansion and soft edge of MatteRefiner.
    size = max(17, round(min(mask.shape)*.035) | 1)
    return cv2.dilate((mask > .12).astype(np.uint8),
                      cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size,size))).astype(bool)


class RoomScan:
    """Collect measured room pixels while the owner stays in the camera view."""
    def __init__(self, shape, owner_mask, now):
        self.image = np.zeros(shape, np.uint8)
        self.observed = np.zeros(shape[:2], bool)
        self.stable = np.zeros(shape[:2], np.uint8)
        self.previous = None
        self.last_at = None
        self.started = now
        self.done = False
        x,y,w,h = cv2.boundingRect((owner_mask > .2).astype(np.uint8))
        self.center = (x+w*.5, y+h*.5)
        self.required = replacement_region(owner_mask)
        self.hint = "Giữ nguyên vị trí khoảng một giây để bắt đầu lấy nền."

    @property
    def progress(self):
        return float(self.observed[self.required].mean()) if np.any(self.required) else 0.

    def update(self, frame, all_people, owner_mask, now):
        if self.done or (self.last_at is not None and now-self.last_at < .1):
            return
        safe = ~replacement_region(all_people)
        continuous = self.last_at is not None and 0 < now-self.last_at <= .45
        if continuous and self.previous is not None:
            quiet = np.max(cv2.absdiff(frame, self.previous), axis=2) < 7
            self.stable = np.where(safe & quiet, np.minimum(self.stable+1, 10), 0).astype(np.uint8)
            learn = (self.stable >= 4) & ~self.observed
            self.image[learn] = frame[learn]
            self.observed[learn] = True
        else:
            self.stable.fill(0)
        self.previous, self.last_at = frame.copy(), now
        if now-self.started < 1.:
            return
        if self.progress < 1.:
            self.hint = "Dịch cả người sang trái, giữ một giây; rồi sang phải. Giữ camera cố định."
            if now-self.started > 10:
                self.hint = "Dịch người rộng hơn sang hai bên để lộ phần nền còn che, kể cả sau vai và ghế."
            return
        self.hint = "Đã lấy đủ nền. Trở về vị trí ban đầu để kiểm tra và hoàn tất."
        if owner_mask is not None:
            x,y,w,h = cv2.boundingRect((owner_mask > .2).astype(np.uint8))
            centered = abs(x+w*.5-self.center[0]) < frame.shape[1]*.10
            if w and centered and np.all(self.observed[replacement_region(owner_mask)]):
                self.done = True
                self.hint = "Nền thật đã sẵn sàng. Bạn có thể biến mất ngay tại vị trí này."

    def finish(self):
        if not self.done:
            raise ValueError("Chưa lấy đủ nền thật. Tiếp tục dịch người sang hai bên.")
        # Unknown pixels stay explicitly unknown, never inpaint them into a
        # plausible but body-shaped patch. covers() protects every substitution.
        return BackgroundState(self.image.copy(), self.observed.copy(), "scanned")

    def preview(self, frame):
        """Guidance for the control panel only, never the outgoing camera."""
        result = frame.copy()
        missing = self.required & ~self.observed
        result[missing] = np.rint(result[missing]*.55 + np.float32([60,175,245])*.45).astype(np.uint8)
        return result


def exclusion(mask):
    size = max(5, round(min(mask.shape) * .015) | 1)
    return cv2.dilate((mask > .12).astype(np.uint8),
                      cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))).astype(bool)


def build_background(frames, masks, source="automatic"):
    if not frames or len(frames) != len(masks):
        raise ValueError("Frames and masks must be non-empty and have matching lengths.")
    shape = frames[0].shape
    if any(f.shape != shape for f in frames) or any(m.shape != shape[:2] for m in masks):
        raise ValueError("Each frame and mask must have the same dimensions.")
    visible = np.stack([~exclusion(m) for m in masks])
    observed = visible.any(axis=0)
    if observed.mean() < .05:
        raise ValueError("Không đủ vùng nền nhìn thấy. Chọn ảnh nền hoặc chụp phòng trống.")
    samples = np.stack(frames).astype(np.float32)
    samples[~visible] = np.nan
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        image = np.nanmedian(samples, axis=0)
    image = np.nan_to_num(image).round().astype(np.uint8)
    if not observed.all():
        image = cv2.inpaint(image, (~observed).astype(np.uint8) * 255, 7, cv2.INPAINT_TELEA)
    return BackgroundState(image, observed, source)


def image_background(path, shape, mirror=False):
    try:
        encoded = np.fromfile(str(Path(path)), np.uint8)
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    except OSError as error:
        raise ValueError("Không đọc được ảnh nền. Chọn lại file JPG/PNG.") from error
    if image is None:
        raise ValueError("Ảnh nền không hợp lệ. Chọn file JPG/PNG.")
    h, w = shape[:2]
    # Explicit center-crop / cover, never stretch. The panel describes this policy.
    ratio = max(w / image.shape[1], h / image.shape[0])
    image = cv2.resize(image, (max(w, round(image.shape[1] * ratio)), max(h, round(image.shape[0] * ratio))))
    y, x = (image.shape[0] - h) // 2, (image.shape[1] - w) // 2
    image = image[y:y + h, x:x + w].copy()
    if mirror:
        image = cv2.flip(image, 1)
    return BackgroundState(image, np.zeros((h, w), bool), "image")


class BackgroundManager:
    def __init__(self):
        self.state = None
        self.previous = None
        self.stable = None

    def install(self, state):
        self.state = state
        self.previous = None
        self.stable = np.zeros(state.observed.shape, np.uint8)

    def invalidate(self, reason):
        if self.state:
            self.state.valid = False
            self.state.reason = reason

    def update(self, frame, all_people):
        if self.state is None or not self.state.valid or self.state.source != "automatic":
            return
        safe = ~exclusion(all_people)
        if self.previous is not None:
            difference = np.max(cv2.absdiff(frame, self.previous), axis=2)
            stable = safe & (difference < 5)
            self.stable = np.where(stable, np.minimum(self.stable.astype(np.uint16) + 1, 10), 0).astype(np.uint8)
            learn = self.stable >= 4
            # Learn only stable, observed pixels. Inpainted pixels never count as observations.
            self.state.image[learn] = frame[learn]
            self.state.observed[learn] = True
        self.previous = frame.copy()


class SceneGuard:
    """Confirm reference-relative room motion, excluding bodies and nearby chairs."""
    def __init__(self):
        self.reference = None
        self.reference_safe = None
        self.light_count = 0
        self.motion = np.eye(3, dtype=np.float64)
        self.motion_count = 0
        self.motion_at = None
        self.motion_vector = None
        self.evidence = "waiting"

    def reset(self):
        self.__init__()

    @staticmethod
    def safe_region(gray, foreground):
        occupied = cv2.resize((foreground > .12).astype(np.uint8), (320, 180), interpolation=cv2.INTER_NEAREST)
        safe = 1 - cv2.dilate(occupied, np.ones((5, 5), np.uint8))
        # Instance masks can miss a moving chair, hair or a fast hand. Features
        # anywhere inside the person's expanded bounding region are not room anchors.
        count, _, stats, _ = cv2.connectedComponentsWithStats(occupied)
        for x, y, w, h, area in stats[1:count]:
            if area >= 58:
                safe[max(0, y-8):min(180, y+h+8), max(0, x-8):min(320, x+w+8)] = 0
        # Fixed letterbox edges are not physical features in the room.
        return safe & cv2.erode((gray > 5).astype(np.uint8), np.ones((7, 7), np.uint8))

    def check(self, frame, foreground, now=None):
        now = time.perf_counter() if now is None else now
        gray = cv2.cvtColor(cv2.resize(frame, (320, 180)), cv2.COLOR_BGR2GRAY)
        safe = self.safe_region(gray, foreground)
        if self.reference is None:
            self.reference, self.reference_safe = gray, safe
            return ""
        common = safe & self.reference_safe
        reason = ""
        candidate = None
        points = cv2.goodFeaturesToTrack(self.reference, maxCorners=160, qualityLevel=.02,
                                         minDistance=10, mask=common * 255)
        self.evidence = "insufficient_room_features"
        if points is not None and len(points) >= 16:
            moved, status, _ = cv2.calcOpticalFlowPyrLK(self.reference, gray, points, None)
            if moved is not None:
                back, back_status, _ = cv2.calcOpticalFlowPyrLK(gray, self.reference, moved, None)
                if back is not None:
                    good = (status.ravel().astype(bool) & back_status.ravel().astype(bool)
                            & np.isfinite(moved).all(axis=(1, 2))
                            & (np.linalg.norm(points-back, axis=2).ravel() < .75))
                    a, b = points[good].reshape(-1, 2), moved[good].reshape(-1, 2)
                    inside = (b[:, 0] >= 0) & (b[:, 0] < 320) & (b[:, 1] >= 0) & (b[:, 1] < 180)
                    a, b = a[inside], b[inside]
                    if len(a):
                        valid = safe[b[:, 1].astype(int), b[:, 0].astype(int)] > 0
                        a, b = a[valid], b[valid]
                    if len(a) >= 16:
                        affine, inliers = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=1.0)
                        if affine is not None and inliers is not None and inliers.mean() >= .75:
                            distributed = a[inliers.ravel().astype(bool)]
                            cells = set(zip((distributed[:, 0] // 80).astype(int), (distributed[:, 1] // 60).astype(int)))
                            if (len(distributed) >= 16 and len(cells) >= 6
                                    and np.ptp(distributed[:, 0]) > 144 and np.ptp(distributed[:, 1]) > 63):
                                # Each measurement is relative to the plate reference;
                                # small pairwise fitting errors can never accumulate.
                                self.motion[:2] = affine
                                controls = np.float64([[20, 20], [300, 20], [20, 160], [300, 160], [160, 90]])
                                vector = controls @ affine[:, :2].T + affine[:, 2] - controls
                                distance = float(np.median(np.linalg.norm(vector, axis=1)))
                                scale = np.hypot(affine[0, 0], affine[0, 1])
                                rotation = abs(np.arctan2(affine[1, 0], affine[0, 0]))
                                self.evidence = "stable"
                                if distance > 3 or abs(scale-1) > .025 or rotation > .02:
                                    candidate = (vector, distance > 12 or abs(scale-1) > .08 or rotation > .07)
        if candidate is not None:
            vector, large = candidate
            coherent = (self.motion_vector is not None and
                        np.sum(vector*self.motion_vector) / max(1e-6, np.linalg.norm(vector)*np.linalg.norm(self.motion_vector)) > .65)
            if not coherent:
                self.motion_count, self.motion_at = 0, now
            self.motion_count += 1
            self.motion_vector = vector
            self.evidence = "confirming_motion"
            if self.motion_count >= (2 if large else 3) and now-self.motion_at >= (.1 if large else .25):
                reason = "Camera đã đổi vị trí. Giữ camera cố định rồi tạo lại nền để tiếp tục."
        else:
            self.motion_count, self.motion_at, self.motion_vector = 0, None, None
        eligible = common.astype(bool)
        if eligible.mean() > .12:
            delta = float(np.median(gray[eligible].astype(float) - self.reference[eligible]))
            self.light_count = self.light_count + 1 if abs(delta) > 25 else 0
            if self.light_count >= 3:
                reason = "Ánh sáng thay đổi nhiều. Đợi ổn định rồi tạo lại nền."
        else:
            self.light_count = 0
        return reason
