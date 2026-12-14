"""Pinned instance model, verified locally. Downloads are an explicit setup action."""
from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

MODEL_PATH = Path(__file__).resolve().parent / "models" / "rtmdet-ins_tiny_640x640_top20.onnx"
MODEL_SHA256 = "f89c40402f182268861b354425a3321b9e2cdcf377b7e400c9d1774724885e33"
SOURCE_SHA256 = "99ee670820c4493aa13e20578b6a8e39781c319846dc41796a77765734beac5c"
MODEL_REVISION = "e5218e8d47d7c50077f27f9893a28e0ef2ad5656"
MODEL_URL = ("https://huggingface.co/tori29umai/rtmdet-ins-onnx-person-masks/resolve/"
             f"{MODEL_REVISION}/models/tiny/rtmdet-ins_tiny_640x640.onnx")


def verify_model(path: Path = MODEL_PATH, expected=MODEL_SHA256) -> None:
    if not path.is_file():
        raise RuntimeError("Thiếu model chọn người. Chạy SETUP_MODELS.bat rồi thử lại.")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected:
        raise RuntimeError("Model chọn người bị hỏng. Khôi phục model bằng SETUP_MODELS.bat.")


def install_model(path: Path = MODEL_PATH) -> None:
    if path.is_file():
        verify_model(path)
        install_notices(path.parent)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    source = path.parent / "rtmdet-ins_tiny_640x640.onnx"
    partial = source.with_suffix(".part")
    try:
        if not source.exists():
            with urllib.request.urlopen(MODEL_URL, timeout=60) as response, partial.open("wb") as output:
                while chunk := response.read(256 * 1024):
                    output.write(chunk)
            verify_model(partial, SOURCE_SHA256)
            partial.replace(source)
        verify_model(source, SOURCE_SHA256)
        try:
            from .tools.prepare_model import prepare
        except ImportError:
            from tools.prepare_model import prepare
        prepare(source, path)
        verify_model(path)
        install_notices(path.parent)
    finally:
        partial.unlink(missing_ok=True)


def install_notices(directory):
    base = f"https://huggingface.co/tori29umai/rtmdet-ins-onnx-person-masks/resolve/{MODEL_REVISION}/"
    for remote, local in (("LICENSE", "RTMDet-LICENSE.txt"), ("NOTICE.md", "RTMDet-NOTICE.md")):
        destination = directory / local
        if not destination.exists():
            with urllib.request.urlopen(base + remote, timeout=30) as response:
                data = response.read(100_000)
            destination.write_bytes(data)
