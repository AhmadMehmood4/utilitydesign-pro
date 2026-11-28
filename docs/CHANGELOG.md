# Change log

## [0.4.0] Phase 4 (2026-11-26; design basis rev B unchanged, economics rev C + decision.tie_band, workbooks rev D)

### Phase 3 corrections (details: PHASE3_CORRECTION_REPORT.md)
| # | Change | Root cause | Effect |
|---|---|---|---|
| P4-1 | WB2 defined names `R`, `T`, `Y0` renamed `DISC_RATE`, `STUDY_YRS`, `START_YEAR` | `R` is reserved in Excel (R1C1). Excel removed the name and 187 formulas (sheets 1, 7-12) | All 4,794 formulas kept; PVs and decision reconcile |
| P4-2 | Conditional-format fills set bgColor (`xlsx_style.cf_fill`) in all workbooks | DXF solid fills without bgColor are transparent in Excel | Highlights and Gantt bars visible (Excel observation UNVERIFIED) |
| P4-3 | WB3 Gantt rebuilt: helper columns, 2-week cells, dynamic horizon, overflow warning (B3), milestone code 3 | Fixed range `C6:AL31` clipped at week 140 | A630 52 → 62 extends cleanly to 145 weeks |
| P4-4 | WB3 14 Cost-Schedule Control: labelled budget bridge, definitions, EVM "no data" handling | Unlabelled $1,853,519 difference (N4 phase-2 works excluded from BAC) | `BRIDGE OK` check |
| P4-5 | Tie band moved to `economics.json` `decision.tie_band`; WB2 `TIE` input; Python reads the same value | Constant duplicated in code and workbook | One source |
| P4-6 | Three-layer workbook validation (`xlvalidate.py`, LibreOffice, `scripts/validate_excel_native.ps1`); `workbook_validation.json`; build fails on a structural FAIL | Phase 3 relied on LibreOffice only | Phase 3 defects now detected (regression fixtures) |
| P4-7 | `cost_overrides` in economics config (validated) | Needed for unit-cost experiments | G15-type sensitivity reproducible in Python |

### Added
- `src/udp/app/`: Streamlit application (11 pages), services (data, editor, experiments, econ, schedule, report), background build runner.
- `scripts/launch_app.ps1`; `scripts/run_tests.ps1 -Fast`; `.streamlit/config.toml`.
- Tests: `tests/test_phase4_workbooks.py`, `tests/test_phase4_app.py` (2 marked `slow`), fixtures `tests/fixtures/phase3_defective/`.
- Docs: Phase 4 technical report, Phase 3 correction report, acceptance test report, demo guide, Phase 4 manual tests.
- Example experiment `experiments/span38` rebuilt through the experiment manager (61 poles, max span 37.6 m, isolation PASS).
- Dependencies: streamlit 1.67.0, plotly 5.15.0.

## [0.3.0] Phase 3 (2026-11-26; design basis rev B unchanged, economics rev C)

### Phase 2 corrections
| # | Change | Why | Effect |
|---|---|---|---|
| P3-A | Site CRS changed from a WKT2 ENGCRS to a local Transverse Mercator CRS with a notional 0N 0E origin (coordinates unchanged); coordinate display = map CRS; `gis/diagnose_qgis_crs.py`, `scripts/diagnose_qgis.ps1`; verify script now tests canvas full extent | QGIS cannot build the internal EPSG:4326 operation from an ENGCRS (code 4096) | 0 transform messages on QGIS 3.34.4 and 3.44.14 (3.44.15 not executed) |
| P3-B | Legends edited in place after auto-update off; zoned layouts; content-fitted extents and standard scales; scale-bar segments from scale; L03 pole table; PDFs exported from a reload of the saved project; `gis/layout_qa.json` | Legends reverted to the full project tree after save/reload | L06 legend 4 layers, L07 3; 8/8 layouts pass QA |
| P3-C | Composition check for all 16 DXF sheets; fixes to E-001, E-004, E-006, E-007, E-008-S2, E-009, E-013; configurable text font (`UDP_CAD_FONT`), `$QTEXTMODE` 0 | Content outside the border / in the title block | 16/16 pass; geometry and dimensions unchanged |
| P3-D | `udp.progress`; build stages with timings, `--only`, `--verbose`, `--profile`, `--basis` + `--experiment` (separate output root, baseline protection), `outputs/build_timing.json`; memoised BESS hourly power flows | Long silent builds | Developer run: full build 104 s; BESS 574 hourly evaluations → 69 solves; results identical |

### Added (Phase 3)
- `udp.econ`: forecast, cost library, BOM, CAPEX, lifecycle, BESS design space, gates, decision rule, sensitivity / break-even / two-way, seeded Monte Carlo, MCDA, planning (WBS/CPM/RACI/risks), workbooks (WB1-WB3), LibreOffice recalculation check, WB1→WB2 sync.
- `data/inputs/economics.json`, `data/references/cost_database.csv`, `experiments/configs/span38.json`.
- Docs: Phase 3 summary, estimate basis, decision memo, proposal, coordination templates, CRS resolution, layout/CAD corrections, Phase 3 manual tests.
- 38 tests (`tests/test_phase3_econ.py`, `tests/test_phase3_corrections.py`).


All dates 2026-11-25. Design basis revision A = Phase 1, revision B = Phase 2.

## [0.2.0] Phase 2 (design basis rev B)

### Engineering corrections and refinements (audit of Phase 1)

