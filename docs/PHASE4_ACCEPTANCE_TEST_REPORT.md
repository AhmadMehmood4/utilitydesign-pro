# Phase 4 acceptance test report

## Environment

| Item | Detail |
|---|---|
| Date | 2026-11-26 |
| Platform | Linux sandbox, Python 3.13 |
| Calculation engine | LibreOffice headless (Layer 2) |
| Browser | Headless Google Chrome via Playwright, for the screenshots and the interactive A630 test |
| Not available | Microsoft Excel, Windows, PowerShell, QGIS, AutoCAD |

## Status definitions

| Status | Meaning |
|---|---|
| **PASS** | Executed here; the expected result was observed |
| **FAIL** | Executed here; the expected result was not observed |
| **SKIPPED** | Not executed |
| **UNVERIFIED** | Depends on software that is not available here (Excel, Windows); a script or manual procedure is provided |

## Automated test suite

`python -m pytest -q --junitxml outputs/test_results_phase4.xml`: **232 passed, 0 failed, 0 errors, 0 skipped**, in 167 s (final run after all code changes; an earlier run gave 164 s).

| Group | Tests | Result |
|---|---|---|
| Phase 1–3 suites (unchanged) | 153 | 153 passed |
| `test_phase4_workbooks.py` | 29 | 29 passed |
| `test_phase4_app.py` (incl. 2 `slow`) | 50 | 50 passed |

The 153 Phase 1–3 test files were not modified (`git diff -- tests/` shows only additions). On Windows the earlier 153 took 135 s. The new suite was not run on Windows: **UNVERIFIED**.

**Engineering outputs preserved.** After the Phase 4 rebuild, the only manifest entries that changed are the three workbooks and the workbook-validation JSON files. Every engineering table, schedule, GIS, CAD and economics result file has an identical SHA-256, and `econ_results.json` is unchanged.

## Acceptance tests

The A–I list below is grouped by subject, and each item states exactly what was executed.

| ID | Subject | Method | Result |
|---|---|---|---|
| A | WB2 opens without repair; names and formulas retained | Layer 1 (names N1–N5, formulas F1–F5, 4,794 formulas, 0 issues). The Phase 3 file FAILs Layer 1 on name `R` and 187 formulas | **PASS (structural)** / **UNVERIFIED in Excel** |
| B | WB2 PVs, ranking, preferred ALT-C, RECONCILED, chart populated | LibreOffice recalculation compared with Python: all 8 PVs equal the required values to the dollar; preferred ALT-C; RECONCILED; chart series refer to existing ranges (G1) | **PASS** |
| B2 | WB2 recalculates when inputs change and restores | LibreOffice with changed inputs: discount 7 %, horizon 25, BESS life 10, BESS replacement change 0, tie 0 (→ STAGED BESS 2/4), CAP_FDR ×1.2. Each matches an independent Python run; check NOT RECONCILED; baseline restores | **PASS** |
| C | WB3 Gantt: bars, critical, milestones, dynamic horizon | Layer 1 C1 (bgColor present); cell codes 1/2/3 from formulas; horizon 208 weeks; B3 "Timeline OK: 135 of 208 weeks shown" | **PASS (values)** / colours **UNVERIFIED in Excel** |
| D | A630 52 → 62 | WB3 (LibreOffice): C34 135 → 145, M3 127 → 137, NOT RECONCILED, +5 Gantt columns. App (service and browser): 145 weeks / week 137 / 2029-10-15 / float 268. Restore → 135 / 127 / 2029-08-06 / 278 | **PASS** |
| E | WB1 G15 20,000 → 25,000 | LibreOffice: CAD unit cost equals Python with `cost_overrides`; +739,521 on all alternatives; NOT RECONCILED. App engine: +739,521 | **PASS** |
| F | Budget discrepancy bridge | WB3 bridge 33,456,218 − 1,853,519 = 31,602,699, `BRIDGE OK`; definitions present; app shows the same bridge | **PASS** |
| G | Layered validation reports truthfully | `workbook_validation.json`: structural PASS, LibreOffice PASS, native_excel UNVERIFIED, excel_compatibility UNVERIFIED. Tests check that SKIPPED or UNVERIFIED never becomes PASS | **PASS** |
| G2 | Native Excel COM script | `scripts/validate_excel_native.ps1` written, not executed (no Excel or PowerShell here) | **UNVERIFIED** |
| H | App starts without a build; all pages work; baseline immediately usable | AppTest: 11 pages × (Baseline, span38), no exceptions. Startup test: no lock or state change. Real server: ready in 1.3 s; headless Chrome renders all 11 pages with 0 exception boxes; first page interactive in 4.5 s | **PASS** |
| I | Experiments: create, run, isolate, refuse duplicates and failures | span38 (full mode, via the app runner): success in 109 s, 61 poles, max span 37.58 m, isolation PASS on 146 files. Tests: econ experiment (7 %) and quick span38 experiment end to end; name and traversal rejection (12 cases); no overwrite; lock refusal; stale lock → failed; corrupt config → failed and not selectable | **PASS** |
| — | `scripts/launch_app.ps1`, `run_tests.ps1 -Fast`, updated `setup_windows.ps1` | Not executed (no PowerShell) | **UNVERIFIED** |
| — | Manual Windows checks (`MANUAL_ACCEPTANCE_TESTS_PHASE4.md`) | To be run by the user | **NOT RUN** |

## Engineering sensitivity tests (executed through the app services, same engine)

| Sensitivity | Expected behaviour | Result |
|---|---|---|
| Span (max 45 → 38 m) | Spans ≤ 38 m, 61 poles; baseline still 53 | PASS |
| Demand growth (3 %/yr) | ALT-C PV increases | PASS |
| BESS calendar life 10 yr | Staged-BESS PV increases; ALT-C unchanged | PASS |
| Transformer unit cost 25,000 USD | +739,521 on ALT-A2 and ALT-C | PASS |
| Discount rate 2 % / 7 % | ALT-C PV above / below baseline | PASS |
| Tie band 0 % / 5 % | STAGED BESS 2/4 / ALT-C | PASS |
| Procurement A630 52 → 62 | 145 weeks, M3 137, 2029-10-15; restore | PASS |
| Monte Carlo seed | Same seed → identical percentiles | PASS |
