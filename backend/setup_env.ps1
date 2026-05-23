$ErrorActionPreference = "Stop"

$Python = "C:\Users\Miguel\AppData\Local\Programs\Python\Python312\python.exe"
$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $PSScriptRoot ".venv"
$Activate = Join-Path $Venv "Scripts\Activate.ps1"

if (-not (Test-Path $Python)) {
    throw "Python 3.12 no encontrado en: $Python"
}

Write-Host "Creando venv en $Venv ..."
& $Python -m venv $Venv

Write-Host "Actualizando pip ..."
& (Join-Path $Venv "Scripts\python.exe") -m pip install --upgrade pip

Write-Host "Instalando PyTorch + CUDA 12.6 (puede tardar) ..."
& (Join-Path $Venv "Scripts\pip.exe") install torch torchvision --index-url https://download.pytorch.org/whl/cu126

Write-Host "Instalando dependencias del backend ..."
& (Join-Path $Venv "Scripts\pip.exe") install -r (Join-Path $PSScriptRoot "requirements.txt")

Write-Host ""
Write-Host "Verificando entorno ..."
& (Join-Path $Venv "Scripts\python.exe") -c @"
import torch, cv2, fastapi, transformers
print('torch', torch.__version__)
print('cuda_available', torch.cuda.is_available())
if torch.cuda.is_available():
    print('gpu', torch.cuda.get_device_name(0))
import sam2
print('sam2', sam2.__file__)
"@

Write-Host ""
Write-Host "Listo. Activa con:"
Write-Host "  . $Activate"
