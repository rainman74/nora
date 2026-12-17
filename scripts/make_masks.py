"""Build the feathered eye and mouth masks from the base portrait's landmarks.

All geometry comes from the 68-point landmarks of assets\\src\\avatar_base.png
(1024 px), so the masks follow the actual face instead of fixed fractions of
the canvas. The mouth mask is centred on the same mouth rectangle the live
worker uses (PATCH in logs\\boxes.json); the old 900-px fixed ellipses were
slightly off-centre ("schief") on the current portrait.

    venv\\Scripts\\python.exe scripts\\make_masks.py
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

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "src" / "avatar_base.png"
OUT_EYES = ROOT / "assets" / "mask_eyes.png"
OUT_MOUTH = ROOT / "assets" / "mask_mouth.png"


def main() -> None:
    warnings.filterwarnings("ignore")
    import torch

    torch._dynamo.config.suppress_errors = True
    import face_alignment

    img = cv2.imread(str(SRC))
    if img is None:
        raise SystemExit("missing " + str(SRC))
    h, w = img.shape[:2]
    fa = face_alignment.FaceAlignment(face_alignment.LandmarksType.TWO_D,
                                      device="cpu", flip_input=False)
    pts = fa.get_landmarks(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    if not pts:
        raise SystemExit("no face in " + str(SRC))
    p = pts[0]

    # --- eye mask: two soft ellipses around the eye openings -------------
    eyes = np.zeros((h, w), np.uint8)
    for a, b in ((36, 42), (42, 48)):
        eye = p[a:b]
        cx, cy = eye.mean(axis=0)
        ew = float(eye[:, 0].max() - eye[:, 0].min())
        eh = float(eye[:, 1].max() - eye[:, 1].min())
        rx = int(round(ew * 0.62))
        ry = int(round(max(eh * 1.35, ew * 0.42)))
        cv2.ellipse(eyes, (int(round(cx)), int(round(cy - eh * 0.10))),
                    (rx, ry), 0, 0, 360, 255, -1)
        print(f"Eye {a}-{b - 1}: center ({cx:.1f},{cy:.1f}) width {ew:.1f} height {eh:.1f}"
              f" -> Ellipse {rx}x{ry}")
    eyes = cv2.GaussianBlur(eyes, (0, 0), 11)

    # --- mouth mask: ellipse around the outer lips, scaled with the mouth -
    m = p[48:60]
    mx1, my1, mx2, my2 = m[:, 0].min(), m[:, 1].min(), m[:, 0].max(), m[:, 1].max()
    mw, mh = float(mx2 - mx1), float(my2 - my1)
    mcx, mcy = float((mx1 + mx2) / 2.0), float((my1 + my2) / 2.0)
    rx = int(round(mw * 0.78))
    ry = int(round(mh * 1.18))
    mouth = np.zeros((h, w), np.uint8)
    cv2.ellipse(mouth, (int(round(mcx)), int(round(mcy))), (rx, ry), 0, 0, 360, 255, -1)
    mouth = cv2.GaussianBlur(mouth, (0, 0), 18)
    print(f"Mouth: center ({mcx:.1f},{mcy:.1f}) width {mw:.1f} height {mh:.1f}"
          f" -> Ellipse {rx}x{ry}")

    cv2.imwrite(str(OUT_EYES), eyes)
    cv2.imwrite(str(OUT_MOUTH), mouth)
    print("written", OUT_EYES.name, OUT_EYES.stat().st_size, "Bytes,",
          OUT_MOUTH.name, OUT_MOUTH.stat().st_size, "Bytes")


if __name__ == "__main__":
    main()
