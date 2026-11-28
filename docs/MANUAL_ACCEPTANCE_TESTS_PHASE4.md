# Phase 4 focused manual tests (Windows)

Record PASS / FAIL / NOT RUN for each test. Expected values are the baseline (design basis rev B, economics rev C, tie band 5 %).

## A. Excel workbooks (desktop Excel)

| # | Action | Expected |
|---|---|---|
| A1 | Open `excel\UDP_Lifecycle_Economic_Analysis.xlsx` | **No** "We found a problem…" / Removed Records prompt |
| A2 | Open 09 LCC Comparison and check the PVs (CAD) | REF 18,180,698; ALT-A2 18,532,978; ALT-C 30,044,041; STAGED 1/4 31,682,091; STAGED 1.5/4 30,918,812; STAGED 1.5/6 31,662,281; STAGED 2/4 29,807,096; STAGED 2/8 31,502,988. Preferred ALT-C, check RECONCILED, chart populated |
| A3 | 01 Assumptions: set DISC_RATE (B6) from 4.3 % to 7 % | PVs fall, check NOT RECONCILED. Restore 4.3 % → values return, RECONCILED |
| A4 | 01 Assumptions: set TIE (B33) to 0 % | Preferred = STAGED BESS 2/4. Restore 5 % → ALT-C |
| A5 | Open `UDP_Project_Planning.xlsx` → 03 Gantt | Blue bars, red critical-path bars, amber milestone cells. B3 reads "Timeline OK: 135 of 208 weeks shown" |
| A6 | 02 Schedule: set C25 (A630) 52 → 62 | C34 = 145, G31 = 137, completion 2029-10-15, float 268, check NOT RECONCILED. The Gantt bars extend with no clipping. Restore 52 → 135 / 127 / RECONCILED |
| A7 | 14 Cost-Schedule Control | Bridge 33,456,218 − 1,853,519 = 31,602,699; B9 "BRIDGE OK". EVM cells show "no data" |
| A8 | `UDP_Engineering_Cost_Estimate.xlsx`: set G15 (TX-1PH-PAD) to 25,000 | CAD unit cost 34,933; all four alternatives +739,521; reconciliation NOT RECONCILED. Restore → RECONCILED |
| A9 | `powershell -ExecutionPolicy Bypass -File scripts\validate_excel_native.ps1` | Exit 0; `outputs\econ\excel_native_validation.json` overall PASS. No EXCEL.EXE left running (Task Manager) |

## B. Application

| # | Action | Expected |
|---|---|---|
| B1 | `scripts\launch_app.ps1` | Prints the URL and the browser opens. No build starts (no new folders or locks under `experiments\`) |
| B2 | Visit all 11 pages with result set Baseline | No red exception boxes |
| B3 | Overview | ALT-C; F-12 346.8 A (105.3 %); 2035; $33.46 M; $30.04 M; 135 weeks; 53 / 52 poles/spans; 430 homes |
| B4 | Rename `outputs\tables\p2_feeders.csv` temporarily, then open Electrical | Error naming the missing file; no sample data. Restore the file |
| B5 | Design: max span 10 m | Range error; cannot create an experiment |
| B6 | Experiments: create "demo-disc7" (discount rate 7 %, Economics), Run, Refresh | Status running → success; isolation PASS; result set "demo-disc7" selectable; ALT-C PV < 30.04 M |
| B7 | Press Run again on "demo-disc7"; try to create "demo-disc7" again; try the name "../x" | All three refused with a message |
| B8 | Planning: A630 → 62 | 145 / week 137 / 2029-10-15 / float 268. Restore baseline durations → 135 / 127 |
| B9 | Sensitivity → Re-run analysis: tie band 0 % | STAGED BESS 2/4 preferred; baseline files unchanged |
| B10 | Deliverables: Generate report → Download HTML | Opens in a browser; 11 sections; values match the Overview |
| B11 | Assumptions & validation → Validation status | Layer 1 PASS, Layer 2 PASS, native Excel UNVERIFIED (or PASS after A9 plus `python -m udp.build --only econ`) |

## C. Regression

| # | Action | Expected |
|---|---|---|
| C1 | `scripts\run_tests.ps1` | All tests pass (Phase 1–3 tests unchanged) |
| C2 | `scripts\run_tests.ps1 -Fast` | Same, without the 2 slow experiment tests |
