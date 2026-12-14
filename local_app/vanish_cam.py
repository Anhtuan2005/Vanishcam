"""Local webcam with a disappearance effect triggered by a V sign."""

from __future__ import annotations

# A minimal camera child must dispatch before loading MediaPipe/Qt/models.
import sys
if __name__ == "__main__" and len(sys.argv) == 4 and sys.argv[1] == "--capture-host":
    from camera_host import run_host
    if sys.argv[2] not in ("hd", "native", "probe") or not 0 <= int(sys.argv[3]) <= 99:
        raise SystemExit(2)
    run_host(sys.argv[2], int(sys.argv[3]))
    raise SystemExit(0)

import argparse
import os
import platform
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from contextlib import ExitStack
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

try:
    from .naruto_effect import (
        EFFECT_SECONDS, joined_hands_from_landmarks, landed_log_anchor,
        load_log, overlay_log, render_substitution, substitution_anchor,
    )
    from .vanish_sound import SOUND_PATH, TELEPORT_SOUND_PATH, SPIDER_SOUND_PATH, MYSTIC_PORTAL_SOUND_PATH, MYSTIC_CLOAK_SOUND_PATH, MYSTIC_PULL_SOUND_PATH, VanishSound, MysticSounds
    from .spider_effect import SpiderWeb, EFFECT_SECONDS as SPIDER_SECONDS, POSE_HOLD_SECONDS
    from .spider_gesture import SpiderGestureRecognizer
    from .mystic_gesture import MysticGestureRecognizer
    from .mystic_sequence import DoctorStrange, MODEL_ASSET, OUTER_ASSET
    from .cloak_mesh import MESH_ASSET
    from .body_pose import BodyPoseTracker
    from .pose_assets import POSE_MODEL
    from .mystic_effect import MysticCloak, VoidPortal, CLOAK_SECONDS, VOID_SECONDS
except ImportError:
    from naruto_effect import (
        EFFECT_SECONDS, joined_hands_from_landmarks, landed_log_anchor,
        load_log, overlay_log, render_substitution, substitution_anchor,
    )
    from vanish_sound import SOUND_PATH, TELEPORT_SOUND_PATH, SPIDER_SOUND_PATH, MYSTIC_PORTAL_SOUND_PATH, MYSTIC_CLOAK_SOUND_PATH, MYSTIC_PULL_SOUND_PATH, VanishSound, MysticSounds
    from spider_effect import SpiderWeb, EFFECT_SECONDS as SPIDER_SECONDS, POSE_HOLD_SECONDS
    from spider_gesture import SpiderGestureRecognizer
    from mystic_gesture import MysticGestureRecognizer
    from mystic_sequence import DoctorStrange, MODEL_ASSET, OUTER_ASSET
    from cloak_mesh import MESH_ASSET
    from body_pose import BodyPoseTracker
    from pose_assets import POSE_MODEL
    from mystic_effect import MysticCloak, VoidPortal, CLOAK_SECONDS, VOID_SECONDS


APP_DIR = Path(__file__).resolve().parent
MODEL_DIR = APP_DIR / "models"
WINDOW_NAME = "Webcam - Preview"

SEGMENTER_MODEL = MODEL_DIR / "selfie_segmenter_landscape.tflite"
GESTURE_MODEL = MODEL_DIR / "gesture_recognizer.task"
HAND_MODEL = APP_DIR / "hand_landmarker.task"
FACE_MODEL = APP_DIR / "face_landmarker.task"

MODEL_URLS = {
    SEGMENTER_MODEL: (
        "https://storage.googleapis.com/mediapipe-models/image_segmenter/"
        "selfie_segmenter_landscape/float16/latest/"
        "selfie_segmenter_landscape.tflite"
    ),
    GESTURE_MODEL: (
        "https://storage.googleapis.com/mediapipe-models/gesture_recognizer/"
        "gesture_recognizer/float16/1/gesture_recognizer.task"
    ),
}

CALIBRATION_SECONDS = 1.2
BACKGROUND_SAMPLE_SECONDS = 0.9
BACKGROUND_SAMPLE_INTERVAL_SECONDS = 0.09
VANISH_SECONDS = 3.6
GESTURE_INTERVAL_SECONDS = 0.14
TELEPORT_HOLD_SECONDS = 1.0
TELEPORT_EFFECT_SECONDS = .25
NORMAL_VANISH_GESTURES = frozenset(("Thumb_Up", "Open_Palm", "Victory"))


@dataclass
class AppState:
    phase: str = "calibrating"
    calibration_started: float = 0.0
    vanish_started: float | None = None
    last_gesture_check: float = 0.0
    fullscreen: bool = False
    teleport_pose_started: float | None = None
    teleport_pose_latched: bool = False


def positive_fps(value: str) -> float:
    fps = float(value)
    if not np.isfinite(fps) or not 1 <= fps <= 120:
        raise argparse.ArgumentTypeError("FPS must be between 1 and 120.")
    return fps


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Choose a procedural disappearance effect for your webcam."
    )
    parser.add_argument("--camera", type=int, default=0, help="Webcam index")
    parser.add_argument("--width", type=int, default=960, help="Video width")
    parser.add_argument("--height", type=int, default=540, help="Video height")
    parser.add_argument(
        "--fullscreen", action="store_true", help="Start in fullscreen mode"
    )
    parser.add_argument(
        "--no-mirror", action="store_true", help="Do not mirror the webcam"
    )
    parser.add_argument("--fps", type=positive_fps, default=30.0, help="Maximum virtual-camera output FPS (default: 30)")
    parser.add_argument(
        "--virtual-camera", action=argparse.BooleanOptionalAction, default=None,
        help="Require a virtual camera; it is enabled automatically when available. --no-virtual-camera disables it.",
    )
    parser.add_argument(
        "--virtual-backend", choices=("obs", "unitycapture", "v4l2loopback"),
        help="Virtual-camera driver to use",
    )
    parser.add_argument("--virtual-device", help="Name of the virtual device to use")
    parser.add_argument(
        "--mode", choices=("normal", "naruto", "teleport", "spider", "mystic", "cloak", "void"),
        help="Skip the start menu and launch the selected mode directly",
    )
    parser.add_argument(
        "--gesture-debug", action="store_true",
        help="Print recognition status in the terminal without overlaying video text",
    )
    parser.add_argument("--self-test", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--ui-self-test", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--legacy-preview", action="store_false", dest="desktop", default=True,
                        help="Use the original OpenCV preview instead of the desktop controls")
    parser.add_argument("--diagnostics", action="store_true", help="Print timing summaries without recording video")
    return parser.parse_args()