| # | Change | Why | Effect on results (S2 build-out unless noted) |
|---|---|---|---|
| C1 | Conductor data now loaded from `data/references/conductors_southwire.json`. OD, mass, RBS and DC resistance come from Southwire SPEC 80100; AC resistance at 75 °C and ampacity come from the Southwire ACSR catalogue. GMR, modulus and alpha remain typical values. | Phase 1 used unattributed "typical" values. | Head current −0.07 A; losses −3.3 kW (lower AC resistance) |
| C2 | Underground subdivision cables are now modelled with a voltage-drop-equivalent length from the loop geometry (entry + perimeter/8: an open loop fed from both ends with a mid-loop NOP). Phase 1 used fixed `cable_km` values (0.9–1.3 km). | Lengths now follow the GIS geometry, so moving a subdivision changes the model. | +1.14 A at the F-12 head (less cable charging capacitance) |
| C3 | PV and BESS step-up transformers (2500 / 1500 kVA) are now modelled. Phase 1 connected them directly to MV. | Realistic losses and reactive behaviour. | S4 light-load losses 8.1 → 23.8 kW; S4 head current +1.4 A |
| C4 | One riser per node, plus padmounted switchgear PMS-J2 and PMS-J4. Phase 1 implied four risers on pole T039. | Constructability. | None electrically (short cables not modelled) |
| C5 | The supply point SP is now a separate bus joined to the end of F-12 by switch SW-SP. Breakers CB-F12 and CB-F14 are modelled as switches. In ALT-C, SW-SP is open (normally-open tie). | Explicit switching topology, which the SLD is generated from. | None. `tests/test_legacy_phase1.py` proves Phase 1 results are reproduced exactly with Phase 1 inputs. |
| C6 | Each feeder is reported separately (I, P, Q, S, ampacity, planning limit, % loading, remaining A/MVA, Vmin, losses). | Phase 1's `I_head_A` was the maximum feeder current, reported beside total source power. | ALT-C: F-12 253.5 A (76.9%) and F-14 89.8 A (27.2%), reported separately |
| C7 | Explicit sign conventions (see `udp.network`). "Reverse flow" in Phase 1 S4 (−1.21 MW) was the power at SP, i.e. the development's net export. F-12 at the TS still imported +1.81 MW in Phase 2 S4. | Ambiguous terminology. | S4 net export from Cedar Ridge = −1.19 MW (Phase 2) |
| C8 | Planning limit, emergency limit, breaker rating and protective settings are now separate concepts, all configurable (`feeders.F-12.planning`). | The 329.5 A threshold is an assumed planning criterion, not a breaker rating. | Unchanged value: 329.5 A |
| C9 | Mechanics rebuilt. Lines are split into tension sections at dead-ends. Every span gets its own inclined-catenary sag and clearance using the section's horizontal tension. Pole loads are computed as vectors (transverse, longitudinal, vertical) with phases and neutral as separate wires. Guys are screened, and the status wording never claims adequacy. | Phase 1 applied one ruling-span sag to the whole line and screened transverse moment only. | Same 6 poles flagged. The 12 guys are now counted. Tangent maximum utilization 0.523 (Phase 1: 0.52). Minimum clearance margin is now governed by the neutral (3.36 m); Phase 1 checked phases only (4.56 m). |
| C10 | `outputs/phase1_results.json` contained non-standard `NaN` values. It has been rewritten with `null`, values unchanged. All JSON is now written with `allow_nan=False` (`config.dump_json`). | Invalid JSON. | – |
| C11 | Every engineering input is centralised in `design_basis.json` (rev B): feeders, planning, weather cases, tension limits, load factors, pole, framing, guying, terrain, scenarios, BESS study, drawing metadata. | Parameter propagation. | See `docs/parameter_propagation.md` |

Step-wise attribution of the result changes: `outputs/tables/p2_change_attribution.csv`, produced by `scripts/attribute_phase1_changes.py`. Side-by-side comparison of the two phases: `outputs/tables/p2_phase1_vs_phase2.csv`.

### Added
- `udp.assets`: the canonical asset model (IDs and geometry for poles, spans, sections, transformers, cables, equipment).
- `udp.mechanics`, `udp.bess` (feasibility study), `udp.studies2`, `udp.schedules`, `udp.gis_export`, `udp.registers`, `udp.build` (stage-1 build).
- `udp.cad` (16 DXF sheets plus PDFs) and `gis/build_qgis_project.py` (QGIS project plus 8 layouts). Verification script: `gis/verify_qgis_project.py`.
- `requirements.txt` with tested versions, `pyproject.toml` (installable package), and PowerShell scripts in `scripts/`.

### Tests
- The 60 Phase 1 tests were kept. 49 pass unchanged under the Phase 2 inputs.
- The 11 tests in `test_regression.py` (Phase 1 baseline) now check a Phase 2 baseline. The Phase 1 baseline is still enforced by `test_legacy_phase1.py`, which runs the Phase 1 inputs.
- New Phase 2 tests cover GIS, CAD, engineering, propagation and BESS. Counts are in `docs/test_execution_report.md`.

### Known issues
- In QGIS 3.34, `QgsVectorLayer.setSubsetString()` on a layer from this GeoPackage caused layers loaded afterwards to lose the local CRS. The builder avoids subset strings, and aborts if any layer's CRS is invalid.
- `QgsLayoutItemAttributeTable` crashed in headless PyQGIS 3.34. Layout tables are generated as fixed-width text from the same GeoPackage records instead.
- On project load, QGIS 3.34 logs one "Cannot create transform between  and " message (empty CRS names). The origin was not identified; spatial layers are unaffected (OI-13).

## [0.1.0] Phase 1 (design basis rev A)
Engineering core: power flow, short circuit, sag-tension, pole screening, GIS layers, 60 tests.
