"""Clamp face-detection boxes to the image bounds for SadTalker.

SadTalker's Preprocesser uses a RetinaFace box directly as a slice without
clipping it. Dynamic browser references can have the forehead above the
canvas (negative y1), which made the crop empty and OpenCV fail with
``!ssize.empty()`` in ``cv2.resize``. The wrapper keeps the detector's output
but clamps the four coordinates to the actual RGB image.
"""
from __future__ import annotations

import numpy as np


def install() -> None:
    from facexlib.detection import retinaface

    original = retinaface.RetinaFace.detect_faces
    if getattr(original, "_nora_bounds_clamped", False):
        return

    def detect_faces(self, image, conf_threshold=0.8, nms_threshold=0.4, use_origin_size=True):
        dets = original(self, image, conf_threshold, nms_threshold, use_origin_size)
        if dets is None or len(dets) == 0:
            return dets
        try:
            arr = np.asarray(image)
            h, w = arr.shape[:2]
            out = np.array(dets, dtype=np.float32, copy=True)
            out[:, 0] = np.clip(out[:, 0], 0.0, max(0.0, w - 1.0))
            out[:, 1] = np.clip(out[:, 1], 0.0, max(0.0, h - 1.0))
            out[:, 2] = np.clip(out[:, 2], 1.0, float(w))
            out[:, 3] = np.clip(out[:, 3], 1.0, float(h))
            # A detection outside the image is not usable as a crop.
            keep = (out[:, 2] > out[:, 0]) & (out[:, 3] > out[:, 1])
            return out[keep]
        except Exception:  # keep upstream behaviour if a non-array image was passed
            return dets

    detect_faces._nora_bounds_clamped = True
    retinaface.RetinaFace.detect_faces = detect_faces
