"""RTMDet-Ins CPU adapter. Model output indices are not tracking identities."""
from __future__ import annotations

from dataclasses import dataclass
import cv2
import numpy as np

MEAN = np.float32([103.53, 116.28, 123.675])
INV_STD = 1 / np.float32([57.375, 57.12, 58.395])

try:
    from .model_assets import MODEL_PATH, verify_model
except ImportError:
    from model_assets import MODEL_PATH, verify_model


@dataclass
class PersonInstance:
    mask: np.ndarray
    box: tuple[int, int, int, int]
    score: float


def preprocess(frame: np.ndarray):
    h, w = frame.shape[:2]
    scale = min(640 / w, 640 / h)
    nw, nh = round(w * scale), round(h * scale)
    canvas = np.full((640, 640, 3), 114, np.uint8)
    canvas[:nh, :nw] = cv2.resize(frame, (nw, nh))
    tensor = canvas.astype(np.float32)
    tensor -= MEAN
    tensor *= INV_STD
    return np.ascontiguousarray(tensor.transpose(2, 0, 1)[None], dtype=np.float32), scale, nw, nh


def decode(dets, labels, masks, shape, scale, nw, nh, threshold=.30):
    h, w = shape[:2]
    dets, labels = dets[0], labels[0]
    masks = masks[0] if masks.ndim == 4 else masks
    candidates = []
    for i, (label, det) in enumerate(zip(labels, dets)):
        if int(label) != 0 or not np.isfinite(det).all() or det[4] < threshold:
            continue
        mask = cv2.resize(masks[i][:nh, :nw].astype(np.float32), (w, h))
        mask = np.clip(mask, 0, 1)
        if np.count_nonzero(mask > .5) < 32:
            continue
        x1, y1, x2, y2 = det[:4] / scale
        box = (int(np.clip(x1, 0, w - 1)), int(np.clip(y1, 0, h - 1)),
               int(np.clip(np.ceil(x2), 1, w)), int(np.clip(np.ceil(y2), 1, h)))
        if box[2] > box[0] and box[3] > box[1]:
            candidates.append(PersonInstance(mask, box, float(det[4])))
    kept = []
    for candidate in sorted(candidates, key=lambda p: -p.score):
        binary = candidate.mask > .5
        if any(np.count_nonzero(binary & (p.mask > .5)) /
               max(1, min(np.count_nonzero(binary), np.count_nonzero(p.mask > .5))) > .98
               and np.max(np.abs(np.asarray(candidate.box)-p.box)) < 4 for p in kept):
            continue
        kept.append(candidate)
    return kept


class InstanceSegmenter:
    def __init__(self, path=MODEL_PATH, threads=4, backend="auto"):
        verify_model(path)
        self.path = path
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.enable_mem_pattern = False
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.backend = "CPU"
        self.session = None
        if backend == "auto" and "DmlExecutionProvider" in ort.get_available_providers():
            # Probe once at startup, retain the fastest working adapter. Never
            # require CUDA or fail camera startup when a GPU/provider is absent.
            candidates = []
            import time
            probe = np.zeros((1, 3, 640, 640), np.float32)
            for device_id in (0, 1):
                try:
                    session = ort.InferenceSession(str(path), sess_options=options,
                        providers=[("DmlExecutionProvider", {"device_id": str(device_id)}), "CPUExecutionProvider"])
                    if session.get_providers()[0] != "DmlExecutionProvider":
                        continue
                    name = session.get_inputs()[0].name
                    session.run(None, {name: probe})
                    started = time.perf_counter()
                    session.run(None, {name: probe})
                    candidates.append((time.perf_counter()-started, device_id, session))
                except Exception:
                    pass
            if candidates:
                _, device_id, self.session = min(candidates, key=lambda item: item[0])
                self.backend = f"GPU DirectML {device_id}"
        if self.session is None:
            self.session = ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name
        self.capacity_limited = False

    def detect(self, frame):
        tensor, scale, nw, nh = preprocess(frame)
        try:
            dets, labels, masks = self.session.run(None, {self.input: tensor})
        except Exception:
            if self.backend.startswith("CPU"):
                raise
            # Device removal / driver reset: recover on CPU without changing targets.
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.intra_op_num_threads = 4
            self.session = ort.InferenceSession(str(self.path), sess_options=options, providers=["CPUExecutionProvider"])
            self.backend = "CPU (GPU đã ngắt)"
            dets, labels, masks = self.session.run(None, {self.input: tensor})
        self.capacity_limited = bool(dets.shape[1] >= 20 and dets[0, -1, 4] >= .30)
        return decode(dets, labels, masks, frame.shape, scale, nw, nh)

    def close(self):
        self.session = None
