# QGIS CRS resolution (Phase 3, correction A)

## Symptom (user, QGIS 3.44.15, Windows)
Opening `cedar_ridge_phase2.qgz` logged *"No transform available between EPSG:4326 - WGS 84 and Cedar Ridge Site Grid (hypothetical)"* with *"Unknown error (code 4096)"* (22 messages). Setting the project to *No CRS* hid the message but produced *Unknown Units*, so measurements and scale bars were meaningless.

## Investigation (what was actually executed)
Executed headless with **QGIS 3.44.14** (conda-forge build, the closest version available in the developer environment) and **QGIS 3.34.4**. QGIS **3.44.15 was not executed** by the developer.

| Check | Finding |
|---|---|
| GeoPackage `gpkg_spatial_ref_sys` | Phase 2 stored a WKT2 `ENGCRS` (engineering CRS, datum `EDATUM`, no ellipsoid). |
| Layer CRS vs project CRS | Identical. Not the cause. |
| Transform context | Empty. Not the cause. |
| Message-log stage tracking (`gis/diagnose_qgis_crs.py` precursor) | The message appears at `QgsMapCanvas.zoomToFullExtent()` / `viewSettings().fullExtent()` and whenever QGIS asks for `crs().bounds()`. These calls build an operation to **EPSG:4326**. |
| Root cause | An ENGCRS has no geodetic datum, so PROJ cannot build *any* operation to EPSG:4326 → code 4096. Removing the table layers or presetting the full extent did not stop it. Version differences: 3.34 logged one message with empty CRS names; 3.44 names both CRSs - same cause. |

## Fix adopted - local Transverse Mercator with a notional origin
The site grid is now expressed as a **projected** CRS:

`PROJCRS["Cedar Ridge Site Grid (hypothetical; local TM, notional origin 0N 0E)"]`, Transverse Mercator, latitude/longitude of origin 0°, k₀ = 1, false easting = false northing = 0, GRS 1980 ellipsoid, metres. (`src/udp/site.py: SITE_CRS_WKT`; the old definition is kept as `LEGACY_ENGCRS_WKT` for reference.)

**Why this is not "assigning a real-world CRS to fictional coordinates":** no EPSG code is used, and no real location is implied. The origin is a mathematical device that lets PROJ form the internal geographic operation QGIS needs. The CRS name, the WKT `REMARK` and the title blocks say "hypothetical / notional". The latitude/longitude QGIS could compute (≈0.014° E, 0.006° N for the far corner) is a **meaningless artefact** and the project's coordinate display is set to **map CRS** (site E/N metres), so users never see it.

**Why geometry is preserved:** coordinates in the GeoPackage are written unchanged (T001 is still `POINT(0 11)`); only the CRS definition changed. Within the ~2 km site, the TM point scale factor at the central meridian differs from 1 by less than 1×10⁻⁷, and the project measures **planimetrically** (ellipsoid = NONE), so a measured span is the engineering span (verify script: S-T001-T002 = 42.857 m measured vs 42.857 m schedule).

**Limitations:** the site is still not georeferenced - it cannot be overlaid on real basemaps, and it must never be reprojected to a real CRS. If the project ever moves to a real site, replace the CRS with the surveyed projected CRS (e.g., an MTM/UTM zone) and transform the data properly.

## Project settings written by `gis/build_qgis_project.py`
Project CRS = layer CRS (site grid), ellipsoid **NONE**, distance units **m**, area units **m²**, coordinate display **map CRS**, 2 decimals, **relative paths**, default view extent set, every layout map in the same CRS, scale bars in metres.

## Verification (executed)
`gis/verify_qgis_project.py` reopens the saved project in a fresh `QgsProject` and now also creates a `QgsMapCanvas`, runs `zoomToFullExtent()` and checks that legends use custom layer lists. Results (both versions): **RESULT: ALL PASS**, zero messages containing "4326" or "No transform".

## Windows diagnostic
`scripts\diagnose_qgis.ps1` (runs `gis\diagnose_qgis_crs.py` with QGIS's Python) writes `gis\qgis_crs_diagnostic.txt` with QGIS/GDAL versions, project CRS WKT and type, ellipsoid, units, coordinate display, every layer CRS, the GeoPackage CRS rows, each layout map CRS, a site-grid → EPSG:4326 transform attempt, a canvas full-extent test and every message-log line mentioning *transform*. Please run it on QGIS 3.44.15 and send the text file if any message remains.
