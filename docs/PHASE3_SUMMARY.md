# Phase 3 summary - engineering economics, decision and project planning (Rev C)

**Hypothetical, preliminary, educational.** Engineering results are read from the Phase 2 models; no calculation, test or software run is reported unless it was executed (see `test_execution_report.md`).

## Core answer
F-12 **cannot** accommodate Cedar Ridge to build-out: with the development on F-12 the feeder-head current passes the assumed 329.5 A planning limit in **2035** (analysis year 8) and reaches 346.8 A (105.3%) in year 10. **Preferred: ALT-C, a new dedicated feeder F-14**, in service before winter 2035 - subject to confirming a TS feeder position and the F-14 route.

## Phase 2 corrections (summary)
* **CRS** - root cause and permanent fix in `qgis_crs_resolution.md` (local TM, notional origin, coordinates unchanged; 0 transform messages on QGIS 3.34.4 / 3.44.14; not run on 3.44.15).
* **Layouts** - custom legends that survive save/reload, zoned layouts, fitted extents; 8/8 pass QA (`layout_and_cad_corrections_phase3.md`).
* **CAD** - composition check on all 16 sheets; seven sheets corrected; text-display explanation and SHX option.
* **Build** - stage progress and timings, `--only/--verbose/--profile`, experiments in `experiments/<name>/` with baseline protection, memoised BESS power flows (identical results).

## Alternatives, gates and lifecycle cost
| Strategy | Gate status | Capital (base, incremental) | PV lifecycle cost |
|---|---|---:|---:|
| REF / ALT-A | INFEASIBLE (G1) | $0 | $18.18 M |
| ALT-A2 | INFEASIBLE (G1) | $0.30 M | $18.53 M |
| **ALT-C** | **FEASIBLE** (dependencies D1, D2) | **$17.64 M** | **$30.04 M** |
| Staged BESS 1/4 (original ALT-B) → F-14 2036 | conditional | $4.44 M + F-14 | $31.68 M |
| Staged BESS 1.5/4 → F-14 2038 | conditional | $5.04 M + F-14 | $30.92 M |
| Staged BESS 1.5/6 → F-14 2038 | conditional | $6.38 M + F-14 | $31.66 M |
| Staged BESS 2/4 → F-14 2041 | conditional | $5.58 M + F-14 | $29.81 M |
| Staged BESS 2/8 → F-14 2041 | conditional | $8.27 M + F-14 | $31.50 M |

Common development capital (all strategies): $13.96 M (year 0) + $1.85 M (N4). Real 2026 CAD, excl. HST, 4.3% real, 30 years.

**Preferred = ALT-C**, by the pre-set rule: staged 2/4 is 0.8% cheaper (inside the estimate uncertainty; Monte Carlo P(ALT-C cheaper) 52%) but only conditionally feasible (complete BESS outage → F-12 above limit), so the unconditionally feasible ALT-C is preferred. With a zero tie band staged 2/4 would be chosen - stated openly in `decision_memo.md`.

## Other findings
* ALT-B as designed (1 MW / 4 MWh) meets the year-10 peak with all PCS blocks but not with one 0.5 MW block out; as a stand-alone solution it defers F-14 about one year. 2 MW options last to 2040: in 2041 the N-1 power gate fails (1.66 MW needed vs 1.5 MW) and 4 MWh is also exceeded (4.7 MWh needed).
* Analytic BESS gate = hourly power-flow simulation on 16/16 sizing points.
* ALT-C: ~240 A (≈10.9 MW) spare on F-14 at year 10, 93 A relieved on F-12, lower losses; $1.18 M capex per MW of F-14 planning capacity.
* Background growth: even with ALT-C, F-12's own load reaches its limit around 2055 - F-14's spare capacity via the SW-SP tie is the natural relief.
* Drivers (tornado): load growth, F-14 capital, route length, BESS cost, planning limit. Break-even: BESS cost ×1.07, F-14 cost ×0.94, real discount rate 3.7%, BESS redeploy factor 0.33.
* Schedule: 135 weeks on the critical path (TS breaker procurement and P&C drive it); starting 2027 leaves margin before 2035.

## Deliverables
WB1 `excel/UDP_Engineering_Cost_Estimate.xlsx` (15 sheets), WB2 `excel/UDP_Lifecycle_Economic_Analysis.xlsx` (23 sheets incl. 8 cash-flow sheets), WB3 `excel/UDP_Project_Planning.xlsx` (16 sheets); `outputs/econ/*` (library, BOM, CAPEX, cash flows, LCC, gates, tornado, two-way, break-even, Monte Carlo samples, MCDA, CPM, risk register, results JSON, Excel validation); figures `outputs/figures/p3_fig01..05`; docs listed in the README.

## Limitations
Unit costs are mostly US utility planning estimates converted to CAD plus illustrative allowances; F-14 route length, TS feeder-position cost and the 50% planning limit are assumptions; escalation index is illustrative (StatCan EUCPI discontinued in 2017); BESS costs scaled from utility-scale references; balanced (not unbalanced) power flow; no protection study; no CSA compliance claimed.

## Recommended next tests
Open the QGIS project on 3.44.15 and run `scripts\diagnose_qgis.ps1`; open the corrected DXFs in AutoCAD (E-001, E-004, E-008-S2); open the workbooks in Excel 365 and confirm the RECONCILED checks; run the span-38 experiment and the econ-only build (Tests A-E in `MANUAL_ACCEPTANCE_TESTS_PHASE3.md`).
