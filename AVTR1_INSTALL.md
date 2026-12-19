# AVTR-1 on Windows – Installation and Validation Guide

**Status:** 18 Dec 2026, **Build 319**, build commit `56ae6c1`  
**Active path:** **`avtr1-win`** – native Windows bridge on port 8799, shared Nora `venv`, standard bundle `sm86` (RTX 30; `AMPERE_PLUS` optional for RTX 40/50).  
**AVTR-1 revisions:** native source/models `server\avtr-1-win` (commit `c34c37c`), WSL fallback `server\avtr-1` (commit `eb1e5a8`) and `models\avtr-1` (Linux engines) are now part of the Nora repository (Git LFS).  
**WSL fallback:** the WSL2 profile `avtr1` on port 8798 remains available and is selected via `video.engine.profile` (or started when the native AVTR-1 installation is missing). `start_all.cmd` always starts only one bridge.

**AVTR-1 project (upstream):** <https://github.com/rainman74/avtr-1-win>

The earlier WSL2 guide is retained as historical reference and for the fallback. The current installation commands are:

```bat
scripts\1st_install_all.cmd avtr1-win   :: native default (recommended)
scripts\1st_install_all.cmd avtr1       :: WSL2 fallback
```

Neither requires a HuggingFace account, HuggingFace access or a GitHub clone: source code, models and engines are delivered through Git LFS from the Nora repository. Help is available with `scripts\1st_install_all.cmd --help` or `-h`.

**Native Windows path `avtr1-win`:** `scripts\1st_install_all.cmd avtr1-win` or `scripts\install_avtr1_win.cmd` uses the bundled sources under `server\avtr-1-win` and the existing shared Nora `venv`, and validates the native **sm86** bundle. Models, engines and the plugin DLL are included in the Nora repository via Git LFS. The existing `avtr1` WSL path remains unchanged. `--dry-run` and `--help` are supported.

---

## 1. Purpose and storage location

- AVTR-1 runs in **WSL2 with Ubuntu 24.04.x LTS** (validated on Ubuntu 24.04.3 LTS); WSL2 is only the Linux runtime.
- The Nora README mentions this WSL2/Ubuntu prerequisite and links to this guide; WSL2/Ubuntu installation instructions are not duplicated there.
- **All AVTR-1 files live under the Nora folder on Windows:**
  - Source/repository: `D:\Apps\nora\server\avtr-1`
  - Linux Pixi environment: `D:\Apps\nora\server\avtr-1\.pixi`
  - Linux Pixi binary: `D:\Apps\nora\server\avtr-1\.tools\bin\pixi`
  - Caches: `D:\Apps\nora\server\avtr-1\.cache`
  - Models/engine artifacts: `D:\Apps\nora\models\avtr-1` (AVTR uses the `main` subfolder inside it)
- From WSL, all of this is visible under `/mnt/d/Apps/nora/...`. No AVTR sources, venvs or weights are needed in the WSL home directory.
- The model directory path is derived from the Nora installation folder and passed to WSL as `AVTR1_LOCAL_STORAGE` (no hard-coded `D:`); this means Nora can be moved, for example to `E:\Tools\nora`.

---

## 2. Previously validated baseline

