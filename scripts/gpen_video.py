"""Restore the SadTalker face with GPEN-BFR-512, frame by frame.

SadTalker's own GFPGAN enhancer costs about 0.37 s per frame (62 s for a 6.8 s
clip). The same GPEN-512 we use for the live mouth needs ~0.08 s per frame and
keeps the face consistent between live and video mode.

    venv\\Scripts\\python.exe scripts\\gpen_video.py in.mp4 out.mp4

Reads the face box from logs\\boxes.json (1024 px portrait coordinates) and
scales it to the video. Writes a video without audio; the server muxes it.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from nora_paths import enable_tensorrt, ffmpeg_path  # noqa: E402
from hide_windows import install as _hide_windows  # noqa: E402

_hide_windows()

import cv2
import numpy as np
import onnxruntime

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "models" / "gpen" / "GPEN-BFR-512.onnx"
TRT_CACHE = ROOT / "models" / "trt" / "cache" / "gpen"
BLEND = 0.78


def main() -> None:
    global MODEL, BLEND
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--model", default=str(MODEL))
    ap.add_argument("--blend", type=float, default=BLEND)
    ap.add_argument("--fidelity", type=float, default=0.9)
    ap.add_argument("--trt-fp32", action="store_true")
    ap.add_argument("--box", nargs=4, type=int, default=None,
                    help="face box x y w h for a job-specific reference")
    ap.add_argument("--box-width", type=int, default=1024,
                    help="coordinate width the box refers to")
    a = ap.parse_args()
    MODEL = Path(a.model)
    BLEND = a.blend
    src = Path(a.src)
    dst = Path(a.dst)
    if a.box:
        bx, by, bw, bh = a.box
        box_width = a.box_width
    else:
        boxes = json.loads((ROOT / "logs" / "boxes.json").read_text(encoding="utf-8"))
        bx, by, bw, bh = boxes["box"]
        box_width = 1024

    TRT_CACHE.mkdir(parents=True, exist_ok=True)
    enable_tensorrt()
    providers = [("TensorrtExecutionProvider", {
        "trt_fp16_enable": not a.trt_fp32,
        "trt_engine_cache_enable": True,
        "trt_engine_cache_path": str(TRT_CACHE),
        "trt_timing_cache_enable": True,
    }), "CUDAExecutionProvider", "CPUExecutionProvider"]
    try:
        sess = onnxruntime.InferenceSession(str(MODEL), providers=providers)
    except Exception:  # noqa: BLE001
        sess = onnxruntime.InferenceSession(
            str(MODEL), providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
    inputs = list(sess.get_inputs())
    img_in = next((i for i in inputs if len(i.shape) == 4), inputs[0])
    inp = img_in.name
    size = int(img_in.shape[2] or 512)
    dtype = np.float16 if "float16" in str(img_in.type) else np.float32
    w_in = next((i for i in inputs if i.name == "w"), None)
    w_dtype = np.float64 if w_in is not None and "double" in str(w_in.type) else np.float32
    w_feed = {w_in.name: np.array([a.fidelity], dtype=w_dtype)} if w_in is not None else {}
    print(f"{MODEL.name}: {sess.get_providers()[0]}, input {dtype.__name__} {size}"
          + (f", fidelity {a.fidelity}" if w_in is not None else ""), flush=True)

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

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out = cv2.VideoWriter(str(dst), fourcc, fps, (w, h))
    t0 = time.perf_counter()
    n = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        crop = frame[y0:y1, x0:x1]
        resized = cv2.resize(crop, (size, size), interpolation=cv2.INTER_CUBIC)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 127.5 - 1.0
        blob = np.transpose(rgb, (2, 0, 1))[None, ...].astype(dtype)
        res = sess.run(None, {inp: blob, **w_feed})[0]
        res = np.asarray(res, dtype=np.float32)
        g = np.clip((res[0].transpose(1, 2, 0) + 1.0) / 2.0 * 255.0, 0, 255).astype(np.uint8)
        g = cv2.cvtColor(g, cv2.COLOR_RGB2BGR)
        g = cv2.resize(g, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LANCZOS4)
        raw_big = cv2.resize(crop, (x1 - x0, y1 - y0), interpolation=cv2.INTER_LANCZOS4)
        blended = (g.astype(np.float32) * BLEND + raw_big.astype(np.float32) * (1 - BLEND))
        blended = np.clip(blended, 0, 255)
        frame[y0:y1, x0:x1] = (blended * mask + raw_big.astype(np.float32) * (1 - mask)).astype(np.uint8)
        out.write(frame)
        n += 1
    cap.release()
    out.release()
    # VideoWriter drops audio: bring the original soundtrack back
    ffmpeg = ffmpeg_path()
    if ffmpeg:
        tmp = dst.with_name(dst.stem + "_mux.mp4")
        import subprocess

        subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(dst), "-i", str(src),
                        "-map", "0:v", "-map", "1:a?", "-c:v", "copy", "-c:a", "copy",
                        str(tmp)], check=False,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if tmp.exists() and tmp.stat().st_size > 10000:
            tmp.replace(dst)
    print(f"{n} frames in {time.perf_counter()-t0:.1f}s -> {(time.perf_counter()-t0)/max(1,n)*1000:.0f} ms/frame")


if __name__ == "__main__":
    main()
