# Technical design review checklist and engineering QA checklist

Status key: ☑ done (evidence given) · ◐ partial · ☐ open. The ☑ marks record checks actually performed, either by automated tests or by visual review of rendered outputs, on 2026-11-25.

## A. Technical design review checklist

| # | Item | Status | Evidence / note |
|---|---|---|---|
| R1 | Design basis revision stated and every input has an assumption ID | ☑ | `design_basis.json` meta rev B; `docs/assumptions_register.csv` |
| R2 | Voltage level justified | ☑ | REF-01; Phase 1 voltage-level comparison |
| R3 | Load forecast method and diversity documented | ☑ | ASM-L01–L06 |
| R4 | Transformer sizing at the design horizon | ☑ | `transformer_schedule.csv` (maximum 91.4% at build-out) |
| R5 | Feeder loading against a stated planning criterion | ☑ | `electrical_studies_phase2.md` §1 |
| R6 | Each feeder reported separately in alternatives | ☑ | `p2_feeders.csv`; UDP-E-012 |
| R7 | Voltage profile within the assumed band | ☑ | Vmin 0.988 pu (S2) |
| R8 | Fault levels for equipment duty | ◐ | 3-phase maximum only; SLG and minimum faults not studied |
| R9 | DER impacts (export, voltage rise) | ◐ | Steady state only; no protection or anti-islanding study |
| R10 | Overhead stringing limits and governing case | ☑ | `p2_tension_sections.csv` |
| R11 | Clearance screening at maximum sag, phase and neutral | ◐ | Against a PLACEHOLDER criterion (OI-01) |
| R12 | Pole loading and guying screening | ◐ | Screening only (OI-05) |
| R13 | SLD agrees with the model | ☑ | `test_sld_topology_matches_network_model` |
| R14 | Drawings carry PRELIMINARY / NOT FOR CONSTRUCTION, revision and scale | ☑ | `test_dxf_parse_audit_layers_units_titleblock` |
| R15 | Constructability (risers, switchgear, road allowance) | ◐ | Conceptual; OI-09 |
| R16 | Alternatives defined for costing | ☑ | ALT-A, A2, B, C; costs in Phase 3 |

## B. Engineering QA checklist

| # | Item | Status | Evidence |
|---|---|---|---|
| Q1 | All calculations scripted and re-runnable from the basis | ☑ | `python -m udp.build` |
| Q2 | Independent hand-calculation checks of key equations | ☑ | `tests/test_*` (voltage drop, losses, faults, catenary, pole moments, guy tension, transformer loading) |
| Q3 | Refactoring proven not to change Phase 1 results | ☑ | `tests/test_legacy_phase1.py` |
| Q4 | Result changes documented with their causes | ☑ | `CHANGELOG.md`, `p2_change_attribution.csv` |
| Q5 | GIS ↔ schedule ↔ CAD consistency | ☑ | `test_phase2_gis.py`, `test_phase2_cad.py` |
| Q6 | Single CRS, metres, relative paths | ☑ | `gis/verify_qgis_project.py` (ALL PASS, also after moving the folder) |
| Q7 | Valid JSON (no NaN) | ☑ | `test_json_outputs_are_strict_json` |
| Q8 | DXF files parse and pass audit | ☑ | ezdxf audit, 0 errors |
| Q9 | Visual review of rendered drawings and layouts | ◐ | Reviewed at full resolution: E-001, 004, 005, 008-S1, 010, 011, 012, 013, 014 and GIS-L01, L03, L06, L07. The others were checked on a contact sheet only. |
| Q10 | Native-application verification (QGIS 3.44.15, AutoCAD) | ☐ | User acceptance (OI-13, OI-14) |
| Q11 | Independent checker review | ☐ | No second engineer; educational project |
