param(
  [Parameter(Mandatory = $true)]
  [string]$Installer,

  [string]$OutDir = "work_innoextract"
)

$ErrorActionPreference = 'Stop'

$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$outPath = Join-Path $root $OutDir

$innoextract = Get-Command innoextract.exe -ErrorAction SilentlyContinue
if (-not $innoextract) {
  $candidate = Get-ChildItem -Path "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter innoextract.exe -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if ($candidate) {
    $innoextractPath = $candidate.FullName
  } else {
    throw "innoextract.exe not found. Install it first, for example: winget install innoextract"
  }
} else {
  $innoextractPath = $innoextract.Source
}

if (Test-Path -LiteralPath $outPath) {
  Remove-Item -LiteralPath $outPath -Recurse -Force
}
New-Item -ItemType Directory -Path $outPath | Out-Null

& $innoextractPath --extract --output-dir $outPath $Installer
if ($LASTEXITCODE -ne 0) {
  exit $LASTEXITCODE
}

Write-Host "Extracted to: $outPath"
Write-Host "Use the extracted ApplicationPath directory as --source for tools/build_simplified_payload.py."
