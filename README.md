<img width="50%" alt="Nora local voice avatar" src="https://github.com/user-attachments/assets/5e68beb5-e1b3-4c8a-94e8-4b357723e4aa" />

# Nora — local voice avatar

Nora is a highly optimized local voice avatar for Windows, designed exclusively
for NVIDIA graphics cards with at least 8 GB of VRAM. It uses existing building
blocks (Piper, whisper.cpp, ffmpeg) and writes only inside the project directory.

The main documents are this **README** (operation, configuration, layout) and
[`CLAUDE.md`](CLAUDE.md) (current technical status, facts and open topics).
Nora's realtime AVTR-1 video generation is based on
[avtr-1-win](https://github.com/rainman74/avtr-1-win).

## Starting

```bat
scripts\start_all.cmd   # starts server, Piper and the AVTR-1 bridge selected by the config
scripts\stop_all.cmd    # stops everything, including all AVTR-1 bridges
```

`start_all.cmd` reads `video.engine.profile`: `avtr1-optimized` starts its separate native bridge (port 8800), `avtr1-win` starts the native bridge (port 8799), `avtr1` starts the WSL bridge (port 8798). If the selected native runtime is absent, it falls back to WSL. All three AVTR-1 profiles have `prewarm: true`; the browser warms the selected bridge at page load. `stop_all.cmd` stops workers, server and all bridges. The per-bridge scripts are internal helpers called by these two commands and are not needed for normal operation.

First installation:

```bat
scripts\1st_install_all.cmd avtr1-win   # standard: full first installation with the native AVTR-1 main engine
scripts\1st_install_all.cmd avtr1-win --dry-run   # print all steps, change nothing
scripts\1st_install_all.cmd --help      # usage (also -h)
```

The first-install script runs, in order: Git LFS install/pull, `install_env.cmd`
(runtime, CUDA DLLs and certificates), `install_models.cmd` (models, source
trees and TensorRT caches), `trust_ca.cmd` and `open_firewall.cmd`. It finishes
with read-only checks and reports missing LFS files if needed.
See the prerequisites below before running it.

**Native AVTR-1 Windows runtime (`avtr1-win`, main engine):** run
`scripts\1st_install_all.cmd avtr1-win` (or
`scripts\install_avtr1_win.cmd` directly). This updates
`server\avtr-1-win`, uses the **shared Nora `venv`**, installs the AVTR-1
helper packages additively, and validates the native **sm86** engine bundle
(`AMPERE_PLUS` remains available as an optional bundle for RTX 40/50).
It needs no WSL. A HuggingFace account, token or access is not required; its models, engines and native
plugin arrive with the public repository via Git LFS. The existing `avtr1`
WSL profile/installer remains untouched. `--dry-run` and `--help` are
available on both installer entry points. `start_all.cmd` starts the bridge
selected by `video.engine.profile`; the native bridge defaults to the
RTX-30 `sm86` bundle; `AMPERE_PLUS` remains an optional RTX-40/50 bundle.

**Optional WSL2 fallback – AVTR-1 (`avtr1`):** this is not part of the normal first installation. It requires **WSL2 with Ubuntu 24.04.x LTS** (validated on Ubuntu 24.04.3 LTS) and NVIDIA GPU passthrough into WSL. Installation of WSL2/Ubuntu itself is not described here. Sources, models and engines come from the Nora repository via Git LFS (`git lfs pull`); **a HuggingFace account, token or access is not required, and no GitHub clone is needed**. Optionally run `scripts\1st_install_all.cmd avtr1`; it performs the normal first installation and then prepares the Linux pixi environment from the bundled sources/models (existing parts are skipped). `start_all.cmd` starts the WSL bridge when the active `video.engine.profile` is `avtr1` (or when the selected native runtime is absent). The full validated instructions are in the [AVTR-1 installation guide](AVTR1_INSTALL.md).

`venv\` and `python\` are local runtime environments and are not in Git. The
idempotent installer **`scripts\install_env.cmd`** (PowerShell core:
`scripts\install_env.ps1`) restores missing CPython 3.12.15 runtime, the shared
venv, the CUDA DLLs in `venv\cuda` and the certificates (`certs\*.key`,
`certs\ca.srl`). Existing components are left untouched; `-Force` rebuilds the
venv. The installer uses `uv` and OpenSSL. CUDA 13 DLLs and cuDNN 9 come
**exclusively from the official NVIDIA folders**:

- `C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.x\bin\x64`
  (cublas, cublasLt, cudart, nvrtc)
- `C:\Program Files\NVIDIA\CUDNN\v9.x\bin\13.x\x64` (the eight cuDNN component libraries plus `cudnn64_9.dll`)

If these folders or the matching DLLs are missing, the installer aborts with a
message to install **NVIDIA CUDA Toolkit 13.x and NVIDIA cuDNN SDK 9.x for CUDA
13**. `C:\Program Files\NVIDIA Corporation` is not currently needed; if it ever
is, first clarify which driver/SDK version is meant. The TensorRT builder is
supplemented from `tensorrt_libs`; see `CLAUDE.md` for details.

## Status indicator (dot next to the avatar name)

The small dot in the top-left bar shows Nora's connection/activity state:

| Dot | Meaning |
|---|---|
| 🟢 | Nora is connected and ready (live/idle state, including after a finished answer). |
| 🟠 | Nora is busy: thinking, generating an answer, or rendering a video. |
| 🔴 | An error occurred, for example a connection problem or a failed video render. |
| ⚪ | Initial state before the connection is established. |

The dot is a status indicator only; it does not mean that the microphone itself is recording. In particular, the 🟠 phase covers the whole wait while a video is being prepared.

## Loading models

**`scripts\install_models.cmd`** (PowerShell core: `scripts\install_models.ps1`)
idempotently downloads missing files from `scripts\model_sources.json` into
`models\`, adds the SadTalker source tree and builds missing
TensorRT engines under `models\trt\cache`. The model path is independent of the
venv; the installer uses the existing `venv\Scripts\python.exe`, and missing
components are downloaded as `.part` files and only renamed after a complete
download. Options: `--download-only`, `--trt-only`, `--dry-run`.
Existing models are never deleted. TensorRT engine generation occupies the GPU;
run `scripts\stop_all.cmd` during the build.

`start_all.cmd` waits until the worker (8790) and server (8765/8443) respond.
SadTalker (8792) is only awaited when its profile in the ini has
`prewarm: true` (`video.engine.profiles.sadtalker`); after that it prints its
completion message (timeout 600 s, otherwise a warning listing the missing
services). `stop_all.cmd` only prints a
stop confirmation.

Then open in the browser: `https://<LAN-IP>:8443/` (LAN) or
`http://127.0.0.1:8765/`. HTTP requests from the LAN are automatically
redirected to HTTPS (the microphone requires a secure context). Without a
worker, live mode runs without model frames.

The services stay warm until `stop_all` runs: the server starts SadTalker only
when `video.engine.profiles.sadtalker.prewarm` is `true`. Otherwise the video
service stays off — it is not needed for live mode — and starts on demand
when a video job needs it. The lip-sync worker keeps Wav2Lip/the enhancer
loaded. Closing the browser stops nothing. Start through `scripts\launch_hidden.py` with `pythonw.exe`
— no console windows, no terminal tabs. Logs: `logs\worker.out|err`,
`logs\server.out|err`, `logs\sadtalker.out|err`, `logs\whisper-server.log`. **`start_all.cmd` clears `logs\` on every call** (log
files and subfolders); the folder itself remains.

## Repository contents, Git LFS and missing parts

### What the repository contains (via Git LFS)

These model folders and the bundled Whisper server are checked in and are
directly usable after a complete LFS pull:

`models\codeformer`, `models\gfpgan`, `models\gpen`, `models\hdtr`,
`models\restoreformer`, `models\torch`, `models\trt`, `models\voices`,
`models\wav2lip`, `server\whisper\` (`whisper-server.exe` plus 18 DLLs,
whisper.cpp 1.9.6 build, Windows x64/CUDA), the Whisper bundle
(`models\whisper\ggml-large-v3-turbo-q5_0.bin` local fallback,
`models\whisper\whisper-large-v3-turbo` full model and
`models\whisper\ggml-silero-v6.2.0.bin` VAD), and the AVTR-1 runtime
(`models\avtr-1`, `server\avtr-1`, `server\avtr-1-win` with its Windows
plugin/DLLs and sm86 + optional AMPERE_PLUS engines).

The binaries are stored in Git LFS through `.gitattributes`. After cloning:

```powershell
git lfs install
git lfs pull
git lfs ls-files       # must list the model paths, not pointer files
```

Without an LFS pull, the files are only small text pointers and **not**
functional. Do not use a "Download ZIP" archive. For `models\trt`: the ready
engine caches are in the repository; if they are missing or incomplete,
`scripts\install_models.cmd --trt-only` rebuilds them.

**Not in the repository** (excluded by `.gitignore`): `models\sadtalker`,
generated AVTR runtime caches
(`server\avtr-1\.cache`, `.pixi`, `.tools`, `.wsl-home`,
`server\avtr-1-win\.cache`), as well as `venv\`,
`python\`, `certs\*.key`, `certs\*.srl`, `certs\ca.crt`, `certs\server.crt`,
`certs\server.ext`, `web\nora-setup\`, `web\nora-setup.zip` and `logs\`. The
certificates are created locally by the env installer or
`scripts\make_certs.sh`.

### Video feature

The following parts must additionally be present for video:

| Required | Source |
|---|---|
| `venv\`, `python\` and certificates | `scripts\install_env.cmd` (idempotent) |
| `models\sadtalker` | **not in the repository** by default; `scripts\install_models.cmd` downloads the missing SadTalker tree from `scripts\model_sources.json`. Only needed if SadTalker is used. |
| AVTR-1 (`avtr1` WSL, `avtr1-win` native and `avtr1-optimized`) | **from the repository via Git LFS**: `server\avtr-1`, `models\avtr-1` and `server\avtr-1-win` (Windows source, models, seven active engines plus the FP32 fallback decoder, plugin DLL). A HuggingFace account, token or access is not required; no clone is needed. |
| `ffmpeg.exe` in `PATH` | FFmpeg is used for video encoding and Whisper audio preparation. A build with CUDA/NVENC support is recommended; without it the final encode falls back to `libx264`. |
| Enhancer/TRT models (`gpen`, `gfpgan`, `codeformer`, `restoreformer`, `hdtr`, `trt`, `torch`) | **from the repository via Git LFS**; `models\trt` can alternatively be rebuilt with `scripts\install_models.cmd --trt-only`. |
| `models\voices` for TTS | **from the repository via Git LFS** (`models\voices\*.onnx` and `.onnx.json`). |

`models\sadtalker\src\gfpgan\weights` and the other SadTalker weights live in
the unchecked-in `models\sadtalker` tree and are fetched by the model installer.
The Nora worker starts SadTalker with `enhancer=None`; the default folder is
provisioned in full.

### Whisper fallback

The local Whisper server is only needed when Groq does not respond (e.g. HTTP
429) or `stt.profile` is set to `whisper`. In that case both parts must exist:

| Required | Source |
|---|---|
| `models\whisper\ggml-large-v3-turbo-q5_0.bin` (default), `models\whisper\whisper-large-v3-turbo` (full model) and `models\whisper\ggml-silero-v6.2.0.bin` (VAD) | **from the repository via Git LFS**. The q5_0 model is selected for the local fallback; the full model remains available via `whisper_models`. If the selected model fails to start/load, `whisper_fallback_model` is tried. |
| `server\whisper\` with `whisper-server.exe` and the DLLs | **from the repository via Git LFS**: `whisper-server.exe` and 18 DLLs (whisper.cpp 1.9.6 build, Windows x64/CUDA). |
| `ffmpeg.exe` in `PATH` | as for the video feature; used for audio preparation. |
| `venv\` and `python\` | `scripts\install_env.cmd`; without this runtime neither Nora nor the Whisper server starts. |

`stt.prewarm` defaults to `false`; when set to `true` it starts
`server\whisper\whisper-server.exe` during Nora startup. The first Groq HTTP
429 triggers Whisper prewarm in the background even with `prewarm: false`.
`stt.vad: true` uses `models\whisper\ggml-silero-v6.2.0.bin`. Nora
uses the top-level `stt.whisper_model` selection (default
`large-v3-turbo-q5_0`, `ggml-large-v3-turbo-q5_0.bin`); the full
`whisper-large-v3-turbo` remains available via `whisper_models`. If the selected
server startup/load fails, `stt.whisper_fallback_model` is tried. The local q5
fallback currently runs on CUDA (`stt.whisper_use_gpu: true`);
`stt.whisper_threads: 12` applies only when GPU is off. Restart Nora to apply
a change. If the bundled
`server\whisper`, both bundled models or the VAD file are missing, the local
fallback cannot start, even if the rest of the Nora server is running. Health
reports the active local model (`stt_local_model`), the fallback name and
whether the fallback is active.

## Licenses

Nora's own files are under the **PolyForm Noncommercial License 1.0.0**
(`LICENSE`); commercial use only by agreement (`COMMERCIAL-LICENSE.md`). All
third-party licenses and provenance notices are in `licenses/README.md`. The
license texts of the bundled Python distributions are in `licenses/python/`, the
upstream texts and model cards in `licenses/upstream/`. The check
`venv\Scripts\python.exe scripts\check_licenses.py` maps every Git-tracked file
to a license or project group. **Caution:** the GPEN license notice is stored,
but upstream has no formal LICENSE file. HDTR-Net has no license (All Rights
Reserved); Wav2Lip, CodeFormer and parts of InsightFace are explicitly
non-commercial. These open points are documented in `licenses/README.md` and
must be clarified before publication.

## Services

| Service | Address | Process |
|---|---|---|
| Main server (HTTP/HTTPS + WebSocket) | `http://127.0.0.1:8765`, `https://<LAN-IP>:8443` | `server\app.py` (venv) |
| Lip-sync worker (Wav2Lip + enhancer) | `127.0.0.1:8790` | `server\lipsync_worker.py` (venv) |
| SadTalker service (video, persistent) | `127.0.0.1:8792` | `server\sadtalker_worker.py` (venv) |
| Local Whisper server (STT fallback) | `http://127.0.0.1:8796` | `server\whisper\whisper-server.exe` (managed by the main server; `stt.prewarm`) |

`stop_all.cmd` stops everything (process patterns + ports
8765/8443/8790/8792/8794/8796). Service command lines are always started with
quotes.

## Layout

```text
nora\
├─ server\        app.py (FastAPI: HTTP/HTTPS, WS, STT, LLM, Piper, video jobs),
│                 lipsync_worker.py (Wav2Lip 96/256 + enhancer), wav2lip256.py,
│                 sadtalker_worker.py, whisper\ (whisper-server.exe + DLLs,
│                 via Git LFS), wav2lip_src\ (audio.py, hparams.py, models\ — Wav2Lip source)
├─ web\           index.html, app.js, avatar.js, style.css
├─ assets\        portrait, eye/mouth states, masks; sources in assets\src
├─ config\        nora.json (all profiles and settings)
├─ scripts\       start_all.cmd, stop_all.cmd, stop_all.ps1, launch_hidden.py,
│                 nora_paths.py, install_env.cmd/.ps1 + requirements/ + install_support/,
│                 install_models.cmd/.ps1 + install_models.py + model_sources.json,
│                 certificates (make_certs.sh, trust_ca.cmd,
│                 open_firewall.cmd), gpen_video.py, gfpgan_video.py
├─ certs\         ca.crt, server.crt/.key, openssl.cnf
├─ models\        (mostly via LFS) wav2lip\, gpen\, gfpgan\ (incl. weights\), codeformer\,
│                 restoreformer\, hdtr\, sadtalker\, whisper\, torch\, trt\, voices\
├─ logs\          runtime logs, video jobs (not in the repo; cleared on start)
├─ venv\          shared runtime for server, GPU workers and Piper (not in the repo)
├─ python\        CPython 3.12.15 runtime (not in the repo)
├─ README.md      this manual
└─ CLAUDE.md      technical status, facts, open topics
```

Models in detail: `models\wav2lip\` (`wav2lip96.onnx`, `wav2lip256.onnx`),
`models\gpen\` (GPEN-BFR-256/512/1024 as `.onnx` and `.fp16.onnx`),
`models\gfpgan\`, `models\codeformer\`, `models\restoreformer\`,
`models\hdtr\` (`lip-clarity-model.pth` 191 MB, HDTR-Net; `lip-clarity-model.onnx`
62 MB, exported from it; `landmarks.json` cache of the 68-point landmarks of
the base and wide-open portrait),
`models\sadtalker\` (only needed for the optional SadTalker engine),
`models\whisper\` (`ggml-large-v3-turbo-q5_0.bin` local fallback,
`whisper-large-v3-turbo` full model and `ggml-silero-v6.2.0.bin` VAD),
`models\torch\hub\checkpoints\` (`s3fd-619a316812.pth`, `2DFAN4-11f355bf06.pth.tar`
for `face_alignment`) and `models\trt\cache\` (TensorRT engines).
`TORCH_HOME` is set to `models\torch` in `scripts\nora_paths.py`, so the model
cache stays inside the project. ONNX is the only Wav2Lip model source
(`models\wav2lip\wav2lip96.onnx` and `wav2lip256.onnx`).

## Pipeline (live)

Browser microphone → VAD (silence threshold `stt.vad_silence_ms`, default 750
ms) → Opus/WebM over WebSocket → STT profile (`stt.profile`: `groq` =
whisper-large-v3-turbo in the cloud; `whisper` = local **`whisper-server.exe`**
on port 8796 with the model selected by `stt.whisper_model`; if Groq fails,
e.g. with 429, the local Whisper server is
used automatically) → deepseek-flash (streaming) → Piper TTS (`piper.profile`:
currently `kerstin-medium`, other profiles `kerstin`, `ramona`, `eva-k`) → PCM
over WebSocket → WebAudio → mouth frames from the worker. A shared HTTP client
(`http_client()` in `app.py`, keep-alive) is used for Groq, DeepSeek, workers
and video services.

**Piper 1.9.2 (piper1-gpl):** runs fully inside `venv` (Python package
`piper-tts==1.9.2`, its own venv with the bundled Python). The server calls the
hard-wired `venv/Scripts/piper.exe --output-raw -m <voice>`; the native 1.9
CLI is used directly. Each voice profile contains only
`"voice": "./models/voices/<name>.onnx"` (relative to the project root) and
optionally `speaker`. Available profiles: `kerstin-medium` (active), `eva-k`, `ramona`,
`kerstin`.
The server starts Piper with `PYTHONUTF8=1` and
`PYTHONIOENCODING=utf-8` so that German umlauts and the sharp s are read directly from UTF-8 (the
Windows cp1252 trap). CUDA: `onnxruntime-gpu==1.32.0` in the venv; the server
calls Piper with `--cuda` and prepends `venv\cuda` (CUDA 13, NVRTC 13 and cuDNN
9 DLLs in the CUDA 13 build) to the child process's `PATH`. No system CUDA
toolkit is required.

Interrupting: a new utterance (or `interrupt`) cancels the running answer on
the server; pending segments are discarded. On a phone, tapping the microphone
additionally stops playback without switching the microphone off.

The header shows: voice · sample rate · `stt <profile>` · lip-sync profile
(`wav2lip` or `wav2lip256`) · enhancer · optionally “muted”. The LLM model
(`deepseek-flash`) is not shown in the header.

On a **smartphone**, the text input, send button and history disappear;
**microphone, mute, video and eye** remain visible in the bottom bar. On a
**tablet**, the microphone, input field, send button (paper plane) and history
remain; the control bar is also 12 px above the bottom edge, with the history
directly above it. At the top left, **Setup** opens the certificate guide
(`/setup`).

**Android audio:** on Android the page deliberately opens the microphone
**without** echo/noise suppression and without AGC. Only then does Chrome stay
in media mode and the volume buttons control **media volume** (with processing
enabled, Chrome on Android switches to “call” mode, the buttons control call
volume and the sound stays fixed/too loud). Because the microphone hears Nora's
own speaker without echo suppression, **automatic voice interruption on
Android is enabled in Live mode** (`ui.android_voice_interrupt: true`), but
**disabled while Video is playing**: video playback uses the video element
instead of the WebAudio analyser, so the echo calibration cannot see the TTS
level and would otherwise make Nora react to her own video audio. On **all
platforms** the microphone is ignored while the video element is playing, so
even speaker bleed containing the video's final words cannot become a user
turn. In Video mode **tapping the microphone** stops the video immediately,
clears the pre-roll and waits for the first voiced block before starting a
fresh take (it never auto-submits silence, which Whisper could hallucinate as
„Vielen Dank.“). If Vision is on, the current camera frame is captured on the
first spoken block of that take. In Live mode automatic Android voice interruption is calibrated against the **delayed TTS signal**
(`ui.android_echo_delay_ms`, default 300 ms) and enabled only after a warm-up
phase (`ui.android_echo_warmup_ms`, 600 ms). The echo component is learned as
the upper quartile of measurements plus a 20% safety margin; interruption only
happens when the microphone level exceeds the expected echo level by
`ui.android_interrupt_margin` (1.35), is at least `ui.android_interrupt_min`
(0.07), is capped at `ui.android_interrupt_threshold` (0.14; 0 = no upper
limit), and persists for `ui.android_interrupt_sustain_ms` (150 ms). **Tapping
the microphone** still interrupts immediately. After reloading the page, the
always-on microphone is off and must be tapped once. On iOS/desktop, the standard Live-mode interruption logic applies; Video mode always requires an explicit mic tap.

**Microphone and STT safeguards:** on desktop browsers Nora enumerates audio
inputs and selects a physical PC microphone, skipping virtual/phone devices
such as NVIDIA Broadcast, OBS or virtual cables (Windows may otherwise choose
a silent virtual microphone as the default). A turn is only sent after at least
200 ms of voiced blocks; the server measures the WAV once per request in 50-ms
frames and rejects too-short or low-energy clips before Groq/Whisper. Known
silence hallucinations such as "Vielen Dank.", "Hohoho." or "Bis zum nächsten
Mal." are dropped when the clip has under 400 ms voiced evidence; Groq
segments with low confidence are filtered as well. Replies are always logged
as `Nora:`. If a video was playing, the microphone
automatically re-enables on ended/pause/error or a duration watchdog, and the
video echo guard self-heals when a video has already ended.

## Live lip-sync

`lipsync.profile` selects the model (default `wav2lip`); both profiles store the
ONNX path directly in `model`:

| Profile | Face | Note |
|---|---|---|
| `wav2lip` | 96 px | Live default; ONNX (`models\wav2lip\wav2lip96.onnx`) with TensorRT FP16; `face_mode: 0` |
| `wav2lip256` | 256 px | Wav2Lip v2; ONNX (`models\wav2lip\wav2lip256.onnx`, `a_alpha` included) with TensorRT FP16 |
| `wav2lip-hq` | 96 px | like wav2lip but **`face_mode: 1`**: 30% wider/square crop following wav2lip-onnx-HQ → noticeably less mouth opening; uses the same local `wav2lip96.onnx`; `mouth_dx: 7` corrects the mouth shifted about 7 px to the left by this |

The ONNX files are the only model source and are loaded without PyTorch. The
profiles carry `architecture`, `model` (relative to `scripts\`; `onnx` is accepted as an alias), for the 96 one optionally `face_mode` (`0` = original
portrait crop, `1` = wider/square crop like wav2lip-onnx-HQ for less mouth
opening; `mouth_dx` shifts the mouth area horizontally in portrait pixels
(default 0; `wav2lip-hq` 7, the HDTR enhancer profiles override it with 9 or
12; the nose/philtrum area is not shifted)), `mouth_width` compresses/stretches
the mouth area horizontally around the base mouth center (`wav2lip` 0.93 and
`wav2lip-hq` 0.88 → mouth width about 154 px like the base; also overridable
per enhancer), `lip_match` matches the lips of the Wav2Lip patch to the base in
color (target statistics of the blurred base over the HDTR lip mask; lips only,
not teeth/skin) and for the 256 one `a_alpha`; a `checkpoint` is optional
(export/fallback only, as long as a `.pth` exists). Wav2Lip path:
`TensorrtExecutionProvider` (FP16, cached engine); if TensorRT fails, the
worker uses CUDA ONNX. All frames run with a fixed batch size (96: 64, 256: 8,
padded), so TensorRT builds only one engine per profile. `/health` reports
`wav2lip_provider` (`tensorrt`/`CUDAExecutionProvider`) and `checkpoint` (ONNX
name). **Wav2Lip does not need `s3fd.pth`**; face boxes come from
`face_alignment` (`models\torch`, see above) and `logs\boxes.json`. The
TensorRT engine is bound to the GPU architecture (sm86), TensorRT version
(10.16) and model shape and cannot be downloaded; `models\trt\cache` is the
ready cache for this machine. The first engine build takes a few minutes once;
afterwards the worker loads the cached engine in seconds.

Enhancers are profiles (`lipsync.enhancer.profile`): `gpen-256/512/1024`
(FP32 ONNX, `blend`), `gpen-256-rt`/`gpen-512-rt` (FP16 ONNX, `type: gpen-rt`,
`align: true`; the profile name is `gpen-512-rt`),
`gfpgan` (PyTorch GFPGANer; `weight` 0.5–0.8, `blend`), `gfpgan-rt` (FP16 ONNX
via TensorRT, `blend`), `gfpgan-1024-rt` (GFPGAN-1024: input 512, output 1024;
**FP32 ONNX with TensorRT FP32**, `blend` 0.9, `align: true`; **no TensorRT
FP16** — the FP16 engine returns an empty image), `hybrid` (two stage:
GPEN-512 → GFPGAN-1024, aligned, live only; ~10.6 s for 113 frames),
`restoreformer-rt` (FP16 ONNX, `blend`), `codeformer-rt` (FP16 ONNX, `blend` +
`fidelity` 0..1, default 0.9; `weight` does not exist for ONNX profiles),
`none`.
In addition the **HDTR-Net profiles** (actual teeth restoration, model locally
under `models\hdtr\lip-clarity-model.pth`, about 191 MB; code in
`server\hdtr_model.py`): `hdtr-rt` (Wav2Lip + HDTR only, without GPEN; faster),
`hdtr-gpen-512-rt` (GPEN-512 with `align: true`, `blend: 0.9`, then HDTR) and
`hdtr-gfpgan-1024-rt` (GFPGAN-1024 with `align: true`, `blend: 0.9`,
**TensorRT FP32** (`trt_fp16: false`), then HDTR; the teeth appear clearer/
whiter in comparison frames than with GPEN-512, but the profile is much more
compute-intensive). `mouth_dx` can also be placed directly in the enhancer
profile and then overrides the lip-sync profile value: `hdtr-gpen-512-rt` 9.0,
`hdtr-gfpgan-1024-rt` 12.0 (measured mouth center; the GPEN profile needs less
correction than GFPGAN). HDTR uses a nose-to-chin mouth crop, the inner teeth
mask is interpolated per frame from the landmarks of the base and wide-open
portraits according to mouth opening (`models\hdtr\landmarks.json`,
recomputed automatically when assets change), and only the teeth area is
copied back; lips, skin and motion remain. Only frames with visible mouth
opening are restored. **HDTR runs via TensorRT like Wav2Lip and GPEN:**
`teeth_restore.model` points directly to the ONNX
`../models/hdtr/lip-clarity-model.onnx` (62 MB, exported from the local
checkpoint); the associated `.pth` in the same folder is a
fallback/export source; the worker also accepts entries with `model: .pth` +
`onnx: ...`. It loads with
`TensorrtExecutionProvider` FP16 and a cached engine under `models\trt\cache\hdtr`
(`trt_fp16: true`; `/health` reports `hdtr_provider`, `hdtr_model`, `hdtr_fp16`).
FP16 differs from PyTorch by only 0.00028 on average (practically identical);
if ONNX/TensorRT fails, PyTorch takes over; if the ONNX is missing, the worker
exports it once at startup. Measurements with the 150-frame test wav:
`hdtr-rt` 2.38 s (16 ms/frame; 1.65 s measured warm), `hdtr-gpen-512-rt` 6.74 s (45 ms/frame); `gpen-512-rt` alone ~5 s. `hdtr-gpen` is therefore close to the
real-time limit (40 ms/frame) and can still show slight gaps live; `hdtr-rt` is
much faster. The HDTR profiles are separate profiles and are not active while
`lipsync.enhancer.profile` is set to `gpen-512-rt`; for HDTR set the enhancer to
`hdtr-rt` or `hdtr-gpen-512-rt`. `wav2lip-hq` is independent of this and can be
combined with any enhancer. `align: true` in the profile enables FFHQ alignment
(5 landmarks from `logs\boxes.json`); `trt_fp16: false` builds the TensorRT
engine in FP32 (required for GFPGAN-1024). `every_frame: false` restores every
second frame. `open_scale` controls mouth opening (1.0 = model; <1 dampens
toward a closed mouth; >1 extrapolates and opens further, recommended 0.8–0.9
or 1.1–1.2; >1.3 becomes artificial). `teeth` brightens light teeth pixels and
sharpens them; `smooth_temporal` (0..1, 0 = off) blends in the previous frame
against jitter; `interpolation_weight` is the name of the same smoothing as in
Deep-Live-Cam (takes precedence, default 0); `sharpness` (0..2, default 0)
sharpens the enhancer patch with an unsharp mask (sigma 3, 0.4 doubles the
Laplacian mean); `hf_detail` (0..2, default 0.85) overlays the portrait's
high-frequency details on the mouth patch (only without enhancer);
`exposure_match` (0..1, default 1.0) matches brightness at the border ring (96
px only). The worker reads all lip-sync settings only at startup →
`stop_all.cmd` + `start_all.cmd`, then reload the page. `offline · -` in the
header means the worker on 8790 is currently unreachable, typically while it is
building a one-time TensorRT engine for a new enhancer.

At sentence end, Wav2Lip frames are shown only during their own audio (no
50-ms overhang); the worker generates frames to the end of the audio (mel
padding 0.25 s silence). The fallback via `openness` keeps the soft 50-ms
transition.

## Video mode

`video.engine.profile` selects the renderer (default `avtr1-optimized`):

| Profile | Input | Note |
|---|---|---|
| `sadtalker` | portrait + audio | persistent service 8792, 3D head movement; ~17 s per audio second |
| `avtr1` | current browser canvas reference + audio | WSL2 Ubuntu 24.04.x LTS; optional fallback bridge 8798; native viewport resolution; started by `start_all.cmd` when selected or when the native runtime is absent |
| `avtr1-win` | current browser canvas reference + audio | native Windows AVTR-1 bridge 8799; shared Nora venv; sm86 and optional AMPERE_PLUS engine bundles; native viewport resolution; starts automatically via `start_all.cmd` |
| `avtr1-optimized` | current browser canvas reference + audio | isolated native bridge 8800 with its own code, cache and lifecycle scripts; same read-only AVTR-1 models/engines; outputs 17 fps (`fps` configurable); leaves `avtr1` and `avtr1-win` untouched |

For the AVTR-1 profiles, the bridge already returns browser-ready H.264/AAC at the requested viewport size. With enhancer `none`, Nora therefore avoids scaling or encoding again: native uses Windows ffmpeg for the faststart copy, while the WSL bridge performs the no-reencode faststart remux inside Linux. AVTR-1 also uses its own answer-length guidance; SadTalker keeps the longer render-time guidance. Other renderers keep their normal final-encode path.

`avtr1-optimized` is a separate native profile based on the same AVTR-1 artifacts. Its motion engine still renders the fixed 25 fps motion grid; its own bridge maps the motion frames onto the configured output rate (currently **17 fps**) so duration and audio synchronization stay intact. This is output cadence only and does not make the neural renderer itself faster. `avtr1` and `avtr1-win` remain separate, unchanged profiles that continue to output 25 fps.

Video mode owns the GPU while it is active and is **on by default** (like audio being on). The lipsync worker is off at startup and while Video mode is active; toggling Video off enables and starts exactly one wav2lip worker. Toggling Video on again hard-stops all of them; video jobs never restart a worker. All three AVTR-1 profiles have `prewarm: true`; the page requests `/api/video/prewarm` once for the current viewport and the selected bridge loads the AVTR pipeline before the first question.

LLM streaming and TTS happen before the GPU render queue (`VIDEO_LOCK`); only the actual render/enhancement is serialized. A new video question marks older queued/waiting jobs as cancelled before the GPU phase. An already running bridge render is not aborted mid-render.

AVTR prewarm loads the pipeline and the current reference avatar. Window resizing and each new video turn schedule/refresh the prewarm (resize is debounced by 600 ms); a new video turn prewarms while its LLM/TTS answer is still being prepared. Running AVTR renders can be cooperatively cancelled at chunk boundaries. Each video job records `timings` (LLM, TTS, lock wait, bridge load/render, GPU phase, total) for diagnosis.

After every video job Nora removes its WAV, reference image and intermediate render files, but keeps the final MP4. Finished MP4s are retained as the newest 20 or for 7 days, whichever keeps more; older files are removed. Video job records and bridge progress entries are cleaned after one hour (and capped in count); active jobs are never removed.

SadTalker is not a diffusion model: `vae`, `steps`, `guidance` and `deepcache`
do not exist there. Instead `checkpoint` (directory), `reference` (source
image), `size`, `preprocess`, `pose_style`, `expression_scale`, `batch_size` and
`still` are configurable.

SadTalker itself runs with **PyTorch/CUDA** (no TensorRT/ONNX Runtime);
TensorRT is used in video only by the downstream enhancer. `checkpoint` is a
directory with several weights (safetensors bundle, mapping network, BFM files), not a single weight. `batch_size: 2` is the safe default on the 10 GB
GPU; higher values (>2) have not been reliably tested.

**Current video quality:** SadTalker creates the raw video at 512 px and it is
then scaled to 900×900. The video enhancer is set to `none`; `still: true`
keeps the source head pose stable while mouth and expression remain animated.
Final H.264 conversion uses
**NVENC/CUDA** (`h264_nvenc`, CQ 20) with a `libx264` fallback; audio remains
AAC. SadTalker's upstream function is named
`save_video_with_watermark`, but it is always called with `watermark=False` — no
watermark is burned in. For more head movement/expression, `still`,
`pose_style` and `expression_scale` can be tested; the 512-px model limit
remains the main constraint.

**Dynamic reference:** before every video job the client renders a clean canvas
frame (base layer including current zoom/crop and `avatar_blur`, without UI and
without live mouth) and sends the PNG with `reference_width/height/box` to
`/api/video`. Whether the canvas is frozen during waiting is controlled by
`ui.video_freeze` (`true` = freeze, `false` = keep running; currently `false`).
SadTalker uses this image per job; the worker caches source coefficients per
reference. The finished video
takes the aspect ratio of the reference (viewport crop), because SadTalker's
full preprocessing preserves the reference dimensions; the existing NVENC
final encode scales to the target size in a single pass. No additional
encoding pass. `video.engine.profiles.sadtalker.reference` remains the fallback
for calls without a client reference.

`video.enhancer` is applied (profiles `gfpgan`, `gpen-256/512/1024`, `none` and
`gfpgan-rt`, `gpen-256-rt`, `gpen-512-rt`, `gfpgan-1024-rt`, `restoreformer-rt`,
`codeformer-rt`): `gpen-*`, `gfpgan-rt`, `gfpgan-1024-rt`, `restoreformer-rt`,
`codeformer-rt` via `scripts\gpen_video.py` (TensorRT FP16, engine cache;
`codeformer-rt` with `--fidelity`), `gfpgan` via `scripts\gfpgan_video.py`
(PyTorch GFPGANer), `none` = raw. SadTalker runs without its own enhancer.
During rendering the lip-sync worker is stopped and restarted
afterwards (GPU). Video jobs are in `videos\`.

**AVTR-1 (`avtr1-optimized` native, active; `avtr1-win` native; `avtr1` WSL fallback):** All use the
**current browser canvas reference for every job** and render at that
reference's native resolution (for example 900×636 or 640×240), so they stay
aligned with PC and phone viewports. Opaque RGBA references have their alpha
channel dropped so the original canvas background is kept; genuinely
transparent references use the configured `background`. The native profile
runs in the shared Nora venv via the Windows bridge on port 8799
(`server\avtr1_bridge\server.py`), uses the repository-bundled source under
`server\avtr-1-win` and defaults to `AVTR1_ENGINE_BUNDLE=sm86`
(`AMPERE_PLUS` is optional for RTX 40/50). The WSL profile `avtr1` remains
unchanged on port 8798 with its Pixi environment and source under
`server\avtr-1`; it is not started when the native installation exists.
The separate `avtr1-optimized` profile uses its own bridge code on port 8800
(`server\avtr1_optimized_bridge\server.py`), its own cache and lifecycle scripts,
the same read-only AVTR-1 artifacts, and 17 fps output. The native `avtr1-win`
profile (port 8799) and WSL profile `avtr1` (port 8798) remain unchanged at
25 fps. `scripts\start_all.cmd` starts exactly one AVTR-1 bridge selected by
`video.engine.profile` (`avtr1-optimized` by default; `avtr1-win` native and
`avtr1` WSL when selected), and `scripts\stop_all.cmd` stops all bridges.
Like SadTalker the active engine is
activated with the Video button; while video mode is active Wav2Lip/HDTR stays
off and the second click turns video mode off again.

The native default decoder is mixed precision (`decoder_b5_fp16_pinned.engine`): its InstanceNormalization layers are pinned to FP32 while the rest of the decoder runs in FP16; the all-FP32 `decoder_b5_fp32.engine` remains as fallback. WSL keeps its all-FP16 engine bundle and runs faststart ffmpeg inside its Linux pixi environment. See the [AVTR-1 installation guide](AVTR1_INSTALL.md) for the measured comparison.

## LAN / Internet access / certificates

The server listens on 8765 (HTTP) and 8443 (HTTPS). The browser only allows the
microphone in a secure context: `scripts\trust_ca.cmd` imports `certs\ca.crt`
into the **user** certificate store (`certutil -addstore -user root`), and
`scripts\open_firewall.cmd` creates the firewall rules. Recreate:
`sh scripts/make_certs.sh` (SAN: `<LAN-IP>`, 127.0.0.1, localhost,
nora.local and `server.tls.external_domain` from `config/nora.json`; the script creates
`certs\openssl.cnf` because the bundled OpenSSL otherwise looks for
`C:/OpenSSL/SSL/openssl.cnf`). After a new SAN, restart the server and possibly
close Edge completely. Setup guide for phone/tablet:
`http://<LAN-IP>:8765/setup` (reachable via the **Setup** button in the
header; the certificate removal steps are there as well).

