"""Configuration/layout contract for the isolated avtr1-optimized profile."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
cfg = json.loads((ROOT / "config" / "nora.json").read_text(encoding="utf-8"))
engine = cfg["video"]["engine"]
profiles = engine["profiles"]

assert engine["profile"] == "avtr1-optimized"
assert profiles["avtr1"]["type"] == "avtr1"
assert profiles["avtr1"]["url"] == "http://127.0.0.1:8798"
assert profiles["avtr1-win"]["type"] == "avtr1-win"
assert profiles["avtr1-win"]["url"] == "http://127.0.0.1:8799"
assert "fps" not in profiles["avtr1"]
assert "fps" not in profiles["avtr1-win"]

optimized = profiles["avtr1-optimized"]
assert optimized["type"] == "avtr1-optimized"
assert optimized["url"] == "http://127.0.0.1:8800"
assert optimized["fps"] == 17
assert optimized["prewarm"] is True
assert optimized["background"] == "plain_white"

for rel in (
    "server/avtr1_optimized_bridge/server.py",
    "scripts/start_avtr1_optimized.cmd",
    "scripts/start_avtr1_optimized.ps1",
    "scripts/stop_avtr1_optimized.cmd",
    "scripts/stop_avtr1_optimized.ps1",
):
    assert (ROOT / rel).is_file(), rel

bridge = (ROOT / "server" / "avtr1_optimized_bridge" / "server.py").read_text(
    encoding="utf-8")
assert "def _output_frame_counts" in bridge
assert "DEFAULT_FPS" in bridge
print("avtr1-optimized is a separate profile/bridge; avtr1 and avtr1-win unchanged")
