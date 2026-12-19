# CLAUDE.md — Nora

Nora is an ultra fast near realtime local voice avatar for Windows, for NVIDIA
graphics cards with at least 8 GB VRAM. This file is the current technical fact sheet. See `README.md` for
operation and configuration and `licenses/README.md` for licensing.

## Architecture and current state

- **Live:** browser microphone → WebSocket (Opus/WebM) → STT → DeepSeek
  streaming → Piper TTS → WebAudio → Wav2Lip mouth frames from the GPU worker.
- **Video mode:** the answer is rendered through `POST /api/video`. The active
  engine is **`avtr1-optimized`**: isolated native AVTR-1 bridge on port 8800,
  shared Nora venv, same read-only AVTR-1 artifacts, sm86 engine bundle
  (optional `AMPERE_PLUS` for RTX 40/50), output fps 17. The unchanged native
  `avtr1-win` profile (port 8799, 25 fps) and optional `avtr1` WSL fallback
  (port 8798, 25 fps) remain available. AVTR-1 receives the current browser reference per job and renders at
  the reference's native viewport size. Wav2Lip/HDTR is not used in Video mode.
  SadTalker remains available with its configured enhancer/encoder. Video jobs
  and intermediates are under `videos/`.
- **Default mode:** the page starts with **Video mode ON**. `lipsync.enabled` is
  `false`; the lip-sync worker is not started by `start_all`/`launch_hidden`
  and stays off until Video is toggled off. Toggling Video off starts exactly
  one Wav2Lip worker; toggling it on stops all lip-sync workers and video jobs
  never restart them.
- **AVTR-1 rendering:** `avtr1-win`/`avtr1-optimized` use the mixed-precision
  `decoder_b5_fp16_pinned.engine` (16 InstanceNormalization layers pinned to
  FP32, remaining decoder layers FP16); the all-FP32 decoder remains as a
  fallback. `avtr1-optimized` has its own bridge source
  `server/avtr1_optimized_bridge/server.py`, port 8800, cache
  `server/avtr-1-win/.cache/bridge-optimized`, and start/stop scripts; it
  sends `fps` per generate request (currently 17) and maps the fixed 25 fps
  motion grid to that output rate. `avtr1` and `avtr1-win` are unchanged:
  separate profiles/bridges, no `fps` setting, fixed 25 fps. No model or
  TensorRT engine file was changed and no new engine is needed. Native warm
  measurements at 17 fps (900×636, 5-s WAV): 85 frames, about 138–141 ms per
  render chunk; AVTR + q5 Whisper use about 6.6 GB of the 10 GB GPU.
- **Background loading/prewarm:** the page calls `/api/video/prewarm` with its
  exact viewport. The server calls the native bridge `/warm`, which loads both
  pipeline and reference avatar ahead of the first video job. A debounced
  (600 ms) resize triggers another prewarm; each new turn prewarms its exact
  reference while LLM/TTS run. Jobs expose `timings` (`llm_ms`, `tts_ms`,
  `lock_wait_ms`, bridge pipeline/avatar/render timings, `gpu_phase_ms`,
  `total_ms`).
- **Video answer guidance (Build 326):** each video engine profile owns its
  extra prompt guidance in `video.engine.profiles.<profile>.system_prompt`
  (`avtr1`, `avtr1-win`, `avtr1-optimized`, `sadtalker`); an empty string disables it. The server
  appends it only to video turns; a missing field falls back to an empty
  string (no extra guidance). Nora's general persona and `llm.max_tokens` are separate.
- **Queue and cancellation:** LLM streaming, TTS and audio stretching run before
  the video GPU lock; only rendering/enhancement is inside it. A newly accepted
  `/api/video` marks older queued/thinking/rendering jobs `cancelled`; workers
  check after LLM, after TTS and before/after the bridge call. The bridge also
  supports cooperative `/cancel`, checked at pipeline/avatar load and every
  render chunk.
- **Vision:** the eye is a toggle. While enabled, a fresh webcam frame is sent to
  the LLM as a data URL on every turn (for voice, refreshed at the end of the
  utterance). There is no keyword/intent gate; the prompt tells the LLM to use
  the image only when relevant and never invent details. With Vision off, no
  frame is captured or sent.
- **Camera selection:** Vision prefers physical PC cameras, ignores phone and
  virtual cameras when a PC camera exists (NVIDIA Broadcast, OBS, virtual
  cables, phone labels), retries with per-camera constraints/timeouts and
  reports busy/denied/missing separately. A camera whose track label is
  phone-like is rejected.
