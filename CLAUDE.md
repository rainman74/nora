# CLAUDE.md — Nora

Nora is a highly optimized local voice avatar for Windows, designed exclusively
for NVIDIA graphics cards with at least 8 GB of VRAM. This file is the
consolidated technical fact sheet and current status. See `README.md` for
operation and configuration, and `licenses/README.md` for licensing.

## Architecture and data flow

- **Live:** browser microphone → WebSocket (Opus/WebM) → STT → DeepSeek streaming
  → Piper TTS → WebAudio → Wav2Lip mouth frames from the GPU worker.
- **Video mode:** the answer is rendered through `POST /api/video`; the active
  `video.engine.profile` is **`avtr1-win`** (native Windows AVTR-1 bridge on
  port 8799, shared Nora venv, standard sm86 engines, optional AMPERE_PLUS for
  RTX 40/50). The legacy `avtr1` WSL profile on port 8798 remains untouched as
  fallback. AVTR-1 receives the current browser reference per job and renders
  at the reference's native viewport size; Wav2Lip/HDTR is not used while
  video mode is active. SadTalker still uses the configured
  enhancer/encoder. Video jobs and intermediates are under `videos/` (outside
  the cleaned logs).
- **Vision:** the eye is a toggle. While enabled, a fresh webcam image is sent to
  the LLM as a data URL on every turn; there is no keyword/intent gate on the
  client or server (the prompt still tells the LLM to use it only when the
  question relates and never invent details). For voice turns the frame is
  refreshed at the end of the utterance, so a hand/object raised while speaking
  is included; the earlier speech-onset frame is only a fallback. A future text turn waits for its
  own video job: stale video poll loops are invalidated by a turn sequence.
- **STT:** `stt.profile: groq`, `stt.fallback_profile: whisper`,
  `stt.prewarm: false` (default; local Whisper starts on demand), `stt.vad: true`,
  `stt.guard: true`; local fallback uses q5 with CUDA
  (`stt.whisper_use_gpu: true`, `whisper_threads: 12`). Set
  `whisper_use_gpu: false` for CPU-only. Local fallback
  configured via `stt.whisper_server_port: 8796`,
  `stt.whisper_model: "large-v3-turbo-q5_0"` (the fast quantized fallback
  `../models/whisper/ggml-large-v3-turbo-q5_0.bin`; the full model remains
  available as `large-v3-turbo` under `whisper_models`) and
  `stt.whisper_fallback_model: "large-v3-turbo-q5_0"`; VAD model
  `ggml-silero-v6.2.0.bin`. The top-level `whisper_model` overrides
  `stt.profiles.whisper.whisper_model`. If server startup/load with the main
  model fails, `ensure_whisper_server()` retries automatically with the
  fallback; `/api/health` reports `stt_local_model`,
  `stt_local_fallback_model` and `stt_local_fallback_active`.
- **Lip-sync:** `lipsync.profile: wav2lip`, enhancer `hdtr-rt`.
- **Default mode (Build 307):** the page starts with **Video mode ON** (like audio
  being on). `lipsync.enabled` is `false`; the lipsync worker is not started by
  `start_all`/`launch_hidden all` and stays off until Video is toggled off.
  `/api/video/mode {enabled:false}` runtime-enables `LIPSYNC_ON` and starts one
  worker; `{enabled:true}` disables it again and stops all. With `avtr1-win.prewarm`
  true, the page calls `/api/video/prewarm` once with its exact viewport; the
  server calls the native bridge `/warm`, which loads the AVTR pipeline ahead
  of the first video job.
- **Queue separation/cancel (Build 308):** LLM streaming, TTS and audio
  stretching run before `VIDEO_LOCK`; only GPU rendering/enhancement is inside
  the lock. A newly accepted `/api/video` marks every older queued/thinking/
  rendering job `cancelled`; workers check the flag after LLM, after TTS and
  before/after the bridge call, so old jobs do not start/finish new work.
  Bridge-side cancellation of an already running CUDA render is not yet
  possible via polling only; the bridge now exposes cooperative `/cancel`
  requests (checked at pipeline/avatar load and each render chunk).
