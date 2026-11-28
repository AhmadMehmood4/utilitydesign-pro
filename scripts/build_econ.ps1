# Economics + workbooks only (no electrical / mechanical re-simulation; ~30 s).
# Use after editing data\references\cost_database.csv or data\inputs\economics.json.
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\scripts\build_econ.ps1 [-EconConfig path\to\economics_variant.json] [-NoXlCheck]
param([string]$EconConfig = "", [switch]$NoXlCheck)
$ErrorActionPreference = "Stop"
$py = if (Test-Path .\.venv\Scripts\python.exe) { ".\.venv\Scripts\python.exe" } else { "python" }
if ($NoXlCheck) { $env:UDP_SKIP_XLCHECK = "1" }
$a = @("-m", "udp.build", "--only", "econ")
if ($EconConfig) { $a += @("--econ-config", $EconConfig) }
& $py @a
if ($LASTEXITCODE -ne 0) { throw "Economics build FAILED" }
Write-Host "Workbooks: excel\  |  results: outputs\econ\  |  Excel check: outputs\econ\excel_validation.json"
