"""Install the five supplied variants under their canonical names."""

from __future__ import annotations

import shutil
from pathlib import Path

import cv2

SRC = Path(__file__).resolve().parent.parent / "assets" / "src"

MAP = {
    "incoming_a.png": "avatar_base.png",
    "incoming_b.png": "avatar_blink.png",
    "incoming_c.png": "avatar_mouth_half.png",
    "incoming_d.png": "avatar_mouth_open.png",
    "incoming_e.png": "avatar_mouth_wide.png",
}


def main() -> None:
    rows = []
    for src_name, dst_name in MAP.items():
        src = SRC / src_name
        if not src.exists():
            print("missing", src_name)
            continue
        dst = SRC / dst_name
        if dst.exists():
            shutil.copy2(dst, dst.with_suffix(".prev.png"))
        shutil.copy2(src, dst)
        img = cv2.imread(str(dst))
        sharp = cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
        rows.append((dst_name, img.shape[1], img.shape[0], round(float(sharp), 1)))
    for name, w, h, sharp in rows:
        print(f"{name:22s} {w}x{h}  sharpness {sharp}")


if __name__ == "__main__":
    main()
