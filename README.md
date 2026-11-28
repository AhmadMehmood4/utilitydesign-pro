# UtilityDesign Pro: Cedar Ridge 27.6 kV distribution extension

A preliminary utility engineering design and system study for a **hypothetical** Ontario community. The new load connects at the end of an existing 27.6 kV feeder. The project follows a consulting workflow: design basis → asset model → overhead mechanics → power-flow, short-circuit and DER studies → alternatives → schedules → GIS → CAD → verification.

> **Educational, preliminary and hypothetical.** The site, feeders F-12 and F-14, the loads and every electrical asset are fictitious. Coordinates use a local site grid (a projected CRS with a notional origin, see `docs/qgis_crs_resolution.md`), not a real location. CSA values that are behind paywalls are replaced by clearly labelled PROXIES or PLACEHOLDERS, and no standards compliance is claimed. **PRELIMINARY ENGINEERING DESIGN — NOT FOR CONSTRUCTION.** No professional engineer has reviewed, sealed or approved this work.

## The engineering question
Can existing feeder F-12 supply the Cedar Ridge build-out (430 homes at 60% EV adoption, a plaza, a school, 8 × 150 kW DC fast chargers; about 4.1 MW) within planning limits? If not, which reinforcement works: a larger trunk (ALT-A2), 1 MW / 4 MWh BESS peak-shaving (ALT-B), or a new dedicated feeder F-14 (ALT-C)?

## Phase 4 - engineering workstation app and Phase 3 corrections (v0.4.0)
A local Streamlit + Plotly application on top of the same engineering engine (no duplicate calculations):

