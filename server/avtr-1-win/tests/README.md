# AVTR-1 Windows tests

These tests belong to the standalone Windows x64 `avtr-1-win` repository. They
use only this repository's source, bundled artifacts in `artifacts/main/`, the
shipped TensorRT engines and the native plugin DLL. No Nora components are
required. All paths resolve relative to this `tests` folder.

Run them from the repository root with the Python environment that contains
the Windows dependencies listed in `WINDOWS_INSTALL.md`.

| Script | Purpose |
|---|---|
| `test_pipeline_load.py` | verifies all seven active bundled engines exist and loads the full native Windows pipeline with `maria` |
| `test_offline_render.py` | runs one complete `generate_offline` render with `example/speaker_1.ogg`, `maria` and `plain_white`; checks the MP4 and prints `ffprobe` info when available |
| `avtr1_warm_render_test.py` | loads the bundled pipeline once and renders several jobs to measure warm performance |
| `avtr1_reference_900x636_test.py` | renders the bundled 900×636 browser reference at native size without crop |
| `assets/avtr1_ref_900x636.png` | reference image used by the reference test |

```powershell
.venv\Scripts\python.exe -B tests\test_pipeline_load.py
.venv\Scripts\python.exe -B tests\test_offline_render.py
.venv\Scripts\python.exe -B tests\avtr1_warm_render_test.py
.venv\Scripts\python.exe -B tests\avtr1_reference_900x636_test.py
```

Optional environment variables:

- `AVTR1_TEST_AUDIO` – override the speech audio file
- `AVTR1_TEST_REFERENCE` – override the reference image for the 900×636 test
- `AVTR1_TEST_OUT_DIR` – output directory (default `tests\.tmp`)
- `AVTR1_LOCAL_STORAGE` – override the artifact parent directory (default `artifacts`, whose child is `main`)

Generated videos/logs stay under `tests\.tmp` or the configured output directory.
The tests do not download weights, do not require HuggingFace credentials, and
do not modify files outside `tests\.tmp`.