| Step | Status | Result |
|---|---|---|
| WSL2 Ubuntu available and startable | ✅ validated | WSL kernel `6.18.58.1-microsoft-standard-WSL2` |
| GPU passthrough in WSL | ✅ validated | `NVIDIA GeForce RTX 3080, 10240 MiB, 621.47` |
| Basic tools | ✅ | `git`, `python3` 3.12.3 present |
| Linux `pixi` | ✅ | `pixi 0.87.0` under `D:\Apps\nora\server\avtr-1\.tools\bin\pixi` (executable from WSL) |
| AVTR-1 repo under Nora | ✅ | `D:\Apps\nora\server\avtr-1`, commit `eb1e5a8` |
| Pixi environment under Nora | ✅ | `D:\Apps\nora\server\avtr-1\.pixi\envs\default`, Python 3.12.0; `pixi info` shows cache/env/bin under `server\avtr-1` |
| Pixi caches under Nora | ✅ | `D:\Apps\nora\server\avtr-1\.cache\rattler`, `.cache\huggingface` |
| Model directory | ✅ validated | `AVTR1_LOCAL_STORAGE=/mnt/d/Apps/nora/models/avtr-1`; storage root is `models\avtr-1\main` |
| Model download | ✅ complete | From the Nora repository via Git LFS: 2.7 GB, all artifacts under `D:\Apps\nora\models\avtr-1\main` |
| TRT engine build | ✅ | 7 AVTR-1/renderer/HuBERT engines under `...\main\renderer_runtime_artifacts_cc` and `...\speech2motion_runtime_artifacts_cc`; total model folder size is now 3.8 GB |
| Offline test | ✅ | `--speech fe10956e358c.wav` (7.70 s), avatar `maria`, background `plain_white`: 195 frames / 7.8 s MP4 generated |
| Cold measurement | ✅ | Total run **85.25 s** including pipeline load; late chunks approx. **167 ms**; measured GPU peak **5,628 MiB** |
| Custom avatar `avatar_base.png` | ✅ | **Important:** do not copy the square original directly – the AVTR loader resizes it bluntly to 1280×720 and distorts the face. The correct input is a 16:9 portrait at **1280×720**, with the 1024×1024 original scaled proportionally to 720×720 and the sides filled with a softly fading background. This produces a clean video with `nora.png`: 195 frames / 7.8 s, **6.13 s**, approx. **152 ms/chunk** |
| Warm run in the same process | ✅ | Pipeline load **10.33 s**; jobs `maria` 7.20 s, `maria` 6.63 s, `nora` 6.13 s; GPU peak **5,765 MiB**; no model reload per job |
| Direct 900×636 browser reference | ✅ | With `Pipeline.from_artifacts(out_size=(636, 900))` directly, without cropping: 195 frames / 7.8 s, 7.06 s render, ~174 ms/chunk, peak 5,464 MiB; 900×636 output undistorted. File: `videos\avtr1_p0_ref900_direct.mp4` |
| Original background with RGBA reference | ✅ fixed | The browser PNG has alpha 255 but is four-channel. AVTR treats four channels as “transparent” and replaces the background with `plain_white`. After removing the alpha channel (RGB, three channels), the beige canvas background is preserved. |

---

## 3. Validated setup under Nora

### 3.1 Check WSL/GPU

From Windows PowerShell:

```powershell
wsl.exe -d Ubuntu -- nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
```

Expected / validated:

```text
NVIDIA GeForce RTX 3080, 10240 MiB, 621.47
```

### 3.2 AVTR-1 repo under Nora

The source code is under `D:\Apps\nora\server\avtr-1`. From WSL this is `/mnt/d/Apps/nora/server/avtr-1`:

```bash
cd /mnt/d/Apps/nora/server/avtr-1
git rev-parse HEAD
# eb1e5a89ed7bec3debe712b090efd676b3a420bd
```

The Linux `pixi` binary was copied from `~/.pixi/bin/pixi` to `server\avtr-1\.tools\bin\pixi` and is run from there. It works directly from DrvFs.

### 3.3 Pixi environment under Nora

The earlier installation in `~/avtr-1` was moved to `server\avtr-1`; the Rattler caches were moved to `server\avtr-1\.cache`. The environment was recreated at the new location using the Windows path:

```bash
TARGET=/mnt/d/Apps/nora/server/avtr-1
export PIXI_HOME="$TARGET/.tools"
export XDG_CACHE_HOME="$TARGET/.cache"
export HF_HOME="$TARGET/.cache/huggingface"
export AVTR1_LOCAL_STORAGE=/mnt/d/Apps/nora/models/avtr-1
cd "$TARGET"
"$PIXI_HOME/bin/pixi" install
"$PIXI_HOME/bin/pixi" run python --version
```

Validated: `Python 3.12.0`; `pixi info` reports:

```text
Cache dir:        /mnt/d/Apps/nora/server/avtr-1/.cache/rattler/cache
Bin dir:          /mnt/d/Apps/nora/server/avtr-1/.tools/bin
Environment dir:  /mnt/d/Apps/nora/server/avtr-1/.tools/envs
```

