import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app

saved = app.CFG
try:
    for value in ("dots", "percent", "none"):
        app.CFG = {"progress": {"video": value, "wad2lip": value}}
        assert app.progress_modes() == {"video": value, "wad2lip": value}, value
    app.CFG = {"progress": {"video": "invalid", "wad2lip": "NONE"}}
    assert app.progress_modes() == {"video": "dots", "wad2lip": "none"}
    app.CFG = {"progress": {}}
    assert app.progress_modes() == {"video": "dots", "wad2lip": "dots"}
finally:
    app.CFG = saved

print("progress modes dots/percent/none pass")
