"""Start Nora services without a console window (used by start_all.cmd).

    pythonw.exe scripts\\launch_hidden.py [all|worker|server|sadtalker|latentsync]

Each service gets logs\\<name>.out / .err and runs detached (no cmd box) until
scripts\\stop_all.cmd is run. "all" starts the lip-sync worker and the server;
SadTalker and LatentSync are warmed by the server at startup (single owner, no
duplicate processes).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
LOGS.mkdir(exist_ok=True)
FLAGS = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
         | subprocess.CREATE_NO_WINDOW)

SERVICES = {
    "worker": (ROOT / "venv" / "Scripts" / "pythonw.exe", str(ROOT / "server" / "lipsync_worker.py")),
    "server": (ROOT / "venv" / "Scripts" / "pythonw.exe", str(ROOT / "server" / "app.py")),
    "sadtalker": (ROOT / "venv" / "Scripts" / "pythonw.exe", str(ROOT / "server" / "sadtalker_worker.py")),
    "latentsync": (ROOT / "venv" / "Scripts" / "pythonw.exe", str(ROOT / "server" / "latentsync_worker.py")),
}


def start(name: str) -> None:
    exe, script = SERVICES[name]
    out = open(LOGS / f"{name}.out", "ab")
    err = open(LOGS / f"{name}.err", "ab")
    cwd = ROOT / "models" / "sadtalker" / "src" if name == "sadtalker" else ROOT
    # always quote the paths: their command lines then look the same with and
    # without spaces, and the venv launcher's child shows quoted paths as well
    cmdline = f'"{exe}" -u "{script}"'
    subprocess.Popen(cmdline, cwd=str(cwd),
                     stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                     creationflags=FLAGS)
    print(f"[Nora] {name} started")


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "all"
    # "all": worker + server; the server starts SadTalker and LatentSync itself
    names = ["worker", "server"] if target == "all" else [target]
    for name in names:
        if name in SERVICES:
            start(name)
        else:
            print(f"[Nora] unknown: {name} (all|worker|server|sadtalker|latentsync)")


if __name__ == "__main__":
    main()
