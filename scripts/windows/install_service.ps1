<#
.SYNOPSIS
    Installs the tinySA REST API as a Windows service using NSSM
    (Non-Sucking Service Manager).
.DESCRIPTION
    NSSM must be installed and in PATH before running this script.

    Install NSSM with one of:
        winget install NSSM.NSSM
        choco install nssm
        Or download from https://nssm.cc/download and add to PATH.

    Must be run as Administrator.

    Prefers uvicorn from a .venv in the project root; falls back to
    the system-wide uvicorn or python -m uvicorn.
.PARAMETER ServiceName
    Windows service name. Default: tinySA-API
.PARAMETER Port
    API port. Default: 9502
.EXAMPLE
    # Basic install
    .\install_service.ps1

    # Custom port
    .\install_service.ps1 -Port 8080

    # Custom service name and port
    .\install_service.ps1 -ServiceName MyTinySA -Port 9502
#>
param(
    [string]$ServiceName = "tinySA-API",
    [int]   $Port        = 9502
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ── Guard: must be Administrator ────────────────────────────────────────────
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Error "This script must be run as Administrator. Right-click → Run as Administrator."
    exit 1
}

# ── Paths ────────────────────────────────────────────────────────────────────
$ProjectRoot = (Resolve-Path "$PSScriptRoot\..\..").Path
$LogDir      = Join-Path $ProjectRoot "logs"
$VenvDir     = Join-Path $ProjectRoot ".venv"

Write-Host ""
Write-Host ("=" * 60)
Write-Host "  tinySA API — Windows Service Installer (NSSM)"
Write-Host ("=" * 60)
Write-Host "  Project root : $ProjectRoot"
Write-Host "  Service name : $ServiceName"
Write-Host "  API port     : $Port"
Write-Host ""

# ── Check NSSM ───────────────────────────────────────────────────────────────
if (-not (Get-Command nssm -ErrorAction SilentlyContinue)) {
    Write-Host "  [ERROR] NSSM not found in PATH." -ForegroundColor Red
    Write-Host ""
    Write-Host "  Install NSSM with one of:"
    Write-Host "    winget install NSSM.NSSM"
    Write-Host "    choco install nssm"
    Write-Host "    Or download from https://nssm.cc/download and add nssm.exe to PATH."
    exit 1
}
Write-Host "  [OK]  NSSM found: $((Get-Command nssm).Source)"

# ── Find executable ──────────────────────────────────────────────────────────
$VenvUvicorn = Join-Path $VenvDir "Scripts\uvicorn.exe"
$VenvPython  = Join-Path $VenvDir "Scripts\python.exe"

if (Test-Path $VenvUvicorn) {
    $Executable = $VenvUvicorn
    $Arguments  = "tinysa.api:app --host 0.0.0.0 --port $Port"
    Write-Host "  [OK]  Using venv uvicorn : $Executable"
} elseif (Test-Path $VenvPython) {
    $Executable = $VenvPython
    $Arguments  = "-m uvicorn tinysa.api:app --host 0.0.0.0 --port $Port"
    Write-Host "  [OK]  Using venv Python  : $Executable"
} elseif (Get-Command uvicorn -ErrorAction SilentlyContinue) {
    $Executable = (Get-Command uvicorn).Source
    $Arguments  = "tinysa.api:app --host 0.0.0.0 --port $Port"
    Write-Host "  [OK]  Using system uvicorn : $Executable"
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $Executable = (Get-Command python).Source
    $Arguments  = "-m uvicorn tinysa.api:app --host 0.0.0.0 --port $Port"
    Write-Host "  [WARN] No venv found — using system Python : $Executable" -ForegroundColor Yellow
    Write-Host "         Tip: create a venv with: python -m venv .venv && .venv\Scripts\pip install -r requirements.txt"
} else {
    Write-Host "  [ERROR] Python not found. Install Python 3.8+ or create a .venv first." -ForegroundColor Red
    exit 1
}

# ── Create log directory ──────────────────────────────────────────────────────
if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
    Write-Host "  [OK]  Created log directory: $LogDir"
}

# ── Remove existing service if present ───────────────────────────────────────
$existing = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host ""
    Write-Host "  Service '$ServiceName' already exists — reinstalling..."
    nssm stop   $ServiceName 2>$null
    Start-Sleep -Seconds 2
    nssm remove $ServiceName confirm
    Write-Host "  Removed old service."
}

# ── Install ───────────────────────────────────────────────────────────────────
Write-Host ""
Write-Host "  Installing service..."

nssm install    $ServiceName $Executable $Arguments
nssm set        $ServiceName AppDirectory     $ProjectRoot
nssm set        $ServiceName DisplayName      "tinySA REST API"
nssm set        $ServiceName Description      "tinySA Spectrum Analyzer REST API — port $Port"
nssm set        $ServiceName Start            SERVICE_AUTO_START

# Logging
nssm set        $ServiceName AppStdout        (Join-Path $LogDir "tinysa-api.log")
nssm set        $ServiceName AppStderr        (Join-Path $LogDir "tinysa-api-error.log")
nssm set        $ServiceName AppRotateFiles   1
nssm set        $ServiceName AppRotateSeconds 86400        # rotate daily
nssm set        $ServiceName AppRotateBytes   10485760     # rotate at 10 MB

# Restart policy: wait 5 s then restart on failure
nssm set        $ServiceName AppThrottle      5000

# ── Start ─────────────────────────────────────────────────────────────────────
Write-Host "  Starting service..."
nssm start $ServiceName
Start-Sleep -Seconds 3

$svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
Write-Host ""
Write-Host ("=" * 60)
if ($svc -and $svc.Status -eq "Running") {
    Write-Host "  Service '$ServiceName' is running." -ForegroundColor Green
    Write-Host ""
    Write-Host "  API  : http://localhost:$Port"
    Write-Host "  Docs : http://localhost:$Port/docs"
    Write-Host ""
    Write-Host "  Manage with:"
    Write-Host "    nssm status  $ServiceName"
    Write-Host "    nssm stop    $ServiceName"
    Write-Host "    nssm start   $ServiceName"
    Write-Host "    nssm restart $ServiceName"
    Write-Host "    .\uninstall_service.ps1"
} else {
    $status = if ($svc) { $svc.Status } else { "not found" }
    Write-Host "  Service installed but status is: $status" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "  Diagnose:"
    Write-Host "    nssm status $ServiceName"
    Write-Host "    Get-Content `"$LogDir\tinysa-api-error.log`" -Tail 30"
    Write-Host "    nssm edit   $ServiceName   # opens NSSM GUI"
}
Write-Host ("=" * 60)
Write-Host ""
