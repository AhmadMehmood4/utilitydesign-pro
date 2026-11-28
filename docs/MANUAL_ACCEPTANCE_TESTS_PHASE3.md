# Manual acceptance tests - Phase 3 (Windows)

Run from the repository root in PowerShell. First, in each new window:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass     # this window only; nothing is changed permanently
.\.venv\Scripts\Activate.ps1
```

## Test A - QGIS CRS and layouts
| Step | Application / file | Action | Expected result | Tolerance | Fail if | Troubleshooting |
|---|---|---|---|---|---|---|
| A1 | PowerShell | `python -m udp.build --only gis` then `.\scripts\build_stage2_qgis.ps1` | `QGIS stage PASSED`; verify script `RESULT: ALL PASS` | - | any FAIL line | pass `-QgisBin "C:\Program Files\QGIS 3.44.15\bin"` |
| A2 | QGIS 3.44.15 → open `gis\cedar_ridge_phase2.qgz` | Open; View → Panels → Log Messages | **no** "No transform available" / code 4096 message | 0 messages | any 4096 message | run `.\scripts\diagnose_qgis.ps1`, send `gis\qgis_crs_diagnostic.txt` |
| A3 | QGIS status bar | Hover T015 (Concession Rd, chainage 600) | Coordinate ≈ 600, 11 (metres, map CRS); CRS button shows "Cedar Ridge Site Grid (hypothetical; local TM…)" | ±1 m | degrees shown / "Unknown units" | Project → Properties → General: coordinate display = map units |
| A4 | Measure Line tool | T001 → T002 | 42.857 m | ±0.01 m (snap on) | different units or value | ellipsoid must be NONE (Project → Properties → General) |
| A5 | Layout Manager → L06, L07 | Open each layout | L06 legend = 4 layers, L07 = 3; nothing over notes/title block; inside border | visual | legend lists most project layers | rebuild with the stage-2 script (old project file) |
| A6 | `gis\layouts_pdf\L01..L08.pdf` | Open all 8 | Map, legend, notes, title block in separate zones; scale bar in m; L03 has pole table | visual | clipping, overlap | `gis\layout_qa.json` lists any violation |

## Test B - CAD corrections
| Step | Application / file | Action | Expected | Tolerance | Fail if | Troubleshooting |
|---|---|---|---|---|---|---|
| B1 | PowerShell | `python -m udp.build --only cad` | `cad\composition_qa.json`: 16 × `"pass": true` | - | any false | read `outside_border` / `in_titleblock_notes` entries |
| B2 | AutoCAD → `cad\dxf\UDP-E-004.dxf` | ZOOM E | Pole layout inside border; no subdivision blocks; notes clear | visual | geometry over notes | - |
| B3 | AutoCAD → `UDP-E-008-S2.dxf` | ZOOM E | Tension table inside border, right of the profile | visual | table above border | - |
| B4 | AutoCAD → `UDP-E-001.dxf` | ZOOM E, then zoom to PMS-J4 | Larger text; J4 taps N4 / EV / PV / BESS separated | visual | overlapping labels | - |
| B5 | AutoCAD | DIST T001 → T002 on E-004 | 42.857 | ±0.01 m | other value | units must be metres (INSUNITS) |
| B6 | AutoCAD | If text shows as rectangles when zoomed out: zoom in, `REGEN`; optionally rebuild with `set UDP_CAD_FONT=romans.shx` + `python -m udp.build --only cad` | Text readable | - | text missing in PDF too | see `docs\layout_and_cad_corrections_phase3.md` |

## Test C - Excel workbooks
| Step | File | Action | Expected | Tolerance | Fail if | Troubleshooting |
|---|---|---|---|---|---|---|
| C1 | `excel\UDP_Engineering_Cost_Estimate.xlsx` | Open (Excel 2019/365), allow recalculation | `12 Summary` B11 = **RECONCILED** | exact | NOT RECONCILED / #NAME? | Excel 2016 lacks MINIFS (WB2/WB3) - use Excel 2019+ |
| C2 | WB1 `03 Unit Cost Library` | Change FX (B4) 1.3973 → 1.50 | Totals on `12 Summary` rise; check turns NOT RECONCILED (expected - Python not rerun) | - | totals unchanged | Formulas → Calculation Options → Automatic |
| C3 | WB1 | Undo (Ctrl+Z) | RECONCILED again | exact | - | - |
| C4 | `excel\UDP_Lifecycle_Economic_Analysis.xlsx` | Open `09 LCC Comparison` | PREFERRED = ALT-C; CHECK = RECONCILED; ALT-C PV ≈ $30,044,041 | ±$1 | different | - |
| C5 | WB2 `01 Assumptions` | Set TIE (row "Decision tie band") 0.05 → 0 | PREFERRED changes to STAGED BESS 2/4 (documented behaviour) | - | no change | - |
| C6 | WB2 `01 Assumptions` | Set R 0.043 → 0.07 | PVs fall; `10 Sensitivity` table A unaffected (fixed rates) | - | #VALUE! | - |
| C7 | `excel\UDP_Project_Planning.xlsx` | `02 Schedule` | Duration 135 weeks; CHECK = RECONCILED; critical rows red; `03 Gantt` bars | exact | NOT RECONCILED | - |

## Test D - Propagation without baseline overwrite (45 → 38 m)
| Step | Action | Expected | Tolerance | Fail if |
|---|---|---|---|---|
| D1 | `.\scripts\run_experiment.ps1 -Basis experiments\configs\span38.json -Name span38 -Quick -NoCad` | Log: "61 poles, 60 spans, output root …\experiments\span38"; BUILD SUCCESS | exact counts | baseline files change (`git status` shows modified outputs\) |
| D2 | Compare `outputs\econ\bom_priced.csv` vs `experiments\span38\outputs\econ\bom_priced.csv`, row B-OH-01 | qty 53 → 61; direct base +8 × $20,663 ≈ +$165,305 | ±$50 | unchanged |
| D3 | `python -m udp.build --basis experiments\configs\span38.json` (no `--experiment`) | Refused: "Refusing to build a non-default design basis into the baseline" | - | build runs |
| D4 | `.\scripts\build_econ.ps1` after editing `data\references\cost_database.csv` (e.g., FDR-POSITION base 1,500,000 → 2,500,000) | Completes in ~30-60 s, no power-flow re-solve; ALT-C capex rises; revert afterwards | - | stage 'studies' runs |

## Test E - Recommendation
| Step | Action | Expected |
|---|---|---|
| E1 | Read `docs\decision_memo.md` and WB2 `14 Recommendation` | ALT-A/A2 marked INFEASIBLE although cheapest; ALT-C preferred with the stated reason; staged 2/4 shown as a close, conditionally feasible alternative |
| E2 | `outputs\econ\econ_results.json` | `need_calendar_year` 2035; `decision.preferred` "ALT-C"; Monte Carlo P ≈ 0.52 (seeded, reproducible) |
| E3 | `python -m pytest -q` | 153 passed (developer run); report any failure with the test name |
