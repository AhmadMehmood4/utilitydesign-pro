# Windows installation and execution guide

Tested target: Windows 10/11, Python 3.11–3.13, QGIS Desktop LTR 3.44.15 with OSGeo4W, and AutoCAD or AutoCAD LT.
All commands are run in **PowerShell** from the repository root (the folder that contains `README.md`). No paths in the repository are tied to a particular user; use your own extraction folder.

> The developer environment ran the stage-1 build and all tests on Linux (Python 3.13.18), and the stage-2 QGIS build with QGIS **3.34.4**, headless. These Windows steps have **not** been executed by the developer; they are your acceptance tests (see `MANUAL_ACCEPTANCE_TESTS.md`).

## 1. Python environment (stage 1)

```powershell
cd "$HOME\Documents\utilitydesign-pro"          # wherever you extracted the ZIP
py -3 -m venv .venv                              # or: python -m venv .venv
.\.venv\Scripts\Activate.ps1                     # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .                       # makes 'udp' importable everywhere
```
Shortcut: `powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1`, which does all of the above and then runs the tests.

If `pip install` fails on geopandas, pyogrio or pyproj, upgrade pip first, then retry. These packages ship Windows wheels, so no compiler is needed. If an exact pin is unavailable for your Python version, install without the pins: `python -m pip install numpy scipy pandas pandapower networkx shapely geopandas pyogrio pyproj matplotlib openpyxl ezdxf pytest`. Record the versions you get with `python -m pip freeze`.

## 2. Automated tests
```powershell
python -m pytest -q                      # full suite
python -m pytest -q tests\test_phase2_cad.py -k sld   # one topic
python -m pytest -q --junitxml outputs\test_results_windows.xml
```

## 3. Regenerate the engineering results (stage 1)
```powershell
python -m udp.build            # everything, about 6 min (the BESS multi-day study is about 4 min)
python -m udp.build --quick    # skips the BESS study, about 40 s
python -m udp.build --no-cad   # skips the DXF/PDF drawings
```
Outputs: `outputs\tables`, `outputs\figures`, `outputs\schedules` (CSV plus `UDP_Asset_Schedules.xlsx`), `gis\cedar_ridge_engineering.gpkg`, `cad\dxf`, `cad\pdf`, and `outputs\phase2_results.json`.
To change a design parameter, edit `data\inputs\design_basis.json` and rerun the build. See `docs\parameter_propagation.md` for what updates automatically.

## 4. QGIS project (stage 2): requires QGIS's own Python
Ordinary Python in your venv **cannot** `import qgis`. Use one of the following.

**A. PowerShell helper** (finds the QGIS installation automatically):
```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_stage2_qgis.ps1
# or, explicitly:
powershell -ExecutionPolicy Bypass -File scripts\build_stage2_qgis.ps1 -QgisBin "C:\Program Files\QGIS 3.44.15\bin"
```
**B. OSGeo4W Shell** (Start menu → OSGeo4W Shell), then `cd` to the repository:
```
python-qgis-ltr gis\build_qgis_project.py
python-qgis-ltr gis\verify_qgis_project.py
```
(If `python-qgis-ltr` is not found, try `python-qgis` or `python3`.)

**C. QGIS Desktop → Plugins → Python Console**:
```python
import runpy; runpy.run_path(r"C:\path\to\utilitydesign-pro\gis\build_qgis_project.py", run_name="__main__")
```
The script builds a separate project object, so the project you have open is not modified.

Results: `gis\cedar_ridge_phase2.qgz` and `gis\layouts_pdf\UDP-GIS-L01.pdf` … `L08.pdf`. Your own `cedar_ridge_phase1.qgz` is never written; the script refuses that file name.

## 5. Open the QGIS project and export layouts
1. QGIS → Project → Open → `gis\cedar_ridge_phase2.qgz`. There should be **no CRS prompt** and no "No transform available" message.
2. Check the project CRS in the bottom-right status bar: **Cedar Ridge Site Grid (hypothetical)**. Project → Properties → General → Measurements: ellipsoid **None / Planimetric**, distances in **metres**, areas in **square metres**.
3. Layouts: Project → Layouts → *UDP-GIS-L0x* → Layout → **Export as PDF…**

## 6. Open the DXF drawings in AutoCAD / AutoCAD LT
1. AutoCAD → Open → `cad\dxf\UDP-E-0xx.dxf` → `ZOOM` → `E` (extents).
2. Layers: run `LAYER` (or the Layer Properties palette). Layer names are listed in `docs\cad_standards.md`. Freeze or thaw layers to check they are independent, e.g. turn off `E-GUY`.
3. Units: run `UNITS`. Plan and profile drawings (E-003, E-004, E-008) use **metres** (INSUNITS = metres); details and SLDs use **millimetres**. Run `-DWGPROPS` or `DWGPROPS` → Custom to see DRAWING_NO, REVISION and STATUS.
4. Check dimensions: on E-004 the T001–T002 span dimension displays **42.9** (one decimal place). `LIST` it, or run `DIST` between the two pole centres; the measured value is **42.857** m. On E-005 the height-above-grade dimension reads **11738** (mm), the setting depth **1982**, and the crossarm **2440**.
5. Plot: the title block is drawn in model space at the drawing scale. Plot "Extents" on the stated sheet size (A0, A1 or A3) at the stated scale (e.g. 1:2500 for E-004, which is 1 m = 0.4 mm). Plan drawings are in metres, so for E-004 enter `1 mm = 2.5 units`. The PDFs in `cad\pdf` are reference exports made by ezdxf.

