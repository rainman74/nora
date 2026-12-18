"""Long-running SadTalker: the models are loaded once and stay in the GPU.

The CLI (inference.py) loads the renderer, the audio2coeff and the 3DMM extractor
for every job - about 50 s each time. This service does that once and then serves
jobs over HTTP on 127.0.0.1:8792:

    POST /generate {"wav": "...", "outdir": "..."}  -> {"video": "...", ...}
    GET  /health                                    -> {"ok": true, ...}

Start it once (the app does that on the first video request) and stop it when the
browser is closed (see stop_all.cmd / the watchdog in app.py).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
from argparse import Namespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import strftime

ROOT = Path(os.path.abspath(__file__)).parent.parent
SRC = ROOT / "models" / "sadtalker" / "src"
PORT = 8792

os.chdir(SRC)
sys.path.insert(0, str(SRC))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from nora_paths import ffmpeg_path, resolve as resolve_path  # noqa: E402
from hide_windows import install as _hide_windows  # noqa: E402

_hide_windows()

import torch  # noqa: E402

from src.facerender.animate import AnimateFromCoeff  # noqa: E402
from src.generate_batch import get_data  # noqa: E402
from src.generate_facerender_batch import get_facerender_data  # noqa: E402
from src.test_audio2coeff import Audio2Coeff  # noqa: E402
from src.utils.init_path import init_path  # noqa: E402
from src.utils.preprocess import CropAndExtract  # noqa: E402
from sadtalker_bounds import install as _install_landmark_bounds  # noqa: E402

_install_landmark_bounds()

# SadTalker's upstream videoio uses os.system("ffmpeg ..."), which opens a cmd
# window for every mux. Replace it in the running worker with a hidden call.
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FFMPEG = ffmpeg_path()


def _save_video_with_watermark(video, audio, save_path, watermark=False):
    temp_file = str(uuid.uuid4()) + ".mp4"
    command = [str(FFMPEG), "-y", "-hide_banner", "-loglevel", "error",
               "-i", str(video), "-i", str(audio), "-vcodec", "copy"]
    if watermark:
        # Not used by Nora; keep the upstream semantics out of the hot path.
        raise RuntimeError("SadTalker watermark is not supported")
    command.append(temp_file)
    subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   creationflags=CREATE_NO_WINDOW, check=False)
    shutil.move(temp_file, str(save_path))


import src.facerender.animate as _animate_module  # noqa: E402
_animate_module.save_video_with_watermark = _save_video_with_watermark
try:
    import src.utils.paste_pic as _paste_pic  # noqa: E402
    _paste_pic.save_video_with_watermark = _save_video_with_watermark
except Exception:  # noqa: BLE001
    pass

SOURCE = ROOT / "assets" / "avatar_base.jpg"
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
SIZE = 256
PREPROCESS = "full"

# Settings come from video.engine.profiles.sadtalker in config/nora.json.
# SadTalker has no diffusion VAE/steps/guidance/deepcache; the configurable
# settings are its checkpoint directory, source image and render parameters.
def _load_profile() -> dict:
    try:
        cfg = json.loads((ROOT / "config" / "nora.json").read_text(encoding="utf-8"))
        video = cfg.get("video") or {}
        node = video.get("engine") if isinstance(video.get("engine"), dict) else {}
        return dict((((node.get("profiles") or {}).get("sadtalker")) or {}))
    except Exception:  # noqa: BLE001
        return {}


PROFILE = _load_profile()
REFERENCE = resolve_path(PROFILE.get("reference") or SOURCE)
CHECKPOINT = resolve_path(PROFILE.get("checkpoint") or (ROOT / "models" / "sadtalker" / "checkpoints"))
BFM_FOLDER = resolve_path(PROFILE.get("bfm_folder") or (CHECKPOINT / "BFM_Fitting"))
SOURCE = REFERENCE
SIZE = int(PROFILE.get("size", 256))
PREPROCESS = str(PROFILE.get("preprocess", "full"))
STILL = bool(PROFILE.get("still", True))
POSE_STYLE = int(PROFILE.get("pose_style", 0))
EXPRESSION_SCALE = float(PROFILE.get("expression_scale", 1.0))
BATCH_SIZE = int(PROFILE.get("batch_size", 2))

L = threading.Lock()
STATE = {"preprocess": None, "audio2coeff": None, "animate": None,
         "paths": None, "first": None, "first_key": None,
         "ready": False, "last": 0.0}


def args(source_image: Path | None = None) -> Namespace:
    return Namespace(
        source_image=str(source_image or SOURCE), checkpoint_dir=str(CHECKPOINT),
        bfm_folder=str(BFM_FOLDER),
        bfm_model="BFM_model_front.mat", size=SIZE, preprocess=PREPROCESS, old_version=False,
        still=STILL, enhancer=None, background_enhancer=None, pose_style=POSE_STYLE, batch_size=BATCH_SIZE,
        expression_scale=EXPRESSION_SCALE, input_yaw=None, input_pitch=None, input_roll=None,
        ref_eyeblink=None, ref_pose=None, face3dvis=False, verbose=False,
    )


def load() -> None:
    if STATE["ready"]:
        return
    a = args()
    paths = init_path(a.checkpoint_dir, str(SRC / "src" / "config"), a.size, a.old_version, a.preprocess)
    STATE["paths"] = paths
    STATE["preprocess"] = CropAndExtract(paths, DEVICE)
    STATE["audio2coeff"] = Audio2Coeff(paths, DEVICE)
    STATE["animate"] = AnimateFromCoeff(paths, DEVICE)
    STATE["ready"] = True


def _source_coeffs(save_dir: str, source_image: Path) -> tuple[str, str, str]:
    """Extract the source 3DMM once per reference image.

    The models stay loaded, but the source coefficients now depend on the
    job-specific portrait sent by the browser. Only the most recent reference
    is cached; switching references (or devices) recomputes the 3DMM.
    """
    key = str(source_image.resolve()) if source_image.exists() else str(source_image)
    if STATE["first"] is not None and STATE.get("first_key") == key:
        return STATE["first"]
    first_dir = os.path.join(save_dir, "first_frame_dir")
    os.makedirs(first_dir, exist_ok=True)
    a = args(source_image)
    first = STATE["preprocess"].generate(
        str(source_image), first_dir, a.preprocess, source_image_flag=True, pic_size=a.size)
    if first[0] is None:
        raise RuntimeError("SadTalker cannot read the source image")
    STATE["first"] = first
    STATE["first_key"] = key
    return first


def generate(wav: str, outdir: str, reference: str | None = None) -> str:
    with L:
        t0 = time.perf_counter()
        source_image = Path(reference).resolve() if reference else SOURCE
        if not source_image.is_file():
            raise RuntimeError("Reference image not found")
        save_dir = os.path.join(outdir, strftime("%Y_%m_%d_%H.%M.%S"))
        os.makedirs(save_dir, exist_ok=True)
        a = args(source_image)
        first_coeff_path, crop_pic_path, crop_info = _source_coeffs(save_dir, source_image)
        batch = get_data(first_coeff_path, wav, DEVICE, None, still=STILL)
        coeff_path = STATE["audio2coeff"].generate(batch, save_dir, POSE_STYLE, None)
        data = get_facerender_data(
            coeff_path, crop_pic_path, first_coeff_path, wav, BATCH_SIZE,
            a.input_yaw, a.input_pitch, a.input_roll,
            expression_scale=EXPRESSION_SCALE, still_mode=STILL,
            preprocess=a.preprocess, size=a.size)
        result = STATE["animate"].generate(
            data, save_dir, str(source_image), crop_info, enhancer=None,
            background_enhancer=None, preprocess=a.preprocess, img_size=a.size)
        target = save_dir + ".mp4"
        shutil.move(result, target)
        STATE["last"] = time.perf_counter() - t0
        return target


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:  # quiet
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
            self._json({"ok": STATE["ready"], "device": DEVICE,
                        "loaded": STATE["ready"], "last_s": round(STATE["last"], 1)})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/generate":
            self._json({"error": "not found"}, 404)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(n) or b"{}")
            video = generate(req["wav"], req["outdir"], req.get("reference"))
            self._json({"ok": True, "video": video, "seconds": round(STATE["last"], 1)})
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self._json({"ok": False, "error": str(exc)}, 500)


def main() -> None:
    t0 = time.perf_counter()
    print("sadtalker-worker: loading models ...", flush=True)
    load()
    print(f"sadtalker-worker ready on {DEVICE} in {time.perf_counter()-t0:.1f}s", flush=True)
    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "logs" / "sadtalker.pid").write_text(str(os.getpid()), encoding="utf-8")
    print(f"sadtalker-worker on 127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
