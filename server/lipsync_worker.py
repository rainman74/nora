"""Nora lip sync worker - Wav2Lip on the GPU, driven over plain HTTP.

Runs in the separate GPU environment (venv) so the live pipeline never
depends on torch. The main server posts a sentence as PCM and gets back one
96x96 face frame per 40 ms, already lip-synced to that audio.

    POST /sync   {"pcm_b64": "...", "rate": 22050}
    -> {"fps": 25, "box": [x, y, w, h], "size": 96, "frames": ["<b64 jpeg>", ...]}
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np
import torch

ROOT = Path(os.path.abspath(__file__)).parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from hide_windows import install as _hide_windows  # noqa: E402

_hide_windows()
import compat_shim  # noqa: E402

compat_shim.install()

from nora_paths import enable_tensorrt, gfpgan_weights_root, resolve as resolve_path  # noqa: E402
from wav2lip_alpha import alpha_constant, patch_alpha  # noqa: E402
from gfpgan import GFPGANer  # noqa: E402

REPO = ROOT / "server" / "wav2lip_src"
sys.path.insert(0, str(REPO))

import audio as w2l_audio  # noqa: E402
from models import Wav2Lip  # noqa: E402
from wav2lip256 import Wav2Lip256  # noqa: E402

CKPT = ROOT / "models" / "wav2lip" / "checkpoints" / "wav2lip_gan.pth"
IMG = ROOT / "assets" / "src" / "avatar_base.png"  # 1024 px: BOX and PATCH are in these coordinates
FPS = 25
SIZE = 96
ARCH = "wav2lip"          # "wav2lip" (96 px) or "wav2lip256" (Wav2Lip v2, 256 px)
PROFILE = "wav2lip"       # selected lipsync profile from config/nora.json
A_ALPHA = 2.0             # audio gain of the 256 model (its own knob, "放大音频强度")
BATCH = 64
EMIT_FRAMES = True   # continuous 25 fps mouth frames instead of state snapping
BOX = (230, 70, 570, 730)  # whole face including eyes
# region that is actually sent to the browser: mouth, lips and chin only
PATCH = (340, 470, 350, 300)
PORT = 8790
PROGRESS_LOCK = threading.Lock()
PROGRESS: dict[str, int] = {}
MEL_CACHE_LOCK = threading.Lock()
MEL_CACHE: dict[tuple[bytes, int], tuple[np.ndarray, int]] = {}
MEL_CACHE_MAX = 4


def _mel_for_audio(pcm_i16: np.ndarray, rate: int) -> tuple[np.ndarray, int]:
    """Return (mel padded for 16-frame windows, total output frames), cached per sentence (L-2)."""
    cache_key = (hashlib.sha256(pcm_i16.tobytes()).digest(), int(rate))
    with MEL_CACHE_LOCK:
        cached = MEL_CACHE.get(cache_key)
        if cached is not None:
            MEL_CACHE.pop(cache_key)
            MEL_CACHE[cache_key] = cached
            return cached
    wav = pcm_i16.astype(np.float32) / 32768.0
    wav = resample(wav, rate)
    duration_s = len(wav) / 16000.0
    # Wav2Lip needs a 16-frame mel window per output frame. Without padding the
    # last ~0.19 s of audio never gets its own frames; 0.25 s silence lets the
    # windows run to the end and the mouth close in the last frames.
    wav = np.concatenate([wav, np.zeros(int(0.25 * 16000), dtype=np.float32)])
    mel = w2l_audio.melspectrogram(wav)
    total_frames = int(np.ceil(duration_s * FPS))
    result = (mel, total_frames)
    with MEL_CACHE_LOCK:
        MEL_CACHE[cache_key] = result
        while len(MEL_CACHE) > MEL_CACHE_MAX:
            MEL_CACHE.pop(next(iter(MEL_CACHE)))
    return result


def _set_progress(progress_id: str | None, value: int) -> None:
    if not progress_id:
        return
    with PROGRESS_LOCK:
        PROGRESS[progress_id] = max(PROGRESS.get(progress_id, 0),
                                    min(100, max(0, int(value))))

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
MODEL: Wav2Lip | None = None
FACE: np.ndarray | None = None
RESTORER: GFPGANer | None = None
ORIG_PATCH: np.ndarray | None = None
ORIG_HF: np.ndarray | None = None
GFPGAN_W = ROOT / "models" / "gfpgan" / "GFPGANv1.4.pth"
GPEN_W = ROOT / "models" / "gpen" / "GPEN-BFR-512.onnx"   # in the project, not in Deep-Live-Cam
GPEN = None
GPEN_IN = "input"
GPEN_SIZE = 512
GPEN_DTYPE = np.float32      # input dtype of the ONNX enhancer (float16 for *-rt models)
GPEN_PROVIDER = "cpu"
ENH_W_IN = None              # optional fidelity input (CodeFormer: "w")
ENH_W_VALUE = 0.9
ENH_W_DTYPE = np.float64
STAGE2 = None                # second enhancer (hybrid: GPEN then GFPGAN)
STAGE2_W = None
STAGE2_IN = "input"
STAGE2_SIZE = 512
STAGE2_DTYPE = np.float32
STAGE2_BLEND = 0.9
STAGE2_FP16 = True           # TensorRT FP16 for stage 2 (GFPGAN-1024 must be FP32)
ENH_FP16 = True              # TensorRT FP16 for the selected enhancer
ALIGN_ENHANCER = False       # FFHQ-512 alignment before the enhancer
SHARPNESS = 0.0              # 0..2 unsharp mask on the enhanced patch (sigma 3)
KPS96 = None                 # 5 face landmarks in the 96 px Wav2Lip face
ENH_M = None                 # affine 96 px face -> aligned enhancer input
STAGE2_M = None
W2L_SESSION = None          # onnxruntime session for Wav2Lip 96/256 (TensorRT/CUDA)
W2L_PROVIDER = "torch"
W2L_ONNX_CFG: Path | None = None   # profile "onnx": explicit Wav2Lip ONNX model path
TRT_DIR = ROOT / "models" / "trt"
TRT_CACHE = TRT_DIR / "cache"
EVERY_FRAME = True
ACTIVE_RESTORER = "none"   # "gpen-512", "gfpgan" or "none" - reported on /health
RESTORER_WANTED = "gpen"
ENHANCER_NAME = "gpen"    # selected enhancer profile from config/nora.json
TEETH = True               # lift the grey mouth interior Wav2Lip paints
SMOOTH_TEMPORAL = 0.0      # 0..1: share of the previous frame mixed in (0 = off)
HF_DETAIL = 0.85           # 0..2: portrait high-frequency detail added (no enhancer)
EXPOSURE_MATCH = 1.0       # 0..1: strength of the border-ring exposure match (96 px)
GPEN_BLEND = 0.78          # share of GPEN in the patch, rest is the raw model output
GFPGAN_WEIGHT = 0.5        # GFPGAN's own restorer weight (0.5 default, 0.5-0.8 recommended)
OPEN_SCALE = 1.0            # mouth openness: 1 = model, <1 damps, >1 extrapolates (opens further)
MOUTH_DX = 0.0              # optional horizontal mouth correction in portrait pixels
MOUTH_WIDTH = 1.0           # horizontal mouth scale (0.88 = 12 % narrower, 1 = unchanged)
MOUTH_CX = 0.0              # target mouth centre inside the patch (portrait pixels)
MOUTH_CY = 0.0              # mouth centre y inside the patch (portrait pixels)
LIP_MATCH = 0.0             # 0..1: match generated lips to the portrait's (blurred) lip colour
UI_BLUR = 0.0               # client-side static-image blur; target lips are measured on that image
LIP_TARGET = None           # cached (mean, std) Lab lip stats of the portrait
BOX_CACHE = ROOT / "logs" / "boxes.json"
FACE_MODE = 0                 # 0 = portrait crop (original Wav2Lip), 1 = wider/square (HQ style, less mouth opening)
HDTR_W = None                 # optional teeth restoration checkpoint (HDTR-Net)
HDTR_MODEL = None             # PyTorch fallback (or for ONNX export)
HDTR_SESSION = None           # ONNX Runtime session (TensorRT FP16 / CUDA)
HDTR_PROVIDER = "torch"
HDTR_ONNX = None
HDTR_FP16 = True
HDTR_IN_NAMES = ("mask", "mean_mask", "image")
HDTR_LMS = None               # {"base": 68x2, "wide": 68x2} in portrait pixels
HDTR_RECT = None
BASE_IMG: np.ndarray | None = None
HDTR_DIR = ROOT / "models" / "hdtr"
HDTR_DEFAULT = HDTR_DIR / "lip-clarity-model.pth"
HDTR_LM_CACHE = HDTR_DIR / "landmarks.json"


def _kps5_from_p68(p: np.ndarray) -> np.ndarray:
    """Five landmarks (eyes, nose, mouth corners) from the 68-point detection."""
    left = p[36:42].mean(axis=0)
    right = p[42:48].mean(axis=0)
    nose = p[30]
    ml, mr = p[48], p[54]
    return np.array([left, right, nose, ml, mr], dtype=np.float32)


def derive_boxes(img: np.ndarray) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int], np.ndarray | None]:
    """Face/mouth rectangles and 5 landmarks from landmarks. Hardcoded numbers break
    as soon as the portrait is replaced - the box then sits beside the actual face."""
    try:
        import warnings

        warnings.filterwarnings("ignore")
        import face_alignment
        import torch

        torch._dynamo.config.suppress_errors = True
        fa = face_alignment.FaceAlignment(face_alignment.LandmarksType.TWO_D,
                                          device="cpu", flip_input=False)
        pts = fa.get_landmarks(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        if not pts:
            return BOX, PATCH, None
        p = pts[0]
        x1, y1, x2, y2 = p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()
        fw, fh = x2 - x1, y2 - y1
        box = (int(max(0, x1 - fw * 0.10)), int(max(0, y1 - fh * 0.18)),
               int(fw * 1.20), int(fh * 1.30))
        m = p[48:68]
        mx1, my1, mx2, my2 = m[:, 0].min(), m[:, 1].min(), m[:, 0].max(), m[:, 1].max()
        mw, mh = mx2 - mx1, my2 - my1
        mcx, mcy = (mx1 + mx2) / 2, (my1 + my2) / 2
        patch = (int(max(0, mcx - mw * 1.15)), int(max(0, mcy - mh * 1.60)),
                 int(mw * 2.30), int(mh * 3.20))
        print(f"boxes from landmarks: face {box} mouth {patch}")
        return box, patch, _kps5_from_p68(p)
    except Exception as exc:  # noqa: BLE001
        print("landmarks failed, keeping fixed boxes:", exc)
        return BOX, PATCH, None


def derive_cached(img: np.ndarray) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int], np.ndarray | None]:
    """Landmark boxes + 5-point key, cached by image content.

    face_alignment needs half a minute on this machine (torch has no working
    compiler here and falls back), so every worker restart used to cost minutes.
    The boxes only depend on the portrait, so they are stored next to the log.
    """
    import hashlib

    digest = hashlib.sha256(img.tobytes()).hexdigest()[:16]
    try:
        cached = json.loads(BOX_CACHE.read_text(encoding="utf-8"))
        if cached.get("image") == digest and cached.get("kps"):
            print("boxes from cache:", cached["box"], cached["patch"])
            return (tuple(cached["box"]), tuple(cached["patch"]),
                    np.asarray(cached["kps"], dtype=np.float32))
    except Exception:
        pass
    box, patch, kps = derive_boxes(img)
    try:
        payload = {"image": digest, "box": list(box), "patch": list(patch)}
        if kps is not None:
            payload["kps"] = [[float(v) for v in row] for row in np.asarray(kps)]
        BOX_CACHE.write_text(json.dumps(payload), encoding="utf-8")
    except Exception:
        pass
    return box, patch, kps


def preprocess_gpen(face: np.ndarray, size: int = 512, dtype=None) -> np.ndarray:
    """BGR face crop -> ONNX blob (RGB, -1..1), the way GPEN/GFPGAN ONNX expect it."""
    resized = cv2.resize(face, (size, size), interpolation=cv2.INTER_CUBIC)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    blob = rgb.astype(np.float32) / 127.5 - 1.0
    blob = np.transpose(blob, (2, 0, 1))[np.newaxis, ...]
    return blob.astype(GPEN_DTYPE if dtype is None else dtype)


def postprocess_gpen(out: np.ndarray) -> np.ndarray:
    out = np.asarray(out, dtype=np.float32)
    img = np.clip((out[0].transpose(1, 2, 0) + 1.0) / 2.0 * 255.0, 0, 255).astype(np.uint8)
    return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)


# FFHQ 5-point template (eyes, nose tip, mouth corners), same as Deep-Live-Cam's
# face enhancer. The enhancer models expect a face aligned to this layout; the
# Wav2Lip face crop comes straight from the landmark box and is neither rotated
# nor scaled to the model's training frame.
FFHQ_TEMPLATE_512 = np.array([
    [0.31556875, 0.4615741],
    [0.68262291, 0.4615741],
    [0.50009375, 0.6405054],
    [0.34947187, 0.8246919],
    [0.65343645, 0.8246919],
], dtype=np.float32)


def _align_matrix(kps5: np.ndarray, size: int) -> np.ndarray | None:
    # FFHQ_TEMPLATE_512 holds normalised (0..1) coordinates, so scale by the
    # target pixel size (the name is only the template's source resolution).
    template = FFHQ_TEMPLATE_512 * float(size)
    M, _ = cv2.estimateAffinePartial2D(kps5.astype(np.float32), template, method=cv2.LMEDS)
    if M is None:
        M = cv2.estimateAffinePartial2D(kps5.astype(np.float32), template)[0]
    return M


def _warp_to_aligned(face_u8: np.ndarray, M: np.ndarray, size: int) -> np.ndarray:
    return cv2.warpAffine(face_u8, M, (size, size), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


def _aligned_patch(img: np.ndarray, M: np.ndarray, in_size: int, out_size: int,
                   rect: tuple[int, int, int, int], out_w: int, out_h: int) -> np.ndarray:
    """Crop the mouth rectangle directly from the aligned enhancer output.

    The rectangle lives in the 96 px Wav2Lip face; this composes the patch scale
    with the inverse alignment, so the 512/1024 px output is sampled directly
    instead of being shrunk to 96 px and blown up again."""
    cx0, cy0, cx1, cy1 = rect
    k = float(out_size) / float(in_size)
    m3 = np.vstack([np.asarray(M, dtype=np.float32), [0.0, 0.0, 1.0]])
    tinv = np.array([[(cx1 - cx0) / float(out_w), 0.0, float(cx0)],
                     [0.0, (cy1 - cy0) / float(out_h), float(cy0)],
                     [0.0, 0.0, 1.0]], dtype=np.float32)
    A = (k * (m3 @ tinv)).astype(np.float32)[:2]
    # A maps patch pixels -> aligned output pixels (inverse mapping); tell
    # warpAffine so it samples the enhancer output at exactly those positions.
    return cv2.warpAffine(img, A, (out_w, out_h),
                          flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                          borderMode=cv2.BORDER_REPLICATE)


def sharpen_patch(patch: np.ndarray, strength: float, sigma: float = 3.0) -> np.ndarray:
    """Unsharp mask after the enhancer (Deep-Live-Cam's gpu_sharpen, sigma 3)."""
    if strength <= 0.001:
        return patch
    blur = cv2.GaussianBlur(patch, (0, 0), sigma)
    out = cv2.addWeighted(patch, 1.0 + strength, blur, -strength, 0)
    return np.clip(out, 0, 255).astype(np.uint8)


def enhance_teeth(patch: np.ndarray) -> np.ndarray:
    """Wav2Lip renders the mouth interior as grey mush at 96 px. Lift the teeth
    (bright, low saturation) and sharpen just that region - a flat whitening of
    the whole patch would blow out the lips as well."""
    h, w = patch.shape[:2]
    inner = patch[int(h * 0.28):int(h * 0.78), int(w * 0.22):int(w * 0.78)]
    if inner.size == 0:
        return patch
    hsv = cv2.cvtColor(inner, cv2.COLOR_BGR2HSV)
    mask = ((hsv[:, :, 2] > 135) & (hsv[:, :, 1] < 75)).astype(np.float32)
    if mask.sum() < 40:
        return patch
    mask = cv2.GaussianBlur(mask, (0, 0), 1.5)
    sharp = cv2.addWeighted(inner, 1.5, cv2.GaussianBlur(inner, (0, 0), 1.2), -0.5, 0)
    lifted = np.clip(sharp.astype(np.float32) * 1.10 + 8, 0, 255).astype(np.uint8)
    m3 = np.repeat(mask[:, :, None], 3, axis=2)
    out = patch.copy()
    region = (inner.astype(np.float32) * (1 - m3) + lifted.astype(np.float32) * m3).astype(np.uint8)
    out[int(h * 0.28):int(h * 0.78), int(w * 0.22):int(w * 0.78)] = region
    return out


PREV_PATCH = None


def match_exposure(patch: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Line the patch brightness up with the portrait using its border ring.

    GPEN and the model drift a little in exposure from frame to frame; the ring
    around the mouth is skin in both images, so the difference there is pure
    drift and can be subtracted from the whole patch without touching the mouth.
    """
    h, w = patch.shape[:2]
    band = max(4, int(min(h, w) * 0.12))
    ring = np.zeros((h, w), bool)
    ring[:band, :] = ring[-band:, :] = True
    ring[:, :band] = ring[:, -band:] = True
    if reference.shape[:2] != patch.shape[:2]:
        return patch
    diff = patch[ring].astype(np.float32).mean(axis=0) - reference[ring].astype(np.float32).mean(axis=0)
    if not np.isfinite(diff).all():
        return patch
    gain = 1.0
    ref_mean = reference[ring].astype(np.float32).mean(axis=0)
    if ref_mean.min() > 8:
        gain = float(np.clip(ref_mean.mean() / max(1.0, patch[ring].astype(np.float32).mean(axis=0).mean()), 0.92, 1.08))
    out = patch.astype(np.float32) * gain - diff
    return np.clip(out, 0, 255).astype(np.uint8)


def smooth_temporal(patch: np.ndarray, strength: float = 0.0) -> np.ndarray:
    """Mix a share of the previous frame in (strength 0 = off).

    The previous worker used a fixed 0.28 share; stronger values take jitter out
    of an enhancer but smear fast mouth movements. 0 disables it completely."""
    global PREV_PATCH
    if strength <= 0.001:
        PREV_PATCH = None
        return patch
    if PREV_PATCH is None or PREV_PATCH.shape != patch.shape:
        PREV_PATCH = patch.astype(np.float32)
        return patch
    mixed = (1.0 - strength) * patch.astype(np.float32) + strength * PREV_PATCH
    PREV_PATCH = mixed
    return np.clip(mixed, 0, 255).astype(np.uint8)


def _hdtr_crop_rect(lm: np.ndarray, shape: tuple[int, int]) -> tuple[int, int, int, int]:
    """Mouth crop from nose tip to jaw and between mouth corners (HDTR paper)."""
    h, w = shape[:2]
    lm = lm.astype(int)
    y_jaw, y_nose = int(lm[8][1]), int(lm[30][1])
    x_left, x_right = int(lm[48][0]), int(lm[54][0])
    if (y_jaw - y_nose) > (x_right - x_left):
        pad = ((y_jaw - y_nose) - (x_right - x_left)) / 2.0
        x_left -= pad
        x_right += pad
    x0 = max(0, int(x_left))
    y0 = max(0, int(y_nose))
    x1 = min(w, int(x_right))
    y1 = min(h, int(y_jaw))
    return x0, y0, x1, y1


def _hdtr_asset_lms() -> dict:
    """68 landmarks for the base portrait and the open-mouth variant.

    HDTR needs the inner-mouth polygon; the base portrait has closed lips, so
    the wide-open fine-tuned variant supplies it.  Cached by image digest."""
    paths = {"base": IMG, "wide": ROOT / "assets" / "src" / "avatar_mouth_wide.png"}
    digests = {k: hashlib.sha256(Path(p).read_bytes()).hexdigest() for k, p in paths.items()}
    try:
        cached = json.loads(HDTR_LM_CACHE.read_text(encoding="utf-8"))
        if (cached.get("sha_base") == digests["base"]
                and cached.get("sha_wide") == digests["wide"]
                and cached.get("base") and cached.get("wide")):
            return {"base": np.asarray(cached["base"], dtype=np.float32),
                    "wide": np.asarray(cached["wide"], dtype=np.float32)}
    except Exception:
        pass
    import warnings
    warnings.filterwarnings("ignore")
    import face_alignment
    torch._dynamo.config.suppress_errors = True
    fa = face_alignment.FaceAlignment(face_alignment.LandmarksType.TWO_D,
                                      device="cpu", flip_input=False)
    out = {}
    for key, path in paths.items():
        image = cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)
        pts = fa.get_landmarks(image)
        out[key] = np.asarray(pts[0][:, :2], dtype=np.float32)
    HDTR_LM_CACHE.parent.mkdir(parents=True, exist_ok=True)
    HDTR_LM_CACHE.write_text(json.dumps({
        "base": out["base"].tolist(), "wide": out["wide"].tolist(),
        "sha_base": digests["base"], "sha_wide": digests["wide"]}), encoding="utf-8")
    return out


def _load_hdtr() -> None:
    global HDTR_MODEL, HDTR_SESSION, HDTR_PROVIDER, HDTR_LMS, HDTR_RECT
    onnx_path = Path(HDTR_ONNX) if HDTR_ONNX else (
        Path(HDTR_W).with_suffix(".onnx") if HDTR_W else None)
    has_onnx = onnx_path is not None and Path(onnx_path).exists()
    has_pth = HDTR_W is not None and Path(HDTR_W).exists()
    if not has_onnx and not has_pth:
        print(f"HDTR model missing: {HDTR_W}")
        return
    HDTR_LMS = _hdtr_asset_lms()
    HDTR_RECT = _hdtr_crop_rect(HDTR_LMS["base"], BASE_IMG.shape)
    if has_onnx:
        try:
            HDTR_SESSION = _make_ort_session(Path(onnx_path), "hdtr", fp16=HDTR_FP16)
            HDTR_PROVIDER = HDTR_SESSION.get_providers()[0]
            HDTR_MODEL = None
            print(f"HDTR ready: {Path(onnx_path).name} crop {HDTR_RECT}, "
                  f"{HDTR_PROVIDER} (fp16 {HDTR_FP16})")
            return
        except Exception as exc:  # noqa: BLE001
            HDTR_SESSION = None
            print("HDTR ONNX/TensorRT failed, trying PyTorch:", exc)
    if not has_pth:
        return
    import types
    from hdtr_model import Generator as HDTRGenerator
    opt = types.SimpleNamespace(mask_channel=6, ref_channel=3, mouth_size=96,
                                test_batch_size=8, test_workers=0)
    model = HDTRGenerator(opt)
    checkpoint = torch.load(str(HDTR_W), map_location="cpu", weights_only=False)
    state = checkpoint.get("state_dict", checkpoint)
    state = {k.replace("module.", ""): v for k, v in state.items()}
    model.load_state_dict(state)
    model.eval()
    if not has_onnx and onnx_path is not None:
        # one-time export from the local checkpoint; then use the same TRT path
        try:
            dummy = [torch.zeros(1, 3, 96, 96) for _ in range(3)]
            with torch.no_grad():
                torch.onnx.export(model, tuple(dummy), str(onnx_path), opset_version=17,
                                  input_names=list(HDTR_IN_NAMES), output_names=["out"],
                                  do_constant_folding=True)
            HDTR_SESSION = _make_ort_session(Path(onnx_path), "hdtr", fp16=HDTR_FP16)
            HDTR_PROVIDER = HDTR_SESSION.get_providers()[0]
            HDTR_MODEL = None
            print(f"HDTR ready: {Path(onnx_path).name} (exported), {HDTR_PROVIDER}")
            return
        except Exception as exc:  # noqa: BLE001
            print("HDTR ONNX export failed, using PyTorch:", exc)
    HDTR_MODEL = model.to(DEVICE).eval()
    HDTR_PROVIDER = "torch"
    print(f"HDTR ready: {Path(HDTR_W).name}, PyTorch fallback, crop {HDTR_RECT}")


def _hdtr_polys(t: float) -> tuple[np.ndarray, np.ndarray]:
    """Morph outer and inner mouth landmarks from closed (base) to open (wide)."""
    base, wide = HDTR_LMS["base"], HDTR_LMS["wide"]
    t = float(np.clip(t, 0.0, 1.0))
    outer = base[48:60] + t * (wide[48:60] - base[48:60])
    inner = base[60:68] + t * (wide[60:68] - base[60:68])
    return (np.asarray(outer, dtype=np.int32), np.asarray(inner, dtype=np.int32))


def hdtr_restore(small: np.ndarray, t: float) -> np.ndarray:
    """Restore teeth of one final mouth patch with HDTR-Net.

    HDTR works on a nose-to-jaw mouth crop.  Only the inner-mouth (teeth) area
    is copied back, so lips, skin and the Wav2Lip motion stay untouched."""
    if ((HDTR_SESSION is None and HDTR_MODEL is None)
            or HDTR_LMS is None or HDTR_RECT is None or t < 0.08):
        return small
    x0, y0, x1, y1 = HDTR_RECT
    px, py, pw, ph = PATCH
    crop = BASE_IMG[y0:y1, x0:x1].copy()
    sx0, sy0 = max(x0, px), max(y0, py)
    sx1, sy1 = min(x1, px + pw), min(y1, py + ph)
    if sx1 > sx0 and sy1 > sy0:
        # the current generated patch inside the HDTR crop
        crop[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = small[sy0 - py:sy1 - py, sx0 - px:sx1 - px]
    cache_key = (round(float(t), 3), crop.shape[:2], x0, y0)
    cached = _HDTR_MASK_CACHE.get(cache_key)
    if cached is None:
        outer, inner = _hdtr_polys(t)
        shift = np.array([x0, y0], dtype=np.float32)
        outer_c = (outer - shift).astype(np.int32)
        inner_c = (inner - shift).astype(np.int32)
        mouth_mask = np.zeros(crop.shape[:2], np.uint8)
        tooth_mask = np.zeros(crop.shape[:2], np.uint8)
        cv2.fillPoly(mouth_mask, [outer_c], 255)
        cv2.fillPoly(tooth_mask, [inner_c[:7]], 255)
        feather = cv2.GaussianBlur(
            cv2.dilate(tooth_mask, np.ones((9, 9), np.uint8)), (0, 0), 3.0
        ).astype(np.float32) / 255.0
        cached = (outer_c, inner_c, mouth_mask, tooth_mask, feather)
        if len(_HDTR_MASK_CACHE) > 256:
            _HDTR_MASK_CACHE.clear()
        _HDTR_MASK_CACHE[cache_key] = cached
    outer_c, inner_c, mouth_mask, tooth_mask, feather = cached
    mask_img = crop.copy()
    cv2.fillPoly(mask_img, [outer_c], (0, 0, 0))
    lips_mask = mouth_mask - tooth_mask
    tooth_px = crop[(tooth_mask > 0) & (mouth_mask > 0)]
    lip_px = crop[lips_mask > 0]
    mean_tooth = tooth_px.mean(axis=0) if tooth_px.size else np.array([190., 190., 190.], np.float32)
    mean_lip = lip_px.mean(axis=0) if lip_px.size else np.array([95., 95., 175.], np.float32)
    mean_mask = np.zeros_like(crop)
    mean_mask[tooth_mask > 0] = mean_tooth
    mean_mask[lips_mask > 0] = mean_lip
    for i in range(7):
        cv2.line(mean_mask, tuple(inner_c[i]), tuple(inner_c[i + 1]), (0, 0, 0), 1)
    cv2.line(mean_mask, tuple(inner_c[7]), tuple(inner_c[0]), (0, 0, 0), 1)
    crops = [cv2.resize(im, (96, 96)) for im in (mask_img, mean_mask, crop)]
    if HDTR_SESSION is not None:
        feed = {name: im.astype(np.float32).transpose(2, 0, 1)[None] / 255.0
                for name, im in zip(HDTR_IN_NAMES, crops)}
        pred = HDTR_SESSION.run(None, feed)[0][0]
    else:
        inputs = [torch.from_numpy(im / 255.0).permute(2, 0, 1).float().to(DEVICE)[None]
                  for im in crops]
        with torch.no_grad():
            pred = HDTR_MODEL(*inputs)[0].cpu().numpy()
    pred = (np.clip(pred, 0.0, 1.0).transpose(1, 2, 0) * 255.0).astype(np.uint8)
    up = cv2.resize(pred, (x1 - x0, y1 - y0), interpolation=cv2.INTER_CUBIC).astype(np.float32)
    feather = feather[..., None]
    mixed = crop.astype(np.float32) * (1.0 - feather) + up * feather
    mixed = np.clip(mixed, 0, 255).astype(np.uint8)
    out = small.copy()
    if sx1 > sx0 and sy1 > sy0:
        out[sy0 - py:sy1 - py, sx0 - px:sx1 - px] = \
            mixed[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0]
    return out


_HDTR_MASK_CACHE: dict = {}


def _lip_poly_mask(outer: np.ndarray, inner: np.ndarray, shape: tuple[int, int],
                   ox: float = 0.0, oy: float = 0.0) -> np.ndarray:
    """Soft lip mask (outer lip polygon minus mouth opening) in patch coords."""
    h, w = shape[:2]
    m = np.zeros((h, w), np.uint8)
    o = (outer - np.array([ox, oy], dtype=np.float32)).astype(np.int32)
    i = (inner - np.array([ox, oy], dtype=np.float32)).astype(np.int32)
    cv2.fillPoly(m, [o], 255)
    cv2.fillPoly(m, [i], 0)
    return cv2.GaussianBlur(m, (0, 0), 1.2).astype(np.float32) / 255.0


def _lip_target() -> tuple[np.ndarray, np.ndarray] | None:
    """Mean/std Lab of the portrait lips as displayed (with ui.avatar_blur)."""
    global LIP_TARGET
    if LIP_TARGET is not None:
        return LIP_TARGET
    if HDTR_LMS is None or BASE_IMG is None:
        return None
    outer, inner = _hdtr_polys(0.0)
    mask = _lip_poly_mask(outer, inner, BASE_IMG.shape)
    img = BASE_IMG
    if UI_BLUR > 0.01:
        img = cv2.GaussianBlur(img, (0, 0), max(0.1, UI_BLUR))
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    px = lab[mask > 0.5]
    if px.size < 100:
        return None
    LIP_TARGET = (px.mean(axis=0), px.std(axis=0) + 1e-6)
    return LIP_TARGET


def match_lip_color(patch: np.ndarray, mask: np.ndarray | None) -> np.ndarray:
    """Match the generated lip colour/texture distribution to the portrait.

    Wav2Lip paints warmer/brighter lips than the fine-tuned portrait.  Lines
    the Lab mean and spread of the lip pixels up with the portrait (including
    the client-side avatar blur), while leaving teeth, skin and the mouth
    motion untouched.  Lip geometry is already corrected via mouth_dx/width.
    """
    if LIP_MATCH <= 0.001 or mask is None:
        return patch
    target = _lip_target()
    if target is None:
        return patch
    sel = mask > 0.5
    if int(sel.sum()) < 60:
        return patch
    lab = cv2.cvtColor(patch, cv2.COLOR_BGR2LAB).astype(np.float32)
    # use the mask for statistics (weighted mean/std)
    w = mask[sel][:, None]
    src = lab[sel]
    sm = (src * w).sum(axis=0) / max(1e-6, float(w.sum()))
    ss = np.sqrt(((src - sm) ** 2 * w).sum(axis=0) / max(1e-6, float(w.sum()))) + 1e-6
    tm, ts = target
    norm = (lab - sm) * (ts / ss) + tm
    blend = np.clip(mask * LIP_MATCH, 0.0, 1.0)[..., None]
    out = lab * (1.0 - blend) + norm * blend
    return cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def shift_mouth(patch: np.ndarray, dx: float, sx: float = 1.0,
                cx: float | None = None, cy: float | None = None) -> np.ndarray:
    """Move and horizontally scale only the mouth area, not the face edges.

    The wider wav2lip-hq crop makes Wav2Lip's mouth sit a few pixels left of
    and wider than the portrait mouth. The correction therefore has full
    strength at lips/teeth and fades smoothly to zero well before the patch
    border, so chin/jaw/cheek contours stay aligned with the base portrait and
    no ghost rim appears. Nose/nostrils above the mouth also stay untouched."""
    if abs(dx) < 0.05 and abs(sx - 1.0) < 0.001:
        return patch
    h, w = patch.shape[:2]
    cx = (w / 2.0) if cx is None else float(cx)
    cy = (h / 2.0) if cy is None else float(cy)
    sx = max(0.2, float(sx))
    inv = 1.0 / sx
    key = (h, w, cx, cy)
    geom = _SHIFT_GEOM_CACHE.get(key)
    if geom is None:
        ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
        # full correction around the mouth, smooth falloff to zero at the patch rim
        ax = np.abs(xs - cx)
        ay = np.abs(ys - cy)
        wx = np.clip((0.96 * w / 2.0 - ax) / (0.96 * w / 2.0 - 0.56 * w / 2.0), 0.0, 1.0)
        wy = np.clip((0.90 * h / 2.0 - ay) / (0.90 * h / 2.0 - 0.32 * h / 2.0), 0.0, 1.0)
        wx = wx * wx * (3.0 - 2.0 * wx)
        wy = wy * wy * (3.0 - 2.0 * wy)
        geom = (ys, xs, wx * wy)
        _SHIFT_GEOM_CACHE[key] = geom
    ys, xs, weight = geom
    map_x = xs + ((inv - 1.0) * (xs - cx) - float(dx)) * weight
    return cv2.remap(patch, map_x, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


_SHIFT_GEOM_CACHE: dict = {}


def _trt_providers(cache_dir: Path, fp16: bool = True) -> list:
    return [("TensorrtExecutionProvider", {
        "trt_fp16_enable": bool(fp16),
        "trt_engine_cache_enable": True,
        "trt_engine_cache_path": str(cache_dir),
        "trt_timing_cache_enable": True,
    }), "CUDAExecutionProvider", "CPUExecutionProvider"]


def _make_ort_session(path: Path, cache_name: str, fp16: bool = True):
    """onnxruntime session: TensorRT (cached engine) first, CUDA/CPU as fallback.

    GFPGAN-1024 must run with ``fp16=False`` in TensorRT: with FP16 the engine
    performs no error but returns a flat, image-less tensor (verified against
    CPU: mean abs difference 0.46, while FP32 gives 0.0003).
    """
    import onnxruntime

    TRT_CACHE.mkdir(parents=True, exist_ok=True)
    try:
        if enable_tensorrt():
            cache_dir = TRT_CACHE / (cache_name if fp16 else cache_name + "_fp32")
            sess = onnxruntime.InferenceSession(str(path), providers=_trt_providers(cache_dir, fp16))
            return sess
    except Exception as exc:  # noqa: BLE001
        print(f"tensorrt session failed for {path.name}: {exc}")
    return onnxruntime.InferenceSession(str(path), providers=["CUDAExecutionProvider", "CPUExecutionProvider"])


def _w2l256_alpha_constant(onnx_path: Path) -> float | None:
    """The a_alpha value baked into the exported Wav2Lip-256 ONNX (scalar Constant)."""
    return alpha_constant(onnx_path)


def _w2l256_patch_alpha(src: Path, value: float, dst: Path) -> None:
    """Write a copy of the ONNX with the baked a_alpha scalar Constant replaced."""
    patch_alpha(src, value, dst)


class _W2LExport(torch.nn.Module):
    """Wraps Wav2Lip256 so the a_alpha gain is baked into the exported ONNX."""

    def __init__(self, model, a_alpha: float) -> None:
        super().__init__()
        self.model = model
        self.a_alpha = a_alpha

    def forward(self, audio: torch.Tensor, face: torch.Tensor) -> torch.Tensor:
        return self.model(audio, face, a_alpha=self.a_alpha)


def _make_wav2lip_session(model) -> tuple[object | None, str]:
    """Wav2Lip 96/256 as ONNX, run with TensorRT FP16 (fallback CUDA, then PyTorch)."""
    TRT_DIR.mkdir(parents=True, exist_ok=True)
    TRT_CACHE.mkdir(parents=True, exist_ok=True)
    onnx_path = W2L_ONNX_CFG or ROOT / "models" / "wav2lip" / ("wav2lip256.onnx" if SIZE == 256 else "wav2lip96.onnx")
    cache_name = "wav2lip256" if SIZE == 256 else "wav2lip96"
    if SIZE == 256 and onnx_path.exists():
        baked = _w2l256_alpha_constant(onnx_path)
        if baked is not None and abs(baked - A_ALPHA) > 0.001:
            variant = onnx_path.with_name(onnx_path.stem + f"_a{A_ALPHA:g}.onnx")
            if not variant.exists():
                _w2l256_patch_alpha(onnx_path, A_ALPHA, variant)
            onnx_path = variant
            cache_name = f"wav2lip256_a{A_ALPHA:g}"
    onnx_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if not onnx_path.exists():
            if model is None:
                raise RuntimeError(f"{onnx_path} missing and no PyTorch model loaded")
            model.cpu().eval()
            export_model = _W2LExport(model, A_ALPHA) if SIZE == 256 else model
            export_model.eval()
            with torch.no_grad():
                torch.onnx.export(
                    export_model, (torch.zeros(2, 1, 80, 16), torch.zeros(2, 6, SIZE, SIZE)),
                    str(onnx_path), input_names=["audio", "face"], output_names=["out"],
                    dynamic_axes={"audio": {0: "batch"}, "face": {0: "batch"}, "out": {0: "batch"}},
                    opset_version=17)
            print("wav2lip onnx exported:", onnx_path.name)
        import onnxruntime

        if enable_tensorrt():
            sess = onnxruntime.InferenceSession(str(onnx_path), providers=_trt_providers(TRT_CACHE / cache_name))
            if "Tensorrt" in sess.get_providers()[0]:
                return sess, "tensorrt"
        sess = onnxruntime.InferenceSession(str(onnx_path), providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
        return sess, sess.get_providers()[0]
    except Exception as exc:  # noqa: BLE001
        print("wav2lip onnx/tensorrt failed, using PyTorch:", exc)
        return None, "torch"


def load() -> None:
    global MODEL, FACE, RESTORER, ORIG_PATCH, ORIG_HF, GPEN, GPEN_IN, GPEN_SIZE, EVERY_FRAME, BOX, PATCH
    global ACTIVE_RESTORER, RESTORER_WANTED, GPEN_W, GFPGAN_W, TEETH, GPEN_BLEND, CKPT, SIZE, ARCH, OPEN_SCALE
    global SMOOTH_TEMPORAL, HF_DETAIL, EXPOSURE_MATCH, SHARPNESS, ALIGN_ENHANCER
    global ENHANCER_NAME, GFPGAN_WEIGHT, STAGE2, STAGE2_W, STAGE2_IN, STAGE2_SIZE, STAGE2_DTYPE, STAGE2_BLEND
    global ENH_FP16, STAGE2_FP16
    global KPS96, ENH_M, STAGE2_M
    global W2L_SESSION, W2L_PROVIDER, GPEN_PROVIDER, GPEN_DTYPE, ENH_W_IN, ENH_W_VALUE, ENH_W_DTYPE
    global A_ALPHA, BATCH, PROFILE, W2L_ONNX_CFG
    global FACE_MODE, HDTR_W, HDTR_MODEL, HDTR_LMS, HDTR_RECT, BASE_IMG
    global HDTR_SESSION, HDTR_PROVIDER, HDTR_ONNX, HDTR_FP16
    global MOUTH_DX, MOUTH_WIDTH, MOUTH_CX, MOUTH_CY, LIP_MATCH, UI_BLUR, LIP_TARGET
    _ckpt_given = False
    MOUTH_DX = 0.0
    MOUTH_WIDTH = 1.0
    MOUTH_CX = 0.0
    MOUTH_CY = 0.0
    LIP_MATCH = 0.0
    UI_BLUR = 0.0
    LIP_TARGET = None
    HDTR_MODEL = None
    HDTR_SESSION = None
    HDTR_PROVIDER = "torch"
    HDTR_ONNX = None
    HDTR_FP16 = True
    HDTR_LMS = None
    HDTR_RECT = None
    HDTR_W = None
    FACE_MODE = 0
    STAGE2 = None
    STAGE2_W = None
    STAGE2_BLEND = 0.9
    STAGE2_FP16 = True
    ENH_FP16 = True
    ALIGN_ENHANCER = False
    ENH_M = None
    STAGE2_M = None
    KPS96 = None
    try:
        _cfg = json.loads((ROOT / "config" / "nora.json").read_text(encoding="utf-8"))
        _lipsync = _cfg.get("lipsync") or {}
        PROFILE = str(_lipsync.get("profile") or "wav2lip-rt")
        _prof = dict((_lipsync.get("profiles") or {}).get(PROFILE) or {})
        _lipsync = {**_lipsync, **_prof}
        EVERY_FRAME = bool(_lipsync.get("every_frame", True))
        TEETH = bool(_lipsync.get("teeth", True))
        SMOOTH_TEMPORAL = float(np.clip(
            _lipsync.get("interpolation_weight", _lipsync.get("smooth_temporal", 0.0)), 0.0, 0.95))
        SHARPNESS = float(np.clip(_lipsync.get("sharpness", 0.0), 0.0, 2.0))
        HF_DETAIL = float(np.clip(_lipsync.get("hf_detail", 0.85), 0.0, 2.0))
        EXPOSURE_MATCH = float(np.clip(_lipsync.get("exposure_match", 1.0), 0.0, 1.0))
        OPEN_SCALE = float(np.clip(_lipsync.get("open_scale", 1.0), 0.0, 3.0))
        MOUTH_DX = float(np.clip(_lipsync.get("mouth_dx", 0.0), -80.0, 80.0))
        MOUTH_WIDTH = float(np.clip(_lipsync.get("mouth_width", 1.0), 0.6, 1.4))
        FACE_MODE = int(np.clip(_lipsync.get("face_mode", 0), 0, 1))
        LIP_MATCH = float(np.clip(_lipsync.get("lip_match", 0.0), 0.0, 1.0))
        _ui = _cfg.get("ui") or {}
        UI_BLUR = float(np.clip(_ui.get("avatar_blur", 0.0) or 0.0, 0.0, 12.0))
        ARCH = str(_lipsync.get("architecture") or "wav2lip").lower()
        A_ALPHA = float(_lipsync.get("a_alpha", 2.0))
        # enhancer: {"profile": name, "profiles": {name: {"type", "model", "blend"}}}
        _enh = _lipsync.get("enhancer")
        _enh_profiles = {}
        if isinstance(_enh, dict):
            ENHANCER_NAME = str(_enh.get("profile") or "gpen")
            _enh_profiles = dict(_enh.get("profiles") or {})
            _enh = dict(_enh_profiles.get(ENHANCER_NAME) or {})
        else:
            ENHANCER_NAME = str(_enh or "gpen")
            _enh = {"type": ENHANCER_NAME}
        _teeth_cfg = _enh.get("teeth_restore") if isinstance(_enh, dict) else None
        if isinstance(_enh, dict):
            # enhancer-specific mouth overrides are calibrated for the HQ crop
            # (face_mode 1); on the normal 0 crop they would move a correctly
            # aligned mouth by several pixels.
            if FACE_MODE == 1:
                if "mouth_dx" in _enh:
                    MOUTH_DX = float(np.clip(_enh.get("mouth_dx"), -80.0, 80.0))
                if "mouth_width" in _enh:
                    MOUTH_WIDTH = float(np.clip(_enh.get("mouth_width"), 0.6, 1.4))
            if "lip_match" in _enh:
                LIP_MATCH = float(np.clip(_enh.get("lip_match"), 0.0, 1.0))
        if isinstance(_teeth_cfg, dict) and str(_teeth_cfg.get("type") or "").lower() == "hdtr":
            # `model` is the ONNX/TensorRT model; the sibling .pth is only the
            # fallback / export source. Old configs (model=.pth + onnx=...) work too.
            _model = resolve_path(
                _teeth_cfg.get("model") or "../models/hdtr/lip-clarity-model.onnx")
            if _model.suffix.lower() == ".onnx":
                HDTR_ONNX = _model
                HDTR_W = _model.with_suffix(".pth")
            else:
                HDTR_W = _model
                if _teeth_cfg.get("onnx"):
                    HDTR_ONNX = resolve_path(_teeth_cfg["onnx"])
            HDTR_FP16 = bool(_teeth_cfg.get("trt_fp16", True))
        RESTORER_WANTED = str(_enh.get("type") or ENHANCER_NAME).lower()
        ALIGN_ENHANCER = bool(_enh.get("align", False))
        ENH_FP16 = bool(_enh.get("trt_fp16", True))
        GPEN_BLEND = float(_enh.get("blend", _lipsync.get("gpen_blend", 0.78)))
        if RESTORER_WANTED == "hybrid":
            def _stage(val):
                if isinstance(val, str):
                    return dict(_enh_profiles.get(val) or {})
                return dict(val or {})
            _s1 = _stage(_enh.get("stage1"))
            _s2 = _stage(_enh.get("stage2"))
            ALIGN_ENHANCER = True
            _enh = _s1
            RESTORER_WANTED = str(_s1.get("type") or "gpen-rt").lower()
            GPEN_BLEND = float(_s1.get("blend", 0.78))
            STAGE2_BLEND = float(_s2.get("blend", 0.9))
            STAGE2_FP16 = bool(_s2.get("trt_fp16", True))
            if _s2.get("model"):
                STAGE2_W = resolve_path(_s2["model"])
            print(f"hybrid enhancer: stage1 {RESTORER_WANTED} (blend {GPEN_BLEND}), "
                  f"stage2 (blend {STAGE2_BLEND})")
        GFPGAN_WEIGHT = float(_enh.get("weight", 0.5))
        ENH_W_VALUE = float(_enh.get("fidelity", _enh.get("w", 0.9)))
        if _enh.get("model"):
            _model = resolve_path(_enh["model"])
            if (RESTORER_WANTED.startswith("gpen") or RESTORER_WANTED.startswith("gfpgan-rt")
                    or RESTORER_WANTED.startswith("restoreformer")
                    or RESTORER_WANTED.startswith("codeformer")):
                GPEN_W = _model
            elif RESTORER_WANTED.startswith("gfpgan"):
                GFPGAN_W = _model
        elif _lipsync.get("gpen_model"):
            GPEN_W = resolve_path(_lipsync["gpen_model"])
        if _lipsync.get("checkpoint"):
            CKPT = resolve_path(_lipsync["checkpoint"])
            _ckpt_given = True
        if _lipsync.get("model"):
            W2L_ONNX_CFG = resolve_path(_lipsync["model"])
        elif _lipsync.get("onnx"):
            W2L_ONNX_CFG = resolve_path(_lipsync["onnx"])
    except Exception as exc:  # noqa: BLE001
        print(f"[lipsync] invalid config/nora.json: {exc}", flush=True)
        raise RuntimeError(f"lipsync configuration invalid: {exc}") from exc
    # the 256 model works on 256 px faces and needs its own class
    SIZE = 256 if ARCH.startswith("wav2lip256") else 96
    BATCH = 8 if SIZE == 256 else 24
    if not _ckpt_given:
        # default checkpoint, only needed if the ONNX path falls back to PyTorch
        CKPT = ROOT / "models" / "wav2lip" / "checkpoints" / (
            "wav2lip256.pth" if SIZE == 256 else "wav2lip_gan.pth")
    onnx_path = W2L_ONNX_CFG or ROOT / "models" / "wav2lip" / ("wav2lip256.onnx" if SIZE == 256 else "wav2lip96.onnx")
    print(f"profile {PROFILE}, architecture {ARCH}, size {SIZE}, onnx {onnx_path.name}, a_alpha {A_ALPHA}")
    W2L_SESSION, W2L_PROVIDER = None, "torch"
    model = None
    if onnx_path.exists():
        # ONNX/TensorRT first: the PyTorch checkpoint is not loaded at all then
        try:
            W2L_SESSION, W2L_PROVIDER = _make_wav2lip_session(None)
        except Exception as exc:  # noqa: BLE001
            print("wav2lip onnx setup failed:", exc)
    if W2L_SESSION is None:
        # fallback (or the ONNX model has to be exported first)
        model = Wav2Lip256() if SIZE == 256 else Wav2Lip()
        ckpt = torch.load(CKPT, map_location=DEVICE, weights_only=False)
        state = ckpt.get("state_dict", ckpt)
        # the released non-GAN checkpoint keeps its DataParallel prefix
        state = {k[len("module."):] if k.startswith("module.") else k: v for k, v in state.items()}
        model.load_state_dict(state)
        try:
            W2L_SESSION, W2L_PROVIDER = _make_wav2lip_session(model)
        except Exception as exc:  # noqa: BLE001
            print("wav2lip onnx setup failed:", exc)
        MODEL = model.to(DEVICE).eval()

    # GPEN-BFR-512 is the restorer that was chosen after the comparison; GFPGAN
    # is only the fallback and is reported as such, so a missing model cannot
    # silently downgrade the mouth
    if (RESTORER_WANTED.startswith("gpen") or RESTORER_WANTED.startswith("gfpgan-rt")
            or RESTORER_WANTED.startswith("restoreformer")
            or RESTORER_WANTED.startswith("codeformer")):
        if GPEN_W.exists():
            GPEN = _make_ort_session(GPEN_W, "gpen", fp16=ENH_FP16)
            inputs = list(GPEN.get_inputs())
            img_in = next((i for i in inputs if len(i.shape) == 4), inputs[0])
            GPEN_IN = img_in.name
            GPEN_SIZE = int(img_in.shape[2] or 512)
            GPEN_DTYPE = np.float16 if "float16" in str(img_in.type) else np.float32
            w_in = next((i for i in inputs if i.name == "w"), None)
            if w_in is not None:
                ENH_W_IN = w_in.name
                ENH_W_DTYPE = np.float64 if "double" in str(w_in.type) else np.float32
            GPEN_PROVIDER = GPEN.get_providers()[0]
            # the header should show the profile that was chosen (gpen-256-rt,
            # restoreformer-rt, ...), not just the model size
            ACTIVE_RESTORER = ENHANCER_NAME
            print(f"{ACTIVE_RESTORER} ready: {GPEN_PROVIDER} ({np.dtype(GPEN_DTYPE).name})")
            if STAGE2_W is not None and STAGE2_W.exists():
                STAGE2 = _make_ort_session(STAGE2_W, "gpen", fp16=STAGE2_FP16)
                inputs2 = list(STAGE2.get_inputs())
                img2 = next((i for i in inputs2 if len(i.shape) == 4), inputs2[0])
                STAGE2_IN = img2.name
                STAGE2_SIZE = int(img2.shape[2] or 512)
                STAGE2_DTYPE = np.float16 if "float16" in str(img2.type) else np.float32
                print(f"stage2 ready: {STAGE2_W.name} (input {STAGE2_SIZE}, "
                      f"{np.dtype(STAGE2_DTYPE).name})")
        elif GFPGAN_W.exists():
            with gfpgan_weights_root():
                RESTORER = GFPGANer(model_path=str(GFPGAN_W), upscale=2, arch="clean",
                                    channel_multiplier=2, bg_upsampler=None, device=DEVICE)
            ACTIVE_RESTORER = "gfpgan"
            print(f"GPEN missing at {GPEN_W}; GFPGAN active as fallback")
        else:
            print("neither GPEN nor GFPGAN found; mouth stays soft")
    elif RESTORER_WANTED.startswith("gfpgan") and GFPGAN_W.exists():
        with gfpgan_weights_root():
            RESTORER = GFPGANer(model_path=str(GFPGAN_W), upscale=2, arch="clean",
                                channel_multiplier=2, bg_upsampler=None, device=DEVICE)
        ACTIVE_RESTORER = "gfpgan"
        print("gfpgan ready")

    img = cv2.imread(str(IMG))
    BASE_IMG = img
    BOX, PATCH, _kps = derive_cached(img)
    if FACE_MODE == 1:
        # wav2lip-onnx-HQ facemode 1: square-ish crop instead of the portrait
        # crop; the face is smaller in the 96 px input, which damps mouth opening
        bx, by, bw, bh = BOX
        # wav2lip-onnx-HQ crops 172 px wide where mode 0 uses 132 px: 30 %
        # more face width in the same height.  Apply the same relative widening
        # to the landmark crop (the face then sits smaller in the 96 px input).
        nw = int(round(bw * 172.0 / 132.0))
        nx = int(round(bx + bw / 2.0 - nw / 2.0))
        nx = max(0, min(img.shape[1] - nw, nx))
        BOX = (nx, by, nw, bh)
        print(f"face_mode 1 (square crop): face {BOX}")
    if _kps is not None:
        MOUTH_CX = float((_kps[3][0] + _kps[4][0]) / 2.0 - PATCH[0])
        MOUTH_CY = float((_kps[3][1] + _kps[4][1]) / 2.0 - PATCH[1])
    else:
        MOUTH_CX = PATCH[2] / 2.0
        MOUTH_CY = PATCH[3] / 2.0
    if _kps is not None:
        bx0, by0, bw0, bh0 = BOX
        KPS96 = ((_kps - np.array([bx0, by0], dtype=np.float32))
                 * np.array([SIZE / float(bw0), SIZE / float(bh0)], dtype=np.float32))
        if ALIGN_ENHANCER:
            if GPEN is not None:
                ENH_M = _align_matrix(KPS96, GPEN_SIZE)
            if STAGE2 is not None:
                STAGE2_M = _align_matrix(KPS96, STAGE2_SIZE)
            if ENH_M is None:
                print("alignment not available (no landmarks), enhancer stays unaligned")
    x, y, w, h = BOX
    face = img[y:y + h, x:x + w]
    face = cv2.resize(face, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    masked = face.copy()
    masked[SIZE // 2:] = 0
    FACE = np.concatenate((masked, face), axis=2).astype(np.float32) / 255.0
    px, py, pw, ph = PATCH
    ORIG_PATCH = img[py:py + ph, px:px + pw].astype(np.float32)
    ORIG_HF = ORIG_PATCH - cv2.GaussianBlur(ORIG_PATCH, (0, 0), 2.0)
    if HDTR_W is not None:
        try:
            _load_hdtr()
            if HDTR_MODEL is not None and ACTIVE_RESTORER in ("none", "", None):
                ACTIVE_RESTORER = ENHANCER_NAME
            if HDTR_SESSION is not None and ACTIVE_RESTORER in ("none", "", None):
                ACTIVE_RESTORER = ENHANCER_NAME
        except Exception as exc:  # noqa: BLE001
            HDTR_MODEL = None
            print("HDTR setup failed:", exc)
    print(f"model ready on {DEVICE}, face {BOX}, restorer {ACTIVE_RESTORER} ({ENHANCER_NAME}),"
          f" wav2lip {W2L_PROVIDER}, gpen {GPEN_PROVIDER}")


def resample(pcm: np.ndarray, src: int, dst: int = 16000) -> np.ndarray:
    if src == dst:
        return pcm
    if len(pcm) == 0:
        return pcm.astype(np.float32)
    import soxr
    return np.asarray(
        soxr.resample(np.asarray(pcm, dtype=np.float32), src, dst, quality="HQ"),
        dtype=np.float32)


def sync(pcm_i16: np.ndarray, rate: int, progress_id: str | None = None,
         frame_start: int = 0, frame_count: int | None = None) -> dict:
    assert (W2L_SESSION is not None or MODEL is not None) and FACE is not None
    global PREV_PATCH
    PREV_PATCH = None  # never blend the first frame of a sentence with the last one
    _set_progress(progress_id, 0)
    mel, total_frames = _mel_for_audio(pcm_i16, rate)

    chunks = []
    i = 0
    while i < total_frames:
        start = int(i * 80 / FPS)
        if start + 16 > mel.shape[1]:
            break
        chunks.append(mel[:, start:start + 16])
        i += 1
    if frame_count is not None:
        chunks = chunks[max(0, int(frame_start)):max(0, int(frame_start)) + max(1, int(frame_count))]
    if not chunks:
        _set_progress(progress_id, 100)
        return {"fps": FPS, "box": list(BOX), "patch": list(PATCH), "size": SIZE,
                "frames": [], "openness": [], "total_frames": total_frames,
                "frame_start": max(0, int(frame_start))}
    _set_progress(progress_id, 2)

    # crop rectangle inside the 96x96 face that maps to PATCH
    bx, by, bw, bh = BOX
    px, py, pw, ph = PATCH
    cx0 = int(round((px - bx) / bw * SIZE))
    cy0 = int(round((py - by) / bh * SIZE))
    cx1 = int(round((px + pw - bx) / bw * SIZE))
    cy1 = int(round((py + ph - by) / bh * SIZE))

    # colour statistics of the untouched face crop, used to keep the generated
    # frames from drifting brighter or warmer than the portrait
    orig = (FACE[:, :, 3:] * 255.0)
    orig_mean = orig.reshape(-1, 3).mean(axis=0)

    # Pass 1: Wav2Lip frames. Keeping them in memory (96x96) lets us know the
    # mouth-opening range of the whole utterance before HDTR masks are built.
    raw_faces: list[np.ndarray] = []
    raw_open: list[float] = []
    batch_size = BATCH
    for offset in range(0, len(chunks), batch_size):
        part = chunks[offset:offset + batch_size]
        n_valid = len(part)
        if W2L_SESSION is not None and n_valid < batch_size:
            # TensorRT builds one engine per batch shape: always feed the full
            # batch (padded with the last frame) and drop the extra frames
            part = part + [part[-1]] * (batch_size - n_valid)
        mels = np.stack(part)[:, :, :, np.newaxis]  # (B, 80, 16, 1)
        imgs = np.tile(FACE, (len(part), 1, 1, 1))
        if W2L_SESSION is not None:
            out_np = W2L_SESSION.run(None, {
                "audio": mels.transpose(0, 3, 1, 2).astype(np.float32),
                "face": imgs.transpose(0, 3, 1, 2).astype(np.float32)})[0]
            arr = (out_np.transpose(0, 2, 3, 1) * 255.0).astype(np.float32)
        else:
            mt = torch.FloatTensor(mels.transpose(0, 3, 1, 2)).to(DEVICE)
            it = torch.FloatTensor(imgs.transpose(0, 3, 1, 2)).to(DEVICE)
            with torch.no_grad():
                # the 256 model has its own audio gain knob (it is weak at 1.0)
                out = MODEL(mt, it, a_alpha=A_ALPHA) if SIZE == 256 else MODEL(mt, it)
            arr = (out.cpu().numpy().transpose(0, 2, 3, 1) * 255.0).astype(np.float32)
        if W2L_SESSION is not None:
            arr = arr[:n_valid]
        for frame in arr:
            mean = frame.reshape(-1, 3).mean(axis=0)
            frame = np.clip(frame + (orig_mean - mean), 0, 255)
            face_u8 = frame.astype(np.uint8)
            crop = face_u8[cy0:cy1, cx0:cx1]
            # how dark the inside of the mouth is: a proxy for how far the lips
            # are apart. Feeding this to the sharp rendered mouth states keeps
            # the timing of the model but the resolution of the portrait.
            inner = crop[int(crop.shape[0] * 0.18):int(crop.shape[0] * 0.52),
                         int(crop.shape[1] * 0.20):int(crop.shape[1] * 0.80)]
            raw_open.append(float(inner.mean()))
            raw_faces.append(face_u8)
        _set_progress(progress_id, 2 + int(48 * (offset + n_valid) / len(chunks)))

    # pass 1 (Wav2Lip) is done; the per-frame enhancer/HDTR pass is the other half
    _set_progress(progress_id, 50)

    # Fixed calibration against the closed-mouth portrait instead of stretching
    # every block to its own maximum. A barely opened mouth can therefore no
    # longer be reported as "wide open" just because its block was quiet.
    closed_ref = 128.0
    if ORIG_PATCH is not None and ORIG_PATCH.size:
        oh, ow = ORIG_PATCH.shape[:2]
        inner0 = ORIG_PATCH[int(oh * 0.18):int(oh * 0.52),
                            int(ow * 0.20):int(ow * 0.80)]
        if inner0.size:
            closed_ref = float(inner0.mean())
    # Measured Wav2Lip inner-mouth levels for this portrait/voice: its closed
    # output sits about 10 levels above the untouched portrait mean while a
    # visibly open mouth is only about 3 levels below it. Fixed bounds keep a
    # quiet block from being stretched to "wide open".
    closed_level = closed_ref + 9.5
    open_level = closed_ref - 3.0
    span = max(1.0, closed_level - open_level)
    norm = [round(min(1.0, max(0.0, (closed_level - v) / span)), 3) for v in raw_open]

    orig_patch_resized = (cv2.resize(ORIG_PATCH, (pw, ph)).astype(np.float32)
                          if ORIG_PATCH is not None else None)
    orig_hf_resized = (cv2.resize(ORIG_HF, (pw, ph), interpolation=cv2.INTER_LANCZOS4)
                       if ORIG_HF is not None else None)
    frames: list[str] = []
    frame_index = 0
    last_restored = None
    for raw_index, face_u8 in enumerate(raw_faces):
        t = norm[raw_index] if raw_index < len(norm) else 0.0
        if EMIT_FRAMES:
            rc = None
            if GPEN is not None and (EVERY_FRAME or frame_index % 2 == 0):
                try:
                    if ALIGN_ENHANCER and ENH_M is not None:
                        # Deep-Live-Cam style: align the Wav2Lip face to the
                        # FFHQ 5-point template, enhance, then sample the
                        # mouth rectangle directly from the aligned output.
                        raw_al = _warp_to_aligned(face_u8, ENH_M, GPEN_SIZE)
                        blob = preprocess_gpen(raw_al, GPEN_SIZE)
                        feed = {GPEN_IN: blob}
                        if ENH_W_IN:
                            feed[ENH_W_IN] = np.array([ENH_W_VALUE], dtype=ENH_W_DTYPE)
                        out = GPEN.run(None, feed)[0]
                        g1 = postprocess_gpen(out)
                        raw_big = cv2.resize(raw_al, (g1.shape[1], g1.shape[0]),
                                             interpolation=cv2.INTER_LANCZOS4)
                        g1 = cv2.addWeighted(g1, GPEN_BLEND, raw_big,
                                             1.0 - GPEN_BLEND, 0)
                        if STAGE2 is not None and STAGE2_M is not None:
                            # second stage: GPEN 512 -> GFPGAN 1024
                            in2 = g1
                            if in2.shape[1] != STAGE2_SIZE or in2.shape[0] != STAGE2_SIZE:
                                in2 = cv2.resize(g1, (STAGE2_SIZE, STAGE2_SIZE),
                                                 interpolation=cv2.INTER_LANCZOS4)
                            blob2 = preprocess_gpen(in2, STAGE2_SIZE, STAGE2_DTYPE)
                            out2 = STAGE2.run(None, {STAGE2_IN: blob2})[0]
                            g2 = postprocess_gpen(out2)
                            prev_big = cv2.resize(g1, (g2.shape[1], g2.shape[0]),
                                                  interpolation=cv2.INTER_LANCZOS4)
                            g2 = cv2.addWeighted(g2, STAGE2_BLEND, prev_big,
                                                 1.0 - STAGE2_BLEND, 0)
                            rc = _aligned_patch(g2, STAGE2_M, STAGE2_SIZE, g2.shape[1],
                                                (cx0, cy0, cx1, cy1), pw, ph)
                        else:
                            rc = _aligned_patch(g1, ENH_M, GPEN_SIZE, g1.shape[1],
                                                (cx0, cy0, cx1, cy1), pw, ph)
                    else:
                        blob = preprocess_gpen(face_u8, GPEN_SIZE)
                        feed = {GPEN_IN: blob}
                        if ENH_W_IN:
                            feed[ENH_W_IN] = np.array([ENH_W_VALUE], dtype=ENH_W_DTYPE)
                        out = GPEN.run(None, feed)[0]
                        # keep GPEN's own 512 px output: the mouth crop is taken
                        # from it directly. Downscaling it to 3x and upscaling the
                        # patch again threw away the detail GPEN had just built.
                        g = postprocess_gpen(out)
                        side = g.shape[1]
                        raw_big = cv2.resize(face_u8, (side, side),
                                             interpolation=cv2.INTER_LANCZOS4)
                        # GPEN alone looks retouched (skin plastic, teeth grey), so
                        # keep a part of the raw model output for life
                        last_restored = cv2.addWeighted(g, GPEN_BLEND, raw_big,
                                                        1.0 - GPEN_BLEND, 0)
                except Exception:
                    last_restored = None
                    rc = None
            elif RESTORER is not None and frame_index % 2 == 0:
                big = cv2.resize(face_u8, (320, 320), interpolation=cv2.INTER_LANCZOS4)
                try:
                    # GFPGANer.enhance returns (cropped, restored, restored_img);
                    # with has_aligned/paste_back=False the third value is None
                    _, restored_faces, _ = RESTORER.enhance(
                        big, has_aligned=True, only_center_face=True,
                        paste_back=False, weight=GFPGAN_WEIGHT)
                    restored = restored_faces[0] if restored_faces else big
                    # same blend rule as GPEN: part raw model keeps the face alive
                    raw_big = cv2.resize(face_u8, (restored.shape[1], restored.shape[0]),
                                         interpolation=cv2.INTER_LANCZOS4)
                    last_restored = cv2.addWeighted(restored, GPEN_BLEND, raw_big,
                                                    1.0 - GPEN_BLEND, 0)
                except Exception:
                    last_restored = big
            if rc is None:
                if last_restored is not None:
                    hh, ww = last_restored.shape[:2]
                    sx, sy = ww / SIZE, hh / SIZE
                    rc = last_restored[int(cy0 * sy):int(cy1 * sy), int(cx0 * sx):int(cx1 * sx)]
                else:
                    rc = face_u8[cy0:cy1, cx0:cx1]
            out_w, out_h = pw, ph
            small = cv2.resize(rc, (out_w, out_h), interpolation=cv2.INTER_LANCZOS4)
            # put the sharpness of the portrait back: add the high frequency
            # detail of the untouched region. Only without an enhancer: the
            # high frequencies are from the closed-mouth portrait and would
            # ghost the lip/teeth edges of an enhancer-sharpened mouth.
            if HF_DETAIL > 0.001 and ORIG_HF is not None and GPEN is None and HDTR_MODEL is None and HDTR_SESSION is None:
                hf = orig_hf_resized
                small = np.clip(small.astype(np.float32) + HF_DETAIL * hf, 0, 255).astype(np.uint8)
            if TEETH:
                small = enhance_teeth(small)
            # the 256 model brings its own colour balance; the ring-based
            # exposure match tints its mouth region yellow-green, so it is
            # only used for the 96 px patches it was tuned for
            if EXPOSURE_MATCH > 0.001 and SIZE == 96:
                ref = orig_patch_resized.astype(np.uint8)
                matched = match_exposure(small, ref)
                if EXPOSURE_MATCH >= 0.999:
                    small = matched
                else:
                    small = cv2.addWeighted(matched, EXPOSURE_MATCH,
                                             small, 1.0 - EXPOSURE_MATCH, 0)
            if ORIG_PATCH is not None and abs(OPEN_SCALE - 1.0) > 0.001:
                # mouth openness: <1 damps toward the closed portrait mouth,
                # >1 extrapolates away from it (opens further)
                orig_u8 = orig_patch_resized
                small = np.clip(orig_u8 + (small.astype(np.float32) - orig_u8) * OPEN_SCALE,
                                0, 255).astype(np.uint8)
            lip_mask = None
            if LIP_MATCH > 0.001 and HDTR_LMS is not None and BASE_IMG is not None:
                try:
                    lip_mask = _lip_poly_mask(*_hdtr_polys(t), (out_h, out_w),
                                              PATCH[0], PATCH[1])
                except Exception:
                    lip_mask = None
            if abs(MOUTH_DX) > 0.05 or abs(MOUTH_WIDTH - 1.0) > 0.001:
                small = shift_mouth(small, MOUTH_DX, MOUTH_WIDTH, MOUTH_CX, MOUTH_CY)
                if lip_mask is not None:
                    lip_mask = shift_mouth(lip_mask, MOUTH_DX, MOUTH_WIDTH,
                                           MOUTH_CX, MOUTH_CY)
            if HDTR_MODEL is not None or HDTR_SESSION is not None:
                try:
                    small = hdtr_restore(small, t)
                except Exception:
                    pass
            if lip_mask is not None:
                small = match_lip_color(small, lip_mask)
            if SHARPNESS > 0.001:
                small = sharpen_patch(small, SHARPNESS, 3.0)
            small = smooth_temporal(small, SMOOTH_TEMPORAL)
            ok, buf = cv2.imencode(".jpg", np.clip(small, 0, 255).astype(np.uint8),
                                   [cv2.IMWRITE_JPEG_QUALITY, 95])
            frames.append(base64.b64encode(buf.tobytes()).decode("ascii"))
        _set_progress(progress_id, 50 + int(50 * (raw_index + 1) / max(1, len(raw_faces))))
        frame_index += 1

    _set_progress(progress_id, 100)
    return {"fps": FPS, "box": list(BOX), "patch": list(PATCH), "size": SIZE,
            "frames": frames, "openness": norm, "face_mode": FACE_MODE,
            "total_frames": total_frames, "frame_start": max(0, int(frame_start))}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:  # silence per-request logging
        return

    def _json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._json(200, {"ok": True, "device": DEVICE, "box": list(BOX), "fps": FPS,
                             "restorer": ACTIVE_RESTORER, "enhancer": ENHANCER_NAME, "every_frame": EVERY_FRAME,
                             "wav2lip_provider": W2L_PROVIDER, "gpen_provider": GPEN_PROVIDER,
                             "checkpoint": (W2L_ONNX_CFG.name if W2L_ONNX_CFG else CKPT.name),
                "architecture": ARCH, "size": SIZE,
                             "a_alpha": A_ALPHA, "open_scale": OPEN_SCALE, "blend": GPEN_BLEND,
                             "teeth": TEETH, "smooth_temporal": SMOOTH_TEMPORAL,
                             "interpolation_weight": SMOOTH_TEMPORAL,
                             "sharpness": SHARPNESS, "align": ALIGN_ENHANCER,
                             "trt_fp16": ENH_FP16,
                             "stage2": (STAGE2_W.name if STAGE2 is not None and STAGE2_W else None),
                             "hf_detail": HF_DETAIL, "exposure_match": EXPOSURE_MATCH,
                             "face_mode": FACE_MODE, "mouth_dx": MOUTH_DX, "mouth_width": MOUTH_WIDTH,
                             "lip_match": LIP_MATCH, "avatar_blur": UI_BLUR,
                             "teeth_restore": ("hdtr" if (HDTR_MODEL is not None or HDTR_SESSION is not None) else None),
                             "hdtr_provider": (HDTR_PROVIDER if (HDTR_MODEL is not None or HDTR_SESSION is not None) else None),
                             "hdtr_model": (Path(HDTR_ONNX).name if HDTR_ONNX else
                                            (Path(HDTR_W).name if HDTR_W else None)),
                             "hdtr_fp16": HDTR_FP16,
                             "profile": PROFILE})
        elif self.path.startswith("/progress"):
            query = parse_qs(urlparse(self.path).query)
            progress_id = (query.get("id") or [""])[0]
            with PROGRESS_LOCK:
                value = PROGRESS.get(progress_id, 0)
            self._json(200, {"progress": value})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/sync":
            self._json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            raw = base64.b64decode(payload.get("pcm_b64") or "")
            rate = int(payload.get("rate") or 22050)
            pcm = np.frombuffer(raw, dtype=np.int16)
            t0 = time.perf_counter()
            result = sync(pcm, rate, payload.get("progress_id"),
                          int(payload.get("frame_start") or 0),
                          int(payload["frame_count"]) if payload.get("frame_count") else None)
            result["ms"] = int((time.perf_counter() - t0) * 1000)
            self._json(200, result)
        except Exception as exc:  # noqa: BLE001
            self._json(500, {"error": f"{type(exc).__name__}: {exc}"})


def main() -> None:
    load()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"lipsync worker on 127.0.0.1:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
