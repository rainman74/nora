#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
TARGET="$ROOT/server/avtr-1"
export PIXI_HOME="$TARGET/.tools"
export XDG_CACHE_HOME="$TARGET/.cache"
export HF_HOME="$TARGET/.cache/huggingface"
export PATH="$PIXI_HOME/bin:$PATH"
export AVTR1_LOCAL_STORAGE="$ROOT/models/avtr-1"
cd "$TARGET"
OUT="${NORA_TEST_VIDEO_OUT:-$ROOT/videos/avtr1_maria.mp4}"
GPU_LOG="$SCRIPT_DIR/avtr1_gpu.log"
AUDIO="${NORA_TEST_AUDIO:-}"
if [ -z "$AUDIO" ]; then AUDIO="$(find "$ROOT/videos" -maxdepth 1 -name "*.wav" -print -quit 2>/dev/null || true)"; fi
if [ -z "$AUDIO" ]; then AUDIO="$TARGET/example/speaker_1.ogg"; fi
: > "$GPU_LOG"
( while true; do nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | tr -d ' '; sleep 0.5; done ) > "$GPU_LOG" &
MON=$!
cleanup() { kill "$MON" 2>/dev/null || true; }
trap cleanup EXIT
echo "AVTR-1 offline render test start $(date -Iseconds)"
set +e
/usr/bin/time -f 'ELAPSED=%e MAXRSS_KB=%M' "$PIXI_HOME/bin/pixi" run generate_offline --speech "$AUDIO" --avatar maria --bg plain_white --out "$OUT"
RC=$?
set -e
cleanup
trap - EXIT
echo "render_rc=$RC $(date -Iseconds)"
if [ -f "$OUT" ]; then ls -lh "$OUT"; ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate,nb_frames -of default=nw=1 "$OUT" || true; fi
echo "=== GPU memory used samples (MiB) ==="
sort -n "$GPU_LOG" | tail -1 | sed 's/^/peak=/'
exit "$RC"
