$ErrorActionPreference = "Stop"

$FlutterBin = Join-Path $env:USERPROFILE "flutter\bin"
if (-not (Test-Path (Join-Path $FlutterBin "flutter.bat"))) {
    Write-Host "Flutter not found. Run install_flutter.ps1 first."
    exit 1
}

$env:Path = "$FlutterBin;" + $env:Path
Set-Location $PSScriptRoot

& flutter @args