> With `PIXI_HOME=server\avtr-1\.tools`, the binary and global env folders live there; the project-specific environment runs in `server\avtr-1\.pixi` (Python 3.12.0 validated). Both paths are under Windows. The finished `start_wsl.cmd` / `stop_wsl.cmd` scripts set these variables automatically.

### 3.4 Set the model directory dynamically (validated)

Windows: `D:\Apps\nora\models\avtr-1` or `%APPPATH%\nora\models\avtr-1`  
WSL: `/mnt/d/Apps/nora/models/avtr-1`

Confirmed during the download run:

```text
AVTR1_LOCAL_STORAGE=/mnt/d/Apps/nora/models/avtr-1
Storage: /mnt/d/Apps/nora/models/avtr-1/main
```

The downloaded files are under `D:\Apps\nora\models\avtr-1\main\...` (approx. 879 MB). The `main` subfolder belongs to the AVTR model directory.

---

## 4. Models and sources from the Nora repository (no HF token required)

The AVTR-1 sources (`server\avtr-1`), WSL models/engines (`models\avtr-1`) and native runtime (`server\avtr-1-win`) are distributed with the Nora repository via Git LFS. A HuggingFace account, HuggingFace access, `HF_TOKEN` and a manual download are **not** required. After a fresh clone, this is sufficient:

```powershell
git lfs install
git lfs pull
```

`scripts\install_avtr1_wsl.ps1` or `server/avtr1_bridge/install_wsl.sh` check the bundled files and skip any external model download. If sources or models are missing, run `git lfs pull` in the Nora checkout first. The `HF_HOME` variable remains only a local cache path inside `server\avtr-1\.cache`; it contains no token and is not needed for a download.

---

## 5. Bridge, Nora profile, start/stop (validated)

### 5.1 AVTR-1 bridge

- Code: `server\avtr1_bridge\server.py` (runs in the WSL Pixi env under `/mnt/d/Apps/nora/server/avtr-1`).
- Endpoints: `GET /health`, `GET /avatars`, `POST /generate`, `GET /progress?id=...`.
- Pipeline and avatar are cached in the bridge process; the same reference and size are served without reloading. For a new viewport size, the pipeline is reloaded with a new `out_size=(H,W)` (~10 s).
- Reference per job: `POST /generate` accepts `wav`, `reference`, `out`, `background`, `job_id` (both Windows and WSL paths are accepted). Opaque RGBA references are reduced to RGB (background preserved); real transparency uses matting.
- Tested from Windows: `/health` = 200, `/generate` with 900×636 reference → 195 frames, 6.85 s render, 18.49 s including pipeline/avatar load, exactly 900×636.

### 5.2 Nora profile

- `config\nora.json` contains `video.engine.profiles.avtr1` (`type: avtr1`, `url: http://127.0.0.1:8798`, `wsl_distro: Ubuntu`, `background: plain_white`, `timeout_s: 300`).
- For the test, `video.engine.profile` is set to **`avtr1`**; SadTalker remains available as a profile. The existing Video button starts the configured profile; nothing was changed in the video-mode/Wav2Lip lifecycle.
- `server\app.py`: `render_avtr1()` + engine dispatch; uses **`job["reference"]`** and `reference_width/height`; the AVTR path does not use Wav2Lip/HDTR components. SadTalker conditions were narrowed to `engine == "sadtalker"` so AVTR-1 cannot accidentally start the SadTalker fallback.
- Progress: bridge `/progress` is mapped to Nora's 20–80% band; status/errors remain in the existing `VIDEO_JOBS` schema.
- Tested end-to-end via `POST /api/video` with a 900×636 browser reference: job `63f39dadf114` → `status: done`, 900×636, 19.2 s including the first pipeline load; an earlier warm job finished in 11.6 s.

### 5.3 Start/stop/docs

