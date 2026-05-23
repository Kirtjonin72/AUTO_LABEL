$ErrorActionPreference = "Stop"

$FlutterRoot = Join-Path $env:USERPROFILE "flutter"
$FlutterBin = Join-Path $FlutterRoot "bin"

if (-not (Test-Path (Join-Path $FlutterRoot ".git"))) {
    Write-Host "Cloning Flutter SDK (stable) to $FlutterRoot ..."
    git clone https://github.com/flutter/flutter.git -b stable --depth 1 $FlutterRoot
} else {
    Write-Host "Flutter SDK already present at $FlutterRoot"
}

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath -notlike "*$FlutterBin*") {
    $updated = if ($userPath) { "$userPath;$FlutterBin" } else { $FlutterBin }
    [Environment]::SetEnvironmentVariable("Path", $updated, "User")
    Write-Host "Added Flutter to user PATH"
} else {
    Write-Host "Flutter already in user PATH"
}

$env:Path = "$FlutterBin;" + $env:Path

& (Join-Path $FlutterBin "flutter.bat") config --enable-windows-desktop
& (Join-Path $FlutterBin "flutter.bat") doctor

Write-Host ""
Write-Host "Flutter installed. Restart terminals or run:"
Write-Host "  `$env:Path = `"$FlutterBin;`$env:Path`""
