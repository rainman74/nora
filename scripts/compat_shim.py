"""Compatibility shim: basicsr (used by gfpgan) imports a module that modern
torchvision no longer ships. Installs an alias before gfpgan is imported."""

from __future__ import annotations

import sys
import types


def install() -> None:
    if "torchvision.transforms.functional_tensor" in sys.modules:
        return
    import torchvision.transforms.functional as F

    module = types.ModuleType("torchvision.transforms.functional_tensor")
    module.rgb_to_grayscale = F.rgb_to_grayscale
    module.rgb_to_grayscale = F.rgb_to_grayscale
    sys.modules["torchvision.transforms.functional_tensor"] = module

    # numpy 2 removed these aliases that basicsr still uses
    import numpy as np

    for name, value in (("float", float), ("int", int), ("bool", bool)):
        if not hasattr(np, name):
            setattr(np, name, value)
