param(
    [switch]$SkipBackend,
    [switch]$SkipFlutter,
    [switch]$SkipAudit,
    [switch]$BuildInstaller,
    [switch]$UseExistingStaging,
    [switch]$FullBundle
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$Staging = Join-Path $Root "release\staging"
$FlutterRelease = Join-Path $Root "frontend\build\windows\x64\runner\Release"
$BackendBundle = Join-Path $Root "dist\cuda\autolabel_backend"
$ManifestSource = Join-Path $Root "frontend\assets\runtime_manifest.json"

function Reset-Staging {
    if (Test-Path $Staging) {
        Remove-Item -Recurse -Force $Staging
    }
    New-Item -ItemType Directory -Path $Staging | Out-Null
}

function Copy-FlutterRelease {
    if (-not (Test-Path $FlutterRelease)) {
        throw "Flutter release build not found at $FlutterRelease. Run flutter build windows --release first."
    }
    Write-Host "Copying Flutter release..."
    Copy-Item -Path (Join-Path $FlutterRelease "*") -Destination $Staging -Recurse -Force
    Get-ChildItem -Path $Staging -Filter "*.lnk" -Recurse -File | Remove-Item -Force
}

function Copy-BackendBundle {
    if (-not (Test-Path $BackendBundle)) {
        throw "Backend bundle not found at $BackendBundle. Run scripts\build_backend.ps1 -TorchVariant cuda first, or omit -FullBundle."
    }
    Write-Host "Copying bundled backend (FullBundle mode)..."
    Copy-Item -Path $BackendBundle -Destination (Join-Path $Staging "autolabel_backend") -Recurse -Force
}

function Copy-RuntimeManifest {
    if (-not (Test-Path $ManifestSource)) {
        throw "Runtime manifest not found at $ManifestSource"
    }
    Write-Host "Copying runtime manifest..."
    Copy-Item -Path $ManifestSource -Destination (Join-Path $Staging "runtime_manifest.json") -Force
}

function Copy-Licenses {
    Write-Host "Copying licenses..."
    $dest = Join-Path $Staging "licenses"
    New-Item -ItemType Directory -Path $dest -Force | Out-Null
    Copy-Item -Path (Join-Path $Root "licenses\*") -Destination $dest -Recurse -Force
}

function Copy-ClientReadme {
    Copy-Item -Path (Join-Path $Root "installer\CLIENT_README.txt") -Destination (Join-Path $Staging "CLIENT_README.txt") -Force
}

function Find-InnoCompiler {
    $candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    foreach ($path in $candidates) {
        if (Test-Path $path) {
            return $path
        }
    }
    $fromPath = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($fromPath) {
        return $fromPath.Source
    }
    return $null
}

function Build-PortableZip {
    $zipPath = Join-Path $Root "release\AUTOLABEL-Portable.zip"
    if (Test-Path $zipPath) {
        Remove-Item -Force $zipPath
    }
    Write-Host "Creating portable ZIP (no Inno Setup required)..."
    Compress-Archive -Path (Join-Path $Staging "*") -DestinationPath $zipPath -CompressionLevel Optimal
    Write-Host "Portable package: $zipPath"
}

Write-Host "=== AUTOLABEL release staging (Windows) ==="
if ($FullBundle) {
    Write-Host "Mode: FullBundle (backend embedded in installer)"
} else {
    Write-Host "Mode: Thin installer (runtime downloaded on first launch)"
}

if ($UseExistingStaging) {
    if (-not (Test-Path $Staging)) {
        throw "UseExistingStaging set but staging folder not found: $Staging"
    }
    Write-Host "Using existing staging folder."
} else {
    Reset-Staging

    if ($FullBundle -and -not $SkipBackend) {
        & (Join-Path $PSScriptRoot "build_backend.ps1") -TorchVariant cuda
    }

    if (-not $SkipFlutter) {
        Write-Host "Building Flutter Windows release..."
        Push-Location (Join-Path $Root "frontend")
        try {
            & (Join-Path $PWD "flutter.ps1") build windows --release
        } finally {
            Pop-Location
        }
    }

    Copy-FlutterRelease
    if ($FullBundle) {
        Copy-BackendBundle
    }
    Copy-RuntimeManifest
    Copy-Licenses
    Copy-ClientReadme

    if (-not $SkipAudit) {
        & (Join-Path $PSScriptRoot "audit_release.ps1") -StagingPath $Staging -AllowFullBundle:$FullBundle
    }
}

if ($BuildInstaller) {
    $InnoCompiler = Find-InnoCompiler
    if ($InnoCompiler) {
        function Write-RuntimeChannel([string]$VariantId) {
            $path = Join-Path $Staging "runtime_channel.json"
            $json = "{`r`n  `"variant_id`": `"$VariantId`"`r`n}`r`n"
            $utf8 = New-Object System.Text.UTF8Encoding $false
            [System.IO.File]::WriteAllText($path, $json, $utf8)
        }

        $channels = @(
            @{ Variant = "gpu"; VariantId = "cuda-cu126"; FileName = "AUTOLABEL-Setup-Windows-GPU.exe" },
            @{ Variant = "cpu"; VariantId = "cpu"; FileName = "AUTOLABEL-Setup-Windows-CPU.exe" }
        )
        foreach ($channel in $channels) {
            Write-Host "Building $($channel.FileName) ($($channel.VariantId))..."
            Write-RuntimeChannel $channel.VariantId
            & $InnoCompiler (Join-Path $Root "installer\windows\autolabel.iss") "/DRuntimeVariant=$($channel.Variant)"
            if ($LASTEXITCODE -ne 0) {
                throw "Inno Setup compiler failed for $($channel.Variant)."
            }
            Write-Host "Installer output: release\$($channel.FileName)"
        }
    } else {
        Write-Host ""
        Write-Host "Inno Setup 6 not found; skipping .exe installer." -ForegroundColor Yellow
        Write-Host "Install from https://jrsoftware.org/isinfo.php or run:" -ForegroundColor Yellow
        Write-Host "  winget install --id JRSoftware.InnoSetup" -ForegroundColor Yellow
        Write-Host ""
        Build-PortableZip
    }
}

Write-Host ""
Write-Host "Staging ready: $Staging"
