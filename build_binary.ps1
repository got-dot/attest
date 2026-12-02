# 打一个可双击的单文件程序（Windows）。
# 用法：powershell -ExecutionPolicy Bypass -File build_binary.ps1
# 产物：dist\et.exe（单文件）。模型不打包，首次运行自动下载。
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

$py = ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

& $py -m pip install -q pyinstaller

& $py -m PyInstaller `
  --onefile `
  --name et `
  --paths . `
  --collect-all rapidocr_onnxruntime `
  --collect-all pypdfium2 `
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

Write-Host "打包完成：dist\et.exe"
Get-Item dist\et.exe -ErrorAction SilentlyContinue | Select-Object Length
