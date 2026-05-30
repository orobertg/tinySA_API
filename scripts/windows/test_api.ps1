<#
.SYNOPSIS
    Tests all tinySA REST API endpoints.
.DESCRIPTION
    Runs HTTP tests against the running tinySA API.
    Start the API first: .\scripts\windows\start_api.ps1
.PARAMETER BaseUrl
    Base URL of the API. Default: http://localhost:9502
.EXAMPLE
    .\test_api.ps1
    .\test_api.ps1 -BaseUrl http://192.168.1.10:9502
#>
param(
    [string]$BaseUrl = "http://localhost:9502"
)

$script:Pass = 0
$script:Fail = 0

function Invoke-Get {
    param([string]$Label, [string]$Path)
    try {
        $null = Invoke-RestMethod -Uri "$BaseUrl$Path" -Method GET -TimeoutSec 30
        Write-Host "  [PASS] $Label"
        $script:Pass++
    } catch {
        $code = $_.Exception.Response.StatusCode.value__
        Write-Host "  [FAIL] $Label  (HTTP $code)"
        $script:Fail++
    }
}

function Invoke-Post {
    param([string]$Label, [string]$Path, [string]$Body = "{}")
    try {
        $null = Invoke-RestMethod -Uri "$BaseUrl$Path" -Method POST `
            -Body $Body -ContentType "application/json" -TimeoutSec 15
        Write-Host "  [PASS] $Label"
        $script:Pass++
    } catch {
        $code = $_.Exception.Response.StatusCode.value__
        Write-Host "  [FAIL] $Label  (HTTP $code)"
        $script:Fail++
    }
}

Write-Host ""
Write-Host ("=" * 55)
Write-Host "  tinySA API Test Suite"
Write-Host ("=" * 55)
Write-Host "  Target : $BaseUrl"
Write-Host "  Tip    : start the API first with scripts\windows\start_api.ps1"
Write-Host ""

Write-Host "[ Connectivity ]"
Invoke-Get  "Root info           GET /"                      "/"
Invoke-Get  "Device status       GET /device"                "/device"

Write-Host ""
Write-Host "[ Device ]"
Invoke-Post "Connect             POST /device/connect"       "/device/connect"
Invoke-Get  "Command list        GET /device/commands"       "/device/commands"

Write-Host ""
Write-Host "[ Spectrum ]"
Invoke-Get  "Frequencies         GET /frequencies"           "/frequencies"
Write-Host "  [    ] Scan (101 pts) — may take a few seconds ..."
Invoke-Get  "Spectrum scan       GET /scan"                  "/scan?center_mhz=374.46&span_mhz=130&points=101"
Write-Host "  [    ] Spot measure 315 MHz ..."
Invoke-Get  "Spot measure        GET /measure"               "/measure?frequency_mhz=315&bandwidth_khz=50"
Write-Host "  [    ] Measure targets ..."
Invoke-Get  "Target levels       GET /measure/targets"       "/measure/targets"
Invoke-Get  "Raw data ch0        GET /data/0"                "/data/0"

Write-Host ""
Write-Host "[ Survey ]"
Invoke-Get  "List waypoints      GET /survey/waypoints"      "/survey/waypoints"

$Total = $script:Pass + $script:Fail
Write-Host ""
Write-Host ("=" * 55)
if ($script:Fail -eq 0) {
    Write-Host "  Results: $($script:Pass) / $Total passed — all good!" -ForegroundColor Green
} else {
    Write-Host "  Results: $($script:Pass) / $Total passed  ($($script:Fail) FAILED)" -ForegroundColor Red
}
Write-Host ("=" * 55)
Write-Host ""
exit $(if ($script:Fail -gt 0) { 1 } else { 0 })
