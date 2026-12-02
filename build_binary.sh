#!/usr/bin/env bash
# 打一个可双击的单文件程序（Linux/macOS 用本脚本；Windows 用 build_binary.ps1）。
# 产物：dist/attest（单文件）。模型不打包，首次运行自动下载到 .cache/models。
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

PY="${PYTHON:-.venv-linux/bin/python}"
[ -x "$PY" ] || PY=python3

"$PY" - <<'CHK'
import importlib.util, sys
missing = [m for m in ("pypdfium2", "pydantic", "onnxruntime", "rapidocr_onnxruntime", "docx", "pptx", "requests") if not importlib.util.find_spec(m)]
if missing:
    sys.exit("缺少依赖：%s。先跑 pip install -r requirements.txt" % ", ".join(missing))
CHK

"$PY" -m pip install -q pyinstaller

"$PY" -m PyInstaller \
  --onefile \
  --name attest \
  --paths . \
  --additional-hooks-dir packaging/hooks \
  --exclude-module PySide6 \
  --exclude-module shiboken6 \
  --exclude-module PyQt5 \
  --exclude-module PyQt6 \
  --exclude-module matplotlib \
  --collect-submodules scripts \
  --collect-submodules src \
  --collect-all rapidocr_onnxruntime \
  --collect-all pypdfium2 \
  --add-data "config:config" \
  --collect-all pydantic \
  --collect-all pydantic_core \
  --collect-all onnxruntime \
  --collect-all rapidocr_onnxruntime \
  --collect-all docx \
  --collect-all pptx \
  --collect-all shapely \
  $(for f in scripts/*.py; do printf -- '--hidden-import %s ' "scripts.$(basename "$f" .py)"; done) \
  $(for f in src/*.py src/*/*.py; do [ -f "$f" ] || continue; case "$f" in *__init__*) continue;; esac; printf -- '--hidden-import %s ' "$(echo "$f" | sed 's#/#.#g; s#\.py$##')"; done) \
  scripts/cli.py

echo "打包完成：dist/attest"
ls -lh dist/attest 2>/dev/null || true
