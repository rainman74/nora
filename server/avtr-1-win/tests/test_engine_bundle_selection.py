"""Verify default sm86 engine bundle vs optional AMPERE_PLUS bundle selection."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from avtr1_renderer.artifact_configs.v1 import TRT_ENGINES  # noqa: E402

os.environ.pop("AVTR1_LOCAL_STORAGE", None)
os.environ.pop("AVTR1_ENGINE_DIR", None)
os.environ.pop("AVTR1_ENGINE_BUNDLE", None)

from avtr1_renderer.avtr1_artifact_manager import get_trt_engine_path  # noqa: E402

for name in TRT_ENGINES:
    default_path = get_trt_engine_path(name)
    assert default_path.is_file(), default_path
    assert "artifacts-ampere-plus" not in default_path.parts, default_path

os.environ["AVTR1_ENGINE_BUNDLE"] = "ampere-plus"
for name in TRT_ENGINES:
    amp_path = get_trt_engine_path(name)
    assert amp_path.is_file() and amp_path.stat().st_size > 0, amp_path
    assert "artifacts-ampere-plus" in amp_path.parts, amp_path

os.environ["AVTR1_ENGINE_DIR"] = str(ROOT / "artifacts-ampere-plus" / "main")
assert "artifacts-ampere-plus" in get_trt_engine_path("decoder").parts
print("ENGINE_BUNDLE_SELECTION_OK: default=sm86 optional=ampere-plus")