- **Build 309 speed/robustness:** `/api/video/prewarm` now carries the exact
  PNG reference and the bridge loads both pipeline and avatar; resize triggers
  a debounced (600 ms) prewarm, and each new video turn prewarms its exact
  reference while LLM/TTS run. Jobs expose `timings` (`llm_ms`, `tts_ms`,
  `lock_wait_ms`, bridge pipeline/avatar/render ms, `gpu_phase_ms`, `total_ms`).
  Local Whisper prewarm is off by default but starts immediately on the first
  Groq HTTP 429. Vision camera acquisition retries generic and per-camera
  constraints and reports busy/denied/missing camera distinctly.
- **Camera selection (Build 310):** Vision ignores phone/virtual cameras when
  physical PC cameras are listed, tries up to 3 PC cameras with 6 s timeout per
  attempt, and rejects a camera whose actual track label is phone-like
  (`PhoneCameraError`) instead of activating the phone. A hung driver resolves
  to a clear busy/timeout message.
- **Camera selection (Build 312):** also recognizes German labels (`virtuelle
  Kamera`, `S25 Ultra`, Samsung/Galaxy/Pixel brands) and, when a physical PC
  camera exists, **never** tries a virtual camera (phone/NVIDIA Broadcast/OBS)
  as a fallback. Confirmed in real Edge: LifeCam opened in <1 s with four
  devices present (LifeCam, S25 Ultra, NVIDIA Broadcast, OBS).
- **WSL parity + comparison (Build 313):** the WSL bridge runs the same
  `/warm` (pipeline + reference avatar), `/cancel`, timings and prewarm code as
  native. Native `ffmpeg` faststart runs on Windows; WSL runs faststart inside
  Linux using the explicit pixi `ffmpeg 6.1.2` installed under
  `server/avtr-1/.pixi/envs/default/bin` and invoked through
  `server/avtr-1/.tools/bin/ffmpeg` (created by `install_wsl.sh`). This avoids
  a 50–95 s Windows-ffmpeg stall on freshly WSL-written MP4s. `start_all.cmd`
  now picks the bridge from the active `video.engine.profile`; `start_wsl.ps1`
  stops a native bridge before starting WSL. Both `avtr1` and `avtr1-win` have
  `prewarm: true`. Independent 18-Dec-2026 measurement (RTX 3080, 900×740, same
  reference, only one bridge at a time): native prewarm 4.71 s, warm Hallo jobs
  total 8.26/11.44 s (render 6.17/7.65 s, avg 284/286 ms/chunk); WSL cold
  prewarm 78.7 s, warm Hallo jobs total 7.15/7.18 s (render 4.70/4.97 s, avg
  167/159 ms/chunk). Same fixed 5 s WAV/125 frames directly on bridge: WSL
  render 3.93 s + faststart 0.276 s = 4.29 s total, avg 151 ms/chunk; native
  render 7.00 s, avg 273 ms/chunk (server-side faststart excluded there).
  WSL is clearly faster when warm, but its cold prewarm is much slower.
- **Native mixed-precision decoder (Build 314, default):** the native sm86
  artifact mapping now selects `decoder_b5_fp16_pinned.engine`. It was built
  with the new `build_renderer_engines.py --pin-decoder-norms-fp32`: all 16
  InstanceNormalization layers are pinned to FP32 with
  `OBEY_PRECISION_CONSTRAINTS`, all other decoder layers stay FP16. This fixes
  the earlier all-FP16 CUDA error 720 in `__myl_Inor`. Direct probe: 14.3 ms
  vs 35.8 ms FP32 decoder per call, no CUDA error; full native 5-s WAV/125
  frames: 4.12 s render / 158.2 ms per chunk (vs 7.00 s / 273.2 ms FP32) and
  WSL 3.93 s / 151.4 ms. Frame PSNR vs FP32 37.0 dB. The original
  `decoder_b5_fp32.engine` remains next to it as fallback; revert the mapping
  in `artifact_configs/v1.py` to use it.
- **Video-mode GPU ownership:** activating Video mode calls
  `/api/video/mode {enabled:true}` and hard-stops all Nora lipsync workers,
  including ones still loading; Video jobs never restart them. Toggling Video
  off (or reloading in Live mode) calls the endpoint with `enabled:false` and
  starts exactly one worker. `start_lipsync_worker` refuses duplicates.
