"""Load the complete AVTR-1 Windows pipeline from the repository's bundled artifacts."""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from avtr1_renderer.pipeline import Pipeline  # noqa: E402

engines = [
    ROOT / "artifacts/main/renderer_runtime_artifacts_cc" / name
    for name in (
        "decoder_b5_fp16_pinned.engine",
        "warp_network_b5_fp16.engine",
        "modnet_b5_fp16.engine",
        "stitch_network_b5_fp16.engine",
    )
] + [
    ROOT / "artifacts/main/speech2motion_runtime_artifacts_cc" / name
    for name in (
        "avtr1_encode_fp16.engine",
        "avtr1_decode_fp16.engine",
        "hubert_lbs_fp16.engine",
    )
]
missing = [str(p) for p in engines if not p.is_file() or p.stat().st_size == 0]
assert not missing, f"missing/empty engines: {missing}"

t0 = time.perf_counter()
pipeline, registry = Pipeline.from_artifacts(avatar_ids=["maria"], out_size=(720, 1280))
assert "maria" in registry, list(registry)
print(f"PIPELINE_LOAD_OK elapsed={time.perf_counter() - t0:.2f}s avatars={list(registry)}")
