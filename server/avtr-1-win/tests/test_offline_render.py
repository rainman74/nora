"""Run one complete native Windows AVTR-1 offline render using bundled artifacts."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTDIR = Path(os.environ.get("AVTR1_TEST_OUT_DIR", str(ROOT / "tests" / ".tmp")))
OUTDIR.mkdir(parents=True, exist_ok=True)
AUDIO = Path(os.environ.get("AVTR1_TEST_AUDIO", str(ROOT / "example" / "speaker_1.ogg")))
OUT = OUTDIR / "windows_offline_test.mp4"
assert AUDIO.is_file(), f"missing test audio: {AUDIO}"
cmd = [
    sys.executable,
    str(ROOT / "scripts" / "generate_offline.py"),
    "--speech", str(AUDIO),
    "--avatar", "maria",
    "--bg", "plain_white",
    "--out", str(OUT),
]
t0 = time.perf_counter()
proc = subprocess.run(cmd, cwd=str(ROOT), text=True, capture_output=True)
elapsed = time.perf_counter() - t0
print("stdout tail:\n" + "\n".join(proc.stdout.splitlines()[-25:]))
print("stderr tail:\n" + "\n".join(proc.stderr.splitlines()[-15:]))
print(f"exit={proc.returncode} elapsed={elapsed:.2f}s")
if "CUDA error 720" in proc.stdout or "CUDA error 720" in proc.stderr:
    raise SystemExit("CUDA error 720 detected in offline render output")
if proc.returncode != 0:
    raise SystemExit(proc.returncode)
assert OUT.is_file() and OUT.stat().st_size > 100_000, OUT
print(f"OFFLINE_RENDER_OK file={OUT} bytes={OUT.stat().st_size}")
ffprobe = shutil.which("ffprobe")
if ffprobe:
    probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries",
         "format=duration:stream=codec_name,width,height,r_frame_rate,nb_frames",
         "-of", "default=noprint_wrappers=1", str(OUT)],
        text=True, capture_output=True,
    )
    print(probe.stdout.strip())
