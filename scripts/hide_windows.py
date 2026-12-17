"""Hide helper console windows for third-party libraries on Windows.

SadTalker's imageio/imageio-ffmpeg path calls ffmpeg without
CREATE_NO_WINDOW (for example when imageio asks for the available H.264
encoders).  Because the workers run under pythonw.exe, every such child would
otherwise flash an "Administrator: Eingabeaufforderung" window.  Installing
this shim before importing the video libraries makes all later Popen calls
hidden by default, without changing the libraries themselves.
"""
from __future__ import annotations

import os
import subprocess


def install() -> None:
    if os.name != "nt" or getattr(subprocess, "_nora_windows_hidden", False):
        return
    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    startup_cls = getattr(subprocess, "STARTUPINFO", None)
    startf_use_show_window = getattr(subprocess, "STARTF_USESHOWWINDOW", 0)
    original_init = subprocess.Popen.__init__

    def _hidden_init(self, *args, **kwargs):
        # startupinfo is positional argument 12, creationflags argument 13.
        if "startupinfo" not in kwargs and len(args) < 13 and startup_cls is not None:
            info = startup_cls()
            info.dwFlags |= startf_use_show_window
            kwargs["startupinfo"] = info
        if "creationflags" not in kwargs and len(args) < 14:
            kwargs["creationflags"] = create_no_window
        elif "creationflags" in kwargs:
            kwargs["creationflags"] = int(kwargs["creationflags"] or 0) | create_no_window
        original_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = _hidden_init

    # os.system in third-party code (SadTalker's optional face3d visualisation,
    # launchers, ...) would open cmd.exe the same way.
    original_system = os.system

    def _hidden_system(command):
        return subprocess.call(command, shell=True)

    os.system = _hidden_system
    os.system._nora_original = original_system  # type: ignore[attr-defined]
    subprocess._nora_windows_hidden = True  # type: ignore[attr-defined]
