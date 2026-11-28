"""Stage 2 build: create the styled QGIS project and export its print layouts.

Creates   gis/cedar_ridge_phase2.qgz           (never touches cedar_ridge_phase1.qgz)
Exports   gis/layouts_pdf/UDP-GIS-L0x_*.pdf

It must run inside a QGIS Python runtime (PyQGIS). Ordinary Python in a
VS Code venv cannot import qgis.core.

Windows, OSGeo4W Shell / QGIS installer (from the repository root):
    "C:\\Program Files\\QGIS 3.44.15\\bin\\python-qgis-ltr.bat" gis\\build_qgis_project.py
QGIS Desktop -> Plugins -> Python Console:
    import runpy; runpy.run_path(r"<repo>\\gis\\build_qgis_project.py", run_name="__main__")
Linux (headless):
    QT_QPA_PLATFORM=offscreen python3 gis/build_qgis_project.py

Design decisions
* Project CRS = the GeoPackage's own site grid, a local Transverse Mercator
  projected CRS with a NOTIONAL origin at 0N 0E (k0=1, FE=FN=0) so site metres
  are unchanged and QGIS can always build the internal EPSG:4326 operation it
  needs for CRS bounds / full extent (see docs/qgis_crs_resolution.md).
  Ellipsoid = NONE so distances/areas are planar m / m2; the coordinate display
  is set to map CRS (site E/N metres), never lat/lon.
* The project is saved with RELATIVE paths, so the repository can be moved.
* The orientation indicator is labelled GRID NORTH (site grid +Y). The site
  is hypothetical; no surveyed/true north is implied.
* A separate QgsProject object is used, so running this from the QGIS
  console does not modify the project you currently have open.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
GPKG = HERE / "cedar_ridge_engineering.gpkg"
OUT_QGZ = HERE / "cedar_ridge_phase2.qgz"
PDF_DIR = HERE / "layouts_pdf"
PROTECTED = {"cedar_ridge_phase1.qgz", "cedar_ridge_phase1.qgs"}

from qgis.core import (Qgis, QgsApplication, QgsCategorizedSymbolRenderer, QgsCoordinateReferenceSystem, QgsFillSymbol,
                       QgsGraduatedSymbolRenderer, QgsLayerTree, QgsLayerTreeGroup, QgsLayoutExporter, QgsLayoutItemLabel,
                       QgsLayoutItemLegend, QgsLayoutItemMap, QgsLayoutItemPage, QgsLayoutItemPicture,
                       QgsLayoutItemScaleBar, QgsLayoutItemShape, QgsLayoutPoint, QgsLayoutSize,
                       QgsFeatureRequest, QgsExpression,
                       QgsLineSymbol, QgsMarkerSymbol, QgsPalLayerSettings, QgsPrintLayout, QgsProject,
                       QgsRectangle, QgsReferencedRectangle, QgsRendererCategory, QgsRendererRange,
                       QgsRuleBasedRenderer, QgsTextBufferSettings, QgsTextFormat, QgsUnitTypes,
                       QgsVectorLayer, QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtCore import QRectF
from qgis.core import QgsLegendRenderer, QgsLegendStyle
from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase

STANDALONE = QgsApplication.instance() is None
if STANDALONE:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QgsApplication([], False)
    _app.initQgis()

# ------------------------------------------------------------ palette
C_EXIST = "90,90,90"        # existing: grey, long dash
C_PROP_OH = "0,82,155"      # proposed OH: dark blue, solid
C_PROP_BR = "0,128,190"     # proposed OH branch
C_PROP_UG = "0,140,90"      # proposed UG: green, dash
C_ALT = "170,0,120"         # alternative: magenta, dash-dot
C_DER = "230,160,0"
C_EV = "120,60,170"
C_CRIT = "200,30,30"
C_WARN = "235,140,0"
C_OK = "40,140,60"
FONT = "Arial" if "Arial" in QFontDatabase().families() else "DejaVu Sans"
MONO = next((f for f in ("Consolas", "Courier New", "DejaVu Sans Mono") if f in QFontDatabase().families()), "Monospace")


def first_attr(obj, *names):
    for n in names:
        if hasattr(obj, n):
            return getattr(obj, n)
    raise AttributeError(names)


def fmt(size=8, bold=False, color="0,0,0", buffer=True):
    f = QgsTextFormat()
    font = QFont(FONT)
    font.setBold(bold)
    f.setFont(font)
    f.setSize(size)
    f.setColor(QColor(*[int(v) for v in color.split(",")]))
    if buffer:
        bs = QgsTextBufferSettings()
        bs.setEnabled(True)
        bs.setSize(0.8)
        bs.setColor(QColor(255, 255, 255))
        f.setBuffer(bs)
    return f


def label(layer, field_or_expr, size=7, max_scale_denom=None, line=False, color="0,0,0", is_expr=False, bold=False):
    s = QgsPalLayerSettings()
    s.fieldName = field_or_expr
    s.isExpression = is_expr
    s.enabled = True
    s.setFormat(fmt(size, bold, color))
    if line:
        s.placement = first_attr(Qgis.LabelPlacement, "Line") if hasattr(Qgis, "LabelPlacement") else QgsPalLayerSettings.Line
    if max_scale_denom:
        s.scaleVisibility = True
        s.minimumScale = max_scale_denom   # labels shown only when zoomed in beyond 1:max_scale_denom
        s.maximumScale = 0
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s))
    layer.setLabelsEnabled(True)


def line_sym(color, width, style="solid"):
    return QgsLineSymbol.createSimple({"line_color": color, "line_width": str(width), "line_style": style,
                                       "capstyle": "round", "joinstyle": "round"})


def marker(shape, color, size, outline="0,0,0", ow=0.25):
    return QgsMarkerSymbol.createSimple({"name": shape, "color": color, "outline_color": outline,
                                         "outline_width": str(ow), "size": str(size)})


def fill(color, outline, ow=0.3, ostyle="solid", alpha=255):
    c = color + f",{alpha}" if color.count(",") == 2 else color
    return QgsFillSymbol.createSimple({"color": c, "outline_color": outline, "outline_width": str(ow),
                                       "outline_style": ostyle})


def categorized(layer, field, cats):
    layer.setRenderer(QgsCategorizedSymbolRenderer(field, [QgsRendererCategory(v, s, l) for v, s, l in cats]))


def graduated(layer, field, ranges):
    layer.setRenderer(QgsGraduatedSymbolRenderer(field, [QgsRendererRange(lo, hi, s, l) for lo, hi, s, l in ranges]))


def rule_based(layer, rules):
    root = QgsRuleBasedRenderer.Rule(None)
    for expr, sym, lab in rules:
        r = QgsRuleBasedRenderer.Rule(sym, 0, 0, expr, lab)
        root.appendChild(r)
    layer.setRenderer(QgsRuleBasedRenderer(root))


# ------------------------------------------------------------ layers
def load(proj, group, layer_name, display, visible=True):
    lyr = QgsVectorLayer(f"{GPKG.as_posix()}|layername={layer_name}", display, "ogr")
    if not lyr.isValid():
        raise RuntimeError(f"Layer {layer_name} failed to load from {GPKG}")
    proj.addMapLayer(lyr, False)
    node = group.addLayer(lyr)
    node.setItemVisibilityChecked(visible)
    return lyr


def build_project():
    if OUT_QGZ.name in PROTECTED:
        raise SystemExit("Refusing to overwrite a protected Phase 1 project file")
    if not GPKG.exists():
        raise SystemExit(f"{GPKG} not found - run stage 1 first: python -m udp.build")
    proj = QgsProject()
    proj.setTitle("UDP-2026-001 Cedar Ridge 27.6 kV distribution extension - Phase 2 (HYPOTHETICAL)")
    proj.setFileName(str(OUT_QGZ))
    root = proj.layerTreeRoot()
    G = {n: root.addGroup(n) for n in (
        "01 Site and Development", "02 Existing Utility Infrastructure", "03 Proposed Overhead Distribution",
        "04 Proposed Underground Distribution", "05 Distribution Equipment and Loads",
        "06 Renewable Energy and EV Infrastructure", "07 Mechanical Engineering Analysis",
        "08 Electrical System Analysis (scenario S2 build-out peak)", "09 Alternative Feeder Designs",
        "10 Engineering Annotations")}
    L = {}
    # group order in the tree is top = drawn last, so add overlay groups first in UI order (already ordered above)
    # 10 annotations
    L["anno"] = load(proj, G["10 Engineering Annotations"], "anno_points", "Annotation notes")
    L["anno"].setRenderer(QgsCategorizedSymbolRenderer("kind", [QgsRendererCategory("node", marker("circle", "0,0,0,0", 0.1, "0,0,0,0"), "node note"),
                                                                 QgsRendererCategory("note", marker("circle", "0,0,0,0", 0.1, "0,0,0,0"), "map note")]))
    label(L["anno"], "text", 7, color="60,60,60")
    # 09 alternative
    L["f14"] = load(proj, G["09 Alternative Feeder Designs"], "alt_f14_schematic", "ALT-C new feeder F-14 (schematic)")
    L["f14"].setRenderer(QgsCategorizedSymbolRenderer("status", [QgsRendererCategory("ALTERNATIVE (ALT-C)", line_sym(C_ALT, 0.9, "dash dot"), "ALT-C new feeder F-14 (schematic)")]))
    label(L["f14"], "label", 7, line=True, color=C_ALT)
    # 08 electrical analysis (scenario-aware: S2 shown; fields for all scenarios exist)
    g8 = G["08 Electrical System Analysis (scenario S2 build-out peak)"]
    L["el_br"] = load(proj, g8, "el_branches", "Branch loading S2 [% ampacity]", visible=False)
    graduated(L["el_br"], "ldg_S2_pct", [
        (0, 25, line_sym(C_OK, 1.4), "0-25 % of ampacity"), (25, 50, line_sym("120,180,60", 1.4), "25-50 %"),
        (50, 80, line_sym(C_WARN, 1.6), "50-80 %"), (80, 100, line_sym("230,90,20", 1.8), "80-100 %"),
        (100, 1000, line_sym(C_CRIT, 2.2, "dash"), "> 100 % (overload)")])
    label(L["el_br"], "concat(\"branch_id\", ' ', format_number(\"I_S2_A\",0), ' A')", 6.5, is_expr=True, line=True)
    L["el_bus"] = load(proj, g8, "el_buses", "Bus voltage S2 [pu]", visible=False)
    graduated(L["el_bus"], "V_S2_pu", [
        (0.0, 0.95, marker("diamond", C_CRIT, 3.4), "< 0.95 pu (below assumed band)"),
        (0.95, 0.98, marker("diamond", C_WARN, 3.0), "0.95-0.98 pu"),
        (0.98, 1.02, marker("diamond", C_OK, 3.0), "0.98-1.02 pu"),
        (1.02, 1.05, marker("diamond", "0,120,200", 3.0), "1.02-1.05 pu"),
        (1.05, 2.0, marker("diamond", C_CRIT, 3.4), "> 1.05 pu (above assumed band)")])
    label(L["el_bus"], "concat(\"bus_id\", ' ', format_number(\"V_S2_pu\",3), ' pu')", 6.5, is_expr=True)
    L["el_tx"] = load(proj, g8, "eq_transformers", "Transformer loading at build-out [% nameplate]", visible=False)
    graduated(L["el_tx"], "loading_pct_buildout", [
        (0, 60, marker("square", C_OK, 2.0), "<= 60 %"), (60, 80, marker("square", "120,180,60", 2.0), "60-80 %"),
        (80, 100, marker("square", C_WARN, 2.2), "80-100 %"), (100, 1000, marker("square", C_CRIT, 2.6), "> 100 %")])
    proj.addMapLayer(QgsVectorLayer(f"{GPKG.as_posix()}|layername=el_feeder_results", "Feeder results (all scenarios, table)", "ogr"), False)
    L["fr_tbl"] = proj.mapLayersByName("Feeder results (all scenarios, table)")[0]
    g8.addLayer(L["fr_tbl"])
    proj.addMapLayer(QgsVectorLayer(f"{GPKG.as_posix()}|layername=el_scenarios", "Scenario catalogue (table)", "ogr"), False)
    g8.addLayer(proj.mapLayersByName("Scenario catalogue (table)")[0])
    # 07 mechanical analysis (thematic duplicates of poles/spans)
    g7 = G["07 Mechanical Engineering Analysis"]
    L["guys"] = load(proj, g7, "oh_guys", "Preliminary down guys (screening)")
    L["guys"].setRenderer(QgsCategorizedSymbolRenderer("status", [QgsRendererCategory("PRELIMINARY", line_sym("150,60,0", 0.35, "dash"), "Preliminary down guy to anchor")]))
    L["p_util"] = load(proj, g7, "oh_poles", "Pole utilization (unguyed, factored)", visible=False)
    categorized(L["p_util"], "util_band", [
        ("<=0.50", marker("circle", C_OK, 2.2), "<= 0.50 of assumed capacity"),
        ("0.50-0.80", marker("circle", "160,200,60", 2.2), "0.50-0.80"),
        ("0.80-1.00", marker("circle", C_WARN, 2.4), "0.80-1.00"),
        (">1.00 (guy/assess)", marker("circle", C_CRIT, 3.0), "> 1.00: guy / further assessment")])
    L["p_guy"] = load(proj, g7, "oh_poles", "Guying screening", visible=False)
    rule_based(L["p_guy"], [("\"guy_required\" = 1", marker("triangle", C_CRIT, 3.2), "Guy req'd (prelim.) + further assessment"),
                            ("\"guy_required\" = 0", marker("circle", "255,255,255", 1.8), "No guy required by screening")])
    label(L["p_guy"], "CASE WHEN \"guy_required\" THEN concat(\"pole_id\", ' ', \"n_guys\", ' guy(s)') END", 6.5, is_expr=True, color=C_CRIT)
    L["s_clr"] = load(proj, g7, "oh_spans", "Span clearance margin vs 6.0 m PLACEHOLDER", visible=False)
    graduated(L["s_clr"], "clear_margin_m", [
        (-100, 0, line_sym(C_CRIT, 1.8), "< 0 m (below screening value)"),
        (0, 1, line_sym(C_WARN, 1.6), "0-1 m margin"), (1, 100, line_sym(C_OK, 1.2), "> 1 m margin")])
    # 06 renewables / EV
    g6 = G["06 Renewable Energy and EV Infrastructure"]
    L["der"] = load(proj, g6, "der_sites", "Solar PV and BESS sites")
    categorized(L["der"], "der_id", [("PV-1", fill(C_DER, "170,110,0", 0.4, "solid", 70), "Solar PV array"),
                                     ("BESS-1", fill("200,120,0", "120,60,0", 0.5, "solid", 200), "BESS (ALT-B)")])
    label(L["der"], "label", 7.5, bold=True)
    L["ev"] = load(proj, g6, "ld_commercial", "EV charging hub")
    # NOTE: no setSubsetString() - in QGIS 3.34 it invalidated the local CRS of layers
    # loaded afterwards from the same GeoPackage. Filtering is done by the renderer.
    rule_based(L["ev"], [("\"load_id\" = 'EV-HUB-1'", marker("star", "200,170,255", 4.2, C_EV, 0.4), "EV DC fast-charging hub")])
    label(L["ev"], "CASE WHEN \"load_id\" = 'EV-HUB-1' THEN \"label\" END", 7, is_expr=True)
    # 05 equipment & loads
    g5 = G["05 Distribution Equipment and Loads"]
    L["sw"] = load(proj, g5, "eq_switching_protection", "Switching / protection (conceptual)")
    rule_based(L["sw"], [
        ("\"equip_id\" LIKE 'PMS-%'", marker("square", "255,255,255", 3.0, "0,0,0", 0.5), "Padmounted switchgear"),
        ("\"equip_id\" LIKE 'FCO-%'", marker("cross2", "0,0,0", 2.6, "0,0,0", 0.5), "Riser: cutouts + arresters"),
        ("\"equip_id\" LIKE 'NOP-%'", marker("circle", "255,255,255", 2.0, C_PROP_UG, 0.6), "UG loop normally-open point"),
        ("\"equip_id\" = 'SW-SP'", marker("square", "255,255,255", 3.4, C_ALT, 0.7), "SW-SP switch (ALT-C N.O. tie)"),
        ("\"equip_id\" = 'REC-DER'", marker("pentagon", "255,255,255", 3.0, C_DER, 0.7), "DER recloser")])
    label(L["sw"], "equip_id", 6.5, max_scale_denom=6000)
    L["tx"] = load(proj, g5, "eq_transformers", "Transformers")
    rule_based(L["tx"], [("\"category\" = 'Residential padmount'", marker("square", "255,255,255", 1.6, C_PROP_UG, 0.4), "50 kVA 1-ph padmount"),
                         ("\"category\" LIKE '3-ph%'", marker("square", "255,255,255", 3.0, "0,0,0", 0.6), "3-ph padmount / step-up xfmr")])
    label(L["tx"], "label", 6.5, max_scale_denom=4000)
    L["ld"] = load(proj, g5, "ld_commercial", "Commercial loads")
    rule_based(L["ld"], [("\"type\" = 'Commercial'", marker("triangle", "255,200,160", 3.6, "150,60,0", 0.4), "Commercial load")])
    label(L["ld"], "CASE WHEN \"type\" = 'Commercial' THEN \"label\" END", 7, is_expr=True)
    # 04 UG
    g4 = G["04 Proposed Underground Distribution"]
    L["ug"] = load(proj, g4, "ug_cables", "27.6 kV UG primary (proposed)")
    L["ug"].setRenderer(QgsCategorizedSymbolRenderer("status", [QgsRendererCategory("PROPOSED", line_sym(C_PROP_UG, 0.55, "dash"), "Proposed UG 27.6 kV cable")]))
    label(L["ug"], "label", 6.5, line=True, max_scale_denom=6000, color=C_PROP_UG)
    # 03 OH
    g3 = G["03 Proposed Overhead Distribution"]
    L["poles"] = load(proj, g3, "oh_poles", "Poles by structure type")
    rule_based(L["poles"], [
        ("\"structure\" = 'TANGENT'", marker("circle", "255,255,255", 1.8, "0,0,0", 0.35), "Tangent pole"),
        ("\"structure\" LIKE 'SMALL ANGLE%'", marker("diamond", "255,255,255", 3.0, "0,0,0", 0.5), "Small-angle pole (2-15 deg)"),
        ("\"structure\" LIKE 'LARGE ANGLE%'", marker("diamond", "0,0,0", 3.0), "Large-angle pole (15-60 deg)"),
        ("\"structure\" LIKE 'DEAD-END%'", marker("square", "0,0,0", 2.8), "Dead-end pole")])
    label(L["poles"], "pole_id", 6.5, max_scale_denom=3500)
    L["spans"] = load(proj, g3, "oh_spans", "Span lengths (labels)", visible=False)
    L["spans"].setRenderer(QgsCategorizedSymbolRenderer("status", [QgsRendererCategory("PROPOSED", line_sym("0,0,0,0", 0.1), "span (label carrier)")]))
    label(L["spans"], "concat(format_number(\"length_m\",1), ' m')", 6, is_expr=True, line=True, max_scale_denom=3500)
    L["oh"] = load(proj, g3, "oh_primary_lines", "27.6 kV OH primary (proposed)")
    categorized(L["oh"], "conductor", [("LINNET", line_sym(C_PROP_OH, 1.0), "Proposed OH trunk 27.6 kV, 336.4 ACSR"),
                                       ("PIGEON", line_sym(C_PROP_BR, 0.7), "Proposed OH branch 27.6 kV, 3/0 ACSR")])
    label(L["oh"], "label", 7.5, line=True, color=C_PROP_OH, bold=True)
    # 02 existing
    L["f12"] = load(proj, G["02 Existing Utility Infrastructure"], "ex_f12_feeder_schematic", "Existing feeder F-12 (schematic)")
    L["f12"].setRenderer(QgsCategorizedSymbolRenderer("status", [QgsRendererCategory("EXISTING", line_sym(C_EXIST, 1.2, "dash"), "Existing feeder F-12 (schematic)")]))
    label(L["f12"], "label", 7, line=True, color=C_EXIST)
    # 01 site
    g1 = G["01 Site and Development"]
    L["lots"] = load(proj, g1, "site_lots_indicative", "Indicative residential lots")
    L["lots"].setRenderer(QgsCategorizedSymbolRenderer("status", [QgsRendererCategory("INDICATIVE", marker("circle", "200,200,200", 0.9, "200,200,200", 0.0), "Indicative lot")]))
    L["subs"] = load(proj, g1, "site_subdivisions", "Residential subdivisions")
    categorized(L["subs"], "phase", [(1, fill("250,250,245", "110,110,110", 0.35, "dash", 255), "Subdivision - phase 1"),
                                     (2, fill("245,245,250", "110,110,110", 0.35, "dot", 255), "Subdivision - phase 2 (future)")])
    label(L["subs"], "label", 8, bold=True, color="80,80,80")
    L["road_cl"] = load(proj, g1, "site_road_centrelines", "Road centrelines")
    L["road_cl"].setRenderer(QgsCategorizedSymbolRenderer("status", [QgsRendererCategory(L["road_cl"].getFeature(1)["status"], line_sym("150,150,150", 0.25, "dash dot"), "Road centreline")]))
    label(L["road_cl"], "name", 7, line=True, color="120,120,120")
    L["road_ra"] = load(proj, g1, "site_road_allowance", "Road allowances (26 m)")
    L["road_ra"].setRenderer(QgsCategorizedSymbolRenderer("width_m", [QgsRendererCategory(26.0, fill("232,232,232", "200,200,200", 0.2), "Road allowance (26 m)")]))
    L["bnd"] = load(proj, g1, "site_development_boundary", "Development boundary")
    L["bnd"].setRenderer(QgsCategorizedSymbolRenderer("name", [QgsRendererCategory(L["bnd"].getFeature(1)["name"], fill("255,255,255", "60,60,60", 0.6, "dash", 0), "Development boundary")]))

    crs = QgsCoordinateReferenceSystem.fromWkt(L["oh"].crs().toWkt())
    if not crs.isValid():
        raise SystemExit("Local engineering CRS could not be read from the GeoPackage - aborting (project not written)")
    proj.setCrs(crs)
    proj.setEllipsoid("NONE")
    if hasattr(Qgis, "DistanceUnit"):
        proj.setDistanceUnits(Qgis.DistanceUnit.Meters)
        proj.setAreaUnits(Qgis.AreaUnit.SquareMeters)
    else:
        proj.setDistanceUnits(QgsUnitTypes.DistanceMeters)
        proj.setAreaUnits(QgsUnitTypes.AreaSquareMeters)
    proj.writeEntryBool("Paths", "/Absolute", False)
    ds = proj.displaySettings() if hasattr(proj, "displaySettings") else None
    if ds is not None and hasattr(ds, "setCoordinateType"):
        ds.setCoordinateType(Qgis.CoordinateDisplayType.MapCrs)   # E/N site metres in the status bar
    proj.writeEntry("PositionPrecision", "/Automatic", "false")
    proj.writeEntry("PositionPrecision", "/DecimalPlaces", "2")
    proj.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(QgsRectangle(-320, -580, 2120, 720), crs))
    for lyr in proj.mapLayers().values():
        if lyr.isSpatial():
            lyr.setCrs(crs)
    bad = [l.name() for l in proj.mapLayers().values() if l.isSpatial() and not l.crs().isValid()]
    if bad or not proj.crs().isValid():
        raise SystemExit(f"Invalid CRS on {bad} - aborting (project not written)")
    return proj, L, crs


# ------------------------------------------------------------ layouts
# Phase 3 correction B: every layout uses fixed, non-overlapping zones (mm, A3 landscape)
#   border 5..415 x 5..292 | banner y 10..21
#   MAP zone   x 10..280, y 24..287 (or 24..TABLE_Y-3 when a results table is present)
#   TABLE zone x 10..280, y TABLE_Y..287
#   LEGEND     x 285..410, y 24..NOTES_Y-3   (custom per-layout tree; auto-update OFF)
#   NOTES      x 285..410, y NOTES_Y..219
#   TITLE BLK  x 285..410, y 222..287
PAGE_W, PAGE_H = 420.0, 297.0
KEEP = []
MAP_X, MAP_Y, MAP_W, MAP_B = 10.0, 24.0, 270.0, 287.0
PX, PW = 285.0, 125.0   # right-hand panel x and width
TB_Y = 222.0
TABLE_H = 42.0
STD_SCALES = [500, 750, 1000, 1250, 1500, 2000, 2500, 3000, 4000, 5000, 6000, 7000, 7500, 8000, 9000, 10000, 12500, 15000]
ZONES = {}   # lid -> {zone: (x, y, w, h)} recorded for the layout-boundary QA check


def nice_segment(scale, target_mm=12.0):
    raw = scale * target_mm / 1000.0
    for v in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000):
        if v >= raw * 0.8:
            return v
    return 1000


def fit_scale(extent, w_mm, h_mm, margin=0.035):
    ex_w = (extent[2] - extent[0]) * (1 + 2 * margin)
    ex_h = (extent[3] - extent[1]) * (1 + 2 * margin)
    need = max(ex_w * 1000.0 / w_mm, ex_h * 1000.0 / h_mm)
    return next((s for s in STD_SCALES if s >= need), STD_SCALES[-1])


def union_extent(layers):
    xs0, ys0, xs1, ys1 = [], [], [], []
    for l in layers:
        e = l.extent()
        if e.isNull() or e.isEmpty() and e.width() == 0 and e.height() == 0:
            continue
        xs0.append(e.xMinimum()); ys0.append(e.yMinimum()); xs1.append(e.xMaximum()); ys1.append(e.yMaximum())
    return (min(xs0), min(ys0), max(xs1), max(ys1))


def add_label(layout, text, x, y, w, h, size=8, bold=False, halign=None, frame=False):
    it = QgsLayoutItemLabel(layout)
    it.setText(text)
    it.setTextFormat(fmt(size, bold, buffer=False))
    if halign is not None:
        it.setHAlign(halign)
    it.attemptMove(QgsLayoutPoint(x, y))
    it.attemptResize(QgsLayoutSize(w, h))
    it.setFrameEnabled(frame)
    layout.addLayoutItem(it)
    return it


def add_rect(layout, x, y, w, h, width=0.35, fillc="255,255,255,0"):
    r = QgsLayoutItemShape(layout)
    r.setShapeType(QgsLayoutItemShape.Rectangle)
    r.setSymbol(QgsFillSymbol.createSimple({"color": fillc, "outline_color": "0,0,0", "outline_width": str(width)}))
    r.attemptMove(QgsLayoutPoint(x, y))
    r.attemptResize(QgsLayoutSize(w, h))
    layout.addLayoutItem(r)
    return r


def title_block(layout, meta, lid, title, scale_txt):
    x0, y0, w, h = PX, TB_Y, PW, MAP_B - TB_Y
    add_rect(layout, x0, y0, w, h, 0.5)
    rows = [("PROJECT", f"{meta['project_no']}  Cedar Ridge 27.6 kV Distribution Extension"),
            ("CLIENT", "Cedar Ridge Developments Inc. (fictitious)"),
            ("TITLE", title), ("LAYOUT No.", f"{lid}     REV {meta['revision']}  ({meta['date']})"),
            ("SCALE", scale_txt + "   (A3 landscape)"),
            ("CRS", "Cedar Ridge Site Grid (hypothetical) - local TM, metres"),
            ("PREPARED", meta["prepared_by"] or "(author configurable)"), ("CHECKED", "Not checked - educational project")]
    rh = h / len(rows)
    for i, (k, v) in enumerate(rows):
        y = y0 + i * rh
        if i:
            add_rect(layout, x0, y, w, 0.01, 0.2)
        add_label(layout, k, x0 + 1.5, y + 0.8, 20, rh - 1, 6.5, True)
        add_label(layout, v, x0 + 21, y + 0.8, w - 22, rh - 1, 6.5 if k != "TITLE" else 7, k == "TITLE")


def build_legend(lay, m, legend_layers, x, y, w, h):
    """Custom legend restricted to `legend_layers`.

    Root cause of the Phase 2 overflow (L06/L07): the legend's model root was
    replaced with a stand-alone QgsLayerTree (setRootGroup).  That tree is not the
    legend's own custom layer tree, so on save the item serialised its (full)
    project tree and on reload the legend showed every project layer.  The fix:
    switch auto-update off FIRST (the legend then clones the project tree into its
    own custom tree), and edit *that* tree in place."""
    lg = QgsLayoutItemLegend(lay)
    lay.addLayoutItem(lg)
    lg.setTitle("LEGEND")
    lg.setLinkedMap(m)
    lg.setAutoUpdateModel(False)
    root = lg.model().rootGroup()
    root.removeAllChildren()
    for lyr in legend_layers:
        root.addLayer(lyr)
    for node in root.findLayers():
        r = node.layer().renderer()
        if r is not None and len(r.legendSymbolItems()) <= 1:
            QgsLegendRenderer.setNodeLegendStyle(node, QgsLegendStyle.Hidden)   # single symbol: no duplicate heading
        else:
            QgsLegendRenderer.setNodeLegendStyle(node, QgsLegendStyle.Subgroup)
    lg.updateLegend()
    n_items = sum(max(1, len(l.renderer().legendSymbolItems())) if l.renderer() else 1 for l in legend_layers)
    lg.setSplitLayer(True)
    lg.setColumnSpace(3)
    lg.setWrapString("|")
    lg.setSymbolWidth(6.0)
    lg.setSymbolHeight(3.2)
    lg.setResizeToContents(True)
    lg.attemptMove(QgsLayoutPoint(x, y))
    # readable fonts first (>= 6.5 pt labels); fall back to 2 columns, then modest spacing
    # reductions; never below 6.0 pt.
    for cols, lab, gap in ((1, 7.0, 1.2), (2, 7.0, 1.0), (2, 6.5, 0.8), (2, 6.0, 0.6)):
        if cols == 1 and n_items > 12:
            continue
        lg.setColumnCount(cols)
        for st, size, bold in ((QgsLegendStyle.Title, 8.5, True), (QgsLegendStyle.Subgroup, lab, True),
                               (QgsLegendStyle.SymbolLabel, lab, False)):
            lg.rstyle(st).setTextFormat(fmt(size, bold, buffer=False))
        lg.rstyle(QgsLegendStyle.Symbol).setMargin(QgsLegendStyle.Top, gap)
        lg.rstyle(QgsLegendStyle.SymbolLabel).setMargin(QgsLegendStyle.Top, gap)
        lg.adjustBoxSize()
        sz = lg.sizeWithUnits()
        if sz.width() <= w and sz.height() <= h:
            break
    lg.setFrameEnabled(False)
    return lg


def build_layout(proj, crs, meta, lid, title, layers, fit_layers, legend_layers, notes, table=None, extent=None):
    lay = QgsPrintLayout(proj)
    lay.initializeDefaults()
    lay.setName(f"{lid} {title}")
    lay.pageCollection().page(0).setPageSize("A3", QgsLayoutItemPage.Landscape)
    add_rect(lay, 5, 5, PAGE_W - 10, PAGE_H - 10, 0.7)
    add_rect(lay, 10, 10, PAGE_W - 20, 11, 0.4, "255,236,200,255")
    add_label(lay, "PRELIMINARY ENGINEERING DESIGN — NOT FOR CONSTRUCTION      |      HYPOTHETICAL SITE AND ASSETS — EDUCATIONAL PROJECT",
              12, 12, PAGE_W - 24, 8, 10, True)
    table_h = (table[4] if table is not None and len(table) > 4 else TABLE_H)
    table_y = MAP_B - table_h if table is not None else None
    map_h = (table_y - 3 if table is not None else MAP_B) - MAP_Y
    ext = extent or union_extent(fit_layers)
    scale = fit_scale(ext, MAP_W, map_h)
    m = QgsLayoutItemMap(lay)
    m.attemptMove(QgsLayoutPoint(MAP_X, MAP_Y))
    m.attemptResize(QgsLayoutSize(MAP_W, map_h))
    m.setCrs(crs)
    m.setLayers(layers)
    m.setKeepLayerSet(True)
    m.setKeepLayerStyles(False)
    cx, cy = (ext[0] + ext[2]) / 2, (ext[1] + ext[3]) / 2
    hw, hh = MAP_W * scale / 2000.0, map_h * scale / 2000.0
    m.zoomToExtent(QgsRectangle(cx - hw, cy - hh, cx + hw, cy + hh))   # centred on the content
    m.setScale(scale)
    m.setFrameEnabled(True)
    lay.addLayoutItem(m)
    # grid north indicator (NOT true north)
    pic = QgsLayoutItemPicture(lay)
    for base in QgsApplication.svgPaths():
        cand = Path(base) / "arrows" / "NorthArrow_02.svg"
        if cand.exists():
            pic.setPicturePath(str(cand))
            break
    pic.setLinkedMap(m)
    pic.setNorthMode(QgsLayoutItemPicture.GridNorth)
    mr = MAP_X + MAP_W
    pic.attemptMove(QgsLayoutPoint(mr - 22, MAP_Y + 4))
    pic.attemptResize(QgsLayoutSize(12, 14))
    lay.addLayoutItem(pic)
    add_label(lay, "GRID N\n(site grid +Y;\nnot true north)", mr - 30, MAP_Y + 18.5, 28, 12, 6.5, True,
              halign=first_attr(Qgis.AlignmentFlag, "AlignHCenter") if hasattr(Qgis, "AlignmentFlag") else None)
    sb = QgsLayoutItemScaleBar(lay)
    sb.setStyle("Single Box")
    sb.setLinkedMap(m)
    sb.setUnits(Qgis.DistanceUnit.Meters if hasattr(Qgis, "DistanceUnit") else QgsUnitTypes.DistanceMeters)
    seg = nice_segment(scale)
    sb.setUnitsPerSegment(seg)
    sb.setNumberOfSegments(4)
    sb.setNumberOfSegmentsLeft(0)
    sb.setUnitLabel("m")
    sb.setTextFormat(fmt(7, buffer=False))
    sb.setBackgroundEnabled(True)
    sb.attemptMove(QgsLayoutPoint(MAP_X + 4, MAP_Y + map_h - 14))
    lay.addLayoutItem(sb)
    sb.update()
    add_label(lay, f"Scale 1:{scale:,} at A3", MAP_X + 4, MAP_Y + map_h - 21, 60, 5, 7, True)
    # right panel: legend | notes | title block
    notes_lines = 1 + len(notes) + sum(len(n) // 70 for n in notes)
    notes_h = min(70.0, 4.0 + 3.3 * notes_lines)
    notes_y = TB_Y - 3 - notes_h
    leg_h = notes_y - 3 - MAP_Y
    build_legend(lay, m, legend_layers, PX, MAP_Y, PW, leg_h)
    nt = "NOTES\n" + "\n".join(f"{i + 1}. {n}" for i, n in enumerate(notes))
    nl = add_label(lay, nt, PX, notes_y, PW, notes_h, 6.5)
    nl.setMarginX(1.0)
    zones = {"map": (MAP_X, MAP_Y, MAP_W, map_h), "legend": (PX, MAP_Y, PW, leg_h),
             "notes": (PX, notes_y, PW, notes_h), "title": (PX, TB_Y, PW, MAP_B - TB_Y)}
    if table is not None:
        tbl_layer, filt, cols = table[:3]
        ttl = table[3] if len(table) > 3 else "FEEDER RESULTS (from el_feeder_results, generated at build time)"
        req = QgsFeatureRequest(QgsExpression(filt))
        cw = 13
        head = "".join(f"{h:>{cw}}" for _, h in cols)
        rows = []
        for ft in tbl_layer.getFeatures(req):
            cells = []
            for fld, _ in cols:
                v = ft[fld]
                if v is None or str(v) == "NULL" or (isinstance(v, float) and v != v):
                    v = "-"
                elif isinstance(v, bool):
                    v = "yes" if v else "no"
                cells.append(f"{v:>{cw}.3f}" if isinstance(v, float) and abs(v) < 10 else
                             f"{v:>{cw}.1f}" if isinstance(v, float) else f"{str(v):>{cw}}")
            rows.append("".join(cells))
        it = QgsLayoutItemLabel(lay)
        it.setText(ttl + "\n" + head + "\n" + "\n".join(rows))
        fs = 7.5 if len(rows) > 8 else 8.0
        f = fmt(fs, buffer=False)
        mono = QFont(MONO)
        f.setFont(mono)
        f.setSize(fs)
        it.setTextFormat(f)
        it.setBackgroundEnabled(True)
        it.setFrameEnabled(True)
        it.setMarginX(2.0)
        it.attemptMove(QgsLayoutPoint(MAP_X, table_y))
        it.attemptResize(QgsLayoutSize(MAP_W, table_h))
        lay.addLayoutItem(it)
        zones["table"] = (MAP_X, table_y, MAP_W, table_h)
    ZONES[lid] = {"zones": zones, "scale": scale, "scalebar_segment_m": seg}
    title_block(lay, meta, lid, title, f"1:{scale:,}")
    proj.layoutManager().addLayout(lay)
    return lay


def build_layouts(proj, L, crs, meta):
    base = [L["bnd"], L["road_ra"], L["road_cl"], L["subs"]]
    full = (-300, -560, 2100, 720)
    ohx = (-120, -60, 1720, 700)
    std_notes = ["Hypothetical site, feeders, loads and assets; local site grid in metres (not georeferenced).",
                 "Assumed criteria (planning limit, clearances, loading) are illustrative - see docs/assumptions_register.csv.",
                 "Not a CSA / utility-standard compliance statement."]
    defs = [
        ("UDP-GIS-L01", "Overall utility infrastructure site plan",
         [L["anno"], L["f14"], L["der"], L["ev"], L["sw"], L["tx"], L["ld"], L["ug"], L["poles"], L["oh"], L["f12"], L["lots"], L["subs"], L["road_cl"], L["road_ra"], L["bnd"]],
         [L["bnd"], L["f12"], L["f14"], L["oh"], L["ug"]], [L["oh"], L["ug"], L["f12"], L["f14"], L["poles"], L["tx"], L["sw"], L["ld"], L["ev"], L["der"], L["subs"], L["road_ra"], L["bnd"]],
         ["Existing = grey long-dash; proposed = solid (OH) / dashed (UG); alternative = magenta dash-dot."] + std_notes, None),
        ("UDP-GIS-L02", "Overhead 27.6 kV distribution network plan",
         [L["anno"], L["poles"], L["oh"], L["f12"], L["sw"]] + base, [L["oh"], L["poles"], L["sw"]],
         [L["oh"], L["poles"], L["f12"], L["sw"], L["road_ra"]],
         ["Poles placed at route vertices + equal spacing, max span 45 m (ASM-G01).", "Structure class from deflection angle: tangent <=2, small angle <=15, large angle <=60 deg (ASM-P06)."] + std_notes, None),
        ("UDP-GIS-L03", "Utility pole and span arrangement (trunk OH-T1, T001-T015, chainage 0-600 m)",
         [L["spans"], L["poles"], L["guys"], L["oh"], L["sw"], L["road_cl"], L["road_ra"]], (-8, -15, 612, 60),
         [L["oh"], L["poles"], L["guys"], L["sw"]],
         ["Span labels = horizontal span length (m) from GIS geometry; identical to span schedule.", "Full pole/span data: outputs/schedules/*.csv and drawing UDP-E-004/E-014."] + std_notes,
         (L["poles"], "\"pole_id\" LIKE 'T%' AND \"x\" <= 640",
          [("pole_id", "Pole"), ("chainage_m", "Chain. [m]"), ("structure", "Structure"), ("deflection_deg", "Defl [deg]"),
           ("span_ahead_m", "Span ah.[m]"), ("utilization_unguyed", "Util unguy"), ("n_guys", "Guys"), ("guy_utilization", "Guy util")],
          "POLE SCHEDULE EXTRACT T001-T015 (from oh_poles, generated at build time; screening values)", 80)),
        ("UDP-GIS-L04", "Underground 27.6 kV distribution infrastructure plan",
         [L["sw"], L["tx"], L["ug"], L["oh"], L["lots"]] + base, [L["ug"], L["tx"], L["bnd"]],
         [L["ug"], L["tx"], L["sw"], L["oh"], L["subs"]],
         ["Residential loops are open loops fed from a riser/switchgear with a mid-loop NOP.", "Padmount count from diversified demand at 60% EV (6 homes / 50 kVA)."] + std_notes, None),
        ("UDP-GIS-L05", "Solar PV, BESS and EV charging infrastructure plan",
         [L["anno"], L["der"], L["ev"], L["sw"], L["tx"], L["ug"], L["poles"], L["oh"]] + base, (1440, -470, 2000, 220),
         [L["der"], L["ev"], L["sw"], L["tx"], L["ug"], L["oh"], L["poles"]],
         ["PV-1 2 MWac and BESS-1 1 MW/4 MWh connect via PMS-J4 and REC-DER; protection settings NOT determined.", "EV-HUB-1: 4 x 150 kW (phase 1), 8 x 150 kW at build-out."] + std_notes, None),
        ("UDP-GIS-L06", "Pole mechanical loading and guying screening",
         [L["s_clr"], L["p_guy"], L["guys"], L["p_util"], L["oh"]] + base, [L["p_util"], L["guys"], L["s_clr"], L["bnd"]],
         [L["p_util"], L["p_guy"], L["guys"], L["s_clr"]],
         ["Loading case: NESC 250B Heavy PROXY (12.7 mm ice, 190 Pa, -17.8 C); NESC Grade B style factors (PROXY).",
          "Utilization = factored GL moment / (0.65 x assumed capacity). SCREENING ONLY - no buckling, anchor or soil check.",
          "Clearance margin vs 6.0 m PLACEHOLDER, lowest conductor (neutral), worst of 75 C / ice."] + std_notes[:1], None),
        ("UDP-GIS-L07", "Electrical voltage and equipment loading map - scenario S2 build-out peak",
         [L["el_bus"], L["el_br"], L["el_tx"], L["oh"], L["f12"]] + base, [L["el_br"], L["el_bus"], L["bnd"]],
         [L["el_br"], L["el_bus"], L["el_tx"]],
         ["Scenario S2 = build-out winter peak, year 10 (fields for all scenarios in el_buses / el_branches).",
          "Feeder head current vs ASSUMED planning limit (ASM-S05) - not a breaker rating."] + std_notes[:1],
         (L["fr_tbl"], "\"scenario_id\" IN ('S2','ALT-B','ALT-C')",
          [("scenario_id", "Scenario"), ("feeder", "Feeder"), ("I_head_A", "I head [A]"), ("planning_limit_A", "Limit [A]"),
           ("loading_pct_of_planning_limit", "% of limit"), ("remaining_capacity_A", "Margin [A]"), ("V_min_pu", "Vmin [pu]")])),
        ("UDP-GIS-L08", "Dedicated feeder F-14 alternative (ALT-C)",
         [L["anno"], L["f14"], L["sw"], L["f12"], L["oh"], L["ug"]] + base, [L["f14"], L["f12"], L["oh"], L["bnd"]],
         [L["f14"], L["f12"], L["sw"], L["oh"], L["ug"]],
         ["ALT-C: SW-SP opened as normally-open tie; development fed by new F-14 (8.0 km 477 ACSR, route TBD).",
          "F-12 retains its existing load; F-14 carries Cedar Ridge build-out."] + std_notes[:1],
         (L["fr_tbl"], "\"scenario_id\" = 'ALT-C'",
          [("feeder", "Feeder"), ("I_head_A", "I head [A]"), ("P_head_MW", "P [MW]"), ("Q_head_Mvar", "Q [Mvar]"),
           ("planning_limit_A", "Limit [A]"), ("loading_pct_of_planning_limit", "% of limit"), ("losses_kW", "Losses [kW]")])),
    ]
    out = []
    for lid, title, layers, fit, leg, notes, table in defs:
        if os.environ.get("UDP_DEBUG"):
            print("layout", lid, flush=True)
        ext = fit if isinstance(fit, tuple) else None
        out.append(build_layout(proj, crs, meta, lid, title, layers, fit if ext is None else [], leg, notes, table, ext))
    return out


def export_pdfs(layouts):
    PDF_DIR.mkdir(exist_ok=True)
    results = []
    for lay in layouts:
        fn = PDF_DIR / (lay.name().split(" ")[0] + ".pdf")
        ex = QgsLayoutExporter(lay)
        st = QgsLayoutExporter.PdfExportSettings()
        st.rasterizeWholeImage = False
        r = ex.exportToPdf(str(fn), st)
        results.append((lay.name(), fn.name, int(r) if not hasattr(r, "value") else r.value))
    return results


def layout_qa(proj):
    """Geometric QA of the RELOADED layouts: every item inside the border, legend
    restricted to its custom layer list and inside its zone, no overlap between
    map / table / legend / notes / title block."""
    import json
    rep = {}
    for lay in proj.layoutManager().layouts():
        lid = lay.name().split(" ")[0]
        items = [i for i in lay.items() if hasattr(i, "sizeWithUnits") and hasattr(i, "positionWithUnits")
                 and not isinstance(i, QgsLayoutItemPage)]
        out_of_border, legends = [], []
        for it in items:
            p, sz = it.positionWithUnits(), it.sizeWithUnits()
            x0, y0, x1, y1 = p.x(), p.y(), p.x() + sz.width(), p.y() + sz.height()
            if x0 < 4.99 or y0 < 4.99 or x1 > PAGE_W - 4.99 or y1 > PAGE_H - 4.99:
                out_of_border.append((type(it).__name__, round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)))
            if isinstance(it, QgsLayoutItemLegend):
                legends.append({"layers": [n.layer().name() for n in it.model().rootGroup().findLayers()],
                                "bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
                                "auto_update": it.autoUpdateModel()})
        z = ZONES.get(lid, {}).get("zones", {})
        overlap = []
        names = list(z)
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = z[names[i]], z[names[j]]
                if a[0] < b[0] + b[2] - 0.01 and b[0] < a[0] + a[2] - 0.01 and a[1] < b[1] + b[3] - 0.01 and b[1] < a[1] + a[3] - 0.01:
                    overlap.append((names[i], names[j]))
        leg_ok = True
        if legends and "legend" in z:
            lx, ly, lw, lh = z["legend"]
            bb = legends[0]["bbox"]
            leg_ok = bb[2] <= lx + lw + 0.5 and bb[3] <= ly + lh + 0.5
        rep[lid] = {"items_outside_border": out_of_border, "zone_overlaps": overlap, "legend": legends,
                    "legend_within_zone": leg_ok, **{k: v for k, v in ZONES.get(lid, {}).items() if k != "zones"},
                    "zones": z}
    (HERE / "layout_qa.json").write_text(json.dumps(rep, indent=1))
    return rep


def main():
    import json
    import time
    t0 = time.perf_counter()
    basis = json.loads((ROOT / "data" / "inputs" / "design_basis.json").read_text())
    meta = {**basis["meta"], "prepared_by": basis["meta"].get("prepared_by", "")}
    print("[QGIS 1/4] building project and layers ...", flush=True)
    proj, L, crs = build_project()
    print("[QGIS 2/4] building 8 print layouts ...", flush=True)
    layouts = build_layouts(proj, L, crs, meta)
    ok = proj.write(str(OUT_QGZ))
    print(f"Project written: {OUT_QGZ.relative_to(ROOT)} ({'ok' if ok else 'FAILED'}), CRS: {crs.description()}, "
          f"map units: {QgsUnitTypes.toString(crs.mapUnits())}, ellipsoid: {proj.ellipsoid()}")
    # export from a FRESH reload of the saved file, so the PDFs show what the user will open
    print("[QGIS 3/4] reloading saved project and exporting PDFs ...", flush=True)
    re_proj = QgsProject()
    if not re_proj.read(str(OUT_QGZ)):
        raise SystemExit("Saved project could not be re-read")
    for name, fn, code in export_pdfs(re_proj.layoutManager().layouts()):
        print(f"  layout {name}: {fn} -> {'Success' if code == 0 else f'ERROR code {code}'}")
    print("[QGIS 4/4] layout QA (borders, legend content, zone overlap) ...", flush=True)
    rep = layout_qa(re_proj)
    bad = {k: v for k, v in rep.items() if v["items_outside_border"] or v["zone_overlaps"] or not v["legend_within_zone"]}
    for k, v in rep.items():
        print(f"  {k}: scale 1:{v.get('scale')}, legend layers {len(v['legend'][0]['layers']) if v['legend'] else 0}, "
              f"outside border {len(v['items_outside_border'])}, overlaps {len(v['zone_overlaps'])}, legend fits {v['legend_within_zone']}")
    print(f"QGIS stage {'PASSED' if not bad else 'COMPLETED WITH LAYOUT QA FAILURES: ' + ', '.join(bad)} in {time.perf_counter() - t0:.1f} s")
    return proj


if __name__ == "__main__":
    main()
    if STANDALONE:
        _app.exitQgis()