The LAN IP for new certificates is taken from `server.tls.lan_ip` when set;
when empty, Nora detects the IPv4 address of the default route. The certificate
script only creates new certificates when they are missing; after changing the
LAN IP, regenerate them explicitly or remove the old certificate files first.

## Vision

With the eye toggle on, Nora captures a fresh webcam frame and attaches it to the turn: for speech it refreshes the frame at the **end of the utterance** (so an object raised while speaking is included; the speech-onset frame is only a fallback), and for text it captures when the message is sent. There is no keyword list deciding whether the image is sent: the prompt tells the LLM to use the attached image only when the question refers to it, and never to invent details. With Vision off, no frame is captured or sent.

## Configuration (`config\nora.json`)

| Key | Meaning |
|---|---|
| `stt.profile` | `groq` or `whisper` (profiles with backend/model; on Groq errors such as 429, recognition automatically falls back to the local whisper-server) |
| `stt.fallback_profile` | Local fallback profile (default `whisper`); also used for fallback when `stt.profile: groq` is active |
| `stt.whisper_model` | Direct path or `whisper_models` name of the local model (default `large-v3-turbo-q5_0` → `../models/whisper/ggml-large-v3-turbo-q5_0.bin`). Overrides the profile-level model name; the full `large-v3-turbo` remains available under `whisper_models`. |
| `stt.whisper_fallback_model` | Fallback model used automatically when the main local Whisper server fails to start/load (`large-v3-turbo-q5_0` → `../models/whisper/ggml-large-v3-turbo-q5_0.bin`). |
| `stt.profiles.whisper.whisper_model` / `whisper_models` | Profile-level local model and mapping; contains only main (`large-v3-turbo`) and fallback (`large-v3-turbo-q5_0`) |
| `stt.prewarm` | Preload the local `whisper-server.exe` at Nora startup (default `false`; starts it only on the first local STT fallback) |
| `stt.whisper_server_port` | Port of the local Whisper server (default `8796`; localhost only) |
| `stt.whisper_use_gpu` | Let the local Whisper fallback use CUDA (currently `true`; set `false` for CPU-only). Restart Nora after changing this. |
| `stt.whisper_threads` | CPU threads for local Whisper when GPU is off (default `12`) |
| `stt.vad`, `stt.vad_model` | Enable/disable Silero VAD for the local whisper-server and its relative model path (currently `true`) |
| `stt.guard` | Marker guard: when bracketed markers are mixed with normal text, only the marker remains (currently `true`, independent of VAD) |
| `stt.vad_silence_ms` | Silence after which the browser sends the recording (750 ms; also in `/api/health`). Very short values split normal speech with pauses into separate user turns |
| `piper.profile` | Voice: `kerstin-medium` (active), `eva-k`, `ramona`, `kerstin` (models in `models/voices`) |
| `tts.speed`, `tts.whole` | Speaking rate; `whole: false` = sentence-by-sentence output (faster first sound) |
| `tts.group_chars` | Sentence-by-sentence output collects complete sentences up to at least this character count (ini 30; 0 = short comma/word pieces) |
| `ui.avatar_blur` | Slight blur of **static avatar images** (base, blink, mouth states) at 1024 px; Wav2Lip mouth frames remain unchanged (ini 0.3; 0 = off) |
| `lipsync.profiles.wav2lip.mouth_width` / `wav2lip-hq.mouth_width` | Horizontal mouth scale (`wav2lip` 0.93, `wav2lip-hq` 0.88); base mouth width 154 px, measured 153–154 px; overridable per enhancer |
| `lipsync.profiles.wav2lip.lip_match` / `wav2lip-hq.lip_match` | 0–1: matches the **lip color/texture** of the Wav2Lip patch to the base (Lab mean/spread of the lips, target = base with `ui.avatar_blur`); teeth, skin and mouth movement stay unchanged. Default 0, active 1.0; needs HDTR landmarks; overridable per enhancer |
| `llm.*` (incl. `persona`, `secrets_file`) | deepseek-flash, thinking off, system prompt, path to Nora's own `.env` with the required API keys (`GROQ_API_KEY`, `DEEPSEEK_API_KEY`); relative paths resolve from `scripts\`; `max_tokens` (currently 220) limits only the answer length |
| `llm.history` | Conversation memory: `store_turns` (kept turns, 300), `recent_turns` (maximum complete question/answer pairs sent, 300), `max_context_tokens` (conservative total prompt budget including system, current question and output reserve; 1000000). Older turns are dropped in complete pairs when the token budget is reached; images are not kept in history |
| `video.engine.profiles.*.system_prompt` | Optional extra system-prompt guidance appended only for video turns of that engine profile (each profile has its own value; `avtr1`, `avtr1-win`, `avtr1-optimized`, `sadtalker` are shipped with their tuned length guidance). An empty string disables the extra guidance; a missing field also falls back to no extra guidance (empty string). This is prompt guidance, not a hard character limit |
| `lipsync.profile`, `lipsync.profiles` | Model profiles: `architecture`, `model` (ONNX), `a_alpha` (256 only; patched into an ONNX copy if needed), optional `checkpoint` |
| `lipsync.enhancer.profile`, `…profiles` | Enhancer profile: `type`, `model`, `blend`, optional `align: true` (FFHQ alignment) and `trt_fp16: false` (FP32 TensorRT); for PyTorch `gfpgan` additionally `weight`; for `codeformer-rt` `fidelity`; `hybrid` has `stage1`/`stage2` |
| `lipsync.every_frame`, `open_scale`, `teeth` | Enhancer cadence, mouth opening (1 = model, <1 dampen, >1 open), teeth brightening |
| `lipsync.smooth_temporal`, `interpolation_weight`, `sharpness`, `hf_detail`, `exposure_match` | Temporal smoothing (0 = off; 0.2–0.3 for jitter; `interpolation_weight` = alias with precedence), sharpening after the enhancer (0..2, sigma 3), high-frequency portrait details (default 0.85, only without enhancer), brightness matching (0..1, 96 px only) |
| `video.engine.profile`, `…profiles` | Renderer (`avtr1-optimized` active, `avtr1-win` native, `avtr1` WSL, `sadtalker`); `avtr1-optimized`: separate bridge on port 8800, `fps: 17`, `background`, `timeout_s`, `prewarm`; `avtr1-win`: `type: avtr1-win`, `url: http://127.0.0.1:8799`, `background`, `timeout_s`, `prewarm`; `sadtalker`: `checkpoint`, `reference`, `size`, `preprocess`, `pose_style`, `expression_scale`, `batch_size`, `still`, `prewarm`. SadTalker is configured via its checkpoint/reference/size/preprocess/pose_style/expression_scale/batch_size/still/prewarm keys. |
| `video.engine.profiles.avtr1-optimized.fps` | Output frame rate of the isolated optimized AVTR-1 profile (currently `17`; allowed 1–60, default 17). Uses the same fixed 25 fps AVTR-1 motion engine and maps output frames without changing duration/audio sync. `avtr1` and `avtr1-win` have no FPS override and stay at 25 fps. |
| `video.enhancer.profile`, `…profiles` | Video post-processing (like `lipsync.enhancer`, without `every_frame`) |
| `ui.captions`, `ui.object_fit` | Subtitles; `cover`/`contain` for display |
| `ui.video_freeze` | `true` freezes the canvas while waiting for a video; `false` keeps the avatar moving (currently `false`; ini change requires a server restart) |
| `ui.crossfade` | `true` fades between canvas and video at video start and end; `false` = immediate hard switch |
| `ui.crossfade_duration` | Crossfade duration in milliseconds; `0` = immediate hard switch even with `ui.crossfade: true` |
| `ui.avatar_name` | Display name of the avatar (window title, header, log labels and setup page) |
| `ui.prewarm_mic` | Warm up the desktop microphone so the first words are not lost right after clicking (default `true`; the browser shows its microphone icon, but nothing is recorded; `false` = no pre-warm) |
| `vision.max_side`, `vision.jpeg_quality` | Webcam image: longest edge (1024 px) and JPEG quality (0.8) for the LLM request |
| `vision.max_bytes`, `vision.mirror` | Maximum server-side image size (4,000,000 bytes) and optional mirroring (default `false`) |
| `progress.video`, `progress.wav2lip` | Progress indicator while waiting/rendering: `dots` (three animated dots, default), `percent` (percentage, with server progress updates for video and live Wav2Lip) or `none` (hide the indicator completely; status captions are unaffected). Applies to video mode and live Wav2Lip; `progress` is a top-level block |
| `ui.android_voice_interrupt` | Automatic voice interruption on Android in Live mode (default `true`; in Video mode disabled because the video audio bypasses the WebAudio echo calibration; tap the mic in Video mode to interrupt and start a fresh take) |
| `ui.android_echo_delay_ms`, `android_echo_warmup_ms` | Delay of the TTS level for echo matching (300 ms) and warm-up before enabling voice interruption (600 ms) |
| `ui.android_interrupt_margin`, `android_interrupt_min`, `android_interrupt_sustain_ms` | Android voice interruption: factor above measured echo (1.35), minimum RMS (0.07), duration above threshold (150 ms) |
| `ui.android_interrupt_threshold` | Absolute upper bound of the Android RMS threshold (0.14; `0` = only adaptive echo threshold). Lower = more sensitive; Android only |
| `server.host`, `server.port`, `server.tls.*`, `lipsync.url` | Network (HTTP 8765, TLS 8443, worker 8790) |
| `server.tls.external_domain` | Public hostname used for the setup-page links and certificate SAN |
| `server.tls.lan_ip` | LAN IP for new server certificates; empty = auto-detect default-route IPv4 |

