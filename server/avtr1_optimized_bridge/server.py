"""AVTR-1 optimized bridge: isolated render endpoint for Nora's avtr1-optimized profile.

Runs in the Linux pixi environment under WSL2.  The upstream AVTR-1 API is a
chunk-streaming endpoint; Nora's video pipeline needs the same simple
WAV + reference -> MP4 contract as the SadTalker worker.  This bridge keeps
the AVTR-1 pipeline loaded in one process and renders one job at a time.

Run from the AVTR-1 repo checkout:
    pixi run python /mnt/d/Apps/nora/server/avtr1_bridge/server.py
"""

from __future__ import annotations

import gc
import hashlib
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

import cv2
import imageio_ffmpeg
import numpy as np
import soundfile as sf
import soxr
import torch
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

ROOT = Path(os.path.abspath(__file__)).parents[2]
if os.name == "nt":
    AVTR1_REPO = ROOT / "server" / "avtr-1-win"
    os.environ.setdefault("AVTR1_LOCAL_STORAGE", str(AVTR1_REPO / "artifacts"))
    os.environ.setdefault("AVTR1_ENGINE_BUNDLE", "sm86")
    os.environ.setdefault("XDG_CACHE_HOME", str(AVTR1_REPO / ".cache"))
    os.environ.setdefault("HF_HOME", str(AVTR1_REPO / ".cache" / "huggingface"))
    # Make the shared venv's TensorRT/CUDA-13/cuDNN DLLs discoverable before
    # onnxruntime-gpu creates its CUDA execution provider.
    scripts_dir = str(ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import nora_paths  # noqa: PLC0415
        nora_paths.enable_tensorrt()
        # onnxruntime-gpu 1.32 probes the plugin-EP registry before using the
        # built-in CUDAExecutionProvider and logs a spurious "No registered
        # plugin EP device" warning on Windows. Sessions still report CUDA as
        # their active provider; keep the bridge log focused on real errors.
        import onnxruntime as ort  # noqa: PLC0415
        ort.set_default_logger_severity(3)  # ERROR only
    except Exception:
        pass
else:
    os.environ.setdefault("AVTR1_LOCAL_STORAGE", str(ROOT / "models" / "avtr-1"))
    # Caches are part of the AVTR runtime tree under the Nora folder, not ~/.cache.
    os.environ.setdefault("XDG_CACHE_HOME", str(ROOT / "server" / "avtr-1" / ".cache"))
    os.environ.setdefault("HF_HOME", str(ROOT / "server" / "avtr-1" / ".cache" / "huggingface"))

from avtr1_renderer.avatar_loader import AvatarLoader  # noqa: E402
from avtr1_renderer.pipeline import Pipeline  # noqa: E402
from avtr1_renderer.types import Chunk, RenderOptions  # noqa: E402

SAMPLE_RATE = 16_000
SOURCE_FPS = 25
DEFAULT_FPS = 25
CACHE_DIR = Path(os.environ.get(
    "AVTR1_BRIDGE_CACHE",
    str(ROOT / "server" / ("avtr-1-win" if os.name == "nt" else "avtr-1") / ".cache" / "bridge-optimized"),
))
CACHE_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Nora AVTR-1 optimized bridge")
_RENDER_LOCK = threading.Lock()
_STATE: dict = {"pipeline": None, "loader": None, "out_size": None, "avatars": {}}
_PROGRESS: dict[str, dict] = {}
_PROGRESS_LOCK = threading.Lock()
_CANCEL: set[str] = set()
_PROGRESS_TTL_S = 3600.0
_PROGRESS_MAX = 200


class GenerateRequest(BaseModel):
    wav: str
    out: str
    reference: str
    background: str = "plain_white"
    job_id: Optional[str] = None
    fps: Optional[int] = None


class WarmRequest(BaseModel):
    width: int = 900
    height: int = 900
    reference: Optional[str] = None


def _to_wsl_path(value: str) -> Path:
    """"D:\\Apps\\..." and "/mnt/d/..." are both accepted from Windows."""
    if os.name == "nt":
        return Path(value)
    if value.startswith("/"):
        return Path(value)
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", value)
    if m:
        return Path("/mnt") / m.group(1).lower() / m.group(2).replace("\\", "/")
    return Path(value)


def _to_windows_path(path: Path) -> str:
    s = str(path)
    m = re.match(r"^/mnt/([A-Za-z])/(.*)$", s)
    if m:
        return m.group(1).upper() + ":\\" + m.group(2).replace("/", "\\")
    return s


def _prune_progress_locked(now: float | None = None) -> None:
    """Drop old bridge progress entries; active renders refresh 'updated' (V5)."""
    current = time.time() if now is None else now
    cutoff = current - _PROGRESS_TTL_S
    for key, item in list(_PROGRESS.items()):
        if float(item.get("updated") or 0) < cutoff:
            _PROGRESS.pop(key, None)
    if len(_PROGRESS) > _PROGRESS_MAX:
        oldest = sorted(_PROGRESS, key=lambda key: float(_PROGRESS[key].get("updated") or 0))
        for key in oldest[:len(_PROGRESS) - _PROGRESS_MAX]:
            _PROGRESS.pop(key, None)


def _set_progress(job_id: str, value: int, stage: str) -> None:
    with _PROGRESS_LOCK:
        old = _PROGRESS.get(job_id, {})
        _PROGRESS[job_id] = {
            "progress": max(0, min(100, int(value))),
            "stage": stage,
            "error": old.get("error"),
            "updated": time.time(),
        }
        _prune_progress_locked()


def _cancelled(job_id: str) -> bool:
    with _PROGRESS_LOCK:
        return job_id in _CANCEL


def _raise_if_cancelled(job_id: str) -> None:
    if _cancelled(job_id):
        raise RuntimeError("cancelled by newer video request")


def _clear_cancel(job_id: str) -> None:
    with _PROGRESS_LOCK:
        _CANCEL.discard(job_id)


def _build_loader(out_h: int, out_w: int) -> AvatarLoader:
    from avtr1_renderer.avtr1_artifact_manager import get_artifact_manager

    mgr = get_artifact_manager()
    mask_path = None
    try:
        if "pasteback_mask" in mgr._artifacts:
            mask_path = mgr.get_artifact_path("pasteback_mask")
    except Exception:  # noqa: BLE001
        mask_path = None
    return AvatarLoader(
        engine_files={
            "insightface_det": mgr.get_artifact_path("insightface_det"),
            "landmark106": mgr.get_artifact_path("landmark106"),
            "landmark203": mgr.get_artifact_path("landmark203"),
            "appearance_extractor": mgr.get_artifact_path("appearance_extractor"),
            "motion_extractor": mgr.get_artifact_path("motion_extractor"),
        },
        mask_template_path=mask_path,
        out_h=out_h,
        out_w=out_w,
        max_dim=max(out_h, out_w),
    )


def _ensure_pipeline(out_h: int, out_w: int) -> None:
    if (_STATE["pipeline"] is not None and _STATE["out_size"] == (out_h, out_w)):
        return
    # One pipeline and one avatar cache at a time: a new viewport size reloads
    # the pipeline (about 10 s) and releases the previous GPU allocations.
    _STATE["pipeline"] = None
    _STATE["loader"] = None
    _STATE["avatars"].clear()
    _STATE["out_size"] = None
    gc.collect()
    torch.cuda.empty_cache()
    pipeline, _registry = Pipeline.from_artifacts(
        avatar_ids=None, out_size=(out_h, out_w))
    loader = _build_loader(out_h, out_w)
    _STATE.update(pipeline=pipeline, loader=loader, out_size=(out_h, out_w))


def _prepare_reference(reference: Path) -> tuple[np.ndarray, Path, str, int, int]:
    """Return a lossless RGB/RGBA image for AVTR and a cache-safe path.

    Browser canvas PNGs are RGBA even when every alpha byte is 255.  AVTR's
    AvatarLoader tests only the channel count: 4 channels means transparent
    portrait, so it would throw away the browser background and composite
    over plain_white.  For an opaque alpha channel we drop it to RGB so the
    original canvas background stays part of the portrait (no_matting=True).
    Real transparency stays RGBA and uses AVTR's matting/background path.
    """
    img = cv2.imread(str(reference), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise RuntimeError(f"reference image cannot be read: {reference}")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 4:
        alpha = img[:, :, 3]
        if int(alpha.min()) >= 250:
            img = img[:, :, :3].copy()
    h, w = img.shape[:2]
    if h < 8 or w < 8:
        raise RuntimeError(f"reference image too small: {w}x{h}")
    payload = img.tobytes()
    digest = hashlib.sha256(payload + f":{w}x{h}:{img.shape[2]}".encode()).hexdigest()
    prepared = CACHE_DIR / f"ref_{digest[:20]}_{w}x{h}.png"
    if not prepared.exists():
        if not cv2.imwrite(str(prepared), img):
            raise RuntimeError(f"cannot cache prepared reference: {prepared}")
    return img, prepared, digest, h, w


def _get_avatar(prepared: Path, digest: str, out_h: int, out_w: int):
    key = (digest, out_h, out_w)
    cache = _STATE["avatars"]
    avatar = cache.get(key)
    if avatar is not None:
        return avatar
    if len(cache) >= 4:
        cache.clear()
        gc.collect()
        torch.cuda.empty_cache()
    avatar = _STATE["loader"].load(prepared, avatar_id=f"nora_{digest[:12]}")
    cache[key] = avatar
    return avatar


def _load_mono_16k(path: Path) -> np.ndarray:
    audio, sr = sf.read(str(path), dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    if sr != SAMPLE_RATE:
        audio = soxr.resample(audio, sr, SAMPLE_RATE, quality="HQ")
    return audio.astype(np.float32)


def _window(pipeline) -> int:
    mg = pipeline._motion_generator
    return (mg.chunk_size + mg.future_size) * mg.frame_len + mg.audio_shift


def _step(pipeline) -> int:
    mg = pipeline._motion_generator
    return mg.chunk_size * mg.frame_len


def _slice_chunks(audio: np.ndarray, window: int, step: int) -> list[np.ndarray]:
    n_steps = max(1, (len(audio) + step - 1) // step)
    result = []
    for i in range(n_steps):
        piece = audio[i * step:i * step + window]
        if len(piece) < window:
            piece = np.pad(piece, (0, window - len(piece)))
        result.append(piece)
    return result


def _output_frame_counts(source_frames: int, target_fps: int) -> list[int]:
    """Resample 25 fps motion frames to target_fps without changing duration."""
    if source_frames <= 0:
        return []
    n_out = max(1, int(round(source_frames * target_fps / SOURCE_FPS)))
    counts = [0] * source_frames
    for k in range(n_out):
        src = min(source_frames - 1, int((k + 0.5) * SOURCE_FPS / target_fps))
        counts[src] += 1
    return counts


def _render(req: GenerateRequest) -> dict:
    job_id = req.job_id or uuid.uuid4().hex
    t_total = time.perf_counter()
    _set_progress(job_id, 1, "preparing")
    wav_path = _to_wsl_path(req.wav)
    ref_path = _to_wsl_path(req.reference)
    out_path = _to_wsl_path(req.out)
    _raise_if_cancelled(job_id)
    try:
        if not wav_path.is_file():
            raise RuntimeError(f"WAV not found: {wav_path}")
        if not ref_path.is_file():
            raise RuntimeError(f"reference not found: {ref_path}")
        _img, prepared, digest, out_h, out_w = _prepare_reference(ref_path)
        # video encoders need even dimensions; browser viewports normally are.
        if out_h % 2 or out_w % 2:
            raise RuntimeError(f"reference dimensions must be even: {out_w}x{out_h}")

        speech = _load_mono_16k(wav_path)
        speech = speech.astype(np.float32)
        listen = np.zeros_like(speech)

        with _RENDER_LOCK:
            _raise_if_cancelled(job_id)
            _set_progress(job_id, 4, "loading pipeline")
            t_pipeline = time.perf_counter()
            _ensure_pipeline(out_h, out_w)
            pipeline_load_s = time.perf_counter() - t_pipeline
            _raise_if_cancelled(job_id)
            _set_progress(job_id, 8, "loading avatar")
            t_avatar = time.perf_counter()
            avatar = _get_avatar(prepared, digest, out_h, out_w)
            avatar_load_s = time.perf_counter() - t_avatar
            _raise_if_cancelled(job_id)

            pipeline = _STATE["pipeline"]
            window = _window(pipeline)
            step = _step(pipeline)
            speech_chunks = _slice_chunks(speech, window, step)
            listen_chunks = _slice_chunks(listen, window, step)
            out_fps = int(req.fps or DEFAULT_FPS)
            if not 1 <= out_fps <= 60:
                raise RuntimeError("AVTR-1 fps must be between 1 and 60")
            source_frames_total = len(speech_chunks) * int(pipeline._motion_generator.chunk_size)
            emit_counts = _output_frame_counts(source_frames_total, out_fps)
            expected_frames = sum(emit_counts)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            writer = imageio_ffmpeg.write_frames(
                str(out_path), size=(out_w, out_h), fps=out_fps, codec="libx264",
                pix_fmt_in="yuv420p", pix_fmt_out="yuv420p", quality=8,
                macro_block_size=1, audio_path=str(wav_path), audio_codec="aac")
            writer.send(None)
            options = RenderOptions(
                pixel_format="yuv_i420", bg_id=req.background, stream_frames=True)
            state = None
            produced = 0
            source_index = 0
            chunk_times = []
            render_t0 = time.perf_counter()
            try:
                for i, (sp, ls) in enumerate(zip(speech_chunks, listen_chunks)):
                    _raise_if_cancelled(job_id)
                    c0 = time.perf_counter()
                    state, frames_iter = pipeline.process_chunk(
                        avatar, Chunk(audio_speech=sp, audio_listen=ls), state, options)
                    for frame in frames_iter:
                        if source_index >= source_frames_total:
                            raise RuntimeError("AVTR-1 produced more source frames than expected")
                        frame_bytes = frame.data.tobytes()
                        for _ in range(emit_counts[source_index]):
                            writer.send(frame_bytes)
                            produced += 1
                        source_index += 1
                    chunk_times.append((time.perf_counter() - c0) * 1000)
                    _raise_if_cancelled(job_id)
                    _set_progress(job_id, int(10 + 88 * (i + 1) / len(speech_chunks)),
                                  "rendering")
                if source_index != source_frames_total:
                    raise RuntimeError(
                        f"AVTR-1 source frame mismatch: expected {source_frames_total}, got {source_index}")
                if produced != expected_frames:
                    raise RuntimeError(
                        f"AVTR-1 output frame mismatch: expected {expected_frames}, got {produced}")
            finally:
                writer.close()
            render_s = time.perf_counter() - render_t0
        # WSL writes through /mnt/d (DrvFs); letting Windows ffmpeg rewrite
        # that just-written file can stall for tens of seconds. Do the
        # no-reencode faststart remux in the same Linux/WSL filesystem.
        faststart = False
        faststart_s = 0.0
        if os.name != "nt":
            t_fast = time.perf_counter()
            _faststart_remux_wsl(out_path)
            faststart_s = time.perf_counter() - t_fast
            faststart = True

        _set_progress(job_id, 100, "done")
        _clear_cancel(job_id)
        result = {
            "ok": True,
            "video": _to_windows_path(out_path),
            "job_id": job_id,
            "seconds": round(render_s, 2),
            "total_s": round(time.perf_counter() - t_total, 2),
            "frames": produced,
            "source_frames": source_index,
            "fps": out_fps,
            "width": out_w,
            "height": out_h,
            "avg_chunk_ms": round(sum(chunk_times) / len(chunk_times), 1) if chunk_times else 0,
            "pipeline_load_s": round(pipeline_load_s, 3),
            "avatar_load_s": round(avatar_load_s, 3),
            "faststart": faststart,
            "faststart_s": round(faststart_s, 3),
        }
        return result
    except Exception as exc:  # noqa: BLE001
        with _PROGRESS_LOCK:
            _PROGRESS.setdefault(job_id, {})["error"] = f"{type(exc).__name__}: {exc}"
            _PROGRESS[job_id]["stage"] = "error"
            _PROGRESS[job_id]["updated"] = time.time()
            _CANCEL.discard(job_id)
        raise


def _faststart_remux_wsl(path: Path) -> None:
    """Copy H.264/AAC streams to a faststart MP4 inside WSL, never re-encode."""
    # Prefer the ffmpeg explicitly installed by pixi in nora/server/avtr-1;
    # the imageio-ffmpeg wheel is only the fallback.
    tools_ffmpeg = ROOT / "server" / "avtr-1" / ".tools" / "bin" / "ffmpeg"
    env_ffmpeg = ROOT / "server" / "avtr-1" / ".pixi" / "envs" / "default" / "bin" / "ffmpeg"
    if tools_ffmpeg.is_file():
        ffmpeg = str(tools_ffmpeg)
    elif env_ffmpeg.is_file():
        ffmpeg = str(env_ffmpeg)
    else:
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    tmp = path.with_name(path.stem + "_faststart" + path.suffix)
    try:
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-y", "-i", str(path),
             "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
             "-movflags", "+faststart", str(tmp)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180,
        )
        if proc.returncode != 0 or not tmp.is_file() or tmp.stat().st_size < 10000:
            raise RuntimeError(
                "AVTR-1 faststart remux failed: "
                + proc.stderr.decode("utf-8", errors="replace")[-300:])
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


@app.get("/health")
async def health() -> dict:
    return {
        "ok": True,
        "ready": _STATE["pipeline"] is not None,
        "cuda": bool(torch.cuda.is_available()),
        "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "out_size": _STATE["out_size"],
        "avatars_cached": len(_STATE["avatars"]),
    }


@app.get("/avatars")
async def avatars() -> dict:
    return {"out_size": _STATE["out_size"],
            "avatars": [{"id": k[0][:12], "width": k[2], "height": k[1]}
                        for k in _STATE["avatars"].keys()]}


@app.get("/progress")
async def progress(id: str = Query(...)) -> dict:
    with _PROGRESS_LOCK:
        _prune_progress_locked()
        item = dict(_PROGRESS.get(id, {"progress": 0, "stage": "unknown"}))
    item.pop("updated", None)
    return item


@app.post("/generate")
def generate(req: GenerateRequest) -> dict:
    try:
        return _render(req)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}") from exc


class CancelRequest(BaseModel):
    job_id: str


@app.post("/cancel")
def cancel(req: CancelRequest) -> dict:
    """Cooperatively abort a running render at its next chunk boundary."""
    with _PROGRESS_LOCK:
        _CANCEL.add(req.job_id)
        item = _PROGRESS.setdefault(req.job_id, {})
        item["stage"] = "cancelling"
        item["updated"] = time.time()
    return {"ok": True, "job_id": req.job_id}


@app.post("/warm")
def warm(req: WarmRequest) -> dict:
    """Load the AVTR-1 pipeline ahead of the first job at the browser viewport."""
    out_w = max(8, int(req.width))
    out_h = max(8, int(req.height))
    out_w -= out_w % 2
    out_h -= out_h % 2
    avatar_loaded = False
    t_pipeline = time.perf_counter()
    with _RENDER_LOCK:
        _ensure_pipeline(out_h, out_w)
        pipeline_load_s = time.perf_counter() - t_pipeline
        if req.reference:
            ref_path = _to_wsl_path(req.reference)
            if ref_path.is_file():
                _img, prepared, digest, ref_h, ref_w = _prepare_reference(ref_path)
                if (ref_h, ref_w) == (out_h, out_w):
                    t_avatar = time.perf_counter()
                    _get_avatar(prepared, digest, out_h, out_w)
                    avatar_load_s = time.perf_counter() - t_avatar
                    avatar_loaded = True
    return {"ok": True, "ready": True, "out_size": [out_h, out_w],
            "avatar_loaded": avatar_loaded,
            "pipeline_load_s": round(pipeline_load_s, 3),
            **({"avatar_load_s": round(avatar_load_s, 3)} if avatar_loaded else {})}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0",
                port=int(os.environ.get("AVTR1_BRIDGE_PORT", "8800" if os.name == "nt" else "8798")),
                log_level="info")