- **STT:** primary profile `groq` (`whisper-large-v3-turbo`, German). Local
  fallback profile `whisper` uses `large-v3-turbo-q5_0`
  (`ggml-large-v3-turbo-q5_0.bin`, 574 MB) on CUDA with VAD; the full
  `whisper-large-v3-turbo` remains available under `stt.profiles.whisper.whisper_models`.
  Current settings: `stt.prewarm: false`, `stt.vad: true`, `stt.guard: true`,
  `stt.whisper_use_gpu: true`, `stt.whisper_threads: 12` (threads apply only
  when GPU is off). Set `whisper_use_gpu: false` for CPU-only. Keep q5 on CUDA:
  CPU-only testing was very slow and produced unusable output.
- **Groq fallback:** the first Groq HTTP 429 starts the local Whisper fallback
  and skips Groq for 300 s. After the cooldown Groq is tried again; another 429
  starts a fresh 300-s fallback period. The cooldown is held in server memory
  and resets on server restart. The first 429 also starts Whisper preload when
  it is not already running.
- **STT guards:** client requires at least 200 ms of voiced blocks above the
  gate before sending a turn. Server computes WAV voice metrics once per request
  (50-ms frames: duration, raw RMS, peak, voiced_ms) and rejects too-short or
  low-energy clips before Groq/Whisper. Groq segments with
  `no_speech_prob >= 0.50` or `avg_logprob < -0.8` are dropped. Known silence
  phrases (for example "Vielen Dank.", "Hohoho.", "Bis zum nächsten Mal.") are
  dropped when the clip has under 400 ms voiced evidence. Video replies are
  always logged/prefixed as `Nora:`.
- **Video microphone guard:** while the `<video>` element is playing, all
  platforms ignore microphone input (including desktop speaker bleed); tapping
  the microphone stops playback and starts a fresh take. `videoPlaying` is
  cleared by `onended`, `onerror`, pause-after-play and a duration watchdog;
  the mic handler also self-heals for already-ended/paused video. On Android,
  Live mode keeps automatic voice interruption with adaptive echo thresholds;
  Video mode never self-interrupts on its own audio.
- **Desktop microphone:** `openMicStream()` enumerates audio inputs and prefers
  a physical PC microphone, excluding phone and virtual devices such as NVIDIA
  Broadcast, OBS and virtual cables. Windows can otherwise select a silent
  virtual microphone as default.
- **Android voice gate (Build 325):** because Android input processing is
  disabled for normal media audio mode, the raw microphone is quieter than
  the desktop-processed signal. Normal listening uses voice gate 0.022 on
  Android instead of the desktop 0.045, so the first utterance is captured;
  the 200 ms voiced-duration guard and desktop/echo paths are unchanged.
- **Piper:** persistent `piper_worker.py` with `kerstin-medium` active (other
  profiles exist). TTS numbers cover German money, thousands, negatives,
  fractions, multipliers, years, `m²` and phone-number groups.
- **History/timing:** `llm.history` keeps complete question/answer pairs within
  `store_turns`, `recent_turns` and `max_context_tokens`; `/api/health` reports
  `latency` median/p95 over the latest 100 turns. Live microphone recordings
  are capped at 60 s with a visible error; `stt.vad_silence_ms` is 750.
- **Root resolution:** `server/app.py`, `avtr1_bridge/server.py`,
  `lipsync_worker.py` and `sadtalker_worker.py` derive `ROOT` via
  `Path(os.path.abspath(__file__))`, not `.resolve()`. The server/venv/models
  directories may be junctions; starting through the repository path keeps
  `config`, `scripts`, `web`, `assets` and `logs` in the repository.
- **FFmpeg:** `ffmpeg.exe` comes from `PATH` (CUDA/NVENC build recommended;
  `libx264` fallback works without CUDA). `TORCH_HOME` is `models\torch`.
  `APPPATH` is the parent of the project.

## Runtime environment

