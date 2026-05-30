# Stop any running tinySA REST API (uvicorn) process
$procs = Get-CimInstance Win32_Process -Filter "CommandLine LIKE '%uvicorn%'" -ErrorAction SilentlyContinue
if ($procs) {
    $procs | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Host "Stopped $($procs.Count) uvicorn process(es)."
} else {
    Write-Host "No uvicorn process found."
}
