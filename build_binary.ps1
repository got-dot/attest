# 打一个可双击的单文件程序（Windows）。
# 用法：powershell -ExecutionPolicy Bypass -File build_binary.ps1
# 产物：dist\attest.exe（单文件）。模型不打包，首次运行自动下载。
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

& $py -c "import importlib.util,sys; m=[x for x in ('pypdfium2','pydantic','onnxruntime','rapidocr_onnxruntime','docx','pptx','requests') if not importlib.util.find_spec(x)]; sys.exit('缺少依赖: '+', '.join(m)+'。先跑 pip install -r requirements.txt') if m else None"
if ($LASTEXITCODE -ne 0) { exit 1 }

& $py -m pip install -q pyinstaller

& $py -m PyInstaller `
  --onefile `
  --name attest `
  --paths . `
  --additional-hooks-dir "packaging/hooks" `
  --collect-all rapidocr_onnxruntime `
  --collect-all pypdfium2 `
  --add-data "config;config" `
  --collect-all pydantic `
  --collect-all pydantic_core `
  --collect-all onnxruntime `
  --collect-all rapidocr_onnxruntime `
  --collect-all docx `
  --collect-all pptx `
  --collect-all shapely `
  --hidden-import scripts.cli `
  --hidden-import scripts.doc_extract `
  --hidden-import scripts.ocr_engine `
  --hidden-import scripts.ask `
  --hidden-import scripts.review `
  --hidden-import scripts.panel `
  --exclude-module tests `
  --exclude-module pytest `
  --noconfirm `
  scripts\cli.py

Write-Host "打包完成：dist\attest.exe"
Get-Item dist\attest.exe -ErrorAction SilentlyContinue | Select-Object Length
