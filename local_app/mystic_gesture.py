"""Temporal clap, sling-ring circle and lateral flick gestures for one owner."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import itertools
import math

import cv2
import numpy as np

try:
    from .gestures import filter_owned_result
    from .body_pose import BodyPose
except ImportError:
    from gestures import filter_owned_result
    from body_pose import BodyPose


@dataclass(frozen=True)
class MagicGesture:
    kind: str
    progress: float = 0.
    direction: int = 0
    center: tuple[float, float] | None = None
    radius: float = 0.


def circle_fit(samples):
    """Reject waves, scribbles and tiny finger jitter, in isotropic coordinates."""
    if len(samples) < 5:
        return None
    points = np.asarray([p[1] for p in samples], np.float32)
    xy = points-points.mean(axis=0)
    if np.linalg.matrix_rank(xy, tol=.004) < 2:
        return None
    a = np.column_stack((2*xy, np.ones(len(xy))))
    fit = np.linalg.lstsq(a, np.sum(xy*xy, axis=1), rcond=None)[0]
    center = fit[:2]+points.mean(axis=0)
    radius = float(np.sqrt(max(0., fit[2]+fit[0]**2+fit[1]**2)))
    if not .035 <= radius <= .45:
        return None
    offsets = points-center
    distances = np.linalg.norm(offsets, axis=1)
    if float(np.std(distances))/radius > .30:
        return None
    angles = np.unwrap(np.arctan2(offsets[:, 1], offsets[:, 0]))
    differences = np.diff(angles)
    travel = float(np.abs(differences).sum())
    sweep = float(abs(angles[-1]-angles[0]))
    if travel < .1 or sweep/travel < .82 or np.max(np.abs(differences)) > 1.85:
        return None
    return center, radius, sweep, float(np.linalg.norm(points[-1]-points[0]))


class MysticMotion:
    """Input samples are full-frame normalized hand points, never crop coordinates."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.tracks = []
        self.last_at = None
        self.last_seen = -math.inf
        self.clap_open = None
        self.stage = None
        self.drawing_until = -math.inf
        self.flick_block_until = -math.inf

    def update(self, hands, now, stage, shape, body_scale=None, sensitivity=.62, body_center=.5):
        height, width = shape[:2]
        aspect = np.float32([1., height/width])
        stage_key = "active" if stage in ("ready", "cloaked", "drawing", "vanished") else stage
        if self.stage != stage_key:
            self.reset()
            self.stage = stage_key
        if self.last_at is not None and (now <= self.last_at or now-self.last_at > .45):
            self.tracks = []
            self.clap_open = None
        self.last_at = now
        valid = [np.asarray(hand, np.float32) for hand in hands]
        valid = [hand for hand in valid if hand.shape == (21, 2) and np.isfinite(hand).all()]
        if not valid:
            if now-self.last_seen > .32:
                self.tracks = []
            if self.clap_open is not None and now-self.clap_open[0] > .45:
                self.clap_open = None
            return None
        self.last_seen = now
        palms = [hand[[0, 5, 9, 13, 17]].mean(axis=0)*aspect for hand in valid]
        clap_event = None
        if stage == "ready":
            clap_event = self._clap(valid, palms, now)
        if stage not in ("ready", "cloaked", "drawing", "vanished"):
            return None
        if len(palms) == 2 and np.linalg.norm(palms[0]-palms[1]) < .14:
            self.flick_block_until = now+.75

        return self._trace(valid, palms, now, stage, aspect, body_scale, sensitivity, body_center) or clap_event

    def _clap(self, valid, palms, now):
        if len(palms) != 2:
            # At contact two hands often become ONE MediaPipe detection.
            # Require a recent separated pair and fresh convergence at its
            # midpoint; simply losing a hand where it was is not a clap.
            if len(palms) == 1 and self.clap_open is not None:
                previous_at, gap, previous_palms, _ = self.clap_open
                center = np.mean(previous_palms, axis=0)
                convergence = min(np.linalg.norm(palms[0]-p) for p in previous_palms)
                if (.04 <= now-previous_at <= .40 and
                        np.linalg.norm(palms[0]-center) < min(.105, max(.06, gap*.25)) and
                        convergence > gap*.27):
                    self.clap_open = None
                    return MagicGesture("clap")
            return None
        gap = float(np.linalg.norm(palms[0]-palms[1]))
        palm_size = max(float(np.linalg.norm(hand[5]-hand[17])) for hand in valid)
        contact = float(np.clip(palm_size*1.6, .055, .12))
        if self.clap_open is not None:
            previous_at, previous_gap, _, _ = self.clap_open
            if .025 <= now-previous_at <= .65 and gap < contact and previous_gap-gap > .07:
                self.clap_open = None
                return MagicGesture("clap")
            if now-previous_at > .65:
                self.clap_open = None
        if gap > max(.17, contact*1.8):
            self.clap_open = (now, gap, [p.copy() for p in palms], contact)
        return None

    def _trace(self, valid, palms, now, stage, aspect, body_scale, sensitivity, body_center):
        # MediaPipe may reorder the two hands. Match positions before appending
        # histories so a hand swap cannot manufacture a circle or a fast flick.
        old = self.tracks
        best = None
        if old:
            for assignment in itertools.permutations(range(max(len(old), len(valid))), len(valid)):
                score = sum(float(np.linalg.norm(palms[i]-old[j]["palm"])) if j < len(old) else .3
                            for i, j in enumerate(assignment))
                if best is None or score < best[0]:
                    best = score, assignment
        self.tracks = []
        circle_event = None
        swipe_event = None
        reused = set()
        for i, hand in enumerate(valid):
            j = best[1][i] if best is not None else len(old)
            if (j < len(old) and np.linalg.norm(palms[i]-old[j]["palm"]) < .35
                    and now-old[j]["finger"][-1][0] <= .60):
                track = old[j]
                reused.add(j)
            else:
                track = {"finger": deque(), "motion": deque(), "palm": palms[i]}
            track["palm"] = palms[i]
            track["finger"].append((now, hand[8]*aspect))
            track["motion"].append((now, palms[i]))
            for key, window in (("finger", 3.8), ("motion", .42)):
                while track[key] and now-track[key][0][0] > window:
                    track[key].popleft()
            self.tracks.append(track)
            if stage == "vanished":
                continue  # Keep ownership tracks current without firing gestures.
            # Try recent starts too, so lowering/raising a hand before drawing
            # does not contaminate an otherwise complete circular movement.
            history = list(track["finger"])
            for start in range(0, max(1, len(history)-4), 2):
                sample = history[start:]
                fitted = circle_fit(sample)
                if fitted is None:
                    continue
                center, radius, sweep, closure = fitted
                if sweep < 1.15:
                    continue
                self.drawing_until = now+.5
                progress = min(.99, sweep/math.tau)
                # Real webcam strokes often lose the last fifth behind the
                # face or in motion blur. Close that small remaining arc only
                # after a coherent, near-complete turn, never a half-circle.
                complete = (len(sample) >= 8 and now-sample[0][0] >= .50 and
                            sweep >= math.tau*.80 and closure < radius*1.20)
                event = MagicGesture("circle" if complete else "drawing", 1. if complete else progress,
                                     center=tuple(center/aspect), radius=radius)
                if circle_event is None or event.progress > circle_event.progress:
                    circle_event = event
            motion = list(track["motion"])
            # Judge the complete recent stroke. Searching every suffix could
            # turn the latter half of an inward clap (crossing the chest center)
            # into a spurious outward flick.
            for start in (0,):
                recent = motion[start:]
                if len(recent) < 3:
                    continue
                dt = recent[-1][0]-recent[0][0]
                pts = np.asarray([p[1] for p in recent])
                delta = pts[-1]-pts[0]
                strictness = max(1., sensitivity/.62)
                travel_threshold = (.16 if body_scale is None else float(np.clip(body_scale*.30, .075, .16)))*strictness
                speed_threshold = (.72 if body_scale is None else float(np.clip(body_scale*1.25, .42, .72)))*strictness
                if (not .065 <= dt <= .42 or abs(delta[0]) < travel_threshold
                        or abs(delta[0])/dt < speed_threshold or abs(delta[1]) > min(.10, abs(delta[0])*.55)):
                    continue
                distance = np.linalg.norm(delta)
                outward = abs(pts[-1, 0]-body_center)-abs(pts[0, 0]-body_center)
                if outward < travel_threshold*.75:
                    continue
                offsets = pts-pts[0]
                deviation = np.abs(offsets[:, 0]*delta[1]-offsets[:, 1]*delta[0])/max(distance, 1e-6)
                if deviation.max() < .023 and np.linalg.norm(np.diff(pts, axis=0), axis=1).sum() < distance*1.14:
                    swipe_event = MagicGesture("flick", direction=1 if delta[0] > 0 else -1)
        # The anchor hand may remain visible while the drawing hand is briefly
        # blurred/occluded. Retain that unmatched hand's history for recovery.
        retained = [track for j, track in enumerate(old) if j not in reused
                    and now-track["finger"][-1][0] <= .60]
        self.tracks.extend(retained[:max(0, 2-len(self.tracks))])
        # Once a circular trace is underway it owns this decision. Portal always
        # wins, including a horizontal section of a fast drawing motion.
        return circle_event or (swipe_event if stage == "cloaked" and
                               now > max(self.drawing_until, self.flick_block_until) else None)


