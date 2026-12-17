"""Persistent Piper synthesis worker for Nora.

Loads the selected voice once and accepts JSON-line jobs on stdin:
    {"id": 7, "text": "..."}
    {"type": "cancel", "id": 7}
Responses are JSON lines on stdout with one or more base64 int16 chunks and a
final `done` marker. Each request has an id so stale/interrupted results are
ignored and a queued job can be cancelled before it starts.
"""

from __future__ import annotations

import argparse
import base64
import json
import queue
import sys
import threading


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--speaker", type=int, default=None)
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()

    from piper_tts import PiperVoice, SynthesisConfig

    try:
        voice = PiperVoice.load(args.model, use_cuda=not args.cpu)
    except Exception as exc:  # noqa: BLE001
        print(f"[piper-worker] load failed: {exc}", file=sys.stderr, flush=True)
        raise
    syn_config = SynthesisConfig(speaker_id=args.speaker)
    out = sys.stdout.buffer
    out_lock = threading.Lock()
    cancelled: set[int] = set()
    cancel_lock = threading.Lock()
    jobs: queue.Queue[dict | None] = queue.Queue()

    def emit(payload: dict) -> None:
        with out_lock:
            out.write(json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n")
            out.flush()

    def read_input() -> None:
        for raw in sys.stdin.buffer:
            if not raw.strip():
                continue
            try:
                item = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict) and item.get("type") == "cancel":
                try:
                    with cancel_lock:
                        cancelled.add(int(item.get("id")))
                except (TypeError, ValueError):
                    pass
            elif isinstance(item, dict):
                jobs.put(item)
        jobs.put(None)

    threading.Thread(target=read_input, daemon=True).start()
    emit({"ready": True, "sample_rate": voice.config.sample_rate})
    while True:
        job = jobs.get()
        if job is None:
            return
        try:
            rid = int(job.get("id"))
            text = str(job.get("text") or "").strip()
        except (TypeError, ValueError):
            continue
        with cancel_lock:
            is_cancelled = rid in cancelled
        if not text or is_cancelled:
            with cancel_lock:
                cancelled.discard(rid)
            continue
        try:
            sent = 0
            for chunk in voice.synthesize(text, syn_config):
                with cancel_lock:
                    if rid in cancelled:
                        break
                data = chunk.audio_int16_bytes
                sent += len(data)
                if data:
                    emit({"id": rid, "audio_b64": base64.b64encode(data).decode("ascii"),
                          "sample_rate": voice.config.sample_rate})
            with cancel_lock:
                was_cancelled = rid in cancelled
                cancelled.discard(rid)
            if not was_cancelled and sent == 0:
                emit({"id": rid, "error": "Piper lieferte keinen Ton"})
            elif not was_cancelled:
                emit({"id": rid, "done": True})
        except Exception as exc:  # noqa: BLE001
            with cancel_lock:
                cancelled.discard(rid)
            emit({"id": rid, "error": f"{type(exc).__name__}: {exc}"})


if __name__ == "__main__":
    main()
