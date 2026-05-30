# Run the tinySA serial connection diagnostic (7-step test)
Push-Location "$PSScriptRoot\..\.."
python tools/test_connection.py
Pop-Location
