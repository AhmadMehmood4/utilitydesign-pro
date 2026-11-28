# Runs gis\diagnose_qgis_crs.py in the QGIS Python runtime and writes gis\qgis_crs_diagnostic.txt
# Usage (PowerShell, repository root):
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass     # this window only
#   .\scripts\diagnose_qgis.ps1                    # auto-detect newest C:\Program Files\QGIS*
#   .\scripts\diagnose_qgis.ps1 -QgisRoot "C:\Program Files\QGIS 3.44.15" -Project gis\cedar_ridge_phase2.qgz
param([string]$QgisRoot = "", [string]$Project = "gis\cedar_ridge_phase2.qgz")
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
if (-not $QgisRoot) {
  $cand = Get-ChildItem "C:\Program Files" -Directory -Filter "QGIS*" -ErrorAction SilentlyContinue | Sort-Object Name -Descending
  if (-not $cand) { throw "QGIS not found under C:\Program Files - pass -QgisRoot" }
  $QgisRoot = $cand[0].FullName
}
$bat = @("python-qgis-ltr.bat", "python-qgis.bat") | ForEach-Object { Join-Path $QgisRoot "bin\$_" } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $bat) { throw "No python-qgis*.bat in $QgisRoot\bin" }
Write-Host "Using $bat"
Push-Location $repo
try { & $bat "gis\diagnose_qgis_crs.py" (Join-Path $repo $Project); Write-Host "Report: gis\qgis_crs_diagnostic.txt" }
finally { Pop-Location }
