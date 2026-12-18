import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app

saved = app.CFG
try:
    for value in ("dots", "percent", "none"):
        app.CFG = {"progress": {"video": value, "wav2lip": value}}
        assert app.progress_modes() == {"video": value, "wav2lip": value}, value
    app.CFG = {"progress": {"video": "invalid", "wav2lip": "NONE"}}
    assert app.progress_modes() == {"video": "dots", "wav2lip": "none"}
    # Legacy key remains readable while the canonical output is wav2lip.
    app.CFG = {"progress": {"video": "percent", "wad2lip": "none"}}
    assert app.progress_modes() == {"video": "percent", "wav2lip": "none"}
    app.CFG = {"progress": {}}
    assert app.progress_modes() == {"video": "dots", "wav2lip": "dots"}
finally:
    app.CFG = saved

print("progress modes dots/percent/none pass")
