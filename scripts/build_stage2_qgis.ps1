# Stage 2: build the styled QGIS project + export the 8 layouts to PDF using the
# Python that ships with QGIS (ordinary venv Python cannot import PyQGIS).
#   powershell -ExecutionPolicy Bypass -File scripts\build_stage2_qgis.ps1
# Optional: -QgisBin "C:\Program Files\QGIS 3.44.15\bin"
param([string]$QgisBin = "")
$ErrorActionPreference = "Stop"
if (-not $QgisBin) {
  $cand = Get-ChildItem "C:\Program Files\QGIS*\bin", "C:\OSGeo4W\bin" -ErrorAction SilentlyContinue |
          Where-Object { Test-Path (Join-Path $_.FullName "python-qgis-ltr.bat") -or Test-Path (Join-Path $_.FullName "python-qgis.bat") } |
          Sort-Object FullName -Descending | Select-Object -First 1
  if (-not $cand) { throw "QGIS not found. Pass -QgisBin 'C:\Program Files\QGIS 3.44.15\bin'" }
  $QgisBin = $cand.FullName
}
$bat = Join-Path $QgisBin "python-qgis-ltr.bat"
if (-not (Test-Path $bat)) { $bat = Join-Path $QgisBin "python-qgis.bat" }
Write-Host "Using $bat"
& $bat gis\build_qgis_project.py
& $bat gis\verify_qgis_project.py
