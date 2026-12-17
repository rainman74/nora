# CLAUDE.md — Nora

Nora is a highly optimized local voice avatar for Windows, designed exclusively
for NVIDIA graphics cards with at least 8 GB of VRAM. This file is the
consolidated technical fact sheet and current status. See `README.md` for
operation and configuration, and `licenses/README.md` for licensing.

## Architecture and data flow

- **Live:** browser microphone → WebSocket (Opus/WebM) → STT → DeepSeek streaming
  → Piper TTS → WebAudio → Wav2Lip mouth frames from the GPU worker.
- **Video mode:** the answer is rendered through `POST /api/video`; SadTalker or
  LatentSync renders the video, followed by the configured enhancer/encoder.
  Video jobs and intermediates are under `videos/` (outside the cleaned logs).
- **Vision:** the eye is a toggle. While enabled, a fresh webcam image is sent to
  the LLM as a data URL on every turn.
- **STT:** Groq first; on errors (notably HTTP 429) the local
  `whisper-server.exe` on port 8796 is used automatically as fallback.

## Services and operation

| Service | Address / process |
|---|---|
| Main server HTTP/HTTPS + WebSocket | `http://127.0.0.1:8765`, `https://<LAN-IP>:8443`; `server\app.py` |
| Lip-sync worker | `127.0.0.1:8790`; `server\lipsync_worker.py` |
| SadTalker | `127.0.0.1:8792`; `server\sadtalker_worker.py` |
| LatentSync | `127.0.0.1:8794`; `server\latentsync_worker.py` |
| Local Whisper server | `127.0.0.1:8796`; `server\whisper\whisper-server.exe` |

