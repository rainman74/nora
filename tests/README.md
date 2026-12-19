# Nora test scripts

All scripts in this directory resolve the Nora installation root **relative to the tests directory**:

- Python: `Path(__file__).resolve().parents[1]`
- WSL shell: `$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)`

Temporary files and logs produced by these tests stay under `tests\.tmp`, `tests\*.log`, or the installation's `videos` directory.

## Unit tests

Run with the Nora venv; no running server is required:

```powershell
..\venv\Scripts\python.exe -B .\test_server_runtime_helpers.py
..\venv\Scripts\python.exe -B .\test_video_and_history_helpers.py
..\venv\Scripts\python.exe -B .\test_speech_text_and_vision_helpers.py
..\venv\Scripts\python.exe -B .\test_process_path_guard.py
..\venv\Scripts\python.exe -B .\test_progress_modes.py
..\venv\Scripts\python.exe -B .\test_history_memory.py
..\venv\Scripts\python.exe -B .\test_quickwins_helpers.py
..\venv\Scripts\python.exe -B .\test_whisper_models.py
```

| Script | Covers |
|---|---|
| `test_server_runtime_helpers.py` | server startup/model helpers and persistent Piper worker error handling |
| `test_video_and_history_helpers.py` | text-only video turn, first sentence, interrupted history, STT guard, soxr resampling |
| `test_speech_text_and_vision_helpers.py` | text normalization/sentence splitting, vision intent, sentence gaps |
| `test_process_path_guard.py` | process path guard (own venv/python allowed, foreign executable rejected) |
| `test_progress_modes.py` | server progress-mode parsing: `dots`, `percent`, `none`; invalid falls back to `dots` |
| `test_history_memory.py` | separate history retention/prompt-window limits, >12-turn context, complete-pair trimming under the 64000-token budget |
| `test_quickwins_helpers.py` | video prompt selection, latency p50/p95 summary, microphone buffer cap, video temp/MP4/job cleanup, Nora-owned `.env` path |
| `test_whisper_models.py` | bundled Whisper bundle: q5_0 selected (12 threads, CUDA active), full model still present, Silero VAD present; candidate selection deduplicated |
| `test_avtr1_optimized_profile.py` | `avtr1-optimized` is a separate 17-fps profile on port 8800 with its own bridge/lifecycle scripts; `avtr1` and `avtr1-win` contain no `fps` override and keep their original ports/types |

## Browser tests

These launch **Playwright with installed Microsoft Edge** and expect a running Nora server at `http://127.0.0.1:8765`. They inject test hooks into the served JS via Playwright routing; they do not modify files on disk.

```powershell
# server must already be running
..\venv\Scripts\python.exe -B .\test_voice_barge_in_browser.py
..\venv\Scripts\python.exe -B .\test_interrupted_answer_browser.py
..\venv\Scripts\python.exe -B .\test_audio_fade_browser.py
..\venv\Scripts\python.exe -B .\test_android_video_mode_echo_guard.py
..\venv\Scripts\python.exe -B .\test_progress_display_browser.py
```

| Script | Covers |
|---|---|
| `test_voice_barge_in_browser.py` | AudioWorklet/PC barge-in candidate: 150 ms sustained loud block produces `interrupt`, `audio_start`, `audio_chunk`; no console errors |
| `test_interrupted_answer_browser.py` | Interrupted answer text is shown in the chat log (`Nora (unterbrochen): …`) |
| `test_audio_fade_browser.py` | audio fade/stop and avatar state on interruption |
| `test_android_video_mode_echo_guard.py` | Android user-agent: while Video is playing, echo-like mic blocks must not interrupt/record; switching to Live mode still arms the Android voice barge-in candidate |
| `test_android_mic_gate.py` | Android raw-microphone gate accepts quiet first speech (RMS 0.03) while the desktop gate remains unchanged |
| `test_progress_display_browser.py` | thinking indicator DOM/display for `dots`, `percent`, `none` including hiding after show/hide transitions |
| `test_video_mode_mic_guard.py` | desktop Video mode ignores speaker bleed; a mic tap stops the video and starts a clean take |

An older browser test was intentionally not copied: it depended on the removed `monitorMic` analyser hook and the removed synthetic gaze layer.

## Path guard for normal and junction installs

