$ErrorActionPreference = "Stop"

$Frontend = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Frontend

if (-not (Get-Command flutter -ErrorAction SilentlyContinue)) {
    throw "Flutter SDK not found in PATH. Install from https://docs.flutter.dev/get-started/install/windows"
}

flutter create --org com.autolabel --platforms=windows,linux,macos --project-name autolabel .
flutter pub get

Write-Host ""
Write-Host "Ready. Run from frontend/:"
Write-Host "  flutter run -d windows"
