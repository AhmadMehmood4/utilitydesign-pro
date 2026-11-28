"""Canonical engineering asset model (single source of truth for IDs and
geometry). Built only from the design basis. GIS layers, CAD drawings,
schedules and the network model all consume this model, so pole T015 has the
same ID and coordinates everywhere.

Units: metres (site grid), kW / kVA, degrees.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from shapely.geometry import LineString, Point, Polygon

from . import config as CFG
from . import poles as P

HYPO = "HYPOTHETICAL"


# ----------------------------------------------------------------- terrain
def ground_elevation(b: dict, line_id: str, chainage_m: float, mode: str = "baseline") -> float:
    """Ground elevation [m, site datum] along a pole line.

    baseline  -> flat terrain at terrain.flat_elevation_m (documented ASM-G04)
    synthetic -> illustrative profile from design_basis.terrain (sensitivity only)
    """
    t = b.get("terrain", {"baseline": "flat", "flat_elevation_m": 0.0})
    if mode == "baseline":
        return float(t.get("flat_elevation_m", 0.0))
    if mode == "synthetic":
        prof = t["synthetic_profiles"][line_id]
        xs, zs = zip(*prof)
        return float(np.interp(chainage_m, xs, zs))
    raise ValueError(f"unknown terrain mode {mode}")


# ------------------------------------------------------------------ poles
def _line_defs(b):
    return [("T", b["overhead_trunk"]), ("B", b["overhead_branch"])]


def node_coordinates(b: dict) -> dict[str, tuple]:
    t = b["overhead_trunk"]
    xy = {n: tuple(t["pole_line"][i]) for n, i in t["nodes"].items()}
    xy[b["overhead_branch"].get("end_node", "J5")] = tuple(b["overhead_branch"]["pole_line"][-1])
    return xy


def switchgear_at(b: dict) -> dict:
    return {v["at"]: (k, tuple(v["xy"])) for k, v in b.get("switchgear", {}).items()}


def feed_point(b: dict, node: str) -> tuple:
    """UG source point for a node: padmounted switchgear if one is defined
    at that node, otherwise the riser pole itself."""
    sw = switchgear_at(b)
    return sw[node][1] if node in sw else node_coordinates(b)[node]


def build_poles(b: dict, terrain: str = "baseline") -> pd.DataFrame:
    o = b["overhead"]
    rules = CFG.structure_rules(b)
    pole = CFG.wood_pole(b)
    fr = b.get("framing", {"crossarm_below_top_m": o["primary_attach_below_top_m"],
                           "neutral_below_primary_m": o["neutral_below_primary_m"]})
    rows = []
    j2 = tuple(b["overhead_branch"]["pole_line"][0])
    for prefix, L in _line_defs(b):
        pts = P.place_poles(LineString(L["pole_line"]), o["max_span_m"], o.get("min_span_m", 15.0))
        ang = P.deflection_angles_deg(pts)
        ch = 0.0
        for i, (pt, a) in enumerate(zip(pts, ang)):
            if i > 0:
                ch += pts[i - 1].distance(pt)
            pid = f"{prefix}{i + 1:03d}"
            rows.append({"pole_id": pid, "line_id": L["id"], "line_prefix": prefix, "seq": i + 1,
                         "x": round(pt.x, 3), "y": round(pt.y, 3), "chainage_m": round(ch, 3),
                         "deflection_deg": None if math.isnan(a) else round(a, 3),
                         "structure": P.classify(a, rules), "conductor": L["conductor"].upper()})
    df = pd.DataFrame(rows)
    # Branch pole B001 is physically the trunk pole at J2 -> one structure.
    tap = df[(df.line_prefix == "T") & np.isclose(df.x, j2[0]) & np.isclose(df.y, j2[1])].index
    if len(tap):
        df.loc[tap, "structure"] = df.loc[tap, "structure"] + " + BRANCH TAP"
    df = df[df.pole_id != "B001"].reset_index(drop=True)
    # back / ahead spans along each line (branch's first span starts at the tap pole)
    df["back_pole"] = None
    df["ahead_pole"] = None
    for prefix in ("T", "B"):
        ids = df[df.line_prefix == prefix].pole_id.tolist()
        if prefix == "B" and len(tap):
            ids = [df.loc[tap[0], "pole_id"]] + ids
        for k, pid in enumerate(ids):
            idx = df.index[df.pole_id == pid][0]
            if prefix == "B" and k == 0:
                continue  # tap pole keeps its trunk back/ahead; branch handled separately
            if k > 0:
                df.at[idx, "back_pole"] = ids[k - 1]
            if k < len(ids) - 1:
                df.at[idx, "ahead_pole"] = ids[k + 1]
    xy = df.set_index("pole_id")[["x", "y"]]

    def dist(p, q):
        return float(math.hypot(xy.at[p, "x"] - xy.at[q, "x"], xy.at[p, "y"] - xy.at[q, "y"]))
    df["span_back_m"] = [round(dist(r.pole_id, r.back_pole), 3) if r.back_pole else None for r in df.itertuples()]
    df["span_ahead_m"] = [round(dist(r.pole_id, r.ahead_pole), 3) if r.ahead_pole else None for r in df.itertuples()]
    df["wind_span_m"] = [round(np.nanmean([v for v in (r.span_back_m, r.span_ahead_m) if v is not None]) if (r.span_back_m or r.span_ahead_m) else 0.0, 3)
                         for r in df.itertuples()]
    # heights
    df["pole_length_m"] = pole.length_m
    df["setting_depth_m"] = round(pole.setting_depth_m, 3)
    df["height_ag_m"] = round(pole.height_ag_m, 3)
    df["pole_designation"] = b.get("pole", {}).get("designation", "45 ft wood (assumed)")
    df["ground_elev_m"] = [ground_elevation(b, r.line_id if r.line_prefix == "T" else b["overhead_branch"]["id"],
                                            r.chainage_m, terrain) for r in df.itertuples()]
    df["primary_attach_h_m"] = round(pole.height_ag_m - fr["crossarm_below_top_m"], 3)
    df["neutral_attach_h_m"] = round(df["primary_attach_h_m"].iloc[0] - fr["neutral_below_primary_m"], 3)
    # riser / node tags
    nodes = node_coordinates(b)
    df["mv_node"] = None
    for n, (nx, ny) in nodes.items():
        m = np.isclose(df.x, nx) & np.isclose(df.y, ny)
        df.loc[m, "mv_node"] = n
    return df


def build_spans(b: dict, poles: pd.DataFrame) -> pd.DataFrame:
    xy = poles.set_index("pole_id")
    rows = []
    trunk_ids = poles[poles.line_prefix == "T"].pole_id.tolist()
    tap = poles[poles.structure.str.contains("TAP")].pole_id.tolist()
    branch_ids = (tap[:1] if tap else []) + poles[poles.line_prefix == "B"].pole_id.tolist()
    for line, ids, cond in ((b["overhead_trunk"]["id"], trunk_ids, b["overhead_trunk"]["conductor"]),
                            (b["overhead_branch"]["id"], branch_ids, b["overhead_branch"]["conductor"])):
        for a, c in zip(ids[:-1], ids[1:]):
            L = math.hypot(xy.at[c, "x"] - xy.at[a, "x"], xy.at[c, "y"] - xy.at[a, "y"])
            rows.append({"span_id": f"S-{a}-{c}", "line_id": line, "start_pole": a, "end_pole": c,
                         "length_m": round(L, 3), "conductor": cond.upper(),
                         "x1": xy.at[a, "x"], "y1": xy.at[a, "y"], "x2": xy.at[c, "x"], "y2": xy.at[c, "y"],
                         "ch_start_m": xy.at[a, "chainage_m"] if a in trunk_ids or line.startswith("OH-T") else 0.0})
    df = pd.DataFrame(rows)
    # branch chainage measured from tap pole
    for line in df.line_id.unique():
        m = df.line_id == line
        df.loc[m, "ch_start_m"] = np.concatenate([[0.0], np.cumsum(df.loc[m, "length_m"].values)[:-1]])
    df["ch_end_m"] = df.ch_start_m + df.length_m
    return df


def tension_sections(b: dict, poles: pd.DataFrame, spans: pd.DataFrame) -> pd.DataFrame:
    """Split each line into tension sections at DEAD-END and LARGE ANGLE
    structures (where conductors are terminated on strain insulators)."""
    breaks = set(poles[poles.structure.str.startswith(("DEAD-END", "LARGE ANGLE"))].pole_id)
    rows = []
    for line in spans.line_id.unique():
        sp = spans[spans.line_id == line]
        sec, k = [], 1
        for r in sp.itertuples():
            sec.append(r.span_id)
            if r.end_pole in breaks or r.Index == sp.index[-1]:
                prefix = "T" if "OH-T" in line else "B"
                for sid in sec:
                    rows.append({"span_id": sid, "section_id": f"TS-{prefix}{k}"})
                sec, k = [], k + 1
    return spans.merge(pd.DataFrame(rows), on="span_id")


# ------------------------------------------------------------ subdivisions
def ug_loop(b: dict, sid: str) -> dict:
    """Open-loop UG primary inside a subdivision, fed from its riser pole."""
    sd = b["subdivisions"][sid]
    inset = b.get("ug_layout", {}).get("loop_inset_m", 30.0)
    poly = Polygon(sd["polygon"])
    loop = poly.buffer(-inset, join_style=2).exterior
    riser = Point(feed_point(b, sd["riser_at"]))
    d0 = loop.project(riser)
    entry = loop.interpolate(d0)
    # re-start the ring at the entry point
    coords = list(loop.coords)[:-1]
    L = loop.length
    pts = [loop.interpolate((d0 + s) % L) for s in np.linspace(0, L, 400)]
    ring = LineString([(p.x, p.y) for p in pts])
    entry_len = riser.distance(entry)
    return {"ring": ring, "entry": entry, "riser": riser, "entry_m": entry_len,
            "perimeter_m": L, "equiv_km": (entry_len + L / 8) / 1000}


def build_transformers(b: dict) -> pd.DataFrame:
    dm = CFG.demand_model(b)
    r = b["residential"]
    rows = []
    from .electrical import homes_per_transformer
    n_per = homes_per_transformer(r["padmount_kVA"], dm, r["pf"], r["ev_penetration_buildout"])
    for sid, sd in b["subdivisions"].items():
        lp = ug_loop(b, sid)
        n_tx = math.ceil(sd["homes"] / n_per)
        base, rem = divmod(sd["homes"], n_tx)
        for k in range(n_tx):
            homes = base + (1 if k < rem else 0)
            pt = lp["ring"].interpolate((k + 0.5) / n_tx, normalized=True)
            div_bo = dm.group_kw(homes, r["ev_penetration_buildout"])
            div_p1 = dm.group_kw(homes, r["ev_penetration_phase1"])
            rows.append({"tx_id": f"TX-{sid}-{k + 1:02d}", "category": "Residential padmount",
                         "serves": sid, "x": round(pt.x, 2), "y": round(pt.y, 2),
                         "phases": "1-ph", "primary_kV": f"{b['system']['v_nominal_kV']/math.sqrt(3):.2f} (L-N of 27.6 kV)",
                         "secondary": r.get("padmount_secondary", "120/240 V"), "kVA": r["padmount_kVA"],
                         "homes": homes, "connected_kW": homes * r.get("connected_load_kw_per_home", 25.0),
                         "diversified_kW_phase1": round(div_p1, 2), "diversified_kW_buildout": round(div_bo, 2),
                         "loading_pct_phase1": round(100 * div_p1 / r["pf"] / r["padmount_kVA"], 1),
                         "loading_pct_buildout": round(100 * div_bo / r["pf"] / r["padmount_kVA"], 1),
                         "model_element": f"load '{sid} residential' (aggregated)", "phase": sd["phase"],
                         "design_status": "PRELIMINARY - sized for build-out EV penetration"})
    c = b["commercial"]
    for cid, v in c.items():
        if cid == "EV_HUB":
            for stage, nch, kva in (("phase1", v["chargers_phase1"], v.get("xfmr_kVA_phase1", 750)),
                                    ("buildout", v["chargers_buildout"], v.get("xfmr_kVA_buildout", 1500))):
                pass
            kva = v.get("xfmr_kVA_buildout", 1500)
            p_bo = v["chargers_buildout"] * v["kW_each"] * v["coincidence"]
            p_p1 = v["chargers_phase1"] * v["kW_each"] * v["coincidence"]
            conn = v["chargers_buildout"] * v["kW_each"]
            pf = v["pf"]
            div_p1 = p_p1
            kva_p1 = v.get("xfmr_kVA_phase1", 750)
        else:
            kva = kva_p1 = v["xfmr_kVA"]
            p_bo = p_p1 = div_p1 = v["peak_kW"]
            conn = v["peak_kW"]
            pf = v["pf"]
        rows.append({"tx_id": f"TX-{cid.replace('_', '')}", "category": "3-ph padmount (commercial/EV)",
                     "serves": cid, "x": v["xy"][0], "y": v["xy"][1], "phases": "3-ph",
                     "primary_kV": "27.6", "secondary": f"{int(v['lv_kV']*1000)} V (347/600 V)", "kVA": kva,
                     "homes": 0, "connected_kW": conn, "diversified_kW_phase1": div_p1,
                     "diversified_kW_buildout": p_bo,
                     "loading_pct_phase1": round(100 * div_p1 / pf / kva_p1, 1),
                     "loading_pct_buildout": round(100 * p_bo / pf / kva, 1),
                     "model_element": f"trafo 'TX {cid}'", "phase": 1,
                     "design_status": ("PRELIMINARY - 750 kVA Phase 1, upgraded to 1500 kVA at build-out"
                                       if cid == "EV_HUB" else "PRELIMINARY")})
    d = b["der"]
    for did, v in (("PV", d["PV"]), ("BESS", d["BESS"])):
        if "xfmr_kVA" not in v:
            continue
        xy = Polygon(v["polygon"]).centroid.coords[0] if "polygon" in v else v["xy"]
        p = v.get("ac_MW", v.get("p_MW")) * 1000
        rows.append({"tx_id": f"TX-{did}", "category": "3-ph step-up (DER)", "serves": f"{did}-1",
                     "x": round(xy[0] - (0 if did == "BESS" else 120), 2), "y": round(xy[1] + (0 if did == "BESS" else 140), 2),
                     "phases": "3-ph", "primary_kV": "27.6", "secondary": "600 V (inverter side)",
                     "kVA": v["xfmr_kVA"], "homes": 0, "connected_kW": p, "diversified_kW_phase1": p,
                     "diversified_kW_buildout": p, "loading_pct_phase1": round(100 * p / v["xfmr_kVA"], 1),
                     "loading_pct_buildout": round(100 * p / v["xfmr_kVA"], 1),
                     "model_element": f"trafo 'TX {did}'", "phase": 1,
                     "design_status": "PRELIMINARY - rating assumed (ASM-N06)"})
    return pd.DataFrame(rows)


def build_ug_cables(b: dict, transformers: pd.DataFrame) -> pd.DataFrame:
    u = b["ug_cable"]
    slack = b.get("ug_layout", {}).get("cable_slack_allowance_pct", 5.0)
    rows = []
    nodes = node_coordinates(b)
    for sid in b["subdivisions"]:
        lp = ug_loop(b, sid)
        route = LineString([lp["riser"], lp["entry"]] + list(lp["ring"].coords) + [lp["entry"], lp["riser"]])
        route_m = 2 * lp["entry_m"] + lp["perimeter_m"]
        rows.append({"cable_id": f"UG-{sid}", "cable_type": u["id"], "voltage_rating_kV": u.get("voltage_rating_kV", 28),
                     "phases": "1-ph (open loop)", "from": (switchgear_at(b)[b['subdivisions'][sid]['riser_at']][0] if b['subdivisions'][sid]['riser_at'] in switchgear_at(b) else f"riser at {b['subdivisions'][sid]['riser_at']}"),
                     "to": f"{sid} padmount loop (NOP mid-loop)", "route_length_m": round(route_m, 1),
                     "order_length_m": round(route_m * (1 + slack / 100), 1),
                     "model_equiv_length_m": round(lp["equiv_km"] * 1000, 1),
                     "r_ohm_per_km": u["r_ohm_per_km"], "x_ohm_per_km": u["x_ohm_per_km"],
                     "ampacity_A": u["ampacity_A"], "feeder": "F-12 (ALT-A/B) or F-14 (ALT-C)",
                     "connected": ", ".join(transformers[transformers.serves == sid].tx_id),
                     "geometry": route, "length_basis": "route geometry; order length incl. slack allowance"})
    for node, (sgid, xy) in switchgear_at(b).items():
        g = LineString([Point(nodes[node]), Point(xy)])
        rows.append({"cable_id": f"UG-RISER-{node}", "cable_type": u["id"] + " x3 (3-ph)",
                     "voltage_rating_kV": u.get("voltage_rating_kV", 28), "phases": "3-ph",
                     "from": f"riser at {node}", "to": sgid, "route_length_m": round(g.length, 1),
                     "order_length_m": round(3 * g.length * (1 + slack / 100), 1), "model_equiv_length_m": 0.0,
                     "r_ohm_per_km": u["r_ohm_per_km"], "x_ohm_per_km": u["x_ohm_per_km"],
                     "ampacity_A": u["ampacity_A"], "feeder": "F-12 (ALT-A/B) or F-14 (ALT-C)",
                     "connected": sgid, "geometry": g,
                     "length_basis": "straight-line schematic route x3 single-core cables; not modelled electrically (short)"})
    for _, t in transformers[transformers.category != "Residential padmount"].iterrows():
        at = b["commercial"].get(t.serves, {}).get("at") or "J4"
        a = Point(feed_point(b, at))
        g = LineString([a, Point(t.x, t.y)])
        rows.append({"cable_id": f"UG-{t.tx_id[3:]}", "cable_type": u["id"] + " x3 (3-ph)",
                     "voltage_rating_kV": u.get("voltage_rating_kV", 28), "phases": "3-ph",
                     "from": (switchgear_at(b)[at][0] if at in switchgear_at(b) else f"riser at {at}"), "to": t.tx_id, "route_length_m": round(g.length, 1),
                     "order_length_m": round(3 * g.length * (1 + slack / 100), 1),
                     "model_equiv_length_m": 0.0, "r_ohm_per_km": u["r_ohm_per_km"],
                     "x_ohm_per_km": u["x_ohm_per_km"], "ampacity_A": u["ampacity_A"],
                     "feeder": "F-12 (ALT-A/B) or F-14 (ALT-C)", "connected": t.tx_id, "geometry": g,
                     "length_basis": "straight-line schematic route x3 single-core cables; not modelled electrically (short)"})
    return pd.DataFrame(rows)


def build_equipment(b: dict, poles: pd.DataFrame, transformers: pd.DataFrame) -> pd.DataFrame:
    """Conceptual switching/protection devices. No ratings beyond voltage class
    and no settings are assigned - protection coordination is out of scope."""
    pid_at = poles.dropna(subset=["mv_node"]).set_index("mv_node")
    rows = []

    def add(eid, etype, node, rating, feeder, drawing, status="PROPOSED", modelled="no", x=None, y=None):
        if x is None and node in pid_at.index:
            x, y = pid_at.at[node, "x"], pid_at.at[node, "y"]
        rows.append({"equip_id": eid, "type": etype, "location": node, "x": x, "y": y,
                     "conceptual_rating": rating, "quantity": 1, "feeder": feeder,
                     "drawing": drawing, "status": status, "in_network_model": modelled})
    add("CB-F12", "Feeder circuit breaker (existing, at TS)", "TS", "27.6 kV class; rating not known", "F-12",
        "UDP-E-001", "EXISTING", "yes (switch)", x=None, y=None)
    add("SW-SP", "3-ph gang-operated load-break switch (development isolation / ALT-C tie)", "SP",
        "27.6 kV class, rating TBD", "F-12", "UDP-E-001", "PROPOSED", "yes (bus-bus switch)")
    sw = switchgear_at(b)
    riser_nodes = sorted({sd["riser_at"] for sd in b["subdivisions"].values()} |
                         {v["at"] for v in b["commercial"].values()} | {"J4"})
    for node in riser_nodes:
        add(f"FCO-{node}", "Riser pole: 3-ph fused cutouts + surge arresters + cable terminations",
            node, "27 kV class; fuse size NOT selected", "F-12", "UDP-E-009", "PROPOSED", "no")
    for sid_, (node, xy) in ((v[0], (k, v[1])) for k, v in sw.items()):
        sg = b["switchgear"][sid_]
        add(sid_, sg["type"], node, f"28 kV class, {sg['ways']} ways; fuse sizes NOT selected", "F-12",
            "UDP-E-009", "PROPOSED", "no", x=xy[0], y=xy[1])
    for sid in b["subdivisions"]:
        lp = ug_loop(b, sid)
        mid = lp["ring"].interpolate(0.5, normalized=True)
        add(f"NOP-{sid}", "Normally-open point in UG loop (padmount switching)", sid,
            "28 kV class", "F-12", "UDP-E-009", "PROPOSED", "no", x=round(mid.x, 2), y=round(mid.y, 2))
    der_xy = b["der"]["BESS"]["xy"]
    add("REC-DER", "Pad-mounted DER interconnection recloser (PV + BESS), fed from PMS-J4", "J4",
        "27.6 kV class; settings NOT determined", "F-12", "UDP-E-010", "PROPOSED", "no",
        x=der_xy[0] + 30, y=der_xy[1] + 10)
    add("CB-F14", "New feeder circuit breaker at TS (ALT-C)", "TS", "27.6 kV class, rating TBD", "F-14",
        "UDP-E-012", "ALTERNATIVE", "yes (ALT-C)", x=None, y=None)
    return pd.DataFrame(rows)


def build_all(b: dict, terrain: str = "baseline") -> dict:
    poles = build_poles(b, terrain)
    spans = tension_sections(b, poles, build_spans(b, poles))
    tx = build_transformers(b)
    ug = build_ug_cables(b, tx)
    eq = build_equipment(b, poles, tx)
    return {"poles": poles, "spans": spans, "transformers": tx, "ug_cables": ug, "equipment": eq,
            "nodes": node_coordinates(b)}
