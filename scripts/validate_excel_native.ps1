# Layer-3 workbook validation with installed desktop Microsoft Excel (COM automation).
#
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\scripts\validate_excel_native.ps1                    # validates excel\*.xlsx (baseline)
#   .\scripts\validate_excel_native.ps1 -Root experiments\span38   # validates an experiment's workbooks
#
# What it does (originals are never opened for writing - COPIES in %TEMP% are used):
#   1. opens each workbook copy read-only in a hidden Excel instance (macros disabled, alerts off);
#   2. checks that every expected defined name and every key formula survived the load -
#      Excel silently drops invalid names/formulas when it "repairs" a file, so a missing name or a
#      key cell that is no longer a formula is reported as a REPAIR/CORRUPTION failure;
#   3. forces a full recalculation (CalculateFull);
#   4. scans every sheet for Excel error values (#REF!, #NAME?, #DIV/0!, ...);
#   5. compares key results with the Python reference values (outputs\econ\excel_native_expectations.json);
#   6. for the planning workbook, counts Gantt cells that Excel actually DISPLAYS filled
#      (DisplayFormat, i.e. after conditional formatting) - bars, critical bars and milestones;
#   7. writes outputs\econ\excel_native_validation.json (PASS / FAIL per check) and closes Excel.
# Rebuild afterwards (python -m udp.build --only econ) to merge the result into workbook_validation.json.
param([string]$Root = ".", [double]$RelTol = 1e-6)
$ErrorActionPreference = "Stop"
$Root = (Resolve-Path $Root).Path
$expPath = Join-Path $Root "outputs\econ\excel_native_expectations.json"
if (-not (Test-Path $expPath)) { throw "Missing $expPath - run: python -m udp.build --only econ" }
$exp = Get-Content $expPath -Raw | ConvertFrom-Json
$tmp = Join-Path $env:TEMP ("udp_xlval_" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $tmp | Out-Null

function BGR([string]$hex) { $r = [Convert]::ToInt32($hex.Substring(0, 2), 16); $g = [Convert]::ToInt32($hex.Substring(2, 2), 16); $b = [Convert]::ToInt32($hex.Substring(4, 2), 16); return $r + 256 * $g + 65536 * $b }
$C_BAR = BGR "2F5597"; $C_CRIT = BGR "C00000"; $C_MILE = BGR "FFC000"

$xl = $null
$report = [ordered]@{ tool = "scripts/validate_excel_native.ps1"; timestamp = (Get-Date).ToString("s"); root = $Root; workbooks = [ordered]@{} }
try {
  $xl = New-Object -ComObject Excel.Application
} catch {
  $report.overall = "SKIPPED"; $report.reason = "Microsoft Excel (COM) not available: $($_.Exception.Message)"
  $report | ConvertTo-Json -Depth 8 | Set-Content (Join-Path $Root "outputs\econ\excel_native_validation.json") -Encoding UTF8
  Write-Host "SKIPPED - Excel not available"; exit 2
}
try {
  $xl.Visible = $false; $xl.DisplayAlerts = $false; $xl.ScreenUpdating = $false
  try { $xl.AutomationSecurity = 3 } catch {}       # msoAutomationSecurityForceDisable
  $report.excel_version = $xl.Version
  foreach ($prop in $exp.workbooks.PSObject.Properties) {
    $fn = $prop.Name; $e = $prop.Value
    $res = [ordered]@{ status = "PASS"; problems = @(); checks = @() }
    $src = Join-Path $Root ("excel\" + $fn)
    $copy = Join-Path $tmp $fn
    Copy-Item $src $copy
    $wb = $null
    try {
      $wb = $xl.Workbooks.Open($copy, 0, $true)    # UpdateLinks=0, ReadOnly=True
    } catch { $res.status = "FAIL"; $res.problems += "Excel could not open the file: $($_.Exception.Message)"; $report.workbooks[$fn] = $res; continue }
    try {
      # (2) names and formulas survived the load (Excel removes invalid ones during repair)
      $have = @{}; foreach ($n in $wb.Names) { $have[($n.Name -replace "^.*!", "")] = $true }
      foreach ($n in $e.defined_names) { if (-not $have.ContainsKey($n)) { $res.problems += "defined name '$n' missing after open (removed by Excel repair?)" } }
      foreach ($rc in $e.required_formula_cells) {
        $c = $wb.Worksheets.Item($rc[0]).Range($rc[1])
        if (-not $c.HasFormula) { $res.problems += "key cell '$($rc[0])'!$($rc[1]) is not a formula after open (removed by Excel repair?)" }
      }
      # (3) recalculate
      $xl.CalculateFull()
      # (4) error values
      foreach ($ws in $wb.Worksheets) {
        try { $errs = $ws.UsedRange.SpecialCells(-4123, 16); $res.problems += "error values on '$($ws.Name)': $($errs.Address(0,0))" } catch {}
      }
      # (5) Python reference comparison
      foreach ($k in $e.checks) {
        $v = $wb.Worksheets.Item($k.sheet).Range($k.cell).Value2
        $ok = $false
        if ($k.expected -is [string]) { $ok = ("$v" -eq $k.expected) }
        else { try { $d = [double]$v; $x = [double]$k.expected; $ok = ([math]::Abs($d - $x) -le [math]::Max(1e-6, $RelTol * [math]::Abs($x))) } catch { $ok = $false } }
        $res.checks += [ordered]@{ label = $k.label; cell = "$($k.sheet)!$($k.cell)"; excel = $v; python = $k.expected; pass = $ok }
        if (-not $ok) { $res.problems += "check failed: $($k.label) (Excel '$v' vs Python '$($k.expected)')" }
      }
      # (6) Gantt displayed fills
      if ($e.PSObject.Properties.Name -contains "gantt") {
        $g = $e.gantt; $ws = $wb.Worksheets.Item($g.sheet)
        $bar = 0; $crit = 0; $mile = 0
        for ($r = $g.rows[0]; $r -le $g.rows[1]; $r++) {
          for ($c = $g.first_col; $c -lt ($g.first_col + $g.ncol); $c++) {
            $col = $ws.Cells.Item($r, $c).DisplayFormat.Interior.Color
            if ($col -eq $C_BAR) { $bar++ } elseif ($col -eq $C_CRIT) { $crit++ } elseif ($col -eq $C_MILE) { $mile++ }
          }
        }
        $res.gantt_displayed_cells = [ordered]@{ bar = $bar; critical = $crit; milestone = $mile }
        if ($bar -eq 0 -or $crit -eq 0 -or $mile -eq 0) { $res.problems += "Gantt not rendered by Excel (bar=$bar critical=$crit milestone=$mile)" }
      }
    } finally { if ($wb) { $wb.Close($false); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($wb) } }
    if ($res.problems.Count -gt 0) { $res.status = "FAIL" }
    $report.workbooks[$fn] = $res
    Write-Host ("{0,-42} {1}  ({2} problems)" -f $fn, $res.status, $res.problems.Count)
  }
} finally {
  if ($xl) { $xl.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($xl) }
  [GC]::Collect(); [GC]::WaitForPendingFinalizers()
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
$report.overall = if (@($report.workbooks.Values | Where-Object { $_.status -ne "PASS" }).Count -eq 0) { "PASS" } else { "FAIL" }
$out = Join-Path $Root "outputs\econ\excel_native_validation.json"
$report | ConvertTo-Json -Depth 8 | Set-Content $out -Encoding UTF8
Write-Host "Native Excel validation: $($report.overall)  ->  $out"
if ($report.overall -ne "PASS") { exit 1 }
