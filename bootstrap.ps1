# attest 一键建环境（Windows）。
# Linux/WSL 用 bootstrap.sh，效果一样：建 venv + 装 requirements。
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$venv = ".venv"

if (-not (Test-Path "$venv\Scripts\python.exe")) {
  Write-Host "== 建虚拟环境 $venv =="
  $py = (Get-Command python -ErrorAction SilentlyContinue)
  if (-not $py) { $py = (Get-Command py -ErrorAction SilentlyContinue) }
  if (-not $py) { throw "没找到 python，先装 Python 3.12" }
  & $py.Source -m venv $venv
}

$py = Join-Path $PSScriptRoot "$venv\Scripts\python.exe"
& $py -m pip install -q --upgrade pip
Write-Host "== 装依赖（首次约几分钟） =="
& $py -m pip install -q -r requirements.txt -r requirements-dev.txt
Write-Host ""
Write-Host "完成。用这个解释器："
Write-Host "  $py -m src.status"
Write-Host "  $py -m pytest"

Write-Host ""
Write-Host "== 机器情况 =="
$cores = [Environment]::ProcessorCount
$mem = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
$gpu = (Get-CimInstance Win32_VideoController | Select-Object -First 1 -ExpandProperty Name)
Write-Host "  CPU $cores 核 / 内存 $mem GB / GPU: $gpu"
if ($cores -ge 8) { Write-Host "  建议：--ocr-workers auto；扫描件多时用 --ocr-preset book" }
else { Write-Host "  建议：--ocr-workers 2；扫描件先用 --ocr-preset lecture（150dpi）省时间" }
