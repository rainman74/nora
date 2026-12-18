import asyncio
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app


async def run_text_only():
    saved = app.llm_stream
    async def fake_llm(*a, **k):
        yield "Nur Text."
        if k.get("meta") is not None:
            k["meta"]["finish_reason"] = "stop"
    app.llm_stream = fake_llm
    app.CHAT_HISTORY.clear()
    try:
        reply = await app.run_turn("Frage", lambda m: asyncio.sleep(0), None, tts=False)
        assert reply == "Nur Text."
        assert app.CHAT_HISTORY[-1]["content"] == "Nur Text."
        print("T3 text-only video turn passes")
    finally:
        app.llm_stream = saved
        app.CHAT_HISTORY.clear()


async def run_first_block():
    saved = (app.llm_stream, app.tts_stream, app.stretch_audio, app.lipsync)
    calls = []
    async def fake_llm(*a, **k):
        for piece in ["Kurzer Satz. ", "Noch ein Satz. ", "Dritter Satz."]:
            yield piece
        if k.get("meta") is not None:
            k["meta"]["finish_reason"] = "stop"
    async def fake_tts(text):
        calls.append(text)
        yield b"\0\0" * 50
    async def fake_stretch(pcm, *a, **k):
        return pcm
    async def fake_lipsync(*a, **k):
        return None
    app.llm_stream, app.tts_stream, app.stretch_audio, app.lipsync = fake_llm, fake_tts, fake_stretch, fake_lipsync
    app.CHAT_HISTORY.clear()
    try:
        await app.run_turn("Frage", lambda m: asyncio.sleep(0), None)
        assert calls and calls[0] == "Kurzer Satz.", calls
        print("T15 first sentence is sent without waiting for group_chars")
    finally:
        app.llm_stream, app.tts_stream, app.stretch_audio, app.lipsync = saved
        app.CHAT_HISTORY.clear()


async def run_cancelled_history():
    saved = (app.llm_stream, app.tts_stream, app.stretch_audio, app.lipsync)
    sent = []
    async def fake_llm(*a, **k):
        yield "Hallo Welt. "
        await asyncio.sleep(5)
    async def fake_tts(text):
        yield b"\0\0" * 50
    async def fake_stretch(pcm, *a, **k):
        return pcm
    async def fake_lipsync(*a, **k):
        return None
    async def send_json(m):
        sent.append(m)
    app.llm_stream, app.tts_stream, app.stretch_audio, app.lipsync = fake_llm, fake_tts, fake_stretch, fake_lipsync
    app.CHAT_HISTORY.clear()
    task = asyncio.create_task(app.run_turn("Meine Frage", send_json, None))
    try:
        for _ in range(100):
            if any(m.get("type") == "segment" for m in sent):
                break
            await asyncio.sleep(0.02)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert any("Meine Frage" == h["content"] for h in app.CHAT_HISTORY)
        assert any("[unterbrochen]" in h["content"] for h in app.CHAT_HISTORY if h["role"] == "assistant"), app.CHAT_HISTORY
        print("F3 cancelled turn keeps question and spoken text with marker")
    finally:
        app.llm_stream, app.tts_stream, app.stretch_audio, app.lipsync = saved
        app.CHAT_HISTORY.clear()


async def run_tests():
    await run_text_only()
    await run_first_block()
    await run_cancelled_history()


asyncio.run(run_tests())

# STT segment confidence gate.
assert app._transcript_from_payload({"text": "Vielen Dank.", "segments": [
    {"text": "Vielen Dank.", "no_speech_prob": 0.91, "avg_logprob": -0.2}]}) == ""
assert app._transcript_from_payload({"text": "Hallo", "segments": [
    {"text": "Hallo", "no_speech_prob": 0.05, "avg_logprob": -0.2}]}) == "Hallo"
print("STT no-speech gate passes")

# §5 Zusatz: soxr removes the 9.5 kHz alias that naive interpolation folded to 6.5 kHz.
import numpy as np
sys.path.insert(0, str(ROOT / "server"))
import lipsync_worker
sr = 22050
tt = np.arange(sr, dtype=np.float32) / sr
tone = np.sin(2 * np.pi * 9500 * tt).astype(np.float32)
out = lipsync_worker.resample(tone, sr, 16000)
print("soxr alias rms", round(float(np.sqrt(np.mean(out ** 2))), 4))
assert len(out) == int(len(tone) * 16000 / sr) and float(np.sqrt(np.mean(out ** 2))) < 0.05
print("§5 soxr resampling passes")
print("cluster34 unit tests passed")
