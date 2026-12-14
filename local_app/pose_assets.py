"""Pinned MediaPipe Lite pose model. Downloads happen only during setup/build."""
from pathlib import Path
import hashlib
import urllib.request

POSE_MODEL = Path(__file__).resolve().parent/"models"/"pose_landmarker_lite.task"
POSE_SHA256 = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"
POSE_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"


def verify_pose(path=POSE_MODEL):
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != POSE_SHA256:
        raise RuntimeError("Thiếu / hỏng model nhận vai. Chạy SETUP_MODELS.bat rồi mở lại camera.")


def install_pose(path=POSE_MODEL):
    if path.is_file():
        verify_pose(path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    try:
        with urllib.request.urlopen(POSE_URL, timeout=30) as response:
            partial.write_bytes(response.read())
        verify_pose(partial)
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
