# CAD drafting standards used by the UDP drawing generator

Format: DXF R2018 (AutoCAD 2018 and later, AutoCAD LT). One drawing per file, all in model space.

| Drawing type | Model units | $INSUNITS | Notes |
|---|---|---|---|
| Plans (E-003, E-004) and plan and profile (E-008) | metre | 6 | True site-grid coordinates, the same as GIS. Profile vertical exaggeration 20× (V 1:100). |
| Typical details (E-005, 006, 007, 013) | millimetre | 4 | True size |
| SLDs and schematics (E-001, 002, 009–012, 014) | millimetre | 4 | NTS |

The border, title block, revision table and notes are drawn at the drawing scale. Plotting the extents at 1:N on the stated sheet gives 2.5 mm text (1.6 mm minimum for dense schedules and data bands).

## Layers
| Layer | Colour | Linetype | Content |
|---|---|---|---|
| E-EXST-OH | 8 | DASHED2 | Existing overhead (F-12) |
| E-PROP-OH | 5 | CONTINUOUS | Proposed overhead conductors |
| E-PROP-UG | 3 | DASHED | Proposed underground cables |
| E-ALT | 6 | DASHDOT | Alternative infrastructure (ALT-C) |
| E-POLE | 7 | CONTINUOUS | Poles |
| E-GUY | 30 | DASHED | Guys and anchors |
| E-XFMR | 4 | CONTINUOUS | Transformers |
| E-SWGR | 1 | CONTINUOUS | Switchgear, switches, breakers, cutouts |
| E-EQPT / E-BUS | 7 | CONTINUOUS | Other equipment / SLD buses |
| E-DER / E-EV | 40 / 200 | CONTINUOUS | PV and BESS / EV charging |
| C-ROAD / C-BNDY / C-TOPO | 8 / 9 / 32 | CENTER / PHANTOM / CONT. | Roads; boundaries and lots; ground |
| M-SAG-HOT / COLD / HEAVY / NEUT, M-CLR | various | various | Conductor profiles by case; clearance envelope |
| G-GRID / G-DIMS / G-ANNO / G-SYMB / G-TTLB / G-NOTE / G-TABL | – | – | Grid, dimensions, text, symbols, title block, notes, tables |

Title block fields: drawing number, revision, sheet, scale, units, date, title, project, client, prepared by (configurable), checked "NOT CHECKED", approved "NOT APPROVED", and the banner "PRELIMINARY ENGINEERING DESIGN — NOT FOR CONSTRUCTION". There is no seal, no signature and no company logo. The same data is stored as DXF custom properties (DRAWING_NO, REVISION, PROJECT_NO, TITLE, SCALE, STATUS).
