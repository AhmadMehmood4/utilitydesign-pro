# Engineering data architecture and parameter propagation

```
data/inputs/design_basis.json  +  data/references/conductors_southwire.json  +  data/inputs/profiles.json
        │  udp.config (load, normalise, validate, activate conductor library)
        ▼
udp.assets ── poles, spans, tension sections, transformers, UG cables, equipment (IDs + site-grid geometry)
        │
        ├─► udp.mechanics ── section tensions, per-span sag/clearance, per-pole loads, guys
        ├─► udp.network  ── pandapower model (topology, ratings, scenarios) ─► udp.studies2 / udp.bess
        ▼
udp.schedules ── pole / span / transformer / UG / equipment schedules, material take-off, asset register
        ▼
udp.gis_export ── gis/cedar_ridge_engineering.gpkg      udp.cad ── cad/dxf/*.dxf + cad/pdf/*.pdf
        ▼                                                     
STAGE 2 (QGIS Python): gis/build_qgis_project.py ── gis/cedar_ridge_phase2.qgz + gis/layouts_pdf/*.pdf
        ▼
tests/ (pytest) + gis/verify_qgis_project.py
```

Build: `python -m udp.build` runs stage 1. Stage 2 runs `gis/build_qgis_project.py` inside QGIS.

## Dependencies that are implemented and tested

| Change in design_basis.json | Propagates to | Test |
|---|---|---|
| `overhead.max_span_m` | Pole positions and count, spans, sections, mechanics, schedules, GIS, E-004/E-008/E-014 | `test_max_span_propagates_to_poles_spans_and_gis` |
| `overhead_trunk.conductor` | Span electrical/mechanical properties, sag-tension, pole loads, network line type | `test_conductor_change_propagates` |
| `der.PV.ac_MW`, `der.BESS.*` | Scenarios, development balance, BESS study, SLD and GIS labels | `test_der_and_transformer_ratings_propagate` |
| `residential.padmount_kVA` | Homes per transformer, transformer count and IDs, GIS, schedules, SLD text | same |
| `feeders.F-12.planning` | Planning limit, violation flags, margins, GIS fields, figures, E-002/E-012 tables | `test_planning_limit_propagates_to_screening` |
| `pole`, `framing`, `load_factors`, `guying`, `weather_cases`, `tension_limits` | Mechanics, schedules, GIS, detail drawings (E-005/006/007/013 dimensions) | `test_detail_drawings_dimensions_consistent_with_basis` + mechanics tests |
| Pole line vertices (`overhead_*.pole_line`) | Pole placement, angles, structure classes, span lengths, network line lengths | GIS/CAD geometry tests |
| `subdivisions.*.polygon` | UG loop geometry, equivalent cable length in the model, transformer locations, lots | GIS tests |
| `scenarios` | Every scenario table, GIS scenario fields (`V_<id>_pu`, `I_<id>_A`) | Regression tests |

## Items that still need manual updates (not propagated)
- **SLD layout positions** (E-001, E-010, E-011, E-012) are hand-placed for the current topology. Ratings, lengths and fault levels update automatically. A new node or feeder needs new drawing code, and `test_sld_topology_matches_network_model` will fail until that code is written. This is intentional, so a topology change cannot pass silently.
- **QGIS layout extents and scales** are fixed in `build_qgis_project.py`. A large site change needs the extents edited.
- **Road centrelines** are separate inputs from pole lines. Moving a road does not move the pole line.
- **Commercial/DER locations** (`xy`, `polygon`) are inputs; cable routes follow them, but the routes are straight-line schematics.
- **`profiles.json`** shapes and the BESS dispatch thresholds are independent inputs.
- Text notes on drawings that quote assumptions are generated from the basis where marked in the code. Free-text notes must be reviewed when assumptions change.
