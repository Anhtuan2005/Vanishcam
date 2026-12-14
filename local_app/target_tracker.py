"""Conservative session tracking. Ambiguity clears selection instead of switching people."""
from __future__ import annotations
import cv2
import numpy as np


def box_iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    return intersection / max(1, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - intersection)


def appearance(frame, person):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], (person.mask > .7).astype(np.uint8), [16, 8], [0, 180, 0, 256])
    return cv2.normalize(hist, hist).astype(np.float32)


def target_point(person):
    ys, xs = np.nonzero(person.mask > .5)
    if not len(xs):
        return None
    index = np.argmin((xs-np.median(xs))**2 + (ys-np.median(ys))**2)
    return int(xs[index]), int(ys[index])


def masks_conflict(a, b):
    # Boxes can overlap around two disjoint silhouettes, or a raised arm.
    aa, bb = a.mask[::4, ::4] > .5, b.mask[::4, ::4] > .5
    return np.count_nonzero(aa & bb)/max(1, min(aa.sum(), bb.sum())) > .12


class TargetTracker:
    def __init__(self):
        self.person = None
        self.histogram = None
        self.state = "UNSELECTED"
        self.reason = "AI đang chờ xác minh người trong hình."
        self.last_at = 0.0

    def clear(self, reason="AI đang chờ xác minh lại người trong hình.", state="UNSELECTED"):
        self.person = None
        self.histogram = None
        self.state, self.reason = state, reason

    def confirm_verified(self, person, frame, now):
        """Retain an existing lock using a fresh, unique session-owner face.

        The caller must verify the fixed owner first. Other instance masks must
        remain protected by the compositor, including overlapping fragments.
        """
        self.person, self.last_at = person, now
        self.histogram = appearance(frame, person)
        self.state, self.reason = "LOCKED", "Đang theo dõi người đã xác minh."
        return person

    def select(self, people, frame, x, y, now):
        h, w = frame.shape[:2]
        if not (0 <= x < w and 0 <= y < h):
            return False
        hits = [p for p in people if p.mask[y, x] > .5]
        if len(hits) != 1:
            self.clear("Chưa xác định được một vùng cơ thể riêng biệt. AI đang chờ hình rõ hơn.")
            return False
        target = hits[0]
        if any(p is not target and masks_conflict(target, p) for p in people):
            self.clear("Vùng người chưa được tách rõ. AI đang chờ xác minh lại.", "UNCERTAIN")
            return False
        self.person, self.histogram = target, appearance(frame, target)
        self.last_at, self.state, self.reason = now, "LOCKED", "Đang theo dõi người đã xác minh."
        return True

    def update(self, people, frame, now, appearance_occluded=False):
        if self.person is None:
            return None
        if now - self.last_at > .4:
            self.clear("Theo dõi bị gián đoạn. AI đang tự xác minh lại.", "LOST")
            return None
        ranked = sorted(((box_iou(self.person.box, p.box), p) for p in people), key=lambda x: -x[0])
        if not ranked or ranked[0][0] < .35 or (len(ranked) > 1 and ranked[0][0] - ranked[1][0] < .2):
            self.clear("Mất dấu người đang theo dõi. AI đang tự xác minh lại.", "LOST")
            return None
        target = ranked[0][1]
        if any(p is not target and masks_conflict(target, p) for p in people):
            self.clear("Vùng người chưa được tách rõ. AI tạm hiện lại để xác minh mục tiêu.", "UNCERTAIN")
            return None
        hist = appearance(frame, target)
        if not appearance_occluded and cv2.compareHist(self.histogram, hist, cv2.HISTCMP_BHATTACHARYYA) > .48:
            self.clear("Chưa chắc đúng người đang dùng. AI đang tự xác minh lại.", "UNCERTAIN")
            return None
        self.person, self.last_at = target, now
        # Anchor appearance to acquisition; do not drift into a new identity.
        return target


class SinglePersonAcquirer:
    """Acquire once after stable single-person observations; never replace a lost target."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.armed = True
        self.reset_candidate()

    def reset_candidate(self):
        self.candidate = TargetTracker()
        self.since = None
        self.samples = 0

    def block(self):
        self.armed = False
        self.reset_candidate()

    def observe(self, people, frame, now):
        if not self.armed:
            return None
        if len(people) != 1 or people[0].score < .55:
            self.reset_candidate()
            return None
        if self.candidate.person is not None and self.candidate.update(people, frame, now) is None:
            self.reset_candidate()
        if self.candidate.person is None:
            point = target_point(people[0])
            if point is None or not self.candidate.select(people, frame, *point, now):
                self.reset_candidate()
                return None
            self.since = now
        self.samples += 1
        if self.samples >= 3 and now-self.since >= .45:
            self.armed = False
            return target_point(people[0])
        return None
