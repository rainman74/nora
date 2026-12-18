#!/usr/bin/env bash
# Idempotent AVTR-1 installation inside WSL2/Ubuntu 24.04.x.
# Invoked by scripts\install_avtr1_wsl.ps1 (optionally via 1st_install_all.cmd avtr-1).
set -euo pipefail
NORA_ROOT="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
DRY_RUN=0
if [ "${2:-}" = "--dry-run" ]; then DRY_RUN=1; fi
TARGET="$NORA_ROOT/server/avtr-1"
STORAGE="$NORA_ROOT/models/avtr-1"
export PIXI_HOME="$TARGET/.tools"
export XDG_CACHE_HOME="$TARGET/.cache"
export HF_HOME="$TARGET/.cache/huggingface"
export AVTR1_LOCAL_STORAGE="$STORAGE"
export PATH="$TARGET/.tools/bin:$PATH"

echo "[AVTR-1] Nora root: $NORA_ROOT"
echo "[AVTR-1] Repo:     $TARGET"
echo "[AVTR-1] Models:   $STORAGE"
if [ "$DRY_RUN" = "1" ]; then
  echo "[AVTR-1] DRY RUN - checking prerequisites only"
fi
if ! command -v git >/dev/null 2>&1; then echo "[AVTR-1] git fehlt in WSL"; exit 2; fi
if ! command -v nvidia-smi >/dev/null 2>&1; then echo "[AVTR-1] nvidia-smi fehlt - GPU-Passthrough pruefen"; exit 2; fi
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader

if [ ! -f "$TARGET/src/avtr1_renderer/pipeline.py" ]; then
  echo "[AVTR-1] Bundled source missing: $TARGET/src/avtr1_renderer/pipeline.py" >&2
  echo "[AVTR-1] Run git lfs pull in the Nora checkout so server/avtr-1 is materialized." >&2
  exit 1
fi
echo "[AVTR-1] using repository-bundled source in $TARGET"
mkdir -p "$NORA_ROOT/logs" "$STORAGE" "$TARGET/.tools/bin" "$TARGET/.cache/bridge"

if [ ! -x "$TARGET/.tools/bin/pixi" ]; then
  if [ "$DRY_RUN" = "1" ]; then
    echo "[dry-run] download pixi (linux-x86_64) to $TARGET/.tools/bin/pixi"
    exit 0
  fi
  tmp="$(mktemp -d)"
  curl -fsSL https://github.com/prefix-dev/pixi/releases/latest/download/pixi-x86_64-unknown-linux-musl.tar.gz | tar -xz -C "$tmp"
  cp "$tmp/pixi" "$TARGET/.tools/bin/pixi"
  chmod +x "$TARGET/.tools/bin/pixi"
  rm -rf "$tmp"
fi
PIXI="$TARGET/.tools/bin/pixi"
echo "[AVTR-1] pixi:     $($PIXI --version)"
cd "$TARGET"
if [ "$DRY_RUN" = "1" ]; then
  echo "[dry-run] pixi install in $TARGET"
  echo "[dry-run] validate repository-bundled models in $STORAGE"
  echo "[dry-run] pixi run build-trt-engines (only if engines are missing)"
  exit 0
fi
"$PIXI" install

# The bridge's no-reencode faststart remux must run with a Linux ffmpeg from
# this pixi environment (nora/server/avtr-1), never the Windows ffmpeg via
# /mnt/d PATH. The explicit package above makes this reproducible.
FFMPEG_ENV="$TARGET/.pixi/envs/default/bin/ffmpeg"
if [ ! -x "$FFMPEG_ENV" ]; then
  echo "[AVTR-1] ffmpeg missing in $TARGET/.pixi/envs/default/bin - run pixi install" >&2
  exit 1
fi
FFMPEG_BIN="$TARGET/.tools/bin/ffmpeg"
cat > "$FFMPEG_BIN" <<EOF
#!/usr/bin/env bash
exec "$FFMPEG_ENV" "\$@"
EOF
chmod +x "$FFMPEG_BIN"
echo "[AVTR-1] ffmpeg:  $("$FFMPEG_BIN" -version 2>/dev/null | head -1)"

if [ ! -s "$STORAGE/main/avtr1_normalizer.safetensors" ]; then
  echo "[AVTR-1] Bundled models missing: $STORAGE/main/avtr1_normalizer.safetensors" >&2
  echo "[AVTR-1] Run git lfs pull in the Nora checkout so models/avtr-1 is materialized." >&2
  exit 1
fi
echo "[AVTR-1] using repository-bundled models in $STORAGE - no download or HF token needed"

ROOT_MAIN="$STORAGE/main"
ENGINES=(
  "$ROOT_MAIN/renderer_runtime_artifacts_cc/decoder_b5_fp16.engine"
  "$ROOT_MAIN/renderer_runtime_artifacts_cc/warp_network_b5_fp16.engine"
  "$ROOT_MAIN/renderer_runtime_artifacts_cc/modnet_b5_fp16.engine"
  "$ROOT_MAIN/renderer_runtime_artifacts_cc/stitch_network_b5_fp16.engine"
  "$ROOT_MAIN/speech2motion_runtime_artifacts_cc/avtr1_encode_fp16.engine"
  "$ROOT_MAIN/speech2motion_runtime_artifacts_cc/avtr1_decode_fp16.engine"
  "$ROOT_MAIN/speech2motion_runtime_artifacts_cc/hubert_lbs_fp16.engine"
)
missing=0
for e in "${ENGINES[@]}"; do [ -f "$e" ] || missing=1; done
if [ "$missing" = "1" ]; then
  echo "[AVTR-1] building TensorRT engines (one-time, several minutes)..."
  "$PIXI" run build-trt-engines
else
  echo "[AVTR-1] TensorRT engines already present - skipping build"
fi

echo "[AVTR-1] validating engine files and pipeline load..."
for e in "${ENGINES[@]}"; do
  if [ ! -s "$e" ]; then
    echo "[AVTR-1] engine missing or empty: $e" >&2
    exit 1
  fi
done
if [ ! -s "$ROOT_MAIN/avtr1_normalizer.safetensors" ]; then
  echo "[AVTR-1] normalizer missing: $ROOT_MAIN/avtr1_normalizer.safetensors" >&2
  exit 1
fi
# This loads the actual renderer/AVTR/HuBERT TensorRT engines.  A corrupt or
# incompatible engine fails here instead of much later in a video job.
"$PIXI" run python -c 'from avtr1_renderer.pipeline import Pipeline; Pipeline.from_artifacts(avatar_ids=[], out_size=(720,1280)); print("AVTR1_PIPELINE_LOAD_OK")'
echo "[AVTR-1] installation complete. Start with scripts\\start_wsl.cmd"
