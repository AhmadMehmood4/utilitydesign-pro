# Stage 1: calculations, studies, schedules, GeoPackage, DXF + PDF drawings, economics + workbooks.
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass      # this PowerShell window only
#   .\scripts\build_stage1.ps1 [-Quick] [-Only "econ"] [-Verbose_] [-Profile_]
param([switch]$Quick, [string]$Only = "", [switch]$Verbose_, [switch]$Profile_)
$ErrorActionPreference = "Stop"
$py = if (Test-Path .\.venv\Scripts\python.exe) { ".\.venv\Scripts\python.exe" } else { "python" }
$a = @("-m", "udp.build")
if ($Quick) { $a += "--quick" }
if ($Only) { $a += @("--only", $Only) }
if ($Verbose_) { $a += "--verbose" }
if ($Profile_) { $a += "--profile" }
& $py @a
if ($LASTEXITCODE -ne 0) { throw "Stage 1 build FAILED (exit $LASTEXITCODE)" }
