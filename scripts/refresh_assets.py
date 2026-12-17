"""Regenerate the client image set from the current sharp portrait."""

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
OUT = ROOT / "assets"


def eyes_closed(img: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Squeeze each eye patch vertically - a cheap but image-consistent blink."""
    out = img.copy()
    for idx in ([36, 37, 38, 39, 40, 41], [42, 43, 44, 45, 46, 47]):
        e = pts[idx]
        x1, y1 = int(e[:, 0].min()), int(e[:, 1].min())
        x2, y2 = int(e[:, 0].max()), int(e[:, 1].max())
        pad_x, pad_y = int((x2 - x1) * 0.15), int((y2 - y1) * 0.55)
        x1, x2 = max(0, x1 - pad_x), min(img.shape[1], x2 + pad_x)
        y1, y2 = max(0, y1 - pad_y), min(img.shape[0], y2 + pad_y)
        patch = img[y1:y2, x1:x2]
        if patch.size == 0:
            continue
        h, w = patch.shape[:2]
        squeezed = cv2.resize(patch, (w, max(3, int(h * 0.22))), interpolation=cv2.INTER_AREA)
        squeezed = cv2.resize(squeezed, (w, h), interpolation=cv2.INTER_LANCZOS4)
        mask = np.ones((h, w), np.float32)
        feather = max(2, int(min(h, w) * 0.18))
        mask[:feather, :] = np.linspace(0, 1, feather)[:, None]
        mask[-feather:, :] = np.linspace(1, 0, feather)[:, None]
        mask[:, :feather] *= np.linspace(0, 1, feather)[None, :]
        mask[:, -feather:] *= np.linspace(1, 0, feather)[None, :]
        m3 = np.repeat(mask[:, :, None], 3, axis=2)
        out[y1:y2, x1:x2] = (patch * (1 - m3) + squeezed * m3).astype(np.uint8)
    return out


def main() -> None:
    warnings.filterwarnings("ignore")
    import torch

    torch._dynamo.config.suppress_errors = True
    import face_alignment

    img = cv2.imread(str(SRC))
    print("source", img.shape)
    fa = face_alignment.FaceAlignment(face_alignment.LandmarksType.TWO_D,
                                      device="cpu", flip_input=False)
    pts = fa.get_landmarks(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))[0]

    base = cv2.resize(img, (1024, 1024), interpolation=cv2.INTER_LANCZOS4)
    cv2.imwrite(str(OUT / "avatar_base.jpg"), base, [cv2.IMWRITE_JPEG_QUALITY, 92])
    cv2.imwrite(str(OUT / "avatar_src.jpg"), base, [cv2.IMWRITE_JPEG_QUALITY, 92])

    blink = eyes_closed(base, pts)
    cv2.imwrite(str(OUT / "avatar_blink.jpg"), blink, [cv2.IMWRITE_JPEG_QUALITY, 92])

    for name in ("avatar_mouth_open.jpg", "avatar_mouth_half.jpg", "avatar_mouth_wide.jpg"):
        cv2.imwrite(str(OUT / name), base, [cv2.IMWRITE_JPEG_QUALITY, 92])
        print("written", name, "(closed mouth = base, patch takes over while speaking)")

    print("base/blink regenerated, base sharpness",
          round(cv2.Laplacian(cv2.cvtColor(base, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var(), 1))


if __name__ == "__main__":
    main()
