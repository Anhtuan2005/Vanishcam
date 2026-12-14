"""Owner-associated shoulder joints and wrist positions, in camera pixels."""
from dataclasses import dataclass
import math

import cv2
import numpy as np

try:
    from .pose_assets import POSE_MODEL, verify_pose
except ImportError:
    from pose_assets import POSE_MODEL, verify_pose


@dataclass(frozen=True)
class BodyPose:
    left: tuple[float, float]
    right: tuple[float, float]
    neck_y: float
    wrists: tuple[tuple[float, float], ...] = ()
    tracked: bool = True

    @property
    def span(self):
        return float(np.linalg.norm(np.asarray(self.right)-self.left))


def from_landmarks(landmarks, rect, shape, owner_mask=None):
    if len(landmarks) < 33:
        return None
    x1, y1, x2, y2 = rect
    points = np.float32([(x1+p.x*(x2-x1), y1+p.y*(y2-y1)) for p in landmarks])
    quality = np.float32([min(getattr(p, "visibility", 1.), getattr(p, "presence", 1.)) for p in landmarks])
    height, width = shape[:2]
    if not np.isfinite(points[:13]).all() or np.min(quality[[0, 11, 12]]) < .45:
        return None
    shoulders = sorted(points[[11, 12]], key=lambda p: p[0])
    left, right = shoulders
    span = float(np.linalg.norm(right-left))
    if not width*.055 <= span <= width*.94 or abs(right[1]-left[1]) > span*.65:
        return None
    if not all(0 <= p[0] < width and 0 <= p[1] < height*1.15 for p in shoulders):
        return None
    # A pose from another person in the contextual crop must not fit this cape.
    # The face/nose and shoulder midpoint must both agree with the owner matte.
    if owner_mask is not None:
        for point in (points[0], (left+right)*.5):
            px, py = np.rint(point).astype(int)
            if not (0 <= px < width and 0 <= py < height) or owner_mask[py, px] < .25:
                return None
    shoulder_y = float((left[1]+right[1])*.5)
    if points[0, 1] >= shoulder_y:
        return None
    neck_y = float(points[0, 1]+(shoulder_y-points[0, 1])*.59)
    wrists = tuple(tuple(map(float, points[i])) for i in (15, 16)
                   if quality[i] >= .5 and 0 <= points[i, 0] < width and 0 <= points[i, 1] < height)
    return BodyPose(tuple(map(float, left)), tuple(map(float, right)), neck_y, wrists)


def silhouette_shoulders(mask):
    """Conservative fallback for temporarily missing pose joints, including crops."""
    binary = (mask > .4).astype(np.uint8)
    x, y, w, h = cv2.boundingRect(binary)
    if w < 2 or h < 2:
        return BodyPose((mask.shape[1]*.35, mask.shape[0]*.65),
                        (mask.shape[1]*.65, mask.shape[0]*.65), mask.shape[0]*.57, tracked=False)
    widths, centers = [], []
    for row in binary[y:y+h]:
        edges = np.diff(np.r_[0, row, 0].astype(np.int8))
        starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
        if starts.size:
            i = np.argmax(ends-starts)
            widths.append(float(ends[i]-starts[i]))
            centers.append(float((ends[i]+starts[i])*.5))
        else:
            widths.append(0.)
            centers.append(x+w*.5)
    widths = np.asarray(widths)
    # Find the first neck-to-torso widening. Looking only at a fixed percentage
    # of the visible height is exactly what failed for seated, cropped users.
    head_width = max(8., float(np.max(widths[:max(2, round(h*.30))])))
    candidates = np.flatnonzero((widths > head_width*1.38)&(np.arange(h) > h*.19))
    index = int(candidates[0]) if candidates.size else round(h*.46)
    index = min(h-1, max(1, index))
    span = float(np.clip(widths[index]*.86, w*.38, w*.88))
    cx = centers[index]
    sy = y+index
    return BodyPose((cx-span*.5, sy), (cx+span*.5, sy),
                    max(y+h*.38, sy-span*.16), tracked=False)


class BodyPoseTracker:
    def __init__(self, detector):
        self.detector = detector
        self.reset()

    @classmethod
    def create(cls):
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision
        verify_pose()
        detector = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(POSE_MODEL)),
            running_mode=vision.RunningMode.VIDEO, num_poses=1,
            min_pose_detection_confidence=.35, min_pose_presence_confidence=.35,
            min_tracking_confidence=.4, output_segmentation_masks=False))
        return cls(detector)

    def reset(self):
        self.pose = None
        self.last_attempt = self.last_good = -math.inf

    def update(self, image, timestamp_ms, rect, shape, mask=None):
        now = timestamp_ms/1000.
        if now-self.last_attempt >= .16:
            self.last_attempt = now
            result = self.detector.detect_for_video(image, timestamp_ms)
            measured = next((p for landmarks in result.pose_landmarks
                             if (p := from_landmarks(landmarks, rect, shape, mask)) is not None), None)
            if measured is not None:
                # Smooth joints, but use current wrists for fast gestures.
                if self.pose is not None:
                    def blend(old, new):
                        return tuple(np.asarray(old)*.35+np.asarray(new)*.65)
                    measured = BodyPose(blend(self.pose.left, measured.left), blend(self.pose.right, measured.right),
                                        self.pose.neck_y*.35+measured.neck_y*.65, measured.wrists)
                self.pose, self.last_good = measured, now
        if now-self.last_good > .75:
            self.pose = None
        return self.pose

    def close(self):
        self.detector.close()
