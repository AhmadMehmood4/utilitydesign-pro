"""pandapower model of hypothetical feeder F-12, the Cedar Ridge extension and
the dedicated-feeder alternative F-14.

SIGN CONVENTIONS (used in every table, GIS attribute, drawing and plot):
* Feeder head P/Q (at the TS breaker): + = power flowing FROM the TS INTO the
  feeder; - = the feeder exports toward the TS bus.
* Development connection point SP (P_dev_import_MW): + = Cedar Ridge imports
  from the upstream feeder; - = Cedar Ridge is a NET EXPORTER into the feeder.
* TS / upstream source (P_source_MW): + = the transmission system supplies the
  TS bus; - = net export to the transmission system.
* PV generation and BESS discharge are reported as positive generation;
  BESS charging is reported as negative discharge (bess_discharge_MW < 0).
* Internally pandapower uses the load convention for loads/storage
  (storage p_mw > 0 = charging); conversions are done in this module only.

Modelling simplifications (ASM-N01..N06): balanced positive-sequence model;
single-phase UG loops represented by a voltage-drop-equivalent 3-phase cable
(entry + perimeter/8); existing F-12 load uniformly distributed over 8
sections; constant-PQ loads; Thevenin source at the TS 27.6 kV bus.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import networkx as nx
import pandapower as pp
import pandapower.topology as top

from . import config as CFG
from . import conductors as C

EPS0 = 8.854e-12

TRAFO_TYPES_DEFAULT = {  # Phase 1 typical impedances (ASM-N05); basis 'transformer_impedance' overrides
    "500": dict(vk_percent=5.0, vkr_percent=1.1, pfe_kw=1.0, i0_percent=0.4),
    "750": dict(vk_percent=5.75, vkr_percent=1.0, pfe_kw=1.3, i0_percent=0.35),
    "1000": dict(vk_percent=5.75, vkr_percent=0.95, pfe_kw=1.6, i0_percent=0.3),
    "1500": dict(vk_percent=5.75, vkr_percent=0.9, pfe_kw=2.1, i0_percent=0.3),
}
# backwards-compatible name used in Phase 1 code/tests
TRAFO_TYPES = {f"{k} kVA 27.6/0.6": dict(sn_mva=int(k) / 1000, vn_hv_kv=27.6, vn_lv_kv=0.6, shift_degree=30, **v)
               for k, v in TRAFO_TYPES_DEFAULT.items()}


def oh_line_params(code: str, spacing_m) -> dict:
    c = C.get(code)
    gmd = C.gmd_from_spacing(*spacing_m)
    r_cond = c.diameter_m / 2
    c_nf = 2 * math.pi * EPS0 / math.log(gmd / r_cond) * 1e9 * 1000  # nF/km
    return {"r_ohm_per_km": c.r_ac_ohm_per_km, "x_ohm_per_km": c.x_ohm_per_km(gmd),
            "c_nf_per_km": c_nf, "max_i_ka": c.ampacity_A / 1000, "type": "ol"}


@dataclass
class Scenario:
    name: str
    existing_scale: float = 1.0
    include_development: bool = True
    buildout: bool = False
    load_scale: float = 1.0
    pv_mw: float = 0.0
    bess_mw: float = 0.0                 # + discharge / - charge (generator convention)
    trunk_conductor: str | None = None   # None -> basis overhead_trunk.conductor
    dedicated_feeder: bool = False
    sid: str = ""
    extra: dict = field(default_factory=dict)


def scenarios_from_basis(b: dict) -> list[Scenario]:
    out = []
    for s in b.get("scenarios", []):
        es = s.get("existing_scale", 1.0)
        es = CFG.growth_factor(b) if es == "horizon" else float(es)

        def rated(v, key):
            if v == "rated":
                return b["der"][key]["ac_MW" if key == "PV" else "p_MW"]
            if v == "-rated":
                return -b["der"][key]["p_MW"]
            return float(v or 0.0)
        out.append(Scenario(name=f"{s['id']} {s['name']}", sid=s["id"], existing_scale=es,
                            include_development=s.get("development", True), buildout=s.get("buildout", False),
                            load_scale=s.get("load_scale", 1.0), pv_mw=rated(s.get("pv_MW", 0), "PV"),
                            bess_mw=rated(s.get("bess_dispatch_MW", 0), "BESS"),
                            trunk_conductor=s.get("trunk_conductor"),
                            dedicated_feeder=s.get("dedicated_feeder", False)))
    return out


def _pq(p_kw, pf):
    return p_kw / 1000, p_kw / 1000 * math.tan(math.acos(pf))


def _trafo_type(net, b, kva):
    key = str(int(kva))
    imp = b.get("transformer_impedance", TRAFO_TYPES_DEFAULT).get(key) or TRAFO_TYPES_DEFAULT[key]
    name = f"{key} kVA 27.6/0.6"
    if name not in net.std_types["trafo"]:
        pp.create_std_type(net, dict(sn_mva=int(key) / 1000, vn_hv_kv=b["system"]["v_nominal_kV"],
                                     vn_lv_kv=0.6, shift_degree=30, **imp), name, element="trafo")
    return name


def build(sc: Scenario, basis: dict | None = None, model=None) -> pp.pandapowerNet:
    b = basis or CFG.load_basis()
    model = model or CFG.demand_model(b)
    s = b["system"]
    sp = s["phase_spacing_m"]
    net = pp.create_empty_network(name=sc.name, f_hz=s["f_Hz"])
    for code in C.CONDUCTORS:
        pp.create_std_type(net, oh_line_params(code, sp), code, element="line")
    u = b["ug_cable"]
    ug_type = u.get("type_code", "UG_1/0_28kV")
    pp.create_std_type(net, {"r_ohm_per_km": u["r_ohm_per_km"], "x_ohm_per_km": u["x_ohm_per_km"],
                             "c_nf_per_km": u["c_nf_per_km"], "max_i_ka": u["ampacity_A"] / 1000,
                             "type": "cs"}, ug_type, element="line")

    vn = s["v_nominal_kV"]
    ts = pp.create_bus(net, vn, name="TS 27.6 kV bus")
    s_sc = math.sqrt(3) * vn * s["source_isc_3ph_kA"]
    pp.create_ext_grid(net, ts, vm_pu=s["source_v_pu"], name="TS equivalent",
                       s_sc_max_mva=s_sc, s_sc_min_mva=0.8 * s_sc,
                       rx_max=1 / s["source_x_over_r"], rx_min=1 / s["source_x_over_r"])

    # --- existing feeder F-12 (uniformly distributed load equivalent) -----
    f = b["feeders"]["F-12"]
    n = f["n_sections"]
    seg_km = f["length_km"] / n
    prev = ts
    p_sec = f["existing_peak_MW"] * 1000 * sc.existing_scale * sc.load_scale / n
    for k in range(1, n + 1):
        bus = pp.create_bus(net, vn, name=f"F12-{k}")
        ln = pp.create_line(net, prev, bus, seg_km, f["conductor"].upper(), name=f"F12 sec {k}")
        if k == 1:
            pp.create_switch(net, ts, ln, et="l", closed=True, name=f.get("breaker_id", "CB-F12"))
        p, q = _pq(p_sec, f["existing_pf"])
        pp.create_load(net, bus, p, q, name=f"F12 existing load {k}")
        prev = bus
    f12_end = prev
    net["udp_feeder_heads"] = {"F-12": "F12 sec 1"}

    if not sc.include_development:
        return net

    # --- development supply point SP and (ALT-C) dedicated feeder F-14 ----
    sp_bus = pp.create_bus(net, vn, name="SP")
    pp.create_switch(net, f12_end, sp_bus, et="b", closed=not sc.dedicated_feeder, name="SW-SP")
    if sc.dedicated_feeder:
        f14 = b["feeders"]["F-14"]
        ln = pp.create_line(net, ts, sp_bus, f14["length_km"], f14["conductor"].upper(), name="NEW feeder F-14 TS-SP")
        pp.create_switch(net, ts, ln, et="l", closed=True, name=f14.get("breaker_id", "CB-F14"))
        net["udp_feeder_heads"]["F-14"] = "NEW feeder F-14 TS-SP"

    t = b["overhead_trunk"]
    trunk_cond = (sc.trunk_conductor or t["conductor"]).upper()
    pts = t["pole_line"]
    nodes = {"SP": sp_bus}
    names = list(t["nodes"])
    for i in range(1, len(names)):
        nodes[names[i]] = pp.create_bus(net, vn, name=names[i])
        L = math.dist(pts[i - 1], pts[i]) / 1000
        pp.create_line(net, nodes[names[i - 1]], nodes[names[i]], L, trunk_cond,
                       name=f"OH trunk {names[i - 1]}-{names[i]}")
    br = b["overhead_branch"]
    end = br.get("end_node", "J5")
    nodes[end] = pp.create_bus(net, vn, name=end)
    Lb = sum(math.dist(a, c) for a, c in zip(br["pole_line"][:-1], br["pole_line"][1:])) / 1000
    pp.create_line(net, nodes[br["from"]], nodes[end], Lb, br["conductor"].upper(), name=f"OH branch {br['from']}-{end}")

    # --- residential subdivisions ----------------------------------------
    r = b["residential"]
    ev = r["ev_penetration_buildout"] if sc.buildout else r["ev_penetration_phase1"]
    from .assets import ug_loop
    for sid, sd in b["subdivisions"].items():
        if sd["phase"] == 2 and not sc.buildout:
            continue
        bus = pp.create_bus(net, vn, name=f"{sid} load centre")
        km = sd["cable_km"] if "cable_km" in sd else ug_loop(b, sid)["equiv_km"]
        pp.create_line(net, nodes[sd["riser_at"]], bus, km, ug_type, name=f"UG {sid}")
        p_kw = model.group_kw(sd["homes"], ev) * sc.load_scale
        p, q = _pq(p_kw, r["pf"])
        pp.create_load(net, bus, p, q, name=f"{sid} residential ({sd['homes']} homes)")

    # --- commercial / EV hub via padmount transformers --------------------
    for cid, c in b["commercial"].items():
        if cid == "EV_HUB":
            nch = c["chargers_buildout"] if sc.buildout else c["chargers_phase1"]
            p_kw = nch * c["kW_each"] * c["coincidence"]
            kva = c.get("xfmr_kVA_buildout", 1500) if sc.buildout else c.get("xfmr_kVA_phase1", 750)
        else:
            p_kw, kva = c["peak_kW"], c["xfmr_kVA"]
        lv = pp.create_bus(net, c["lv_kV"], name=f"{cid} 600 V")
        pp.create_transformer(net, nodes[c["at"]], lv, _trafo_type(net, b, kva), name=f"TX {cid}")
        p, q = _pq(p_kw * sc.load_scale, c["pf"])
        pp.create_load(net, lv, p, q, name=f"{cid} load")

    # --- DER at J4 (via step-up transformers when defined in the basis) ----
    d = b["der"]

    def der_bus(key):
        v = d[key]
        if "xfmr_kVA" not in v:
            return nodes[v["at"]]
        lv = pp.create_bus(net, v.get("lv_kV", 0.6), name=f"{key} 600 V")
        pp.create_transformer(net, nodes[v["at"]], lv, _trafo_type(net, b, v["xfmr_kVA"]), name=f"TX {key}")
        return lv
    if sc.pv_mw:
        pp.create_sgen(net, der_bus("PV"), p_mw=sc.pv_mw, q_mvar=0.0, name="PV-1", type="PV")
    if sc.bess_mw:
        pp.create_storage(net, der_bus("BESS"), p_mw=-sc.bess_mw, max_e_mwh=d["BESS"]["e_MWh"], name="BESS-1")
    net["udp_nodes"] = nodes
    return net


# ------------------------------------------------------------- results
def feeder_membership(net) -> dict[str, set]:
    """Buses energised by each feeder head (respecting open switches)."""
    g = top.create_nxgraph(net, respect_switches=True, include_trafos=True)
    ts = net.ext_grid.bus.iloc[0]
    g.remove_node(ts)
    out = {}
    for fid, lname in net.get("udp_feeder_heads", {}).items():
        li = net.line.index[net.line.name == lname][0]
        out[fid] = set(nx.node_connected_component(g, net.line.to_bus[li]))
    return out


def feeder_results(net, b: dict) -> list[dict]:
    rows = []
    mem = feeder_membership(net)
    s = b["system"]
    for fid, buses in mem.items():
        li = net.line.index[net.line.name == net["udp_feeder_heads"][fid]][0]
        rl = net.res_line.loc[li]
        I = float(rl.i_from_ka * 1000)
        P, Q = float(rl.p_from_mw), float(rl.q_from_mvar)
        amp = CFG.feeder_ampacity_A(b, fid)
        lim = CFG.planning_limit_A(b, fid)
        lines = net.line.index[net.line.from_bus.isin(buses) | net.line.to_bus.isin(buses) | (net.line.index == li)]
        trafos = net.trafo.index[net.trafo.hv_bus.isin(buses)]
        mv = [bb for bb in buses if net.bus.vn_kv[bb] > 1]
        vm = net.res_bus.vm_pu.loc[mv]
        loss = float(net.res_line.pl_mw.loc[lines].sum() + net.res_trafo.pl_mw.loc[trafos].sum()) * 1000
        rows.append({"scenario": net.name, "feeder": fid, "I_head_A": I, "P_head_MW": P, "Q_head_Mvar": Q,
                     "S_head_MVA": math.hypot(P, Q), "conductor_ampacity_A": amp,
                     "planning_limit_A": lim, "planning_basis": b["feeders"][fid]["planning"]["basis"]
                     + f" {b['feeders'][fid]['planning'].get('pct', '')}%",
                     "emergency_limit_A": CFG.emergency_limit_A(b, fid),
                     "loading_pct_of_planning_limit": 100 * I / lim, "loading_pct_of_ampacity": 100 * I / amp,
                     "remaining_capacity_A": lim - I,
                     "remaining_capacity_MVA": math.sqrt(3) * s["v_nominal_kV"] * (lim - I) / 1000,
                     "V_min_pu": float(vm.min()), "V_min_bus": str(net.bus.name[vm.idxmin()]),
                     "V_max_pu": float(vm.max()), "losses_kW": loss,
                     "planning_limit_violation": I > lim,
                     "breaker_rating_A": b["feeders"][fid].get("breaker_continuous_rating_A")})
    return rows


def development_balance(net) -> dict:
    """Power balance of the Cedar Ridge development with explicit signs."""
    ln = net.line.index[net.line.name == "OH trunk SP-J1"]
    if not len(ln):
        return {}
    dev_loads = net.load[~net.load.name.str.startswith("F12")]
    pv = float(net.res_sgen.p_mw.sum()) if len(net.sgen) else 0.0
    bess = float(-net.res_storage.p_mw.sum()) if len(net.storage) else 0.0
    return {"P_dev_import_MW": float(net.res_line.p_from_mw[ln[0]]),
            "Q_dev_import_Mvar": float(net.res_line.q_from_mvar[ln[0]]),
            "dev_load_MW": float(net.res_load.p_mw.loc[dev_loads.index].sum()),
            "pv_generation_MW": pv, "bess_discharge_MW": bess,
            "P_source_MW": float(net.res_ext_grid.p_mw.sum()),
            "V_SP_pu": float(net.res_bus.vm_pu[net.bus.index[net.bus.name == "SP"][0]])}


def summarize(net, basis: dict | None = None) -> dict:
    """Phase 1 compatible single-row summary (kept for regression tests).
    'I_head_A' = highest feeder-head current at the TS; see feeder_results()
    for per-feeder values."""
    b = basis or CFG.load_basis()
    s = b["system"]
    ts_bus = net.ext_grid.bus.iloc[0]
    heads = net.line.index[net.line.from_bus == ts_bus]
    head = net.res_line.loc[net.res_line.loc[heads, "i_ka"].idxmax()]
    limit_A = CFG.planning_limit_A(b, "F-12")
    vm = net.res_bus.vm_pu[net.bus.vn_kv > 1]
    out = {
        "scenario": net.name,
        "P_head_MW": float(net.res_ext_grid.p_mw.sum()),
        "Q_head_Mvar": float(net.res_ext_grid.q_mvar.sum()),
        "I_head_A": float(head.i_ka * 1000),
        "head_limit_A": limit_A,
        "head_pct_of_planning_limit": float(head.i_ka * 1000 / limit_A * 100),
        "V_min_pu": float(vm.min()), "V_min_bus": net.bus.name[vm.idxmin()],
        "V_max_pu": float(vm.max()),
        "max_line_loading_pct": float(net.res_line.loading_percent.max()),
        "max_line": net.line.name[net.res_line.loading_percent.idxmax()],
        "max_trafo_loading_pct": float(net.res_trafo.loading_percent.max()) if len(net.trafo) else 0.0,
        "losses_kW": float(net.res_line.pl_mw.sum() * 1000 + (net.res_trafo.pl_mw.sum() * 1000 if len(net.trafo) else 0)),
        "mv_v_violation": bool(((vm < s["mv_v_min_pu"]) | (vm > s["mv_v_max_pu"])).any()),
        "head_limit_violation": bool(head.i_ka * 1000 > limit_A),
    }
    dev = development_balance(net)
    if dev:
        out["P_into_development_MW"] = dev["P_dev_import_MW"]
        out["V_SP_pu"] = dev["V_SP_pu"]
    return out