| # | Page | # | Page |
|---|---|---|---|
| 1 | Project overview (metrics from outputs) | 7 | Engineering economics (capital, lifecycle, decision) |
| 2 | GIS explorer (local site grid) | 8 | Sensitivity and risk (tornado, Monte Carlo, re-runs, MCDA) |
| 3 | Electrical analysis | 9 | Project planning (CPM re-run, interactive Gantt, cost-schedule control) |
| 4 | Mechanical analysis | 10 | Deliverables and generated summary report |
| 5 | Design configuration (41 validated inputs) | 11 | Assumptions, provenance and validation status |
| 6 | Experiments (isolated background builds) | | |

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1   # once
powershell -ExecutionPolicy Bypass -File scripts\launch_app.ps1      # http://localhost:8501 - opening it never starts a build
```

**Phase 3 workbook corrections.** The WB2 repair prompt was caused by the reserved defined name `R`; the blank Gantt by conditional-format fills without bgColor. Gantt clipping at week 140 is fixed, and the WB1 vs WB3 budget difference ($1,853,519 = N4 phase-2 works) now has a labelled bridge. Excel validation is now three-layer:

| Layer | Status |
|---|---|
| Structural (OOXML) | PASS |
| LibreOffice recalculation | PASS |
| Native Excel | **UNVERIFIED** (run `scripts\validate_excel_native.ps1` on Windows) |

Docs: [Phase 4 technical report](docs/PHASE4_TECHNICAL_REPORT.md) · [Phase 3 correction report](docs/PHASE3_CORRECTION_REPORT.md) · [Acceptance test report](docs/PHASE4_ACCEPTANCE_TEST_REPORT.md) · [Demo guide](docs/DEMO_GUIDE.md) · [Phase 4 manual tests](docs/MANUAL_ACCEPTANCE_TESTS_PHASE4.md)

## Phase 3 results - economics and project planning (`python -m udp.build --only econ`)
| Finding | Value |
|---|---|
| Can F-12 take Cedar Ridge? | **No** - F-12 exceeds the assumed planning limit from **2035** (analysis year 8) |
| ALT-A / ALT-A2 | Cheapest (PV $18.2 M / $18.5 M) but **INFEASIBLE** (gate G1) - not eligible |
| ALT-B as designed (1 MW / 4 MWh) | With one 0.5 MW PCS block out it defers the feeder only ~1 year; every BESS option still needs F-14 later |
| **Preferred: ALT-C (new F-14)** | PV **$30.0 M** (real 2026 CAD, 4.3%, 30 yr); incremental capex $17.6 M base ($9.7-25.4 M) |
| Closest alternative | Staged 2 MW / 4 MWh BESS → F-14 in 2041: PV $29.8 M (−0.8%), conditionally feasible; Monte Carlo P(ALT-C cheaper) = 52% |
| Excel | 3 formula-driven workbooks (8,903 formulas), recalculated by LibreOffice and reconciled with Python. Phase 3 reported PASS, but Excel found defects; corrected in Phase 4 (see above) |
| Tests (Phase 3) | 153 passed (115 Phase 1-2 + 38 Phase 3); Phase 4 adds workbook and app tests |

Phase 3 docs: [Phase 3 summary](docs/PHASE3_SUMMARY.md) · [Decision memo](docs/decision_memo.md) · [Estimate basis](docs/estimate_basis.md) · [Engineering proposal](docs/engineering_proposal.md) · [Coordination templates](docs/coordination_templates.md) · [QGIS CRS resolution](docs/qgis_crs_resolution.md) · [Layout & CAD corrections](docs/layout_and_cad_corrections_phase3.md) · [Phase 3 manual tests](docs/MANUAL_ACCEPTANCE_TESTS_PHASE3.md)

Workbooks: `excel/UDP_Engineering_Cost_Estimate.xlsx`, `excel/UDP_Lifecycle_Economic_Analysis.xlsx`, `excel/UDP_Project_Planning.xlsx`. Results: `outputs/econ/`. Figures: `outputs/figures/p3_*.png`.

## Phase 2 results (`python -m udp.build`)
| Finding | Value |
|---|---|
| F-12 head current at build-out (S2) | **346.8 A = 105.3% of the 329.5 A planning limit**. The limit is an ASSUMED criterion (50% of the 659 A conductor ampacity), not a breaker rating. |
| Primary voltage, S2 | Minimum 0.988 pu: voltage is not the binding constraint |
| ALT-A2 (477 kcmil trunk) | No effect on F-12 head loading (346.8 A) |
| ALT-B (1 MW / 4 MWh BESS) | Holds the limit with a 7.0 A margin over 5 peak days. **Fails** with the battery unavailable (−13.0 A), one power-conversion unit out (−2.9 A), or 2%/yr growth (−6.1 A). Power, not energy, binds. |
| ALT-C (new F-14) | F-12 253.5 A (76.9%), F-14 89.8 A (27.2%) |
| PV at light load (S4) | Cedar Ridge **net export −1.19 MW at SP**; F-12 at the TS still imports +1.81 MW |
| Overhead | 53 poles, 52 spans, 2 tension sections (ruling spans 42.2 / 42.4 m). Stringing governed by the −40 °C limit. Maximum 75 °C sag 0.87 m. Minimum clearance margin 3.36 m (neutral) against a 6.0 m PLACEHOLDER. |
| Poles | 6 strain or angle poles flagged; 12 preliminary guys. Tangent maximum utilization 0.52 (screening only). |

## Deliverables
| Deliverable | Location |
|---|---|
| Engineering core and studies | `src/udp/` (`assets`, `mechanics`, `network`, `studies2`, `bess`, `schedules`) |
| Design basis (single source of truth) | `data/inputs/design_basis.json`, `data/references/conductors_southwire.json` |
| GeoPackage with engineering attributes | `gis/cedar_ridge_engineering.gpkg` (21 layers and tables) |
| Styled QGIS project and 8 A3 layouts | `gis/cedar_ridge_phase2.qgz`, `gis/layouts_pdf/` (built by `gis/build_qgis_project.py`) |
| DXF drawing package (16 sheets) and PDFs | `cad/dxf/`, `cad/pdf/`, `cad/drawing_register.csv` |
| Schedules and material take-off | `outputs/schedules/*.csv`, `UDP_Asset_Schedules.xlsx` |
| Study tables and figures | `outputs/tables/p2_*.csv`, `outputs/figures/p2_*.png`, `outputs/phase2_results.json` |
| Registers and documentation | `docs/` (see below) |
| Tests | `tests/` (pytest), `gis/verify_qgis_project.py` |

Docs: [Phase 2 summary](docs/PHASE2_SUMMARY.md) · [Change log](docs/CHANGELOG.md) · [Electrical studies](docs/electrical_studies_phase2.md) · [BESS feasibility](docs/bess_feasibility.md) · [Mechanical methods](docs/mechanical_methods.md) · [Parameter propagation](docs/parameter_propagation.md) · [Limitations](docs/design_limitations.md) · [Windows setup](docs/WINDOWS_SETUP.md) · [Manual acceptance tests](docs/MANUAL_ACCEPTANCE_TESTS.md) · [Test execution report](docs/test_execution_report.md) · [CAD standards](docs/cad_standards.md) · registers (`docs/*_register.csv`, `docs/design_change_log.csv`).

## Quick start (Windows PowerShell)
```powershell
py -3 -m venv .venv; .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt; python -m pip install -e .
python -m pytest -q                                   # automated tests (-m "not slow" skips 2 build tests)
streamlit run src\udp\app\main.py                    # Phase 4 app (or scripts\launch_app.ps1)
python -m udp.build                                   # stage 1: all engineering outputs incl. economics + workbooks
python -m udp.build --only econ                       # economics + workbooks only (no re-simulation)
powershell -ExecutionPolicy Bypass -File scripts\build_stage2_qgis.ps1   # stage 2: QGIS project + layouts
```
Linux/macOS: the same commands, using `source .venv/bin/activate`. Stage 2: `QT_QPA_PLATFORM=offscreen python3 gis/build_qgis_project.py` with a Python that has PyQGIS.

## Repository layout
```
data/inputs/        design_basis.json (rev B), design_basis_phase1_frozen.json (rev A), profiles.json
data/references/    conductors_southwire.json (sourced), conductors_phase1_typical.json (legacy)
src/udp/            engineering package (+ cad/ drawing generator)
gis/                GeoPackage, QGIS project builder/verifier, layouts_pdf/  (cedar_ridge.gpkg = frozen Phase 1 file)
cad/                dxf/, pdf/, drawing_register.csv
outputs/            tables/, figures/, schedules/, *.json, MANIFEST.txt, test results
docs/               engineering documentation and registers
scripts/            PowerShell build/setup scripts, baseline and attribution utilities
tests/              pytest suite (+ baseline/)
excel/              formula-driven workbooks WB1-WB3
src/udp/app/        Phase 4 application (main.py, views/, services/, runner.py)
experiments/        isolated experiment builds (span38 example)
```
