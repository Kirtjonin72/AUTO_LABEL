$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $PSScriptRoot ".venv"
$Activate = Join-Path $Venv "Scripts\Activate.ps1"

$Python = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $Python = (& py -3.12 -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1).Trim()
}
if (-not $Python -or -not (Test-Path $Python)) {
    foreach ($candidate in @("python", "python3")) {
        $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($cmd) {
            $version = (& $cmd.Source -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null).Trim()
            if ($version -eq "3.12") {
                $Python = $cmd.Source
                break
            }
        }
    }
}
if (-not $Python -or -not (Test-Path $Python)) {
    throw "Python 3.12 not found. Install from https://www.python.org/downloads/ or ensure 'py -3.12' works."
}

Write-Host "Creating virtual environment at $Venv ..."
& $Python -m venv $Venv

Write-Host "Updating pip ..."
& (Join-Path $Venv "Scripts\python.exe") -m pip install --upgrade pip

Write-Host "Installing PyTorch + CUDA 12.6 (this may take a while) ..."
& (Join-Path $Venv "Scripts\pip.exe") install torch torchvision --index-url https://download.pytorch.org/whl/cu126

Write-Host "Installing backend dependencies ..."
& (Join-Path $Venv "Scripts\pip.exe") install -r (Join-Path $PSScriptRoot "requirements.txt")

Write-Host "Installing SAM 3 Windows dependencies (triton-windows) ..."
& (Join-Path $Venv "Scripts\pip.exe") install triton-windows

Write-Host ""
Write-Host "Verifying environment ..."
& (Join-Path $Venv "Scripts\python.exe") -c @"
import torch, cv2, fastapi, transformers
print('torch', torch.__version__)
print('cuda_available', torch.cuda.is_available())
if torch.cuda.is_available():
    print('gpu', torch.cuda.get_device_name(0))
import sam2
import sam3
print('sam2', sam2.__file__)
print('sam3', sam3.__file__)
"@

$EnvFile = Join-Path $Root ".env"
$Checkpoint = Join-Path $Root "checkpoints\sam3.1_multiplex.pt"
if ((Test-Path $EnvFile) -and -not (Test-Path $Checkpoint)) {
    Write-Host ""
    Write-Host "Downloading the SAM 3.1 checkpoint (build only; requires HF_TOKEN in .env) ..."
    & (Join-Path $Venv "Scripts\python.exe") (Join-Path $PSScriptRoot "download_sam3_checkpoint.py")
} elseif (-not (Test-Path $Checkpoint)) {
    Write-Host ""
    Write-Host "WARNING: No SAM 3.1 checkpoint exists in checkpoints\."
    Write-Host "  To package the app, set HF_TOKEN in .env and rerun setup_env.ps1"
    Write-Host "  or run: python backend/download_sam3_checkpoint.py"
}

Write-Host ""
Write-Host "Ready. Activate with:"
Write-Host "  . $Activate"
