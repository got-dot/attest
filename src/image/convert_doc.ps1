param(
  [Parameter(Mandatory=$true)][string]$In,
  [Parameter(Mandatory=$true)][string]$Out
)
$ErrorActionPreference = "Stop"
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
$word.AutomationSecurity = 3
try {
  $doc = $word.Documents.Open($In)
  $doc.SaveAs2($Out, 16)  # wdFormatXMLDocument
  $doc.Close(0)
} finally {
  try { $word.Quit() } catch {}
}
