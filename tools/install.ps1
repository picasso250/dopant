$ErrorActionPreference = 'Stop'

$Repo = 'picasso250/dopant'
$InstallDir = if ($env:DOPANT_HOME) { $env:DOPANT_HOME } else { Join-Path $env:LOCALAPPDATA 'dopant' }
$Version = if ($env:DOPANT_VERSION) { $env:DOPANT_VERSION } else { 'latest' }

if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw "Dopant currently supports Windows x86-64 (AMD64) only (detected: $env:PROCESSOR_ARCHITECTURE)."
}

$BaseUrl = if ($Version -eq 'latest') {
    "https://github.com/$Repo/releases/latest/download"
} else {
    "https://github.com/$Repo/releases/download/$Version"
}

$Archive = 'dopant-windows-amd64.zip'
$TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("dopant-install-" + [System.Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $TmpDir | Out-Null

try {
    $ArchivePath = Join-Path $TmpDir $Archive
    $SumsPath = Join-Path $TmpDir 'SHA256SUMS'
    Write-Host "Downloading $Archive ($Version)..."
    Invoke-WebRequest -Uri "$BaseUrl/$Archive" -OutFile $ArchivePath
    Invoke-WebRequest -Uri "$BaseUrl/SHA256SUMS" -OutFile $SumsPath

    $ExpectedLine = Get-Content $SumsPath | Where-Object { $_ -match "  $([regex]::Escape($Archive))$" } | Select-Object -First 1
    if (-not $ExpectedLine) {
        throw "Could not find $Archive in SHA256SUMS"
    }
    $ExpectedHash = ($ExpectedLine -split '\s+')[0].ToLowerInvariant()
    $ActualHash = (Get-FileHash -Path $ArchivePath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($ActualHash -ne $ExpectedHash) {
        throw "SHA-256 mismatch for ${Archive}: expected $ExpectedHash, got $ActualHash"
    }
    Write-Host "SHA-256 verified: $ActualHash"

    if (Test-Path $InstallDir) {
        Remove-Item -Recurse -Force $InstallDir
    }
    New-Item -ItemType Directory -Path $InstallDir | Out-Null
    Expand-Archive -Path $ArchivePath -DestinationPath $InstallDir -Force

    Write-Host "Installed Dopant to $InstallDir"
    Write-Host "Add to current session PATH:"
    Write-Host "  `$env:PATH = `"$InstallDir;`$env:PATH`""
    Write-Host "Verify with:"
    Write-Host "  & `"$InstallDir\dopant.exe`" doc std"
} finally {
    Remove-Item -Recurse -Force $TmpDir -ErrorAction SilentlyContinue
}
