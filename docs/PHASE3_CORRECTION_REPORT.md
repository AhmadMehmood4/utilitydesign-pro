# Phase 3 correction report (Phase 4, rev D)

The Phase 3 workbooks were reported as validated, but three defects only showed up when the workbooks were opened in desktop Excel on Windows. This report covers the six items raised in the Phase 4 request. For each one it gives the root cause, the fix (always in the generator code, never by hand-editing an XLSX), and the test that now guards against it.

The Phase 3 workbooks are kept unchanged in `tests/fixtures/phase3_defective/` as regression fixtures. Layer 1 must FAIL on them and PASS on the current workbooks (`tests/test_phase4_workbooks.py`).

**Status labels**

| Label | Meaning |
|---|---|
| FIXED + TESTED | The fix exists and an automated test executed it in this environment. |
| UNVERIFIED IN EXCEL | No desktop Excel was available here, so the Excel-specific behaviour has not been observed. |

## 1. Workbook corruption (WB2 "Removed Records: Named range / Formula")

| | |
|---|---|
| **Symptom** | Excel repaired `UDP_Lifecycle_Economic_Analysis.xlsx` and removed named ranges and formulas in sheets 1 and 7–12. In the repaired file, 09 LCC Comparison showed PVs of 0, `#DIV/0!` and `DIFF`. |
| **Root cause** | WB2 defined a workbook name **`R`** (the discount rate). Excel reserves `R` and `C` for R1C1 notation, so a defined name `R` is invalid. Excel deleted the name and every formula that used it. |
| **Why those sheets** | Layer 1 finds 187 formulas using `R`: 1 on `00 Executive Summary` (sheet 1) and 186 on the six cash-flow sheets `CF …` (sheets 7–12). That matches the Excel message exactly. With the CF formulas gone, every PV in 09 was 0 and the decision chain collapsed. |
| **Why Phase 3 missed it** | LibreOffice accepts `R` as a name, so the Phase 3 LibreOffice recalculation (the only check then) passed. |
| **Fix** (`src/udp/econ/workbooks.py`) | `R` → `DISC_RATE`. `T` → `STUDY_YRS` and `Y0` → `START_YEAR` were also renamed, defensively: short names that resemble cell or R1C1 references are risky. |
| **New check** (`src/udp/econ/xlvalidate.py`) | Rejects reserved names (N2), names that look like A1 or R1C1 references (N3/N4), invalid characters (N1/N5), formulas that use undefined or invalid names (F4/F5), references to missing sheets (F1), and newer functions missing the `_xlfn.` prefix (F2/F3). |
| **Result** | All 4,794 WB2 formulas are retained. |

Baseline PVs (CAD) from the live formulas, recalculated by LibreOffice and equal to Python to the dollar:

| Strategy | PV (CAD) |
|---|---:|
| REF | 18,180,698 |
| ALT-A2 | 18,532,978 |
| ALT-C | 30,044,041 |
| STAGED 1/4 | 31,682,091 |
| STAGED 1.5/4 | 30,918,812 |
| STAGED 1.5/6 | 31,662,281 |
| STAGED 2/4 | 29,807,096 |
| STAGED 2/8 | 31,502,988 |

In 09 LCC Comparison, ALT-C is preferred, the check reads RECONCILED and the chart is populated.

**Status: FIXED + TESTED.** The test recalculates with changed inputs and checks the workbook result against an independent Python run every time:

| Input change | Result |
|---|---|
| Discount rate 7 % | Workbook matches Python |
| Horizon 25 years | Workbook matches Python |
| BESS life 10 years | Workbook matches Python |
| BESS replacement-cost change 0 | Workbook matches Python |
| Tie band 0 | Preferred becomes STAGED BESS 2/4 |
| Feeder-position capital ×1.2 | Workbook matches Python |

In every case the "Python result" cell (a fixed record of the baseline build) no longer matches, so the check correctly reads NOT RECONCILED. Restoring the inputs restores the baseline values. Opening in Excel without a repair prompt is **UNVERIFIED IN EXCEL**; it is checked by `scripts/validate_excel_native.ps1`.

## 2. Decision and reconciliation logic

| | |
|---|---|
| **Problem** | The tie band in WB2 was a hard-coded constant, separate from the Python decision rule. If either changed, the workbook could silently disagree. |
| **Fix** | `economics.json` now holds `decision.tie_band` (0.05). Python (`run.py`, the sensitivity service) and the WB2 `TIE` input cell both read it. |
| **Decision rule** | Exclude INFEASIBLE strategies. Rank the rest by PV. An unconditionally feasible strategy within the tie band of the cheapest is preferred over a conditionally feasible one. |

Python results are written only to separately labelled "Python result" cells, which the check cells compare against. No live formula was replaced by a value.

**Status: FIXED + TESTED.**

## 3. Blank Gantt (WB3 03 Gantt)

