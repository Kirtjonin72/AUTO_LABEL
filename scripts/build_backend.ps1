param(
    [ValidateSet("cuda", "cpu")]
    [string]$TorchVariant = "cuda"
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Spec = Join-Path $Root "backend\autolabel_backend.spec"
$DistDir = Join-Path $Root "dist\$TorchVariant"
$WorkDir = Join-Path $Root "build\pyinstaller-$TorchVariant"

if ($TorchVariant -eq "cuda") {
    $VenvPython = Join-Path $Root "backend\.venv\Scripts\python.exe"
    $SitePackages = Join-Path $Root "backend\.venv\Lib\site-packages"
} else {
    $VenvPython = Join-Path $Root "backend\.venv-cpu\Scripts\python.exe"
    $SitePackages = Join-Path $Root "backend\.venv-cpu\Lib\site-packages"
}

function Ensure-CpuVenv {
    if (Test-Path $VenvPython) {
        return
    }

    Write-Host "Creating CPU-only backend venv at backend\.venv-cpu ..."
    $BootstrapPython = Get-Command python -ErrorAction SilentlyContinue
    if (-not $BootstrapPython) {
        throw "Python not found on PATH. Install Python 3.11+ to build the CPU runtime."
    }

    & $BootstrapPython.Source -m venv (Join-Path $Root "backend\.venv-cpu")
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create backend\.venv-cpu"
    }

    & $VenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to upgrade pip in CPU venv."
    }

    Write-Host "Installing CPU PyTorch and backend requirements (first time may take a while)..."
    & $VenvPython -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install CPU PyTorch."
    }

    & $VenvPython -m pip install -r (Join-Path $Root "backend\requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install backend requirements in CPU venv."
    }
}

function Repair-VenvPip {
    Write-Host "Checking backend venv pip ($TorchVariant)..."
    & $VenvPython -m pip --version 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) {
        return
    }

    Write-Host "pip is broken; cleaning interrupted installs and repairing..."
    Get-ChildItem -Path $SitePackages -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -like '~*' } |
        ForEach-Object {
            Write-Host "  Removing invalid artifact: $($_.Name)"
            Remove-Item -Recurse -Force $_.FullName
        }

    & $VenvPython -m ensurepip --upgrade
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to repair pip. Re-run backend\setup_env.ps1 or recreate the venv."
    }

    & $VenvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) {
        throw "pip repair succeeded but upgrade failed."
    }
}

if ($TorchVariant -eq "cpu") {
    Ensure-CpuVenv
}

if (-not (Test-Path $VenvPython)) {
    throw "Backend venv not found for variant '$TorchVariant'. Run backend\setup_env.ps1 first (cuda)."
}

Repair-VenvPip

Write-Host "Installing PyInstaller in backend venv ($TorchVariant)..."
& $VenvPython -m pip install --constraint (Join-Path $Root "backend\constraints.txt") "pyinstaller==6.22.1"
if ($LASTEXITCODE -ne 0) {
    throw "Failed to install PyInstaller."
}

Write-Host "Building bundled backend ($TorchVariant) - this may take several minutes..."
& $VenvPython -m PyInstaller $Spec --noconfirm --distpath $DistDir --workpath $WorkDir
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed."
}

$BackendExe = Join-Path $DistDir "autolabel_backend\autolabel_backend.exe"
if (-not (Test-Path $BackendExe)) {
    throw "Expected backend bundle at $BackendExe"
}

Write-Host ""
Write-Host "Backend bundle ready ($TorchVariant):"
Write-Host "  $BackendExe"
