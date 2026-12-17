"""Compatibility layer for this GPU environment.

Automatically imported by Python at interpreter start (sitecustomize), so
third-party code such as SadTalker or basicsr sees the aliases it expects on
modern torchvision and numpy. Also makes the unified CUDA runtime findable for onnxruntime-gpu (Piper).
"""

import sys
import types
import os as _os
from pathlib import Path as _Path

# Runtime DLLs for onnxruntime-gpu/Piper live in the shared venv/cuda directory.
# Python 3.12 no longer searches PATH for extension-module dependencies on Windows.
try:
    _cuda_dir = _Path(sys.prefix) / "cuda"
    if _cuda_dir.is_dir():
        _os.environ["PATH"] = str(_cuda_dir) + _os.pathsep + _os.environ.get("PATH", "")
        _os.add_dll_directory(str(_cuda_dir))
except Exception:
    pass

try:
    import numpy as np

    if not hasattr(np, "VisibleDeprecationWarning"):
        np.VisibleDeprecationWarning = getattr(
            getattr(np, "exceptions", None), "VisibleDeprecationWarning", DeprecationWarning)
    for _name, _value in (("float", float), ("int", int), ("bool", bool),
                          ("object", object), ("str", str), ("complex", complex)):
        if not hasattr(np, _name):
            setattr(np, _name, _value)
    if not hasattr(np, "trapz") and hasattr(np, "trapezoid"):
        np.trapz = np.trapezoid
except Exception:
    pass

try:
    import torchvision.transforms.functional as _F

    _mod = types.ModuleType("torchvision.transforms.functional_tensor")
    _mod.rgb_to_grayscale = _F.rgb_to_grayscale
    sys.modules.setdefault("torchvision.transforms.functional_tensor", _mod)
except Exception:
    pass