| | |
|---|---|
| **Root cause** | Every conditional-format rule in the Phase 3 workbooks used a `PatternFill(fill_type="solid", start_color=…)` DXF without `bgColor`. In a differential (conditional) format, Excel paints a solid fill with the background colour. With no bgColor the bars were transparent, so the Gantt was blank. LibreOffice uses the foreground colour, which is why it looked correct there. The same defect affected every PASS/FAIL highlight in all three workbooks: Layer 1 counts 3 + 12 + 12 rules with rule C1. |
| **Fix** | `xlsx_style.cf_fill()` sets both fgColor and bgColor. All rules now use it. |
| **Gantt rebuilt** | A helper block (C = ES, D = EF, E = critical flag, F = milestone flag) links to `02 Schedule`. Each timeline cell evaluates to 0 (none), 1 (activity), 2 (critical activity) or 3 (milestone), with the number hidden by format `;;;`. Three rules colour the cells blue `2F5597`, red `C00000` and amber `FFC000`. The timeline uses 2-week columns. |
| **Status** | **Fixed + tested** (the cell values are tested; the colours themselves were not observed in Excel). The native script counts `DisplayFormat` colours per type. Observing the colours in Excel is **UNVERIFIED IN EXCEL**. |

## 4. Gantt timeline extension (silent clipping at week 140)

| | |
|---|---|
| **Problem** | The Phase 3 range was fixed at `C6:AL31` (week 140). Extending the project, for example A630 52 → 62 weeks, would have clipped bars without any warning. |
| **Fix** | The horizon is `max(208, ceil((EF + 52) / 8) × 8)` weeks, giving at least 52 weeks of headroom. Cell B3 shows `Timeline OK: N of H weeks shown`, or a red WARNING if the project ever passes the horizon. |
| **A630 regression test** | Changing A630 52 → 62: 135 → 145 weeks, M3 week 127 → 137, completion 2029-08-06 → 2029-10-15, WB3 float 278 → 268 weeks, check reads NOT RECONCILED. The Gantt shows 5 more 2-week columns of bar, and the milestone value (3) moves. |
| **Status** | FIXED + TESTED. |

## 5. Budget discrepancy (WB1 $33,456,218 vs WB3 $31,602,699)

| | |
|---|---|
| **Investigation** | The $1,853,519 difference is exactly the WB1 FUTURE allocation: the N4 phase-2 works (direct $1,278,288 + indirect $204,526 + contingency $370,704). WB1's ALT-C total includes them, because the capital-cost comparison covers the whole build-out. The WB3 control budget covers only the scheduled ALT-C project, which excludes N4 (a separate later project). Both numbers were correct, but the difference was unlabelled. |
| **Fix** | WB3 `14 Cost-Schedule Control` now opens with an explicit bridge, built from formulas, with `B9 = BRIDGE OK` when the two routes agree to within $1. It also defines six quantities and states that they are not interchangeable: undiscounted capital cost, lifecycle PV, control budget (BAC), contingency, risk-adjusted P90, and actual cost. Actual cost is "no data" (hypothetical project, never zero). EVM cells show "no data" / "n/a" when no progress is entered. The app's Planning page shows the same bridge. |
| **Status** | FIXED (bridge) + TESTED. |

The bridge:

| Step | Amount (CAD) |
|---|---:|
| WB1 ALT-C total | 33,456,218 |
| less N4 phase-2 works | −1,853,519 |
| = Project control budget (BAC) | 31,602,699 |

## 6. Validation weaknesses

| | |
|---|---|
| **Problem** | Phase 3 had one validation layer (LibreOffice recalculation). It cannot detect Excel-only failures, and it reported PASS. |
| **Fix** | Three layers. Each reports PASS / FAIL / SKIPPED / UNVERIFIED. A SKIPPED layer is never counted as a pass, and Excel compatibility stays UNVERIFIED until a native Excel report says PASS. The build fails if Layer 1 fails. |
| **Current status** | Layer 1 PASS (3 workbooks, 0 issues). Layer 2 PASS. Layer 3 **UNVERIFIED** (not executed: no Excel in this environment). |

The three layers:

| Layer | Tool | What it does |
|---|---|---|
| 1 Structural | Python, `xlvalidate.structural` | Checks ZIP/XML integrity, external links and macros, defined-name rules, formula tokens, CF DXF fills, chart references and required formula cells. |
| 2 Calculation | LibreOffice headless | Recalculates and compares with Python. Shows the formulas compute, but **does not prove Excel compatibility**. |
| 3 Native Excel | `scripts/validate_excel_native.ps1` (Windows + desktop Excel) | Works on copies in %TEMP%. Detects repair or recovery. Checks expected names and formula cells, runs CalculateFull, scans for error values, compares check cells with Python, counts Gantt colours. Writes `outputs/econ/excel_native_validation.json` and always quits Excel. Exit codes: 0 PASS, 1 FAIL, 2 SKIPPED (Excel unavailable). |

To run Layer 3 on Windows:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\validate_excel_native.ps1
python -m udp.build --only econ      # folds the native result into workbook_validation.json
```
