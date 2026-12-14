"""Local index/little-finger web-shoot pose and hand position, using existing models."""
from __future__ import annotations

import mediapipe as mp
import numpy as np

try:
    from .gestures import filter_owned_result
except ImportError:
    from gestures import filter_owned_result


def web_pose_score(points):
    """Rotation/mirror invariant geometry; thumb may be hidden by perspective."""
    points = np.asarray(points)
    if points.shape != (21, 3) or not np.isfinite(points).all():
        return 0.
    quality, extended, folded, lengths = [], [], [], []
    for base in (5, 9, 13, 17):
        finger = points[base:base+4]
        length = float(np.linalg.norm(np.diff(finger, axis=0), axis=1).sum())
        ratio = float(np.linalg.norm(finger[-1]-finger[0]))/max(1e-8, length)
        reach = float(np.linalg.norm(finger[-1]-points[0]))/max(1e-8, float(np.linalg.norm(finger[1]-points[0])))
        lengths.append(length)
        quality.append(ratio)
        extended.append(length > 1e-6 and ratio >= .81 and reach > 1.06)
        folded.append(ratio < .78 or reach <= 1.03)
    if not (extended[0] and extended[3] and folded[1] and folded[2]):
        return 0.
    # Distinct, separated outer fingers; a clenched fist or narrow V is rejected.
    if np.linalg.norm(points[8]-points[20]) < min(lengths[0], lengths[3])*.35:
        return 0.
    return float(min(quality[0], quality[3]))


def unrotate(point, turns):
    x, y = point
    return ((x, y), (1-y, x), (1-x, 1-y), (y, 1-x))[turns % 4]


class SpiderGestureRecognizer:
    def __init__(self, primary, alternate):
        self.primary, self.alternate = primary, alternate
        self.last_hand_count = 0
        self.last_score = 0.
        self.retry_cursor = 0
        self.next_retry_ms = 0
        self.preferred_view = None

    def _match(self, image, result, threshold):
        if getattr(self, "ownership_required", False):
            result = filter_owned_result(image, result)
        self.last_hand_count = max(self.last_hand_count, len(result.hand_landmarks))
        for i, hand in enumerate(result.hand_landmarks):
            points = np.float32([(p.x*image.width, p.y*image.height, 0) for p in hand])
            score = web_pose_score(points)
            worlds = getattr(result, "hand_world_landmarks", ())
            if i < len(worlds):
                score = max(score, web_pose_score(np.float32([(p.x, p.y, p.z) for p in worlds[i]])))
            self.last_score = max(self.last_score, score)
            if score >= threshold:
                palm = np.mean([(hand[j].x, hand[j].y) for j in (0, 5, 9, 13, 17)], axis=0)
                return tuple(np.clip(palm, 0, 1))
        return None

    def recognize_web(self, image, timestamp_ms, threshold=.62):
        self.last_hand_count, self.last_score = 0, 0.
        point = self._match(image, self.primary.detect_for_video(image, timestamp_ms), threshold)
        if point is not None:
            return point
        if timestamp_ms < self.next_retry_ms:
            return None
        rgb = image.numpy_view()
        h, w = rgb.shape[:2]
        # One bounded IMAGE retry per call, preserving VIDEO timestamps. Rotate
        # and magnify the lower area only when the main view did not match.
        views = [(0, 0, w, h, k) for k in (1, 3, 2)]
        views += [(0, int(.25*h), w, h, k) for k in (0, 1, 3)]
        selected = self.preferred_view or views[self.retry_cursor % len(views)]
        self.retry_cursor += 1
        x1, y1, x2, y2, k = selected
        rotated = mp.Image(image_format=mp.ImageFormat.SRGB,
            data=np.ascontiguousarray(np.rot90(rgb[y1:y2, x1:x2], k)))
        point = self._match(rotated, self.alternate.detect(rotated), threshold)
        self.next_retry_ms = timestamp_ms+100
        self.preferred_view = selected if point is not None else None
        if point is None:
            return None
        x, y = unrotate(point, k)
        return ((x1+x*(x2-x1))/w, (y1+y*(y2-y1))/h)

    def close(self):
        try:
            self.primary.close()
        finally:
            self.alternate.close()
