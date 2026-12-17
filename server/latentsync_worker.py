"""Persistent LatentSync 1.5 service (video mode), port 8794.

Loads the 5 GB UNet once and keeps it in the GPU until the service is stopped,
so a video job does not pay the model load again. The reference clip (the still
portrait, 1 s, 900x900, 25 fps) is built once as well.

    POST /generate {"audio": "D:/.../a.wav", "out": "D:/.../out.mp4"}
    GET  /health -> {"ok": true, "loaded": true, "device": "cuda", ...}

Settings come from video.engine.profiles.latentsync in config/nora.json
(checkpoint, vae, reference, steps, guidance, deepcache, prewarm). The Python
interpreter, wrapper script and config path are fixed pipeline constants.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from nora_paths import enable_tensorrt, ffmpeg_path, resolve as resolve_path  # noqa: E402
from hide_windows import install as _hide_windows  # noqa: E402

_hide_windows()

enable_tensorrt()

REPO = ROOT / "models" / "latentsync" / "src"
os.chdir(REPO)
sys.path.insert(0, str(REPO))
PORT = 8794
REF_CLIP = ROOT / "logs" / "latentsync_ref" / "reference.mp4"
LATENTSYNC_CONFIG = "configs/unet/stage2.yaml"

L = threading.Lock()
STATE: dict = {"ready": False, "loaded": False, "last_s": 0.0, "error": ""}
CFG: dict = {}


def profile() -> dict:
    cfg = json.loads((ROOT / "config" / "nora.json").read_text(encoding="utf-8"))
    video = cfg.get("video") or {}
    node = video.get("engine") if isinstance(video.get("engine"), dict) else {}
    profs = node.get("profiles") or {}
    return dict(profs.get("latentsync") or {})


def make_reference(prof: dict) -> Path:
    REF_CLIP.parent.mkdir(parents=True, exist_ok=True)
    if REF_CLIP.exists() and REF_CLIP.stat().st_size > 1000:
        return REF_CLIP
    image = resolve_path(prof.get("reference") or (ROOT / "assets" / "src" / "avatar_base.png"))
    ffmpeg = ffmpeg_path()
    subprocess.run([ffmpeg, "-v", "error", "-y", "-loop", "1", "-i", str(image),
                    "-vf", "scale=900:900", "-t", "1", "-r", "25",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(REF_CLIP)],
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
    return REF_CLIP


def load() -> None:
    """Load the LatentSync 1.5 pipeline once."""
    global CFG
    if STATE["loaded"]:
        return
    t0 = time.perf_counter()
    prof = profile()
    CFG = prof
    import torch
    from diffusers import AutoencoderKL, DDIMScheduler
    from omegaconf import OmegaConf

    from latentsync.models.unet import UNet3DConditionModel
    from latentsync.pipelines.lipsync_pipeline import LipsyncPipeline
    from latentsync.whisper.audio2feature import Audio2Feature

    config = OmegaConf.load(str(REPO / LATENTSYNC_CONFIG))
    is_fp16 = torch.cuda.is_available() and torch.cuda.get_device_capability()[0] > 7
    dtype = torch.float16 if is_fp16 else torch.float32
    scheduler = DDIMScheduler.from_pretrained(str(REPO / "configs"))
    if config.model.cross_attention_dim == 768:
        whisper_path = REPO / "checkpoints" / "whisper" / "small.pt"
    elif config.model.cross_attention_dim == 384:
        whisper_path = REPO / "checkpoints" / "whisper" / "tiny.pt"
    else:
        raise NotImplementedError("cross_attention_dim must be 768 or 384")
    audio_encoder = Audio2Feature(
        model_path=str(whisper_path), device="cuda",
        num_frames=int(config.data.num_frames),
        audio_feat_length=config.data.audio_feat_length)
    vae = AutoencoderKL.from_pretrained(
        str(resolve_path(prof.get("vae") or (ROOT / "models" / "latentsync" / "sd-vae-ft-mse"))),
        torch_dtype=dtype)
    vae.config.scaling_factor = 0.18215
    vae.config.shift_factor = 0
    unet, _ = UNet3DConditionModel.from_pretrained(
        OmegaConf.to_container(config.model),
        str(resolve_path(prof.get("checkpoint") or (REPO / "checkpoints" / "latentsync_unet.pt"))),
        device="cpu")
    unet = unet.to(dtype=dtype)
    pipeline = LipsyncPipeline(
        vae=vae, audio_encoder=audio_encoder, unet=unet, scheduler=scheduler).to("cuda")
    if prof.get("deepcache", True):
        try:
            from DeepCache import DeepCacheSDHelper
            helper = DeepCacheSDHelper(pipe=pipeline)
            helper.set_params(cache_interval=3, cache_branch_id=0)
            helper.enable()
            print("deepcache enabled", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"deepcache failed: {exc}", flush=True)
    STATE.update({"pipeline": pipeline, "config": config, "dtype": dtype,
                  "config_rel": LATENTSYNC_CONFIG,
                  "loaded": True, "ready": True})
    make_reference(prof)
    print(f"latentsync ready in {time.perf_counter()-t0:.1f}s", flush=True)


def generate(audio: str, out: str) -> str:
    with L:
        t0 = time.perf_counter()
        if not STATE["loaded"]:
            load()
        prof = CFG
        config = STATE["config"]
        pipeline = STATE["pipeline"]
        dtype = STATE["dtype"]
        if not REF_CLIP.exists():
            make_reference(prof)
        pipeline(
            video_path=str(REF_CLIP),
            audio_path=audio,
            video_out_path=out,
            num_frames=int(config.data.num_frames),
            num_inference_steps=int(prof.get("steps", 20)),
            guidance_scale=float(prof.get("guidance", 1.5)),
            weight_dtype=dtype,
            width=int(config.data.resolution),
            height=int(config.data.resolution),
            mask_image_path=str(REPO / str(config.data.mask_image_path)),
            temp_dir=str(ROOT / "logs" / "latentsync_temp"),
        )
        STATE["last_s"] = time.perf_counter() - t0
        return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:
        return

    def _json(self, payload: dict, code: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._json({"ok": True, "loaded": bool(STATE["loaded"]),
                        "device": "cuda", "last_s": round(STATE["last_s"], 1),
                        "error": STATE.get("error", "")})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/generate":
            self._json({"error": "not found"}, 404)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(n) or b"{}")
            out = generate(req["audio"], req["out"])
            self._json({"ok": True, "video": out, "seconds": round(STATE["last_s"], 1)})
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            STATE["error"] = str(exc)
            self._json({"ok": False, "error": str(exc)}, 500)


def main() -> None:
    prof = profile()
    print("latentsync-worker: starting ...", flush=True)
    if prof.get("prewarm", False):
        try:
            load()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    print(f"latentsync-worker on 127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
