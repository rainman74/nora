import asyncio
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app

TEST_DIR = Path(__file__).resolve().parent / ".tmp" / "quickwins-tests"
if TEST_DIR.exists():
    shutil.rmtree(TEST_DIR)
TEST_DIR.mkdir(parents=True)

# Every video profile has its own configurable system prompt.
avtr_prompt = app._video_extra_persona("avtr1-win")
sadtalker_prompt = app._video_extra_persona("sadtalker")
profiles = app.CFG["video"]["engine"]["profiles"]
assert avtr_prompt and sadtalker_prompt
assert avtr_prompt == profiles["avtr1-win"]["system_prompt"].strip()
assert avtr_prompt == app._video_extra_persona("avtr1") == profiles["avtr1"]["system_prompt"].strip()
assert sadtalker_prompt == profiles["sadtalker"]["system_prompt"].strip()
print("V1 profile-specific video prompts okay")

# The video prompts live directly in each engine profile and override per profile.
profile_names = ("avtr1", "avtr1-win", "sadtalker")
saved_system_prompts = {name: profiles[name].get("system_prompt") for name in profile_names}
try:
    profiles["avtr1"]["system_prompt"] = "custom avtr prompt"
    profiles["avtr1-win"]["system_prompt"] = "custom native prompt"
    profiles["sadtalker"]["system_prompt"] = "custom sadtalker prompt"
    assert app._video_extra_persona("avtr1") == "custom avtr prompt"
    assert app._video_extra_persona("avtr1-win") == "custom native prompt"
    assert app._video_extra_persona("sadtalker") == "custom sadtalker prompt"
    assert app._video_extra_persona("avtr1-win", {"system_prompt": "direct profile prompt"}) == "direct profile prompt"
    profiles["sadtalker"]["system_prompt"] = ""
    assert app._video_extra_persona("sadtalker") == ""
    profiles["avtr1"].pop("system_prompt", None)
    assert app._video_extra_persona("avtr1") == ""
    assert app._video_extra_persona("sadtalker") == ""
finally:
    for name, value in saved_system_prompts.items():
        if value is None:
            profiles[name].pop("system_prompt", None)
        else:
            profiles[name]["system_prompt"] = value
print("per-profile video system prompts okay")

# N5: hard 60-second 16-bit mono microphone buffer limit.
assert app.AUDIO_BUFFER_MAX_SECONDS == 60
assert app._audio_buffer_limit_bytes(16000) == 16000 * 2 * 60
assert app._audio_buffer_limit_bytes(48000) == 48000 * 2 * 60
print("N5 audio buffer limit helper okay")

# L-3: recent timing ring buffer exposes median and p95.
saved_latencies = list(app.TURN_LATENCY_SAMPLES)
try:
    app.TURN_LATENCY_SAMPLES.clear()
    for i in range(1, 21):
        app.TURN_LATENCY_SAMPLES.append({"llm_first_token_ms": i * 100,
                                         "first_audio_segment_ms": i * 200})
    summary = app.latency_summary()
    assert summary["samples"] == 20 and summary["window"] == 100, summary
    assert summary["median_ms"]["llm_first_token_ms"] == 1100, summary
    assert summary["p95_ms"]["llm_first_token_ms"] == 1900, summary
    assert summary["median_ms"]["first_audio_segment_ms"] == 2200, summary
    assert summary["p95_ms"]["first_audio_segment_ms"] == 3800, summary
finally:
    app.TURN_LATENCY_SAMPLES.clear()
    app.TURN_LATENCY_SAMPLES.extend(saved_latencies)
print("L-3 latency median/p95 summary okay")

# V4/V5 helper functions use an isolated temporary VIDEO_DIR.
saved_dir, saved_jobs, saved_tasks = app.VIDEO_DIR, app.VIDEO_JOBS, app.VIDEO_TASKS
tmp_videos = TEST_DIR / "videos"
tmp_videos.mkdir()
app.VIDEO_DIR = tmp_videos
app.VIDEO_JOBS = {}
app.VIDEO_TASKS = {}
try:
    now = time.time()
    old = now - 8 * 86400
    old_files = []
    for i in range(25):
        p = tmp_videos / f"old_{i:02d}.mp4"
        p.write_bytes(b"x" * 32)
        os.utime(p, (old + i, old + i))
        old_files.append(p)
    recent = tmp_videos / "recent.mp4"
    recent.write_bytes(b"x" * 32)
    os.utime(recent, (now - 60, now - 60))
    (tmp_videos / "old.wav").write_bytes(b"x")
    os.utime(tmp_videos / "old.wav", (old, old))
    (tmp_videos / "new.wav").write_bytes(b"x")
    os.utime(tmp_videos / "new.wav", (now - 60, now - 60))
    stale_dir = tmp_videos / "deadbeef0000"
    stale_dir.mkdir()
    (stale_dir / "x.mp4").write_bytes(b"x")
    os.utime(stale_dir, (old, old))
    app._prune_video_files()
    remaining = sorted(p.name for p in tmp_videos.glob("*.mp4"))
    assert recent.exists() and len(remaining) == 20, remaining
    assert not old_files[0].exists() and old_files[-1].exists()
    assert not (tmp_videos / "old.wav").exists() and (tmp_videos / "new.wav").exists()
    assert not stale_dir.exists()
    print("V4 MP4 retention and stale temp cleanup okay")

    # Per-job cleanup keeps the final MP4 but removes all intermediate job files.
    job_id = "abc123def456"
    final = tmp_videos / f"{job_id}.mp4"
    final.write_bytes(b"x" * 32)
    (tmp_videos / f"{job_id}.wav").write_bytes(b"x")
    (tmp_videos / f"{job_id}_reference.png").write_bytes(b"x")
    (tmp_videos / f"{job_id}_vision.jpg").write_bytes(b"x")
    (tmp_videos / f"{job_id}_raw.mp4").write_bytes(b"x")
    outdir = tmp_videos / job_id
    outdir.mkdir()
    (outdir / "avtr1-win.mp4").write_bytes(b"x")
    app._cleanup_video_job_temps(job_id)
    assert final.exists()
    assert not any(tmp_videos.glob(f"{job_id}_*")), list(tmp_videos.glob(f"{job_id}_*"))
    assert not (tmp_videos / f"{job_id}.wav").exists() and not outdir.exists()
    print("V4 per-job intermediate cleanup okay")

    app.VIDEO_JOBS = {
        "olddone": {"status": "done", "created": now - 7200, "finished": now - 7100},
        "olderror": {"status": "error", "created": now - 7200, "finished": now - 7000},
        "oldactive": {"status": "rendering", "created": now - 7200},
        "newdone": {"status": "done", "created": now - 10, "finished": now - 5},
    }
    app._prune_video_jobs()
    assert set(app.VIDEO_JOBS) == {"oldactive", "newdone"}, app.VIDEO_JOBS
    print("V5 video job TTL cleanup okay")
finally:
    app.VIDEO_DIR, app.VIDEO_JOBS, app.VIDEO_TASKS = saved_dir, saved_jobs, saved_tasks

# C6: Nora reads its own .env, not Hermes' file.
assert app.ENV_FILE == ROOT / ".env", app.ENV_FILE
print("C6 Nora-owned .env path okay")

print("quickwin helper tests passed")
