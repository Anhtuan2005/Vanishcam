"""Measure visible body proportions before dressing; keep ratios as the wearer moves."""
from collections import deque
from dataclasses import dataclass
import math

import numpy as np

try:
    from .body_pose import BodyPose
except ImportError:
    from body_pose import BodyPose


@dataclass(frozen=True)
class BodyProfile:
    neck_width: float = .26
    neck_rise: float = .16
    neck_offset: float = 0.
    torso_width: float = 1.20
    length: float = 2.10
    shoulder_lift: float = .08

    def values(self):
        return np.float32([self.neck_width, self.neck_rise, self.neck_offset,
                           self.torso_width, self.length, self.shoulder_lift])


def measure_body(pose, mask, face_boxes=()):
    """Ratios in the shoulder coordinate system; never infer centimeters from RGB."""
    if not isinstance(pose, BodyPose) or not pose.tracked or mask.ndim != 2:
        return None
    left, right = np.float32(pose.left), np.float32(pose.right)
    span = pose.span
    height, width = mask.shape
    if span < width*.07 or not all(2 <= x < width-2 and 2 <= y < height-2 for x, y in (left, right)):
        return None
    ex = (right-left)/span
    ey = np.float32([-ex[1], ex[0]])
    center = (left+right)*.5
    offset = 0.
    if len(face_boxes) == 1:
        x1, y1, x2, y2 = face_boxes[0]
        offset = float(np.clip(np.dot(np.float32([(x1+x2)*.5, (y1+y2)*.5])-center, ex)/span, -.18, .18))
    axis = np.linspace(-.66, .66, 161, dtype=np.float32)

    def section(depth):
        pixels = np.rint(center+(offset+axis[:, None])*span*ex+depth*span*ey).astype(int)
        inside = ((pixels[:, 0] >= 0)&(pixels[:, 0] < width)&
                  (pixels[:, 1] >= 0)&(pixels[:, 1] < height))
        foreground = np.zeros(len(axis), bool)
        foreground[inside] = mask[pixels[inside, 1], pixels[inside, 0]] > .45
        mid = len(axis)//2
        if not foreground[mid]:
            return None
        lo = hi = mid
        while lo > 0 and foreground[lo-1]:
            lo -= 1
        while hi+1 < len(axis) and foreground[hi+1]:
            hi += 1
        return float(axis[hi]-axis[lo]), float((axis[hi]+axis[lo])*.5+offset)

    start = float(np.clip(min(-.42, (pose.neck_y-center[1])/span-.15), -.70, -.40))
    sections = [(depth, result) for depth in np.linspace(start, -.025, 20)
                if (result := section(depth)) is not None and .12 <= result[0] <= .64]
    if len(sections) < 3:
        return None
    narrow = float(np.percentile([result[0] for _, result in sections], 25))
    neck = [(depth, result) for depth, result in sections if result[0] <= narrow*1.30]
    depth, (_, neck_center) = neck[-1]
    neck_width = float(np.clip(np.median([result[0] for _, result in neck]), .18, .38))
    torso = [result[0] for depth in (.12, .22, .34, .45)
             if (result := section(depth)) is not None and result[0] >= .7]
    if not torso:
        return None
    torso_width = float(np.clip(np.median(torso), 1., 1.55))
    # A cropped seated torso is not a short body. Preserve a virtual hem below
    # the image; use the visible silhouette height only when its feet are in view.
    ys, _ = np.where(mask > .45)
    length = 2.1
    if len(ys) and ys.max() < height-max(5, round(height*.04)):
        length = float(np.clip((ys.max()-center[1])/span, 1.3, 3.0))
    # Joints sit inside the deltoid. The garment seam rests on the visible upper
    # shoulder boundary, which is often much higher for a close seated wearer.
    edges = []
    for side in (-.5, .5):
        for rise in np.linspace(-.36, -.015, 32):
            pixel = np.rint(center+side*span*ex+rise*span*ey).astype(int)
            x, y = pixel
            if 0 <= x < width and 0 <= y < height and mask[y, x] > .65:
                edges.append(-rise)
                break
    neck_rise = float(np.clip(-depth, .10, .55))
    shoulder_lift = float(np.clip(np.median(edges) if edges else .12, .02, max(.02, neck_rise-.045)))
    return BodyProfile(neck_width, neck_rise, float(np.clip(neck_center, -.20, .20)),
                       torso_width, length, shoulder_lift)


class BodyCalibrator:
    MIN_SAMPLES = 7
    HOLD_SECONDS = 1.1

    def __init__(self):
        self.reset()

    def reset(self):
        self.profile = None
        self.samples = deque()
        self.last_sample = -math.inf
        self.progress = 0.
        self.hint = "Hạ tay, nhìn thẳng và giữ yên khoảng 1–2 giây để đo cổ, vai và thân."

    @property
    def ready(self):
        return self.profile is not None

    def observe(self, pose, mask, sample_at, now, face_boxes=()):
        if self.ready:
            return
        if (not isinstance(sample_at, (int, float)) or not 0 <= now-sample_at <= .30
                or sample_at <= self.last_sample):
            return
        self.last_sample = sample_at
        profile = measure_body(pose, mask, face_boxes)
        if profile is None:
            self.samples.clear()
            self.progress = 0.
            self.hint = "Để thấy rõ cổ, cả hai vai và phần ngực trong hình rồi giữ yên."
            return
        shoulder_y = (pose.left[1]+pose.right[1])*.5
        if any(y < shoulder_y-pose.span*.06 for _, y in pose.wrists):
            self.samples.clear()
            self.progress = 0.
            self.hint = "Hạ hai tay để đo đúng phần cổ và vai trước khi gọi áo."
            return
        geometry = np.float32([*pose.left, *pose.right])/pose.span
        if self.samples:
            last_at, last_pose, _, last_span = self.samples[-1]
            if (sample_at-last_at > .45 or abs(pose.span/last_span-1) > .10 or
                    np.linalg.norm(geometry-last_pose) > .16):
                self.samples.clear()
        self.samples.append((sample_at, geometry, profile.values(), pose.span))
        while self.samples and sample_at-self.samples[0][0] > 2.0:
            self.samples.popleft()
        duration = sample_at-self.samples[0][0]
        self.progress = min(1., len(self.samples)/self.MIN_SAMPLES, duration/self.HOLD_SECONDS)
        self.hint = f"Đang đo cơ thể {round(self.progress*100)}% · Giữ yên, hạ tay và nhìn thẳng."
        if len(self.samples) >= self.MIN_SAMPLES and duration >= self.HOLD_SECONDS:
            poses = np.asarray([row[1] for row in self.samples])
            values = np.asarray([row[2] for row in self.samples])
            if np.max(np.std(poses, axis=0)) > .055 or np.max(np.std(values[:, :3], axis=0)) > .055:
                self.samples.popleft()
                self.progress = min(self.progress, .9)
                self.hint = "Vai hoặc cổ còn chuyển động. Giữ yên thêm một chút để đo chính xác."
                return
            self.profile = BodyProfile(*map(float, np.median(values, axis=0)))
            self.progress = 1.
            self.hint = "Đã đo cổ, hai vai và bề ngang thân · Đập hai tay để gọi áo choàng."
