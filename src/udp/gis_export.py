"""Phase 2 GeoPackage: gis/cedar_ridge_engineering.gpkg

All layers use ONE local engineering CRS ("Cedar Ridge Site Grid
(hypothetical)", Cartesian, metres). No real-world georeferencing is implied.
Lengths are in metres and areas in square metres (field suffixes _m, _m2).

Attributes come from the asset model, mechanical results, schedules and
scenario power-flow tables, so a GIS 'Identify' on pole T015 shows the same
numbers as the pole schedule and drawing UDP-E-014.
"""
from __future__ import annotations

import math
import sqlite3
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from . import assets as A
from . import config as CFG
from .site import SITE_CRS_WKT

HYPO = "HYPOTHETICAL - educational design, not real infrastructure"
GPKG_NAME = "cedar_ridge_engineering.gpkg"

LAYER_DESC = {
    "site_development_boundary": "Hypothetical Cedar Ridge development boundary (envelope of subdivisions, commercial and DER sites). Areas m2.",
    "site_road_centrelines": "Hypothetical road centrelines. Lengths m.",
    "site_road_allowance": "Hypothetical road allowances (26 m). Areas m2.",
    "site_subdivisions": "Residential subdivisions N1-N4 (N4 = phase 2). Areas m2.",
    "site_lots_indicative": "Indicative residential lots (visualisation only), each assigned to its nearest padmount transformer.",
    "ex_f12_feeder_schematic": "EXISTING feeder F-12 - SCHEMATIC stub only; true 8.0 km route to the TS is outside the study area and not modelled geographically.",
    "oh_primary_lines": "Proposed 27.6 kV overhead primary lines (trunk OH-T1, branch OH-B1).",
    "oh_spans": "Individual overhead spans with span-level sag, tension and clearance results (ruling-span method per tension section).",
    "oh_poles": "Proposed poles with geometry, mechanical screening and guying results. Screening only - not a structural design.",
    "oh_guys": "Preliminary down-guy lines (pole to anchor) from mechanical screening; direction opposite to the conductor tension resultant.",
    "ug_cables": "Proposed 27.6 kV underground primary cables (residential open loops and 3-phase services). Route lengths m.",
    "eq_transformers": "Distribution and DER transformers with ratings and estimated loading.",
    "eq_switching_protection": "Conceptual switching/protection devices (no ratings beyond voltage class; no settings).",
    "ld_commercial": "Commercial loads (plaza, school) and EV charging hub.",
    "der_sites": "Solar PV array and BESS sites with ratings.",
    "el_buses": "Electrical model buses with per-scenario voltage (pu) - columns V_<scenario>.",
    "el_branches": "Electrical model branches with per-scenario current, loading and flow - columns <qty>_<scenario>.",
    "el_feeder_results": "Non-spatial: per-feeder, per-scenario head results (current, P, Q, S, limits, margins, Vmin, losses).",
    "el_scenarios": "Non-spatial: scenario catalogue and sign conventions.",
    "alt_f14_schematic": "ALTERNATIVE ALT-C: new dedicated feeder F-14 - SCHEMATIC; route to TS not determined.",
    "anno_points": "Engineering annotation points (labels only).",
}


def _sid_col(s):
    return s.replace("-", "")


