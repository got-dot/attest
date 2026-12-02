#!/usr/bin/env bash
# attest 一键建环境（Linux / WSL / macOS）。
# Windows 用 PowerShell 跑 bootstrap.ps1，效果一样：建 venv + 装 requirements。
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$here"
PY="${PYTHON:-python3}"
VENV=".venv-linux"

if [ ! -x "$VENV/bin/python" ]; then
  echo "== 建虚拟环境 $VENV =="
  "$PY" -m venv "$VENV" || {
    echo "建 venv 失败：Ubuntu/Debian 先 sudo apt install python3.12-venv" >&2
    exit 1
  }
fi
"$VENV/bin/python" -m pip install -q --upgrade pip

# ---------- 硬件提示（只打印建议，不改任何东西） ----------
echo
echo "== 机器情况 =="
if command -v nproc >/dev/null 2>&1; then CORES=$(nproc); else CORES=2; fi
MEM_GB=$(awk '/MemTotal/ {printf "%d", $2/1024/1024}' /proc/meminfo 2>/dev/null || echo "?")
GPU="无"
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
  GPU="$(nvidia-smi -L | head -n 1)"
elif [ -d /dev/dri ]; then
  GPU="集成显卡（/dev/dri）"
fi
echo "  CPU ${CORES} 核 / 内存 ${MEM_GB} GB / GPU: ${GPU}"
if [ "${CORES}" -ge 8 ] 2>/dev/null; then
  echo "  建议：--ocr-workers auto（默认按负载自适应）；扫描件多时用 --ocr-preset book"
else
  echo "  建议：--ocr-workers 2；扫描件先用 --ocr-preset lecture（150dpi）省时间"
fi
if [ "${GPU}" != "无" ]; then
  echo "  有 GPU 时可装 requirements-gpu.txt 加速 ASR（可选，非必需）"
fi
echo "== 装依赖（首次约几分钟） =="
"$VENV/bin/python" -m pip install -q -r requirements.txt -r requirements-dev.txt
echo
echo "完成。用这个解释器："
echo "  $here/$VENV/bin/python -m src.status"
echo "  $here/$VENV/bin/python -m pytest"
