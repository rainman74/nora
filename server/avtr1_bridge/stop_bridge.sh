#!/usr/bin/env bash
# Stop the AVTR-1 bridge inside WSL. Invoked by scripts\stop_wsl.ps1.
set -euo pipefail
NORA_ROOT="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
BRIDGE="$NORA_ROOT/server/avtr1_bridge/server.py"
PIDFILE="$NORA_ROOT/logs/avtr1_bridge.pid"
stopped=0
if [ -f "$PIDFILE" ]; then
  pid="$(cat "$PIDFILE" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    stopped=1
  fi
fi
# pixi may spawn the Python process as a child; stop the actual bridge too.
if pgrep -f "$BRIDGE" >/dev/null 2>&1; then
  pkill -TERM -f "$BRIDGE" 2>/dev/null || true
  stopped=1
fi
for _ in $(seq 1 15); do
  if ! pgrep -f "$BRIDGE" >/dev/null 2>&1; then break; fi
  sleep 0.2
done
if pgrep -f "$BRIDGE" >/dev/null 2>&1; then
  pkill -KILL -f "$BRIDGE" 2>/dev/null || true
fi
rm -f "$PIDFILE"
if [ "$stopped" = "1" ]; then
  echo "[AVTR-1] bridge stopped"
else
  echo "[AVTR-1] bridge was not running"
fi
