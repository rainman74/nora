"""Live GPU performance smoke test for Nora's real production components.

Requires a running Nora server/AVTR bridge, the shared venv and an NVIDIA GPU.
It starts its own temporary whisper-server and Piper worker so it does not depend
on the active STT fallback state. Run it only while no user turn is active.

Thresholds are deliberately wide enough for normal run-to-run variance while
catching the CPU-Whisper disaster (20+ s) and AVTR render regressions.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app  # noqa: E402


def fail(message: str) -> None:
    raise AssertionError(message)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_port(port: int, proc: subprocess.Popen, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            fail(f"process exited before port {port} opened (exit={proc.returncode})")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    fail(f"port {port} did not open within {timeout:.0f}s")


def trim_wav(ffmpeg: str, source: Path, dest: Path, seconds: int) -> Path:
    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-i", str(source), "-t", str(seconds),
         "-ar", "16000", "-ac", "1", str(dest)],
        check=True,
    )
    if not dest.is_file() or dest.stat().st_size < 1000:
        fail(f"missing test WAV: {dest}")
    return dest


class LineQueue:
    def __init__(self, pipe):
        self.q: queue.Queue[bytes | None] = queue.Queue()
        threading.Thread(target=self._read, args=(pipe,), daemon=True).start()

    def _read(self, pipe) -> None:
        try:
            for line in iter(pipe.readline, b""):
                self.q.put(line)
        finally:
            self.q.put(None)

    def get(self, timeout: float) -> bytes:
        try:
            line = self.q.get(timeout=timeout)
        except queue.Empty:
            fail(f"no worker output within {timeout:.0f}s")
        if line is None:
            fail("worker closed stdout")
        return line


def run_piper(tmp: Path) -> dict:
    voice = Path(app.voice_path())
    if not voice.is_file():
        fail(f"Piper voice missing: {voice}")
    env = dict(os.environ)
    cuda = ROOT / "venv" / "cuda"
    if cuda.is_dir():
        env["PATH"] = str(cuda) + os.pathsep + env.get("PATH", "")
    t_load = time.monotonic()
    proc = subprocess.Popen(
        [sys.executable, "-u", str(ROOT / "server" / "piper_worker.py"),
         "--model", str(voice)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env=env,
    )
    try:
        lines = LineQueue(proc.stdout)
        ready = json.loads(lines.get(20).decode("utf-8"))
        load_s = time.monotonic() - t_load
        if not ready.get("ready"):
            fail(f"Piper did not become ready: {ready}")
        sr = int(ready.get("sample_rate") or 22050)
        texts = ["Hallo!", "Guten Tag! Wie geht es dir heute?"]
        jobs = []
        for number, text in enumerate(texts, 1):
            t0 = time.monotonic()
            proc.stdin.write((json.dumps({"id": number, "text": text}) + "\n").encode("utf-8"))
            proc.stdin.flush()
            total = 0
            chunks = 0
            first = None
            while True:
                msg = json.loads(lines.get(10).decode("utf-8"))
                if "audio_b64" in msg:
                    if first is None:
                        first = time.monotonic() - t0
                    total += len(base64.b64decode(msg["audio_b64"]))
                    chunks += 1
                if msg.get("done"):
                    break
                if msg.get("error"):
                    fail(f"Piper error: {msg['error']}")
            wall = time.monotonic() - t0
            jobs.append({"text": text, "first_chunk_s": round(first, 3),
                         "total_s": round(wall, 3), "audio_s": round(total / (2 * sr), 3),
                         "chunks": chunks})
        warm = jobs[1]
        if not (warm["first_chunk_s"] < 1.0 and warm["total_s"] < 1.5 and warm["audio_s"] > 0.5):
            fail(f"Piper too slow/empty: {jobs}")
        return {"load_s": round(load_s, 3), "sample_rate": sr, "jobs": jobs}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def run_whisper_gpu(tmp: Path, wav: Path) -> dict:
    if not app.STT_WHISPER_GPU:
        fail("performance smoke requires stt.whisper_use_gpu: true (CUDA)")
    model = Path(app.WHISPER_MODEL)
    if model.name != "ggml-large-v3-turbo-q5_0.bin":
        fail(f"unexpected local Whisper model: {model}")
    port = free_port()
    log = (tmp / "whisper-gpu-smoke.log").open("wb")
    t_load = time.monotonic()
    proc = subprocess.Popen(
        [str(app.WHISPER_SERVER_EXE), "--host", "127.0.0.1", "--port", str(port),
         "--model", str(model), "--language", "de", "--inference-path", "/inference",
         "--vad", "-vm", str(app.STT_VAD_MODEL)],
        stdout=log, stderr=subprocess.STDOUT,
    )
    try:
        wait_port(port, proc, 20)
        times = []
        texts = []
        with httpx.Client(timeout=60.0) as client:
            for _ in range(3):
                t0 = time.monotonic()
                with wav.open("rb") as handle:
                    resp = client.post(
                        f"http://127.0.0.1:{port}/inference",
                        files={"file": ("in.wav", handle, "audio/wav")},
                        data={"language": "de", "response_format": "verbose_json"},
                    )
                resp.raise_for_status()
                times.append(time.monotonic() - t0)
                texts.append(str(resp.json().get("text") or "").strip())
        if not all(texts) or len(set(texts)) != 1 or "!!!" in texts[0]:
            fail(f"q5 CUDA results unstable/unusable: {texts!r}")
        warm = statistics.median(times[1:])
        if warm > 2.0 or max(times[1:]) > 2.5:
            fail(f"q5 CUDA too slow: warm_s={warm:.3f}, all={times}")
        return {"load_or_first_s": round(times[0], 3),
                "warm_median_s": round(warm, 3), "times_s": [round(x, 3) for x in times],
                "text": texts[0][:120]}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


def run_avtr(tmp: Path, wav: Path) -> dict:
    ref = ROOT / "tests" / "assets" / "avtr1_ref_900x636.png"
    if not ref.is_file():
        fail(f"AVTR reference missing: {ref}")
    _profile_name, profile = app.video_engine()
    base = str(profile.get("url") or "http://127.0.0.1:8799").rstrip("/")
    configured_fps = profile.get("fps")
    if configured_fps is not None:
        configured_fps = int(configured_fps)
    ffprobe = shutil.which("ffprobe") if configured_fps is not None else None
    if configured_fps is not None and not ffprobe:
        fail("ffprobe not found in PATH")
    with httpx.Client(timeout=120.0) as client:
        health = client.get(base + "/health")
        health.raise_for_status()
        if not health.json().get("cuda"):
            fail(f"AVTR CUDA not available: {health.json()}")
        warm = client.post(base + "/warm", json={
            "width": 900, "height": 636, "reference": str(ref)})
        warm.raise_for_status()
        runs = []
        for number in (1, 2):
            out = tmp / f"avtr_warm_{number}.mp4"
            t0 = time.monotonic()
            request = {
                "wav": str(wav), "out": str(out), "reference": str(ref),
                "background": "plain_white", "job_id": f"performance_smoke_{number}"}
            if configured_fps is not None:
                request["fps"] = configured_fps
            resp = client.post(base + "/generate", json=request)
            wall = time.monotonic() - t0
            resp.raise_for_status()
            body = resp.json()
            if not out.is_file() or out.stat().st_size < 100_000:
                fail(f"AVTR output missing/too small: {out}")
            if configured_fps is not None:
                if body.get("fps") != configured_fps:
                    fail(f"AVTR ignored configured fps: {body}")
                probe = subprocess.run(
                    [ffprobe, "-v", "error", "-select_streams", "v:0",
                     "-show_entries", "stream=r_frame_rate:format=duration",
                     "-of", "json", str(out)],
                    capture_output=True, text=True, check=True)
                info = json.loads(probe.stdout)
                if info["streams"][0].get("r_frame_rate") != f"{configured_fps}/1":
                    fail(f"AVTR file fps mismatch: {info['streams'][0]}")
                duration = float(info.get("format", {}).get("duration") or 0)
                if abs(duration - 5.0) > 0.15:
                    fail(f"AVTR output duration {duration}s does not match 5s audio")
            if body.get("avg_chunk_ms", 999) >= 220 or body.get("seconds", 999) >= 7:
                fail(f"AVTR too slow: {body}")
            runs.append({"wall_s": round(wall, 3), "render_s": body.get("seconds"),
                         "avg_chunk_ms": body.get("avg_chunk_ms"), "frames": body.get("frames"),
                         "fps": body.get("fps"),
                         "file_bytes": out.stat().st_size})
        return {"warm": warm.json(), "runs": runs}


def main() -> None:
    source = ROOT / "server" / "avtr-1" / "example" / "speaker_1.ogg"
    if not source.is_file():
        fail(f"speech test source missing: {source}")
    ffmpeg = str(app.FFMPEG)
    tmp_parent = ROOT / "tests" / ".tmp"
    tmp_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="profile-", dir=str(tmp_parent)) as td:
        tmp = Path(td)
        wav2 = trim_wav(ffmpeg, source, tmp / "speech_2s.wav", 2)
        wav5 = trim_wav(ffmpeg, source, tmp / "speech_5s.wav", 5)
        results = {}
        results["whisper_q5_cuda"] = run_whisper_gpu(tmp, wav2)
        print("WHISPER", json.dumps(results["whisper_q5_cuda"], ensure_ascii=False), flush=True)
        results["piper"] = run_piper(tmp)
        print("PIPER", json.dumps(results["piper"], ensure_ascii=False), flush=True)
        results["avtr"] = run_avtr(tmp, wav5)
        print("AVTR", json.dumps(results["avtr"], ensure_ascii=False), flush=True)
        print("PERFORMANCE_SMOKE_PASS", flush=True)


if __name__ == "__main__":
    main()
