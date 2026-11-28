"""Validated design-input editor.

Only inputs that the engineering engine actually uses are exposed.  Each parameter maps to one
key in design_basis.json ('basis') or economics.json ('econ').  Changing a 'basis' parameter
requires an engineering build; 'econ' parameters only require the economics stage.
Inputs that the engine does NOT support (e.g. weather-case selection - all cases are always
evaluated - or breaker ratings, which are unknown) are intentionally not editable.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field

from ... import conductors as C
from ... import config as CFG


@dataclass(frozen=True)
class Param:
    pid: str
    group: str
    label: str
    target: str            # 'basis' | 'econ'
    path: tuple            # key path inside the JSON
    unit: str
    lo: float | None = None
    hi: float | None = None
    step: float | None = None
    kind: str = "float"    # float | int | choice
    choices: tuple = ()
    help: str = ""
    scale: float = 1.0     # display = stored * scale (e.g. fractions shown in %)


def _p(*a, **k):
    return Param(*a, **k)


PARAMS: list[Param] = [
    # ---------------- electrical (design basis)
    _p("f12_peak", "Electrical", "Existing F-12 peak demand", "basis", ("feeders", "F-12", "existing_peak_MW"), "MW", 2.0, 16.0, 0.1,
       help="Existing customer peak on F-12 at year 0 (winter)."),
    _p("growth", "Electrical", "Existing-load annual growth", "basis", ("growth", "existing_annual"), "%/yr", 0.0, 5.0, 0.1, scale=100,
       help="Applied to the existing F-12 load to the planning horizon (year 10)."),
    _p("homes_N1", "Electrical", "Homes - N1", "basis", ("subdivisions", "N1", "homes"), "homes", 1, 400, 1, "int"),
    _p("homes_N2", "Electrical", "Homes - N2", "basis", ("subdivisions", "N2", "homes"), "homes", 1, 400, 1, "int"),
    _p("homes_N3", "Electrical", "Homes - N3", "basis", ("subdivisions", "N3", "homes"), "homes", 1, 400, 1, "int"),
    _p("homes_N4", "Electrical", "Homes - N4 (phase 2)", "basis", ("subdivisions", "N4", "homes"), "homes", 1, 400, 1, "int"),
    _p("d1", "Electrical", "Single-home diversified demand d1", "basis", ("residential", "demand_model", "d1_kw"), "kW", 3.0, 20.0, 0.5,
       help="Diversified demand of one home (demand-model parameter)."),
    _p("dinf", "Electrical", "After-diversity demand per home d_inf", "basis", ("residential", "demand_model", "dinf_kw"), "kW", 1.0, 10.0, 0.1),
    _p("ev_bo", "Electrical", "EV penetration at build-out", "basis", ("residential", "ev_penetration_buildout"), "%", 0, 100, 5, scale=100),
    _p("ev_p1", "Electrical", "EV penetration in phase 1", "basis", ("residential", "ev_penetration_phase1"), "%", 0, 100, 5, scale=100),
    _p("res_pf", "Electrical", "Residential power factor", "basis", ("residential", "pf"), "-", 0.80, 1.0, 0.01),
    _p("pad_kva", "Electrical", "Residential padmount size", "basis", ("residential", "padmount_kVA"), "kVA", kind="choice",
       choices=(25, 37.5, 50, 75, 100, 167), help="Changes the number of padmounts (homes per transformer)."),
    _p("ev_n", "Electrical", "EV-hub chargers at build-out", "basis", ("commercial", "EV_HUB", "chargers_buildout"), "chargers", 1, 20, 1, "int"),
    _p("ev_kw", "Electrical", "EV-hub charger rating", "basis", ("commercial", "EV_HUB", "kW_each"), "kW", 50, 350, 25),
    _p("pv_mw", "Electrical", "Solar PV capacity", "basis", ("der", "PV", "ac_MW"), "MWac", 0.0, 2.5, 0.1,
       help="Limited by the 2,500 kVA PV step-up transformer in the design basis."),
    _p("bess_p", "Electrical", "BESS power (ALT-B)", "basis", ("der", "BESS", "p_MW"), "MW", 0.25, 1.5, 0.25,
       help="Limited by the 1,500 kVA BESS transformer in the design basis. Larger sizes are evaluated as BESS candidates in the economics."),
    _p("bess_e", "Electrical", "BESS energy (ALT-B)", "basis", ("der", "BESS", "e_MWh"), "MWh", 0.5, 12.0, 0.5),
    _p("plan_pct", "Electrical", "Feeder planning limit (both feeders)", "basis", ("feeders", "*", "planning", "pct"), "% of ampacity", 30, 100, 1,
       help="ASSUMED planning criterion (not a breaker rating)."),
    _p("trunk_cond", "Electrical", "OH trunk conductor (OH-T1)", "basis", ("overhead_trunk", "conductor"), "-", kind="choice", choices=()),
    # ---------------- mechanical
    _p("max_span", "Mechanical", "Maximum pole span", "basis", ("overhead", "max_span_m"), "m", 25.0, 80.0, 0.5),
    _p("min_span", "Mechanical", "Minimum pole span", "basis", ("overhead", "min_span_m"), "m", 5.0, 30.0, 0.5),
    _p("clear", "Mechanical", "Ground-clearance screening value (phases)", "basis", ("overhead", "min_ground_clearance_m"), "m", 4.0, 9.0, 0.1,
       help="PLACEHOLDER screening value - not a verified CSA C22.3 No. 1 clearance."),
    _p("gl_circ", "Mechanical", "Pole ground-line circumference", "basis", ("pole", "gl_circumference_m"), "m", 0.7, 1.4, 0.01,
       help="Assumed pole class property (drives moment capacity)."),
    _p("lf_wind", "Mechanical", "Wind load factor (proxy)", "basis", ("load_factors", "wind"), "-", 1.0, 3.0, 0.05),
    # ---------------- economics (economics.json)
    _p("disc", "Economic", "Real discount rate", "econ", ("financial", "real_discount_rate"), "%", 0.5, 12.0, 0.1, scale=100),
    _p("T", "Economic", "Analysis horizon", "econ", ("financial", "study_period_years"), "years", 10, 30, 1, "int",
       help="Forecast covers 30 years; shorter horizons are supported, longer ones are not."),
    _p("tie", "Economic", "Decision tie band", "econ", ("decision", "tie_band"), "%", 0.0, 20.0, 0.5, scale=100),
    _p("price", "Economic", "Loss energy price", "econ", ("losses", "energy_price_CAD_per_MWh"), "$/MWh", 20, 400, 1),
    _p("esc", "Economic", "Escalation index for older source costs", "econ", ("financial", "escalation_nominal"), "%/yr", 0.0, 10.0, 0.1, scale=100),
    _p("fx", "Economic", "USD-CAD exchange rate", "econ", ("financial", "fx_usd_cad"), "CAD/USD", 1.0, 2.0, 0.01),
    _p("cont", "Economic", "Contingency (base)", "econ", ("estimate", "contingency_pct", "base"), "%", 0, 60, 1, scale=100),
    _p("bess_life", "Economic", "BESS calendar life", "econ", ("bess", "calendar_life_years"), "years", 5, 25, 1, "int"),
    _p("bess_rep", "Economic", "BESS replacement real cost change", "econ", ("bess", "replacement_real_cost_change_per_year"), "%/yr", -10.0, 5.0, 0.5, scale=100),
    _p("bess_redeploy", "Economic", "BESS residual / redeploy factor", "econ", ("bess", "residual_redeploy_factor"), "-", 0.0, 1.0, 0.05),
    _p("bess_fom", "Economic", "BESS fixed O&M", "econ", ("bess", "fom_pct_of_power_capex"), "% of power capex/yr", 0.0, 10.0, 0.25, scale=100),
    _p("c_tx1", "Economic", "Unit cost: 1-ph padmount (TX-1PH-PAD) base", "econ", ("cost_overrides", "TX-1PH-PAD", "src_base"), "USD", 5000, 60000, 500),
    _p("c_pole", "Economic", "Unit cost: installed pole structure (POLE-HONI) base", "econ", ("cost_overrides", "POLE-HONI", "src_base"), "CAD (2024)", 5000, 50000, 500),
    _p("c_oh", "Economic", "Unit cost: new OH line (OH-LINE-NEW) base", "econ", ("cost_overrides", "OH-LINE-NEW", "src_base"), "USD/mile", 500000, 3000000, 50000),
    _p("c_fdr", "Economic", "Unit cost: TS feeder position (FDR-POSITION) base", "econ", ("cost_overrides", "FDR-POSITION", "src_base"), "CAD", 200000, 6000000, 100000),
    _p("c_bess_e", "Economic", "Unit cost: BESS energy (BESS-ENERGY) base", "econ", ("cost_overrides", "BESS-ENERGY", "src_base"), "USD/kWh (2024)", 100, 600, 5),
    _p("c_bess_p", "Economic", "Unit cost: BESS power (BESS-POWER) base", "econ", ("cost_overrides", "BESS-POWER", "src_base"), "USD/kW (2024)", 100, 1000, 10),
]
BY_ID = {p.pid: p for p in PARAMS}


def conductor_choices():
    C.activate("data/references/conductors_southwire.json")
    return tuple(sorted(C.CONDUCTORS))


def raw_baseline() -> tuple[dict, dict]:
    b = json.loads(CFG.BASELINE_BASIS.read_text())
    e = json.loads((CFG.ROOT / "data" / "inputs" / "economics.json").read_text())
    return b, e


def _cost_db_value(item, key):
    import pandas as pd
    db = pd.read_csv(CFG.ROOT / "data" / "references" / "cost_database.csv").set_index("item_id")
    return float(db.loc[item, key])


def get_value(p: Param, b: dict, e: dict):
    d = b if p.target == "basis" else e
    path = p.path
    if path[0] == "cost_overrides":
        ov = (e.get("cost_overrides") or {}).get(path[1], {})
        return ov.get(path[2], _cost_db_value(path[1], path[2]))
    if "*" in path:
        i = path.index("*")
        d = d[path[0]]["F-12"] if i == 1 else d
        path = path[i + 1:]
    for k in path:
        d = d[k]
    return d


def set_value(p: Param, b: dict, e: dict, v):
    d = b if p.target == "basis" else e
    if p.path[0] == "cost_overrides":
        e.setdefault("cost_overrides", {}).setdefault(p.path[1], {})[p.path[2]] = float(v)
        return
    if "*" in p.path:
        i = p.path.index("*")
        for fid in d[p.path[0]]:
            x = d[p.path[0]][fid]
            for k in p.path[i + 1:-1]:
                x = x[k]
            x[p.path[-1]] = v
        return
    for k in p.path[:-1]:
        d = d[k]
    d[p.path[-1]] = v


@dataclass
class EditResult:
    basis: dict
    econ: dict
    changes: list = field(default_factory=list)      # dicts: pid, label, unit, baseline, new
    errors: list = field(default_factory=list)
    needs_engineering: bool = False


def apply_changes(changes: dict, base: tuple[dict, dict] | None = None) -> EditResult:
    """changes: {pid: value in STORED units}. Returns modified copies + validation errors."""
    b0, e0 = base or raw_baseline()
    b, e = copy.deepcopy(b0), copy.deepcopy(e0)
    res = EditResult(b, e)
    for pid, v in changes.items():
        if pid not in BY_ID:
            res.errors.append(f"Unknown parameter '{pid}'")
            continue
        p = BY_ID[pid]
        old = get_value(p, b0, e0)
        if p.kind == "choice":
            ch = p.choices or (conductor_choices() if pid == "trunk_cond" else ())
            if v not in ch:
                res.errors.append(f"{p.label}: {v!r} is not one of {list(ch)}")
                continue
        else:
            try:
                v = int(v) if p.kind == "int" else float(v)
            except (TypeError, ValueError):
                res.errors.append(f"{p.label}: '{v}' is not a number")
                continue
            disp = v * p.scale
            if (p.lo is not None and disp < p.lo - 1e-12) or (p.hi is not None and disp > p.hi + 1e-12):
                res.errors.append(f"{p.label}: {disp:g} {p.unit} is outside the allowed range {p.lo:g}-{p.hi:g} {p.unit}")
                continue
        if v == old:
            continue
        set_value(p, b, e, v)
        res.changes.append({"pid": pid, "group": p.group, "label": p.label, "unit": p.unit, "baseline": old, "new": v,
                            "scale": p.scale, "target": p.target})
        res.needs_engineering |= p.target == "basis"
    # dependency checks
    o = b["overhead"]
    if o["max_span_m"] <= o["min_span_m"]:
        res.errors.append("Maximum span must exceed minimum span")
    r = b["residential"]
    if r["ev_penetration_phase1"] > r["ev_penetration_buildout"]:
        res.errors.append("Phase-1 EV penetration cannot exceed build-out EV penetration")
    if b["der"]["BESS"]["e_MWh"] < b["der"]["BESS"]["p_MW"]:
        res.errors.append("BESS energy must be at least 1 hour of power (E >= P)")
    if b["der"]["PV"]["ac_MW"] * 1000 > b["der"]["PV"]["xfmr_kVA"]:
        res.errors.append("PV ac rating exceeds its step-up transformer (2,500 kVA)")
    if b["der"]["BESS"]["p_MW"] * 1000 > b["der"]["BESS"]["xfmr_kVA"]:
        res.errors.append("BESS power exceeds its step-up transformer (1,500 kVA)")
    ev = b["commercial"]["EV_HUB"]
    if ev["chargers_buildout"] * ev["kW_each"] * ev["coincidence"] / ev["pf"] > ev["xfmr_kVA_buildout"] * 1.0:
        res.errors.append("EV-hub coincident demand exceeds the build-out EV transformer rating "
                          f"({ev['xfmr_kVA_buildout']} kVA) - not supported without a transformer change")
    if e["financial"]["study_period_years"] > e["forecast"]["years"]:
        res.errors.append("Analysis horizon cannot exceed the 30-year forecast")
    try:
        C.activate(b.get("conductor_library", "data/references/conductors_southwire.json"))
        CFG.validate(CFG.normalise(b))
    except CFG.DesignBasisError as ex:
        res.errors.append(str(ex))
    return res
