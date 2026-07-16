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

Write-Host "Creando venv en $Venv ..."
& $Python -m venv $Venv

Write-Host "Actualizando pip ..."
& (Join-Path $Venv "Scripts\python.exe") -m pip install --upgrade pip

Write-Host "Instalando PyTorch + CUDA 12.6 (puede tardar) ..."
& (Join-Path $Venv "Scripts\pip.exe") install torch torchvision --index-url https://download.pytorch.org/whl/cu126

Write-Host "Instalando dependencias del backend ..."
& (Join-Path $Venv "Scripts\pip.exe") install -r (Join-Path $PSScriptRoot "requirements.txt")

Write-Host "Dependencias SAM 3 en Windows (triton-windows) ..."
& (Join-Path $Venv "Scripts\pip.exe") install triton-windows

Write-Host ""
Write-Host "Verificando entorno ..."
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
    Write-Host "Descargando checkpoint SAM 3.1 (solo build; requiere HF_TOKEN en .env) ..."
    & (Join-Path $Venv "Scripts\python.exe") (Join-Path $PSScriptRoot "download_sam3_checkpoint.py")
} elseif (-not (Test-Path $Checkpoint)) {
    Write-Host ""
    Write-Host "AVISO: No hay checkpoint SAM 3.1 en checkpoints\."
    Write-Host "  Para empaquetar la app: pon HF_TOKEN en .env y vuelve a ejecutar setup_env.ps1"
    Write-Host "  o ejecuta: python backend/download_sam3_checkpoint.py"
}

Write-Host ""
Write-Host "Listo. Activa con:"
Write-Host "  . $Activate"
