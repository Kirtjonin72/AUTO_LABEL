$ErrorActionPreference = "Stop"

$key = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock"

Write-Host "Enabling Windows Developer Mode (requires Administrator)..."
try {
    if (-not (Test-Path $key)) {
        New-Item -Path $key -Force | Out-Null
    }
    Set-ItemProperty -Path $key -Name "AllowDevelopmentWithoutDevLicense" -Value 1
    Write-Host "Developer Mode enabled."
} catch {
    Write-Host "Could not set registry key automatically: $_"
    Write-Host "Open settings and enable Developer Mode manually."
}

Start-Process "ms-settings:developers"
Write-Host ""
Write-Host "In Settings: Privacy & security -> For developers -> Developer Mode ON"
Write-Host "Then close and reopen your terminal and run run_windows.ps1 again."
