"""Local face verification for one session owner. No names, training or disk cache."""
from dataclasses import dataclass
import time
import cv2
import numpy as np

OWNER_OCCLUSION_GRACE = 3.0

try:
    from .identity_assets import DIRECTORY, verify_models
    from .person_instances import PersonInstance
    from .target_tracker import box_iou
except ImportError:
    from identity_assets import DIRECTORY, verify_models
    from person_instances import PersonInstance
    from target_tracker import box_iou


def normalized(vector):
    vector = np.asarray(vector, np.float32).reshape(-1)
    return vector / max(1e-8, float(np.linalg.norm(vector)))


@dataclass(eq=False)
class FaceSample:
    key: int
    box: tuple
    record: np.ndarray | None = None
    feature: np.ndarray | None = None


class IdentityMemory:
    """Only this small RAM object survives worker/mode restarts in the same app."""
    def __init__(self):
        self.owner = None

    def clear(self):
        if self.owner is not None:
            self.owner.fill(0)
        self.owner = None


class FaceEncoder:
    def __init__(self):
        verify_models()
        self.detector = cv2.FaceDetectorYN.create(str(DIRECTORY/"face_detection_yunet_2023mar.onnx"), "", (320, 180), .9, .3, 5000)
        self.recognizer = cv2.FaceRecognizerSF.create(str(DIRECTORY/"face_recognition_sface_2021dec.onnx"), "")
        self.feature_cache = None
        self.single_face = False

    def detect(self, frame):
        scale = 320/frame.shape[1]
        size = (320, max(32, round(frame.shape[0]*scale)))
        self.detector.setInputSize(size)
        _, faces = self.detector.detect(cv2.resize(frame, size))
        result = []
        for key, row in enumerate(faces if faces is not None else ()):
            row = row.copy()
            row[:14] /= scale
            x, y, w, h = row[:4]
            if min(w, h) >= 48:
                result.append(FaceSample(key, (x, y, x+w, y+h), row))
        self.single_face = len(result) == 1
        if not self.single_face:
            self.feature_cache = None
        return result

    def feature(self, frame, face):
        if face.feature is None:
            crop = self.recognizer.alignCrop(frame, face.record)
            signature = cv2.resize(crop, (16,16), interpolation=cv2.INTER_AREA)
            stamp = time.perf_counter()
            cached = self.feature_cache
            if self.single_face and cached is not None:
                previous_at, previous_box, previous_image, vector = cached
                difference = cv2.absdiff(signature, previous_image)
                if (stamp-previous_at <= .16 and box_iou(face.box,previous_box) >= .80
                        and float(difference.mean()) <= 3. and int(difference.max()) <= 18):
                    face.feature = vector.copy()
            if face.feature is None:
                face.feature = normalized(self.recognizer.feature(crop))
                if self.single_face:
                    self.feature_cache = (stamp, face.box, signature, face.feature.copy())
        return face.feature

    def close(self):
        self.detector = self.recognizer = None
        self.feature_cache = None


def face_members(people, faces):
    members = {}
    for person in people:
        h, w = person.mask.shape
        indices = []
        for face in faces:
            x1, y1, x2, y2 = face.box
            x, y = round((x1+x2)/2), round((y1+y2)/2)
            if not (0 <= x < w and 0 <= y < h):
                continue
            rx, ry = max(2, round((x2-x1)*.10)), max(2, round((y2-y1)*.10))
            core = person.mask[max(0, y-ry):min(h, y+ry+1), max(0, x-rx):min(w, x+rx+1)]
            face_support = person.mask[y, x] > .5 or (core.size and float(np.median(core)) > .35)
            if (face_support and y < person.box[1] + .65*(person.box[3]-person.box[1])):
                indices.append(face)
        members[id(person)] = indices
    return members