- Start: `scripts\start_all.cmd`; stop: `scripts\stop_all.cmd` (or `.ps1`).
- `start_all.cmd` clears `logs\` on every start, except for `logs\boxes.json`.
  Logs: `logs\*.out`, `logs\*.err`, `logs\whisper-server.log`. Rendered videos
  are kept separately in `videos\`.
- SadTalker and LatentSync start on `prewarm: true` or on demand for a video job.
  The lip-sync worker stays warm; closing the browser does not stop it.
- Main server, workers and video workers use `venv\Scripts\python.exe` or
  `pythonw.exe`; child processes are launched through `scripts\launch_hidden.py`
  without visible console windows.
- First installation: `scripts\1st_install_all.cmd` runs Git LFS, `install_env`,
  `install_models`, `trust_ca` and `open_firewall` in order. `--dry-run` only
  prints the steps and performs read-only checks.
- Reload the browser with `?v=<build>` after changes.

## Active configuration (`config\nora.json`)

- **LLM:** DeepSeek, model `deepseek-flash`, secrets file
  `llm.secrets_file` (the local `.env` with API keys).
- **Avatar name:** `ui.avatar_name: Nora` (window title, header, log labels and setup page).
- **STT:** `stt.profile: groq`, `stt.fallback_profile: whisper`,
  `stt.prewarm: true`, `stt.vad: true`, `stt.guard: true`; local model
  `ggml-large-v3-turbo-q5_0`; VAD model `ggml-silero-v6.2.0.bin`.
- **Lip-sync:** `lipsync.profile: wav2lip`, enhancer `hdtr-rt`.
- **Video:** engine `sadtalker` (`size: 512`, `preprocess: full`, `still: true`,
  `expression_scale: 1.0`), enhancer `none`.
- **Video transitions:** `ui.crossfade: true`, `ui.crossfade_duration: 750` ms
  (fade canvas → video at start and video → canvas at end).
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

- One shared `venv\` (133 packages, CPython 3.12.15) and the runtime
  `python\cpython-3.12.15-windows-x86_64-none`; server, GPU workers and Piper
  use this `venv`.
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

## Models and assets

- **In Git via LFS:** `models\codeformer`, `models\gfpgan`, `models\gpen`,
  `models\hdtr`, `models\restoreformer`, `models\torch`, `models\trt`,
  `models\voices`, `models\wav2lip` (53 files, about 5.26 GB), and
  `server\whisper\` (`whisper-server.exe` plus 18 DLLs, about 1.32 GB;
  `.gitattributes`; 72 files total, about 6.58 GB).
- **Not in the repository:** `models\latentsync`, `models\sadtalker`,
  `models\whisper`, `venv\`, `python\`, certificates (see below), and `logs\`.
- After cloning run `git lfs install` and `git lfs pull`; without an LFS pull
  the model files are only pointers. Do not use a download ZIP for LFS models.
- **Model installer:** `scripts\install_models.cmd` / `.ps1` →
  `install_models.py` + `model_sources.json` (73 file entries, two source
  archives, HDTR checkpoint via Google Drive). It downloads missing files
  atomically as `.part`, never deletes existing models, and builds missing
  TensorRT engines. Options: `--download-only`, `--trt-only`, `--dry-run`.
- **SadTalker checkpoints:** `SadTalker_V0.0.2_256.safetensors` and
  `SadTalker_V0.0.2_512.safetensors` are installed under
  `models\sadtalker\checkpoints`; the active render size is 512.
- **Runtime models not in the repo:** `models\whisper` (17 ggml models plus
  Silero VAD), `models\sadtalker` and `models\latentsync` are fetched by
  `install_models.cmd`. The Whisper server binaries (`server\whisper\`,
  whisper.cpp 1.9.6, Windows x64/CUDA) are in Git LFS. `ffmpeg.exe` must also
  be in `PATH`.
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
- **Video:** the weights for SadTalker and LatentSync are not in the repository;
  see the installer. The SadTalker worker and CLI fallback patch RetinaFace
  detection through `scripts\sadtalker_bounds.py`: detection boxes are clamped
  to image bounds, otherwise a dynamic browser reference with negative `y1`
  produces an empty crop and `cv2.error: !ssize.empty()`.

## License status

- Nora (own files): **PolyForm Noncommercial License 1.0.0** (`LICENSE`,
  `COMMERCIAL-LICENSE.md`); commercial use requires a separate agreement.
- Third-party components: `licenses/README.md` (English) and
  `licenses/upstream/`, `licenses/python/` (license files for all 133 Python
  distributions), `licenses/runtime/`; coverage check:
  `scripts\check_licenses.py`.
- GPEN: academic/non-commercial; notice in
  `licenses/upstream/yangxy-GPEN/LICENSE-GPEN.txt`. HDTR-Net: **All Rights
  Reserved**, no license; the files in the repository must not be redistributed
  without permission. Wav2Lip, CodeFormer and parts of InsightFace are also
  non-commercial. Clarify before publication.

## Open topics

1. **Interrupted answer text in the history (not implemented):** on
   interruption, show the text roughly up to the point of speech output. In
   `web/app.js`, store `msg.text`, `startAt` and `endsAt` in `STATE.segments` on
   `segment` events. In `interruptSpeech()`, before resetting `STATE.turn` /
   `STATE.replyText`, compare with `ctx.currentTime`: log complete segments
   (`endsAt <= now`) and a proportional prefix of the active segment
   (`(now-startAt)/(endsAt-startAt)`); label the entry as interrupted, roughly up
   to here (for example `Nora (interrupted, roughly up to here): …`). If no segment
   has started yet, log `STATE.replyText` with a not-yet-spoken marker (for
   example `Nora (interrupted, not yet spoken): …`).
   Test on desktop and phone. Piper provides no word timestamps, so this is not
   word-accurate; video mode is unaffected.
2. **STT:** Groq's daily 429 limit remains a recurring trigger for the local
   fallback. The local fallback is covered by VAD (`stt.vad: true`) and the
   marker-based guard. Open: a no-speech check for Groq (e.g. `verbose_json` /
   `no_speech_prob`); VAD does not affect the Groq path, and the guard does not
   catch unmarked hallucinations.
3. **Android voice interruption:** test sensitivity on a real device; PC logic
   stays unchanged. Adjust thresholds if needed; possible unimplemented mobile
   paths: separate echo-suppressed capture, visible stop button. Tapping the
   microphone already works reliably.
4. **Deferred optimizations:** persistent Piper process/server; SadTalker
   `batch_size` > 2.

## Git and builds

- Remote: `origin` = `https://github.com/rainman74/nora.git`, branch `master`.
- The build number lives in `server/app.py` (`BUILD`) and as cache-buster in
  `web/index.html` (`?v=`); bump both together.
- After code/documentation changes: `git tag build-<number>`,
  `git push origin master`, `git push origin build-<number>`.
- `config/nora.json` may contain local, uncommitted changes; check before
  committing.
- Current facts and status are in this file, operation in `README.md`, license
  texts in `licenses/`.
