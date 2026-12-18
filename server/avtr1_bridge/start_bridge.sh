#!/usr/bin/env bash
# Start the AVTR-1 bridge inside WSL. Invoked by scripts\start_wsl.ps1.
set -euo pipefail
NORA_ROOT="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
TARGET="$NORA_ROOT/server/avtr-1"
PIXI="$TARGET/.tools/bin/pixi"
BRIDGE="$NORA_ROOT/server/avtr1_bridge/server.py"
LOG="$NORA_ROOT/logs/avtr1_bridge.out"
PIDFILE="$NORA_ROOT/logs/avtr1_bridge.pid"
export PIXI_HOME="$TARGET/.tools"
export XDG_CACHE_HOME="$TARGET/.cache"
export HF_HOME="$TARGET/.cache/huggingface"
export AVTR1_LOCAL_STORAGE="$NORA_ROOT/models/avtr-1"
export PATH="$TARGET/.tools/bin:$PATH"
if [ ! -x "$PIXI" ]; then
  echo "[AVTR-1] pixi missing at $PIXI" >&2
  exit 1
fi
if [ ! -f "$BRIDGE" ]; then
  echo "[AVTR-1] bridge missing at $BRIDGE" >&2
  exit 1
fi
mkdir -p "$NORA_ROOT/logs" "$TARGET/.cache/bridge"
if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
  echo "[AVTR-1] bridge already running (pid $(cat "$PIDFILE"))"
  exit 0
fi
rm -f "$PIDFILE"
cd "$TARGET"
nohup "$PIXI" run python "$BRIDGE" >>"$LOG" 2>&1 &
echo $! > "$PIDFILE"
echo "[AVTR-1] bridge starting (pid $(cat "$PIDFILE"))"
