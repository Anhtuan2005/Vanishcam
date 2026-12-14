"""Pinned, offline session-verification models from OpenCV Zoo."""
import hashlib
from pathlib import Path
import urllib.request

REVISION = "48b10fa505aeb51fbd127fc60a5c660040e823b7"
DIRECTORY = Path(__file__).resolve().parent / "models"
ASSETS = (
    ("face_detection_yunet", "face_detection_yunet_2023mar.onnx", "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", "YuNet-LICENSE.txt"),
    ("face_recognition_sface", "face_recognition_sface_2021dec.onnx", "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79", "SFace-LICENSE.txt"),
)

def verify_models(directory=DIRECTORY):
    for _, name, expected, _ in ASSETS:
        path = Path(directory) / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError("Thiếu hoặc hỏng model nhận lại người. Chạy SETUP_MODELS.bat rồi mở lại.")

def install_models(directory=DIRECTORY):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for folder, name, expected, license_name in ASSETS:
        path = directory / name
        if not path.is_file():
            partial = path.with_suffix(".part")
            try:
                url = f"https://media.githubusercontent.com/media/opencv/opencv_zoo/{REVISION}/models/{folder}/{name}"
                with urllib.request.urlopen(url, timeout=180) as source, partial.open("wb") as output:
                    while chunk := source.read(1024*1024):
                        output.write(chunk)
                if hashlib.sha256(partial.read_bytes()).hexdigest() != expected:
                    raise RuntimeError("Downloaded identity model checksum mismatch")
                partial.replace(path)
            finally:
                partial.unlink(missing_ok=True)
        notice = directory / license_name
        if not notice.exists():
            url = f"https://raw.githubusercontent.com/opencv/opencv_zoo/{REVISION}/models/{folder}/LICENSE"
            notice.write_bytes(urllib.request.urlopen(url, timeout=30).read())
    verify_models(directory)
