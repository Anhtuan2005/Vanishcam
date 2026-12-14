"""Local measurements, no video recording. Use --image for repeatable real-image input."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
from pathlib import Path
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from local_app.person_instances import InstanceSegmenter
from local_app.diagnostics import Diagnostics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--iterations", type=int, default=60)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not 1 <= args.iterations <= 10000 or not 1 <= args.threads <= 32:
        parser.error("Use 1..10000 iterations and 1..32 threads")
    if args.image:
        frame = cv2.imdecode(np.fromfile(str(args.image), np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            parser.error("Image is unreadable")
        frame = cv2.resize(frame, (960, 540))
    else:
        frame = np.zeros((540, 960, 3), np.uint8)
    detector = InstanceSegmenter(threads=args.threads)
    metrics = Diagnostics()
    try:
        for _ in range(3):
            detector.detect(frame)
        for _ in range(args.iterations):
            started = time.perf_counter()
            people = detector.detect(frame)
            metrics.record("instance", time.perf_counter() - started)
            metrics.frame()
    finally:
        detector.close()
    report = {"source": "local_image" if args.image else "synthetic_black",
        "resolution": [960, 540], "threads": args.threads, "iterations": args.iterations,
        "detected_people": len(people), "platform": platform.platform(),
        "python": platform.python_version(), "onnxruntime": importlib.metadata.version("onnxruntime"),
        "metrics": metrics.summary(),
        "scope": "Instance inference only. Not capture, gestures, rendering, virtual output or Meet latency."}
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")


if __name__ == "__main__":
    main()
