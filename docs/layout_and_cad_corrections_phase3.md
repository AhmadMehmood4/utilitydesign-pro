# QGIS layout and CAD composition corrections (Phase 3, corrections B and C)

## B. QGIS print layouts (all 8)

**Root cause of the full-tree legends (L06, L07).** Phase 2 replaced the legend model's root with a stand-alone `QgsLayerTree` (`setRootGroup`). That tree was not the legend item's own custom tree, so on **save** the legend serialised the project tree and on **reload** it showed almost every layer (overflow over notes/title block). Phase 2 had inspected PDFs exported *before* saving, which hid the defect.

**Fix.** `build_legend()` switches auto-update off first (the legend then owns a custom copy of the tree), clears that tree **in place** and adds only the layers listed for that layout. Single-symbol layers have their heading hidden (no duplicate headings); multi-class layers keep one sub-heading.

**Zones (A3 landscape, mm).** Map 10–280 × 24–287 (or 24–(table−3)); results table 10–280 × 245–287 where present; right panel 285–410: legend (24 → notes−3), notes (sized to their text), title block 222–287. Legends try 1 column at 7 pt, then 2 columns, then modest spacing reductions; labels never go below 6 pt.

**Extents and scales.** Each layout fits to the union extent of its *subject* layers (e.g., L06 = pole utilisation, guys, clearance, boundary) and picks the smallest standard scale that fits (1:2,500 - 1:10,000); the map is centred on the content. Scale-bar segments are chosen from the scale (25/50/100/250 m). L03 now shows T001-T015 at 1:2,500 with a pole-schedule extract table below the map instead of empty space.

**Verification (executed, QGIS 3.44.14 and 3.34.4).** PDFs are exported from a **fresh reload of the saved .qgz**. `layout_qa()` checks every item is inside the border, that zones do not overlap and that the legend fits its zone; results in `gis/layout_qa.json` (all 8: 0 items outside, 0 overlaps, legend fits; L06 legend = 4 layers, L07 = 3). All 8 PDFs were rendered to PNG and inspected. Residual: L01/L07 at 1:10,000 leave white space above/below the site because the site is twice as wide as tall; L05 is a deliberate detail extent.

## C. CAD drawings

A new paper-space **composition check** (`udp.cad.common.composition_check`) runs for every sheet in the build: every entity (ezdxf extents, text from font metrics with a 0.5 mm tolerance) must lie inside the 10 mm inner border, and no drawing content may enter the title-block / revision / notes column. Results: `cad/composition_qa.json` and a `composition_check` column in the drawing register. It immediately found defects beyond those reported, which are now fixed:

| Sheet | Defect | Fix (true dimensions / layers / geometry unchanged) |
|---|---|---|
| E-004 | N4 beyond the right border; N3 inside the notes; road beyond left border | Subdivision blocks omitted on this sheet (shown on E-003, note added); road linework clipped to the border (shapely). |
| E-008-S2 | Tension table above the border (A1) | Compact A1 layout: profile datum lowered, tension table, span summary and legend placed to the right of the profile. Data-band text 1.6 → 2.0 mm. |
| E-001 | Small text, crowded right side, label past border | 1.3 × text for drawing content; F-12 equivalent shortened on paper (NTS); J4 taps spread over 160 mm; reference note to E-009/E-010/E-011. |
| E-006 | Screening text outside border; plan sketch in notes | Origin shifted; results moved to the top-left; plan sketch moved above the notes column. |
| E-007 | Guy anchor and labels left of the border | Origin shifted 10 m; results block top-left. |
| E-009 | Loop and transformers through the title block | Loop width reduced to stay left of the title-block column. |
| E-013 | Ground line left of border; pole note in title block | Ground line shortened; pole note moved to the notes list. |

All 16 sheets now PASS; the test `test_cad_composition_all_sheets` enforces it and `test_composition_check_detects_violations` proves the check catches planted errors.

### Text shown as white rectangles in AutoCAD
Investigated before changing the text system. The PDFs (rendered from the same DXF) show all text correctly, and the DXF contains ordinary TEXT entities with the style `UDP` → `arial.ttf`; `$QTEXTMODE` is now written as 0. Rectangles that appear only when zoomed out and disappear when zooming in are consistent with AutoCAD's display simplification of very small TrueType text, not with missing text. This explanation is **not verified in AutoCAD** by the developer. Options: zoom in / `REGEN`; check `TEXTFILL` = 1 (a registry setting, not stored in DXF); or rebuild the drawings with an SHX font: `set UDP_CAD_FONT=romans.shx` then `python -m udp.build --only cad` (the PDF renderer substitutes a default font for SHX, so PDFs will look slightly different).
