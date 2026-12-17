"""Classify a folder of portrait frames by eye and mouth openness.

Prints one line per image (sorted by mouth gap) so the five roles - base, blink,
mouth_half, mouth_open, mouth_wide - can be assigned from measurements instead
of by eye.

    venv\\Scripts\\python.exe scripts\\classify_frames.py <folder>
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compat_shim  # noqa: E402

compat_shim.install()

import cv2  # noqa: E402

FOLDER = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "assets" / "src")


def main() -> None:
    warnings.filterwarnings("ignore")
    import torch

    torch._dynamo.config.suppress_errors = True
    import face_alignment

    fa = face_alignment.FaceAlignment(face_alignment.LandmarksType.TWO_D, device="cpu",
                                     flip_input=False)
    rows = []
    for path in sorted(FOLDER.glob("*.jp*g")) + sorted(FOLDER.glob("*.png")):
        img = cv2.imread(str(path))
        if img is None:
            continue
        pts = fa.get_landmarks(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        if not pts:
            print(f"{path.name:24s} no face")
            continue
        p = pts[0]
        fh = max(1.0, float(p[:, 1].max() - p[:, 1].min()))
        mouth_gap = abs(float(p[66][1]) - float(p[62][1])) / fh
        mouth_w = (float(p[54][0]) - float(p[48][0])) / fh
        eye_l = abs(float(p[41][1]) - float(p[37][1])) / fh
        eye_r = abs(float(p[47][1]) - float(p[43][1])) / fh
        eye_open = (eye_l + eye_r) / 2
        # second pair of metrics for a closed mouth: height of the inner lips
        lip_h = abs(float(p[62][1]) - float(p[66][1])) / fh
        rows.append((mouth_gap, path.name, img.shape[1], img.shape[0], eye_open, eye_l,
                     eye_r, mouth_w, lip_h))

    rows.sort()
    print(f"{'File':24s} {'BxH':>10s} {'Mouth gap':>9s} {'Mouth width':>10s} "
          f"{'Eyes':>7s} {'L':>7s} {'R':>7s}")
    for gap, name, w, h, eo, el, er, mw, _ in rows:
        print(f"{name:24s} {str(w)+'x'+str(h):>10s} {gap:9.4f} {mw:10.3f} "
              f"{eo:7.4f} {el:7.4f} {er:7.4f}")
    if rows:
        closed = min(rows, key=lambda r: r[4])
        print(f"\nEyes closed (blink): {closed[1]} (Eyes {closed[4]:.4f})")
        # Use eye openness only to identify the blink frame. All other frames
        # are the open-eye roles; their mouth gap decides the role order. A
        # fixed eye-open threshold would reject valid frames when the measured
        # eyelid distance is naturally a little smaller than the base image.
        open_eyes = [r for r in rows if r is not closed]
        if open_eyes:
            print(f"Eyes open: {', '.join(r[1] for r in open_eyes)}")
            print("Roles by mouth gap (small -> large): "
                  + ", ".join(r[1] for r in sorted(open_eyes)))


if __name__ == "__main__":
    main()
