# Test execution report: Phase 3 (2026-11-26)

## Environment (developer side)
Linux, Python 3.13.18 (same pinned packages); PyQGIS **3.34.4** (Ubuntu) and **3.44.14** (conda-forge) headless; LibreOffice (headless) for workbook recalculation. **Not available:** Windows, QGIS 3.44.15, AutoCAD, Microsoft Excel.

## Automated tests
`python -m pytest -q`: **153 passed, 0 failed, 0 skipped** (58.8 s) - the 115 Phase 1-2 tests unchanged plus 38 new Phase 3 tests. JUnit: `outputs/test_results_phase3.xml`.

| File | Tests | Covers |
|---|---|---|
| test_phase3_econ.py | 27 | cost-database fields/classification/URLs; library low<=base<=high; BOM traceability to schedules (53 poles, span km, transformer counts, MEMO rows); no double counting; indirects only on rates without overheads; capex ordering; 45→38 m propagation (61 poles, +8 structures); forecast = Phase 2 at year 10; BESS analytic gate = hourly simulation (16/16); original ALT-B preserved; PCS N-1 limits deferral; discounting year 0, PV, EAC, nominal = real; PV components; ALT-C lower losses; gates reject ALT-A although cheapest; decision tie-band behaviour; cost change without power-flow re-solve; break-even is a real crossing; Monte Carlo reproducible; MCDA weights and gates; CPM and RACI; workbooks without macros/external links, fullCalcOnLoad, >300 formulas; WB1 sheet list; LibreOffice recalculation = Python |
| test_phase3_corrections.py | 11 | site CRS projected/metres/hypothetical and round-trip; GeoPackage CRS and unchanged coordinates; QGIS layout QA (8 layouts); saved .qgz has no ENGCRS; CAD composition 16/16; composition check catches planted errors; configurable CAD font; experiment baseline protection; unknown stage rejected; progress reporter; BESS cache identical |

During development the new tests found and led to fixes for: a RACI row without an Accountable role; MEMO-row filter in the BOM test; span-rounding tolerance in the propagation test.

## QGIS (headless)
`gis/build_qgis_project.py` + `gis/verify_qgis_project.py` on **3.44.14** and **3.34.4**: project written, 8/8 layouts exported from the reloaded project, layout QA PASSED, **verify RESULT: ALL PASS** (incl. canvas zoomToFullExtent, legends restricted), **0** transform/EPSG:4326 messages. The 8 PDFs were rendered to PNG and inspected.

## CAD
16 sheets regenerated; composition check 16/16 PASS (`cad/composition_qa.json`); E-001, E-004, E-006, E-007, E-008-S2, E-009, E-013 inspected as rendered PDFs. Not opened in AutoCAD.

## Excel
Three workbooks (899 + 4,794 + 1,309 formulas) recalculated by LibreOffice headless: **0 formula errors**; WB1 totals, WB2 PVs (8 strategies), preferred strategy, need year, BESS last years, WB3 CPM duration/flags and RACI check all equal the Python values (relative tolerance 1e-6) - `outputs/econ/excel_validation.json`. `scripts/sync_workbooks.py`: ALL IN SYNC. Not opened in Microsoft Excel.

## Builds
Full stage-1 build 104 s (BUILD SUCCESS); `--only econ` ~31 s; experiment span38 (`--quick --no-cad`): 61 poles, 60 spans, baseline untouched.

---

# (Previous) Test execution report: Phase 2 (2026-11-25)

Only tests that were actually executed are reported here. Machine-readable result: `outputs/test_results_phase2.xml` (JUnit).

## Environment (developer side)
- Linux; Python 3.13.18; numpy 2.4.6, pandas 2.3.3, pandapower 3.5.6, geopandas 1.2.0, ezdxf 1.4.5, pytest 9.1.1 (see `requirements.txt`).
- PyQGIS: QGIS **3.34.4-Prizren** (Ubuntu package), Python 3.12, headless (`QT_QPA_PLATFORM=offscreen`).
- **Not available:** Windows, QGIS 3.44.15, AutoCAD. Those checks are in `MANUAL_ACCEPTANCE_TESTS.md`.

## 1. Phase 1 tests: rerun before any Phase 2 change
`pytest`: **60 passed** (11.8 s). This confirmed the Phase 1 repository was intact.