**Secrets:** Nora reads only its own `.env` (configured with `llm.secrets_file`; relative paths resolve from `scripts\`). Put only the required keys there: `GROQ_API_KEY` and the key selected by `llm.key_env` (`DEEPSEEK_API_KEY`). The file is ignored by Git; there is no automatic fallback to another application's `.env`.

**Runtime notes:** One WebSocket microphone recording is capped at 60 seconds; exceeding it stops the recording with a visible error. `/api/health` reports `latency` with median and p95 values over the last 100 finished turns (per timing field). Video output is explained under [Video mode](#video-mode).

Notes:

- **GPEN** has only `blend` (equivalent to `--alpha`); everything else comes
  from the raw image. `weight` exists only for PyTorch **GFPGAN** (0.5–0.8) and
  acts in addition to `blend`; ONNX profiles (`gfpgan-rt`, `gpen-*`,
  `restoreformer-rt`, `codeformer-rt`) use `blend`, and `codeformer-rt`
  additionally `fidelity` (`w`).
- **Wav2Lip-256** has its own architecture (`server\wav2lip256.py`) and a larger
  face crop.
- The **worker** reads `lipsync.*` only at startup, and the **server** reads all
  other blocks only at startup — after changes run `stop_all.cmd` +
  `start_all.cmd`.

## Paths in the configuration

All paths in `config\nora.json` are either relative (base is the **scripts
directory**) or use the placeholder syntax:

| Form | Meaning | Example |
|---|---|---|
| `../models/...` | relative to `scripts\` | `../models/gfpgan/GFPGANv1.4.pth` |
| `../certs/...` | relative to `scripts\` | `../certs/server.crt` |
| `./models/voices/...` | relative to the project root (Piper voice, `voice`) | `./models/voices/de_DE-kerstin-medium.onnx` |
| `%APPPATH%/...` | parent directory of the project | |
| absolute paths | work unchanged | |

Resolution happens centrally in `scripts\nora_paths.py` (`ROOT` = `scripts\..`,
`APPPATH` = `scripts\..\..`; `APPPATH` and `TORCH_HOME` are set as environment
variables). The start script (`start_all.cmd`) also sets `APPPATH` and derives
its paths from `%~dp0..`.

## Changing the portrait images

The five states are PNG files in `assets\src\`; the browser loads the JPEGs from
`assets\`. After a new set (all commands from the project root; `venv` has
torch/face_alignment):

1. Put five PNGs (1024×1024) directly into `assets\src\` under the names
   `avatar_base.png`, `avatar_blink.png`, `avatar_mouth_half.png`,
   `avatar_mouth_open.png`, `avatar_mouth_wide.png`. If they are named
   `incoming_a.png` … `incoming_e.png`,
   `venv\Scripts\python.exe scripts\install_variants.py` takes them over (saves
   existing files as `*.prev.png`).
2. Check roles: `venv\Scripts\python.exe scripts\classify_frames.py assets\src`
   (landmarks: eye opening, mouth gap, sorted output).
3. Align: `venv\Scripts\python.exe scripts\align_assets.py [--force]`
   (phase correlation in the eye band; corrects only real offsets > 1.5 px).
4. Generate JPEGs: `venv\Scripts\python.exe scripts\sync_assets.py`
   (PNG→JPG into `assets\`).
5. Masks: `venv\Scripts\python.exe scripts\make_masks.py`
   (writes `assets\mask_eyes.png` and `assets\mask_mouth.png` from landmarks
   based on `avatar_base.png`; `make_eye_mask.py` creates only the eye mask with
   the same formula).
6. `scripts\stop_all.cmd` + `scripts\start_all.cmd` — the worker recalculates
   face and mouth boxes (`logs\boxes.json`).

## Git and builds

- **Build number:** in `server\app.py` (`BUILD`) and as cache-buster in `web\index.html` (`?v=<build>`) — change both together, otherwise the browser uses a cached UI. The build is always last in the header.
- **Tags:** current builds are tagged `build-XX`.
- **Repo:** `origin` = `https://github.com/rainman74/nora.git` (public), branch
  `master`. Local runtime environments and logs are excluded by `.gitignore`;
  model weights are managed through Git LFS as described above.

## Verification commands

```
curl -s 127.0.0.1:8765/api/health          # build, voice, rate, enhancer, worker provider
curl -s 127.0.0.1:8790/health              # GPU worker
curl -s 127.0.0.1:8792/health              # SadTalker
curl -s 127.0.0.1:8796/health              # local whisper-server (only when started)
```

Technical status and open topics: `CLAUDE.md`.
