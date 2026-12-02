# 打一个可双击的单文件程序（Windows）。
# 用法：powershell -ExecutionPolicy Bypass -File build_binary.ps1
# 产物：dist\attest.exe（单文件）。模型不打包，首次运行自动下载。
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

# 1) 依赖预检：缺库直接报错，别打出"能启动但缺功能"的 exe
& $py -c "import importlib.util,sys; m=[x for x in ('pypdfium2','pydantic','onnxruntime','rapidocr_onnxruntime','docx','pptx','requests') if not importlib.util.find_spec(x)]; sys.exit('缺少依赖: '+', '.join(m)+'。先跑 pip install -r requirements.txt') if m else None"
if ($LASTEXITCODE -ne 0) { exit 1 }

& $py -m pip install -q pyinstaller

# 2) 参数：子模块清单交给 Python 生成（避免 PowerShell 处理路径的坑）
$pyArgs = @(
  "-m", "PyInstaller",
  "--onefile",
  "--name", "attest",
  "--paths", ".",
  "--additional-hooks-dir", "packaging/hooks",
  "--exclude-module", "PySide6",
  "--exclude-module", "shiboken6",
  "--exclude-module", "PyQt5",
  "--exclude-module", "PyQt6",
  "--exclude-module", "matplotlib",
  "--collect-submodules", "scripts",
  "--collect-submodules", "src",
  "--add-data", "config;config",
  "--collect-all", "rapidocr_onnxruntime",
  "--collect-all", "pypdfium2",
  "--collect-all", "pydantic",
  "--collect-all", "pydantic_core",
  "--collect-all", "onnxruntime",
  "--collect-all", "docx",
  "--collect-all", "pptx",
  "--collect-all", "shapely",
  "--exclude-module", "tests",
  "--exclude-module", "pytest",
  "--noconfirm"
)

$listFile = Join-Path $PSScriptRoot ".hidden_mods.txt"
& $py -c "import pathlib,sys; files=[p for p in pathlib.Path('.').rglob('*.py') if p.parts[0] in ('src','scripts') and p.name != '__init__.py']; sys.stdout.write(chr(10).join(str(p.with_suffix('')) .replace('/', '.').replace(chr(92), '.') for p in files))" | Set-Content -Encoding Ascii $listFile
Get-Content $listFile | Where-Object { $_ } | ForEach-Object { $pyArgs += @("--hidden-import", $_) }
Remove-Item $listFile -ErrorAction SilentlyContinue
$pyArgs += "scripts\cli.py"

# 3) 打包
& $py @pyArgs
if ($LASTEXITCODE -ne 0) { Write-Error "打包失败"; exit $LASTEXITCODE }

Write-Host "打包完成：dist\attest.exe"
Get-Item dist\attest.exe -ErrorAction SilentlyContinue | Select-Object Length
