#!/usr/bin/env bash
set -u
ROOT="${NORA_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
echo '=== uname ==='
uname -a
echo '=== wsl ==='
cat /proc/version
echo '=== gpu ==='
(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader || true)
echo '=== tools ==='
command -v python3 || true
python3 --version 2>/dev/null || true
command -v pixi || true
command -v git || true
command -v nvcc || true
nvcc --version 2>/dev/null | tail -2 || true
echo '=== torch ==='
python3 -c 'import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "")' 2>&1 | tail -2 || true
echo '=== disk ==='
df -h / "$ROOT" | tail -3
echo '=== repo dirs ==='
ls -ld "$ROOT" "$ROOT/server/avtr-1" "$ROOT/models/avtr-1" 2>/dev/null || true