## 2. Phase 1 tests after the Phase 2 input corrections
- 49 of the 60 passed unchanged (`test_electrical`, `test_sag_tension`, `test_poles_gis`, `test_powerflow_validation`).
- The 11 tests in `test_regression.py` **failed as expected**: they compared against the Phase 1 numerical baseline, and the conductor data, UG lengths and DER transformers changed on purpose (`CHANGELOG.md` C1–C3; attribution in `outputs/tables/p2_change_attribution.csv`).
- Resolution: `test_legacy_phase1.py` runs the **Phase 2 code with the frozen Phase 1 inputs** and reproduces the Phase 1 baseline (10 scenarios to within 1e-6 relative, plus the sag-tension values). `test_regression.py` now guards the Phase 2 baseline.

## 3. Final full run (after the final `python -m udp.build`)
**115 passed, 0 failed, 0 errors, 0 skipped** (37.3 s).

| File | Tests | Origin | Covers |
|---|---|---|---|
| test_electrical.py | 12 | Phase 1 (unchanged) | Current, voltage drop vs exact phasor, losses, transformer sizing, invalid inputs |
| test_sag_tension.py | 23 | Phase 1 (unchanged) | Catenary/parabola identities, change of state (two methods), ice/wind loads, tension limits |
| test_poles_gis.py | 7 | Phase 1 (unchanged) | Pole placement, angles, pole capacity, Phase 1 GIS geometry |
| test_powerflow_validation.py | 7 | Phase 1 (unchanged) | pandapower vs hand calculation (voltage drop, losses, faults), power balance, scenario behaviour |
| test_regression.py | 11 | Phase 1 file, re-pointed to the Phase 2 baseline | Feeder results for all 10 scenarios; mechanics baseline |
| test_legacy_phase1.py | 11 | New | Phase 2 code reproduces the Phase 1 baseline exactly |
| test_phase2_gis.py | 17 | New | GeoPackage validity, layers and geometry types, unique IDs, counts (53/52/430/73), coordinates vs asset model, span lengths, areas (m²), CRS, electrical results mapping, QGIS project file (relative paths, CRS, 8 layouts) |
| test_phase2_cad.py | 9 | New | DXF parse and audit, layers, units, title-block text, pole coordinates, span dimensions vs calculations, SLD topology vs network (both directions), ratings, profile curves, schedule drawing, detail dimensions |
| test_phase2_engineering.py | 18 | New | Inclined catenary, span vs section tension, tangent/angle/dead-end loads vs hand calculation, guying logic, terrain sensitivity, per-feeder ALT-C balance, sign conventions, transformer loading, parameter propagation (span, conductor, DER, kVA, planning limit), invalid inputs, strict JSON, BESS SOC/energy bookkeeping |

## 4. QGIS (headless, 3.34.4)
- `gis/build_qgis_project.py`: project written; **8/8 layouts exported to PDF (Success)**.
- `gis/verify_qgis_project.py` on the saved `.qgz`, in a fresh session: **ALL PASS** (11 checks: CRS valid, local grid, metres, ellipsoid NONE, all 26 layers valid, 24 spatial layers on the project CRS, 8 layouts, relative paths, span T001–T002 measured 42.857 m = engineering value, no "No transform" / EPSG:4326 messages).
- Repeated after copying `gis/` to another directory: **ALL PASS** (portability).
- Observed during development and fixed: `setSubsetString` invalidated the CRS of layers loaded afterwards; the attribute-table layout item crashed. Both workarounds are documented in `CHANGELOG.md`.
- **Open observation:** each time the saved project is loaded, QGIS 3.34 logs one message: "Cannot create transform between  and : Unknown error (code 4096)". Both CRS names in it are **empty**. It is not the "No transform available between Cedar Ridge Site Grid and EPSG:4326" error you reported. All spatial layers still share the valid project CRS, and the verification checks pass. Its origin was **not identified**: a project containing only the attribute table, or only one spatial layer, does not reproduce it. The likely sources are a layout item (map, scale bar or picture) initialising before its CRS is set. `verify_qgis_project.py` prints it as a NOTE. Please report whether it appears on 3.44.15 (OI-13).

## 5. Visual review
Rendered to PNG and inspected: see `review_and_qa_checklists.md` Q9. Defects found and fixed during review: the E-008 layout (vertical scale changed to 1:100 and the data table moved), the E-013 overlap with the title block, dimension text ×100 (DIMLFAC), E-010/E-011 overlapping the title area, the GIS-L01 legend overflow, the L03 extent, and the BESS figure legend.

## 6. Not executed
Windows install, QGIS 3.44.15, AutoCAD open/AUDIT/plot, and any independent human checker review.
