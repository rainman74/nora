"""Classify the supplied portrait variants by eye and mouth openness."""

from __future__ import annotations

import shutil
import sys
import warnings
from pathlib import Path
from nora_paths import APPPATH  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compat_shim  # noqa: E402

compat_shim.install()

import cv2  # noqa: E402
import numpy as np  # noqa: E402

BASE = APPPATH / "Hermes" / "data" / "cache" / "documents" / "native-inputs"
SRC = Path(__file__).resolve().parent.parent / "assets" / "src"
FILES = [
    ("a", "8d6f889cc4b6752bdd73fb8786b78b45142d338a73dac068f116b135248e2ffe/img_ad15ab988f5d.jpg"),
    ("b", "ba139da4f52ce0ec3478d36a5cf79fcdf0881a14467d9f60f07afa2449a083f5/img_7362fa600e97.jpg"),
    ("c", "df6afa094ad3a4fcc23e0601f993c07cd6c64122a6b2339144a99df5f0a42040/img_50f5d48a753f.jpg"),
    ("d", "145f44a0bb827387e1bd1420085011be2b8bba20c1c8ff5518e3334be27139da/img_008df44c0dcd.jpg"),
    ("e", "08a22d126b3b1d09c2946a24eb4ede7fb245856e428d518008b9802cac9cb21a/img_82a481b5aed5.jpg"),
]


def main() -> None:
    warnings.filterwarnings("ignore")
    import torch

    torch._dynamo.config.suppress_errors = True
    import face_alignment

    fa = face_alignment.FaceAlignment(face_alignment.LandmarksType.TWO_D, device="cpu",
                                      flip_input=False)
    SRC.mkdir(parents=True, exist_ok=True)
    for tag, rel in FILES:
        path = BASE / rel
        img = cv2.imread(str(path))
        if img is None:
            print(tag, "UNREADABLE", path)
            continue
        h, w = img.shape[:2]
        pts = fa.get_landmarks(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        if not pts:
            print(tag, "no face", f"{w}x{h}")
            continue
        p = pts[0]
        fh = p[:, 1].max() - p[:, 1].min()
        # inner lips: 62/66 (upper/lower middle)
        mouth_gap = abs(p[66][1] - p[62][1]) / fh
        mouth_width = (p[54][0] - p[48][0]) / fh
        # eye opening: 37-41 and 43-47
        eye_l = abs(p[41][1] - p[37][1]) / fh
        eye_r = abs(p[47][1] - p[43][1]) / fh
        print(f"{tag}  {w}x{h}  Mouth gap {mouth_gap:.4f}  Mouth width {mouth_width:.3f}  "
              f"Eyes {eye_l:.4f}/{eye_r:.4f}")
        cv2.imwrite(str(SRC / f"incoming_{tag}.png"), cv2.resize(img, (1024, 1024),
                                                                interpolation=cv2.INTER_LANCZOS4))
    print("copied to", SRC)


if __name__ == "__main__":
    main()
