# Licenses, Provenance and Coverage

## General

- **Nora** is licensed under the **PolyForm Noncommercial License 1.0.0**
  (`../LICENSE`, including the `Required Notice`). Commercial use requires a
  separate written agreement (`../COMMERCIAL-LICENSE.md`).
- Third-party components and model weights remain under their own licenses or
  terms. They are not covered by the Nora license; the applicable texts and
  attribution notes are listed below.
- References starting with `upstream/`, `python/` and `runtime/` are relative
  to this directory.

## Model Weights in `models/` (Git LFS)

| Path | License / status | Stored text |
|---|---|---|
| `models/codeformer/**` | **S-Lab License 1.0** — non-commercial use only; commercial use requires S-Lab's permission | `upstream/sczhou-CodeFormer/LICENSE` |
| `models/gfpgan/**` | GFPGAN: **Apache 2.0** (including third-party components); `weights/**`: facexlib **MIT** | `upstream/TencentARC-GFPGAN/LICENSE`, `upstream/xinntao-facexlib/LICENSE` |
| `models/gpen/**` | **GPEN: academic and non-commercial use only** (Alibaba, 2021). The condition from the archived README is recorded as a license notice. The current upstream has no standalone LICENSE file. | `upstream/yangxy-GPEN/LICENSE-GPEN.txt`, `upstream/qianxdong-GPEN/README-license-evidence.md` |
| `models/hdtr/**` | **No license found — All Rights Reserved.** The upstream repository and checkpoint source contain no license file or express license text. Redistribution requires clarification from the rights holder. | `upstream/yylgoodlucky-HDTR-Net/ALL-RIGHTS-RESERVED.md` |
| `models/restoreformer/**` | **Apache 2.0** | `upstream/wzhouxiff-RestoreFormer/LICENSE` |
| `models/torch/**` | face_alignment: **BSD 3-Clause**; FAN/SFD weights downloaded through face_alignment | `upstream/1adrianb-face-alignment/LICENSE` |
| `models/trt/**` | **NVIDIA TensorRT Software License Agreement** (proprietary) for engine generation; the licenses of the underlying models (GPEN, GFPGAN, CodeFormer, RestoreFormer, HDTR, Wav2Lip) also apply. | `python/tensorrt_cu13_libs/LICENSE.txt`; model licenses above |
| `models/voices/**` | Piper voices repository: **MIT**; individual voice cards state dataset licenses (including CC0, CC-BY 4.0, or a link to the dataset terms). The model cards are stored here. | `upstream/rhasspy-piper-voices/README.md` and `upstream/rhasspy-piper-voices/de_DE-*-MODEL_CARD` |
| `models/wav2lip/**` | **Wav2Lip: research, academic and personal non-commercial use only**; the 96-px weights originate from Rudrabha/Wav2Lip. Wav2Lip256/Metahuman-Stream code: **Apache 2.0**; the 256-model mirror is marked as “other”. | `upstream/Rudrabha-Wav2Lip/README.md`, `upstream/lipku-metahuman-stream/LICENSE`, `upstream/vnalex-wav2lip-256-onnx/README.md` |

### Bundled Whisper Server (`server/whisper/`, Git LFS)

| Path | License / status | Stored text |
|---|---|---|
| `server/whisper/whisper-server.exe`, `whisper.dll`, `ggml*.dll` | **whisper.cpp / ggml MIT** | `upstream/ggml-org-whisper.cpp/LICENSE` |
| `server/whisper/cublas64_12.dll`, `cublasLt64_12.dll`, `cudart64_12.dll`, `nvrtc64_120_0.dll`, `nvrtc-builtins64_124.dll` | **NVIDIA CUDA Toolkit 12.4 EULA** (including Attachment A redistributables and Attachment B third-party notices) | `upstream/NVIDIA-CUDA-12.4/EULA.txt`, `upstream/NVIDIA-CUDA-12.4/README.txt` |

### Not Included in the Repository, Installed or Fetched Separately

