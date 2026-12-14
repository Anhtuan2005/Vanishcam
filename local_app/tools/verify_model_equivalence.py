"""Compare CPU specialization to the pinned source on user-supplied local test images."""
import argparse
from pathlib import Path
import sys
import cv2
import numpy as np
import onnxruntime as ort

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from local_app.model_assets import MODEL_PATH, SOURCE_SHA256, verify_model
from local_app.person_instances import preprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="*", type=Path)
    args = parser.parse_args()
    source = MODEL_PATH.parent / "rtmdet-ins_tiny_640x640.onnx"
    verify_model(source, SOURCE_SHA256)
    verify_model()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    sessions = [ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"]) for path in (source, MODEL_PATH)]
    frames = [np.zeros((540, 960, 3), np.uint8)]
    for path in args.images:
        frame = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            parser.error(f"Unreadable image: {path}")
        frames.append(frame)
    for frame in frames:
        tensor, *_ = preprocess(frame)
        expected = sessions[0].run(None, {sessions[0].get_inputs()[0].name: tensor})
        actual = sessions[1].run(None, {sessions[1].get_inputs()[0].name: tensor})
        for original, specialized in zip(expected, actual):
            np.testing.assert_allclose(specialized, original[:, :specialized.shape[1]], atol=1e-5, rtol=1e-5)
    print(f"Source / top-20 detection, label and mask equivalence passed on {len(frames)} inputs.")


if __name__ == "__main__":
    main()