- **Video:** active engine profile **`avtr1-win`** (`type: avtr1-win`,
  `url: http://127.0.0.1:8799`, `background: plain_white`, `timeout_s: 300`,
  `prewarm: true`). The legacy WSL profile `avtr1` (`type: avtr1`, URL 8798,
  `wsl_distro: Ubuntu`) remains available. SadTalker remains configured as
  `sadtalker` (`size: 512`, `preprocess: full`, `still: true`,
  `expression_scale: 1.0`); enhancer `none`.
- **Video transitions:** `ui.crossfade: true`, `ui.crossfade_duration: 1000` ms
  (fade canvas → video at start and video → canvas at end).
- **Avatar appearance:** `ui.avatar_blur: 0.3`.
- **Progress:** `progress.video: none`, `progress.wav2lip: none` (no
  dots/percent indicator). Supported values: `dots`, `percent`, `none`;
  `progress` is a top-level config block.
- **Android echo guard:** `ui.android_voice_interrupt: true` is active in Live
  mode. While the `<video>` element is playing in Video mode, all platforms
  ignore microphone input (including desktop speaker bleed). Tapping the mic
  stops the video, clears the pre-roll and waits for the first voiced block
  before starting a fresh take (never auto-submits silence; Whisper otherwise
  hallucinates phrases such as "Vielen Dank."); automatic video
  self-interruption is disabled. The
  vision frame is captured on the first spoken block of that tap-started take
  (not tied to `!speechStarted`) so the current image is attached; stale
  `visionFrameAtSpeech` is cleared at video start/end and on discard.
- **Video mic guard recovery (Build 315):** `videoPlaying` is cleared by
  `onended`, `onerror`, pause-after-play and a duration watchdog, so a missed
  ended event or backgrounded mobile browser cannot leave the microphone
  latched off. The mic block handler also self-heals if the video is already
  ended/paused. While a video is actively playing, speech is still ignored by
  design; tap the mic to interrupt, or wait for the video to end.
- **Desktop microphone selection (Build 316):** `openMicStream()` now enumerates
  audio inputs and prefers a physical PC microphone, filtering out phone and
  virtual devices such as **NVIDIA Broadcast**, OBS or virtual cables. This
  matters because the Windows default microphone can be the silent NVIDIA
  Broadcast virtual microphone while Broadcast is stopped (verified: LifeCam
  mic RMS 146 vs Broadcast RMS 0 during silence). If labels are unavailable
  before permission, the default stream's actual track label is inspected and
  replaced with a physical device when needed. Android keeps its existing
  processing-off behavior.
- **Silent STT guard + label (Build 317):** WAV input in `stt_from_bytes` is
  inspected before any provider call; PCM16 files without voice energy
  (RMS < 250 or peak < 900) or shorter than 0.2 s return `""` without calling
  Groq/Whisper, preventing "Vielen Dank." hallucinations. Video replies are now
  always logged/prefixed as `Nora:` (never `Nora (Video):`), regardless of the
  video setting.
- **Stronger no-speech guard (Build 318):** the client now requires at least
  200 ms of voiced blocks above the gate before sending/ending a turn; short
  transients/clicks are discarded locally. The server measures 50-ms-frame
  energy (`_wav_voice_metrics`: duration, raw RMS, peak, voiced_ms), requires
  voiced frames, and JSON transcripts from Groq now drop segments with
  `no_speech_prob >= 0.50` or `avg_logprob < -0.8` (was 0.60/-1.0). Known
  Whisper silence phrases ("Vielen Dank.", "Hohoho.", "Bis zum nächsten Mal.",
  etc.) are dropped when the clip has under 400 ms voiced evidence. Audio
  metrics are exposed as `stats.last_stt_audio`; skipped counts as
  `stt_skipped_silence` / `stt_skipped_hallucination`.
- **Single metrics scan (Build 319):** `stt_from_bytes` computes
  `_wav_voice_metrics(data)` once per request; `_wav_metrics_has_speech`
  checks the precomputed result and `_stt_accept(..., metrics)` reuses it for
  the known-hallucination phrase gate. No thresholds or guard layers were
  removed; only duplicate scans were eliminated.
- **CPU Whisper fallback (Build 320):** local `whisper-server.exe` is started
  with `--no-gpu --threads 12` (`stt.whisper_use_gpu: false`) so a Groq 429
  fallback does not compete with the loaded AVTR pipeline on the 10 GB GPU.
  This addresses the Android symptom where STT appeared deaf while local
  Whisper cold-started/transcribed on the GPU and AVTR render slowed to
  ~715 ms/chunk (73 s job). `whisper_use_gpu: true` restores the old GPU path.