def build_layers(b, a, mech, results: dict) -> dict[str, gpd.GeoDataFrame]:
    crs = SITE_CRS_WKT
    L = {}
    nodes = a["nodes"]
    # ---------------- site
    subs = [Polygon(sd["polygon"]) for sd in b["subdivisions"].values()]
    pv = Polygon(b["der"]["PV"]["polygon"])
    extra = [Point(v["xy"]).buffer(25) for v in b["commercial"].values()] + [Point(b["der"]["BESS"]["xy"]).buffer(25)]
    env = box(*unary_union(subs + [pv] + extra).buffer(20).bounds)
    L["site_development_boundary"] = gpd.GeoDataFrame(
        [{"name": "Cedar Ridge development (hypothetical)", "area_m2": round(env.area, 1), "status": HYPO}],
        geometry=[env], crs=crs)
    rc = b["road_centrelines"]
    L["site_road_centrelines"] = gpd.GeoDataFrame(
        [{"name": k, "length_m": round(LineString(v).length, 1), "status": HYPO} for k, v in rc.items()],
        geometry=[LineString(v) for v in rc.values()], crs=crs)
    w = b.get("road_corridor", {}).get("allowance_width_m", 26.0)
    ra = [LineString(v).buffer(w / 2, cap_style="flat") for v in rc.values()]
    L["site_road_allowance"] = gpd.GeoDataFrame(
        [{"name": k, "width_m": w, "area_m2": round(g.area, 1), "status": HYPO} for k, g in zip(rc, ra)],
        geometry=ra, crs=crs)
    tx = a["transformers"]
    L["site_subdivisions"] = gpd.GeoDataFrame(
        [{"subdivision": sid, "homes": sd["homes"], "phase": sd["phase"],
          "n_padmounts": int((tx.serves == sid).sum()), "area_m2": round(Polygon(sd["polygon"]).area, 1),
          "label": f"{sid} - {sd['homes']} homes (phase {sd['phase']})", "status": HYPO}
         for sid, sd in b["subdivisions"].items()], geometry=subs, crs=crs)
    lots, lg = [], []
    for sid, sd in b["subdivisions"].items():
        poly = Polygon(sd["polygon"])
        minx, miny, maxx, maxy = poly.bounds
        nx_ = max(1, round(math.sqrt(sd["homes"] * (maxx - minx) / (maxy - miny))))
        ny_ = math.ceil(sd["homes"] / nx_)
        txs = tx[tx.serves == sid]
        k = 0
        for i in range(nx_):
            for j in range(ny_):
                if k >= sd["homes"]:
                    break
                pt = Point(minx + (i + 0.5) * (maxx - minx) / nx_, miny + (j + 0.5) * (maxy - miny) / ny_)
                d = np.hypot(txs.x - pt.x, txs.y - pt.y)
                lots.append({"lot_id": f"{sid}-{k + 1:03d}", "subdivision": sid,
                             "nearest_tx_id": txs.tx_id.iloc[int(np.argmin(d))], "status": "INDICATIVE"})
                lg.append(pt)
                k += 1
    L["site_lots_indicative"] = gpd.GeoDataFrame(lots, geometry=lg, crs=crs)

    # ---------------- existing F-12 schematic
    fr = results["feeders"]
    f12 = {"feeder": "F-12", "status": "EXISTING", "conductor": b["feeders"]["F-12"]["conductor"],
           "true_length_km": b["feeders"]["F-12"]["length_km"], "geometry_note": "SCHEMATIC stub, not to scale",
           "ampacity_A": CFG.feeder_ampacity_A(b, "F-12"), "planning_limit_A": round(CFG.planning_limit_A(b, "F-12"), 1),
           "planning_basis": "ASM-S05 assumed planning criterion (not a breaker rating)",
           "label": f"EXISTING F-12 to TS ({b['feeders']['F-12']['length_km']} km, schematic)"}
    for r in fr[fr.feeder == "F-12"].itertuples():
        f12[f"I_{_sid_col(r.scenario_id)}_A"] = round(r.I_head_A, 1)
        f12[f"ldg_{_sid_col(r.scenario_id)}_pct"] = round(r.loading_pct_of_planning_limit, 1)
    sp = nodes["SP"]
    L["ex_f12_feeder_schematic"] = gpd.GeoDataFrame([f12], geometry=[LineString([(sp[0] - 260, sp[1]), sp])], crs=crs)

    # ---------------- overhead
    secs = mech["sections"]
    lines = []
    for key in ("overhead_trunk", "overhead_branch"):
        ln = b[key]
        sp_ = a["spans"][a["spans"].line_id == ln["id"]]
        rs = secs[(secs.line_id == ln["id"]) & (secs.role == "phase")].ruling_span_m
        lines.append({"line_id": ln["id"], "conductor": ln["conductor"], "voltage_kV": b["system"]["v_nominal_kV"],
                      "length_m": round(LineString(ln["pole_line"]).length, 1), "n_spans": len(sp_),
                      "ruling_span_m": round(float(rs.iloc[0]), 2), "status": "PROPOSED",
                      "label": f"{ln['id'].split(' ')[0]} 27.6 kV {ln['conductor'].title()} ACSR, {LineString(ln['pole_line']).length:.0f} m"})
    L["oh_primary_lines"] = gpd.GeoDataFrame(lines, geometry=[LineString(b[k]["pole_line"]) for k in ("overhead_trunk", "overhead_branch")], crs=crs)
    ss = results["span_schedule"].copy()
    geo = [LineString([(r.x1, r.y1), (r.x2, r.y2)]) for r in a["spans"].set_index("span_id").loc[ss.span_id].itertuples()]
    ss["status"] = "PROPOSED"
    ss["label"] = ss.span_id.str.replace("S-", "") + " " + ss.length_m.round(1).astype(str) + " m"
    L["oh_spans"] = gpd.GeoDataFrame(ss, geometry=geo, crs=crs)
    ps = results["pole_schedule"].copy()
    ps["status"] = "PROPOSED"
    ps["guy_flag"] = np.where(ps.guy_required, "GUY REQUIRED (prelim.)", "No guy (screening)")
    ps["util_band"] = pd.cut(ps.utilization_unguyed, [-1, 0.5, 0.8, 1.0, 1e9],
                             labels=["<=0.50", "0.50-0.80", "0.80-1.00", ">1.00 (guy/assess)"]).astype(str)
    L["oh_poles"] = gpd.GeoDataFrame(ps, geometry=[Point(x, y) for x, y in zip(ps.x, ps.y)], crs=crs)
    guys, gg = [], []
    pr = mech["poles"].set_index("pole_id")
    for r in ps[ps.guy_required].itertuples():
        lead = r.primary_attach_h_m * b["guying"]["lead_to_height_ratio"]
        ang = math.radians(pr.at[r.pole_id, "tension_resultant_dir_deg"] + 180)
        n = int(r.n_guys)
        for k in range(n):
            da = math.radians((k - (n - 1) / 2) * 12)
            ex, ey = r.x + lead * math.cos(ang + da), r.y + lead * math.sin(ang + da)
            guys.append({"guy_id": f"G-{r.pole_id}-{k + 1}", "pole_id": r.pole_id, "lead_m": round(lead, 2),
                         "guy_utilization": r.guy_utilization, "strand": b["guying"]["strand"],
                         "anchor_x": round(ex, 2), "anchor_y": round(ey, 2), "status": "PRELIMINARY"})
            gg.append(LineString([(r.x, r.y), (ex, ey)]))
    L["oh_guys"] = gpd.GeoDataFrame(guys, geometry=gg, crs=crs)

    # ---------------- underground, equipment, loads, DER
    ug = a["ug_cables"].copy()
    ug["status"] = "PROPOSED"
    ug["label"] = ug.cable_id + " " + ug.route_length_m.round(0).astype(int).astype(str) + " m"
    L["ug_cables"] = gpd.GeoDataFrame(ug.drop(columns=["geometry"]), geometry=list(ug.geometry), crs=crs)
    ts = results["transformer_schedule"].copy()
    ts["status"] = "PROPOSED"
    ts["label"] = ts.tx_id + " " + ts.kVA.map(lambda v: f"{v:g}") + " kVA"
    L["eq_transformers"] = gpd.GeoDataFrame(ts, geometry=[Point(x, y) for x, y in zip(ts.x, ts.y)], crs=crs)
    eq = a["equipment"].dropna(subset=["x"]).copy()
    eq["label"] = eq.equip_id
    L["eq_switching_protection"] = gpd.GeoDataFrame(eq, geometry=[Point(x, y) for x, y in zip(eq.x, eq.y)], crs=crs)
    c = b["commercial"]
    rows = []
    for k, v in c.items():
        if k == "EV_HUB":
            rows.append({"load_id": "EV-HUB-1", "type": "EV DC fast-charging hub", "at_node": v["at"],
                         "chargers_phase1": v["chargers_phase1"], "chargers_buildout": v["chargers_buildout"],
                         "kW_each": v["kW_each"], "peak_kW_buildout": v["chargers_buildout"] * v["kW_each"] * v["coincidence"],
                         "label": f"EV-HUB-1 {v['chargers_buildout']}x{v['kW_each']} kW (build-out)"})
        else:
            rows.append({"load_id": k, "type": "Commercial", "at_node": v["at"], "chargers_phase1": 0,
                         "chargers_buildout": 0, "kW_each": 0, "peak_kW_buildout": v["peak_kW"],
                         "label": f"{k.title()} {v['peak_kW']} kW"})
    L["ld_commercial"] = gpd.GeoDataFrame([dict(r, status=HYPO) for r in rows],
                                          geometry=[Point(v["xy"]) for v in c.values()], crs=crs)
    d = b["der"]
    L["der_sites"] = gpd.GeoDataFrame(
        [{"der_id": "PV-1", "type": "Solar PV (ground mount)", "ac_MW": d["PV"]["ac_MW"], "p_MW": None, "e_MWh": None,
          "area_m2": round(pv.area, 1), "label": f"PV-1 {d['PV']['ac_MW']} MWac", "status": "PROPOSED (proponent)"},
         {"der_id": "BESS-1", "type": "Battery energy storage", "ac_MW": None, "p_MW": d["BESS"]["p_MW"],
          "e_MWh": d["BESS"]["e_MWh"], "area_m2": round(Point(d["BESS"]["xy"]).buffer(12).area, 1),
          "label": f"BESS-1 {d['BESS']['p_MW']} MW / {d['BESS']['e_MWh']} MWh", "status": "PROPOSED (ALT-B)"}],
        geometry=[pv, box(d["BESS"]["xy"][0] - 15, d["BESS"]["xy"][1] - 8, d["BESS"]["xy"][0] + 15, d["BESS"]["xy"][1] + 8)], crs=crs)

    # ---------------- electrical results (scenario-aware, wide columns)
    br = results["branches"]
    bu = results["buses"]
    loops = {sid: A.ug_loop(b, sid) for sid in b["subdivisions"]}
    bus_xy = {**{k: v for k, v in nodes.items()}, **{f"{sid}-LC": (lp["ring"].interpolate(0.25, normalized=True).x,
                                                                    lp["ring"].interpolate(0.25, normalized=True).y)
                                                     for sid, lp in loops.items()}}
    erows, eg = [], []
    for bid, (x, y) in bus_xy.items():
        r = {"bus_id": bid, "vn_kV": b["system"]["v_nominal_kV"]}
        sub = bu[bu.bus_id == bid]
        for q in sub.itertuples():
            r[f"V_{_sid_col(q.scenario_id)}_pu"] = round(q.vm_pu, 4)
        r["V_min_any_pu"] = round(sub.vm_pu.min(), 4) if len(sub) else None
        r["any_violation"] = bool(sub.v_violation.any()) if len(sub) else False
        r["label"] = bid
        erows.append(r)
        eg.append(Point(x, y))
    L["el_buses"] = gpd.GeoDataFrame(erows, geometry=eg, crs=crs)
    pl = b["overhead_trunk"]["pole_line"]
    nn = list(b["overhead_trunk"]["nodes"])
    bgeom = {f"L-{nn[i-1]}-{nn[i]}": LineString([pl[i - 1], pl[i]]) for i in range(1, len(nn))}
    bgeom["L-J2-J5"] = LineString(b["overhead_branch"]["pole_line"])
    for sid in b["subdivisions"]:
        bgeom[f"UG-{sid}"] = LineString([bus_xy[b["subdivisions"][sid]["riser_at"]] if b["subdivisions"][sid]["riser_at"] in bus_xy else nodes["J4"],
                                         bus_xy[f"{sid}-LC"]])
    bgeom["F-14"] = LineString([(sp[0] - 260, sp[1] - 26), (sp[0] - 20, sp[1] - 26), sp])
    brow, bgg = [], []
    for bid, g in bgeom.items():
        r = {"branch_id": bid, "kind": "UG equivalent (schematic)" if bid.startswith("UG") else
             ("F-14 schematic (ALT-C only)" if bid == "F-14" else "OH line segment")}
        sub = br[br.branch_id == bid]
        for q in sub.itertuples():
            s_ = _sid_col(q.scenario_id)
            r[f"I_{s_}_A"] = round(q.I_A, 1)
            r[f"ldg_{s_}_pct"] = round(q.loading_pct_ampacity, 1)
            r[f"P_{s_}_MW"] = round(q.P_from_MW, 3)
        r["max_loading_pct"] = round(sub.loading_pct_ampacity.max(), 1) if len(sub) else None
        r["any_overload"] = bool(sub.overload.any()) if len(sub) else False
        r["label"] = bid
        brow.append(r)
        bgg.append(g)
    L["el_branches"] = gpd.GeoDataFrame(brow, geometry=bgg, crs=crs)
    L["alt_f14_schematic"] = gpd.GeoDataFrame(
        [{"feeder": "F-14", "status": "ALTERNATIVE (ALT-C)", "conductor": b["feeders"]["F-14"]["conductor"],
          "true_length_km": b["feeders"]["F-14"]["length_km"], "geometry_note": "SCHEMATIC - route to TS not determined",
          "I_ALTC_A": round(float(fr[(fr.scenario_id == "ALT-C") & (fr.feeder == "F-14")].I_head_A.iloc[0]), 1),
          "ldg_ALTC_pct": round(float(fr[(fr.scenario_id == "ALT-C") & (fr.feeder == "F-14")].loading_pct_of_planning_limit.iloc[0]), 1),
          "label": "ALT-C: NEW F-14 to TS (schematic)"}],
        geometry=[bgeom["F-14"]], crs=crs)
    L["anno_points"] = gpd.GeoDataFrame(
        [{"text": "SP - development supply point (SW-SP)", "kind": "node"},
         {"text": "J4 - PMS-J4 / DER / EV / N4 riser", "kind": "node"},
         {"text": "Local site grid - hypothetical, not georeferenced", "kind": "note"}],
        geometry=[Point(sp[0] + 5, sp[1] - 30), Point(nodes["J4"][0] + 10, nodes["J4"][1] - 40), Point(-180, -520)], crs=crs)
    return L


def table_layers(b, results) -> dict[str, pd.DataFrame]:
    fr = results["feeders"].copy()
    scen = pd.DataFrame([{"scenario_id": s["id"], "name": s["name"]} for s in b["scenarios"]])
    scen["sign_convention"] = ("Feeder head P: + TS->feeder. P_dev_import: + development imports, - development net export. "
                               "BESS discharge +, charge -. PV generation +.")
    return {"el_feeder_results": fr, "el_scenarios": scen}


def write_gpkg(layers: dict, tables: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    for name, gdf in layers.items():
        gdf.to_file(path, layer=name, driver="GPKG")
    con = sqlite3.connect(path)
    for name, df in tables.items():
        df.to_sql(name, con, index=False)
        con.execute("INSERT INTO gpkg_contents (table_name, data_type, identifier, description) VALUES (?,?,?,?)",
                    (name, "attributes", name, LAYER_DESC.get(name, "")))
    for name in layers:
        con.execute("UPDATE gpkg_contents SET description=? WHERE table_name=?", (LAYER_DESC.get(name, ""), name))
    con.commit()
    con.close()
    return path
