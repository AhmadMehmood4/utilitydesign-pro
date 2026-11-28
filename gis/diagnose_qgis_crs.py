"""QGIS CRS / transform diagnostic (read-only; writes gis/qgis_crs_diagnostic.txt).

Run in the QGIS Python runtime, e.g. on Windows:
    scripts\\diagnose_qgis.ps1
or  "C:\\Program Files\\QGIS 3.44.15\\bin\\python-qgis-ltr.bat" gis\\diagnose_qgis_crs.py [project.qgz]

Reports: QGIS / PROJ / GDAL versions, project CRS (WKT + type), ellipsoid,
distance/area units, coordinate display, every layer CRS, the CRS rows stored in
the GeoPackage (gpkg_spatial_ref_sys), each layout map CRS, a site-grid -> EPSG:4326
transform attempt, a canvas zoomToFullExtent, and every message-log line containing
"transform" captured while doing all of the above.  It never saves the project.
"""
import os
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from qgis.core import (Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
                       QgsLayoutItemMap, QgsPointXY, QgsProject)
from osgeo import gdal

standalone = QgsApplication.instance() is None
if standalone:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QgsApplication([], True)
    app.initQgis()
log = []
QgsApplication.messageLog().messageReceived.connect(lambda m, t, l: log.append(f"[{t}] {m}"))
qgz = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "cedar_ridge_phase2.qgz"
out = []
w = out.append
w(f"QGIS {Qgis.version()}  |  GDAL {gdal.__version__}  |  PROJ {getattr(QgsCoordinateReferenceSystem, 'projVersionMajor', lambda: '?')()}"
  f".{getattr(QgsCoordinateReferenceSystem, 'projVersionMinor', lambda: '?')()}")
w(f"Project file: {qgz}")
P = QgsProject()
w(f"read ok: {P.read(str(qgz))}")
c = P.crs()
w(f"Project CRS: {c.description()} | valid {c.isValid()} | type {c.type() if hasattr(c, 'type') else '?'} | "
  f"map units {c.mapUnits()} | authid '{c.authid()}'")
w(f"Ellipsoid: {P.ellipsoid()} | distance units {P.distanceUnits()} | area units {P.areaUnits()}")
ds = P.displaySettings() if hasattr(P, "displaySettings") else None
if ds is not None and hasattr(ds, "coordinateType"):
    w(f"Coordinate display type: {ds.coordinateType()}")
w("Project CRS WKT:\n  " + c.toWkt(Qgis.CrsWktVariant.Wkt2_2019Simplified if hasattr(Qgis, "CrsWktVariant") else 0)[:900])
w("\nLayers:")
for l in P.mapLayers().values():
    w(f"  {l.name()[:45]:45} valid={l.isValid()} spatial={l.isSpatial()} crs='{l.crs().description()}' same={l.crs() == c}")
gp = HERE / "cedar_ridge_engineering.gpkg"
if gp.exists():
    w("\ngpkg_spatial_ref_sys:")
    con = sqlite3.connect(str(gp))
    for r in con.execute("select srs_id, srs_name, organization, organization_coordsys_id, substr(definition,1,90) from gpkg_spatial_ref_sys"):
        w(f"  {r}")
    con.close()
w("\nLayout map items:")
for lay in P.layoutManager().layouts():
    for it in lay.items():
        if isinstance(it, QgsLayoutItemMap):
            w(f"  {lay.name()[:40]:40} crs='{it.crs().description()}' scale=1:{it.scale():.0f}")
w("\nTransform site grid -> EPSG:4326 (QGIS needs this internally for CRS bounds / full extent):")
try:
    tr = QgsCoordinateTransform(c, QgsCoordinateReferenceSystem("EPSG:4326"), P)
    p = tr.transform(QgsPointXY(1600, 640))
    w(f"  OK  (1600, 640) -> ({p.x():.6f}, {p.y():.6f})  [notional lat/lon - NOT a real location]")
except Exception as e:
    w(f"  FAILED: {e}")
try:
    from qgis.gui import QgsMapCanvas
    cv = QgsMapCanvas()
    cv.setDestinationCrs(c)
    cv.setLayers([l for l in P.mapLayers().values() if l.isSpatial()])
    cv.zoomToFullExtent()
    w(f"Canvas full extent: {cv.extent().toString(1)}")
except Exception as e:
    w(f"Canvas test failed: {e!r}")
tlog = [m for m in log if "transform" in m.lower() or "4326" in m]
w(f"\nMessage-log lines mentioning transform/4326: {len(tlog)}")
for m in tlog[:30]:
    w("  " + m)
w("\nDIAGNOSIS: " + ("NO transform problems detected." if not tlog else
                     "Transform messages present - compare project CRS above with the expected "
                     "'Cedar Ridge Site Grid (hypothetical; local TM, notional origin 0N 0E)'. If the CRS is the old "
                     "ENGCRS, the project/GeoPackage are from Phase 2: rerun stage 1 (gis) and stage 2."))
txt = "\n".join(out)
print(txt)
(HERE / "qgis_crs_diagnostic.txt").write_text(txt, encoding="utf-8")
if standalone:
    app.exitQgis()
