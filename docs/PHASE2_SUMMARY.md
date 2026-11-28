# Phase 2 technical summary

**Scope:** audit and correction of the Phase 1 engineering core; integrated asset model; span- and pole-level overhead mechanics; per-feeder results; BESS feasibility; engineering schedules; GeoPackage with engineering attributes; styled QGIS project and layouts; DXF drawing package; registers; tests.

## What the design now says
1. **The constraint is feeder capacity, not voltage.** At build-out, F-12 carries 346.8 A against an assumed 329.5 A planning limit (105.3%), while the lowest bus voltage is 0.988 pu. The limit is a planning criterion. The breaker rating is unknown and protection settings are undetermined (`electrical_studies_phase2.md`).
2. **A bigger trunk does not help** (ALT-A2: 346.8 A), because the extension is only about 2 km of the 10 km current path.
3. **The BESS (ALT-B) is marginal.** It is fine on design days (7.0 A margin, five days in a row) but fails if the battery is unavailable, a power-conversion unit is out, or growth is higher. Power rating binds; energy does not (`bess_feasibility.md`).
4. **A new feeder (ALT-C) leaves large margins**: F-12 at 76.9%, F-14 at 27.2%.
5. **PV export** at light load is −1.19 MW at SP (the development's net export). The F-12 head still imports.
6. **Overhead**: cold weather (−40 °C ≤ 33.3% RBS) governs stringing. Maximum 75 °C sag is 0.87 m. The neutral governs clearance, with a 3.36 m margin over the placeholder. Six strain or angle poles need guys (12 in total). On the illustrative 3 m embankment, the clearance margin falls to 0.80 m. That is why a survey is required (OI-03).

## Completion status

### Completed (implemented, executed and verified as stated)
- Engineering core audit; corrections C1–C11 documented with result attribution (`CHANGELOG.md`).
- Centralised design basis (rev B) with validation and propagation tests.
- Asset model, tension sections, individual-span sag/clearance, vector pole loads, guy screening.
- Per-feeder ALT-C reporting; sign conventions; development power balance.
- BESS feasibility: 7 cases plus a 16-point sizing grid (hourly pandapower runs, actually executed).
- Schedules (pole, span, transformer, UG cable, equipment), material take-off, asset register, Excel workbook.
- GeoPackage (19 spatial layers + 2 tables), one local CRS in metres, attributes cross-checked against schedules by tests.
- QGIS project with 10 groups, thematic styles, scale-dependent labels and 8 A3 layouts exported to PDF. **Built and verified with QGIS 3.34.4 headless on Linux**, including a reload in a fresh session and after moving the folder.
- 16 DXF sheets plus PDF exports; ezdxf parse and audit with 0 errors; SLD topology tested both ways against the network model.
- Registers: drawings, revisions, assumptions, references, outstanding issues, design change log. Plus review/QA checklists, limitations, Windows guide, manual acceptance tests.

### Partially completed
- Visual quality review: about half the drawings and layouts were inspected at full resolution; the rest were checked on a contact sheet (`review_and_qa_checklists.md` Q9).
- SLDs: layout positions are hand-placed (topology and ratings are generated); a new node needs drawing code.
- Short circuit: 3-phase maximum only (no single-line-to-ground or minimum faults).
- Clearance and structural screening: against PLACEHOLDER and PROXY criteria.

### Unverified (requires your native-application testing)
- QGIS **3.44.15** on Windows (built with 3.34.4). The `setSubsetString` and attribute-table workarounds may not be needed on 3.44, but they are kept for safety.
- **AutoCAD / AutoCAD LT** opening, AUDIT, plotting and fonts.
- Windows installation using the pinned versions.

### Deferred (outside Phase 2)
- Costs, BESS lifecycle, alternative ranking and recommendation (Phase 3).
- CSA verification, survey, geotechnical work, structural design, protection coordination, unbalanced modelling, CIA, constructability (`outstanding_issues_register.csv`).
- Interactive workstation (Phase 4); final report, presentation and interview material (Phase 5).