| Component | License | Stored text |
|---|---|---|
| FFmpeg (`ffmpeg.exe` in `PATH`) | External prerequisite, not bundled or installed by Nora. The applicable license depends on the selected FFmpeg build (LGPL/GPL and optional components; check `ffmpeg -version`). To obtain the tested FFmpeg 9.1 full build, download from [gyan.dev](https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-full_build.7z). | No bundled license text; verify the installed build. |
| Piper 1.9.2 (`piper-tts==1.9.2`, piper1-gpl) | **GPL-3.0-or-later**; installed in `venv` by `install_env` | `python/piper-tts/licenses/COPYING`, `upstream/OHF-Voice-piper1-gpl/COPYING` |
| SadTalker | **Apache 2.0** (Tencent; observe third-party components); HF model card vinthony additionally MIT | `upstream/OpenTalker-SadTalker/LICENSE`, `upstream/vinthony-SadTalker/README.md` |
| LatentSync 1.5 | Code **Apache 2.0**; model card **OpenRAIL++** | `upstream/bytedance-LatentSync/LICENSE`, `upstream/ByteDance-LatentSync-1.5/CreativeML-OpenRAIL++-M.txt`, `upstream/ByteDance-LatentSync-1.5/README.md` |
| Whisper models (installed separately) | OpenAI Whisper **MIT** (ggml conversion; whisper.cpp runtime is in the repository) | `upstream/openai-whisper/LICENSE` |
| Silero VAD | **MIT** | `upstream/snakers4-silero-vad/LICENSE` |
| InsightFace / Buffalo-L | Code **MIT**; model weights are limited to non-commercial research unless a commercial license is obtained (see upstream README) | `upstream/deepinsight-insightface/README.md` |
| sd-vae-ft-mse | **MIT** | `upstream/stabilityai-sd-vae-ft-mse/README.md` |

## Code Components and Python Dependencies

- `server/wav2lip_src/**`: Wav2Lip source code (Rudrabha/Wav2Lip, non-commercial terms; see above).
- `server/wav2lip256.py`: Wav2Lip v2 architecture from `lipku/metahuman-stream` (**Apache 2.0**).
- `server/whisper/**`: compiled whisper.cpp/ggml binaries (**MIT**) and NVIDIA CUDA 12.4 redistributables (**NVIDIA CUDA Toolkit EULA**, see above).
- Some ONNX files were obtained through the Hugging Face mirror `hacksider/deep-live-cam`; that repository's license is **AGPL-3.0** (`upstream/hacksider-Deep-Live-Cam/LICENSE`). The original model and weight licenses remain applicable in addition.
- `server/hdtr_model.py`: HDTR-Net architecture from `yylgoodlucky/HDTR-Net`; **no license found** (same open issue as `models/hdtr/**`).
- Python package license files are stored under `python/<distribution>/`; each directory also contains `LICENSE-INFO.txt` with version, license metadata and source information. Where a distribution ships no license-like file, the upstream license text is stored under `upstream/`.
- Notable dependencies include `piper-tts` **GPL-3.0-or-later** (`python/piper-tts/licenses/COPYING` and `upstream/OHF-Voice-piper1-gpl/COPYING`), PyTorch/TorchVision **BSD 3-Clause**, ONNX Runtime **MIT**, OpenCV **Apache 2.0**, TensorRT **proprietary** (NVIDIA SLA), FastAPI **MIT**, and Playwright **Apache 2.0**.
- CPython: `runtime/LICENSE.txt`.

## Optional AVTR-1 WSL Video Profile

- **AVTR-1** (`server/avtr-1` and `models/avtr-1`, installed locally outside the
  Nora Git repository): repository scripts/tooling and weights use the
  **AVTR-1 Community License** (commercial use restricted by the upstream
  thresholds); the renderer is **PolyForm Noncommercial License 1.0.0** and the
  streamer is also PolyForm Noncommercial. See
  `upstream/avaturn-live-avtr-1/LICENSE.md`, `LICENSE-MODEL.md`,
  `LICENSE-RENDERER.md`, `LICENSE-STREAMER.md`, `PATENTS.md` and
  `THIRD-PARTY-NOTICES.md`.
- **InsightFace/SCRFD** detector and landmark models used by AVTR-1 are
  non-commercial research models; see `upstream/deepinsight-insightface/README.md`.
- **pixi** (Linux package/environment manager used only for the WSL AVTR-1
  installation) is **BSD 3-Clause**; its license is stored in
  `upstream/pixi/LICENSE`. Runtime license exceptions shipped with the pixi
  environment are mirrored in `upstream/pixi/env-share-licenses/`.
- The local WSL/AVTR-1 directories (`server/avtr-1`, `models/avtr-1`) and its
  Linux environments/caches are deliberately excluded from Nora's Git
  repository by `.gitignore`; these license notices and files are the tracked
  reference copies.
