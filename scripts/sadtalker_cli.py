"""Run SadTalker's inference.py with all helper console windows hidden.

Used by the one-shot CLI fallback in server/app.py.  The normal path is the
persistent SadTalker worker, which installs the same shim itself.
"""
from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from hide_windows import install  # noqa: E402
from sadtalker_bounds import install as _install_landmark_bounds  # noqa: E402

install()
_install_landmark_bounds()

SRC = ROOT / "models" / "sadtalker" / "src"
os.chdir(SRC)
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
sys.argv = ["inference.py", *sys.argv[1:]]
runpy.run_path(str(SRC / "inference.py"), run_name="__main__")
