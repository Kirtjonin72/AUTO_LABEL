param(
    [string]$StagingPath = (Join-Path (Split-Path -Parent $PSScriptRoot) "release\staging"),
    [switch]$AllowFullBundle
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $StagingPath)) {
    throw "Staging path not found: $StagingPath"
}

$issues = @()

function Add-Issue([string]$Message) {
    $script:issues += $Message
}

Write-Host "Auditing release staging: $StagingPath"

$denyNames = @(
    ".env",
    "instructions.md",
    "README.md",
    ".git",
    "user_data",
    "checkpoints"
)

foreach ($name in $denyNames) {
    $path = Join-Path $StagingPath $name
    if (Test-Path $path) {
        Add-Issue "Forbidden path present: $name"
    }
}

$backendPath = Join-Path $StagingPath "autolabel_backend"
if (Test-Path $backendPath) {
    if (-not $AllowFullBundle) {
        Add-Issue "Bundled autolabel_backend present in thin release staging (use -FullBundle for QA only)"
    }
} else {
    $manifestPath = Join-Path $StagingPath "runtime_manifest.json"
    if (-not (Test-Path $manifestPath)) {
        Add-Issue "Thin release requires runtime_manifest.json in staging"
    } else {
        try {
            $runtimeManifest = Get-Content -Path $manifestPath -Raw | ConvertFrom-Json
            foreach ($runtime in $runtimeManifest.runtimes.PSObject.Properties.Value) {
                if ($runtime.sha256 -notmatch '^[0-9a-fA-F]{64}$') {
                    Add-Issue "Runtime '$($runtime.id)' has no valid package SHA-256"
                }
                if ($runtime.executable_sha256 -notmatch '^[0-9a-fA-F]{64}$') {
                    Add-Issue "Runtime '$($runtime.id)' has no valid executable SHA-256"
                }
            }
        } catch {
            Add-Issue "Runtime manifest is not valid JSON: $($_.Exception.Message)"
        }
    }
}

Get-ChildItem -Path $StagingPath -Filter "*.py" -File -ErrorAction SilentlyContinue | ForEach-Object {
    Add-Issue "Loose Python source at staging root: $($_.Name)"
}

$modelExtensions = @('.pt', '.pth', '.onnx', '.safetensors')
Get-ChildItem -Path $StagingPath -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object {
    if ($_.FullName -match '\\autolabel_backend\\') {
        return
    }
    if ($modelExtensions -contains $_.Extension.ToLowerInvariant()) {
        Add-Issue "Model weight bundled in release: $($_.FullName)"
    }
}

$userDataChildren = Get-ChildItem -Path $StagingPath -Recurse -Directory -Filter "user_data" -ErrorAction SilentlyContinue
foreach ($dir in $userDataChildren) {
    $files = Get-ChildItem -Path $dir.FullName -Recurse -File -ErrorAction SilentlyContinue
    if ($files.Count -gt 0) {
        Add-Issue "Non-empty user_data directory: $($dir.FullName)"
    }
}

$secretPatterns = @(
    '@gmail\.com',
    '@hotmail\.com',
    'HF_TOKEN=',
    'OPENVERSE_CLIENT_SECRET=',
    'C:\\Users\\Miguel',
    'exampleuser@example.com'
)

$textExtensions = @('.txt', '.md', '.json', '.env', '.dart', '.py', '.yaml', '.yml', '.xml', '.html', '.js', '.ts', '.log', '.cfg', '.ini')
$scanRoots = @(
    $StagingPath,
    (Join-Path $StagingPath "data"),
    (Join-Path $StagingPath "licenses")
)

foreach ($scanRoot in $scanRoots) {
    if (-not (Test-Path $scanRoot)) {
        continue
    }
    Get-ChildItem -Path $scanRoot -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object {
        $ext = $_.Extension.ToLowerInvariant()
        if ($textExtensions -notcontains $ext -and $ext -ne '') {
            return
        }
        if ($_.FullName -match '\\autolabel_backend\\_internal\\') {
            return
        }
        try {
            $content = Get-Content -Path $_.FullName -Raw -ErrorAction Stop
        } catch {
            return
        }
        foreach ($pattern in $secretPatterns) {
            if ($content -match $pattern) {
                Add-Issue "Secret pattern '$pattern' found in $($_.FullName)"
            }
        }
    }
}

if ($issues.Count -gt 0) {
    Write-Host ""
    Write-Host "AUDIT FAILED ($($issues.Count) issue(s)):" -ForegroundColor Red
    foreach ($issue in $issues) {
        Write-Host "  - $issue" -ForegroundColor Red
    }
    exit 1
}

Write-Host "Audit passed." -ForegroundColor Green