`test_nora_path_guard.ps1` checks the shared `scripts\nora_path_guard.ps1`
helper directly with a normal real-directory tree and with a junction whose
target is a different ProgramData path. It verifies that own executables are
accepted in both layouts while foreign executables are rejected:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\test_nora_path_guard.ps1
```

## Performance-Smoke-Test (live, GPU)

Run with the Nora server and native AVTR bridge running; no user turn should be
active. It starts temporary GPU whisper-server and Piper workers on free
ports/temporary files and does not change the production configuration:

```powershell
..\venv\Scripts\python.exe -B .\test_performance_smoke.py
```

It fails if q5 Whisper is not configured for CUDA, if the warm CUDA fallback is
over 2 s, if Piper's first chunk is over 1 s, or if AVTR's average render chunk
is at least 220 ms. It also checks that q5 output is non-empty/stable, Piper
returns audio, and AVTR writes an MP4. Typical duration is 15–30 s; the
temporary GPU workers are stopped in `finally` blocks.

## AVTR-1 tests (WSL)

These need the optional AVTR-1 WSL runtime from `AVTR1_INSTALL.md` (`server\avtr-1`, `models\avtr-1`). Run them inside the WSL distro from the Nora root, e.g.:

```bash
cd /mnt/<drive>/.../nora
bash tests/avtr1_wsl_environment_probe.sh
bash tests/avtr1_offline_render_test.sh
bash tests/avtr1_warm_render_test.sh
bash tests/avtr1_reference_900x636_test.sh
```

| Script | Covers |
|---|---|
| `avtr1_wsl_environment_probe.sh` | WSL kernel, GPU/nvidia-smi, Python, torch, disk; read-only environment probe |
| `avtr1_offline_render_test.sh` | `generate_offline` with `maria`/`plain_white`; measures runtime and GPU peak; optional `NORA_TEST_AUDIO`, `NORA_TEST_VIDEO_OUT` |
| `avtr1_warm_render_test.py` / `.sh` | loads the AVTR-1 pipeline once and renders several jobs; optional `NORA_TEST_AUDIO`; writes results under `videos\avtr1_*` |
| `avtr1_reference_900x636_test.py` / `.sh` | tests the native 900×636 browser reference from `tests\assets\avtr1_ref_900x636.png` without crop |
| `avtr1_make_portrait_1280x720.py` | creates a correctly proportioned 1280×720 `nora.png` for AVTR-1 (only needed for fixed-avatar experiments; production uses the browser reference) |

Windows-side AVTR-1 integration test (server must be running):

```powershell
..\venv\Scripts\python.exe -B .\avtr1_video_pipeline_test.py
```

It posts the 900×636 reference from `tests\assets\avtr1_ref_900x636.png` to `POST /api/video` and polls the job until `done`/`error`.

## AVTR-1 WSL installer mock (no real WSL)

The PowerShell test builds a complete fake Nora tree under `tests\.tmp\avtr1-installer-harness`, copies the real main/AVTR-1 installer scripts, stubs `install_env`/`install_models`/`trust_ca`/`open_firewall` and compiles a fake `wsl.exe`. It verifies `--help`/`-h`, `avtr1 --dry-run`, the unchanged plain dry-run and the full mocked `avtr1` call chain without running a real installer, WSL command or system change:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\test_avtr1_installer_mock.ps1
```

The generated log is `tests\.tmp\avtr1-installer-harness\test_log.txt`.

## AVTR-1-win installer mock (no real installer/venv/uv)

The PowerShell test builds an isolated fake Nora tree under
`tests\.tmp\avtr1-win-installer-harness`, copies the real
`install_avtr1_win.*` and `1st_install_all.cmd` scripts, comments out the
already-tested normal installer calls in the temporary copy only, and compiles
fake `python.exe`/`uv.exe` stubs. It verifies the native `avtr1-win` dry-run and
full mocked install path (bundled checkout, helper check, editable package
install call, pipeline-load marker, sm86 completion message):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\test_avtr1_win_installer_mock.ps1
```

The generated log is `tests\.tmp\avtr1-win-installer-harness\test_log.txt`.
The fake python/uv only log their arguments; nothing is written outside
`tests\.tmp` and the real venv/AVTR checkout is not touched.

## Notes

- Paths are derived from the location of this `tests` folder; moving the installation or using a copied test tree works without editing scripts.
- AVTR-1 tests should be run only when the optional runtime is installed; they may use the GPU. Don't run them while another heavy GPU job is active.
- Test logs from a run stay next to the scripts; delete them freely before committing.
- The mocked installer test recreates its isolated temporary tree on every run; it never uses or needs the old `nora-test` tree.
