"""Restore the video face with GFPGAN, frame by frame.

Same restorer and settings as the live worker (GFPGANer, weight 0.8, input crop
resized to 320 px). Used by the video mode for enhancer profiles of type
`gfpgan`, for both SadTalker and LatentSync output.

    venv\\Scripts\\python.exe scripts\\gfpgan_video.py in.mp4 out.mp4

Reads the face box from logs\\boxes.json (1024 px portrait coordinates) and
scales it to the video. Writes a video without audio; the soundtrack is muxed
back from the source afterwards.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from nora_paths import ffmpeg_path, gfpgan_weights_root  # noqa: E402
from hide_windows import install as _hide_windows  # noqa: E402

_hide_windows()

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import compat_shim  # noqa: E402

compat_shim.install()
from gfpgan import GFPGANer  # noqa: E402

MODEL = ROOT / "models" / "gfpgan" / "GFPGANv1.4.pth"
WEIGHT = 0.8
BLEND = 1.0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--model", default=str(MODEL))
    ap.add_argument("--weight", type=float, default=WEIGHT)
    ap.add_argument("--blend", type=float, default=BLEND)
    ap.add_argument("--box", nargs=4, type=int, default=None,
                    help="face box x y w h for a job-specific reference")
    ap.add_argument("--box-width", type=int, default=1024,
                    help="coordinate width the box refers to")
    a = ap.parse_args()
    src = Path(a.src)
    dst = Path(a.dst)

    if a.box:
        bx, by, bw, bh = a.box
        box_width = a.box_width
    else:
        boxes = json.loads((ROOT / "logs" / "boxes.json").read_text(encoding="utf-8"))
        bx, by, bw, bh = boxes["box"]
        box_width = 1024

    with gfpgan_weights_root():
        restorer = GFPGANer(model_path=a.model, upscale=2, arch="clean",
                            channel_multiplier=2, bg_upsampler=None, device="cuda")

    cap = cv2.VideoCapture(str(src))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    s = w / float(box_width)
    x0, y0 = int(bx * s), int(by * s)
    x1, y1 = int((bx + bw) * s), int((by + bh) * s)
    x0, x1 = max(0, min(w - 1, x0)), max(1, min(w, x1))
    y0, y1 = max(0, min(h - 1, y0)), max(1, min(h, y1))
    # soft ellipse so the restored patch does not show a rectangular seam
    yy, xx = np.mgrid[0:y1 - y0, 0:x1 - x0].astype(np.float32)
    cx, cy = (x1 - x0) / 2, (y1 - y0) / 2
    rx, ry = (x1 - x0) / 2 * 0.95, (y1 - y0) / 2 * 0.95
    dist = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
    mask = np.clip(1.6 - dist * 1.2, 0, 1)[..., None].astype(np.float32)

    out = cv2.VideoWriter(str(dst), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    t0 = time.perf_counter()
    n = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        crop = frame[y0:y1, x0:x1]
        big = cv2.resize(crop, (320, 320), interpolation=cv2.INTER_LANCZOS4)
        try:
            _, restored_faces, _ = restorer.enhance(
                big, has_aligned=True, only_center_face=True, paste_back=False,
                weight=a.weight)
            restored = restored_faces[0] if restored_faces else big
        except Exception:  # noqa: BLE001
            restored = big
        g = cv2.resize(restored, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LANCZOS4)
        raw_big = crop.astype(np.float32)
        blended = np.clip(g.astype(np.float32) * a.blend + raw_big * (1.0 - a.blend), 0, 255)
        frame[y0:y1, x0:x1] = (blended * mask + raw_big * (1 - mask)).astype(np.uint8)
        out.write(frame)
        n += 1
    cap.release()
    out.release()

    # VideoWriter drops audio: bring the original soundtrack back
    ffmpeg = ffmpeg_path()
    if ffmpeg:
        tmp = dst.with_name(dst.stem + "_mux.mp4")
        subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(dst), "-i", str(src),
                        "-map", "0:v", "-map", "1:a?", "-c:v", "copy", "-c:a", "copy",
                        str(tmp)], check=False,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if tmp.exists() and tmp.stat().st_size > 10000:
            tmp.replace(dst)
    print(f"{n} frames in {time.perf_counter()-t0:.1f}s -> {(time.perf_counter()-t0)/max(1,n)*1000:.0f} ms/frame")


if __name__ == "__main__":
    main()
