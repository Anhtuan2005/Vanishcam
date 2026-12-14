"""Feed existing gesture recognizers only pixels belonging to the selected person."""
import cv2
import mediapipe as mp
import numpy as np
from types import SimpleNamespace


def target_image(frame, target, others, with_rect=False):
    x1, y1, x2, y2 = target.box
    padding = max(12, round((x2 - x1) * .12))
    x1, x2 = max(0, x1 - padding), min(frame.shape[1], x2 + padding)
    y1, y2 = max(0, y1 - padding), min(frame.shape[0], y2 + padding)
    owned = cv2.dilate((target.mask > .25).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    for other in others:
        owned[other.mask > .15] = False
    isolated = np.full_like(frame[y1:y2, x1:x2], 114)
    inside = owned[y1:y2, x1:x2]
    isolated[inside] = frame[y1:y2, x1:x2][inside]
    rgb = cv2.cvtColor(isolated, cv2.COLOR_BGR2RGB)
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
    return (image, (x1, y1, x2, y2)) if with_rect else image


def target_context_image(frame, target, others):
    """Keep hand/arm context; suppress known bystanders rather than the room.

    Fast hands are often missing from the delayed person mask. Ownership is
    checked against wrist/arm support by the caller after landmark detection.
    """
    # VIDEO hand/pose tracking needs a stable camera coordinate system. A crop
    # that grows with raised arms can jump/zoom between successive frames and
    # break native tracking. Known other people are still suppressed below.
    x1, y1, x2, y2 = 0, 0, frame.shape[1], frame.shape[0]
    isolated = frame[y1:y2, x1:x2].copy()
    for other in others:
        # A small safety margin prevents another person's fingers being used
        # just outside their soft mask boundary.
        blocked = cv2.dilate((other.mask > .12).astype(np.uint8), np.ones((17, 17), np.uint8))
        isolated[blocked[y1:y2, x1:x2] > 0] = 114
    rgb = cv2.cvtColor(isolated, cv2.COLOR_BGR2RGB)
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)), (x1, y1, x2, y2)


def reset_recognizer(recognizer):
    if callable(getattr(type(recognizer), "reset", None)):
        recognizer.reset()
    # Invalidate all cross-frame positives and cached coordinates on target/scene changes.
    for name, value in (("last_forehead", None), ("last_face_scale", 0),
                        ("last_face_at", -float("inf")), ("preferred_crop", None),
                        ("last_pose_at", -float("inf")), ("last_near_forehead", None), ("face_occluded", False),
                        ("preferred_rotation", None), ("preferred_view", None),
                        ("next_retry_ms", 0), ("retry_cursor", 0)):
        if hasattr(recognizer, name):
            setattr(recognizer, name, value)


def supported_landmarks(image, landmarks, indices=(0, 5, 9, 13, 17, 8, 12)):
    """Reject estimated hands in the neutralized area of the target-only input.

    Conservative false negatives (for example perfectly flat gray gloves) are preferable
    to authorizing a bystander's hand or a stale VIDEO-track hallucination.
    """
    rgb = image.numpy_view()
    h, w = rgb.shape[:2]
    supported = 0
    for index in indices:
        if index >= len(landmarks):
            return False
        point = landmarks[index]
        if not np.isfinite((point.x, point.y)).all() or not (0 <= point.x < 1 and 0 <= point.y < 1):
            continue
        x, y = int(point.x * w), int(point.y * h)
        patch = rgb[max(0, y - 1):min(h, y + 2), max(0, x - 1):min(w, x + 2)]
        if np.any(np.abs(patch.astype(np.int16) - 114) > 2):
            supported += 1
    return supported >= max(2, int(np.ceil(len(indices) * .6)))


def filter_owned_result(image, result):
    hands = result.hand_landmarks
    valid = [i for i, hand in enumerate(hands) if supported_landmarks(image, hand)]
    return SimpleNamespace(hand_landmarks=[hands[i] for i in valid],
        hand_world_landmarks=[result.hand_world_landmarks[i] for i in valid if i < len(getattr(result, "hand_world_landmarks", ()))],
        gestures=[result.gestures[i] for i in valid if i < len(getattr(result, "gestures", ()))])