class MysticGestureRecognizer:
    def __init__(self, primary, alternate, pose_tracker=None):
        self.primary, self.alternate = primary, alternate
        self.pose_tracker = pose_tracker
        self.body_pose = None
        self.motion = MysticMotion()
        self.last_hand_count = 0
        self.last_detected_count = 0
        self.last_hint = "Đưa hai bàn tay rõ trong hình rồi đập tay để gọi áo choàng."
        self.next_retry_ms = 0
        self.last_retry_ms = -math.inf
        self.face_occluded = False
        self.face_boxes = ()
        self.face_boxes_at = self.face_contact_at = -math.inf
        self.owned_hands = []
        self.owned_hands_ms = -1

    def reset(self):
        self.motion.reset()
        self.body_pose = None
        self.last_hand_count = self.last_detected_count = 0
        self.next_retry_ms = 0
        self.last_retry_ms = -math.inf
        self.face_occluded = False
        self.face_boxes = ()
        self.face_boxes_at = self.face_contact_at = -math.inf
        self.owned_hands = []
        self.owned_hands_ms = -1
        if self.pose_tracker is not None:
            self.pose_tracker.reset()

    def recognize_mystic(self, image, timestamp_ms, rect, frame_shape, stage, owner=None, others=(), sensitivity=.62, face_boxes=()):
        if self.pose_tracker is not None:
            self.body_pose = self.pose_tracker.update(image, timestamp_ms, rect, frame_shape,
                                                     owner.mask if owner is not None else None)
        result = self.primary.detect_for_video(image, timestamp_ms)
        # A fresh IMAGE retry can recover a hand VIDEO tracking dropped after
        # blur/contact. Keep a strict budget; no extra inference when tracking works.
        retry_interval = 65 if stage == 'ready' and len(result.hand_landmarks) == 1 else 220
        if (len(result.hand_landmarks) < (2 if stage == "ready" else 1)
                and timestamp_ms-self.last_retry_ms >= retry_interval):
            retry = self.alternate.detect(image)
            self.last_retry_ms = timestamp_ms
            self.next_retry_ms = timestamp_ms+220
            if len(retry.hand_landmarks) > len(result.hand_landmarks):
                result = retry
        if owner is None and getattr(self, "ownership_required", False):
            result = filter_owned_result(image, result)
        x1, y1, x2, y2 = rect
        height, width = frame_shape[:2]
        hands = [np.float32([((x1+p.x*(x2-x1))/width, (y1+p.y*(y2-y1))/height) for p in hand])
                 for hand in result.hand_landmarks]
        self.last_detected_count = len(hands)
        if owner is not None:
            hands = self._owned_hands(hands, owner.mask, others, frame_shape, now=timestamp_ms/1000.)
        self.last_hand_count = len(hands)
        self.owned_hands, self.owned_hands_ms = hands, timestamp_ms
        now = timestamp_ms/1000.
        if face_boxes:
            self.face_boxes, self.face_boxes_at = tuple(face_boxes), now
        if now-self.face_boxes_at <= .8:
            for hand in hands:
                points = hand*np.float32([width, height])
                hx1, hy1 = points.min(axis=0)
                hx2, hy2 = points.max(axis=0)
                for fx1, fy1, fx2, fy2 in self.face_boxes:
                    area = max(0., min(hx2, fx2)-max(hx1, fx1))*max(0., min(hy2, fy2)-max(hy1, fy1))
                    if area/max(1., (fx2-fx1)*(fy2-fy1)) > .12:
                        self.face_contact_at = now
        self.face_occluded = now-self.face_contact_at <= .25
        event = self.motion.update(hands, timestamp_ms/1000., stage, frame_shape,
                                   self.body_pose.span/width if self.body_pose is not None else None, sensitivity,
                                   (self.body_pose.left[0]+self.body_pose.right[0])*.5/width
                                   if self.body_pose is not None else .5)
        if not hands:
            self.last_hint = "Chưa thấy rõ bàn tay của bạn. Đưa tay ngang ngực, giữ tay trong hình và tăng ánh sáng phía trước."
        elif stage == "ready":
            self.last_hint = ("Vẽ vòng tròn để mở portal, hoặc tách hai tay rồi đập để gọi áo choàng."
                              if len(hands) == 2 else "Đã thấy một tay. Vẽ vòng tròn để mở portal; thêm tay còn lại để gọi áo.")
        elif event and event.kind == "drawing":
            self.last_hint = f"Đang nhận nét vẽ {round(event.progress*100)}%. Tiếp tục đủ một vòng."
        else:
            self.last_hint = "Đã thấy tay. Vẽ vòng ngang vai hoặc hất tay rõ sang trái/phải."
        return event

    def _owned_hands(self, hands, mask, others, shape, now=None):
        height, width = shape[:2]
        dilation = max(9, round(min(height, width)*.045)) | 1
        supported = cv2.dilate((mask > .2).astype(np.uint8), np.ones((dilation, dilation), np.uint8))
        blocked = np.zeros_like(supported)
        for other in others:
            blocked |= cv2.dilate((other.mask > .12).astype(np.uint8), np.ones((17, 17), np.uint8))
        accepted = []
        for hand in hands:
            pixels = hand*np.float32([width, height])
            core = np.rint(pixels[[0, 5, 9, 13, 17]]).astype(int)
            inside = (core[:, 0] >= 0)&(core[:, 0] < width)&(core[:, 1] >= 0)&(core[:, 1] < height)
            core = core[inside]
            if not len(core) or np.any(blocked[core[:, 1], core[:, 0]]):
                continue
            matte_support = np.count_nonzero(supported[core[:, 1], core[:, 0]]) >= 2
            wrist_support = False
            if isinstance(self.body_pose, BodyPose):
                wrist_support = any(np.linalg.norm(pixels[0]-wrist) < max(32., self.body_pose.span*.23)
                                    for wrist in self.body_pose.wrists)
            continuity = False
            if now is not None:
                palm = pixels[[0, 5, 9, 13, 17]].mean(axis=0)
                for track in self.motion.tracks:
                    age = now-track["finger"][-1][0]
                    if not 0 < age <= .32:
                        continue
                    predicted = track["palm"]*width  # Motion uses isotropic camera coordinates.
                    tolerance = width*min(.23, .055+age*.8)
                    if np.linalg.norm(palm-predicted) < tolerance:
                        continuity = True
                        break
            # Short-lived ownership follows an already accepted moving hand,
            # rather than requiring the delayed torso matte to catch every frame.
            # A detected bystander's pixels above remain an unconditional veto.
            if matte_support or wrist_support or continuity:
                accepted.append(hand)
        return accepted

    def close(self):
        try:
            self.primary.close()
        finally:
            try:
                self.alternate.close()
            finally:
                if self.pose_tracker is not None:
                    self.pose_tracker.close()
