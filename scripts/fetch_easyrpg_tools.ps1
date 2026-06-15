$ErrorActionPreference = 'Stop'

$root = Resolve-Path (Join-Path $PSScriptRoot '..')
$outDir = Join-Path $root 'tools\easyrpg'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$downloads = @{
  'lcf2xml.exe' = 'https://ci.easyrpg.org/job/liblcf-win32/lastSuccessfulBuild/artifact/build/bin/lcf2xml.exe'
  'lcfstrings.exe' = 'https://ci.easyrpg.org/job/liblcf-win32/lastSuccessfulBuild/artifact/build/bin/lcfstrings.exe'
}

foreach ($entry in $downloads.GetEnumerator()) {
  $target = Join-Path $outDir $entry.Key
  Write-Host "Downloading $($entry.Key)"
  Invoke-WebRequest -Uri $entry.Value -OutFile $target
  Get-Item -LiteralPath $target | Select-Object Name,Length,LastWriteTime
}
