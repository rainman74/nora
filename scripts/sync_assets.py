"""Mirror the PNG sources in assets/src to the JPEGs the browser loads."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "src"
OUT = ROOT / "assets"

MAP = {
    "avatar_base.png": "avatar_base.jpg",
    "avatar_blink.png": "avatar_blink.jpg",
    "avatar_mouth_open.png": "avatar_mouth_open.jpg",
    "avatar_mouth_half.png": "avatar_mouth_half.jpg",
    "avatar_mouth_wide.png": "avatar_mouth_wide.jpg",
}


def main() -> None:
    for src_name, dst_name in MAP.items():
        path = SRC / src_name
        if not path.exists():
            # a missing state simply reuses the open mouth, so the browser never
            # asks for a file that is not there
            fallback = SRC / ("avatar_mouth_open.png" if "mouth" in src_name else "avatar_base.png")
            print(f"missing {src_name}, fallback {fallback.name}")
            path = fallback
        img = cv2.imread(str(path))
        if img is None:
            print("unreadable", src_name)
            continue
        if img.shape[0] != 1024 or img.shape[1] != 1024:
            img = cv2.resize(img, (1024, 1024), interpolation=cv2.INTER_LANCZOS4)
        cv2.imwrite(str(OUT / dst_name), img, [cv2.IMWRITE_JPEG_QUALITY, 94])
        sharp = cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
        print(f"{src_name} -> {dst_name}  sharpness {sharp:.0f}")
    cv2.imwrite(str(OUT / "avatar_src.jpg"),
                cv2.imread(str(SRC / "avatar_base.png")), [cv2.IMWRITE_JPEG_QUALITY, 94])


if __name__ == "__main__":
    main()