- `scripts\start_wsl.cmd` → PowerShell `start_wsl.ps1` → WSL `server/avtr1_bridge/start_bridge.sh`: starts the bridge and waits for `/health`; tested: 26 s until ready (imports). `scripts\start_all.cmd` automatically calls `start_wsl.cmd` when the AVTR-1 installation is present; `stop_all.ps1` calls `stop_wsl.ps1`.
- `scripts\stop_wsl.cmd` → `stop_wsl.ps1` → `stop_bridge.sh`: stops the bridge and Pixi child process; port 8798 is then free. `scripts\stop_all.ps1` also calls `stop_wsl.ps1`.
- WSL fallback installation path: `scripts\1st_install_all.cmd avtr1` → `scripts\install_avtr1_wsl.cmd` → `server/avtr1_bridge/install_wsl.sh`; sources and models come from the bundled Nora repository (no Git clone, no HF download). `pixi install` creates the Linux environment; missing engines are built only when needed. `--dry-run` for `install_avtr1_wsl.cmd` and `1st_install_all.cmd avtr1 --dry-run` validated.
- `README.md`: WSL2 with **Ubuntu 24.04.x LTS** (validated on 24.04.3 LTS) is named as a prerequisite; the optional command `scripts\1st_install_all.cmd avtr1`, `--help`/`-h`, start/stop commands and the AVTR profile are described; a link to this guide is included.
- `AVTR1_INSTALL.md` (this file) lives in the Nora root.

### 5.4 Installation via `1st_install_all.cmd avtr1` / `avtr1-win`

Prerequisites:

1. **Native path `avtr1-win`:** Windows x64, NVIDIA GPU, Git LFS and the existing shared Nora `venv` (from `install_env.cmd`). No WSL, no HF_TOKEN.
2. **WSL fallback `avtr1`:** WSL2 with Ubuntu 24.04.x LTS and NVIDIA GPU passthrough. Sources (`server\avtr-1`) and models (`models\avtr-1`) are in the Nora repository via Git LFS; HF_TOKEN is no longer needed.
3. Free space for the bundled sources/models (Git LFS); `pixi install` may additionally download packages for the Linux environment.

Help and dry run:

```bat
scripts\1st_install_all.cmd --help
scripts\1st_install_all.cmd -h
scripts\1st_install_all.cmd avtr1-win --dry-run
scripts\1st_install_all.cmd avtr1 --dry-run
```

Procedure:

1. Normal Nora first installation (Git LFS, `install_env`, `install_models`, certificates, firewall).
2. **`avtr1-win`:** `install_avtr1_win.cmd` checks the GPU and shared venv, additively installs missing AVTR-1 helper packages, uses the bundled sources/models/engines from `server\avtr-1-win`, and validates the native pipeline with `AVTR1_ENGINE_BUNDLE=sm86`. No clone, no engine rebuild, no HF download.
3. **`avtr1` (WSL fallback):** `install_avtr1_wsl.cmd` → `install_wsl.sh` checks WSL/GPU, uses the bundled sources and models, installs Linux `pixi` if needed, and creates the Linux environment with `PIXI_HOME`/`XDG_CACHE_HOME`/`HF_HOME` under `server\avtr-1`. Missing engines are built with `pixi run build-trt-engines`; the seven engines and the pipeline are validated.
4. Existing files are never overwritten; the step is repeatable.
5. Running without an AVTR argument remains the normal Nora installation.

### 5.5 Isolated test of the optional installation (validated)

At `D:\Apps\nora-test\avtr1_install_harness`, a complete Nora test tree was created with **stub installers** for `install_env`, `install_models`, `trust_ca`, `open_firewall` and a **fake `wsl.exe`**. Results:

- `1st_install_all.cmd --help` and `-h`: usage with optional `avtr1`, `--dry-run`, `-n`, prerequisites; exit code 0.
- `1st_install_all.cmd avtr1 --dry-run`: shows the optional AVTR-1 step, changes nothing; exit code 0.
- `1st_install_all.cmd --dry-run` without `avtr1`: unchanged, no optional step.
- `1st_install_all.cmd avtr1` (full, mocked): calls the stub installers and the real `install_avtr1_wsl.cmd` → `install_avtr1_wsl.ps1` → fake `wsl.exe` in sequence; the fake `wsl.exe` logs the `install_wsl.sh` call with the test-root path; no real WSL change.
- In addition, the real `install_wsl.sh` was run in the test-root directory with a **fake `pixi`**:
  - Run 1: `pixi install`, model download call and engine build are executed; 7 dummy engines are created only under `D:\Apps\nora-test\...`.
  - Run 2: `TensorRT engines already present - skipping build`; exit code 0. The real pipeline-load validation of the script is a fake call in the fake environment; on the real installation it was already practically confirmed by the successful offline render (195 frames).
