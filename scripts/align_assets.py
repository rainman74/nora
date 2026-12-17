"""Check (and only if needed, correct) the registration of the variants.

Do **not** align on landmark eye centres: when an eye is closed the detector
collapses the eye contour to the lid line, so ``avatar_blink`` looked 10 px off even
though the delivered frames were pixel-exact. That false offset was baked into
the image and made the eyes jump on every blink.

Registration is measured on the pixels instead: phase correlation of the eye
band (or the whole face) against avatar_base. A shift below the threshold is left
alone; only a real displacement is corrected, and only by translation.

    venv\\Scripts\\python.exe scripts\\align_assets.py [--force]
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

SRC = Path(__file__).resolve().parent.parent / "assets" / "src"
BASE = "avatar_base.png"
NAMES = ["avatar_blink.png", "avatar_mouth_half.png", "avatar_mouth_open.png", "avatar_mouth_wide.png"]
REGION = (slice(300, 500), slice(300, 730))   # eye band, 1024 px coordinates
THRESHOLD = 1.5                                # px; below this nothing is touched


def shift(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float]:
    """Translation (dx, dy) that moves b onto a inside the eye band."""
    ga = a[REGION].astype(np.float32)
    gb = b[REGION].astype(np.float32)
    ga -= ga.mean()
    gb -= gb.mean()
    win = cv2.createHanningWindow((ga.shape[1], ga.shape[0]), cv2.CV_32F)
    (dx, dy), resp = cv2.phaseCorrelate(ga, gb, win)
    return float(dx), float(dy), float(resp)


def main() -> None:
    force = "--force" in sys.argv
    base = cv2.imread(str(SRC / BASE), cv2.IMREAD_GRAYSCALE)
    if base is None:
        raise SystemExit("missing " + BASE)
    for name in NAMES:
        path = SRC / name
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            print(name, "unreadable")
            continue
        dx, dy, resp = shift(base, img)
        big = abs(dx) > THRESHOLD or abs(dy) > THRESHOLD
        print(f"{name:22s} offset dx {dx:+6.2f} dy {dy:+6.2f} px (correlation {resp:.2f})"
              + ("  -> correcting" if (big or force) else "  -> aligned, unchanged"))
        if not (big or force):
            continue
        m = np.array([[1.0, 0.0, -dx], [0.0, 1.0, -dy]], dtype=np.float64)
        out = cv2.warpAffine(img, m, (img.shape[1], img.shape[0]),
                             flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        cv2.imwrite(str(path), out)


if __name__ == "__main__":
    main()
