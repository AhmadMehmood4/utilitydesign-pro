"""Feasibility gates, decision rule, sensitivity / break-even, Monte Carlo and MCDA.

Everything here re-uses the stage-1 engineering results (forecast table, sizing data); no power
flow is re-solved.  Engineering sensitivities (growth, EV/development load, planning limit) use a
LINEARISED transform of the solved forecast (labelled as such in every output):
    I_F12(y) = I_exist(y) * s_e(y) + I_dev(y) * s_d,  I_exist = F-12 current without the development
    (ALT-C configuration), I_dev = difference; losses scale with (I'/I)^2.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .. import config as CFG
from . import lifecycle as L
from . import model as M


# ------------------------------------------------------------------ evaluation engine
class Engine:
    def __init__(self, b, econ, fc, out_root=None):
        self.b, self.econ, self.fc0, self.out_root = b, econ, fc, out_root
        self.lib = M.cost_library(econ)
        self.bom = M.build_bom(b, econ, out_root)

    def capex(self, factors=None, lv="base", f14_km=None):
        bom = self.bom if f14_km is None else M.build_bom(self.b, self.econ, self.out_root, f14_km=f14_km)
        pr = M.price_bom(bom, self.lib, self.econ, factors)
        s = M.capex_summary(pr, self.econ, factors)
        return pr, s, M.alt_capex(s, lv)

    def cand_capex(self, factors=None, lv="base"):
        cc = {}
        cont = self.econ["estimate"]["contingency_pct"][lv] * (factors or {}).get("contingency", 1.0)
        for p, e in self.econ["bess"]["candidates"]:
            rows = pd.DataFrame(M.bess_rows(self.b, self.econ, p, e))
            prr = M.price_bom(rows, self.lib, self.econ, factors)
            ss = M.capex_summary(prr, self.econ, factors)
            eq = prr[prr.cost_item.isin(["BESS-ENERGY", "BESS-POWER"])][f"direct_{lv}"].sum()
            cc[(p, e)] = {"total": float(ss[ss.level == lv].total.sum()), "equipment": float(eq * (1 + cont)),
                          "power_capex": float(prr[prr.cost_item == "BESS-POWER"][f"direct_{lv}"].sum()),
                          "energy_capex": float(prr[prr.cost_item == "BESS-ENERGY"][f"direct_{lv}"].sum())}
        return cc

    def forecast(self, growth=None, dev_factor=1.0):
        fc = self.fc0.copy()
        if growth is None and dev_factor == 1.0:
            return fc
        g0 = self.b["growth"]["existing_annual"]
        s_e = ((1 + (growth if growth is not None else g0)) / (1 + g0)) ** fc.year
        i_ex, i_tot = fc.ALTC_F12_I_head_A, fc.F12_F12_I_head_A
        i_dev = i_tot - i_ex
        new_tot = i_ex * s_e + i_dev * dev_factor
        new_ex = i_ex * s_e
        fc["F12_F12_losses_kW"] *= (new_tot / i_tot) ** 2
        fc["ALTC_F12_losses_kW"] *= (new_ex / i_ex) ** 2
        fc["ALTC_F14_losses_kW"] *= dev_factor ** 2
        fc["F12_F12_I_head_A"], fc["ALTC_F12_I_head_A"] = new_tot, new_ex
        fc["ALTC_F14_I_head_A"] *= dev_factor
        return fc

    def run(self, factors=None, overrides=None, growth=None, dev_factor=1.0, lv="base", f14_km=None):
        o = dict(overrides or {})
        fc = self.forecast(growth, dev_factor)
        b = self.b
        if "limit_factor" in o:   # planning-limit sensitivity: scale the planning % (gates use the scaled limit)
            b = {**self.b, "feeders": {k: {**v, "planning": {**v["planning"], "pct": v["planning"]["pct"] * o["limit_factor"]}}
                                       for k, v in self.b["feeders"].items()}}
            o.pop("limit_factor")
        _, s, cap = self.capex(factors, lv, f14_km)
        req = L.requirement_table(fc, b, self.econ, self.out_root)
        st = L.strategies(fc, req, cap, self.econ, b, self.cand_capex(factors, lv), o)
        return st, cap, req


# ------------------------------------------------------------------ feasibility
GATES = [("G1", "Planning limit: development-serving feeder head current <= planning limit (all equipment in service), every year of the study period", "mandatory"),
         ("G2", "MV voltage within 0.95-1.05 pu at the design peak", "mandatory"),
         ("G3", "No equipment loaded above its rating at the design peak", "mandatory"),
         ("G4", "BESS-dependent periods: limit still met with ONE PCS block (0.5 MW) out, with enough energy and recharge headroom", "mandatory"),
         ("C1", "Complete BESS unavailability on a peak day keeps F-12 within planning limit (else: conditional - operating mitigation needed)", "conditional"),
         ("C2", "Background F-12 growth: F-12 within its limit for the whole study period (common issue - not caused by the development)", "information"),
         ("D1", "Spare / expandable TS feeder position and TS capacity for F-14 confirmed by the host utility", "dependency"),
         ("D2", "F-14 route, municipal consent and easements obtainable", "dependency")]


def feasibility_matrix(st, fc, b, phase2_feeders: pd.DataFrame, econ, out_root=None) -> pd.DataFrame:
    lim12 = CFG.planning_limit_A(b, "F-12")
    lim14 = CFG.planning_limit_A(b, "F-14")
    T = econ["financial"]["study_period_years"]
    p2 = phase2_feeders.set_index(["scenario_id", "feeder"])
    devs = pd.read_csv((out_root or CFG.OUT_ROOT) / "outputs" / "tables" / "p2_development_balance.csv").set_index("scenario_id")
    need = st["ALT-C"]["need_year"]
    rows = []
    y_c12 = next((int(y) for y, i in zip(fc.year, fc.ALTC_F12_I_head_A) if i > lim12 + 1e-9 and y <= T), None)

    def vmin(sid):
        return float(p2.loc[sid].V_min_pu.min())

    def tx_ok(sid):
        return float(devs.loc[sid].max_trafo_loading_pct) <= 100.0 if sid in devs.index else None

    for key, v in st.items():
        g = {}
        if key in ("REF", "ALT-A", "ALT-A2"):
            sid = "ALT-A2" if key == "ALT-A2" else "S2"
            g["G1"] = (False, f"F-12 exceeds {lim12:.1f} A from year {need} ({need + econ['financial']['analysis_start_year']}); "
                              f"yr-10 {p2.loc[(sid, 'F-12')].I_head_A:.1f} A = {p2.loc[(sid, 'F-12')].loading_pct_of_planning_limit:.1f}%")
            g["G2"] = (0.95 <= vmin(sid) <= 1.05, f"Vmin {vmin(sid):.3f} pu")
            g["G3"] = (tx_ok(sid), f"max transformer loading {devs.loc[sid].max_trafo_loading_pct:.1f}%")
            g["G4"] = (None, "n/a (no BESS)")
            g["C1"] = (None, "n/a")
            g["D1"] = (None, "n/a")
            g["D2"] = (None, "n/a")
        elif key == "ALT-C":
            mx14 = float(fc.ALTC_F14_I_head_A.max())
            g["G1"] = (mx14 <= lim14, f"F-14 max {mx14:.1f} A ({100 * mx14 / lim14:.1f}% of {lim14:.1f} A) over {T} yr; "
                                      f"F-12 yr-10 {p2.loc[('ALT-C', 'F-12')].I_head_A:.1f} A ({p2.loc[('ALT-C', 'F-12')].loading_pct_of_planning_limit:.1f}%)")
            g["G2"] = (0.95 <= vmin("ALT-C") <= 1.05, f"Vmin {vmin('ALT-C'):.3f} pu")
            g["G3"] = (tx_ok("ALT-C"), f"max transformer loading {devs.loc['ALT-C'].max_trafo_loading_pct:.1f}%")
            g["G4"] = (None, "n/a (no BESS)")
            g["C1"] = (None, "n/a")
            g["D1"] = ("DEP", "required - not verified")
            g["D2"] = ("DEP", "required - route not surveyed")
        else:  # staged BESS strategies
            ok = v["feasible_at_need"]
            g["G1"] = (ok, f"BESS period {need}-{v['bess_last_year']} (deferral {v['deferral_years']} yr), F-14 from year {v['feeder_year']}"
                       if v["feeder_year"] else f"BESS only to year {v['bess_last_year']}")
            g["G2"] = (True, "Vmin >= 0.988 pu (ALT-B / S3 result)")
            g["G3"] = (tx_ok("S3"), f"max transformer loading {devs.loc['S3'].max_trafo_loading_pct:.1f}%")
            g["G4"] = (ok, f"N-1 PCS power {v['P'] - econ['bess']['pcs_block_MW']:.1f} MW vs requirement; last passing year {v['bess_last_year']}")
            pk = st["ALT-C"]["need_year"]
            g["C1"] = (False, "full BESS outage -> F-12 above planning limit during BESS period (B2 case: -13.0 A at yr 10); mitigation: emergency rating / load transfer plan")
            g["D1"] = ("DEP", "F-14 still required later") if v["feeder_year"] else (None, "")
            g["D2"] = ("DEP", "F-14 still required later") if v["feeder_year"] else (None, "")
        g["C2"] = (y_c12 is None if key in ("ALT-C",) or key.startswith("STAGED") else False,
                   f"F-12 (existing load only) reaches its limit in year {y_c12} under continued 1.5%/yr background growth" if y_c12 else "within limit")
        mand = [g[k][0] for k in ("G1", "G2", "G3", "G4") if g[k][0] is not None]
        feasible = all(mand)
        cond = feasible and (g["C1"][0] is False)
        status = "INFEASIBLE" if not feasible else ("CONDITIONALLY FEASIBLE" if cond else "FEASIBLE (dependencies to confirm)")
        row = {"strategy": key, "label": v["label"], "status": status}
        for k, (val, txt) in g.items():
            row[k] = {True: "PASS", False: "FAIL", None: "n/a", "DEP": "DEPENDENCY"}[val] if not isinstance(val, str) else "DEPENDENCY"
            row[k + "_note"] = txt
        rows.append(row)
    return pd.DataFrame(rows)


def decide(st, feas: pd.DataFrame, mc: dict | None, tie_pct=0.05):
    """Decision rule (fixed before results were inspected, documented in decision_memo):
       1. remove INFEASIBLE strategies (mandatory gates);
       2. rank remaining by PV of lifecycle cost (lowest first);
       3. if the cheapest is CONDITIONALLY feasible and an unconditionally feasible strategy is within
          `tie_pct` of its PV (inside estimate uncertainty), prefer the unconditionally feasible one;
          otherwise the cheapest wins.  Weighted MCDA is reported but does not override this rule."""
    fs = feas.set_index("strategy")
    cand = [(k, v["PV"]) for k, v in st.items() if fs.loc[k, "status"] != "INFEASIBLE"]
    cand.sort(key=lambda x: x[1])
    best, best_pv = cand[0]
    reason = "lowest lifecycle cost (PV) among strategies that pass all mandatory gates"
    if fs.loc[best, "status"] == "CONDITIONALLY FEASIBLE":
        unc = [(k, pv) for k, pv in cand if fs.loc[k, "status"] != "CONDITIONALLY FEASIBLE"]
        if unc and (unc[0][1] - best_pv) / best_pv <= tie_pct:
            reason = (f"{best} has the lowest PV but is only conditionally feasible; {unc[0][0]} is within "
                      f"{100 * (unc[0][1] - best_pv) / best_pv:.1f}% (< {100 * tie_pct:.0f}% tie band, inside estimate uncertainty) "
                      f"and unconditionally feasible")
            best, best_pv = unc[0]
    return {"preferred": best, "PV": best_pv, "reason": reason, "ranking": cand}


# ------------------------------------------------------------------ sensitivity
SENS = [  # (id, label, kind, low, high)
    ("bess_cost", "BESS capital cost (x)", "factor:group:BESS", 0.7, 1.4),
    ("feeder_cost", "F-14 / ALT-C capital (x)", "override:feeder_factor", 0.75, 1.5),
    ("route_km", "F-14 route length (km)", "f14_km", 6.0, 12.0),
    ("oh_rate", "OH line unit rates (x)", "factor:group:OH", 0.8, 1.25),
    ("fdr_position", "TS feeder-position allowance (x)", "factor:FDR-POSITION", 0.53, 2.0),
    ("labour", "Labour rate (x)", "factor:group:LAB", 0.66, 1.38),
    ("civil", "Civil / trench allowance (x)", "factor:CIV-TRENCH", 0.6, 1.6),
    ("transformer", "Transformer unit costs (x)", "factor:TX-3PH-PAD|TX-1PH-PAD", 0.7, 1.5),
    ("contingency", "Contingency (x of 25%)", "factor:contingency", 0.6, 1.6),
    ("discount", "Real discount rate", "override:r", 0.03, 0.07),
    ("period", "Study period (years)", "override:T", 25, 30),
    ("energy_price", "Loss energy price ($/MWh)", "override:energy_price", 57.51, 160.0),
    ("bess_om", "BESS fixed O&M (x of 4%/yr)", "override:bess_om_factor", 0.5, 1.5),
    ("bess_life", "BESS calendar life (yr)", "override:bess_life", 10, 20),
    ("rep_change", "BESS replacement real cost change (/yr)", "override:rep_change", -0.04, 0.0),
    ("redeploy", "BESS residual/redeploy factor", "override:redeploy", 0.0, 1.0),
    ("growth", "Existing-load growth (/yr) [linearised]", "growth", 0.010, 0.020),
    ("dev_load", "Development / EV load (x) [linearised]", "dev_factor", 0.85, 1.15),
    ("limit", "Planning limit (x of 50% ampacity)", "override:limit_factor", 0.95, 1.05),
]


def _apply(eng, kind, val, base_kw=None):
    factors, overrides, growth, dev, f14 = {}, {}, None, 1.0, None
    if kind.startswith("factor:"):
        for it in kind[7:].split("|"):
            if it == "contingency":
                factors["contingency"] = val
            else:
                factors[it if not it.startswith("group:") else it] = val
    elif kind.startswith("override:"):
        overrides[kind[9:]] = val
    elif kind == "growth":
        growth = val
    elif kind == "dev_factor":
        dev = val
    elif kind == "f14_km":
        f14 = val
    return eng.run(factors, overrides, growth, dev, f14_km=f14)


def tornado(eng, metric_fn):
    base_st, _, _ = eng.run()
    base = metric_fn(base_st)
    rows = []
    for sid, label, kind, lo, hi in SENS:
        vals = []
        for v in (lo, hi):
            st, _, _ = _apply(eng, kind, v)
            vals.append(metric_fn(st))
        rows.append({"id": sid, "parameter": label, "low_input": lo, "high_input": hi, "metric_at_low": vals[0],
                     "metric_at_high": vals[1], "base": base, "swing": abs(vals[1] - vals[0])})
    return pd.DataFrame(rows).sort_values("swing", ascending=False)


def best_staged(st):
    s = {k: v for k, v in st.items() if k.startswith("STAGED") and v.get("feasible_at_need")}
    return min(s.items(), key=lambda kv: kv[1]["PV"]) if s else (None, None)


def delta_metric(st):
    """PV(best feasible staged BESS strategy) - PV(ALT-C); > 0 means ALT-C cheaper."""
    k, v = best_staged(st)
    return (v["PV"] - st["ALT-C"]["PV"]) if v else float("nan")


def breakeven(eng, kind, lo, hi, fn=delta_metric, n=40):
    """Bisection on a scalar input for fn(st) = 0. Returns None if no sign change in [lo, hi]."""
    f_lo = fn(_apply(eng, kind, lo)[0])
    f_hi = fn(_apply(eng, kind, hi)[0])
    if np.isnan(f_lo) or np.isnan(f_hi) or f_lo * f_hi > 0:
        return None, f_lo, f_hi
    a, b_ = lo, hi
    for _ in range(n):
        m = (a + b_) / 2
        fm = fn(_apply(eng, kind, m)[0])
        if f_lo * fm <= 0:
            b_ = m
        else:
            a, f_lo = m, fm
        if abs(b_ - a) < 1e-4 * max(1, abs(hi)):
            break
    return (a + b_) / 2, None, None


def bess_growth_breakeven(eng, years_needed=None):
    """For each BESS size: deferral years as a function of background growth (linearised)."""
    rows = []
    for g in np.round(np.arange(0.0, 0.0301, 0.0025), 4):
        st, _, _ = eng.run(growth=float(g))
        T = eng.econ["financial"]["study_period_years"]
        need = next((v["need_year"] for v in st.values() if v.get("need_year") is not None), None)
        rows.append({"growth": g, "strategy": "ALT-C (no BESS): F-14 needed", "need_year": need,
                     "feeder_needed_year": need if need is not None else T + 1, "beyond_study_period": need is None})
        for k, v in st.items():
            if k.startswith("STAGED"):
                fy = v["bess_last_year"] + 1
                rows.append({"growth": g, "strategy": k, "need_year": v["need_year"], "bess_last_year": v["bess_last_year"],
                             "deferral_years": v["deferral_years"], "feasible_at_need": v["feasible_at_need"],
                             "feeder_needed_year": min(fy, T + 1), "beyond_study_period": fy > T})
    return pd.DataFrame(rows)


def two_way(eng, kind1, vals1, kind2, vals2, fn=delta_metric):
    rows = []
    for a in vals1:
        for c in vals2:
            factors, overrides, growth, dev, f14 = {}, {}, None, 1.0, None
            for kind, v in ((kind1, a), (kind2, c)):
                if kind.startswith("factor:"):
                    factors[kind[7:]] = v
                elif kind.startswith("override:"):
                    overrides[kind[9:]] = v
                elif kind == "growth":
                    growth = v
            st, _, _ = eng.run(factors, overrides, growth, dev)
            rows.append({"x": a, "y": c, "value": fn(st)})
    return pd.DataFrame(rows).pivot(index="y", columns="x", values="value")


# ------------------------------------------------------------------ Monte Carlo
def monte_carlo(eng, econ):
    mc = econ["monte_carlo"]
    if not mc.get("enabled"):
        return None
    rng = np.random.default_rng(mc["seed"])
    groups = ["OH", "EQ", "UG", "SUB", "BESS", "LAB"]
    lib = eng.lib
    # group triangular multipliers from the library's low/base/high (base-weighted mean ratio per group)
    tri = {}
    for g in groups:
        sub = lib[(lib.group == g) & (lib.base > 0) & ~lib.unit.isin(["factor", "% of BESS equipment"])]
        lo = float((sub.low / sub.base).mean())
        hi = float((sub.high / sub.base).mean())
        tri[g] = (min(lo, 1.0), 1.0, max(hi, 1.0))
    cont = econ["estimate"]["contingency_pct"]
    c_tri = (cont["low"] / cont["base"], 1.0, cont["high"] / cont["base"])
    # pre-compute linear sensitivities: PV is linear in each group factor -> evaluate unit responses
    base_st, _, _ = eng.run()
    keys = ["ALT-C"] + [k for k in base_st if k.startswith("STAGED")]
    base_pv = np.array([base_st[k]["PV"] for k in keys])
    resp = {}
    for g in groups + ["contingency"]:
        f = {"contingency": 2.0} if g == "contingency" else {f"group:{g}": 2.0}
        st, _, _ = eng.run(f)
        resp[g] = np.array([st[k]["PV"] for k in keys]) - base_pv   # PV change for +100 % on the group
    n = mc["n"]
    draws = {g: rng.triangular(*tri[g], size=n) for g in groups}
    draws["contingency"] = rng.triangular(*c_tri, size=n)
    pv = np.tile(base_pv, (n, 1)).astype(float)
    for g in groups + ["contingency"]:
        pv += np.outer(draws[g] - 1.0, resp[g])
    df = pd.DataFrame(pv, columns=keys)
    staged = [k for k in keys if k.startswith("STAGED") and base_st[k]["feasible_at_need"]]
    best_staged_draw = df[staged].min(axis=1)
    out = {"n": n, "seed": mc["seed"], "triangular_by_group": tri, "contingency_triangular": c_tri,
           "method": "triangular group multipliers on the base estimate; PV response linear in each group multiplier (first-order: costs enter PV linearly; the contingency x group cross-term is neglected); groups independent, items within a group fully correlated",
           "percentiles": {k: {p: float(np.percentile(df[k], p)) for p in (10, 50, 90)} for k in keys},
           "P_ALTC_lower_than_best_staged": float((df["ALT-C"] < best_staged_draw).mean()),
           "samples_csv": df}
    return out


# ------------------------------------------------------------------ MCDA
RUBRIC = {
    "reliability": "10 = no dependence on a single non-redundant device; 7 = conditional on BESS availability (PCS N-1 OK) then firm; 0 = infeasible",
    "capacity_expansion": "remaining firm capacity serving the development area at year 10 (MW), min-max normalised",
    "construction_disruption": "km of new overhead line in road allowances over the study period (+0.3 km-equivalent for a BESS site), min-max inverted",
    "delivery_risk": "10 = equipment and approvals on standard utility paths; reduced for long-lead items, TS position dependency, BESS regulatory/ownership novelty",
}


def mcda(st, feas, econ, b, fc):
    fs = feas.set_index("strategy")
    keys = [k for k in st if fs.loc[k, "status"] != "INFEASIBLE"]
    lim = CFG.planning_limit_A(b, "F-12")
    kv = b["system"]["v_nominal_kV"]
    y10 = fc.set_index("year").loc[10]
    raw = {}
    for k in keys:
        v = st[k]
        if k == "ALT-C":
            cap_mw = math.sqrt(3) * kv * ((lim - y10.ALTC_F12_I_head_A) + (lim - y10.ALTC_F14_I_head_A)) * 0.95 / 1000
            rel, km_new, risk = 10, econ["feeder"]["route_length_km"]["base"], 6
        else:
            cap_mw = math.sqrt(3) * kv * max(0, (lim - y10.F12_F12_I_head_A) + 20.03 * (v["P"] - econ["bess"]["pcs_block_MW"])) * 0.95 / 1000
            # the staged option builds the same F-14 later PLUS a BESS site -> disruption is not lower
            rel, km_new, risk = 7, 0.3 + (econ["feeder"]["route_length_km"]["base"] if v["feeder_year"] else 0), 5
        raw[k] = {"lifecycle_cost": v["PV"], "initial_capex": v["initial_capex"], "capacity_expansion": cap_mw,
                  "reliability": rel, "construction_disruption": km_new, "delivery_risk": risk}
    R = pd.DataFrame(raw).T
    S = pd.DataFrame(index=R.index)
    for c, better in (("lifecycle_cost", "low"), ("initial_capex", "low"), ("capacity_expansion", "high"),
                      ("construction_disruption", "low")):
        lo, hi = R[c].min(), R[c].max()
        n = (R[c] - lo) / (hi - lo) if hi > lo else R[c] * 0 + 1
        S[c] = 10 * (1 - n) if better == "low" else 10 * n
    S["reliability"] = R["reliability"]
    S["delivery_risk"] = R["delivery_risk"]
    res = []
    for prof, w in econ["mcda"]["profiles"].items():
        assert abs(sum(w.values()) - 1) < 1e-9, f"weights for {prof} must sum to 1"
        score = sum(S[c] * w[c] for c in w)
        for k in S.index:
            res.append({"profile": prof, "strategy": k, "score": float(score[k])})
    out = pd.DataFrame(res)
    out["rank"] = out.groupby("profile").score.rank(ascending=False, method="min").astype(int)
    return R, S, out
