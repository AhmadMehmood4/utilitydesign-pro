# UtilityDesign Pro - launch the local Phase 4 application (Streamlit).
#   powershell -ExecutionPolicy Bypass -File scripts\launch_app.ps1 [-Port 8501] [-NoBrowser]
# Opening the app does NOT run an engineering build; it reads the existing baseline outputs.
param([int]$Port = 8501, [switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "ERROR: virtual environment not found at .venv\" -ForegroundColor Red
    Write-Host "Run first:  powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1"
    exit 2
}

# dependency check (no installation is attempted here)
$check = & $py -c "import importlib.util,sys; m=[n for n in ('streamlit','plotly','pandas','pandapower','geopandas','openpyxl') if importlib.util.find_spec(n) is None]; print(','.join(m)); sys.exit(1 if m else 0)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: missing Python packages in .venv: $check" -ForegroundColor Red
    Write-Host "Install with:  .\.venv\Scripts\python.exe -m pip install -r requirements.txt"
    exit 3
}

# baseline outputs must exist (the app never substitutes sample data)
$need = @("outputs\tables\p2_feeders.csv", "outputs\econ\econ_results.json", "gis\cedar_ridge_engineering.gpkg")
$miss = $need | Where-Object { -not (Test-Path (Join-Path $root $_)) }
if ($miss) {
    Write-Host "WARNING: baseline outputs missing: $($miss -join ', ')" -ForegroundColor Yellow
    Write-Host "Affected pages will show 'missing output'. Regenerate with:  .\scripts\build_stage1.ps1  (then .\scripts\build_econ.ps1)"
}

# port availability
$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host "ERROR: port $Port is already in use (another app instance?). Use -Port 8502 or close the other instance." -ForegroundColor Red
    exit 4
}

$env:PYTHONPATH = (Join-Path $root "src")
$url = "http://localhost:$Port"
Write-Host "UtilityDesign Pro - starting local app at $url  (Ctrl+C to stop)" -ForegroundColor Cyan
$stArgs = @("-m", "streamlit", "run", "src\udp\app\main.py", "--server.port", "$Port", "--server.address", "localhost",
          "--browser.gatherUsageStats", "false", "--server.headless", $(if ($NoBrowser) { "true" } else { "false" }))
& $py @stArgs
exit $LASTEXITCODE
