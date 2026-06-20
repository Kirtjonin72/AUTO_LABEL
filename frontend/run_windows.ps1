$ErrorActionPreference = "Stop"

Get-Process autolabel -ErrorAction SilentlyContinue | Stop-Process -Force
Get-Process autolabel_backend -ErrorAction SilentlyContinue | Stop-Process -Force
Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue |
  ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }

& (Join-Path $PSScriptRoot "flutter.ps1") run -d windows
