# Phase 2 manual acceptance tests (for you to perform on Windows)

Every expected value below comes from the Phase 2 build of 2026-11-25. Record each result as PASS or FAIL with a note, and tell me the outcome. I have not performed these tests on Windows, QGIS 3.44.15 or AutoCAD. The developer-side automated and headless results are listed in `test_execution_report.md`.

| # | Test | Application | File(s) |
|---|---|---|---|
| 1 | Dependency installation | PowerShell | `requirements.txt` |
| 2 | Automated tests | PowerShell | `tests\` |
| 3 | Result regeneration | PowerShell | `python -m udp.build --quick` |
| 4 | QGIS project opens without CRS errors | QGIS 3.44.15 | `gis\cedar_ridge_phase2.qgz` |
| 5 | Asset selection | QGIS | layer *Poles by structure type* |
| 6 | Pole and span attributes | QGIS | *Poles…*, *Span lengths (labels)* |
| 7 | Electrical loading visualisation | QGIS | group 08 |
| 8 | Mechanical loading visualisation | QGIS | group 07 |
| 9 | Guying visualisation | QGIS | group 07 |
| 10 | Distance and area measurement | QGIS | any |
| 11 | Layout export | QGIS | Layout manager |
| 12 | DXF opens | AutoCAD / LT | `cad\dxf\*.dxf` |
| 13 | CAD layer visibility | AutoCAD | `UDP-E-004.dxf` |
| 14 | Drawing dimensions and units | AutoCAD | `UDP-E-004.dxf`, `UDP-E-005.dxf` |
| 15 | SLD consistency | AutoCAD + text editor | `UDP-E-001.dxf`, `UDP-E-001_connectivity.json` |
| 16 | Schedule consistency | Excel + QGIS + AutoCAD | `UDP_Asset_Schedules.xlsx`, E-014 |
| 17 | Parameter change | Text editor + PowerShell | `design_basis.json` |
| 18 | Regeneration of deliverables | PowerShell + QGIS | stage 1 + stage 2 |

---

### 1. Dependency installation
**Do:** follow `WINDOWS_SETUP.md` §1 (or run `scripts\setup_windows.ps1`), then run `python -c "import pandapower, geopandas, ezdxf, udp; print('ok')"`.
**Expected:** `ok`. **Fail:** any ImportError. **Diagnose:** venv not activated; run `pip install -e .`; if pinned wheels are unavailable for your Python, install unpinned (see `WINDOWS_SETUP.md`) and record the versions with `pip freeze`.

### 2. Automated tests
**Do:** `python -m pytest -q`
**Expected:** all tests pass (the developer run gave 115 passed; see `test_execution_report.md`). The QGIS project test needs `gis\cedar_ridge_phase2.qgz` to exist; it does in the ZIP.
**Fail:** any failure or error. **Diagnose:** run the failing test with `-x -vv`. Small floating-point differences on Windows in the regression tests (relative tolerance 1e-6) suggest a different pandapower/numpy version; check `pip freeze` against `requirements.txt`.

### 3. Result regeneration
**Do:** `python -m udp.build --quick`, then open `outputs\tables\p2_feeders.csv`.
**Expected:** completes in under about 2 min. Row S2 / F-12: `I_head_A` = 346.84, `planning_limit_A` = 329.5, `loading_pct_of_planning_limit` = 105.26. ALT-C has two rows (F-12 253.48 A, F-14 89.77 A).
**Fail:** an exception, or values differing by more than 0.01 A. **Diagnose:** "Missing Python packages" means test 1 failed. A `DesignBasisError` means `design_basis.json` was edited with an invalid value; the message names the value.

### 4. QGIS project opens without CRS errors
**Do:** QGIS → Project → Open `gis\cedar_ridge_phase2.qgz`. Watch the message bar and View → Panels → Log Messages.
**Expected:** 10 layer groups load with no red "!" icons, no CRS-selection dialog, and no "No transform available" message. The status bar shows **Cedar Ridge Site Grid (hypothetical)**. Project → Properties → General: ellipsoid **None/Planimetric**; units **metres / square metres**.
**Note:** with QGIS 3.34, one Log Messages entry "Cannot create transform between  and " (both CRS names empty) appears on load. Record whether 3.44.15 shows it; it is tracked as OI-13 and is not treated as a failure.
**Fail:** a "No transform available … Cedar Ridge Site Grid … EPSG:4326" warning, a layer with "!", or a prompt to select a CRS. **Diagnose:** make sure `cedar_ridge_engineering.gpkg` sits next to the `.qgz`. Run `python-qgis-ltr gis\verify_qgis_project.py` (OSGeo4W Shell); every line should print PASS. If the CRS is invalid on 3.44 only, tell me the exact message.

### 5. Asset selection
**Do:** select layer *Poles by structure type* → Identify Features → click pole **T015** (at J1, X = 600, Y = 11).
**Expected:** the Identify panel opens with the pole_id T015 record.
**Fail:** nothing identified, or a different pole. **Diagnose:** zoom in; switch Identify mode to "Current layer".

### 6. Pole and span attributes
**Do:** on T015, read the fields. Then identify the span T001–T002 on *Span lengths (labels)*. That layer is turned off by default; turn it on, zoom in below 1:3500, and click the line.
**Expected T015:** structure SMALL ANGLE; deflection_deg 7.348; span_back_m 42.857; span_ahead_m 42.572; transverse_N 8981.3; utilization_unguyed 2.103; guy_required true; n_guys 1; structural_status "PRELIMINARY GUYING: 1 x guy; FURTHER STRUCTURAL ASSESSMENT REQUIRED".
**Expected S-T001-T002:** length_m 42.857; sag_HOT_m 0.7993; sag_COLD_m 0.0742; H_HEAVY_N 16803.1; pctRBS_HEAVY 26.8; min_clear_neutral_m 9.365; clear_margin_m 3.365; calc_basis mentions the "ruling-span method".
**Fail:** missing fields or different values. **Diagnose:** values from an older run mean you need to rerun stage 1 and stage 2.

### 7. Electrical loading visualisation
**Do:** in group 08, tick *Branch loading S2*, *Bus voltage S2* and *Transformer loading at build-out*.
**Expected:** every OH and UG branch is green (≤25% of ampacity; the highest is L-SP-J1 at 91.7 A, 17.3%). Bus voltages are 0.988–0.991 pu (green class). Residential padmounts are in the 80–100% class (91.4%); 3-ph units are 60–80%. Open the *Feeder results* table: S2 / F-12 shows 346.84 A against 329.5 A.
**Fail:** grey or unclassified symbols. **Diagnose:** the field `ldg_S2_pct` or `V_S2_pu` is missing, so rerun stage 1.

### 8. Mechanical loading visualisation
**Do:** tick *Pole utilization (unguyed, factored)* and *Span clearance margin vs 6.0 m PLACEHOLDER*.
**Expected:** 47 tangent poles are green or yellow-green (maximum 0.523). Six poles are red (> 1.00): T001, T015, T024, T039, B008, B015. All spans are green (margin > 1 m; minimum 3.36 m).
**Fail:** a different set of red poles. **Diagnose:** compare with `outputs\tables\p2_pole_results.csv`.

### 9. Guying visualisation
**Do:** tick *Guying screening* and *Preliminary down guys*.
**Expected:** triangles at the same six poles, labelled with guy counts: T001 3, T015 1, T024 2, T039 3, B008 1, B015 2. That is 12 dashed guy lines, each 11.44 m long, pointing away from the line pull.
**Fail:** missing guys or wrong counts. **Diagnose:** check the `n_guys` attribute.

### 10. Distance and area measurement
**Do:** Measure Line tool, with snapping to vertices on, from pole T001 to T002. Then Measure Area around subdivision N1, or read `area_m2` in its attributes.
**Expected:** **42.857 m** (Cartesian). N1 area **214,500 m²**.
**Fail:** a measurement in degrees, a value off by more than 0.01 m, or a "No transform" message. **Diagnose:** Project → Properties → General → ellipsoid must be None / Planimetric.

### 11. Layout export
**Do:** Project → Layouts → *UDP-GIS-L06* → Export as PDF.
**Expected:** an A3 sheet with the banner "PRELIMINARY ENGINEERING DESIGN — NOT FOR CONSTRUCTION", a title block, a legend, a scale bar in metres, a "GRID N (site grid +Y; not true north)" arrow, and notes. It should match `gis\layouts_pdf\UDP-GIS-L06.pdf`, which was produced with QGIS 3.34.
**Fail:** missing items or overlaps. **Diagnose:** font differences on Windows (Arial instead of DejaVu Sans) can shift text. Report any overlaps and I will adjust the positions.

### 12. DXF opens
**Do:** AutoCAD → Open `cad\dxf\UDP-E-001.dxf` … `UDP-E-014.dxf` → `ZOOM E` → run `AUDIT` (answer Y to fix).
**Expected:** every file opens without a recovery prompt; AUDIT reports 0 errors.
**Fail:** a recovery dialog or AUDIT errors. **Diagnose:** note the file and message; ezdxf's own audit passed for all 16 files.

### 13. CAD layer visibility
**Do:** in UDP-E-004, open Layer Properties; freeze E-GUY, then G-DIMS, then C-ROAD.
**Expected:** each freeze hides only its own content (guys, span dimensions, road lines). All 27 layers listed in `cad_standards.md` are present.
**Fail:** objects stay visible or are on layer 0. **Diagnose:** `LIST` the object to see its layer.

### 14. Drawing dimensions and units
**Do:** in E-004, run `UNITS` (expect Decimal, metres in INSUNITS) and `DIST` between the T001 and T002 pole centres; `LIST` that span dimension. In E-005, `LIST` the vertical dimensions.
**Expected:** DIST = 42.857; the dimension displays 42.9. E-005: 11738 (height above grade), 1982 (setting depth), 2440 (crossarm), 760 / 760 (phase spacing).
**Fail:** values multiplied by 100 or 1000. **Diagnose:** the DIMLFAC override must be 1.

### 15. SLD consistency
**Do:** open UDP-E-001 and `cad\dxf\UDP-E-001_connectivity.json`. Trace each connection against the model in `src\udp\network.py`.
**Expected:** 17 connections, e.g. TS–F12-8 (F-12), F12-8–SP (SW-SP), SP–J1 … J2–J5, J1–N1, J5–N2, J3–N3, J4–N4, J2–PLAZA/SCHOOL, J4–EV_HUB/PV/BESS, TS–SP (F-14, ALT-C). The automated test `test_sld_topology_matches_network_model` asserts the same thing both ways.
**Fail:** an SLD connection missing from the model, or the reverse. **Diagnose:** run `python -m pytest -q -k sld_topology`.

### 16. Schedule consistency
**Do:** open `outputs\schedules\UDP_Asset_Schedules.xlsx` → sheet pole_schedule → row T024. Compare it with the QGIS Identify result for T024 and with the T024 row on drawing UDP-E-014.
**Expected:** all three show SMALL ANGLE + BRANCH TAP, utilization 6.51, 2 guys, and the same X/Y.
**Fail:** any mismatch. **Diagnose:** one deliverable is stale; rerun both stages.

### 17. Parameter change
**Do:** copy `data\inputs\design_basis.json` to a backup. Set `"max_span_m": 38.0` (under `overhead`), then run `python -m udp.build --quick`.
**Expected:** 61 poles and 60 spans (previously 53 and 52). The pole schedule, GeoPackage, E-004 dimensions and E-014 all update. `pytest` regression tests now **fail**, as they should, because results changed. Restore the backup and rebuild; the tests pass again.
**Fail:** the pole count does not change, or some deliverable keeps 53 poles. **Diagnose:** `docs\parameter_propagation.md` lists the dependencies that are and are not automated.

### 18. Regeneration of deliverables
**Do:** after test 17 (with the edit still in place), run stage 2 (`scripts\build_stage2_qgis.ps1`) and reopen the `.qgz`.
**Expected:** layouts and layers show 61 poles. `verify_qgis_project.py` prints ALL PASS. Restore the backup, then rerun stages 1 and 2.
**Fail:** stale layouts. **Diagnose:** QGIS may still have the old project open; close it before stage 2 rewrites the `.qgz`.
