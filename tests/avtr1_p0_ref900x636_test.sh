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
GPU_LOG="$SCRIPT_DIR/avtr1_p0_ref900_gpu.log"
: > "$GPU_LOG"
( while true; do nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | tr -d ' '; sleep 0.5; done ) > "$GPU_LOG" &
MON=$!
cleanup() { kill "$MON" 2>/dev/null || true; }
trap cleanup EXIT
set +e
/usr/bin/time -f 'ELAPSED=%e MAXRSS_KB=%M' "$PIXI_HOME/bin/pixi" run python "$SCRIPT_DIR/avtr1_p0_ref900x636_test.py"
RC=$?
set -e
cleanup
trap - EXIT
echo "ref900_test_rc=$RC"
echo "=== GPU memory peak (MiB) ==="
sort -n "$GPU_LOG" | tail -1 | sed 's/^/peak=/'
ls -lh "$ROOT/videos/avtr1_p0_ref900_direct.mp4" 2>/dev/null || true
exit "$RC"
