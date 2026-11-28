"""Independent check of the saved QGIS project (run with QGIS Python).
Reopens gis/cedar_ridge_phase2.qgz in a fresh QgsProject and reports PASS/FAIL
for: CRS validity, one CRS for all spatial layers, ellipsoid NONE (planar
metres), relative paths, layer validity, 8 layouts, and a measured span length
vs. the engineering value."""
import os, sys, zipfile, re
from pathlib import Path
from qgis.core import (QgsApplication, QgsProject, QgsDistanceArea, QgsUnitTypes)
# Run with:  python-qgis-ltr.bat gis\verify_qgis_project.py   (Windows)  |  python3 gis/verify_qgis_project.py (Linux)
HERE = Path(__file__).resolve().parent
standalone = QgsApplication.instance() is None
if standalone:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QgsApplication([], True); app.initQgis()
msgs = []
QgsApplication.messageLog().messageReceived.connect(lambda m, t, l: msgs.append(m))
P = QgsProject()
ok = P.read(str(HERE / "cedar_ridge_phase2.qgz"))
checks = []
def chk(name, cond, info=""):
    checks.append((name, bool(cond), info))
chk("project reads", ok)
chk("project CRS valid", P.crs().isValid(), P.crs().description())
chk("project CRS is local site grid", "Cedar Ridge Site Grid" in P.crs().description())
chk("map units metres", QgsUnitTypes.toString(P.crs().mapUnits()).lower().startswith("met"))
chk("ellipsoid NONE (planar measurement)", P.ellipsoid() == "NONE", P.ellipsoid())
sp = [l for l in P.mapLayers().values() if l.isSpatial()]
chk("all layers valid", all(l.isValid() for l in P.mapLayers().values()))
chk("all spatial layers share project CRS", all(l.crs() == P.crs() for l in sp), f"{len(sp)} spatial layers")
chk("8 print layouts", len(P.layoutManager().layouts()) == 8)
x = zipfile.ZipFile(HERE / "cedar_ridge_phase2.qgz").read("cedar_ridge_phase2.qgs").decode()
chk("relative data paths", all(s.startswith("./") for s in re.findall(r"<datasource>([^<|]+)", x)))
lyr = P.mapLayersByName("Span lengths (labels)")[0]
da = QgsDistanceArea(); da.setSourceCrs(P.crs(), P.transformContext()); da.setEllipsoid(P.ellipsoid())
f = next(lyr.getFeatures())
m = da.measureLength(f.geometry())
chk("measured span == engineering length", abs(m - f["length_m"]) < 0.01, f"{f['span_id']}: {m:.3f} m vs {f['length_m']}")
# Canvas full-extent test: this is the operation that raised "No transform available
# ... EPSG:4326 (code 4096)" with the Phase 2 ENGCRS.  It exercises CRS bounds.
try:
    from qgis.gui import QgsMapCanvas
    cv = QgsMapCanvas()
    cv.setDestinationCrs(P.crs())
    cv.setLayers([l for l in sp])
    cv.zoomToFullExtent()
    fe = P.viewSettings().fullExtent()
    chk("canvas zoomToFullExtent + project full extent", not fe.isEmpty(), f"{fe.toString(0)}")
except Exception as e:
    chk("canvas zoomToFullExtent + project full extent", False, repr(e))
# Note: P.crs().bounds() is Null for this CRS because the WKT carries no USAGE/area of
# use (deliberately: the notional origin has no real-world area).  That is not an error.
# legends restricted to custom layer lists (Phase 2 defect: full tree after reload)
from qgis.core import QgsLayoutItemLegend
nleg = {l.name().split(" ")[0]: [len(i.model().rootGroup().findLayers()) for i in l.items() if isinstance(i, QgsLayoutItemLegend)]
        for l in P.layoutManager().layouts()}
chk("every layout legend uses a custom layer list (< all project layers)",
    all(v and v[0] < len(P.mapLayers()) - 4 for v in nleg.values()), str(nleg))
bad = [s for s in msgs if "4326" in s or "No transform" in s]
chk("no 'No transform available' / EPSG:4326 messages", not bad, "; ".join(bad[:3]))
for n, c, i in checks:
    print(f"{'PASS' if c else 'FAIL'}  {n}  {i}")
other = [s for s in msgs if "transform" in s.lower() and s not in bad]
if other:
    print(f"NOTE  {len(other)} other transform message(s) on load (not a failure; origin not identified): {other[0]}")
print("RESULT:", "ALL PASS" if all(c for _, c, _ in checks) else "FAILURES PRESENT")
if standalone:
    app.exitQgis()