## 7. Troubleshooting
| Symptom | Likely cause / fix |
|---|---|
| `ModuleNotFoundError: udp` | Activate the venv and run `pip install -e .`, or set `$env:PYTHONPATH="src"` |
| `ModuleNotFoundError: qgis` | You used venv Python for stage 2; use section 4 |
| QGIS says "No transform available … EPSG:4326" | You opened the GeoPackage into a new, empty project. Open `cedar_ridge_phase2.qgz` instead, or set the project CRS to the layer CRS (right-click layer → Set Project CRS from Layer) |
| Layers show a red "!" | The GeoPackage is not next to the `.qgz`. Keep the `gis\` folder together; paths are relative |
| DXF text appears as boxes | AutoCAD has no Arial mapping; set text style UDP's font to arial.ttf |
| Build is slow | Use `--quick`; the BESS study runs hundreds of power flows |

## Phase 3 additions (Rev C)

**Execution policy (process-scoped, nothing changed permanently):**
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

| Task | Command | Typical time (developer Linux run) |
|---|---|---|
| Full stage-1 build (studies, schedules, GIS, CAD, economics, workbooks) | `python -m udp.build` or `.\scripts\build_stage1.ps1` | 104 s |
| Verbose / profiling | `python -m udp.build --verbose` / `--profile` | - |
| Selected stages only | `python -m udp.build --only gis,cad` | GIS 9 s, CAD 30 s |
| QGIS project + 8 layout PDFs + layout QA | `.\scripts\build_stage2_qgis.ps1` | 5-8 s |
| QGIS CRS diagnostic | `.\scripts\diagnose_qgis.ps1` | <10 s |
| **Economics + workbooks only** (no re-simulation) | `python -m udp.build --only econ` or `.\scripts\build_econ.ps1` | ~30 s |
| Workbooks only, skip LibreOffice check | `.\scripts\build_econ.ps1 -NoXlCheck` | ~20 s |
| WB1 → WB2 sync | `python scripts\sync_workbooks.py [--write]` | <30 s |
| Experiment (never overwrites baseline) | `.\scripts\run_experiment.ps1 -Basis experiments\configs\span38.json -Name span38 -Quick` | ~50 s |
| Tests | `python -m pytest -q` or `.\scripts\run_tests.ps1` | ~60 s |

Build messages: each stage prints `[ n/N] stage ... done in x s`, a timing table and `BUILD SUCCESS` / `BUILD FAILED`; timings are also written to `outputs\build_timing.json`. The BESS study now memoises identical hourly power flows (574 hourly evaluations → 69 unique solves in the developer run) with bit-identical results (test `test_bess_cache_gives_identical_results`). Windows timings were **not** measured by the developer; your Phase 2 build took 872-945 s.

**Excel recalculation check** uses LibreOffice if installed (`soffice` on PATH or `C:\Program Files\LibreOffice\program\soffice.exe`); without it the check reports SKIPPED (never a false PASS). The workbooks need **Excel 2019 / Microsoft 365** (MINIFS).

## Phase 4 additions (rev D)
1. Update the environment: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` (adds streamlit and plotly), or re-run `scripts\setup_windows.ps1`.
2. Launch the app: `powershell -ExecutionPolicy Bypass -File scripts\launch_app.ps1` (options: `-Port 8502`, `-NoBrowser`). The script:
   - checks the venv, the required packages, the baseline outputs and that the port is free;
   - prints `http://localhost:8501`.
   Stop the app with Ctrl+C. Opening the app does not build anything.
3. Native Excel validation (needs desktop Excel): `powershell -ExecutionPolicy Bypass -File scripts\validate_excel_native.ps1`, then `python -m udp.build --only econ` to fold the result into `outputs\econ\workbook_validation.json`.
4. Tests: `scripts\run_tests.ps1` (all) or `scripts\run_tests.ps1 -Fast` (skips the 2 slow tests, which run real experiment builds).
5. Troubleshooting:

| Symptom | Fix |
|---|---|
| Port in use | Use `-Port 8502` |
| "missing output" on a page | Run `scripts\build_stage1.ps1` / `scripts\build_econ.ps1` |
| An experiment stuck in "running" after a crash | It is marked failed automatically (stale lock); delete it on the Experiments page |
