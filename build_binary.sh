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
  --hidden-import scripts.cli \
  --hidden-import scripts.doc_extract \
  --hidden-import scripts.ocr_engine \
  --hidden-import scripts.ask \
  --hidden-import scripts.review \
  --hidden-import scripts.panel \
  --exclude-module tests \
  --exclude-module pytest \
  --noconfirm \
  scripts/cli.py

echo "打包完成：dist/attest"
ls -lh dist/attest 2>/dev/null || true
