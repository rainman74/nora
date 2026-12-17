"""Shared Wav2Lip-256 ONNX a_alpha helpers for worker and installer.

The exported model contains a scalar Constant that feeds the audio/face fusion
Mul node.  Changing a_alpha must alter only that constant; other scalar
constants (if a future export adds them) are unrelated model parameters.
"""

from __future__ import annotations

from pathlib import Path


def _alpha_node(model):
    """Return (node, scalar_value) for the a_alpha Constant, or None."""
    from onnx import numpy_helper

    candidates = []
    for node in model.graph.node:
        if node.op_type != "Constant":
            continue
        attr = next((a for a in node.attribute if a.name == "value" and a.t is not None), None)
        if attr is None:
            continue
        value = numpy_helper.to_array(attr.t)
        if value.size == 1:
            candidates.append((node, value))

    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    def score(item):
        node, _value = item
        consumers = [c for c in model.graph.node if any(i in c.input for i in node.output)]
        points = 0
        for consumer in consumers:
            if consumer.op_type != "Mul":
                continue
            points += 2
            if "/model/Mul" in consumer.name:
                points += 3
            other = set(consumer.input) - set(node.output)
            if any("audio_encoder" in name for name in other):
                points += 2
        if node.name.endswith("/model/Constant"):
            points += 2
        return points

    best = max(candidates, key=score)
    if score(best) == 0:
        raise ValueError("cannot identify the a_alpha Constant unambiguously")
    return best


def alpha_constant(onnx_path: Path) -> float | None:
    """Read the baked a_alpha scalar, or None when the model has none."""
    import onnx

    model = onnx.load(str(onnx_path))
    found = _alpha_node(model)
    if found is None:
        return None
    return float(found[1].item())


def patch_alpha(src: Path, value: float, dst: Path) -> float:
    """Write a copy of src with only its a_alpha Constant changed; return the old value."""
    import numpy as np
    import onnx
    from onnx import numpy_helper

    model = onnx.load(str(src))
    found = _alpha_node(model)
    if found is None:
        raise ValueError(f"no a_alpha Constant found in {Path(src).name}")
    node, old = found
    attr = next(a for a in node.attribute if a.name == "value" and a.t is not None)
    attr.t.CopyFrom(numpy_helper.from_array(np.array(value, dtype=np.float32)))
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    onnx.save(model, str(dst))
    return float(old.item())
