import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import avtr1_warm_test as warm
from avtr1_renderer.pipeline import Pipeline

REF = Path(os.environ.get('AVTR1_TEST_REFERENCE', str(HERE / 'assets' / 'avtr1_ref_900x636.png')))
t0 = time.perf_counter()
# Use the provided 900x636 browser reference directly by configuring the
# pipeline output to the reference's native (H, W). No crop / no letterbox.
with tempfile.TemporaryDirectory(dir=str(HERE)) as td:
    shutil.copy2(REF, Path(td) / 'ref900.png')
    pipeline, registry = Pipeline.from_artifacts(
        avatar_ids=['ref900'], portraits_dir=td, out_size=(636, 900))
load_s = time.perf_counter() - t0
avatar = registry['ref900']
print(f'LOAD_S={load_s:.2f} source={tuple(avatar.source.shape)}', flush=True)
outdir = Path(os.environ.get('AVTR1_TEST_OUT_DIR', str(ROOT / 'tests' / '.tmp')))
outdir.mkdir(parents=True, exist_ok=True)
out = outdir / 'avtr1_ref900_direct.mp4'
result = warm.render(pipeline, avatar, out)
print('RENDER_RESULT', result, flush=True)
print(f'TOTAL_S={time.perf_counter() - t0:.2f}', flush=True)