- The test root is separate from the real Nora installation; the running server under `D:\Apps\nora` was not used/restarted for these tests.

### 5.6 AVTR-1 output frame rate

Nora configures the output frame rate per AVTR-1 profile with
`video.engine.profiles.avtr1.fps` and
`video.engine.profiles.avtr1-win.fps`; both shipped profiles are set to
**17 fps**. The AVTR-1 motion engine is fixed at **25 fps** (640 samples per
motion frame at 16 kHz = 40 ms; HuBERT is downsampled from 50 Hz to 25 Hz).
The bridge therefore maps the 25 fps motion stream onto the configured output
rate by dropping or repeating frames, preserving the video duration and audio
synchronization. This is output cadence only: it does not make the neural
rendering faster and is not an engine-level FPS setting. Allowed values are
1–60; omitting `fps` defaults to 25. Restart Nora after changing it.


---

## 6. Current status and open items (18 Dec 2026)

- **Native integration implemented:** profile `avtr1-win` (port 8799) is active; `avtr1` (WSL, 8798) remains as fallback. `start_all.cmd` selects the bridge according to `video.engine.profile` and always starts only one.
- **Models/sources in the Nora repository:** `models\avtr-1`, `server\avtr-1`, `server\avtr-1-win`, `models\whisper\whisper-large-v3-turbo` and `models\whisper\ggml-silero-v6.2.0.bin` are distributed via Git LFS. Runtime caches (`.cache`, `.pixi`, `.tools`, `.wsl-home`, `.git`) remain local.
- **RTX 3080 measurement (Build 293, FP32 decoder):** 1280×720, 60.2 s, 1505 frames in the shared venv with sm86: 92.1 s test / 95.6 s wall (292 ms/chunk), 0 CUDA-720. AMPERE_PLUS: 128.0 s test / 131.3 s wall (404 ms/chunk) – do not use on RTX 30. 900×636 native warm: 10.6 s (266 ms/chunk); WSL reference ~6.1–7.1 s (~152–174 ms/chunk). 640×240 was confirmed natively but is barely faster than 900×636 because most of the work is resolution-independent.
- **Mixed-precision decoder (Build 314, native default):** the decoder is now FP16 with 16 InstanceNormalization layers pinned to FP32 (`decoder_b5_fp16_pinned.engine`) instead of all FP32. The earlier all-FP16 decoder produced CUDA error 720; the pinned variant runs with 0 errors. Measurement with identical 5-s WAV/900×740: native 4.12 s render / 158.2 ms per chunk (previously FP32 7.00 s / 273.2 ms), WSL 3.93 s / 151.4 ms. Image comparison against FP32: 37.0 dB PSNR. The original `decoder_b5_fp32.engine` remains in the bundle as fallback; to revert, change the `decoder` mapping in `server\avtr-1-win\src\avtr1_renderer\artifact_configs\v1.py`.
- **Microphone/STT stability (Build 315–319):** video playback releases the microphone again on ended/pause/error/watchdog; desktop picks a physical PC microphone instead of a silent virtual device (NVIDIA Broadcast); client and server discard overly short/energy-less recordings and known Whisper silence hallucinations (“Vielen Dank”, “Hohoho”, “Bis zum nächsten Mal”). WAV validation is computed only once per request. Replies are always logged as `Nora:`.
- **AMPERE_PLUS:** validated on the RTX 3080; RTX 40/50 hardware testing is still pending. Default remains sm86.
- **Documentation:** README.md, CLAUDE.md and this guide are updated to Build 319 (mixed-precision decoder, microphone/STT guards); the six local planning documents are under `D:\Sources\avtr-1-win\planning\` and are maintained there as planning history with an updated header note.
