# Nora test scripts

All scripts in this directory resolve the Nora installation root **relative to the tests directory**:

- Python: `Path(__file__).resolve().parents[1]`
- WSL shell: `$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)`

There are **no hard-coded absolute `D:\Apps\...` paths**. The same `tests` directory can therefore be used from a normal Nora checkout or from a separate test copy (for example `..\nora-test\tests`).

Temporary files and logs produced by these tests stay under `tests\.tmp`, `tests\*.log`, or the installation's `videos` directory.

## Unit tests

Run with the Nora venv; no running server is required:

```powershell
..\venv\Scripts\python.exe -B .\test_cluster2.py
..\venv\Scripts\python.exe -B .\test_cluster34_unit.py
..\venv\Scripts\python.exe -B .\test_cluster5_unit.py
..\venv\Scripts\python.exe -B .\test_f12_helper.py
```

| Script | Covers |
|---|---|
| `test_cluster2.py` | installer/runtime helpers, F4, F8, F10, F15, alpha ONNX helper |
| `test_cluster34_unit.py` | T3 text-only video turn, T15 first sentence, F3 interrupted history, STT guard, soxr resampling |
| `test_cluster5_unit.py` | L11 text normalization/sentence splitting, L12 vision intent, L6 sentence gaps |
| `test_f12_helper.py` | F12 process path guard (own venv/python allowed, foreign executable rejected) |

## Browser tests

These launch **Playwright with installed Microsoft Edge** and expect a running Nora server at `http://127.0.0.1:8765`. They inject test hooks into the served JS via Playwright routing; they do not modify files on disk.

```powershell
# server must already be running
..\venv\Scripts\python.exe -B .\test_barge.py
..\venv\Scripts\python.exe -B .\test_interrupted_ui.py
..\venv\Scripts\python.exe -B .\test_fade_browser.py
..\venv\Scripts\python.exe -B .\test_android_no_self_interrupt.py
```

| Script | Covers |
|---|---|
| `test_barge.py` | AudioWorklet/PC barge-in candidate, 150 ms sustained loud block produces `interrupt`, `audio_start`, `audio_chunk`; no console errors |
| `test_interrupted_ui.py` | Interrupted answer text is shown in the chat log (`Nora (unterbrochen): …`) |
| `test_fade_browser.py` | Audio fade/stop and avatar state on interruption (legacy browser check; run with current server) |
| `test_android_no_self_interrupt.py` | Android user-agent: echo-like mic blocks must not interrupt/record while `android_voice_interrupt` is disabled |

The old Cluster-5 browser test was intentionally not copied: it depended on the removed `monitorMic` analyser hook and the synthetic gaze layer that was removed in Build 268.

## AVTR-1 tests (WSL)

These need the optional AVTR-1 WSL runtime from `AVTR1_INSTALL.md` (`server\avtr-1`, `models\avtr-1`). Run them inside the WSL distro from the Nora root, e.g.:

```bash
cd /mnt/<drive>/.../nora
bash tests/avtr1_p0_probe.sh
bash tests/avtr1_p0_offline_test.sh
bash tests/avtr1_p0_warm_test.sh
bash tests/avtr1_p0_ref900x636_test.sh
```

| Script | Covers |
|---|---|
| `avtr1_p0_probe.sh` | WSL kernel, GPU/nvidia-smi, Python, torch, disk; read-only environment probe |
| `avtr1_p0_offline_test.sh` | `generate_offline` with `maria`/`plain_white`; measures runtime and GPU peak; optional `NORA_TEST_AUDIO`, `NORA_TEST_VIDEO_OUT` |
| `avtr1_p0_warm_test.py` / `.sh` | loads the AVTR pipeline once and renders several jobs; optional `NORA_TEST_AUDIO`; writes results under `videos\avtr1_p0_*` |
| `avtr1_p0_ref900x636_test.py` / `.sh` | tests the native 900×636 browser reference from `tests\assets\avtr1_ref_900x636.png` without crop |
| `avtr1_make_nora_portrait.py` | creates a correctly proportioned 1280×720 `nora.png` for AVTR (only needed for fixed-avatar experiments; production uses the browser reference) |

Windows-side AVTR integration test (server must be running):

```powershell
..\venv\Scripts\python.exe -B .\avtr1_p2_video_test.py
```

It posts the 900×636 reference from `tests\assets\avtr1_ref_900x636.png` to `POST /api/video` and polls the job until `done`/`error`.

## Notes

- Paths are derived from the location of this `tests` folder; moving the installation or using a copied test tree works without editing scripts.
- AVTR tests should be run only when the optional runtime is installed; they may use the GPU. Don't run them while another heavy GPU job is active.
- Test logs from a run stay next to the scripts; delete them freely before committing.
- Mocked installer tests remain isolated under the temporary test tree (`avtr1_install_harness`) and are not needed for runtime tests here.