- **Q5 Whisper model (Build 321):** the top-level `stt.whisper_model` now
  selects `large-v3-turbo-q5_0` (`ggml-large-v3-turbo-q5_0.bin`, 574 MB)
  instead of the 1.6 GB full model. Groq
  429 cooldown is 300 s: the first 429 switches to Whisper for five minutes;
  after expiry Groq is tried again, and another 429 starts a fresh 300-s
  Whisper period. The cooldown lives in server memory and resets on a server
  restart.
- **Q5 on CUDA (Build 324):** `stt.whisper_use_gpu` is now `true`, so the
  q5_0 fallback runs on CUDA instead of CPU. Measured with a 2-s sample: q5 CPU
  with 12 threads took 20.9-23.4 s and on the same audio produced wrong output
  including `!!!...`; q5 CUDA returned stable text in 0.17-0.52 s. The real PC
  turn showed the same CPU failure (17.6 s correct "Gut, danke.", then 21.5 s
  exclamation garbage after Groq 429). AVTR + q5 fit in 10 GB VRAM. Set
  `whisper_use_gpu: false` to return to CPU-only; restart required.
- **Reply-cap revert (Build 322):** the Build-321 hard `answer_max_chars: 150` / `max_tokens: 90` AVTR cap was removed again because it was added without explicit approval. AVTR again has only the global `llm.max_tokens: 220` and the 2-sentence / 250-character prompt guidance; no AVTR-specific hard cap is configured.
- **Junction-safe roots (Build 323):** `server/app.py`, `avtr1_bridge/server.py`,
  `lipsync_worker.py` and `sadtalker_worker.py` derive `ROOT` from
  `Path(os.path.abspath(__file__))` instead of `Path(__file__).resolve()`.
  `resolve()` follows the `D:\Apps\nora\server` junction to
  `C:\ProgramData\nora\server` and made the server look for `scripts/config`
  beside the ProgramData store; `abspath()` keeps `D:\Apps\nora` as root while
  all junctions remain unchanged.
- **Piper:** `kerstin-medium` (other profiles exist).
- **TORCH_HOME:** `models\torch` (set in `scripts\nora_paths.py`).
- **FFMPEG:** `ffmpeg.exe` is resolved from `PATH` (CUDA/NVENC build recommended;
  the `libx264` fallback works without CUDA).
- **External URL:** `server.tls.external_domain` supplies the certificate setup
  page links and certificate SAN.
- **LAN IP for certificates:** `server.tls.lan_ip` overrides the auto-detected
  default-route IPv4 address used for new server certificates.
- **APPPATH:** parent directory of the project.

## Runtime environment

