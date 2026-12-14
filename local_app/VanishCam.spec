"""Offline Windows onedir build: explicit models, Qt and DirectML/CPU runtime."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_data_files


root = Path(SPECPATH).resolve()
icon_file = root / "assets" / "vanish_icon.ico"
resources = [
    (root / "hand_landmarker.task", "."),
    (root / "face_landmarker.task", "."),
    (root / "models" / "gesture_recognizer.task", "models"),
    (root / "models" / "selfie_segmenter_landscape.tflite", "models"),
    (root / "models" / "pose_landmarker_lite.task", "models"),
    (root / "models" / "rtmdet-ins_tiny_640x640_top20.onnx", "models"),
    (root / "models" / "RTMDet-LICENSE.txt", "models"),
    (root / "models" / "RTMDet-NOTICE.md", "models"),
    (root / "models" / "face_detection_yunet_2023mar.onnx", "models"),
    (root / "models" / "face_recognition_sface_2021dec.onnx", "models"),
    (root / "models" / "YuNet-LICENSE.txt", "models"),
    (root / "models" / "SFace-LICENSE.txt", "models"),
    (root / "THIRD_PARTY.md", "."),
    (root / "assets" / "substitution_log.png", "assets"),
    (root / "assets" / "vanish.MP3", "assets"),
    (root / "assets" / "goku-teleport-sound.mp3", "assets"),
    (root / "assets" / "spider-web-thwip.mp3", "assets"),
    (root / "assets" / "mystic-models.npz", "assets"),
    (root / "assets" / "mystic-cloak-outer.npz", "assets"),
    (root / "assets" / "mystic-cloak-mesh.npz", "assets"),
    (root / "assets" / "OpenGL-LICENSES.txt", "assets"),
    (root / "assets" / "mystic-sources.json", "assets"),
    (root / "assets" / "README.md", "assets"),
    (root / "assets" / "mystic-portal.wav", "assets"),
    (root / "assets" / "mystic-cloak.wav", "assets"),
    (root / "assets" / "mystic-pull.wav", "assets"),
]
missing = [str(path) for path, _ in resources if not path.is_file()]
if not icon_file.is_file():
    missing.append(str(icon_file))
if missing:
    raise SystemExit("Files required for the build are missing:\n" + "\n".join(missing))

a = Analysis(
    [str(root / "vanish_cam.py")],
    pathex=[str(root)],
    binaries=collect_dynamic_libs("mediapipe") + collect_dynamic_libs("onnxruntime"),
    datas=[(str(path), destination) for path, destination in resources]
        + collect_data_files("onnxruntime", includes=["LICENSE", "ThirdPartyNotices.txt", "Privacy.md"]),
    hiddenimports=["pygame.mixer", "mediapipe.tasks.c", "pygrabber.dshow_graph", "glcontext.wgl", "moderngl.mgl"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["onnx"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VanishCam",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=str(icon_file),
)
collection = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="VanishCam")
