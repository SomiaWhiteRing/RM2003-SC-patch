param(
  [Parameter(Mandatory = $true)]
  [string]$Source,

  [string]$OutDir = "build_sc_payload",
  [string]$Report = "build_sc_payload_report.json"
)

$ErrorActionPreference = 'Stop'

$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$sourcePath = Resolve-Path $Source
$outPath = Join-Path $root $OutDir
$reportPath = Join-Path $root $Report

python (Join-Path $root 'tools\build_simplified_payload.py') `
  --source $sourcePath `
  --out $outPath `
  --report $reportPath

$iscc = Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'
if (-not (Test-Path -LiteralPath $iscc)) {
  throw "ISCC.exe not found at $iscc. Install Inno Setup 6 or edit this script."
}

& $iscc (Join-Path $root 'installer\rpg2003_sc_patch.iss')

Write-Host "Payload: $outPath"
Write-Host "Report:  $reportPath"
Write-Host "Dist:    $(Join-Path $root 'dist')"
