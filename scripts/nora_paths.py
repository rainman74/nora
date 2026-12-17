"""Central path resolution for Nora.

All paths in ``config/nora.json`` are kept relative:

* relative paths are resolved from the **scripts** directory (the base),
  e.g. ``../models/wav2lip/...`` -> ``%APPPATH%/nora/models/wav2lip/...``
* ``%APPPATH%/...`` (or ``$APPPATH/...``) points to the parent of the project
* absolute paths still work unchanged

The environment variable ``APPPATH`` is set to the parent of the project when
this module is imported, so ``os.path.expandvars`` can resolve the placeholder
also in child processes.
"""
from __future__ import annotations

import os
import shutil
from contextlib import contextmanager
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent          # .../nora/scripts
ROOT = SCRIPTS.parent                              # .../nora
APPPATH = SCRIPTS.parent.parent                    # .../Apps

os.environ.setdefault("APPPATH", str(APPPATH))
# portable torch cache: face_alignment's detector/landmark weights live in the
# project (models/torch/hub/checkpoints) instead of %USERPROFILE%\.cache\torch
os.environ.setdefault("TORCH_HOME", str(ROOT / "models" / "torch"))


def enable_tensorrt() -> bool:
    """Make the pip-installed TensorRT and CUDA-13 DLLs loadable by onnxruntime-gpu.

    ORT looks for the DLLs on PATH. Newer TensorRT wheels ship the builder
    resource per GPU architecture (nvinfer_builder_resource_sm86_10.dll);
    ORT asks for the generic name, so a copy is placed once. onnxruntime-gpu
    1.32's CUDA EP needs the CUDA-13 runtime DLLs; all of them live in the
    unified venv/cuda directory (also used by Piper).
    Returns True when the TensorRT libraries are present.
    """
    site = ROOT / "venv" / "Lib" / "site-packages"
    trt_libs = site / "tensorrt_libs"
    if not trt_libs.is_dir():
        return False
    try:
        import torch

        major, minor = torch.cuda.get_device_capability()
        src = trt_libs / f"nvinfer_builder_resource_sm{major}{minor}_10.dll"
        dst = trt_libs / "nvinfer_builder_resource_10.dll"
        if src.exists() and not dst.exists():
            shutil.copyfile(src, dst)
    except Exception:  # noqa: BLE001
        pass
    cuda_dir = ROOT / "venv" / "cuda"
    for d in (trt_libs, site / "torch" / "lib", cuda_dir):
        if d.is_dir():
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
            try:
                os.add_dll_directory(str(d))
            except Exception:  # noqa: BLE001
                pass
    return True


@contextmanager
def gfpgan_weights_root():
    """Let GFPGANer/facexlib find their weights in models/gfpgan/weights.

    gfpgan.utils hardcodes the relative path ``gfpgan/weights``.  Run the
    restorer setup with the models directory as cwd, then restore the previous
    directory; no duplicate weights or junction in the project root is needed.
    """
    old = Path.cwd()
    os.chdir(ROOT / "models")
    try:
        yield
    finally:
        os.chdir(old)


def resolve(value: str | os.PathLike) -> Path:
    """Turn a config path into an absolute Path (scripts dir or %APPPATH%)."""
    text = os.path.expandvars(str(value))
    p = Path(text)
    return p if p.is_absolute() else (SCRIPTS / p).resolve()


def ffmpeg_path() -> str:
    """Return ffmpeg from PATH; a CUDA/NVENC build is optional for video."""
    return shutil.which("ffmpeg") or shutil.which("ffmpeg.exe") or "ffmpeg"
