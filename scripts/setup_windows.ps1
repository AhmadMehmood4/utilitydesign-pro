# UtilityDesign Pro - Windows setup (PowerShell). Run from the repository root:
#   powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
$ErrorActionPreference = "Stop"
$py = (Get-Command py -ErrorAction SilentlyContinue)
if ($py) { $python = "py -3" } else { $python = "python" }
Write-Host "Creating virtual environment .venv ..."
Invoke-Expression "$python -m venv .venv"
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m pip install -e .
Write-Host "Running the automated test suite ..."
& .\.venv\Scripts\python.exe -m pytest -q
Write-Host "Done. Activate later with:  .\.venv\Scripts\Activate.ps1"
Write-Host "Launch the app with:      powershell -ExecutionPolicy Bypass -File scripts\launch_app.ps1"
