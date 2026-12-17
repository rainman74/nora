"""LatentSync 1.5 inference for the Nora video mode.

Runs inside the LatentSync checkout (models/latentsync/src) with the local
1.5 checkpoints. Usage:

    python scripts/latentsync_video.py --video ref.mp4 --audio a.wav --out out.mp4

The reference video is the still portrait looped by the caller; LatentSync
repeats the video frames to cover the whole audio duration itself.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from hide_windows import install as _hide_windows  # noqa: E402

_hide_windows()

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT / "models" / "latentsync" / "src"
sys.path.insert(0, str(REPO))
os.chdir(REPO)
import torch  # noqa: E402
from accelerate.utils import set_seed  # noqa: E402
from diffusers import AutoencoderKL, DDIMScheduler  # noqa: E402
from omegaconf import OmegaConf  # noqa: E402

from latentsync.models.unet import UNet3DConditionModel  # noqa: E402
from latentsync.pipelines.lipsync_pipeline import LipsyncPipeline  # noqa: E402
from latentsync.whisper.audio2feature import Audio2Feature  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--video", required=True)
    p.add_argument("--audio", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--config", default="configs/unet/stage2.yaml")
    p.add_argument("--ckpt", default=str(REPO / "checkpoints" / "latentsync_unet.pt"))
    p.add_argument("--vae", default=str(ROOT / "models" / "latentsync" / "sd-vae-ft-mse"))
    p.add_argument("--steps", type=int, default=20)
    p.add_argument("--guidance", type=float, default=1.5)
    p.add_argument("--seed", type=int, default=1247)
    p.add_argument("--temp", default=str(ROOT / "logs" / "latentsync_temp"))
    args = p.parse_args()

    config = OmegaConf.load(str(REPO / args.config))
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
        model_path=str(whisper_path),
        device="cuda",
        num_frames=config.data.num_frames,
        audio_feat_length=config.data.audio_feat_length,
    )
    vae = AutoencoderKL.from_pretrained(args.vae, torch_dtype=dtype)
    vae.config.scaling_factor = 0.18215
    vae.config.shift_factor = 0

    unet, _ = UNet3DConditionModel.from_pretrained(
        OmegaConf.to_container(config.model), args.ckpt, device="cpu"
    )
    unet = unet.to(dtype=dtype)

    pipeline = LipsyncPipeline(
        vae=vae, audio_encoder=audio_encoder, unet=unet, scheduler=scheduler
    ).to("cuda")

    if args.seed >= 0:
        set_seed(args.seed)
    else:
        torch.seed()

    pipeline(
        video_path=args.video,
        audio_path=args.audio,
        video_out_path=args.out,
        num_frames=config.data.num_frames,
        num_inference_steps=args.steps,
        guidance_scale=args.guidance,
        weight_dtype=dtype,
        width=config.data.resolution,
        height=config.data.resolution,
        mask_image_path=str(REPO / config.data.mask_image_path),
        temp_dir=args.temp,
    )


if __name__ == "__main__":
    main()