- Shared `venv\` (CPython 3.12.15) and runtime
  `python\cpython-3.12.15-windows-x86_64-none`; server, GPU workers and Piper
  use this `venv`. Core versions: PyTorch `2.5.1+cu121`, TensorRT
  `10.16.1.11`, ONNX Runtime GPU `1.32.0`, NumPy `2.5.5`.
- AVTR helper packages (`roma`, `attrs`, `tenacity`, `onnx-graphsurgeon`) are
  installed in the shared venv and pinned in `scripts\requirements\venv.txt`.
  WSL `avtr1` keeps its Pixi environment.
- Idempotent installer: `scripts\install_env.cmd` / `install_env.ps1` restores
  CPython, venv, CUDA DLLs, `sitecustomize.py`, TensorRT builder and
  certificates; `-Force` rebuilds the venv.
- CUDA sources are the official NVIDIA folders under `C:\Program Files\NVIDIA
  GPU Computing Toolkit\CUDA\v13.x\bin\x64` and `C:\Program Files\NVIDIA\CUDNN\v9.x\bin\13.x\x64`.
  `venv\cuda` contains the 14 required cuDNN 9/CUDA 13 DLLs; do not copy the
  optional plug-in `cudnn_engines_tensor_ir64_9.dll` into it and do not mix DLLs
  from other applications. `nora_paths.enable_tensorrt()` adds
  `tensorrt_libs`, `torch/lib` and `venv/cuda` to DLL search paths/PATH.
- `venv`, `python`, certificates, `web/nora-setup/`, `web/nora-setup.zip`,
  `*.lnk` and `logs/` are local and not tracked.

## Models and assets

- **Git LFS:** `models\codeformer`, `models\gfpgan`, `models\gpen`,
  `models\hdtr`, `models\restoreformer`, `models\torch`, `models\trt`,
  `models\voices`, `models\wav2lip`, `server\whisper\` (`whisper-server.exe`
  and 18 DLLs, whisper.cpp 1.9.6, Windows x64/CUDA),
  `models\whisper\ggml-large-v3-turbo-q5_0.bin`,
  `models\whisper\whisper-large-v3-turbo`,
  `models\whisper\ggml-silero-v6.2.0.bin`, `models\avtr-1`, `server\avtr-1`
  and `server\avtr-1-win` (sources, models, seven active sm86 engines plus the
  FP32 fallback decoder, optional AMPERE_PLUS engines, Windows plugin DLL).
- **Local only:** `models\sadtalker` and generated AVTR runtime caches
  (`server\avtr-1\.cache`, `.pixi`, `.tools`, `.wsl-home`,
  `server\avtr-1-win\.cache`).
- After cloning run `git lfs install` and `git lfs pull`; pointer files are not
  usable models.
- Model installer: `scripts\install_models.cmd` / `.ps1` →
  `install_models.py` + `model_sources.json`; downloads missing files atomically
  and builds missing TensorRT engines. Options: `--download-only`, `--trt-only`,
  `--dry-run`.
- SadTalker checkpoints are under `models\sadtalker\checkpoints`; active render
  size is 512 and Nora starts SadTalker with `enhancer=None`.
- Whisper bundle: q5_0 is selected for local fallback, the full model and
  Silero VAD are bundled. The Whisper server binaries are under
  `server\whisper\`.
- **GFPGAN weights:** `models\gfpgan\weights` contains the alignment,
  detection and parsing weights; `nora_paths.gfpgan_weights_root()` temporarily
  changes cwd to `models/` during initialization. SadTalker also has the
  standard `models\sadtalker\src\gfpgan\weights`.
- **Assets:** source PNGs are in `assets\src\`; `scripts\sync_assets.py`
  generates JPEGs in `assets\`. For new images run `install_variants.py` →
  `classify_frames.py` → `align_assets.py` → `sync_assets.py` → `make_masks.py`,
  then restart the worker.
- **AVTR-1:** native Windows runtime in `server\avtr-1-win`; WSL fallback in
  `server\avtr-1` with its Pixi env. Upstream public repo:
  <https://github.com/rainman74/avtr-1-win>. Nora tracks the bundled sources as
  ordinary files; nested Git metadata is not used at runtime.

## License status

- Nora's own files: **PolyForm Noncommercial License 1.0.0** (`LICENSE`,
  `COMMERCIAL-LICENSE.md`); commercial use needs a separate agreement.
- Third-party notices are in `licenses/README.md`, `licenses/upstream/`,
  `licenses/python/` and `licenses/runtime/`; coverage check:
  `scripts\check_licenses.py`.
- GPEN is academic/non-commercial. HDTR-Net is **All Rights Reserved** without
  a license; permission is required before redistribution. Wav2Lip, CodeFormer
  and parts of InsightFace are also non-commercial. Clarify before publication.
- AVTR-1/Pixi upstream license files are under
  `licenses\upstream\avaturn-live-avtr-1\` and `licenses\upstream\pixi\`.

## Open topics

1. **AVTR-1:** AMPERE_PLUS is built but needs RTX 40/50 hardware validation;
   sm86 is the standard bundle. A long mixed-precision endurance run is still
   recommended.
2. **STT:** Groq's daily/rate limit causes recurring HTTP 429; q5 CUDA is the
   tested local fallback. Real-device observation of residual hallucinations
   and physical-vs-virtual microphone choice remains useful.
3. **Android voice interruption:** sensitivity in Live mode still benefits from
   real-device observation; Video mode is guarded by `STATE.videoPlaying` and
   the microphone-tap interruption flow.
4. **Deferred optimizations:** SadTalker batch size above 2 remains optional.

## Git and builds

- Remote: `origin` = `https://github.com/rainman74/nora.git`, branch `master`.
- Current build: **Build 331** in `server\app.py` (`BUILD`) and cache-busters
  in `web\index.html` (`?v=331`); bump both together.
- After code/documentation changes: `git tag build-<number>`, `git push origin
  master`, `git push origin build-<number>`.
- `config/nora.json` can contain local changes; check before committing.
- Current technical facts are here; operation/configuration is in `README.md`;
  license details are under `licenses/`.
