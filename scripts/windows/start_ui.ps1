# Start the tinySA Streamlit UI on port 9501
Push-Location "$PSScriptRoot\..\.."
$env:PYTHONPATH = (Get-Location).Path
streamlit run tinysa/ui.py --server.port 9501 --server.address 0.0.0.0
Pop-Location
