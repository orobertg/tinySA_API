# Start the tinySA REST API on port 9502
Push-Location "$PSScriptRoot\..\.."
uvicorn tinysa.api:app --host 0.0.0.0 --port 9502
Pop-Location
