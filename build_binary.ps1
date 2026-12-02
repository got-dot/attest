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

# 2) 参数：全部子模块自动收集，新增脚本不会漏
$pyArgs = @(
  "-m", "PyInstaller",
  "--onefile",
  "--name", "attest",
  "--paths", ".",
  "--additional-hooks-dir", "packaging/hooks",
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

Get-ChildItem scripts\*.py | ForEach-Object {
  $pyArgs += @("--hidden-import", "scripts.$($_.BaseName)")
}
Get-ChildItem src -Recurse -Filter *.py | Where-Object { $_.Name -ne "__init__.py" } | ForEach-Object {
  $rel = (Resolve-Path -Relative $_.FullName) -replace "^\.\\", "" -replace "\\", "." -replace "\.py$", ""
  if ($rel) { $pyArgs += @("--hidden-import", $rel) }
}
$pyArgs += "scripts\cli.py"

# 3) 打包
& $py @pyArgs
if ($LASTEXITCODE -ne 0) { Write-Error "打包失败"; exit $LASTEXITCODE }

Write-Host "打包完成：dist\attest.exe"
Get-Item dist\attest.exe -ErrorAction SilentlyContinue | Select-Object Length
