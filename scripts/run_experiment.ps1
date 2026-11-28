# Run a design experiment WITHOUT touching the baseline deliverables.
#   .\scripts\run_experiment.ps1 -Basis experiments\configs\span38.json -Name span38 [-Quick]
# Outputs: experiments\<Name>\outputs, gis, cad, excel
param([Parameter(Mandatory = $true)][string]$Basis, [Parameter(Mandatory = $true)][string]$Name, [switch]$Quick, [switch]$NoCad)
$ErrorActionPreference = "Stop"
$py = if (Test-Path .\.venv\Scripts\python.exe) { ".\.venv\Scripts\python.exe" } else { "python" }
$a = @("-m", "udp.build", "--basis", $Basis, "--experiment", $Name)
if ($Quick) { $a += "--quick" }
if ($NoCad) { $a += "--no-cad" }
& $py @a
if ($LASTEXITCODE -ne 0) { throw "Experiment build FAILED" }