def deduplicate_people(people, faces):
    """Collapse duplicate masks sharing the same single observed face, never two faces."""
    result = []
    associations = face_members(people, faces)
    for person in sorted(people, key=lambda item: -item.score):
        keys = {face.key for face in associations[id(person)]}
        merged = False
        for index, kept in enumerate(result):
            kept_keys = {face.key for face in face_members([kept], faces)[id(kept)]}
            if len(keys) != 1 or keys != kept_keys:
                continue
            a, b = person.mask[::4, ::4] > .5, kept.mask[::4, ::4] > .5
            overlap = np.count_nonzero(a & b)/max(1, min(a.sum(), b.sum()))
            if overlap > .65:
                box = (min(person.box[0], kept.box[0]), min(person.box[1], kept.box[1]),
                       max(person.box[2], kept.box[2]), max(person.box[3], kept.box[3]))
                result[index] = PersonInstance(np.maximum(person.mask, kept.mask), box, max(person.score, kept.score))
                merged = True
                break
        if not merged:
            result.append(person)
    if len(faces) == 1:
        # Raised hands near the lens can be detected again as a whole "person".
        # Drop only face-less parts almost wholly inside the same face-owned
        # body; do not expand that body's mask or merge distinct faces/bodies.
        associated = face_members(result, faces)
        parents = [p for p in result if len(associated[id(p)]) == 1]
        kept = []
        for candidate in result:
            if associated[id(candidate)]:
                kept.append(candidate)
                continue
            child = candidate.mask > .5
            child_area = int(child.sum())
            contained_part = False
            for parent in parents:
                body = parent.mask > .5
                body_area = int(body.sum())
                if (0 < child_area < body_area*.40 and
                        np.count_nonzero(child & body)/child_area >= .80):
                    contained_part = True
                    break
            if not contained_part:
                kept.append(candidate)
        result = kept
    return result


