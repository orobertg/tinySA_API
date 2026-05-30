<#
.SYNOPSIS
    Removes the tinySA API Windows service installed by install_service.ps1.
.PARAMETER ServiceName
    Name of the service to remove. Default: tinySA-API
.EXAMPLE
    .\uninstall_service.ps1
    .\uninstall_service.ps1 -ServiceName MyTinySA
#>
param([string]$ServiceName = "tinySA-API")

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Error "This script must be run as Administrator."
    exit 1
}

if (-not (Get-Command nssm -ErrorAction SilentlyContinue)) {
    Write-Error "NSSM not found in PATH."
    exit 1
}

$svc = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if (-not $svc) {
    Write-Warning "Service '$ServiceName' not found — nothing to remove."
    exit 0
}

Write-Host "Stopping '$ServiceName'..."
nssm stop $ServiceName 2>$null
Start-Sleep -Seconds 2

Write-Host "Removing '$ServiceName'..."
nssm remove $ServiceName confirm

Write-Host "Service '$ServiceName' removed." -ForegroundColor Green
