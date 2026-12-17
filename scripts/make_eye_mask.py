"""Build a feathered eye mask from the base portrait's landmarks (1024 px).

The blink overlay only replaces the eyelids, never a whole band of the face:
two ellipses around the eye openings, blurred so the skin blends invisibly.
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compat_shim  # noqa: E402

compat_shim.install()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

SRC = Path(__file__).resolve().parent.parent / "assets" / "src" / "avatar_base.png"
OUT = Path(__file__).resolve().parent.parent / "assets" / "mask_eyes.png"


def main() -> None:
    warnings.filterwarnings("ignore")
    import torch

    torch._dynamo.config.suppress_errors = True
    import face_alignment

    fa = face_alignment.FaceAlignment(face_alignment.LandmarksType.TWO_D, device="cpu",
                                     flip_input=False)
    img = cv2.imread(str(SRC))
    pts = fa.get_landmarks(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    if not pts:
        raise SystemExit("no face in " + str(SRC))
    p = pts[0]

    h, w = img.shape[:2]
    mask = np.zeros((h, w), np.uint8)
    for a, b in ((36, 42), (42, 48)):
        eye = p[a:b]
        cx, cy = eye.mean(axis=0)
        ew = float(eye[:, 0].max() - eye[:, 0].min())
        eh = float(eye[:, 1].max() - eye[:, 1].min())
        rx = int(round(ew * 0.62))
        ry = int(round(max(eh * 1.35, ew * 0.42)))
        cv2.ellipse(mask, (int(cx), int(round(cy - eh * 0.10))), (rx, ry), 0, 0, 360, 255, -1)
        print(f"Eye {a}-{b-1}: center ({cx:.1f},{cy:.1f}) width {ew:.1f} height {eh:.1f}"
              f" -> Ellipse {rx}x{ry}")

    mask = cv2.GaussianBlur(mask, (0, 0), 11)
    cv2.imwrite(str(OUT), mask)
    print("written", OUT, OUT.stat().st_size, "Bytes")


if __name__ == "__main__":
    main()