class SessionIdentity:
    def __init__(self, encoder, memory=None):
        self.encoder = encoder
        self.memory = memory or IdentityMemory()
        self.faces = []
        self.members = {}
        self.unsafe_faces = False
        self.next_probe = -float("inf")
        self.reason = "Đang lấy mốc khuôn mặt trong phiên này."
        self.state = "ENROLLING" if self.memory.owner is None else "WAITING_OWNER"
        self.last_verified = -float("inf")
        self.pause()

    def pause(self):
        self.samples = []
        self.candidate_box = None
        self.candidate_at = None
        self.hits = 0
        self.next_probe = -float("inf")

    def filter_instances(self, frame, people):
        self.faces = self.encoder.detect(frame)
        people = deduplicate_people(people, self.faces)
        self.members = face_members(people, self.faces)
        assigned = {face.key for faces in self.members.values() for face in faces}
        self.unsafe_faces = (any(len(faces) > 1 for faces in self.members.values())
                             or any(face.key not in assigned for face in self.faces))
        return people

    def _steady(self, person, now):
        if self.candidate_box is None or box_iou(self.candidate_box, person.box) < .3:
            self.candidate_at, self.hits = now, 0
            self.samples.clear()
        self.candidate_box = person.box
        self.hits += 1
        return self.hits >= 3 and now-self.candidate_at >= .35

    def observation_target(self, frame, people):
        """Fresh face confirmation for observing gestures while body lock settles.

        This does not authorize hiding, change selection, or replace the owner.
        """
        if self.memory.owner is None or self.unsafe_faces:
            return None
        matches = self._owner_matches(frame, people)
        if matches and (len(matches) == 1 or matches[0][0]-matches[1][0] >= .12):
            return matches[0][1]
        return None

    def _owner_matches(self, frame, people):
        matches = []
        for face in self.faces:
            vector = normalized(self.encoder.feature(frame, face))
            score = float(self.memory.owner @ vector)
            if score >= .55:
                owners = [p for p in people if face in self.members.get(id(p), ())]
                if len(owners) == 1:
                    matches.append((score, owners[0]))
        return sorted(matches, key=lambda item: -item[0])

    def tracking_separated(self, person, people):
        """Bound total contested owner area, with every other mask protected.

        This does not discard or absorb another instance. The compositor still
        excludes every other mask, even a tiny, partially overlapping detection.
        A face-backed owner and substantial separation are mandatory.
        """
        faces = self.members.get(id(person), ())
        if self.unsafe_faces or len(faces) != 1:
            return False
        if sum(faces[0] in self.members.get(id(p), ()) for p in people) != 1:
            return False
        body = person.mask[::4, ::4] > .5
        contested = np.zeros_like(body)
        for other in people:
            if other is not person:
                contested |= other.mask[::4, ::4] > .5
        # A distant body may overlap 60% of its own small silhouette while
        # covering only 3% of the owner. It must protect those pixels, not
        # invalidate the remaining 97% or restart a verified face identity.
        return np.count_nonzero(body & contested) <= .12*max(1, np.count_nonzero(body))

    def _enrollment_candidate(self, frame, people):
        """Enroll a lone person or a clearly dominant, separate foreground user.

        A visible face alone is insufficient: a similarly sized, back-turned
        bystander must not turn an unlabelled group into an arbitrary selection.
        This policy applies only before a session owner has been established.
        """
        candidates = []
        for person in people:
            faces = self.members.get(id(person), ())
            if len(faces) != 1:
                continue
            face = faces[0]
            if sum(face in self.members.get(id(p), ()) for p in people) == 1:
                candidates.append((person, face))
        if not candidates:
            return None
        if len(people) == 1:
            return candidates[0]

        def face_area(face):
            x1, y1, x2, y2 = face.box
            return max(0, x2-x1)*max(0, y2-y1)

        person, face = max(candidates, key=lambda item: face_area(item[1]))
        area = face_area(face)
        if person.score < .55 or area < frame.shape[0]*frame.shape[1]*.02:
            return None
        if any(other is not face and area < 2.25*face_area(other) for other in self.faces):
            return None
        body_area = np.count_nonzero(person.mask[::4, ::4] > .5)
        for other in people:
            if other is person:
                continue
            if body_area < 2*np.count_nonzero(other.mask[::4, ::4] > .5):
                return None
        return (person, face) if self.tracking_separated(person, people) else None

    def resolve(self, frame, people, now, current=None, *, owned_hand_occlusion=False):
        if self.unsafe_faces:
            self.state, self.reason = "VERIFYING", "AI đang chờ tách rõ vùng người để tự xác minh."
            self.pause()
            return None
        if now < self.next_probe:
            return current
        self.next_probe = now + (.25 if current is not None else .18)
        if self.memory.owner is None:
            candidate = self._enrollment_candidate(frame, people)
            if candidate is None:
                self.pause()
                self.next_probe = now+.18
                self.state = "ENROLLING"
                self.reason = "Đưa mặt gần camera hơn để AI phân biệt bạn với người phía sau. Giữ rõ mặt khoảng nửa giây."
                return None
            person, face = candidate
            vector = normalized(self.encoder.feature(frame, face))
            if self.samples and float(self.samples[0] @ vector) < .65:
                self.pause()
            steady = self._steady(person, now)
            self.samples.append(vector.copy())
            if steady and len(self.samples) >= 3:
                self.memory.owner = normalized(np.mean(self.samples, axis=0))
                self.samples.clear()
                self.state, self.reason = "VERIFIED", "Đã xác minh người đang dùng. Tự nhận lại khi bạn trở về."
                self.last_verified = now
                return person
            self.reason = "Nhìn rõ camera một chút để AI tự xác nhận người đang dùng."
            return None
        # Check all current faces against the fixed owner reference. It is never
        # replaced by the next lone person, and never updated from uncertain matches.
        matches = self._owner_matches(frame, people)
        unique = matches and (len(matches) == 1 or matches[0][0]-matches[1][0] >= .12)
        if current is not None:
            current_faces = self.members.get(id(current), ())
            if not current_faces:
                # A turn/hand hiding the face does not break continuous body
                # tracking. Once body tracking is lost, a face match is mandatory.
                return current
            if unique and matches[0][1] is current:
                self.state, self.reason = "VERIFIED", "Đang theo dõi đúng người đã xác minh."
                self.last_verified = now
                self.candidate_box, self.candidate_at, self.hits = None, None, 0
                return current
            if owned_hand_occlusion and now-self.last_verified <= OWNER_OCCLUSION_GRACE:
                # A clap covers the owner's face. A previously accepted owner
                # hand plus continuous body tracking allows a bounded grace;
                # ambiguous faces/instances still fail above and never switch owner.
                self.state, self.reason = "VERIFIED", "Đang theo dõi bạn khi bàn tay che mặt."
                return current
        if unique:
            person = matches[0][1]
            if self._steady(person, now):
                self.state, self.reason = "VERIFIED", "Đã tự nhận lại đúng người trong phiên này."
                self.last_verified = now
                return person
            self.state, self.reason = "VERIFYING", "AI đang xác minh lại người cũ. Không cần nhấp chọn."
        else:
            self.candidate_box, self.candidate_at, self.hits = None, None, 0
            self.state, self.reason = "WAITING_OWNER", "AI đang chờ đúng người trở lại rõ mặt; người khác vẫn hiển thị."
        return None

    def close(self):
        self.samples.clear()
        self.faces.clear()
        self.members.clear()
        self.encoder.close()
