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
echo "== 装依赖（首次约几分钟） =="
"$VENV/bin/python" -m pip install -q -r requirements.txt -r requirements-dev.txt
echo
echo "完成。用这个解释器："
echo "  $here/$VENV/bin/python -m src.status"
echo "  $here/$VENV/bin/python -m pytest"
