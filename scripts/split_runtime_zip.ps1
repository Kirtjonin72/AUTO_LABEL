param(
    [Parameter(Mandatory = $true)]
    [string]$ZipPath,
    [long]$PartSizeBytes = 1900000000
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $ZipPath)) {
    throw "Zip not found: $ZipPath"
}

$dir = Split-Path -Parent $ZipPath
$baseName = [System.IO.Path]::GetFileNameWithoutExtension($ZipPath)
$partPaths = @()
$partIndex = 1

$inputStream = [System.IO.File]::OpenRead($ZipPath)
try {
    $buffer = New-Object byte[] 1048576
    while ($inputStream.Position -lt $inputStream.Length) {
        $partPath = Join-Path $dir "$baseName.part$partIndex"
        if (Test-Path $partPath) {
            Remove-Item -Force $partPath
        }
        $outputStream = [System.IO.File]::Create($partPath)
        try {
            $written = 0L
            while ($written -lt $PartSizeBytes -and $inputStream.Position -lt $inputStream.Length) {
                $toRead = [Math]::Min($buffer.Length, [int][Math]::Min($PartSizeBytes - $written, $inputStream.Length - $inputStream.Position))
                $read = $inputStream.Read($buffer, 0, $toRead)
                if ($read -le 0) {
                    break
                }
                $outputStream.Write($buffer, 0, $read)
                $written += $read
            }
        } finally {
            $outputStream.Dispose()
        }
        $partPaths += $partPath
        $partIndex++
    }
} finally {
    $inputStream.Dispose()
}

Write-Output $partPaths
