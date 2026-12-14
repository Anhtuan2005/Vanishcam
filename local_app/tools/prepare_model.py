"""Reproducible CPU export specialization: cap mask decoding at 20 detections.

No weights, class scores or NMS thresholds change. The first 20 detections match
the source's top 100. This bounds full-resolution mask work for the two-person MVP.
onnx is a setup/build dependency only, never needed by the frozen runtime.
"""
from pathlib import Path
import hashlib
import argparse

SOURCE_SHA256 = "99ee670820c4493aa13e20578b6a8e39781c319846dc41796a77765734beac5c"


def prepare(source, destination):
    import onnx
    from onnx import numpy_helper
    import numpy as np
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("Source checkpoint must be preserved")
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError("Unexpected source model checksum")
    model = onnx.load(str(source))
    changed = []
    for node in model.graph.node:
        if node.name in ("Constant_491", "/Constant_41"):
            value = numpy_helper.to_array(node.attribute[0].t)
            if value.size != 1 or value.item() != 100:
                raise ValueError("Unexpected top-k graph")
            node.attribute[0].t.CopyFrom(numpy_helper.from_array(np.array(20, dtype=np.int64)))
            changed.append(node.name)
    if len(changed) != 2:
        raise ValueError("Expected exactly two top-k constants")
    onnx.checker.check_model(model)
    onnx.save(model, str(destination))
    return hashlib.sha256(destination.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(prepare(args.source, args.output))
