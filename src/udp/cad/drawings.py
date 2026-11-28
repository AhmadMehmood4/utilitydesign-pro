"""UDP-E drawing package generator (ezdxf). Every drawing is generated from the
design basis, asset model, mechanical results and the pandapower network, so
IDs, coordinates, ratings and results match GIS and the schedules.

    from udp.cad import drawings; drawings.build_all(b, a, mech, results)
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from .. import config as CFG
from .. import conductors as C
from ..assets import ground_elevation, ug_loop
from ..mechanics import inclined_catenary
from .common import SHEETS, Sheet

SHEETS["A0"] = (1189.0, 841.0)
OUT = CFG.OUT_ROOT / "cad"


def _meta(b):
    m = b["meta"]
    return {"revision": b.get("drawing", {}).get("revision", m.get("revision", "B")),
            "date": b.get("drawing", {}).get("revision_date", m.get("date")),
            "project_no": m["project_no"], "project_name": "Cedar Ridge 27.6 kV Distribution Extension",
            "client": m["client"], "prepared_by": b.get("drawing", {}).get("prepared_by", m.get("prepared_by"))}


REVS = [("B", "2026-11-25", "Phase 2 first issue for preliminary design review", "UDP"),
        ("A", "2026-11-25", "Phase 1 - calculations only; no drawing issued", "UDP")]


# ======================================================================= symbols
def sym_breaker(sh, x, y, lab, layer="E-SWGR"):
    sh.rect(x - 3, y - 3, 6, 6, layer, paper=False)
    sh.text(lab, (x, y + 5), 2.2, "G-ANNO", "BOTTOM_CENTER")


def sym_switch(sh, x0, y, x1, lab, normally_open=False, layer="E-SWGR"):
    xm = (x0 + x1) / 2
    sh.line((x0, y), (xm - 3, y), layer)
    sh.line((xm - 3, y), (xm + 3, y + (4 if normally_open else 1.2)), layer)
    sh.line((xm + 3.5, y), (x1, y), layer)
    sh.circle((xm - 3, y), 0.6, layer)
    sh.text(lab + (" (N.O.)" if normally_open else ""), (xm, y + 6), 2.2, "G-ANNO", "BOTTOM_CENTER")


def sym_fuse_v(sh, x, y_top, lab, length=12, layer="E-SWGR"):
    """vertical riser cutout symbol from y_top downward; returns bottom y"""
    sh.line((x, y_top), (x, y_top - 3), layer)
    sh.rect(x - 1.5, y_top - 9, 3, 6, layer, paper=False)
    sh.line((x, y_top - 3), (x, y_top - 9), layer)
    sh.line((x, y_top - 9), (x, y_top - length), layer)
    sh.text(lab, (x + 3, y_top - 7), 2.0, "G-ANNO")
    return y_top - length


def sym_xfmr_v(sh, x, y_top, lab_lines, layer="E-XFMR"):
    sh.circle((x, y_top - 4), 4, layer)
    sh.circle((x, y_top - 10), 4, layer)
    for i, t in enumerate(lab_lines):
        sh.text(t, (x + 6, y_top - 4 - 3.2 * i), 2.0, "G-ANNO")
    return y_top - 14


def sym_load(sh, x, y_top, lab_lines, layer="E-EQPT"):
    sh.line((x, y_top), (x, y_top - 6), layer)
    h = sh.msp.add_hatch(color=7, dxfattribs={"layer": layer})
    h.paths.add_polyline_path([(x - 2.5, y_top - 6), (x + 2.5, y_top - 6), (x, y_top - 10)], is_closed=True)
    for i, t in enumerate(lab_lines):
        sh.text(t, (x, y_top - 13 - 3.2 * i), 2.0, "G-ANNO", "TOP_CENTER")


def sym_box(sh, x, y_top, w, h, lab, layer, sub=None):
    sh.rect(x - w / 2, y_top - h, w, h, layer, paper=False)
    sh.text(lab, (x, y_top - h / 2), 2.2, "G-ANNO", "MIDDLE_CENTER")
    if sub:
        for i, t in enumerate(sub):
            sh.text(t, (x, y_top - h - 3 - 3.2 * i), 2.0, "G-ANNO", "TOP_CENTER")
    return y_top - h


def sym_pv(sh, x, y_top, lab):
    sh.rect(x - 6, y_top - 10, 12, 10, "E-DER", paper=False)
    sh.line((x - 6, y_top - 10), (x + 6, y_top), "E-DER")
    sh.text("PV", (x - 3, y_top - 3), 2.2, "G-ANNO", "MIDDLE_CENTER")
    sh.text("=/~", (x + 2.5, y_top - 7.5), 1.8, "G-ANNO", "MIDDLE_CENTER")
    for i, t in enumerate(lab):
        sh.text(t, (x, y_top - 13 - 3.2 * i), 2.0, "G-ANNO", "TOP_CENTER")


def sym_bess(sh, x, y_top, lab):
    sh.rect(x - 6, y_top - 10, 12, 10, "E-DER", paper=False)
    for k, hh in enumerate((6, 3.5, 6, 3.5)):
        xx = x - 3 + 2 * k
        sh.line((xx, y_top - 5 - hh / 2), (xx, y_top - 5 + hh / 2), "E-DER")
    for i, t in enumerate(lab):
        sh.text(t, (x, y_top - 13 - 3.2 * i), 2.0, "G-ANNO", "TOP_CENTER")


def sym_ev(sh, x, y_top, lab, layer="E-EV", dashed=False):
    sh.rect(x - 5, y_top - 8, 10, 8, layer, paper=False, **({"linetype": "DASHED"} if dashed else {}))
    sh.text("EV", (x, y_top - 4), 2.4, "G-ANNO", "MIDDLE_CENTER")
    for i, t in enumerate(lab):
        sh.text(t, (x, y_top - 11 - 3.0 * i), 1.8, "G-ANNO", "TOP_CENTER")


def node_dot(sh, x, y, lab=None, layer="E-BUS"):
    h = sh.msp.add_hatch(color=7, dxfattribs={"layer": layer})
    h.paths.add_edge_path().add_arc((x, y), 1.0, 0, 360)
    if lab:
        sh.text(lab, (x, y - 3.5), 2.4, "G-ANNO", "TOP_CENTER")


# ======================================================================= E-001
def e001_sld(b, nets):
    sh = Sheet("UDP-E-001", "Overall electrical distribution single-line diagram (existing, proposed and ALT-C)",
               "A1", 1.0, "NTS", "mm",
               notes=["Topology generated from the pandapower model (udp.network.build); connectivity exported to UDP-E-001_connectivity.json and verified by tests/test_cad.py.",
                      "Equipment ratings are conceptual (voltage class, kVA, MW). Breaker, fuse and recloser ratings and ALL protection settings are NOT determined - no protection coordination performed.",
                      "F-12 is shown as its model equivalent (8 x 1.0 km, uniformly distributed existing load). TS and F-12 are hypothetical.",
                      "ALT-C items (magenta, dash-dot) exist only in the dedicated-feeder alternative; in ALT-C SW-SP is OPEN (N.O. tie).",
                      "Residential transformers are aggregated per subdivision; individual IDs are listed on UDP-E-014 and outputs/schedules/transformer_schedule.csv.",
                      "Assumed planning limit for F-12 / F-14 (ASM-S05) is a planning criterion, not a breaker or conductor rating."],
               calc_refs=["outputs/tables/p2_feeders.csv", "outputs/tables/p2_short_circuit.csv", "outputs/schedules/transformer_schedule.csv"],
               text_scale=1.3)
    net = nets["S2"]
    L = net.line.set_index("name")
    km = lambda n: L.at[n, "length_km"]
    y = 400.0
    # Phase 3: F-12 equivalent shortened on paper (NTS) to give the development side room;
    # 1.3x text; J4 taps spread over 160 mm (was 97 mm).
    xTS, xF, xSP = 60.0, 250.0, 292.0
    xs = {"SP": xSP, "J1": 375.0, "J2": 480.0, "J3": 585.0, "J4": 680.0}
    sc = pd.read_csv(CFG.OUT_ROOT / "outputs/tables/p2_short_circuit.csv")
    ik = sc[sc.scenario_id == "S2"].set_index("bus_id").ikss_kA
    # source + TS bus
    sh.line((xTS, y - 70), (xTS, y + 40), "E-BUS")
    sh.text("TS 27.6 kV BUS (hypothetical)", (xTS, y + 44), 3.0, "G-ANNO", "BOTTOM_CENTER")
    sh.text(f"Source: Ik''max {b['system']['source_isc_3ph_kA']} kA, X/R {b['system']['source_x_over_r']:g}, {b['system']['source_v_pu']} pu",
            (xTS, y + 50), 2.2, "G-ANNO", "BOTTOM_CENTER")
    sh.circle((xTS - 25, y), 6, "E-EQPT")
    sh.text("~", (xTS - 25, y), 4, "G-ANNO", "MIDDLE_CENTER")
    sh.line((xTS - 19, y), (xTS, y), "E-EQPT")
    sh.text("UPSTREAM GRID", (xTS - 25, y - 10), 2.0, "G-ANNO", "TOP_CENTER")
    # F-12
    sh.line((xTS, y), (xTS + 17, y), "E-EXST-OH")
    sym_breaker(sh, xTS + 20, y, "CB-F12 (existing)")
    sh.line((xTS + 23, y), (xF, y), "E-EXST-OH")
    f = b["feeders"]["F-12"]
    sh.text(f"EXISTING F-12: {f['n_sections']} x {km('F12 sec 1'):.1f} km {C.get(f['conductor']).size} ACSR '{f['conductor'].title()}' (model equivalent)",
            ((xTS + xF) / 2, y + 3), 2.4, "G-ANNO", "BOTTOM_CENTER")
    sym_load(sh, (xTS + xF) / 2, y - 2, [f"Existing F-12 load {f['existing_peak_MW']} MW (yr 0),",
                                         f"{f['existing_peak_MW'] * CFG.growth_factor(b):.1f} MW at yr 10 - distributed"])
    node_dot(sh, xF, y, "F12-8 (F-12 end)")
    sym_switch(sh, xF, y, xSP - 2, "SW-SP")
    sh.line((xSP, y - 8), (xSP, y + 8), "E-BUS")
    sh.text(f"SP  Ik'' {ik['SP']:.2f} kA", (xSP, y + 10), 2.4, "G-ANNO", "BOTTOM_CENTER")
    conn = [("TS", "F12-8", "F-12"), ("F12-8", "SP", "SW-SP")]
    # trunk
    t = b["overhead_trunk"]
    names = list(t["nodes"])
    for a_, c_ in zip(names[:-1], names[1:]):
        lname = f"OH trunk {a_}-{c_}"
        sh.line((xs[a_], y), (xs[c_], y), "E-PROP-OH")
        sh.text(f"{km(lname) * 1000:.0f} m {C.get(t['conductor']).size} {t['conductor'].title()}", ((xs[a_] + xs[c_]) / 2, y - 2.5),
                2.0, "G-ANNO", "TOP_CENTER")
        node_dot(sh, xs[c_], y)
        sh.text(f"{c_}  {ik[c_]:.2f} kA", (xs[c_] - 2, y + 6), 2.4, "G-ANNO", "BOTTOM_RIGHT")
        conn.append((a_, c_, lname))
    sh.text("PROPOSED 27.6 kV OVERHEAD TRUNK OH-T1 (Concession Rd)", ((xSP + xs["J4"]) / 2, y + 14), 2.8, "G-ANNO", "BOTTOM_CENTER")
    # branch to J5
    br = b["overhead_branch"]
    xJ5, yJ5 = xs["J2"] + 40, y + 120
    sh.line((xs["J2"], y), (xs["J2"], yJ5), "E-PROP-OH")
    sh.line((xs["J2"], yJ5), (xJ5, yJ5), "E-PROP-OH")
    node_dot(sh, xJ5, yJ5, None)
    sh.text(f"J5  {ik['J5']:.2f} kA", (xJ5 + 3, yJ5 + 2), 2.4, "G-ANNO")
    sh.text(f"OH-B1 {km('OH branch J2-J5') * 1000:.0f} m {C.get(br['conductor']).size} {br['conductor'].title()}",
            (xs["J2"] - 3, y + 60), 2.0, "G-ANNO", "MIDDLE_RIGHT")
    conn.append(("J2", "J5", "OH branch J2-J5"))
    tx = pd.read_csv(CFG.OUT_ROOT / "outputs/schedules/transformer_schedule.csv") if (CFG.OUT_ROOT / "outputs/schedules/transformer_schedule.csv").exists() else None

    def subdiv(x, ytop, sid, riser):
        yb = sym_fuse_v(sh, x, ytop, f"FCO-{riser}")
        sh.line((x, yb), (x, yb - 18), "E-PROP-UG")
        sd = b["subdivisions"][sid]
        n = int((tx.serves == sid).sum()) if tx is not None else 0
        sh.text(f"UG-{sid} {km('UG ' + sid) * 1000:.0f} m equiv. (open loop, NOP)", (x + 3, yb - 9), 2.0, "G-ANNO")
        yb2 = sym_xfmr_v(sh, x, yb - 18, [f"{n} x {b['residential']['padmount_kVA']} kVA 1-ph padmount", f"TX-{sid}-01..{n:02d}  15.9 kV / 120/240 V"])
        sym_load(sh, x, yb2, [f"{sid}: {sd['homes']} homes" + (" (phase 2)" if sd["phase"] == 2 else "")])
        conn.append((riser, sid, f"UG {sid}"))
    subdiv(xs["J1"], y, "N1", "J1")
    subdiv(xs["J3"], y, "N3", "J3")
    # N2 from J5 (drawn downward to the right of J5)
    sh.line((xJ5, yJ5), (xJ5 + 30, yJ5), "E-PROP-OH")
    subdiv(xJ5 + 30, yJ5, "N2", "J5")

    def pms(x, ytop, node, name):
        yb = sym_fuse_v(sh, x, ytop, f"FCO-{node}")
        sh.line((x, yb), (x, yb - 6), "E-PROP-UG")
        return sym_box(sh, x, yb - 6, 26, 8, name, "E-SWGR")
    # J2 -> PMS-J2 -> plaza, school
    yb = pms(xs["J2"], y, "J2", "PMS-J2")
    for dx, cid in ((-20, "PLAZA"), (20, "SCHOOL")):
        c = b["commercial"][cid]
        sh.line((xs["J2"] + dx, yb), (xs["J2"] + dx, yb - 10), "E-PROP-UG")
        y2 = sym_xfmr_v(sh, xs["J2"] + dx, yb - 10, [f"TX-{cid}", f"{c['xfmr_kVA']} kVA 27.6/0.6 kV"] if dx > 0 else [])
        if dx < 0:
            sh.text(f"TX-{cid}", (xs["J2"] + dx - 6, yb - 14), 2.0, "G-ANNO", "MIDDLE_RIGHT")
            sh.text(f"{c['xfmr_kVA']} kVA 27.6/0.6 kV", (xs["J2"] + dx - 6, yb - 17.2), 2.0, "G-ANNO", "MIDDLE_RIGHT")
        sym_load(sh, xs["J2"] + dx, y2, [f"{cid.title()} {c['peak_kW']} kW"])
        conn.append(("J2", cid, f"TX {cid}"))
    # J4 -> PMS-J4 -> N4, EV, DER
    x4 = xs["J4"]
    yb = pms(x4, y, "J4", "PMS-J4")
    taps = {"N4": x4 - 50, "EV_HUB": x4 + 2, "PV": x4 + 58, "BESS": x4 + 110}
    sh.line((taps["N4"], yb - 4), (taps["BESS"], yb - 4), "E-PROP-UG")
    sh.line((x4, yb), (x4, yb - 4), "E-PROP-UG")
    xN4 = taps["N4"]
    sh.line((xN4, yb - 4), (xN4, yb - 14), "E-PROP-UG")
    n4 = int((tx.serves == "N4").sum()) if tx is not None else 0
    y2 = sym_xfmr_v(sh, xN4, yb - 14, [f"{n4} x 50 kVA 1-ph", "TX-N4-01..", f"UG-N4 {km('UG N4') * 1000:.0f} m eq."])
    sym_load(sh, xN4, y2, ["N4: 150 homes (phase 2)"])
    conn.append(("J4", "N4", "UG N4"))
    ev = b["commercial"]["EV_HUB"]
    xe = taps["EV_HUB"]
    sh.line((xe, yb - 4), (xe, yb - 14), "E-PROP-UG")
    y2 = sym_xfmr_v(sh, xe, yb - 14, [])
    sh.text("TX-EVHUB", (xe + 5, yb - 30), 2.0, "G-ANNO")
    sh.text(f"{ev['xfmr_kVA_phase1']}->{ev['xfmr_kVA_buildout']} kVA", (xe + 5, yb - 34.0), 2.0, "G-ANNO")
    sym_ev(sh, xe, y2 - 2, [f"EV-HUB-1 {ev['chargers_phase1']}->{ev['chargers_buildout']} x {ev['kW_each']} kW"])
    sh.line((xe, y2), (xe, y2 - 2), "E-EV")
    conn.append(("J4", "EV_HUB", "TX EV_HUB"))
    xr = (taps["PV"] + taps["BESS"]) / 2
    sh.line((xr, yb - 4), (xr, yb - 8), "E-PROP-UG")
    sym_box(sh, xr, yb - 8, 26, 8, "REC-DER", "E-SWGR", ["recloser (settings TBD)"])
    sh.line((taps["PV"], yb - 21), (taps["BESS"], yb - 21), "E-PROP-UG")
    sh.line((xr, yb - 15), (xr, yb - 21), "E-PROP-UG")
    d = b["der"]
    for key, xx in (("PV", taps["PV"]), ("BESS", taps["BESS"])):
        sh.line((xx, yb - 21), (xx, yb - 25), "E-PROP-UG")
        y2 = sym_xfmr_v(sh, xx, yb - 25, [])
        sh.text(f"TX-{key} {d[key]['xfmr_kVA']} kVA", (xx + 5, yb - 33), 2.0, "G-ANNO")
        if key == "PV":
            sym_pv(sh, xx, y2 - 1, [f"PV-1 {d['PV']['ac_MW']} MWac"])
        else:
            sym_bess(sh, xx, y2 - 1, [f"BESS-1 {d['BESS']['p_MW']} MW / {d['BESS']['e_MWh']} MWh", "(ALT-B)"])
        conn.append(("J4", key, f"TX {key}"))
    # ALT-C F-14
    yA = y - 60
    sh.line((xTS, yA), (xTS + 17, yA), "E-ALT")
    sym_breaker(sh, xTS + 20, yA, "CB-F14 (ALT-C)", "E-ALT")
    nets_c = nets["ALT-C"].line.set_index("name")
    sh.line((xTS + 23, yA), (xSP, yA), "E-ALT")
    sh.line((xSP, yA), (xSP, y - 8), "E-ALT")
    f14 = b["feeders"]["F-14"]
    sh.text(f"ALT-C ONLY: NEW FEEDER F-14, {nets_c.at['NEW feeder F-14 TS-SP', 'length_km']:.1f} km {C.get(f14['conductor']).size} ACSR '{f14['conductor'].title()}' (route TBD). In ALT-C, SW-SP is OPEN.",
            ((xTS + xSP) / 2, yA - 3), 2.4, "G-ANNO", "TOP_CENTER", color=6)
    conn.append(("TS", "SP", "NEW feeder F-14 TS-SP (ALT-C)"))
    sh.legend([("E-EXST-OH", "line", "Existing (F-12)"), ("E-PROP-OH", "line", "Proposed overhead 27.6 kV"),
               ("E-PROP-UG", "line", "Proposed underground 27.6 kV"), ("E-ALT", "line", "Alternative ALT-C"),
               ("E-SWGR", "box", "Breaker / switchgear (conceptual)"), ("E-XFMR", "circle", "Transformer")], 30, 200)
    sh.text("Development-side equipment detail: UDP-E-010 (PV/BESS), UDP-E-011 (EV hub), UDP-E-009 (UG loops)", (30, 160), 2.2, "G-ANNO")
    sh.frame(_meta(b), REVS)
    sh.connectivity = [{"from": a_, "to": c_, "element": e} for a_, c_, e in conn]
    return sh


# ======================================================================= E-002
def e002_f12(b, nets, feeders):
    sh = Sheet("UDP-E-002", "Existing feeder F-12 model equivalent and Cedar Ridge interconnection (scenario S2)",
               "A3", 1.0, "NTS", "mm",
               notes=["F-12 geometry/topology beyond SP is unknown (hypothetical feeder); it is represented by 8 equal sections with uniformly distributed existing load (ASM-N02).",
                      "Section loads and bus voltages are pandapower results for S2 (build-out winter peak, year 10).",
                      "Planning limit is an ASSUMED planning criterion (ASM-S05), not a breaker rating or protective-device setting."],
               calc_refs=["outputs/tables/p2_feeders.csv", "udp.network.build()"])
    net = nets["S2"]
    y = 170.0
    xs = [30 + 30 * k for k in range(10)]
    sh.line((xs[0], y - 15), (xs[0], y + 15), "E-BUS")
    sh.text("TS", (xs[0], y + 18), 2.8, "G-ANNO", "BOTTOM_CENTER")
    sym_breaker(sh, xs[0] + 8, y, "CB-F12")
    sh.line((xs[0], y), (xs[0] + 5, y), "E-EXST-OH")
    vm = net.res_bus.vm_pu
    for k in range(1, 9):
        bi = net.bus.index[net.bus.name == f"F12-{k}"][0]
        x0 = xs[k - 1] + (11 if k == 1 else 0)
        sh.line((x0, y), (xs[k], y), "E-EXST-OH")
        node_dot(sh, xs[k], y)
        sh.text(f"F12-{k}", (xs[k], y + 4), 2.2, "G-ANNO", "BOTTOM_CENTER")
        sh.text(f"{vm[bi]:.3f} pu", (xs[k], y + 8), 2.0, "G-ANNO", "BOTTOM_CENTER")
        ld = net.load[net.load.name == f"F12 existing load {k}"].iloc[0]
        sym_load(sh, xs[k], y - 2, [f"{ld.p_mw:.2f} MW"])
        sh.text("1.0 km", ((xs[k - 1] + xs[k]) / 2, y - 3), 1.8, "G-ANNO", "TOP_CENTER")
    sym_switch(sh, xs[8], y, xs[9] - 2, "SW-SP")
    sh.line((xs[9], y - 10), (xs[9], y + 10), "E-BUS")
    spb = net.bus.index[net.bus.name == "SP"][0]
    sh.text(f"SP {vm[spb]:.3f} pu", (xs[9], y + 13), 2.4, "G-ANNO", "BOTTOM_CENTER")
    sh.line((xs[9], y), (xs[9] + 25, y), "E-PROP-OH")
    sh.text("to Cedar Ridge (UDP-E-001)", (xs[9] + 26, y), 2.2, "G-ANNO", "MIDDLE_LEFT")
    fr = feeders[(feeders.scenario_id == "S2") & (feeders.feeder == "F-12")].iloc[0]
    rows = [("Quantity (S2, F-12 head at TS)", "Value"), ("Current I [A]", f"{fr.I_head_A:.1f}"),
            ("P [MW] (+ = TS to feeder)", f"{fr.P_head_MW:.2f}"), ("Q [Mvar]", f"{fr.Q_head_Mvar:.2f}"),
            ("S [MVA]", f"{fr.S_head_MVA:.2f}"), ("Conductor ampacity [A] (Southwire, 75 C)", f"{fr.conductor_ampacity_A:.0f}"),
            ("ASSUMED planning limit [A] (ASM-S05)", f"{fr.planning_limit_A:.1f}"),
            ("Loading [% of planning limit]", f"{fr.loading_pct_of_planning_limit:.1f}"),
            ("Remaining capacity [A]", f"{fr.remaining_capacity_A:.1f}"), ("Breaker continuous rating", "not known / not modelled"),
            ("Min. bus voltage [pu]", f"{fr.V_min_pu:.3f}"), ("Feeder losses [kW]", f"{fr.losses_kW:.0f}")]
    x0, y0 = 30, 110
    for i, (k, v) in enumerate(rows):
        yy = y0 - 6 * i
        sh.rect(x0, yy - 6, 90, 6, "G-TABL", paper=False)
        sh.rect(x0 + 90, yy - 6, 30, 6, "G-TABL", paper=False)
        sh.text(k, (x0 + 1, yy - 4.3), 2.1, "G-TABL")
        sh.text(v, (x0 + 119, yy - 4.3), 2.1, "G-TABL", "BOTTOM_RIGHT")
    sh.frame(_meta(b), REVS)
    return sh


# ======================================================================= plan helpers
def draw_site_base(sh, b, a, lots=True, subdivisions=True, clip_mm=12.0):
    """Roads (+ optionally subdivisions), clipped to the sheet's inner border so no
    base-map linework crosses the border (Phase 3 correction C)."""
    from shapely.geometry import LineString, box as sbox
    from .common import SHEETS as _S
    Wp, Hp = _S[sh.sheet]
    win = sbox(*sh.P(clip_mm, clip_mm), *sh.P(Wp - clip_mm, Hp - clip_mm))

    def _draw(geom, closed=False):
        g = geom.intersection(win)
        parts = getattr(g, "geoms", [g])
        for p in parts:
            if p.is_empty:
                continue
            coords = list(p.exterior.coords) if p.geom_type == "Polygon" else list(p.coords)
            sh.pline(coords, "C-ROAD", closed=p.geom_type == "Polygon")
    for name, pts in b["road_centrelines"].items():
        _draw(LineString(pts))
    w = b.get("road_corridor", {}).get("allowance_width_m", 26.0)
    for pts in b["road_centrelines"].values():
        _draw(LineString(pts).buffer(w / 2, cap_style="flat"))
    if not subdivisions:
        return
    for sid, sd in b["subdivisions"].items():
        sh.pline(sd["polygon"], "C-BNDY", closed=True)
        cx = np.mean([p[0] for p in sd["polygon"]])
        cy = np.mean([p[1] for p in sd["polygon"]])
        sh.text(f"{sid} - {sd['homes']} homes (phase {sd['phase']})", (cx, cy), 3.0, "G-ANNO", "MIDDLE_CENTER")


def draw_poles(sh, a, mech, size_mm=1.2, labels=True, every=1):
    pr = mech["poles"].set_index("pole_id")
    for r in a["poles"].itertuples():
        s = size_mm * sh.scale
        if r.structure.startswith(("DEAD", "LARGE")):
            h = sh.msp.add_hatch(color=7, dxfattribs={"layer": "E-POLE"})
            h.paths.add_polyline_path([(r.x - s, r.y - s), (r.x + s, r.y - s), (r.x + s, r.y + s), (r.x - s, r.y + s)], is_closed=True)
        elif r.structure.startswith("SMALL"):
            sh.pline([(r.x - s * 1.4, r.y), (r.x, r.y + s * 1.4), (r.x + s * 1.4, r.y), (r.x, r.y - s * 1.4)], "E-POLE", True)
        else:
            sh.circle((r.x, r.y), s, "E-POLE")
        if labels and (int(r.seq) % every == 0 or not r.structure.startswith("TANGENT")):
            off = 3.0 * sh.scale * (1 if int(r.seq) % 2 else -1)
            sh.text(r.pole_id, (r.x, r.y + off), 2.0, "G-ANNO", "BOTTOM_CENTER" if off > 0 else "TOP_CENTER")


def draw_guys(sh, b, a, mech):
    ps = a["poles"].set_index("pole_id")
    pr = mech["poles"].set_index("pole_id")
    for pid, r in pr[pr.guy_required].iterrows():
        p = ps.loc[pid]
        lead = p.primary_attach_h_m * b["guying"]["lead_to_height_ratio"]
        ang = math.radians(r.tension_resultant_dir_deg + 180)
        n = int(r.n_guys)
        for k in range(n):
            da = math.radians((k - (n - 1) / 2) * 12)
            ex, ey = p.x + lead * math.cos(ang + da), p.y + lead * math.sin(ang + da)
            sh.line((p.x, p.y), (ex, ey), "E-GUY")
            sh.circle((ex, ey), 0.8 * sh.scale, "E-GUY")
        sh.text(f"{n} GUY{'S' if n > 1 else ''}", (p.x + lead * math.cos(ang) * 1.25, p.y + lead * math.sin(ang) * 1.25),
                1.8, "G-ANNO", "MIDDLE_CENTER", color=30)


def north_and_scale(sh, x_mm, y_mm, bar_m, label_every):
    sh.pline([(x_mm, y_mm), (x_mm + 3, y_mm - 2), (x_mm, y_mm + 10), (x_mm - 3, y_mm - 2)], "G-SYMB", True, paper=True)
    sh.text("GRID N", (x_mm, y_mm + 12), 2.5, "G-SYMB", "BOTTOM_CENTER", paper=True)
    sh.text("(site grid +Y, not true north)", (x_mm, y_mm - 5), 1.8, "G-SYMB", "TOP_CENTER", paper=True)
    x0, y0 = sh.P(x_mm - 60, y_mm - 20)
    for k in range(4):
        seg = bar_m / 4
        pts = [(x0 + k * seg, y0), (x0 + (k + 1) * seg, y0), (x0 + (k + 1) * seg, y0 + 1.5 * sh.scale), (x0 + k * seg, y0 + 1.5 * sh.scale)]
        if k % 2 == 0:
            h = sh.msp.add_hatch(color=7, dxfattribs={"layer": "G-SYMB"})
            h.paths.add_polyline_path(pts, is_closed=True)
        sh.pline(pts, "G-SYMB", True)
        sh.text(f"{k * seg:g}", (x0 + k * seg, y0 - 1.0 * sh.scale), 1.8, "G-SYMB", "TOP_CENTER")
    sh.text(f"{bar_m:g} m", (x0 + bar_m, y0 - 1.0 * sh.scale), 1.8, "G-SYMB", "TOP_CENTER")
    sh.text(f"SCALE {sh.scale_text}", (x0, y0 + 3.0 * sh.scale), 2.2, "G-SYMB")


# ======================================================================= E-003
def e003_routing(b, a, mech):
    sh = Sheet("UDP-E-003", "Overall utility infrastructure routing plan", "A1", 4.0, "1:4000", "m", origin=(-420.0, -1180.0),
               notes=["Coordinates: Cedar Ridge Site Grid (hypothetical local grid, metres). Same coordinates as gis/cedar_ridge_engineering.gpkg.",
                      "Overhead trunk/branch follow the north/east road allowance at the pole-line offset (ASM-G03); subdivisions are served underground from riser poles / padmounted switchgear.",
                      "F-12 and the ALT-C F-14 route to the TS are schematic only (8.0 km, outside the study area).",
                      "Indicative lots are for visualisation only."],
               calc_refs=["outputs/schedules/*.csv", "gis/cedar_ridge_engineering.gpkg"])
    draw_site_base(sh, b, a)
    for sd in b["subdivisions"].values():
        pass
    for key in ("overhead_trunk", "overhead_branch"):
        sh.pline(b[key]["pole_line"], "E-PROP-OH", const_width=0.5 * sh.scale)
    draw_poles(sh, a, mech, 0.7, labels=False)
    for r in a["ug_cables"].itertuples():
        sh.pline(list(r.geometry.coords), "E-PROP-UG")
    for r in a["transformers"].itertuples():
        s = (0.6 if r.category == "Residential padmount" else 1.2) * sh.scale
        sh.rect(r.x - s, r.y - s, 2 * s, 2 * s, "E-XFMR", paper=False)
        if r.category != "Residential padmount":
            sh.text(f"{r.tx_id} {r.kVA:g} kVA", (r.x + 2 * s, r.y), 2.0, "G-ANNO", "MIDDLE_LEFT")
    for r in a["equipment"].dropna(subset=["x"]).itertuples():
        if r.equip_id.startswith(("PMS", "REC", "SW-")):
            s = 1.2 * sh.scale
            sh.rect(r.x - s, r.y - s * 0.7, 2 * s, 1.4 * s, "E-SWGR", paper=False)
            sh.text(r.equip_id, (r.x, r.y - 2.2 * s), 2.0, "G-ANNO", "TOP_CENTER")
    sh.pline(b["der"]["PV"]["polygon"], "E-DER", closed=True)
    pv = np.mean(b["der"]["PV"]["polygon"], axis=0)
    sh.text(f"PV-1 {b['der']['PV']['ac_MW']} MWac", tuple(pv), 3.0, "G-ANNO", "MIDDLE_CENTER")
    bx = b["der"]["BESS"]["xy"]
    sh.rect(bx[0] - 15, bx[1] - 8, 30, 16, "E-DER", paper=False)
    sh.text(f"BESS-1 {b['der']['BESS']['p_MW']} MW/{b['der']['BESS']['e_MWh']} MWh", (bx[0] + 18, bx[1]), 2.2, "G-ANNO", "MIDDLE_LEFT")
    ev = b["commercial"]["EV_HUB"]["xy"]
    sh.rect(ev[0] - 10, ev[1] - 6, 20, 12, "E-EV", paper=False)
    sh.text("EV-HUB-1", (ev[0], ev[1] + 9), 2.2, "G-ANNO", "BOTTOM_CENTER")
    for cid in ("PLAZA", "SCHOOL"):
        c = b["commercial"][cid]["xy"]
        sh.text(f"{cid.title()} {b['commercial'][cid]['peak_kW']} kW", (c[0] + 10, c[1] + 10), 2.2, "G-ANNO")
    sp = a["nodes"]["SP"]
    sh.pline([(sp[0] - 300, sp[1]), sp], "E-EXST-OH", const_width=0.5 * sh.scale)
    sh.text("EXISTING F-12 to TS (8.0 km, schematic)", (sp[0] - 300, sp[1] + 8), 2.4, "G-ANNO")
    sh.pline([(sp[0] - 300, sp[1] - 26), (sp[0] - 20, sp[1] - 26), sp], "E-ALT")
    sh.text("ALT-C NEW F-14 to TS (schematic, route TBD)", (sp[0] - 300, sp[1] - 40), 2.4, "G-ANNO", color=6)
    for n, (x, y) in a["nodes"].items():
        sh.text(n, (x + 6, y + 10), 2.6, "G-ANNO")
    for key in ("overhead_trunk", "overhead_branch"):
        L = b[key]
        mid = L["pole_line"][len(L["pole_line"]) // 2]
        sh.text(f"{L['id']} 27.6 kV {C.get(L['conductor']).size} ACSR", (mid[0] + 10, mid[1] + 22), 2.6, "G-ANNO")
    sh.legend([("E-EXST-OH", "line", "Existing F-12 (schematic)"), ("E-PROP-OH", "line", "Proposed 27.6 kV overhead"),
               ("E-PROP-UG", "line", "Proposed 27.6 kV underground"), ("E-ALT", "line", "Alternative ALT-C F-14"),
               ("E-POLE", "circle", "Pole (tangent) / filled = dead-end"), ("E-XFMR", "box", "Transformer"),
               ("E-SWGR", "box", "Switchgear / recloser / switch"), ("C-ROAD", "line", "Road centreline / allowance"),
               ("C-BNDY", "line", "Subdivision boundary")], 20, 140)
    north_and_scale(sh, 600, 540, 500, 125)
    sh.frame(_meta(b), REVS)
    return sh


# ======================================================================= E-004
def e004_pole_span(b, a, mech):
    sh = Sheet("UDP-E-004", "Overhead utility pole and span layout (OH-T1 and OH-B1)", "A1", 2.5, "1:2500", "m",
               origin=(-110.0, -700.0),
               notes=["Pole positions: route vertices + equal spacing so no span exceeds 45 m (ASM-G01). Coordinates identical to GIS layer oh_poles.",
                      "Span dimensions are true horizontal span lengths (m) between pole centres (AutoCAD DIMALIGNED entities, editable).",
                      "Structure class from deflection: tangent <= 2 deg, small angle <= 15 deg, large angle <= 60 deg, else dead-end (ASM-P06).",
                      "Guys shown are PRELIMINARY screening results (direction opposite to conductor tension resultant, lead = attachment height). Anchor locations, soil capacity and pole buckling NOT checked.",
                      "Tension sections: TS-T1 (T001-T039), TS-B1 (T024-B015)."],
               calc_refs=["outputs/schedules/pole_schedule.csv", "outputs/schedules/span_schedule.csv", "outputs/tables/p2_pole_results.csv"])
    sh.notes.append("Subdivision blocks N1-N4 are omitted for clarity on this sheet - see UDP-E-003. Road linework clipped at the sheet border.")
    draw_site_base(sh, b, a, subdivisions=False)
    for key in ("overhead_trunk", "overhead_branch"):
        sh.pline(b[key]["pole_line"], "E-PROP-OH")
    draw_poles(sh, a, mech, 1.1, labels=False)
    ps = a["poles"].set_index("pole_id")
    for r in a["poles"].itertuples():
        vertical = r.line_prefix == "B"
        k = int(r.seq)
        off = 4.0 * sh.scale
        if vertical:
            sh.text(r.pole_id, (r.x + abs(off), r.y), 2.0, "G-ANNO", "MIDDLE_LEFT")
        else:
            sh.text(r.pole_id, (r.x, r.y + off), 2.0, "G-ANNO", "BOTTOM_CENTER" if off > 0 else "TOP_CENTER")
        if not r.structure.startswith("TANGENT"):
            txt = r.structure + (f" {r.deflection_deg:.1f} deg" if r.deflection_deg == r.deflection_deg and r.deflection_deg is not None else "")
            sh.text(txt, (r.x + 3 * sh.scale, r.y - 10 * sh.scale), 1.9, "G-ANNO", color=1)
    for s in a["spans"].itertuples():
        side = -6 if s.line_id.startswith("OH-T") else -7
        sh.dim((s.x1, s.y1), (s.x2, s.y2), distance_mm=side)
    draw_guys(sh, b, a, mech)
    sh.legend([("E-POLE", "circle", "Tangent pole"), ("E-POLE", "box", "Dead-end pole (filled)"),
               ("E-POLE", "tri", "Small-angle pole (diamond)"), ("E-GUY", "line", "Preliminary guy + anchor"),
               ("E-PROP-OH", "line", "Proposed 27.6 kV OH line"), ("G-DIMS", "line", "Span length dimension (m)")], 20, 520)
    north_and_scale(sh, 600, 540, 200, 50)
    sh.frame(_meta(b), REVS)
    return sh


# ======================================================================= pole details (mm)
def _pole_elev(sh, b, x0, title, crossarms=1, strain=False, info=True):
    """Draw a pole elevation at x0 (mm), ground at y=0; returns key heights (mm)."""
    p = CFG.wood_pole(b)
    fr = b["framing"]
    L = p.length_m * 1000
    sd = p.setting_depth_m * 1000
    hag = L - sd
    dgl, dtop = p.gl_circumference_m / math.pi * 1000, p.top_circumference_m / math.pi * 1000
    d_butt = dgl + (dgl - dtop) * sd / hag
    sh.pline([(x0 - d_butt / 2, -sd), (x0 - dtop / 2, hag), (x0 + dtop / 2, hag), (x0 + d_butt / 2, -sd)], "E-POLE", True)
    sh.line((x0 - 3500, 0), (x0 + 3500, 0), "C-TOPO", const_width=0)
    for k in range(-3, 4):
        sh.line((x0 + k * 1000, 0), (x0 + k * 1000 - 300, -300), "C-TOPO")
    h_arm = hag - fr["crossarm_below_top_m"] * 1000
    arm = fr["crossarm_length_m"] * 1000
    for k in range(crossarms):
        yy = h_arm - k * 120
        sh.rect(x0 - arm / 2, yy - 90, arm, 90, "E-POLE", paper=False)
    h_att = h_arm
    for off in fr["phase_offsets_m"]:
        xo = x0 + off * 1000
        if strain:
            sh.line((xo, h_att), (xo, h_att + 60), "E-EQPT")
            sh.rect(xo - 40, h_att + 60, 80, 380, "E-EQPT", paper=False)
            sh.circle((xo, h_att + 520), 25, "E-PROP-OH")
        else:
            sh.rect(xo - 45, h_att, 90, 200, "E-EQPT", paper=False)
            sh.circle((xo, h_att + 230), 25, "E-PROP-OH")
    h_neu = h_att - fr["neutral_below_primary_m"] * 1000
    sh.line((x0 + dtop / 2, h_neu), (x0 + dtop / 2 + 250, h_neu), "E-EQPT")
    sh.circle((x0 + dtop / 2 + 280, h_neu), 20, "E-PROP-OH")
    sh.text("NEUTRAL", (x0 + dtop / 2 + 330, h_neu), 2.0, "G-ANNO", "MIDDLE_LEFT")
    sh.text("A", (x0 + fr["phase_offsets_m"][0] * 1000, h_att + 700), 2.5, "G-ANNO", "BOTTOM_CENTER")
    sh.text("B", (x0 + fr["phase_offsets_m"][1] * 1000, h_att + 700), 2.5, "G-ANNO", "BOTTOM_CENTER")
    sh.text("C", (x0 + fr["phase_offsets_m"][2] * 1000, h_att + 700), 2.5, "G-ANNO", "BOTTOM_CENTER")
    sh.text("GROUND LINE (assumed level)", (x0 - 3400, 150), 2.0, "G-ANNO")
    # dimensions
    sh.dim((x0 - 1800, 0), (x0 - 1800, hag), distance_mm=-4)
    sh.dim((x0 - 1800, -sd), (x0 - 1800, 0), distance_mm=-4)
    sh.dim((x0 + 1600, 0), (x0 + 1600, h_att), distance_mm=4)
    sh.dim((x0 + 2300, 0), (x0 + 2300, h_neu), distance_mm=4)
    sh.dim((x0 - arm / 2, h_arm + 1200), (x0 + arm / 2, h_arm + 1200), distance_mm=4)
    offs = fr["phase_offsets_m"]
    sh.dim((x0 + offs[0] * 1000, h_att + 950), (x0 + offs[1] * 1000, h_att + 950), distance_mm=3)
    sh.dim((x0 + offs[1] * 1000, h_att + 950), (x0 + offs[2] * 1000, h_att + 950), distance_mm=3)
    sh.text(title, (x0, -sd - 900), 3.0, "G-ANNO", "TOP_CENTER")
    if info:
        sh.text(f"Height above grade {hag / 1000:.2f} m  |  setting depth {sd / 1000:.2f} m ({b['pole']['setting_depth_rule']})",
                (x0, -sd - 1300), 2.0, "G-ANNO", "TOP_CENTER")
    return {"hag": hag, "h_att": h_att, "h_neu": h_neu, "sd": sd}


def _pole_notes(b):
    return [f"Pole: {b['pole']['designation']}; fibre stress {b['pole']['fiber_stress_Pa'] / 1e6:.1f} MPa ({b['pole']['species']}). Class/strength TO BE CONFIRMED (ANSI O5.1 / CSA O15 not verified).",
            f"Crossarm {b['framing']['crossarm_length_m']} m; phase offsets {b['framing']['phase_offsets_m']} m from pole centreline (consistent with model phase spacing {b['system']['phase_spacing_m']} m).",
            "Framing, insulators and hardware are CONCEPTUAL. This is NOT a utility construction standard and compliance with CSA C22.3 No. 1 or any utility standard has NOT been verified.",
            "Loads from mechanical screening use a NESC Heavy PROXY loading case and NESC Grade B style factors (PROXY) - see docs/assumptions_register.csv."]


def e005_tangent(b, a, mech):
    sh = Sheet("UDP-E-005", "Typical tangent pole arrangement (27.6 kV, crossarm construction)", "A3", 75.0, "1:75", "mm",
               origin=(-4500.0, -4500.0), notes=_pole_notes(b),
               calc_refs=["outputs/tables/p2_pole_results.csv (tangent poles)", "src/udp/mechanics.py pole_results()"])
    k = _pole_elev(sh, b, 0.0, "ELEVATION - TANGENT POLE")
    pr = mech["poles"][mech["poles"].pole_id.isin(a["poles"][a["poles"].structure == "TANGENT"].pole_id)]
    worst = pr.loc[pr.utilization_unguyed.idxmax()]
    rows = [f"Screening result (worst tangent pole {worst.pole_id}, case: {worst.governing_case}):",
            f"Transverse load {worst.transverse_N / 1000:.2f} kN (wind on wires); longitudinal {worst.longitudinal_N / 1000:.2f} kN",
            f"Vertical wire load {worst.vertical_wires_N / 1000:.2f} kN; factored GL moment {worst.M_factored_kNm:.1f} kNm",
            f"vs assumed factored capacity {worst.M_capacity_factored_kNm:.1f} kNm -> utilization {worst.utilization_unguyed:.2f} (unguyed)",
            "Status: SCREENED - within ASSUMED capacity; not a structural adequacy statement."]
    for i, t in enumerate(rows):
        sh.text(t, (4200, 12000 - i * 260), 2.0, "G-ANNO")
    # plan of crossarm
    yA, x0 = 9500.0, 8500.0
    sh.text("PLAN - CROSSARM", (x0, yA + 900), 2.5, "G-ANNO", "BOTTOM_CENTER")
    sh.rect(x0 - 1220, yA - 45, 2440, 90, "E-POLE", paper=False)
    sh.circle((x0, yA), 109, "E-POLE")
    for off in b["framing"]["phase_offsets_m"]:
        sh.circle((x0 + off * 1000, yA), 45, "E-EQPT")
    sh.line((x0 - 2500, yA + 300), (x0 + 2500, yA + 300), "E-PROP-OH")
    sh.text("LINE DIRECTION ->", (x0 + 2500, yA + 400), 2.0, "G-ANNO", "BOTTOM_RIGHT")
    sh.frame(_meta(b), REVS)
    return sh


def e006_angle(b, a, mech):
    sh = Sheet("UDP-E-006", "Typical small-angle pole and guying arrangement", "A3", 100.0, "1:100", "mm",
               origin=(-8000.0, -5000.0), notes=_pole_notes(b) + [
                   f"Guy: {b['guying']['strand']} (RBS {b['guying']['rbs_N'] / 1000:.1f} kN typical - verify), lead/height = {b['guying']['lead_to_height_ratio']}. Anchor type/capacity requires geotechnical input."],
               calc_refs=["outputs/tables/p2_pole_results.csv (T015, T024, B008)", "src/udp/mechanics.py"])
    k = _pole_elev(sh, b, 0.0, "ELEVATION - SMALL-ANGLE POLE WITH DOWN GUY", crossarms=2)
    lead = k["h_att"] * b["guying"]["lead_to_height_ratio"]
    sh.line((0, k["h_att"] - 150), (lead, 0), "E-GUY")
    sh.line((lead, 0), (lead + 600, -1500), "E-GUY")
    sh.circle((lead + 650, -1600), 150, "E-GUY")
    sh.text("GUY ANCHOR (type TBD)", (lead + 650, -1900), 2.0, "G-ANNO", "TOP_CENTER")
    sh.dim((0, -400), (lead, -400), distance_mm=-4)
    sh.text("LEAD", (lead / 2, -700), 2.0, "G-ANNO", "TOP_CENTER")
    pr = mech["poles"].set_index("pole_id")
    ps = a["poles"].set_index("pole_id")
    lines = []
    for pid in ps[ps.structure.str.startswith("SMALL")].index:
        r = pr.loc[pid]
        lines.append(f"{pid}: {ps.at[pid, 'deflection_deg']:.2f} deg; transverse {r.transverse_N / 1000:.1f} kN; unguyed util {r.utilization_unguyed:.2f}; "
                     f"{r.n_guys} guy(s), guy util {r.guy_utilization:.2f}")
    sh.text("SCREENING RESULTS (HEAVY PROXY CASE, FACTORED):", (-6500, 22500), 2.2, "G-ANNO")
    for i, t in enumerate(lines):
        sh.text(t, (-6500, 22100 - i * 340), 2.0, "G-ANNO")
    # plan sketch of angle (upper right, clear of the notes / title-block column)
    x0, y0 = 24000.0, 18500.0
    sh.text("PLAN - LINE ANGLE AND GUY DIRECTION", (x0, y0 + 3500), 2.5, "G-ANNO", "BOTTOM_CENTER")
    th = math.radians(20)  # exaggerated for clarity
    sh.line((x0 - 6000, y0), (x0, y0), "E-PROP-OH")
    sh.line((x0, y0), (x0 + 6000 * math.cos(th), y0 + 6000 * math.sin(th)), "E-PROP-OH")
    bis = math.pi + th / 2 - math.pi / 2 - math.pi / 2
    gx, gy = x0 - 3500 * math.sin(th / 2), y0 - 3500 * math.cos(th / 2)
    sh.line((x0, y0), (gx, gy), "E-GUY")
    sh.circle((gx, gy), 150, "E-GUY")
    sh.circle((x0, y0), 150, "E-POLE")
    sh.text("deflection angle (exaggerated)", (x0 + 600, y0 + 400), 1.8, "G-ANNO")
    sh.text("guy on bisector, opposite to resultant 2 H sin(theta/2)", (gx, gy - 400), 1.8, "G-ANNO", "TOP_CENTER")
    sh.frame(_meta(b), REVS)
    return sh


def e007_deadend(b, a, mech):
    sh = Sheet("UDP-E-007", "Typical dead-end pole arrangement with down guys", "A3", 100.0, "1:100", "mm",
               origin=(-16000.0, -5000.0), notes=_pole_notes(b) + [
                   "Dead-end loads: full horizontal conductor tension of 3 phases + neutral (heavy proxy case) acts longitudinally; guys resist the tension resultant.",
                   "Pole axial load from guy vertical components and buckling are NOT checked - further structural assessment required."],
               calc_refs=["outputs/tables/p2_pole_results.csv (T001, T039, B015)", "outputs/tables/p2_tension_sections.csv"])
    k = _pole_elev(sh, b, 0.0, "ELEVATION - DEAD-END POLE (double crossarm, strain insulators)", crossarms=2, strain=True)
    lead = k["h_att"] * b["guying"]["lead_to_height_ratio"]
    sh.line((0, k["h_att"] - 150), (-lead, 0), "E-GUY")
    sh.line((-lead, 0), (-lead - 600, -1500), "E-GUY")
    sh.circle((-lead - 650, -1600), 150, "E-GUY")
    sh.text("GUY ANCHOR(S)", (-lead - 900, -1600), 2.0, "G-ANNO", "MIDDLE_RIGHT")
    sh.line((0, k["h_att"] + 520), (5500, k["h_att"] + 420), "E-PROP-OH")
    sh.text("CONDUCTORS TERMINATED ->", (5500, k["h_att"] + 700), 2.0, "G-ANNO", "BOTTOM_RIGHT")
    pr = mech["poles"].set_index("pole_id")
    ps = a["poles"].set_index("pole_id")
    sec = mech["sections"]
    sh.text("SCREENING RESULTS (HEAVY PROXY CASE):", (-14500, 22500), 2.2, "G-ANNO")
    i = 0
    for pid in ps[ps.structure.str.startswith(("DEAD", "LARGE"))].index:
        r = pr.loc[pid]
        sh.text(f"{pid}: longitudinal {r.longitudinal_N / 1000:.1f} kN; unguyed util {r.utilization_unguyed:.1f} (n/a - guyed by design); "
                f"{r.n_guys} guys, guy util {r.guy_utilization:.2f}; guy-induced axial {r.guy_axial_compression_kN:.0f} kN", (-14500, 22100 - i * 340), 2.0, "G-ANNO")
        i += 1
    for j, rr in enumerate(sec.itertuples()):
        sh.text(f"{rr.section_id} {rr.role} {rr.conductor}: RS {rr.ruling_span_m:.1f} m, H(15 C) {rr.H_everyday_N / 1000:.2f} kN, H(heavy) {rr.H_HEAVY_N / 1000:.2f} kN",
                (-14500, 22100 - (i + 0.6 + j) * 340), 2.0, "G-ANNO")
    sh.frame(_meta(b), REVS)
    return sh


# ======================================================================= E-008 plan & profile
def e008_profile(b, a, mech, line_key, number, sheet_no, terrain="baseline", mech_t=None):
    L = b[line_key]
    spans = (mech_t or mech)["spans"]
    sp = spans[spans.line_id == L["id"]].reset_index(drop=True)
    ps = a["poles"].set_index("pole_id")
    sec = mech["sections"].set_index(["section_id", "role"])
    total = sp.length_m.sum()
    sheet = "A0" if total > 900 else "A1"
    title = f"Overhead line plan and profile - {L['id']}" + (" - SYNTHETIC TERRAIN SENSITIVITY (illustrative)" if terrain != "baseline" else "")
    notes = ["HORIZONTAL 1:2000, VERTICAL 1:100 (profile vertical exaggeration 20x; vertical distances in the profile are drawn x20 in model space - read elevations from the grid).",
             "Conductor profiles: inclined catenary per span using the tension-section horizontal tension (ruling-span method) from udp.mechanics - not a generic sag.",
             "Cases: 75 C max operating (red), -40 C cold (blue dashed), heavy ice + wind NESC PROXY (green dash-dot); neutral at 75 C (grey).",
             f"Clearance envelope = ground + {b['overhead']['min_ground_clearance_m']} m PLACEHOLDER screening value (ASM-M07/M08) - not a CSA C22.3 No. 1 value.",
             "Plan strip is STRAIGHTENED along line chainage; true geometry on UDP-E-004."]
    if terrain == "baseline":
        notes.insert(0, "TERRAIN: ASSUMED FLAT (elevation 0.0 m site datum) - NO SURVEY DATA. Profile is not a surveyed ground line.")
    else:
        notes.insert(0, "TERRAIN: SYNTHETIC ILLUSTRATIVE PROFILE (ASM-G04) incl. 3 m embankment at Ch 1200 - SENSITIVITY CASE ONLY, NOT SURVEY DATA, NOT THE BASELINE DESIGN.")
    sh = Sheet(number, title, sheet, 2.0, "H 1:2000 / V 1:100", "m", sheet_no=sheet_no, notes=notes,
               calc_refs=["outputs/tables/p2_span_results.csv" if terrain == "baseline" else "outputs/tables/p2_span_results_synthetic_terrain.csv",
                          "outputs/tables/p2_tension_sections.csv"])
    s = sh.scale
    X0 = 70.0       # paper x of chainage 0
    Wp_, Hp_ = SHEETS[sheet]
    compact = sheet == "A1"            # short branch: tables/legend go to the RIGHT of the profile
    Yp = 150.0 if compact else 255.0   # paper y of profile datum
    e0 = -6.0       # elevation at datum line
    VX = 20.0       # vertical exaggeration (model units per metre of elevation)
    line_id = L["id"]

    def PX(ch):
        return sh.P(X0 + ch / s, 0)[0]

    def PY(e):
        return sh.P(0, Yp)[1] + (e - e0) * VX

    e_top = 18.0
    # grid
    for e in range(int(e0), int(e_top) + 1, 1):
        sh.line((PX(0), PY(e)), (PX(total), PY(e)), "G-GRID")
        if e % 2 == 0:
            sh.text(f"{e:+d}", (PX(0) - 2 * s, PY(e)), 2.0, "G-GRID", "MIDDLE_RIGHT")
    for ch in range(0, int(total) + 1, 50):
        sh.line((PX(ch), PY(e0)), (PX(ch), PY(e_top)), "G-GRID")
        if ch % 100 == 0:
            sh.text(f"{ch // 1000}+{ch % 1000:03d}", (PX(ch), PY(e0) - 2 * s), 1.8, "G-GRID", "TOP_CENTER")
    sh.text("ELEV. (m, site datum)", (PX(0) - 12 * s, PY(e_top)), 2.0, "G-ANNO")
    sh.text("CHAINAGE (m)", (PX(total / 2), PY(e0) - 6 * s), 2.2, "G-ANNO", "TOP_CENTER")
    # ground
    ch_all = np.linspace(0, total, 400)
    gnd = [ground_elevation(b, line_id, c, terrain) for c in ch_all]
    sh.pline([(PX(c), PY(g)) for c, g in zip(ch_all, gnd)], "C-TOPO", const_width=0.35 * s)
    req = b["overhead"]["min_ground_clearance_m"]
    sh.pline([(PX(c), PY(g + req)) for c, g in zip(ch_all, gnd)], "M-CLR")
    sh.text(f"CLEARANCE ENVELOPE ground + {req} m (PLACEHOLDER)", (PX(5), PY(gnd[0] + req) + 1.2 * s), 1.8, "G-ANNO", color=1)
    # poles and conductor curves
    poles_seq = [sp.start_pole.iloc[0]] + sp.end_pole.tolist()
    chs = [0.0] + list(np.cumsum(sp.length_m))
    h_att = ps.primary_attach_h_m.iloc[0]
    h_neu = ps.neutral_attach_h_m.iloc[0]
    hag = ps.height_ag_m.iloc[0]
    for pid, ch in zip(poles_seq, chs):
        g = ground_elevation(b, line_id, ch, terrain)
        sh.line((PX(ch), PY(g)), (PX(ch), PY(g + hag)), "E-POLE", const_width=0.4 * s)
        sh.text(pid, (PX(ch), PY(g + hag) + 1.5 * s), 1.8, "G-ANNO", "BOTTOM_LEFT", rot=90)
    for r in sp.itertuples():
        c0 = r.ch_start_m if hasattr(r, "ch_start_m") else chs[r.Index]
        c0 = chs[r.Index]
        g1 = ground_elevation(b, line_id, c0, terrain)
        g2 = ground_elevation(b, line_id, c0 + r.length_m, terrain)
        for case, layer, role, h in (("HOT", "M-SAG-HOT", "phase", h_att), ("COLD", "M-SAG-COLD", "phase", h_att),
                                     ("HEAVY", "M-SAG-HEAVY", "phase", h_att), ("HOT", "M-SAG-NEUT", "neutral", h_neu)):
            d = sec.loc[(r.section_id, role)]
            x, y, _, _ = inclined_catenary(d[f"H_{case}_N"], d[f"w_{case}_N_per_m"], r.length_m, g1 + h, g2 + h, 25)
            sh.pline([(PX(c0 + xi), PY(yi)) for xi, yi in zip(x, y)], layer)
    # data band
    rows = ["POLE", "STRUCTURE", "SPAN (m)", "GROUND EL. (m)", "ATTACH EL. (m)", "MIN CLR PH/N (m)"]
    yb0 = Yp - 22
    for i, lab in enumerate(rows):
        yy = yb0 - 6 * i
        sh.line(sh.P(X0 - 55, yy), sh.P(X0 + total / s, yy), "G-TABL")
        sh.text(lab, sh.P(X0 - 54, yy - 4.3), 2.2, "G-TABL")
    sh.line(sh.P(X0 - 55, yb0 - 36), sh.P(X0 + total / s, yb0 - 36), "G-TABL")
    for pid, ch in zip(poles_seq, chs):
        g = ground_elevation(b, line_id, ch, terrain)
        st = ps.at[pid, "structure"].replace("SMALL ANGLE", "SA").replace("DEAD-END", "DE").replace(" + BRANCH TAP", "+TAP").replace("TANGENT", "T")
        for i, v in enumerate([pid, st, None, f"{g:.1f}", f"{g + h_att:.1f}", None]):
            if v is not None:
                sh.text(v, (PX(ch), sh.P(0, yb0 - 6 * i - 4.3)[1]), 2.0, "G-TABL", "BOTTOM_CENTER")
    for r in sp.itertuples():
        cm = chs[r.Index] + r.length_m / 2
        sh.text(f"{r.length_m:.1f}", (PX(cm), sh.P(0, yb0 - 12 - 4.3)[1]), 2.0, "G-TABL", "BOTTOM_CENTER")
        sh.text(f"{r.min_clear_phase_m:.1f}/{r.min_clear_neutral_m:.1f}", (PX(cm), sh.P(0, yb0 - 30 - 4.3)[1]), 1.8, "G-TABL", "BOTTOM_CENTER")
    # plan strip (straightened)
    Ypl = Yp + (e_top - e0) * VX / s + 45
    yc = sh.P(0, Ypl)[1]
    sh.text("PLAN (straightened along chainage)", sh.P(X0 - 55, Ypl + 14), 2.2, "G-ANNO")
    sh.line((PX(0), yc), (PX(total), yc), "E-PROP-OH", const_width=0.5 * s)
    rd = b.get("road_corridor", {"pole_line_offset_from_cl_m": 11.0, "allowance_width_m": 26.0})
    off = rd["pole_line_offset_from_cl_m"] * 5
    for dy, lay in ((-off, "C-ROAD"), (-off + rd["allowance_width_m"] / 2 * 5, "C-ROAD"), (-off - rd["allowance_width_m"] / 2 * 5, "C-ROAD")):
        sh.line((PX(0), yc + dy), (PX(total), yc + dy), lay)
    sh.text("road CL / allowance (lateral offsets x5, schematic)", (PX(total) - 1 * s, yc - off - 2.5 * s), 1.6, "G-ANNO", "TOP_RIGHT")
    pr = mech["poles"].set_index("pole_id")
    for pid, ch in zip(poles_seq, chs):
        st = ps.at[pid, "structure"]
        if st.startswith("TANGENT"):
            sh.circle((PX(ch), yc), 0.9 * s, "E-POLE")
        else:
            sh.rect(PX(ch) - 1.1 * s, yc - 1.1 * s, 2.2 * s, 2.2 * s, "E-POLE", paper=False)
            ang = ps.at[pid, "deflection_deg"]
            sh.text(f"{st}" + (f" {ang:.1f} deg" if ang == ang and ang is not None else ""), (PX(ch), yc + 6 * s), 1.6,
                    "G-ANNO", "BOTTOM_LEFT", rot=45, color=1)
        if pid in pr.index and bool(pr.at[pid, "guy_required"]):
            sh.line((PX(ch), yc), (PX(ch), yc - 5 * s), "E-GUY")
            sh.text(f"{int(pr.at[pid, 'n_guys'])}G", (PX(ch), yc - 6 * s), 1.6, "G-ANNO", "TOP_CENTER", color=30)
    # tension-section data table (top-left)
    secs = mech["sections"][mech["sections"].line_id == L["id"]]
    spl = spans[spans.line_id == L["id"]]
    hdr = ("SECTION", "ROLE", "CONDUCTOR", "SPANS", "RULING SPAN m", "H 15C kN", "H -40C kN", "H 75C kN", "H HEAVY kN",
           "%RBS HEAVY", "%RBS COLD", "GOVERNING STRINGING LIMIT")
    ws = (22, 16, 22, 14, 24, 18, 18, 18, 20, 20, 20, 70)
    if compact:
        tx_, ty = X0 + total / s + 45, Hp_ - 40
    else:
        tx_, ty = X0, Ypl + 70
    sh.text("TENSION SECTION DATA (ruling-span method; from udp.mechanics, outputs/tables/p2_tension_sections.csv)", sh.P(tx_, ty + 8), 2.6, "G-TABL")
    rows = [hdr] + [(r.section_id, r.role, r.conductor, r.n_spans, f"{r.ruling_span_m:.2f}", f"{r.H_EVERYDAY_N / 1000:.2f}",
                     f"{r.H_COLD_N / 1000:.2f}", f"{r.H_HOT_N / 1000:.2f}", f"{r.H_HEAVY_N / 1000:.2f}",
                     f"{r.pctRBS_RS_HEAVY:.1f}", f"{r.pctRBS_RS_COLD:.1f}", r.governing_limit) for r in secs.itertuples()]
    for i, row in enumerate(rows):
        xx = tx_
        for w, v in zip(ws, row):
            sh.rect(xx, ty - 6 * i, w, 6, "G-TABL")
            sh.text(str(v), sh.P(xx + 1, ty - 6 * i + 1.7), 2.2 if len(str(v)) * 1.5 < w else 1.9, "G-TABL")
            xx += w
    yy = ty - 6 * len(rows) - 8
    for k, ln in enumerate((f"SPAN SUMMARY: {len(spl)} spans, {spl.length_m.min():.1f}-{spl.length_m.max():.1f} m; max 75 C sag {spl.sag_HOT_m.max():.2f} m;",
                            f"min phase clearance {spl.min_clear_phase_m.min():.2f} m, min neutral clearance {spl.min_clear_neutral_m.min():.2f} m "
                            f"vs {b['overhead']['min_ground_clearance_m']} m PLACEHOLDER -> min margin {spl.clear_margin_m.min():.2f} m")):
        sh.text(ln, sh.P(tx_, yy - 4.5 * k), 2.4, "G-TABL")
    sh.legend([("M-SAG-HOT", "line", "Phase conductor 75 C"), ("M-SAG-COLD", "line", "Phase conductor -40 C"),
               ("M-SAG-HEAVY", "line", "Phase, heavy ice+wind (proxy)"), ("M-SAG-NEUT", "line", "Neutral 75 C"),
               ("M-CLR", "line", "Clearance envelope (placeholder)"), ("C-TOPO", "line", "Ground (assumed / synthetic)")],
              *((tx_, yy - 20) if compact else (Wp_ - 250, Hp_ - 30)))
    sh.frame(_meta(b), REVS)
    return sh


# ======================================================================= E-009..E-013
def e009_ug_typical(b, a):
    sh = Sheet("UDP-E-009", "Typical underground distribution loop and padmount transformer arrangement", "A3", 1.0, "NTS", "mm",
               notes=["Open-loop residential UG: both loop ends fed from the riser (or PMS), normally-open point (NOP) at mid-loop; either half can be back-fed for cable faults.",
                      f"Cable: {b['ug_cable']['id']}; R {b['ug_cable']['r_ohm_per_km']} ohm/km, X {b['ug_cable']['x_ohm_per_km']} ohm/km, {b['ug_cable']['ampacity_A']} A (TYPICAL - verify with manufacturer).",
                      f"Padmounts: {b['residential']['padmount_kVA']} kVA 1-ph, 15.9 kV (L-N of 27.6 kV) / {b['residential']['padmount_secondary']}; 6 homes each at 60% EV penetration (diversified demand model ASM-L01/L02).",
                      "Fuse sizes, elbow/bushing ratings, grounding and secondary design are NOT determined. Conceptual arrangement only - not a utility standard."],
               calc_refs=["outputs/schedules/transformer_schedule.csv", "outputs/schedules/ug_cable_schedule.csv"])
    xr, yt = 60.0, 250.0
    sh.line((xr, yt), (xr, yt - 40), "E-POLE", const_width=1.2)
    sh.text("RISER POLE (e.g. J1 / J3 / J5)", (xr, yt + 3), 2.4, "G-ANNO", "BOTTOM_CENTER")
    sh.line((xr - 20, yt - 5), (xr + 20, yt - 5), "E-PROP-OH")
    sh.text("27.6 kV OH primary", (xr + 22, yt - 5), 2.0, "G-ANNO", "MIDDLE_LEFT")
    yb = sym_fuse_v(sh, xr, yt - 5, "FCO + arrester + terminations", 14)
    sh.line((xr, yb), (xr, 150), "E-PROP-UG")
    sh.text("cable guard / riser", (xr + 3, 175), 2.0, "G-ANNO")
    XR = 215.0   # loop right end kept left of the notes / title-block column (Phase 3)
    loop = [(xr, 150), (XR, 150), (XR, 60), (xr, 60), (xr, 150)]
    sh.pline(loop[:2] + [loop[2]], "E-PROP-UG")
    sh.pline([loop[2], loop[3], (xr, 150)], "E-PROP-UG")
    n = 6
    for k in range(n):
        x = xr + 40 + k * 45 if k < 3 else XR - 40 - (k - 3) * 45
        y = 150 if k < 3 else 60
        sh.rect(x - 7, y - 5, 14, 10, "E-XFMR", paper=False)
        sh.text(f"TX-Nn-{k + 1:02d}", (x, y + 7), 2.0, "G-ANNO", "BOTTOM_CENTER")
        for j in range(3):
            hx = x - 10 + j * 10
            hy = y - 22 if k < 3 else y + 22
            sh.line((x, y - 5 if k < 3 else y + 5), (hx, hy + (3 if k < 3 else -3)), "E-EQPT")
            sh.rect(hx - 3, hy - 3, 6, 6, "C-BNDY", paper=False)
    sh.text("NOP", (XR + 4, 105), 2.6, "G-ANNO", "MIDDLE_LEFT", color=1)
    sh.circle((XR, 105), 2.5, "E-SWGR")
    sh.text("120/240 V services to homes (schematic; 6 homes per 50 kVA)", (40, 22), 2.2, "G-ANNO")
    # padmount connection detail
    x0, y0 = 230.0, 255.0
    sh.text("1-PH PADMOUNT CONNECTION (loop-feed)", (x0, y0 + 5), 2.6, "G-ANNO")
    sh.circle((x0 + 30, y0 - 20), 8, "E-XFMR")
    sh.circle((x0 + 30, y0 - 32), 8, "E-XFMR")
    sh.line((x0, y0 - 12), (x0 + 60, y0 - 12), "E-PROP-UG")
    sh.text("H1A  loop in / H1B  loop out (load-break elbows)", (x0, y0 - 9), 1.9, "G-ANNO")
    sh.text("15.9 kV L-N (27.6Y/15.9 kV, multigrounded neutral)", (x0 + 42, y0 - 20), 1.9, "G-ANNO")
    sh.text("X1 - X2 - X3: 120/240 V", (x0 + 42, y0 - 32), 1.9, "G-ANNO")
    sh.frame(_meta(b), REVS)
    return sh


def _sld_feed(sh, x, ytop, b):
    sh.line((x - 30, ytop), (x + 30, ytop), "E-PROP-OH")
    sh.text("27.6 kV OH TRUNK at J4 (pole T039)", (x + 32, ytop), 2.2, "G-ANNO", "MIDDLE_LEFT")
    yb = sym_fuse_v(sh, x, ytop, "FCO-J4", 14)
    sh.line((x, yb), (x, yb - 8), "E-PROP-UG")
    return sym_box(sh, x, yb - 8, 40, 9, "PMS-J4 (28 kV padmounted switchgear)", "E-SWGR")


def e010_der(b, a, nets):
    d = b["der"]
    sh = Sheet("UDP-E-010", "Solar PV and BESS electrical interconnection single-line diagram", "A3", 1.0, "NTS", "mm",
               notes=["PV-1 and BESS-1 connect through PMS-J4 and a pad-mounted interconnection recloser (REC-DER). Ratings conceptual; protection settings, anti-islanding and connection-impact assessment NOT performed.",
                      f"Transformer ratings assumed (ASM-N06): TX-PV {d['PV']['xfmr_kVA']} kVA, TX-BESS {d['BESS']['xfmr_kVA']} kVA, 27.6 kV / 600 V.",
                      "Sign convention: PV generation and BESS discharge positive; BESS charging negative (udp.network).",
                      "Scenario results: S4 (30% load + 2 MW PV) gives net export from Cedar Ridge into F-12 (P_dev_import < 0); see p2_development_balance.csv."],
               calc_refs=["outputs/tables/p2_development_balance.csv", "outputs/tables/p2_bess_cases.csv"])
    yb = _sld_feed(sh, 115, 250, b)
    sh.line((115, yb), (115, yb - 8), "E-PROP-UG")
    yb = sym_box(sh, 115, yb - 8, 30, 9, "REC-DER", "E-SWGR", ["recloser, settings TBD"])
    sh.line((115, yb - 8), (115, yb - 14), "E-PROP-UG")
    sh.line((55, yb - 14), (175, yb - 14), "E-BUS")
    for x, key in ((55, "PV"), (175, "BESS")):
        sh.line((x, yb - 14), (x, yb - 22), "E-PROP-UG")
        y2 = sym_xfmr_v(sh, x, yb - 22, [f"TX-{key}", f"{d[key]['xfmr_kVA']} kVA", "27.6 kV / 600 V"])
        sh.line((x, y2), (x, y2 - 6), "E-DER")
        if key == "PV":
            sym_pv(sh, x, y2 - 6, [f"PV-1  {d['PV']['ac_MW']} MWac inverters", "unity power factor (assumed)"])
        else:
            sym_bess(sh, x, y2 - 6, [f"BESS-1 PCS {d['BESS']['p_MW']} MW", f"{d['BESS']['e_MWh']} MWh, SOC {d['BESS']['soc_min']:.0%}-{d['BESS']['soc_max']:.0%}",
                                     f"round-trip efficiency {d['BESS']['eta_rt']:.0%}"])
    devs = pd.read_csv(CFG.OUT_ROOT / "outputs/tables/p2_development_balance.csv").set_index("scenario_id")
    rows = [("Scenario", "P_dev_import MW", "PV MW", "BESS dis. MW", "V SP pu")]
    for sid in ("S4", "S5", "S3"):
        r = devs.loc[sid]
        rows.append((sid, f"{r.P_dev_import_MW:+.2f}", f"{r.pv_generation_MW:.1f}", f"{r.bess_discharge_MW:+.1f}", f"{r.V_SP_pu:.3f}"))
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            sh.rect(20 + j * 30, 60 - 6 * i, 30, 6, "G-TABL", paper=False)
            sh.text(v, (21 + j * 30, 61.5 - 6 * i), 1.8, "G-TABL")
    sh.text("RESULTS (pandapower):", (20, 68), 2.2, "G-ANNO")
    sh.frame(_meta(b), REVS)
    return sh


def e011_ev(b, a):
    ev = b["commercial"]["EV_HUB"]
    sh = Sheet("UDP-E-011", "EV charging station electrical single-line diagram (EV-HUB-1)", "A3", 1.0, "NTS", "mm",
               notes=[f"Phase 1: {ev['chargers_phase1']} x {ev['kW_each']} kW DC fast chargers on a {ev['xfmr_kVA_phase1']} kVA transformer; build-out: {ev['chargers_buildout']} chargers, transformer upgraded to {ev['xfmr_kVA_buildout']} kVA (dashed = future).",
                      f"Design demand = chargers x kW x coincidence {ev['coincidence']} (ASM-L04); power factor {ev['pf']} assumed.",
                      "Charger, switchboard and feeder ratings are conceptual. Customer-side installation is governed by the Ontario Electrical Safety Code; requirements NOT verified here.",
                      "Load management (EVEMS) could reduce demand; not modelled."],
               calc_refs=["outputs/tables/p2_transformer_results.csv", "outputs/schedules/transformer_schedule.csv"])
    yb = _sld_feed(sh, 115, 250, b)
    sh.line((115, yb), (115, yb - 8), "E-PROP-UG")
    y2 = sym_xfmr_v(sh, 115, yb - 8, ["TX-EVHUB", f"{ev['xfmr_kVA_phase1']} kVA (ph 1) -> {ev['xfmr_kVA_buildout']} kVA (build-out)", "27.6 kV / 347-600 V"])
    sh.line((115, y2), (115, y2 - 6), "E-EV")
    sh.line((25, y2 - 6), (205, y2 - 6), "E-BUS")
    sh.text("600 V SWITCHBOARD (conceptual)", (25, y2 - 3), 2.0, "G-ANNO", "BOTTOM_LEFT")
    for k in range(ev["chargers_buildout"]):
        x = 35 + k * 24
        fut = k >= ev["chargers_phase1"]
        sh.line((x, y2 - 6), (x, y2 - 14), "E-EV", **({"linetype": "DASHED"} if fut else {}))
        sh.rect(x - 2, y2 - 18, 4, 4, "E-SWGR", paper=False)
        sym_ev(sh, x, y2 - 20, [f"DCFC-{k + 1:02d}", f"{ev['kW_each']} kW" + (" (future)" if fut else "")], dashed=fut)
    p1 = ev["chargers_phase1"] * ev["kW_each"] * ev["coincidence"]
    pb = ev["chargers_buildout"] * ev["kW_each"] * ev["coincidence"]
    sh.text(f"Design demand: phase 1 {p1:.0f} kW ({p1 / ev['pf'] / ev['xfmr_kVA_phase1'] * 100:.0f}% of {ev['xfmr_kVA_phase1']} kVA); "
            f"build-out {pb:.0f} kW ({pb / ev['pf'] / ev['xfmr_kVA_buildout'] * 100:.0f}% of {ev['xfmr_kVA_buildout']} kVA)", (20, 40), 2.2, "G-ANNO")
    sh.frame(_meta(b), REVS)
    return sh


def e012_alt(b, a, nets, feeders):
    sh = Sheet("UDP-E-012", "Proposed dedicated feeder F-14 alternative (ALT-C) - schematic and results", "A3", 1.0, "NTS", "mm",
               notes=["ALT-C: new breaker CB-F14 at the TS and a new 8.0 km 477 ACSR feeder to SP (route not determined); SW-SP opened as a normally-open tie to F-12.",
                      "Results are pandapower values for build-out peak (year 10). Each feeder is reported separately; source power = sum of feeder heads.",
                      "Planning limits are ASSUMED (ASM-S05). Costs are a Phase 3 activity."],
               calc_refs=["outputs/tables/p2_feeders.csv", "outputs/tables/p2_development_balance.csv"])
    y12, y14, xTS, xSP = 220.0, 170.0, 40.0, 260.0
    sh.line((xTS, 150), (xTS, 240), "E-BUS")
    sh.text("TS 27.6 kV (hypothetical)", (xTS, 244), 2.4, "G-ANNO", "BOTTOM_CENTER")
    sym_breaker(sh, xTS + 15, y12, "CB-F12")
    sh.line((xTS, y12), (xTS + 12, y12), "E-EXST-OH")
    sh.line((xTS + 18, y12), (xSP - 30, y12), "E-EXST-OH")
    sh.text("F-12 existing, 8.0 km 477 ACSR, keeps existing load", ((xTS + xSP) / 2, y12 + 3), 2.0, "G-ANNO", "BOTTOM_CENTER")
    node_dot(sh, xSP - 30, y12, "F12-8")
    sym_switch(sh, xSP - 30, y12, xSP, "SW-SP", normally_open=True)
    sym_breaker(sh, xTS + 15, y14, "CB-F14 (new)", "E-ALT")
    sh.line((xTS, y14), (xTS + 12, y14), "E-ALT")
    sh.line((xTS + 18, y14), (xSP, y14), "E-ALT")
    sh.line((xSP, y14), (xSP, y12 + 8), "E-ALT")
    sh.text("NEW F-14, 8.0 km 477 ACSR (route TBD)", ((xTS + xSP) / 2, y14 + 3), 2.0, "G-ANNO", "BOTTOM_CENTER", color=6)
    sh.line((xSP, y12 - 8), (xSP, y12 + 8), "E-BUS")
    sh.line((xSP, y12), (xSP + 40, y12), "E-PROP-OH")
    sh.text("SP -> Cedar Ridge build-out (UDP-E-001)", (xSP + 3, y12 + 10), 2.0, "G-ANNO")
    fr = feeders[feeders.scenario_id == "ALT-C"].set_index("feeder")
    cols = [("Quantity", None), ("F-12", "F-12"), ("F-14", "F-14")]
    rows = [("Current at TS [A]", "I_head_A", "{:.1f}"), ("P [MW] (+ TS->feeder)", "P_head_MW", "{:.2f}"),
            ("Q [Mvar]", "Q_head_Mvar", "{:.2f}"), ("S [MVA]", "S_head_MVA", "{:.2f}"),
            ("Planning limit [A] (ASSUMED)", "planning_limit_A", "{:.1f}"), ("Loading [% of limit]", "loading_pct_of_planning_limit", "{:.1f}"),
            ("Remaining capacity [A]", "remaining_capacity_A", "{:.1f}"), ("Remaining capacity [MVA]", "remaining_capacity_MVA", "{:.2f}"),
            ("Min. bus voltage [pu]", "V_min_pu", "{:.3f}"), ("Losses [kW]", "losses_kW", "{:.0f}")]
    x0, y0 = 40.0, 130.0
    widths = (80, 30, 30)
    for i, row in enumerate([("Quantity (ALT-C, build-out peak)", "F-12", "F-14")] + [(r[0], r[2].format(fr.at["F-12", r[1]]), r[2].format(fr.at["F-14", r[1]])) for r in rows]):
        xx = x0
        for w, v in zip(widths, row):
            sh.rect(xx, y0 - 6 * i, w, 6, "G-TABL", paper=False)
            sh.text(v, (xx + 1, y0 - 6 * i + 1.6), 2.0, "G-TABL")
            xx += w
    f12a = feeders[(feeders.scenario_id == "ALT-A") & (feeders.feeder == "F-12")].iloc[0]
    sh.text(f"For comparison ALT-A (extend F-12): F-12 head {f12a.I_head_A:.1f} A = {f12a.loading_pct_of_planning_limit:.1f}% of the assumed limit.",
            (x0, y0 - 6 * 12), 2.2, "G-ANNO")
    sh.frame(_meta(b), REVS)
    return sh


def e013_xsec(b, a):
    rc = b.get("road_corridor", {})
    sh = Sheet("UDP-E-013", "Typical road corridor and utility infrastructure cross-section (Concession Rd)", "A3", 150.0, "1:150", "mm",
               origin=(-17000.0, -10500.0),
               notes=[f"Road allowance {rc.get('allowance_width_m', 26)} m, pavement {rc.get('pavement_width_m', 10)} m, pole line {rc.get('pole_line_offset_from_cl_m', 11)} m from CL, UG duct {abs(rc.get('ug_duct_offset_from_cl_m', -9))} m from CL - ILLUSTRATIVE (ASM-G03), not a municipal standard.",
                      f"Clearance line = {b['overhead']['min_ground_clearance_m']} m PLACEHOLDER screening value; lowest conductor at max sag from p2_span_results.csv.",
                      "Joint-use (communications) attachments, streetlighting and other utilities are not shown/assessed. Utility locates and municipal consent required."],
               calc_refs=["outputs/tables/p2_span_results.csv"])
    W = rc.get("allowance_width_m", 26) * 1000
    pv = rc.get("pavement_width_m", 10) * 1000
    off = rc.get("pole_line_offset_from_cl_m", 11) * 1000
    ug = rc.get("ug_duct_offset_from_cl_m", -9) * 1000
    sh.line((-W / 2 - 1500, 0), (W / 2 + 3000, 0), "C-TOPO")
    sh.line((-pv / 2, 0), (-pv / 2, 150), "C-ROAD")
    sh.line((pv / 2, 0), (pv / 2, 150), "C-ROAD")
    sh.line((-pv / 2, 150), (pv / 2, 150), "C-ROAD")
    sh.text("PAVEMENT", (0, 300), 2.2, "G-ANNO", "BOTTOM_CENTER")
    for x in (-W / 2, W / 2):
        sh.line((x, -500), (x, 4000), "C-BNDY")
        sh.text("PROPERTY LINE", (x, 4100), 2.0, "G-ANNO", "BOTTOM_CENTER", rot=0)
    sh.line((0, -300), (0, 3000), "C-ROAD")
    sh.text("CL", (0, 3100), 2.2, "G-ANNO", "BOTTOM_CENTER")
    k = _pole_elev(sh, b, off, "", info=False)
    sh.notes.append(f"Pole: height above grade {k['hag'] / 1000:.2f} m, setting depth {k['sd'] / 1000:.2f} m ({b['pole']['setting_depth_rule']}).")
    sp = pd.read_csv(CFG.OUT_ROOT / "outputs/tables/p2_span_results.csv")
    low_n = k["h_neu"] - 1000 * sp[sp.line_id.str.startswith("OH-T")].sag_HOT_m.max()
    sh.line((off - 3000, low_n), (off + 3000, low_n), "M-SAG-NEUT")
    sh.text(f"lowest conductor (neutral) at 75 C max sag: {low_n / 1000:.2f} m", (off - 3000, low_n + 150), 1.9, "G-ANNO", "BOTTOM_RIGHT")
    req = b["overhead"]["min_ground_clearance_m"] * 1000
    sh.line((-W / 2, req), (W / 2 + 2000, req), "M-CLR")
    sh.text(f"{req / 1000:.1f} m PLACEHOLDER clearance", (-W / 2 + 200, req + 150), 1.9, "G-ANNO", color=1)
    sh.rect(ug - 400, -1400, 800, 500, "E-PROP-UG", paper=False)
    sh.text("27.6 kV UG duct (where required)", (ug, -1600), 1.9, "G-ANNO", "TOP_CENTER")
    sh.dim((-W / 2, -2500), (W / 2, -2500), distance_mm=-3)
    sh.dim((0, -2000), (off, -2000), distance_mm=-3)
    sh.dim((ug, -2000), (0, -2000), distance_mm=-3)
    sh.dim((-pv / 2, 600), (pv / 2, 600), distance_mm=3)
    sh.frame(_meta(b), REVS)
    return sh


# ======================================================================= E-014 schedule
def e014_schedule(b, a, mech, sch):
    sh = Sheet("UDP-E-014", "Distribution equipment and utility pole schedule", "A1", 1.0, "NTS", "mm",
               notes=["Generated from outputs/schedules/*.csv (same data as GIS attributes). Loads: heavy ice + wind NESC PROXY case, factored per NESC Grade B style PROXY factors.",
                      "Utilization = factored ground-line moment / (0.65 x assumed capacity), unguyed. Screening only - not a structural adequacy statement.",
                      "Status 'PRELIMINARY GUYING' poles additionally require anchor, soil and buckling assessment."],
               calc_refs=["outputs/schedules/pole_schedule.csv", "outputs/schedules/transformer_schedule.csv", "outputs/schedules/equipment_schedule.csv"])
    ps = sch["pole_schedule"]
    cols = [("POLE", "pole_id", 14, "{}"), ("X m", "x", 16, "{:.1f}"), ("Y m", "y", 14, "{:.1f}"), ("CH m", "chainage_m", 15, "{:.1f}"),
            ("STRUCTURE", "structure", 38, "{}"), ("DEFL deg", "deflection_deg", 14, "{:.1f}"), ("BACK m", "span_back_m", 14, "{:.1f}"),
            ("AHEAD m", "span_ahead_m", 14, "{:.1f}"), ("WIND m", "wind_span_m", 14, "{:.1f}"), ("TRANS kN", "transverse_N", 15, "{:.2f}"),
            ("LONG kN", "longitudinal_N", 15, "{:.2f}"), ("UTIL", "utilization_unguyed", 12, "{:.2f}"), ("GUYS", "n_guys", 10, "{}"),
            ("SCREENING STATUS", "structural_status", 95, "{}")]
    x0, y0, rh = 20.0, 560.0, 4.6
    sh.text("POLE SCHEDULE", (x0, y0 + 4), 3.0, "G-TABL")
    xx = x0
    for h, _, w, _ in cols:
        sh.rect(xx, y0 - rh, w, rh, "G-TABL", paper=False)
        sh.text(h, (xx + 0.8, y0 - rh + 1.3), 1.7, "G-TABL")
        xx += w
    for i, r in enumerate(ps.itertuples()):
        yy = y0 - rh * (i + 2)
        xx = x0
        for h, f, w, fm in cols:
            v = getattr(r, f)
            if f in ("transverse_N", "longitudinal_N"):
                v = v / 1000
            txt = "-" if v is None or (isinstance(v, float) and v != v) else fm.format(v)
            if f == "structural_status":
                txt = txt.replace("FURTHER STRUCTURAL ASSESSMENT REQUIRED", "FURTHER ASSESSMENT REQ'D")
            sh.rect(xx, yy, w, rh, "G-TABL", paper=False)
            sh.text(txt, (xx + 0.8, yy + 1.3), 1.6, "G-TABL")
            xx += w
    # transformer summary
    tx = sch["transformer_schedule"]
    x1, y1 = 360.0, 300.0
    sh.text("TRANSFORMER SUMMARY", (x1, 12 + y1 + 4), 3.0, "G-TABL")
    grp = tx.groupby(["category", "kVA"]).agg(n=("tx_id", "count"), first=("tx_id", "first"), last=("tx_id", "last"),
                                              ld=("loading_pct_buildout", "max")).reset_index()
    hdr = ("CATEGORY", "kVA", "QTY", "IDS", "MAX LOADING % (build-out)")
    ws = (60, 14, 10, 50, 40)
    for i, row in enumerate([hdr] + [(g.category, f"{g.kVA:g}", g.n, f"{g.first}..{g.last}" if g.n > 1 else g.first, f"{g.ld:.1f}") for g in grp.itertuples()]):
        xx = x1
        for w, v in zip(ws, row):
            sh.rect(xx, y1 + 6 - 5 * i, w, 5, "G-TABL", paper=False)
            sh.text(str(v), (xx + 0.8, y1 + 7.3 - 5 * i), 1.7, "G-TABL")
            xx += w
    eq = sch["equipment_schedule"]
    x2, y2 = 360.0, 230.0
    sh.text("EQUIPMENT SCHEDULE (conceptual)", (x2, y2 + 10), 3.0, "G-TABL")
    ws = (24, 115, 14, 22, 24)
    for i, row in enumerate([("ID", "TYPE", "AT", "STATUS", "DRAWING")] + [(e.equip_id, e.type[:70], e.location, e.status, e.drawing) for e in eq.itertuples()]):
        xx = x2
        for w, v in zip(ws, row):
            sh.rect(xx, y2 - 5 * i, w, 5, "G-TABL", paper=False)
            sh.text(str(v), (xx + 0.8, y2 + 1.3 - 5 * i), 1.6, "G-TABL")
            xx += w
    sh.frame(_meta(b), REVS)
    return sh


# ======================================================================= driver
def build_all(b, a, mech, results, outdir=None, pdf=True):
    from .. import assets as A, mechanics as M
    from ..network import build, scenarios_from_basis
    import pandapower as pp
    outdir = outdir or OUT
    dxf_dir, pdf_dir = outdir / "dxf", outdir / "pdf"
    nets = {}
    for sc in scenarios_from_basis(b):
        if sc.sid in ("S2", "ALT-C"):
            net = build(sc, b)
            pp.runpp(net, numba=False)
            nets[sc.sid] = net
    feeders = results["feeders"]
    a_syn = A.build_all(b, "synthetic")
    mech_syn = M.run(b, a_syn, "synthetic")
    makers = [
        lambda: e001_sld(b, nets), lambda: e002_f12(b, nets, feeders), lambda: e003_routing(b, a, mech),
        lambda: e004_pole_span(b, a, mech), lambda: e005_tangent(b, a, mech), lambda: e006_angle(b, a, mech),
        lambda: e007_deadend(b, a, mech),
        lambda: e008_profile(b, a, mech, "overhead_trunk", "UDP-E-008-S1", "1 OF 3"),
        lambda: e008_profile(b, a, mech, "overhead_branch", "UDP-E-008-S2", "2 OF 3"),
        lambda: e008_profile(b, a_syn, mech_syn, "overhead_trunk", "UDP-E-008-S3", "3 OF 3", "synthetic", mech_syn),
        lambda: e009_ug_typical(b, a), lambda: e010_der(b, a, nets), lambda: e011_ev(b, a),
        lambda: e012_alt(b, a, nets, feeders), lambda: e013_xsec(b, a), lambda: e014_schedule(b, a, mech, results)]
    reg, qa = [], []
    from .common import composition_check
    from .. import progress as PR
    for k, mk in enumerate(makers, 1):
        sh = mk()
        reg.append(sh.save(dxf_dir, pdf_dir if pdf else None))
        q = composition_check(sh)
        qa.append(q)
        PR.step(f"{sh.number} ({k}/{len(makers)}) composition {'PASS' if q['pass'] else 'FAIL'}")
    import json as _json
    (outdir / "composition_qa.json").write_text(_json.dumps(qa, indent=1))
    df = pd.DataFrame(reg)
    df["composition_check"] = ["PASS" if q["pass"] else "FAIL" for q in qa]
    df["revision"] = _meta(b)["revision"]
    df["status"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
    df.to_csv(outdir / "drawing_register.csv", index=False)
    return df
