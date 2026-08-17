param(
    [ValidateSet("cuda", "cpu", "all")]
    [string]$Variant = "all",
    [string]$Version = "0.1.0",
    [string]$RuntimeBaseUrl = $env:AUTOLABEL_RUNTIME_BASE_URL,
    [switch]$ManifestOnly
)

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$RuntimesDir = Join-Path $Root "release\runtimes"
$ManifestPath = Join-Path $Root "release\runtime_manifest.json"
$FlutterManifest = Join-Path $Root "frontend\assets\runtime_manifest.json"

function Build-VariantZip([string]$TorchVariant) {
    & (Join-Path $PSScriptRoot "build_backend.ps1") -TorchVariant $TorchVariant
    if ($LASTEXITCODE -ne 0) {
        throw "build_backend.ps1 failed for $TorchVariant"
    }

    $BundleDir = Join-Path $Root "dist\$TorchVariant\autolabel_backend"
    if (-not (Test-Path $BundleDir)) {
        throw "Backend bundle not found: $BundleDir"
    }

    New-Item -ItemType Directory -Path $RuntimesDir -Force | Out-Null

    $suffix = if ($TorchVariant -eq "cuda") { "cuda-cu126" } else { "cpu" }
    $zipName = "autolabel-runtime-$suffix-$Version.zip"
    $zipPath = Join-Path $RuntimesDir $zipName

    if (Test-Path $zipPath) {
        Remove-Item -Force $zipPath
    }

    Write-Host "Creating runtime zip: $zipName"
    $backendExe = Join-Path $BundleDir "autolabel_backend.exe"
    if (-not (Test-Path $backendExe)) {
        throw "Backend executable not found: $backendExe"
    }
    $executableHash = (Get-FileHash -Path $backendExe -Algorithm SHA256).Hash.ToLowerInvariant()
    $null = Compress-Archive -Path $BundleDir -DestinationPath $zipPath -CompressionLevel Optimal

    $hash = (Get-FileHash -Path $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $size = (Get-Item $zipPath).Length
    $partNames = Ensure-GithubParts -ZipPath $zipPath

    return ,[PSCustomObject]@{
        Id = $suffix
        Folder = $TorchVariant
        ZipName = $zipName
        Sha256 = $hash
        ExecutableSha256 = $executableHash
        SizeBytes = $size
        PartFilenames = $partNames
    }
}

function Write-RuntimeManifest([array]$Items) {
    $manifest = [ordered]@{
        version = $Version
        runtimes = [ordered]@{}
    }

    foreach ($item in $Items) {
        $url = ""
        if ($RuntimeBaseUrl) {
            $base = $RuntimeBaseUrl.TrimEnd("/")
            $url = "$base/$($item.ZipName)"
        }

        $label = if ($item.Id -eq "cuda-cu126") {
            "NVIDIA GPU (CUDA 12.6)"
        } else {
            "CPU"
        }

        $entry = [ordered]@{
            id = $item.Id
            folder = $item.Folder
            label = $label
            min_driver_version = if ($item.Id -eq "cuda-cu126") { 525 } else { 0 }
            filename = $item.ZipName
            url = $url
            sha256 = $item.Sha256
            executable_sha256 = $item.ExecutableSha256
            size_bytes = $item.SizeBytes
        }
        if ($item.PartFilenames -and $item.PartFilenames.Count -gt 0) {
            $entry.part_filenames = @($item.PartFilenames)
        }
        $manifest.runtimes[$item.Id] = $entry
    }

    $json = $manifest | ConvertTo-Json -Depth 6
    Set-Content -Path $ManifestPath -Value $json -Encoding UTF8
    Set-Content -Path $FlutterManifest -Value $json -Encoding UTF8
}

function Get-ZipBackendExecutableHash([string]$ZipPath) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)
    try {
        $entry = $archive.Entries |
            Where-Object { $_.FullName.Replace("\", "/") -match '(^|/)autolabel_backend\.exe$' } |
            Select-Object -First 1
        if (-not $entry) {
            throw "Backend executable not found in runtime zip: $ZipPath"
        }
        $stream = $entry.Open()
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try {
            return ([System.BitConverter]::ToString($sha.ComputeHash($stream))).Replace("-", "").ToLowerInvariant()
        } finally {
            $sha.Dispose()
            $stream.Dispose()
        }
    } finally {
        $archive.Dispose()
    }
}

function Ensure-GithubParts([string]$ZipPath) {
    $maxPart = 1900000000
    if ((Get-Item $ZipPath).Length -le $maxPart) {
        return @()
    }
    $partPaths = & (Join-Path $PSScriptRoot "split_runtime_zip.ps1") -ZipPath $ZipPath
    return @($partPaths | ForEach-Object { [System.IO.Path]::GetFileName($_) })
}

function Get-ExistingRuntimeItems {
    New-Item -ItemType Directory -Path $RuntimesDir -Force | Out-Null
    $items = @()
    foreach ($TorchVariant in @("cuda", "cpu")) {
        $suffix = if ($TorchVariant -eq "cuda") { "cuda-cu126" } else { "cpu" }
        $zipName = "autolabel-runtime-$suffix-$Version.zip"
        $zipPath = Join-Path $RuntimesDir $zipName
        if (-not (Test-Path $zipPath)) {
            continue
        }
        $hash = (Get-FileHash -Path $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
        $executableHash = Get-ZipBackendExecutableHash -ZipPath $zipPath
        $size = (Get-Item $zipPath).Length
        $partNames = Ensure-GithubParts -ZipPath $zipPath
        $items += ,[PSCustomObject]@{
            Id = $suffix
            Folder = $TorchVariant
            ZipName = $zipName
            Sha256 = $hash
            ExecutableSha256 = $executableHash
            SizeBytes = $size
            PartFilenames = $partNames
        }
    }
    return $items
}

$variants = @()
if ($Variant -eq "all") {
    $variants = @("cuda", "cpu")
} else {
    $variants = @($Variant)
}

$builtItems = @()
if ($ManifestOnly) {
    $builtItems = @(Get-ExistingRuntimeItems)
    if ($builtItems.Count -eq 0) {
        throw "No runtime zips found in $RuntimesDir"
    }
} else {
    $builtList = [System.Collections.Generic.List[object]]::new()
    foreach ($v in $variants) {
        $result = Build-VariantZip -TorchVariant $v
        if ($null -ne $result) {
            [void]$builtList.Add($result)
        }
    }
    $builtItems = @($builtList)
}

Write-RuntimeManifest -Items $builtItems

Write-Host ""
Write-Host "Runtime artifacts ready in: $RuntimesDir"
Write-Host "Manifest written to:"
Write-Host "  $ManifestPath"
Write-Host "  $FlutterManifest"
foreach ($item in $builtItems) {
    Write-Host "  $($item.ZipName) - $([math]::Round($item.SizeBytes / 1GB, 2)) GB"
}