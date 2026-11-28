"""Builds the hypothetical Cedar Ridge asset inventory and GIS layers from the
design basis. The same asset IDs are used by the power-flow model, the CAD
generator and the cost estimate, so every deliverable describes one design.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, Point, Polygon

from . import poles as P
from .electrical import ResidentialDemandModel, homes_per_transformer

ROOT = Path(__file__).resolve().parents[2]
# Phase 3 correction A (see docs/qgis_crs_resolution.md):
# The Phase 1/2 ENGCRS (engineering CRS with no geodetic datum) is valid WKT2 but
# QGIS cannot build *any* coordinate operation from it to EPSG:4326, which QGIS
# needs internally for CRS bounds / canvas full-extent -> "No transform available"
# (code 4096).  The site grid is therefore expressed as a local Transverse Mercator
# projected CRS with a NOTIONAL origin at 0N 0E, k0 = 1, FE = FN = 0.  Site
# coordinates (metres) are numerically unchanged; within the ~2 km site the TM
# point scale factor differs from 1 by < 1e-7, and the project measures
# planimetrically (ellipsoid NONE).  The geographic coordinates that QGIS could
# display (near 0N 0E, Gulf of Guinea) are a mathematical artefact, NOT a location.
SITE_CRS_NAME = "Cedar Ridge Site Grid (hypothetical; local TM, notional origin 0N 0E)"
SITE_CRS_WKT = (
    'PROJCRS["' + SITE_CRS_NAME + '",'
    'BASEGEOGCRS["Notional geodetic frame (GRS 1980) - mathematical device only",'
    'DATUM["Notional datum based on GRS 1980 ellipsoid",'
    'ELLIPSOID["GRS 1980",6378137,298.257222101,LENGTHUNIT["metre",1]]],'
    'PRIMEM["Greenwich",0,ANGLEUNIT["degree",0.0174532925199433]]],'
    'CONVERSION["Cedar Ridge notional TM",METHOD["Transverse Mercator",ID["EPSG",9807]],'
    'PARAMETER["Latitude of natural origin",0,ANGLEUNIT["degree",0.0174532925199433],ID["EPSG",8801]],'
    'PARAMETER["Longitude of natural origin",0,ANGLEUNIT["degree",0.0174532925199433],ID["EPSG",8802]],'
    'PARAMETER["Scale factor at natural origin",1,SCALEUNIT["unity",1],ID["EPSG",8805]],'
    'PARAMETER["False easting",0,LENGTHUNIT["metre",1],ID["EPSG",8806]],'
    'PARAMETER["False northing",0,LENGTHUNIT["metre",1],ID["EPSG",8807]]],'
    'CS[Cartesian,2],AXIS["easting (E)",east,ORDER[1],LENGTHUNIT["metre",1]],'
    'AXIS["northing (N)",north,ORDER[2],LENGTHUNIT["metre",1]],'
    'REMARK["HYPOTHETICAL site grid. Origin is notional; do not interpret lat/lon."]]'
)
# Legacy definition kept for documentation / diagnostics only.
LEGACY_ENGCRS_WKT = (
    'ENGCRS["Cedar Ridge Site Grid (hypothetical)",'
    'EDATUM["Cedar Ridge local site datum"],CS[Cartesian,2],'
    'AXIS["easting (X)",east,ORDER[1],LENGTHUNIT["metre",1]],'
    'AXIS["northing (Y)",north,ORDER[2],LENGTHUNIT["metre",1]]]'
)
HYPOTHETICAL = "HYPOTHETICAL - educational design, not real infrastructure"


def load_basis(path: Path | None = None) -> dict:
    """Delegates to udp.config.load_basis (normalises + activates conductor library)."""
    from .config import load_basis as _lb
    return _lb(path)


def pole_schedule(basis: dict) -> pd.DataFrame:
    """Place and classify poles on the trunk and the branch."""
    max_span = basis["overhead"]["max_span_m"]
    rows = []
    lines = [("T", basis["overhead_trunk"]["id"], basis["overhead_trunk"]["pole_line"],
              basis["overhead_trunk"]["conductor"]),
             ("B", basis["overhead_branch"]["id"], basis["overhead_branch"]["pole_line"],
              basis["overhead_branch"]["conductor"])]
    for prefix, line_id, coords, cond in lines:
        pts = P.place_poles(LineString(coords), max_span, basis["overhead"].get("min_span_m", 15.0))
        ang = P.deflection_angles_deg(pts)
        rules = _rules(basis)
        for i, (pt, a) in enumerate(zip(pts, ang)):
            back = pts[i - 1].distance(pt) if i > 0 else float("nan")
            ahead = pts[i + 1].distance(pt) if i < len(pts) - 1 else float("nan")
            spans = [s for s in (back, ahead) if not math.isnan(s)]
            rows.append({"pole_id": f"{prefix}{i + 1:03d}", "line": line_id, "conductor": cond,
                         "x": round(pt.x, 2), "y": round(pt.y, 2),
                         "deflection_deg": round(a, 2) if not math.isnan(a) else None,
                         "structure": P.classify(a, rules), "span_back_m": round(back, 2) if spans else None,
                         "span_ahead_m": round(ahead, 2) if not math.isnan(ahead) else None,
                         "wind_span_m": round(sum(spans) / 2, 2)})
    df = pd.DataFrame(rows)
    # The branch's first pole coincides with trunk junction J2: one physical
    # structure (trunk angle pole + branch dead-end tap). Drop the duplicate.
    j2 = basis["overhead_branch"]["pole_line"][0]
    is_j2 = df.pole_id.str.startswith("T") & (df.x == j2[0]) & (df.y == j2[1])
    df.loc[is_j2, "structure"] = df.loc[is_j2, "structure"] + " + BRANCH TAP"
    df = df[df.pole_id != "B001"].reset_index(drop=True)
    return df


def _rules(basis):
    from .config import structure_rules
    return structure_rules(basis)


def residential_transformers(basis: dict, model: ResidentialDemandModel | None = None,
                             buildout: bool = True) -> pd.DataFrame:
    """Padmount count per subdivision, sized for build-out EV penetration."""
    if model is None:
        from .config import demand_model
        model = demand_model(basis)
    r = basis["residential"]
    ev = r["ev_penetration_buildout"] if buildout else r["ev_penetration_phase1"]
    n_per = homes_per_transformer(r["padmount_kVA"], model, r["pf"], ev)
    rows = []
    for sid, s in basis["subdivisions"].items():
        n_tx = math.ceil(s["homes"] / n_per)
        rows.append({"subdivision": sid, "homes": s["homes"], "homes_per_tx": n_per,
                     "n_padmounts": n_tx, "tx_kVA": r["padmount_kVA"], "phase": s["phase"],
                     "riser_at": s["riser_at"]})
    return pd.DataFrame(rows)


def build_gis(basis: dict, out_gpkg: Path) -> dict[str, gpd.GeoDataFrame]:
    crs = SITE_CRS_WKT
    layers: dict[str, gpd.GeoDataFrame] = {}
    layers["roads"] = gpd.GeoDataFrame(
        {"name": list(basis["road_centrelines"]), "status": HYPOTHETICAL},
        geometry=[LineString(c) for c in basis["road_centrelines"].values()], crs=crs)
    layers["road_allowance"] = gpd.GeoDataFrame(
        {"name": layers["roads"]["name"], "width_m": 26.0, "status": HYPOTHETICAL},
        geometry=layers["roads"].buffer(13.0, cap_style="flat"), crs=crs)

    ps = pole_schedule(basis)
    layers["poles"] = gpd.GeoDataFrame(ps.assign(status=HYPOTHETICAL),
                                       geometry=[Point(xy) for xy in zip(ps.x, ps.y)], crs=crs)
    oh = []
    for key in ("overhead_trunk", "overhead_branch"):
        L = basis[key]
        oh.append({"line_id": L["id"], "conductor": L["conductor"], "voltage_kV": 27.6,
                   "length_m": round(LineString(L["pole_line"]).length, 1)})
    layers["oh_primary"] = gpd.GeoDataFrame(
        pd.DataFrame(oh).assign(status=HYPOTHETICAL),
        geometry=[LineString(basis[k]["pole_line"]) for k in ("overhead_trunk", "overhead_branch")],
        crs=crs)

    node_xy = {n: basis["overhead_trunk"]["pole_line"][i]
               for n, i in basis["overhead_trunk"]["nodes"].items()}
    node_xy["J5"] = basis["overhead_branch"]["pole_line"][-1]
    layers["mv_nodes"] = gpd.GeoDataFrame(
        {"node": list(node_xy), "status": HYPOTHETICAL},
        geometry=[Point(v) for v in node_xy.values()], crs=crs)

    sub_rows, sub_geom, ug_rows, ug_geom, lot_geom, lot_rows = [], [], [], [], [], []
    tx = residential_transformers(basis).set_index("subdivision")
    for sid, s in basis["subdivisions"].items():
        poly = Polygon(s["polygon"])
        sub_rows.append({"subdivision": sid, "homes": s["homes"], "phase": s["phase"],
                         "n_padmounts": int(tx.loc[sid, "n_padmounts"]), "status": HYPOTHETICAL})
        sub_geom.append(poly)
        riser = Point(node_xy[s["riser_at"]])
        ug_rows.append({"cable_id": f"UG-{sid}", "from_riser": s["riser_at"],
                        "modelled_length_km": s.get("cable_km"), "status": HYPOTHETICAL})
        ug_geom.append(LineString([riser, poly.centroid]))
        # indicative lot points on a regular grid (for visualisation only)
        minx, miny, maxx, maxy = poly.bounds
        nx = max(1, round(math.sqrt(s["homes"] * (maxx - minx) / (maxy - miny))))
        ny = math.ceil(s["homes"] / nx)
        k = 0
        for i in range(nx):
            for j in range(ny):
                if k >= s["homes"]:
                    break
                lot_geom.append(Point(minx + (i + 0.5) * (maxx - minx) / nx,
                                      miny + (j + 0.5) * (maxy - miny) / ny))
                lot_rows.append({"lot_id": f"{sid}-{k + 1:03d}", "subdivision": sid})
                k += 1
    layers["subdivisions"] = gpd.GeoDataFrame(sub_rows, geometry=sub_geom, crs=crs)
    layers["ug_primary_schematic"] = gpd.GeoDataFrame(ug_rows, geometry=ug_geom, crs=crs)
    layers["lots_indicative"] = gpd.GeoDataFrame(lot_rows, geometry=lot_geom, crs=crs)

    c = basis["commercial"]
    layers["commercial_loads"] = gpd.GeoDataFrame(
        [{"load_id": k, "at_node": v["at"], "peak_kW": v.get("peak_kW", v.get("kW_each", 0) *
          v.get("chargers_phase1", 0)), "status": HYPOTHETICAL} for k, v in c.items()],
        geometry=[Point(v["xy"]) for v in c.values()], crs=crs)
    d = basis["der"]
    layers["der_sites"] = gpd.GeoDataFrame(
        [{"der_id": "PV-1", "type": "Solar PV", "rating": f"{d['PV']['ac_MW']} MWac", "status": HYPOTHETICAL},
         {"der_id": "BESS-1", "type": "BESS", "rating": f"{d['BESS']['p_MW']} MW / {d['BESS']['e_MWh']} MWh",
          "status": HYPOTHETICAL}],
        geometry=[Polygon(d["PV"]["polygon"]), Point(d["BESS"]["xy"]).buffer(12)], crs=crs)

    out_gpkg.parent.mkdir(parents=True, exist_ok=True)
    if out_gpkg.exists():
        out_gpkg.unlink()
    for name, gdf in layers.items():
        gdf.to_file(out_gpkg, layer=name, driver="GPKG")
    return layers