def choose_mode() -> str | None:
    """Simple keyboard/mouse menu shown before the clean camera feed."""
    title = "Choose effect"
    selected = [None]
    window = np.zeros((630, 700, 3), dtype=np.uint8)
    window[:] = (26, 29, 34)
    cv2.putText(window, "CHOOSE YOUR VANISH", (68, 88),
                cv2.FONT_HERSHEY_SIMPLEX, 0.85, (236, 239, 242), 2, cv2.LINE_AA)
    buttons = (
        ("normal", "1  NORMAL VANISH", "Thumbs up or open palm  /  dissolve", 118),
        ("naruto", "2  NARUTO VANISH", "Hands together  /  log and smoke", 216),
        ("teleport", "3  TELEPORT VANISH", "Two fingers to forehead  /  flash teleport", 314),
        ("spider", "4  SPIDER WEB VANISH", "Web-shoot hand pose  /  silk covers the camera", 412),
        ("mystic", "5  DOCTOR STRANGE", "Clap / draw a circle or flick left-right", 510),
    )
    for mode, heading, detail, top in buttons:
        cv2.rectangle(window, (65, top), (635, top + 94), (48, 54, 62), -1, cv2.LINE_AA)
        cv2.rectangle(window, (65, top), (635, top + 94), (111, 142, 153), 2, cv2.LINE_AA)
        cv2.putText(window, heading, (90, top + 38),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.77, (240, 245, 247), 2, cv2.LINE_AA)
        cv2.putText(window, detail, (90, top + 68),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.53, (179, 195, 201), 1, cv2.LINE_AA)

    def on_mouse(event, x, y, flags, userdata):
        if event == cv2.EVENT_LBUTTONUP and 65 <= x <= 635:
            for mode, _, _, top in buttons:
                if top <= y <= top + 94:
                    selected[0] = mode

    cv2.namedWindow(title, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(title, on_mouse)
    try:
        while selected[0] is None:
            cv2.imshow(title, window)
            key = cv2.waitKey(30) & 0xFF
            if key == ord("1"):
                selected[0] = "normal"
            elif key == ord("2"):
                selected[0] = "naruto"
            elif key == ord("3"):
                selected[0] = "teleport"
            elif key == ord("4"):
                selected[0] = "spider"
            elif key == ord("5"):
                selected[0] = "mystic"
            elif key in (ord("q"), 27):
                return None
            if cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1:
                return None
        return selected[0]
    finally:
        cv2.destroyWindow(title)


def open_virtual_camera(args: argparse.Namespace, width: int, height: int):
    if args.virtual_camera is False:
        return None
    try:
        import pyvirtualcam

        camera = pyvirtualcam.Camera(
            width=width, height=height, fps=args.fps,
            fmt=pyvirtualcam.PixelFormat.BGR,
            backend=args.virtual_backend, device=args.virtual_device,
        )
    except (ImportError, RuntimeError, OSError, ValueError) as error:
        message = (
            "Virtual camera unavailable. Install OBS Studio (with the OBS Virtual "
            "Camera driver) or Unity Capture. If you use OBS Virtual Camera, stop "
            "'Start Virtual Camera' in OBS. Run AVVIA_LOCALE.bat to install "
            f"pyvirtualcam. Details: {error}"
        )
        if args.virtual_camera is True or args.virtual_backend or args.virtual_device:
            raise RuntimeError(message) from error
        print(f"[Webcam] {message}\n[Webcam] Continuing with the local preview.")
        return None
    print(f"[Webcam] Virtual output active: {camera.device} ({width}x{height}, {args.fps:g} FPS max)")
    return camera


def send_virtual_frame(camera, frame: np.ndarray) -> None:
    if frame.shape[:2] != (camera.height, camera.width):
        frame = cv2.resize(frame, (camera.width, camera.height), interpolation=cv2.INTER_LINEAR)
    camera.send(np.ascontiguousarray(frame))


def download_models(mode: str = "normal") -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for destination, url in MODEL_URLS.items():
        if mode in ("naruto", "spider") and destination == GESTURE_MODEL:
            continue
        if destination.exists() and destination.stat().st_size > 100_000:
            continue

        temporary = destination.with_suffix(destination.suffix + ".part")
        print(f"[Vanish Lab] Downloading {destination.name}...")
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": "Vanish-Lab/1.0"}
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                total = int(response.headers.get("Content-Length", 0))
                received = 0
                with temporary.open("wb") as output:
                    while chunk := response.read(1024 * 256):
                        output.write(chunk)
                        received += len(chunk)
                        if total:
                            percent = int(received * 100 / total)
                            print(f"\r  {percent:3d}%", end="", flush=True)
            print()
            os.replace(temporary, destination)
        except (OSError, urllib.error.URLError) as error:
            temporary.unlink(missing_ok=True)
            raise RuntimeError(
                "Unable to download the MediaPipe models. "
                "Check your internet connection and try again."
            ) from error


def read_camera_frame(capture, attempts: int = 12) -> tuple[bool, np.ndarray | None]:
    """Wait briefly for a usable camera frame instead of failing on one dropped read."""
    for attempt in range(attempts):
        ok, frame = capture.read()
        if ok and frame is not None and frame.size:
            return True, frame
        if attempt + 1 < attempts:
            time.sleep(0.04)
    return False, None


def open_camera(index: int, width: int, height: int) -> tuple[cv2.VideoCapture, np.ndarray]:
    """Open a readable native stream; desktop output size is fitted after capture.

    Several Windows UVC drivers block inside DirectShow open or property setters
    for non-native combinations such as 960x540. Never require a mode/FPS change
    to obtain the first frame. Keep the size arguments for existing integrations.
    """
    if platform.system() == "Windows":
        backends = (
            ("Media Foundation", cv2.CAP_MSMF),
            ("Automatic", cv2.CAP_ANY),
            ("DirectShow", cv2.CAP_DSHOW),
        )
    else:
        backends = (("Automatic", cv2.CAP_ANY),)

    attempts = []
    for backend_name, backend in backends:
        print(f"[Webcam] Opening camera {index} with {backend_name} (native format)...", flush=True)
        capture = cv2.VideoCapture(index, backend)
        if not capture.isOpened():
            attempts.append(f"{backend_name}: unavailable")
            capture.release()
            continue

        ok, frame = read_camera_frame(capture)
        if ok:
            print(f"[Webcam] Active camera backend: {backend_name}")
            return capture, frame

        attempts.append(f"{backend_name}: opened but returned no frames")
        capture.release()

    details = "; ".join(attempts)
    raise RuntimeError(
        f"Webcam {index} cannot provide video frames. Close other apps using the "
        f"camera, then try again. Attempts: {details}"
    )


def create_tasks(mode: str = "normal") -> tuple[vision.ImageSegmenter, MultiViewGestureRecognizer | MultiViewHandLandmarker | TeleportGestureRecognizer | SpiderGestureRecognizer]:
    segmenter_options = vision.ImageSegmenterOptions(
        base_options=python.BaseOptions(model_asset_path=str(SEGMENTER_MODEL)),
        running_mode=vision.RunningMode.VIDEO,
        output_confidence_masks=True,
        output_category_mask=False,
    )
    if mode == "teleport":
        if not HAND_MODEL.is_file():
            raise RuntimeError(f"Hand model not found: {HAND_MODEL}")
        if not FACE_MODEL.is_file():
            raise RuntimeError(f"Face model not found: {FACE_MODEL}")
        segmenter = vision.ImageSegmenter.create_from_options(segmenter_options)
        face_options = vision.FaceLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(FACE_MODEL)),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.4,
            min_face_presence_confidence=0.4,
            min_tracking_confidence=0.4,
        )
        hand_options = vision.HandLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(HAND_MODEL)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.35,
            min_hand_presence_confidence=0.35,
            min_tracking_confidence=0.45,
        )
        try:
            face_landmarker = vision.FaceLandmarker.create_from_options(face_options)
            try:
                hand_landmarker = vision.HandLandmarker.create_from_options(hand_options)
            except Exception:
                face_landmarker.close()
                raise
        except Exception:
            segmenter.close()
            raise
        return segmenter, TeleportGestureRecognizer(face_landmarker, hand_landmarker)

    if mode in ("naruto", "spider", "mystic"):
        if not HAND_MODEL.is_file():
            raise RuntimeError(f"Hand model not found: {HAND_MODEL}")
        options = vision.HandLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(HAND_MODEL)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.35,
            min_hand_presence_confidence=0.35,
            min_tracking_confidence=0.45,
        )
        task_class = vision.HandLandmarker
        wrapper_class = (MysticGestureRecognizer if mode == "mystic" else
                         SpiderGestureRecognizer if mode == "spider" else MultiViewHandLandmarker)
    else:
        classifier_options = mp.tasks.components.processors.ClassifierOptions(
            score_threshold=0.55,
            category_allowlist=sorted(NORMAL_VANISH_GESTURES),
        )
        options = vision.GestureRecognizerOptions(
            base_options=python.BaseOptions(model_asset_path=str(GESTURE_MODEL)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.35,
            min_hand_presence_confidence=0.35,
            min_tracking_confidence=0.5,
            canned_gesture_classifier_options=classifier_options,
        )
        task_class = vision.GestureRecognizer
        wrapper_class = MultiViewGestureRecognizer

    segmenter = vision.ImageSegmenter.create_from_options(segmenter_options)
    try:
        primary = task_class.create_from_options(options)
        try:
            alternate = task_class.create_from_options(
                replace(options, running_mode=vision.RunningMode.IMAGE)
            )
        except Exception:
            primary.close()
            raise
    except Exception:
        segmenter.close()
        raise
    if mode == "mystic":
        try:
            return segmenter, wrapper_class(primary, alternate, BodyPoseTracker.create())
        except Exception:
            alternate.close()
            primary.close()
            segmenter.close()
            raise
    return segmenter, wrapper_class(primary, alternate)


def smoothstep(edge0: float, edge1: float, values: np.ndarray) -> np.ndarray:
    values = np.clip((values - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return values * values * (3.0 - 2.0 * values)


def ease_in_out_cubic(value: float) -> float:
    if value < 0.5:
        return 4.0 * value * value * value
    return 1.0 - ((-2.0 * value + 2.0) ** 3) / 2.0


def make_dissolve_fields(height: int, width: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(7391)
    y, x = np.mgrid[0:height, 0:width]
    y_normal = y.astype(np.float32) / max(height - 1, 1)
    x_normal = x.astype(np.float32) / max(width - 1, 1)
    low_noise = rng.random((max(2, height // 10), max(2, width // 10)), dtype=np.float32)
    low_noise = cv2.resize(low_noise, (width, height), interpolation=cv2.INTER_CUBIC)
    fine_noise = rng.random((height, width), dtype=np.float32)
    field = (
        (1.0 - y_normal) * 0.72
        + low_noise * 0.17
        + fine_noise * 0.08
        + np.sin(x_normal * 18.0) * 0.025
    )
    return np.clip(field, 0.0, 1.0), fine_noise


def person_mask(
    segmenter: vision.ImageSegmenter,
    image: mp.Image,
    timestamp_ms: int,
    width: int,
    height: int,
) -> np.ndarray:
    result = segmenter.segment_for_video(image, timestamp_ms)
    if not result.confidence_masks:
        return np.zeros((height, width), dtype=np.float32)
    raw = np.squeeze(result.confidence_masks[0].numpy_view()).astype(np.float32)
    resized = cv2.resize(raw, (width, height), interpolation=cv2.INTER_LINEAR)
    resized = cv2.GaussianBlur(resized, (0, 0), sigmaX=2.2, sigmaY=2.2)
    return np.clip((resized - 0.12) / 0.68, 0.0, 1.0)


def build_automatic_background(
    frames: list[np.ndarray], person_masks: list[np.ndarray]
) -> np.ndarray:
    """Combine visible background pixels and inpaint only areas always covered."""
    if not frames or len(frames) != len(person_masks):
        raise ValueError("Frames and person masks must be non-empty and have matching lengths.")

    try:
        from .background import build_background
    except ImportError:
        from background import build_background
    return build_background(frames, person_masks).image


def alpha_composite(person: np.ndarray, background: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    alpha_3 = alpha[:, :, None]
    return (
        person.astype(np.float32) * alpha_3
        + background.astype(np.float32) * (1.0 - alpha_3)
    ).astype(np.uint8)


def live_vanish_composite(
    frame: np.ndarray, background: np.ndarray, mask: np.ndarray
) -> np.ndarray:
    """Keep the live scene, but replace the current person silhouette with the clean background.

    The expanded, softly feathered matte deliberately hides a little past the
    segmentation edge. That prevents a moving arm or hair from leaking back
    into the live scene while the rest of the room can continue to move.
    """
    if frame.shape != background.shape:
        raise ValueError("Frame and background must have the same dimensions.")
    if mask.shape != frame.shape[:2]:
        raise ValueError("Mask dimensions must match the frame.")

    height, width = mask.shape
    kernel_size = max(5, int(round(min(height, width) * 0.018)) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
    covered = cv2.dilate(np.clip(mask, 0.0, 1.0), kernel)
    covered = cv2.GaussianBlur(covered, (0, 0), sigmaX=2.0, sigmaY=2.0)
    return alpha_composite(background, frame, np.clip(covered, 0.0, 1.0))


def apply_dissolve(
    frame: np.ndarray,
    background: np.ndarray,
    mask: np.ndarray,
    progress: float,
    field: np.ndarray,
    sparkle_noise: np.ndarray,
) -> np.ndarray:
    if progress <= 0.002:
        return frame.copy()
    if progress >= 0.999:
        return alpha_composite(background, frame, mask)

    points = cv2.findNonZero((mask > 0.01).astype(np.uint8))
    if points is None:
        return frame.copy()
    x, y, width, height = cv2.boundingRect(points)
    left, top = max(0, x - 18), max(0, y - 18)
    right = min(mask.shape[1], x + width + 18)
    bottom = min(mask.shape[0], y + height + 18)
    area = np.s_[top:bottom, left:right]
    mask = mask[area]
    field = field[area]
    sparkle_noise = sparkle_noise[area]
    eased = ease_in_out_cubic(progress)
    survival = smoothstep(eased - 0.055, eased + 0.055, field)
    removed = mask * (1.0 - survival)
    output = alpha_composite(background[area], frame[area], removed)
    edge = (
        (np.abs(field - eased) < 0.018)
        & (mask > 0.48)
        & (sparkle_noise > 0.54)
    ).astype(np.float32)
    glow = cv2.GaussianBlur(edge, (0, 0), sigmaX=5.0, sigmaY=5.0)
    glow = np.clip(glow * 5.0 + edge, 0.0, 1.0)[:, :, None]
    cyan = np.full_like(output, (255, 228, 92), dtype=np.uint8)
    result = np.clip(
        output.astype(np.float32) * (1.0 - glow * 0.8)
        + cyan.astype(np.float32) * glow * 0.8,
        0,
        255,
    ).astype(np.uint8)
    canvas = frame.copy()
    canvas[area] = result
    return canvas


def overlay_teleport_streaks(
    frame: np.ndarray, mask: np.ndarray, progress: float
) -> np.ndarray:
    """Draw a brief gold energy trail inside the person's silhouette."""
    points = cv2.findNonZero((mask > 0.1).astype(np.uint8))
    if points is None:
        return frame
    x, y, width, height = cv2.boundingRect(points)
    streaks = np.zeros_like(frame)
    count = max(7, min(18, width // 35))
    for index in range(count):
        ratio = (index * 0.618 + progress * 1.7) % 1.0
        streak_x = x + int(ratio * max(width - 1, 1))
        offset = int(((index * 37 + progress * 190) % max(height, 1)) - height * 0.35)
        top = max(0, y + offset)
        bottom = min(frame.shape[0] - 1, top + int(height * (0.45 + (index % 3) * 0.16)))
        cv2.line(streaks, (streak_x, top), (streak_x, bottom), (64, 220, 255), 2, cv2.LINE_AA)
    glow = cv2.GaussianBlur(streaks, (0, 0), sigmaX=5.0, sigmaY=5.0)
    energy = cv2.addWeighted(streaks, 1.0, glow, 0.75, 0)
    silhouette = (mask > 0.1)[:, :, None]
    blended = cv2.addWeighted(frame, 0.63, energy, 0.85, 0)
    return np.where(silhouette, blended, frame)


def render_teleport(
    frame: np.ndarray,
    background: np.ndarray,
    mask: np.ndarray,
    progress: float,
    disappearing: bool,
    field: np.ndarray,
    sparkle_noise: np.ndarray,
) -> np.ndarray:
    dissolve_progress = progress if disappearing else 1.0 - progress
    result = apply_dissolve(
        frame, background, mask, dissolve_progress, field, sparkle_noise
    )
    if 0.02 < progress < 0.94:
        result = overlay_teleport_streaks(result, mask, progress)
    return result


def victory_landmark_score(points: np.ndarray) -> float:
    """Recognize extended index and middle fingers using 3D distances."""
    if points.shape != (21, 3) or not np.isfinite(points).all():
        return 0.0

    straightness = []
    extended = []
    folded = []
    lengths = []
    # MCP, PIP, DIP, and tip for the index, middle, ring, and little fingers.
    for index, base in enumerate((5, 9, 13, 17)):
        finger = points[base : base + 4]
        length = float(np.linalg.norm(np.diff(finger, axis=0), axis=1).sum())
        if length < 1e-6:
            if index < 2:
                return 0.0
            straightness.append(0.0)
            lengths.append(0.0)
            extended.append(False)
            folded.append(True)
            continue
        ratio = float(np.linalg.norm(finger[3] - finger[0])) / length
        tip_distance = float(np.linalg.norm(finger[3] - points[0]))
        joint_distance = float(np.linalg.norm(finger[1] - points[0]))
        straightness.append(ratio)
        lengths.append(length)
        extended.append(ratio >= 0.82 and tip_distance > joint_distance * 1.10)
        folded.append(ratio < 0.78 or tip_distance <= joint_distance * 1.05)

    # From the side, folded fingers can look straight but very short, so do not
    # require clearly visible joints for the ring and little fingers.
    reference_length = min(lengths[:2])
    for index, base in ((2, 13), (3, 17)):
        reach = float(np.linalg.norm(points[base + 3] - points[base]))
        folded[index] = folded[index] or reach < reference_length * 0.65
    if not (extended[0] and extended[1] and folded[2] and folded[3]):
        return 0.0
    # The two fingertips must be separated; the thumb may remain hidden.
    separation = float(np.linalg.norm(points[8] - points[12]))
    if separation < min(lengths[:2]) * 0.20:
        return 0.0
    # Geometric quality of the extended fingers, not classifier probability.
    return float(np.clip(min(straightness[:2]), 0.0, 1.0))


def classify_gesture_result(
    result: vision.GestureRecognizerResult,
    image: mp.Image,
) -> tuple[str, float]:
    # Landmarks are returned even when the classifier does not recognize
    # "Victory" (for example, with the back of the hand facing the webcam).
    for landmarks in result.hand_world_landmarks:
        points = np.array([(point.x, point.y, point.z) for point in landmarks])
        score = victory_landmark_score(points)
        if score:
            return "Victory", score
    # Always check visible geometry too: estimated depth may be inaccurate when
    # the palm and folded fingers are obscured.
    for landmarks in result.hand_landmarks:
        points = np.array([(point.x * image.width, point.y * image.height, 0.0)
                           for point in landmarks])
        score = victory_landmark_score(points)
        if score:
            return "Victory", score
    for categories in result.gestures:
        for category in categories:
            if (
                category.category_name in NORMAL_VANISH_GESTURES
                and category.score >= 0.62
            ):
                return category.category_name, float(category.score)
    if result.hand_landmarks or result.hand_world_landmarks:
        return "Hand_Detected", 0.0
    return "No_Hand", 0.0


class MultiViewGestureRecognizer:
    """Retry detection on rotated frames without affecting video tracking."""

    def __init__(self, primary, alternate):
        self.primary = primary
        self.alternate = alternate
        self.preferred_rotation: int | None = None
        self.preferred_crop: str | None = None
        self.next_retry_ms = 0
        self.retry_cursor = 0

    def recognize_gesture(self, image: mp.Image, timestamp_ms: int) -> tuple[str, float]:
        result = self.primary.recognize_for_video(image, timestamp_ms)
        if getattr(self, "ownership_required", False):
            result = owned_result(image, result)
        best = classify_gesture_result(result, image)
        if best[0] in NORMAL_VANISH_GESTURES:
            self.preferred_rotation = None
            self.preferred_crop = None
            return best
        if timestamp_ms < self.next_retry_ms:
            return best

        # IMAGE forces a new detection; the VIDEO model remains on the original
        # frame. This avoids inconsistent timestamps and tracking across rotations.
        rgb = image.numpy_view()
        height, width = rgb.shape[:2]
        # In a side pose, the palm is often too small in the complete frame.
        # The two lower crops overlap and cover both hands, even when mirrored.
        crops = {
            "full": rgb,
            "lower_left": rgb[int(height * 0.28):, :int(width * 0.78)],
            "lower_right": rgb[int(height * 0.28):, int(width * 0.22):],
        }
        views = [("full", rotation) for rotation in (0, 1, 3, 2)]
        views += [(crop, rotation) for crop in ("lower_left", "lower_right")
                  for rotation in (0, 1, 3)]
        preferred = (self.preferred_crop, self.preferred_rotation)
        selected = []
        if preferred in views:
            selected.append(preferred)
        # Spread the expensive IMAGE attempts over successive video frames.
        while len(selected) < 3:
            view = views[self.retry_cursor % len(views)]
            self.retry_cursor += 1
            if view not in selected:
                selected.append(view)
        for crop, rotation in selected:
            rotated = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=np.ascontiguousarray(np.rot90(crops[crop], rotation)),
            )
            result = self.alternate.recognize(rotated)
            if getattr(self, "ownership_required", False):
                result = owned_result(rotated, result)
            candidate = classify_gesture_result(result, rotated)
            if candidate[0] in NORMAL_VANISH_GESTURES:
                self.preferred_rotation = rotation
                self.preferred_crop = crop
                self.next_retry_ms = timestamp_ms + int(GESTURE_INTERVAL_SECONDS * 1000)
                return candidate
            if candidate[0] == "Hand_Detected":
                best = candidate
        self.preferred_rotation = None
        self.preferred_crop = None
        self.next_retry_ms = timestamp_ms + int(GESTURE_INTERVAL_SECONDS * 1000)
        return best

    def close(self) -> None:
        try:
            self.primary.close()
        finally:
            self.alternate.close()


class MultiViewHandLandmarker:
    """Track two hands in video and retry difficult views with the hand model."""

    def __init__(self, primary, alternate):
        self.primary = primary
        self.alternate = alternate
        self.preferred_view: tuple[str, int] | None = None
        self.tolerance = 1.0
        self.next_retry_ms = 0
        self.last_hand_count = 0
        self.retry_cursor = 0

    def recognize_joined_hands(self, image: mp.Image, timestamp_ms: int) -> bool:
        result = self.primary.detect_for_video(image, timestamp_ms)
        if getattr(self, "ownership_required", False):
            result = owned_result(image, result)
        self.last_hand_count = len(result.hand_landmarks)
        if joined_hands_from_landmarks(result.hand_landmarks, image.width, image.height, self.tolerance):
            self.preferred_view = None
            return True
        if timestamp_ms < self.next_retry_ms:
            return False

        rgb = image.numpy_view()
        height, width = rgb.shape[:2]
        views = {
            "full": rgb,
            "center": rgb[int(height * 0.18):, int(width * 0.12):int(width * 0.88)],
            "lower_left": rgb[int(height * 0.22):, :int(width * 0.78)],
            "lower_right": rgb[int(height * 0.22):, int(width * 0.22):],
        }
        attempts = [("full", rotation) for rotation in (1, 3, 2)]
        attempts += [("center", rotation) for rotation in (0, 1, 3)]
        attempts += [("lower_left", 0), ("lower_right", 0)]
        selected = []
        if self.preferred_view in attempts:
            selected.append(self.preferred_view)
        while len(selected) < 2:
            view = attempts[self.retry_cursor % len(attempts)]
            self.retry_cursor += 1
            if view not in selected:
                selected.append(view)
        for crop, rotation in selected:
            rotated = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=np.ascontiguousarray(np.rot90(views[crop], rotation)),
            )
            result = self.alternate.detect(rotated)
            if getattr(self, "ownership_required", False):
                result = owned_result(rotated, result)
            self.last_hand_count = max(self.last_hand_count, len(result.hand_landmarks))
            if joined_hands_from_landmarks(result.hand_landmarks, rotated.width, rotated.height, self.tolerance):
                self.preferred_view = (crop, rotation)
                self.next_retry_ms = timestamp_ms + 90
                return True
        self.preferred_view = None
        self.next_retry_ms = timestamp_ms + 80
        return False

    def close(self) -> None:
        try:
            self.primary.close()
        finally:
            self.alternate.close()


def teleport_pose_from_landmarks(
    landmarks, forehead: tuple[float, float], face_scale: float, width: int, height: int,
    tolerance: float = 1.0, *, occluded: bool = False,
) -> bool:
    """Match two straight, close fingers placed near the forehead."""
    if len(landmarks) != 21 or face_scale <= 0:
        return False
    points = np.array([
        (landmark.x * width, landmark.y * height, landmark.z * width)
        for landmark in landmarks
    ], dtype=np.float32)
    if not np.isfinite(points).all():
        return False

    def straightness(base: int) -> float:
        finger = points[base:base + 4]
        chain = float(np.linalg.norm(np.diff(finger, axis=0), axis=1).sum())
        if chain < 1e-6:
            return 0.0
        return float(np.linalg.norm(finger[3] - finger[0])) / chain

    # The fingertips are partly hidden when they touch the forehead, so accept
    # a slightly curved estimate from the hand model.
    index_straight = straightness(5) >= 0.62
    middle_straight = straightness(9) >= 0.62
    palm_scale = float(np.linalg.norm(points[17] - points[5]))
    if palm_scale < 1e-6:
        return False
    fingertips = (points[8] + points[12]) / 2
    fingertips_together = float(np.linalg.norm(points[8] - points[12])) <= palm_scale * 1.05
    near_forehead = float(np.linalg.norm(fingertips[:2] - forehead)) <= max(
        face_scale * 0.62, palm_scale * 1.35
    ) * tolerance
    # Once a strict pose has been seen, two touching fingertips may be
    # foreshortened by contact with the forehead. This cannot start a new pose.
    contact = (occluded and straightness(5) >= .55 and straightness(9) >= .55
               and float(np.linalg.norm(points[8]-points[12])) <= palm_scale*.40
               and float(np.linalg.norm(fingertips[:2]-forehead)) <= face_scale*.45*tolerance)
    return contact or (
        index_straight
        and middle_straight
        and fingertips_together
        and near_forehead
    )


class TeleportGestureRecognizer:
    """Recognize the two-fingers-to-forehead teleport pose."""

    def __init__(self, face_landmarker, hand_landmarker):
        self.face_landmarker = face_landmarker
        self.hand_landmarker = hand_landmarker
        self.tolerance = 1.0
        self.last_forehead: tuple[float, float] | None = None
        self.last_face_scale = 0.0
        self.last_face_at = -float("inf")
        self.last_hand_count = 0

        self.last_pose_at = -float("inf")
        self.last_near_forehead = None
        self.face_occluded = False

    def reset(self):
        self.last_forehead = None
        self.last_face_scale = 0.
        self.last_face_at = self.last_pose_at = -float("inf")
        self.last_hand_count = 0
        self.last_near_forehead = None
        self.face_occluded = False

    def recognize_teleport(self, image: mp.Image, timestamp_ms: int) -> bool:
        self.last_near_forehead = None
        self.face_occluded = False
        self.last_hand_count = 0
        face_box = None
        face_result = self.face_landmarker.detect_for_video(image, timestamp_ms)
        if face_result.face_landmarks:
            face = face_result.face_landmarks[0]
            if getattr(self, "ownership_required", False):
                try:
                    from .gestures import supported_landmarks
                except ImportError:
                    from gestures import supported_landmarks
                if not supported_landmarks(image, face, (10, 1, 33, 263)):
                    self.last_forehead = None
                    return False
            xs = [landmark.x * image.width for landmark in face]
            ys = [landmark.y * image.height for landmark in face]
            face_box = (min(xs), min(ys), max(xs), max(ys))
            face_scale = max(max(xs) - min(xs), max(ys) - min(ys))
            forehead_landmark = face[10]
            self.last_forehead = (
                forehead_landmark.x * image.width,
                forehead_landmark.y * image.height,
            )
            self.last_face_scale = face_scale
            self.last_face_at = timestamp_ms

        hand_result = self.hand_landmarker.detect_for_video(image, timestamp_ms)
        if getattr(self, "ownership_required", False):
            hand_result = owned_result(image, hand_result)
        self.last_hand_count = len(hand_result.hand_landmarks)
        if (
            self.last_forehead is None
            or timestamp_ms - self.last_face_at > 900
        ):
            return False
        self.last_near_forehead = False
        for hand in hand_result.hand_landmarks:
            xy = np.float32([(p.x*image.width,p.y*image.height) for p in hand])
            if xy.shape != (21,2) or not np.isfinite(xy).all():
                continue
            tips = (xy[8]+xy[12])*.5
            self.last_near_forehead |= bool(np.linalg.norm(tips-self.last_forehead) <= self.last_face_scale*.65)
            if face_box is not None:
                fx1,fy1,fx2,fy2 = face_box
                x1,y1 = xy.min(axis=0); x2,y2 = xy.max(axis=0)
                overlap = max(0,min(x2,fx2)-max(x1,fx1))*max(0,min(y2,fy2)-max(y1,fy1))
                self.face_occluded |= bool(overlap/max(1,(fx2-fx1)*(fy2-fy1)) > .12)
        matched = any(
            teleport_pose_from_landmarks(
                hand, self.last_forehead, self.last_face_scale, image.width, image.height, self.tolerance,
                occluded=0 < timestamp_ms-self.last_pose_at <= 450,
            )
            for hand in hand_result.hand_landmarks
        )
        if matched:
            self.last_pose_at = timestamp_ms
        return matched

    def close(self) -> None:
        try:
            self.face_landmarker.close()
        finally:
            self.hand_landmarker.close()


def owned_result(image, result):
    try:
        from .gestures import filter_owned_result
    except ImportError:
        from gestures import filter_owned_result
    return filter_owned_result(image, result)


def recognize_gesture(
    recognizer: MultiViewGestureRecognizer,
    image: mp.Image,
    timestamp_ms: int,
) -> tuple[str, float]:
    if isinstance(recognizer, MultiViewGestureRecognizer):
        return recognizer.recognize_gesture(image, timestamp_ms)
    return classify_gesture_result(recognizer.recognize_for_video(image, timestamp_ms), image)


def start_vanish_on_gesture(state: AppState, name: str, score: float, now: float) -> bool:
    """Start dissolving at the first reliable Normal Vanish gesture."""
    if state.phase == "ready" and name in NORMAL_VANISH_GESTURES and score >= 0.62:
        state.phase = "vanishing"
        state.vanish_started = now
        return True
    return False


def start_naruto_on_join(state: AppState, joined: bool, now: float) -> bool:
    if state.phase == "ready" and joined:
        state.phase = "naruto_vanishing"
        state.vanish_started = now
        return True
    return False


def start_teleport_on_pose(state: AppState, matched: bool, now: float) -> bool:
    """Hold the teleport pose, then toggle between visible and vanished states."""
    if not matched:
        state.teleport_pose_started = None
        state.teleport_pose_latched = False
        return False
    if state.teleport_pose_latched or state.phase not in ("ready", "vanished"):
        return False
    if state.teleport_pose_started is None:
        state.teleport_pose_started = now
        return False
    if now - state.teleport_pose_started < TELEPORT_HOLD_SECONDS:
        return False
    state.phase = "teleport_vanishing" if state.phase == "ready" else "teleport_appearing"
    state.vanish_started = now
    state.teleport_pose_latched = True
    return True


def set_fullscreen(enabled: bool) -> None:
    mode = cv2.WINDOW_FULLSCREEN if enabled else cv2.WINDOW_NORMAL
    cv2.setWindowProperty(WINDOW_NAME, cv2.WND_PROP_FULLSCREEN, mode)


def self_test() -> int:
    """Check bundled resources and model initialization without opening a webcam."""
    required = (SEGMENTER_MODEL, GESTURE_MODEL, HAND_MODEL, FACE_MODEL, SOUND_PATH, TELEPORT_SOUND_PATH, SPIDER_SOUND_PATH,
                MYSTIC_PORTAL_SOUND_PATH, MYSTIC_CLOAK_SOUND_PATH, MYSTIC_PULL_SOUND_PATH, MODEL_ASSET, OUTER_ASSET, MESH_ASSET, POSE_MODEL)
    missing = [path.name for path in required if not path.is_file()]
    if missing:
        raise RuntimeError(f"Missing resources: {', '.join(missing)}")
    load_log()
    try:
        from .camera_host import check_host
    except ImportError:
        from camera_host import check_host
    check_host()  # IPC/bootstrap only, no physical camera is opened.
    # Decode both bundled tracks without using the physical audio device.
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    for audio_path in (SOUND_PATH, TELEPORT_SOUND_PATH, SPIDER_SOUND_PATH, MYSTIC_PORTAL_SOUND_PATH,
                       MYSTIC_CLOAK_SOUND_PATH, MYSTIC_PULL_SOUND_PATH):
        audio = VanishSound(audio_path, trim_leading=audio_path in (SPIDER_SOUND_PATH, TELEPORT_SOUND_PATH))
        audio.close()
    try:
        from .person_instances import InstanceSegmenter
        from .session_identity import FaceEncoder
    except ImportError:
        from person_instances import InstanceSegmenter
        from session_identity import FaceEncoder
    from PySide6 import QtCore, QtGui, QtWidgets
    detector = InstanceSegmenter()
    try:
        detector.detect(np.zeros((540, 960, 3), np.uint8))
    finally:
        detector.close()
    face_encoder = FaceEncoder()
    try:
        face_encoder.detect(np.zeros((540, 960, 3), np.uint8))
        # Exercise the SFace graph too, even though black input has no face.
        face_encoder.recognizer.feature(np.zeros((112, 112, 3), np.uint8))
    finally:
        face_encoder.close()
    # Exercise the procedural renderer too; no sprite download is required.
    web = SpiderWeb(320, 180)
    web.render(np.zeros((180, 320, 3), np.uint8), np.zeros((180, 320, 3), np.uint8), 1.)
    matte = np.zeros((180, 320), np.float32)
    matte[30:165, 110:205] = 1.
    empty = np.zeros((180, 320, 3), np.uint8)
    MysticCloak.from_mask(matte).render(empty, empty, matte, .5)
    VoidPortal.from_mask(matte).render(empty, empty, matte, .5)
    cloak = DoctorStrange(matte)
    cloak.render(empty, empty, matte, .5)
    if cloak.mesh is None:
        raise RuntimeError("3D cloak renderer unavailable: " + str(cloak.mesh_error))
    cloak.stage,cloak.stage_at='portal',0.
    cloak.render(empty,empty,matte,.5)
    print("[Webcam] 3D cloak renderer:", cloak.renderer_backend)
    for mode in ("normal", "naruto", "teleport", "spider", "mystic"):
        segmenter, recognizer = create_tasks(mode)
        try:
            recognizer.close()
        finally:
            segmenter.close()
    print("[Webcam] Self-test complete: models, assets, and audio are present.")
    return 0


def run() -> int:
    args = parse_args()
    if args.mode in ("cloak", "void"):
        args.mode = "mystic"
    if getattr(args, "self_test", False):
        return self_test()
    if getattr(args, "ui_self_test", False):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from .ui import self_test as desktop_self_test
        except ImportError:
            from ui import self_test as desktop_self_test
        return desktop_self_test(args)
    if getattr(args, "desktop", False) or args.mode == "mystic":
        try:
            from .ui import run_desktop
        except ImportError:
            from ui import run_desktop
        return run_desktop(args)
    mode = args.mode or choose_mode()
    if mode is None:
        return 0
    if mode == "mystic":
        args.mode = mode
        try:
            from .ui import run_desktop
        except ImportError:
            from ui import run_desktop
        return run_desktop(args)
    with ExitStack() as resources:
        return run_camera(args, resources, mode)


def run_camera(args: argparse.Namespace, resources: ExitStack, mode: str) -> int:
    download_models(mode)
    opened_camera = open_camera(args.camera, args.width, args.height)
    # Accept a bare capture object from older integrations and test doubles.
    if isinstance(opened_camera, tuple):
        capture, pending_camera_frame = opened_camera
    else:
        capture, pending_camera_frame = opened_camera, None
    resources.callback(capture.release)
    segmenter, recognizer = create_tasks(mode)
    resources.callback(segmenter.close)
    resources.callback(recognizer.close)
    log_sprite = load_log() if mode == "naruto" else None
    vanish_sound = (VanishSound(SPIDER_SOUND_PATH, trim_leading=True) if mode == "spider" else
                    VanishSound(TELEPORT_SOUND_PATH, trim_leading=True) if mode == "teleport" else
                    VanishSound(MYSTIC_PORTAL_SOUND_PATH) if mode == "void" else
                    VanishSound() if mode == "naruto" else None)
    if vanish_sound is not None:
        resources.callback(vanish_sound.close)
    resources.callback(cv2.destroyAllWindows)
    cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW_NAME, args.width, args.height)

    state = AppState(
        calibration_started=time.perf_counter(), fullscreen=args.fullscreen
    )
    if state.fullscreen:
        set_fullscreen(True)

    background: np.ndarray | None = None
    background_samples: list[np.ndarray] = []
    background_masks: list[np.ndarray] = []
    last_background_sample_at = float("-inf")
    last_mask: np.ndarray | None = None
    last_mask_at = float("-inf")
    dissolve_field: np.ndarray | None = None
    sparkle_noise: np.ndarray | None = None
    log_anchor: tuple[int, int, int] | None = None
    log_cache: dict[int, np.ndarray] = {}
    web = None
    magic = None
    web_template_shape = None
    spider_hold = None
    teleport_sound_pending = False
    virtual_camera = None
    virtual_camera_initialized = False
    calibration_remaining = None
    last_gesture_report = 0.0
    started = time.perf_counter()
    print("[Webcam] Preparing an automatic background. You can stay in frame.")
    print("[Webcam] For the cleanest result, move slightly during the next second.")
    print("[Webcam] Window controls: SPACE rebuild background, R reappear, V vanish, F fullscreen, Q quit.")
    if mode == "teleport":
        print("[Teleport] Hold two close fingers to your forehead for one second to teleport.")
    elif mode == "spider":
        print("[Spider] Extend index and little finger, curl middle/ring fingers; hold briefly to shoot a web. R removes it.")
    elif mode == "cloak":
        print("[Mystic Cloak] Raise an open palm or thumbs-up to call the living cloak.")
    elif mode == "void":
        print("[Mystic Void] Raise an open palm or thumbs-up to open the void portal.")

    try:
        while True:
            if pending_camera_frame is not None:
                ok, camera_frame = True, pending_camera_frame
                pending_camera_frame = None
            else:
                ok, camera_frame = read_camera_frame(capture)
            if not ok:
                raise RuntimeError("The webcam stopped returning frames after repeated retries.")

            if not args.no_mirror:
                camera_frame = cv2.flip(camera_frame, 1)

            height, width = camera_frame.shape[:2]
            if mode == "spider" and web_template_shape != (width, height):
                SpiderWeb.template(width, height)
                web_template_shape = (width, height)
            if not virtual_camera_initialized:
                virtual_camera = open_virtual_camera(args, width, height)
                virtual_camera_initialized = True
                if virtual_camera is not None:
                    resources.callback(virtual_camera.close)
            if mode in ("normal", "teleport") and (dissolve_field is None or dissolve_field.shape != (height, width)):
                dissolve_field, sparkle_noise = make_dissolve_fields(height, width)
            now = time.perf_counter()

            elapsed_ms = int((now - started) * 1000)
            mp_image = None

            if state.phase == "calibrating":
                elapsed = now - state.calibration_started
                remaining = max(0, int(np.ceil(CALIBRATION_SECONDS - elapsed)))
                if remaining != calibration_remaining:
                    print(f"[Webcam] Capturing background: {remaining} seconds remaining.")
                    calibration_remaining = remaining
                if (
                    elapsed >= CALIBRATION_SECONDS - BACKGROUND_SAMPLE_SECONDS
                    and now - last_background_sample_at >= BACKGROUND_SAMPLE_INTERVAL_SECONDS
                ):
                    rgb = cv2.cvtColor(camera_frame, cv2.COLOR_BGR2RGB)
                    calibration_image = mp.Image(
                        image_format=mp.ImageFormat.SRGB, data=rgb
                    )
                    background_samples.append(camera_frame.copy())
                    background_masks.append(
                        person_mask(segmenter, calibration_image, elapsed_ms, width, height)
                    )
                    last_background_sample_at = now
                if elapsed >= CALIBRATION_SECONDS:
                    try:
                        background = build_automatic_background(background_samples, background_masks)
                    except ValueError as error:
                        print(f"[Webcam] Background not ready: {error}")
                        background_samples.clear()
                        background_masks.clear()
                        state.calibration_started = now
                        continue
                    background_samples.clear()
                    background_masks.clear()
                    state.phase = "ready"
                    print("[Webcam] Background ready. You can trigger vanish without leaving frame.")
                display = camera_frame

            elif background is None:
                state.phase = "calibrating"
                state.calibration_started = now
                display = camera_frame

            else:
                mask = last_mask
                if (
                    (state.phase == "ready" or (mode == "teleport" and state.phase == "vanished"))
                    and now - state.last_gesture_check >=
                    (0.08 if mode == "naruto" else GESTURE_INTERVAL_SECONDS)
                ):
                    state.last_gesture_check = now
                    rgb = cv2.cvtColor(camera_frame, cv2.COLOR_BGR2RGB)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    if mode in ("normal", "cloak", "void"):
                        name, score = recognize_gesture(recognizer, mp_image, elapsed_ms)
                        if args.gesture_debug and now - last_gesture_report >= 1.0:
                            print(
                                f"[Gesture] {name}, score={score:.2f}, "
                                f"crop={recognizer.preferred_crop or 'full'}, "
                                f"rotation={recognizer.preferred_rotation or 0}"
                            )
                            last_gesture_report = now
                        if start_vanish_on_gesture(state, name, score, now) and mode == "void":
                            teleport_sound_pending = True
                    elif mode == "naruto":
                        joined = recognizer.recognize_joined_hands(mp_image, elapsed_ms)
                        if args.gesture_debug and now - last_gesture_report >= 1.0:
                            print(f"[Hands] detected={recognizer.last_hand_count}, "
                                  f"joined={joined}, view={recognizer.preferred_view or 'full'}")
                            last_gesture_report = now
                        if start_naruto_on_join(state, joined, time.perf_counter()):
                            vanish_sound.play()
                    elif mode == "spider":
                        point = recognizer.recognize_web(mp_image, elapsed_ms)
                        if point is None:
                            spider_hold = None
                        elif spider_hold is None:
                            spider_hold = now
                        elif now-spider_hold >= POSE_HOLD_SECONDS:
                            web = SpiderWeb(width, height, point)
                            state.phase, state.vanish_started = "spider_vanishing", now
                            vanish_sound.play()
                        if args.gesture_debug and now-last_gesture_report >= 1.:
                            print(f"[Spider] hands={recognizer.last_hand_count}, score={recognizer.last_score:.2f}, pose={point is not None}")
                            last_gesture_report = now
                    else:
                        teleport_pose = recognizer.recognize_teleport(mp_image, elapsed_ms)
                        if args.gesture_debug and now - last_gesture_report >= 1.0:
                            print(
                                f"[Teleport] hands={recognizer.last_hand_count}, "
                                f"pose={teleport_pose}"
                            )
                            last_gesture_report = now
                        if (start_teleport_on_pose(state, teleport_pose, time.perf_counter())
                                and state.phase == "teleport_vanishing"):
                            teleport_sound_pending = True

                if state.phase in (
                    "vanishing", "naruto_vanishing", "teleport_vanishing",
                    "teleport_appearing", "vanished",
                    "spider_vanishing",
                ):
                    # Keep a fresh silhouette after the effect completes so
                    # people disappear from a live, rather than frozen, room.
                    needs_mask = (
                        (mode == "normal" and (mask is None or now - last_mask_at >= 0.05))
                        or (mode == "naruto" and (log_anchor is None or now - state.vanish_started < 0.13))
                        or (mode == "teleport" and (mask is None or now - last_mask_at >= 0.05))
                        or (mode == "spider" and (mask is None or now - last_mask_at >= 0.05))
                        or (mode in ("cloak", "void") and (mask is None or now - last_mask_at >= 0.05))
                    )
                    if state.phase == "vanished" and (mask is None or now - last_mask_at >= 0.05):
                        needs_mask = True
                    if needs_mask:
                        if mp_image is None:
                            rgb = cv2.cvtColor(camera_frame, cv2.COLOR_BGR2RGB)
                            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                        mask = person_mask(segmenter, mp_image, elapsed_ms, width, height)
                        last_mask = mask
                        last_mask_at = now
                    if mode == "naruto" and log_anchor is None:
                        log_anchor = substitution_anchor(mask)

                if mode == "spider" and state.phase in ("spider_vanishing", "vanished"):
                    progress = 1. if state.phase == "vanished" else min(1., (now-state.vanish_started)/SPIDER_SECONDS)
                    clean = live_vanish_composite(camera_frame, background, mask)
                    display = web.render(camera_frame, clean, progress)
                    if progress >= 1:
                        state.phase = "vanished"
                elif mode == "teleport" and state.phase in ("teleport_vanishing", "teleport_appearing"):
                    age = max(0.0, time.perf_counter() - state.vanish_started)
                    progress = min(1.0, age / TELEPORT_EFFECT_SECONDS)
                    disappearing = state.phase == "teleport_vanishing"
                    display = render_teleport(
                        camera_frame, background, mask, progress, disappearing,
                        dissolve_field, sparkle_noise,
                    )
                    if progress >= 1.0:
                        state.phase = "vanished" if disappearing else "ready"
                elif mode == "naruto" and state.phase == "naruto_vanishing":
                    age = max(0.04, time.perf_counter() - state.vanish_started)
                    display = render_substitution(
                        camera_frame, background, mask, log_sprite, log_anchor, age, log_cache
                    )
                    if age >= EFFECT_SECONDS:
                        state.phase = "vanished"
                elif mode in ("cloak", "void") and state.phase == "vanishing":
                    duration = CLOAK_SECONDS if mode == "cloak" else VOID_SECONDS
                    progress = min(1., max(0., (now-state.vanish_started)/duration))
                    clean = live_vanish_composite(camera_frame, background, mask)
                    if magic is None:
                        magic = MysticCloak.from_mask(mask) if mode == "cloak" else VoidPortal.from_mask(mask)
                    display = magic.render(camera_frame, clean, mask, progress)
                    if progress >= 1.:
                        state.phase = "vanished"
                elif state.phase == "vanished":
                    display = live_vanish_composite(camera_frame, background, mask)
                    if mode == "naruto" and log_anchor is not None:
                        overlay_log(display, log_sprite, landed_log_anchor(log_anchor, height),
                                    cache=log_cache)
                elif state.phase == "ready":
                    display = camera_frame
                else:
                    progress = 0.0
                    if state.phase == "vanishing" and state.vanish_started is not None:
                        progress = min(
                            1.0, (time.perf_counter() - state.vanish_started) / VANISH_SECONDS
                        )
                        if progress >= 1.0:
                            state.phase = "vanished"
                    display = apply_dissolve(
                        camera_frame, background, mask, progress, dissolve_field, sparkle_noise
                    )

            if (teleport_sound_pending and mode in ("teleport", "void")
                    and state.phase in (("teleport_vanishing", "vanished") if mode == "teleport" else ("vanishing", "vanished"))
                    and not np.array_equal(display, camera_frame)):
                teleport_sound_pending = False
                vanish_sound.play()
            if virtual_camera is not None:
                send_virtual_frame(virtual_camera, display)
            cv2.imshow(WINDOW_NAME, display)

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord(" "):
                state.phase = "calibrating"
                state.calibration_started = now
                state.vanish_started = None
                state.teleport_pose_started = None
                state.teleport_pose_latched = False
                teleport_sound_pending = False
                log_anchor = None
                web, spider_hold = None, None
                magic = None
                last_mask = None
                last_mask_at = float("-inf")
                background_samples.clear()
                background_masks.clear()
                calibration_remaining = None
                last_background_sample_at = float("-inf")
                print("[Webcam] Rebuilding the automatic background. You can stay in frame.")
            elif key == ord("r"):
                if background is not None and mode != "teleport":
                    state.phase = "ready"
                    state.vanish_started = None
                    log_anchor = None
                    web, spider_hold = None, None
                    magic = None
                    last_mask = None
                    last_mask_at = float("-inf")
            elif key == ord("v") and background is not None and mode != "teleport":
                state.phase = "spider_vanishing" if mode == "spider" else "naruto_vanishing" if mode == "naruto" else "vanishing"
                state.vanish_started = time.perf_counter()
                if mode == "spider":
                    web = SpiderWeb(width, height)
                    vanish_sound.play()
                if mode == "naruto":
                    vanish_sound.play()
                    log_anchor = None
                if mode == "void":
                    teleport_sound_pending = True
            elif key == ord("f"):
                state.fullscreen = not state.fullscreen
                set_fullscreen(state.fullscreen)
            if virtual_camera is not None:
                virtual_camera.sleep_until_next_frame()
    finally:
        resources.close()

    return 0


def main() -> int:
    try:
        return run()
    except KeyboardInterrupt:
        return 0
    except Exception as error:
        print(f"\n[Vanish Lab] ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