- One shared `venv\` (137 packages, CPython 3.12.15) and the runtime
  `python\cpython-3.12.15-windows-x86_64-none`; server, GPU workers and Piper
  use this `venv`. Current core versions: PyTorch `2.5.1+cu121`, TensorRT
  `10.16.1.11` (CUDA 13), ONNX Runtime GPU `1.32.0`, NumPy `2.5.5`.
  The active native AVTR-1 (`avtr1-win`) uses this shared venv; the four
  AVTR-1 helper packages (`roma`, `attrs`, `tenacity`, `onnx-graphsurgeon`)
  are installed and pinned in `scripts\requirements\venv.txt`. A separate
  `venv-avtr1-win` is only a documented fallback. WSL `avtr1` keeps its Pixi
  environment. Full 60.2 s 1280Ã—720 render on the RTX 3080: sm86 95.6 s wall
  (92.1 s test), AMPERE_PLUS 131.3 s; 900Ã—636 warm native bridge render (7.7 s
  audio, 195 frames, pre-mixed FP32 era): 10.6 s (266 ms/chunk). After Build 314's
  mixed-precision decoder, a native 900×740 / 5 s WAV / 125-frame render takes
  4.12 s (158.2 ms/chunk). VRAM peak in WSL reference
  ~5.6 GB.
- Idempotent installer: `scripts\install_env.cmd` / `install_env.ps1`. It
  restores CPython, `venv`, CUDA DLLs, `sitecustomize.py`, the TensorRT builder
  and certificates; `-Force` rebuilds the venv.
- CUDA sources are only the official NVIDIA folders
  `C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.x\bin\x64` and
  `C:\Program Files\NVIDIA\CUDNN\v9.x\bin\13.x\x64`. Missing folders cause an
  error instructing installation of NVIDIA CUDA Toolkit 13.x and cuDNN SDK 9.x
  for CUDA 13.
- `venv\cuda` contains 14 DLLs: 9 cuDNN 9 DLLs (the eight component libraries plus
  `cudnn64_9.dll`) and 5 CUDA 13/NVRTC DLLs. **Not included:** the tenth
  official cuDNN file, `cudnn_engines_tensor_ir64_9.dll`. This optional TensorIR plugin expects
  symbols from a newer `cudnn_graph` DLL; PyTorch 2.5.1 loads its bundled cuDNN
  first, causing the entry-point error `traceback_api_set_last_error`. Do
  not copy it back; if it is ever required, align cuDNN versions across PyTorch
  and ONNX Runtime or use separate DLL directories per process. Do not copy CUDA
  DLLs from `llama.cpp`, `torch/lib` or other local application folders.
- `nora_paths.enable_tensorrt()` adds `tensorrt_libs`, `torch/lib` and
  `venv/cuda` to the DLL search path/PATH; there is no copy fallback from local
  application folders.
- `venv`, `python`, `certs/*.key`, `certs/*.srl`, `certs/ca.crt`,
  `certs/server.crt`, `certs/server.ext`, `web/nora-setup/`,
  `web/nora-setup.zip`, `*.lnk` and `logs/` are local and not in Git.
- `sitecustomize.py` installs numpy/torchvision compatibility aliases and adds
  `venv\cuda` to PATH/DLL search paths. Piper is started with `--cuda`.

## Video, buffering and timing details (Builds 295/296)

- **AVTR video path:** AVTR-1 uses its own answer-length guidance (~1.5 s per
  audio second, up to two short sentences/250 chars); SadTalker keeps its
  longer-render guidance. AVTR-1 bridge output (H.264/AAC, native viewport) is
  only remuxed with faststart when enhancer is `none`; no second scale/encode.
- **Video lifecycle:** after each job WAV/reference/intermediates are removed;
  final MP4 retention keeps the newest 20 or 7 days, whichever keeps more.
  `VIDEO_JOBS` and AVTR bridge `_PROGRESS` entries expire after one hour and are
  capped; active jobs stay. `VIDEO_TASKS` holds a strong task reference until
  completion.
- **Video response timing (Build 311):** the per-job `stop_lipsync_worker()` is
  skipped while `LIPSYNC_ON` is false (normal Video mode; the mode endpoint
  already stopped all workers). This removes a ~3 s `psutil.process_iter` scan
  from every AVTR job; when lip-sync is still armed it remains as a safety net.
- **Live path:** `stt.vad_silence_ms` is 750 (500 split normal speech pauses into
  separate turns and was reverted); a WebSocket microphone recording is
  capped at 60 seconds with a visible error. `/api/health` exposes `latency`
  (median/p95 per timing field over the latest 100 turns).
- **TTS numbers:** normalization now covers German money (`12,50 €` → „zwölf Euro
  fünfzig“), thousands dots, negative values (`minus fünf`), common fractions,
  multipliers (`zweimal`), years (`neunzehnhundertneunundneunzig`), `m²` and
  phone-number groups; existing markdown/date/time/unit behavior remains covered.
- **Secrets:** Nora reads only its own `.env` (`llm.secrets_file: ../.env`);
  it currently contains only `GROQ_API_KEY` and `DEEPSEEK_API_KEY` copied from
  Hermes. No Hermes fallback exists; `.env` stays untracked.
- **Progress key:** `progress.wav2lip` is the only supported spelling in
  config/API/frontend; there is no `wad2lip` alias.
- **Tests:** `tests\test_quickwins_helpers.py` covers prompts, latency summary,
  buffer limit, retention/cleanup and `.env` path; the tests use descriptive names.

## Lip-sync mel-spectrogram cache (Build 298)

- `server\lipsync_worker.py` caches the padded mel spectrogram and total frame
  count per sentence in `MEL_CACHE` (LRU-like bounded dict, max 4 entries),
  keyed by SHA-256 of the complete PCM plus sample rate.
- Every `/sync` call still receives the sentence PCM, but repeated 24-frame
  blocks reuse the cached resampling + mel result; different audio or rate
  cannot collide and the cache expires by eviction, not time.
- Measured on a 1 s 44.1 kHz->16 kHz sample: cold call (including worker/mel
  warmup in that process) ~1567 ms, cached call ~0.04 ms; full live latency and
  end-to-end lip-sync/audio-sync still need a real browser/GPU measurement.

## Models and assets

- **In Git via LFS:** `models\codeformer`, `models\gfpgan`, `models\gpen`,
  `models\hdtr`, `models\restoreformer`, `models\torch`, `models\trt`,
  `models\voices`, `models\wav2lip`, `server\whisper\` (`whisper-server.exe`
  plus 18 DLLs, whisper.cpp 1.9.6 build, Windows x64/CUDA),
  `models\whisper\whisper-large-v3-turbo`,
  `models\whisper\ggml-large-v3-turbo-q5_0.bin`,
  `models\whisper\ggml-silero-v6.2.0.bin`, `models\avtr-1`,
  `server\avtr-1` and `server\avtr-1-win` (source, models, seven active sm86
  engines plus the FP32 fallback decoder, optional eight AMPERE_PLUS engine
  files, Windows plugin DLL).
- **Not in the repository:** `models\sadtalker`,
  generated AVTR runtime caches
  (`server\avtr-1\.cache`, `.pixi`, `.tools`, `.wsl-home`,
  `server\avtr-1-win\.cache`), `venv\`, `python\`, certificates and logs.

- After cloning run `git lfs install` and `git lfs pull`; without an LFS pull
  the model files are only pointers. Do not use a download ZIP for LFS models.
- **Model installer:** `scripts\install_models.cmd` / `.ps1` →
  `install_models.py` + `model_sources.json` (49 file entries, one source
  archive, HDTR checkpoint via Google Drive). It downloads missing files
  atomically as `.part`, never deletes existing models, and builds missing
  TensorRT engines. Options: `--download-only`, `--trt-only`, `--dry-run`.
- **SadTalker checkpoints:** `SadTalker_V0.0.2_256.safetensors` and
  `SadTalker_V0.0.2_512.safetensors` are installed under
  `models\sadtalker\checkpoints`; the active render size is 512.
- **Runtime models not in the repo:** `models\sadtalker` is fetched by
  `install_models.cmd`; the complete
  Whisper bundle (`whisper-large-v3-turbo` main,
  `ggml-large-v3-turbo-q5_0.bin` fallback, Silero VAD) is bundled via Git LFS.
  All other Whisper variants were removed. The Whisper
  server binaries (`server\whisper\`, whisper.cpp 1.9.6, Windows x64/CUDA)
  are in Git LFS. `ffmpeg.exe` must be in `PATH`.

- **GFPGAN weights:** `models\gfpgan\weights` contains
  `alignment_WFLW_4HG.pth`, `detection_Resnet50_Final.pth` and
  `parsing_parsenet.pth`. GFPGANer/facexlib look for relative `gfpgan/weights`;
  `nora_paths.gfpgan_weights_root()` temporarily sets cwd to `models/` during
  initialization and restores it afterwards. `models\sadtalker\src\gfpgan\weights`
  is the SadTalker-standard directory and is populated by the model installer
  (four weights). Nora starts SadTalker with `enhancer=None`.
- **TensorRT:** `models\trt\cache` is in the repository; missing engines are
  rebuilt for every profile in `nora.json` by `install_models.cmd --trt-only`.
- **Assets:** source PNGs live directly in `assets\src\` (no `raw\` folder);
  `scripts\sync_assets.py` generates the JPEGs in `assets\`. Generated
  `assets/avatar_src.jpg` is not versioned. For new images:
  `install_variants.py` → `classify_frames.py` → `align_assets.py` →
  `sync_assets.py` → `make_masks.py`, then restart the worker.
- **Video:** the weights for SadTalker are not in the repository; see the installer.
  LatentSync was completely removed in Build 297 (models, worker, one-shot script,
  config profile, installer sources and licenses). The SadTalker worker and CLI fallback patch RetinaFace
  detection through `scripts\sadtalker_bounds.py`: detection boxes are clamped
  to image bounds, otherwise a dynamic browser reference with negative `y1`
  produces an empty crop and `cv2.error: !ssize.empty()`.
- **AVTR-1 (native active, WSL fallback):** the native Windows port lives in
  `server\avtr-1-win`; models/engines are under its `artifacts/main` and
  `artifacts-ampere-plus/main` (also mirrored for WSL under `models\avtr-1`).
  Source, model bundle, plugin DLL, seven active engines plus the FP32 fallback decoder are part of Nora's
  Git LFS repository. The native bridge uses the shared venv, port 8799 and
  defaults to sm86 (`AVTR1_ENGINE_BUNDLE=sm86`); AMPERE_PLUS remains an
  optional bundle for RTX 40/50. No HuggingFace token or engine rebuild is
  needed for the bundled standard runtime. The standalone public repo
  <https://github.com/rainman74/avtr-1-win> remains the upstream source with
  tag `1.0`; Nora's `server\avtr-1-win` is tracked as ordinary files, not as
  an independent nested git checkout. The legacy WSL runtime uses
  `server\avtr-1` with its Pixi env and `models\avtr-1`.

## License status

- Nora (own files): **PolyForm Noncommercial License 1.0.0** (`LICENSE`,
  `COMMERCIAL-LICENSE.md`); commercial use requires a separate agreement.
- Third-party components: `licenses/README.md` (English) and
  `licenses/upstream/`, `licenses/python/` (license files for the Python
  distributions), `licenses/runtime/`; coverage check:
  `scripts\check_licenses.py`.
- GPEN: academic/non-commercial; notice in
  `licenses/upstream/yangxy-GPEN/LICENSE-GPEN.txt`. HDTR-Net: **All Rights
  Reserved**, no license; the files in the repository must not be redistributed
  without permission. Wav2Lip, CodeFormer and parts of InsightFace are also
  non-commercial. Clarify before publication.
- AVTR-1/pixi upstream license files are under `licenses\upstream\avaturn-live-avtr-1\`
  and `licenses\upstream\pixi\`; the overview is in `licenses/README.md`.

## Open topics

1. **AVTR-1 Windows native (`avtr1-win`):** integrated as Build 293 and mixed-precision decoder default since Build 314: active native profile on port 8799, shared Nora venv, sm86 bundle (plus FP32 decoder fallback), WSL fallback retained, exclusive bridge start. The earlier native warm gap is resolved: 900×740 / 5 s WAV is 158.2 ms/chunk native (mixed) versus 151.4 ms/chunk WSL, compared with 273.2 ms with the FP32 decoder. Open: AMPERE_PLUS mixed decoder was built but only the RTX 3080 was tested; RTX 40/50 hardware validation is still pending. The pre-mixed FP32 1280Ã—720 full render was 92.1 s test / 95.6 s wall (sm86) with 0 CUDA-720 errors; a full-length mixed-precision endurance test is still recommended.
2. **STT:** Groq's daily 429 limit remains a recurring trigger for the local
   fallback. The local fallback is covered by VAD (`stt.vad: true`) and the
   marker-based guard. Build 317–319 added client sustained-voice gating,
   server WAV energy metrics, known silence-phrase filtering and stricter Groq
   segment confidence checks. Open: real-device observation of residual
   hallucinations and the physical-vs-virtual microphone choice.
3. **Android voice interruption:** Live-mode automatic interruption remains
   enabled; real-device sensitivity still needs observation. Video mode is
   guarded by `STATE.videoPlaying` (microphone ignored while the video element
   plays); tapping the mic interrupts and starts a fresh take.
4. **Deferred optimizations:** SadTalker `batch_size` > 2 (the persistent Piper
   worker is already implemented).

## Git and builds

- Remote: `origin` = `https://github.com/rainman74/nora.git`, branch `master`.
- AVTR-1 sources: `server\avtr-1` (WSL) and `server\avtr-1-win` (native) are
  bundled in Nora's repository/LFS; the public standalone repo
  `rainman74/avtr-1-win` remains upstream. Nested `.git` metadata was moved
  out to `D:\Apps\nora-test\git-backups` so Nora tracks the files directly.

- Current build: **Build 324** (`server\app.py`, `web\index.html`), tag
  `build-324`; build changes bump both files.

- The build number lives in `server/app.py` (`BUILD`) and as cache-buster in
  `web/index.html` (`?v=`); bump both together.
- After code/documentation changes: `git tag build-<number>`,
  `git push origin master`, `git push origin build-<number>`.
- `config/nora.json` may contain local, uncommitted changes; check before
  committing.
- Current facts and status are in this file, operation in `README.md`, license
  texts in `licenses/`.
