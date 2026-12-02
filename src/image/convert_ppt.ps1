param(
  [Parameter(Mandatory=$true)][string]$In,
  [Parameter(Mandatory=$true)][string]$OutDir
)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $OutDir | Out-Null
$ppt = New-Object -ComObject PowerPoint.Application
$ppt.Visible = $true
$ppt.DisplayAlerts = 0
try { $ppt.AutomationSecurity = 3 } catch {}
$pres = $null
try {
  $pres = $ppt.Presentations.Open($In, $true, $false, $true)
  $count = $pres.Slides.Count
  for ($i = 1; $i -le $count; $i++) {
    $path = Join-Path $OutDir ("slide_{0:D3}.png" -f $i)
    $pres.Slides.Item($i).Export($path, "PNG", 1600, 900)
  }
  $lines = @()
  for ($i = 1; $i -le $count; $i++) {
    $lines += "## Slide $i"
    foreach ($shape in $pres.Slides.Item($i).Shapes) {
      try {
        if ($shape.HasTextFrame -and $shape.TextFrame.HasText) {
          $lines += $shape.TextFrame.TextRange.Text
        }
      } catch {}
    }
  }
  $lines -join "`n" | Set-Content -Path (Join-Path $OutDir "slides.txt") -Encoding UTF8
  Write-Output "SLIDES=$count"
} finally {
  if ($pres) { try { $pres.Close() } catch {} }
  try { $ppt.Quit() } catch {}
}
