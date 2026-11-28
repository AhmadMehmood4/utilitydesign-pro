"""BESS requirement / design space, alternative strategies and lifecycle cash flows.

Conventions (also stated in WB2 '02 Assumptions'):
* REAL terms, CAD at the 2026-Q4 price base; real discount rate r; cash flow in analysis
  year t (t = 0 .. T) discounted by DF_t = 1/(1+r)^t, so year-0 capital is undiscounted.
  (Excel's NPV() treats its first value as t=1; the workbooks therefore use SUMPRODUCT with
  an explicit DF column.)
* Capital for a reinforcement is spent in the year BEFORE it is needed (lead =
  timing.capex_lead_years_before_need), the asset is in service from the need year.
* Residual value at T: straight-line remaining life fraction x capital (real).
* Nominal view: flows x (1+i)^t discounted at (1+r)(1+i)-1 gives the same PV (checked).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .. import config as CFG


_NOTED: set = set()


def _table(name, out_root=None):
    """Stage-1 table from the active output root; a --quick experiment has no BESS tables, so the
    baseline BESS study tables are used (BESS hourly shape / sizing grid do not depend on the OH
    mechanical parameters) - reported in the run log."""
    p = (out_root or CFG.OUT_ROOT) / "outputs" / "tables" / name
    if not p.exists():
        p = CFG.ROOT / "outputs" / "tables" / name
        if name not in _NOTED:
            _NOTED.add(name)
            print(f"        - note: {name} not in this output root (quick build); using baseline copy", flush=True)
    return pd.read_csv(p)


# ------------------------------------------------------------------ BESS engineering requirement
def k_A_per_MW(b, out_root=None) -> float:
    """Feeder-head current reduction per MW of BESS discharge, from the solved S2 / S3 scenarios."""
    f = _table("p2_feeders.csv", out_root)
    f12 = f[f.feeder == "F-12"].set_index("scenario_id").I_head_A
    return float((f12["S2"] - f12["S3"]) / b["der"]["BESS"]["p_MW"])


def hourly_shape(out_root=None):
    h = _table("p2_bess_hourly.csv", out_root)
    d = h[(h.case_id == "B0") & (h.day == 1)].sort_values("hour").I_head_noBESS_A.to_numpy()
    return d / d.max(), float(d.max())


def day_requirement(i_h, limit, k, b, margin_A=0.0):
    """Daily BESS duty for an hourly head-current profile i_h (A)."""
    bb, st = b["der"]["BESS"], b["bess_study"]
    eta = bb["eta_rt"]
    tgt = limit - margin_A
    exc = np.clip(i_h - tgt, 0, None) / k                   # MW needed each hour
    p_req = float(exc.max())
    e_dis = float(exc.sum())                                 # MWh delivered (1-h steps)
    e_name = e_dis / (math.sqrt(eta) * (bb["soc_max"] - bb["soc_min"]))
    ceiling = st["charge_ceiling_pct_of_limit"] / 100 * limit
    headroom = float(np.clip(ceiling - i_h, 0, None).sum() / k)   # MWh that could be charged below the ceiling
    return {"P_req_MW": p_req, "E_dis_MWh": e_dis, "E_nameplate_req_MWh": e_name,
            "charge_needed_MWh": e_dis / eta, "charge_headroom_MWh": headroom, "hours_over": int((exc > 0).sum())}


def requirement_table(fc: pd.DataFrame, b, econ, out_root=None) -> pd.DataFrame:
    shape, _ = hourly_shape(out_root)
    k = k_A_per_MW(b, out_root)
    lim = CFG.planning_limit_A(b, "F-12")
    rows = []
    for r in fc.itertuples():
        i_h = shape * r.F12_F12_I_head_A   # design-day shape scaled to the static planning peak (conservative)
        rows.append({"year": r.year, "I_peak_A": r.F12_F12_I_head_A, **day_requirement(i_h, lim, k, b, econ["bess"]["dispatch_margin_A"])})
    return pd.DataFrame(rows)


def candidate_years(req: pd.DataFrame, p, e, econ, b, augmentation=True, need_year=None):
    """Per-year gate results for one BESS size. Returns DataFrame and the last year the
    MANDATORY gates (N-1 PCS block, energy, recharge) are met."""
    bb = b["der"]["BESS"]
    blk = econ["bess"]["pcs_block_MW"]
    deg = econ["bess"]["degradation_no_augmentation_pct_per_year"] / 100
    start = need_year if need_year is not None else int(req[req.P_req_MW > 0].year.min())
    rows = []
    for r in req.itertuples():
        age = max(0, r.year - start)
        e_eff = e * (1.0 if augmentation else max(0.0, 1 - deg * age))
        p_n1 = max(0.0, p - blk)
        ok_n0 = (p >= r.P_req_MW - 1e-9) and (e_eff >= r.E_nameplate_req_MWh - 1e-9)
        # one PCS block out: power reduces, energy still available through the remaining blocks
        ok_n1 = (p_n1 >= r.P_req_MW - 1e-9) and (e_eff >= r.E_nameplate_req_MWh - 1e-9)
        ok_chg = r.charge_headroom_MWh >= r.charge_needed_MWh - 1e-9 and p >= r.charge_needed_MWh / max(1, 24 - r.hours_over) - 1e-9
        rows.append({"year": r.year, "P_MW": p, "E_MWh": e, "E_effective_MWh": e_eff, "P_req_MW": r.P_req_MW,
                     "E_req_MWh": r.E_nameplate_req_MWh, "pass_N0": ok_n0, "pass_N1_PCS": ok_n1, "pass_recharge": ok_chg,
                     "pass_mandatory": ok_n1 and ok_chg})
    d = pd.DataFrame(rows)
    after = d[d.year >= start]
    fail = after[~after.pass_mandatory]
    last = (int(fail.year.min()) - 1) if len(fail) else int(d.year.max())
    return d, start, last


def validate_against_simulation(b, econ, out_root=None) -> pd.DataFrame:
    """Analytic gate (N-0, single design day) vs the quasi-static hourly power-flow sizing grid
    (p2_bess_sizing_grid.csv, year 10).  Same design-day profile as the simulation."""
    shape, peak = hourly_shape(out_root)
    k = k_A_per_MW(b, out_root)
    lim = CFG.planning_limit_A(b, "F-12")
    req = day_requirement(shape * peak, lim, k, b, econ["bess"]["dispatch_margin_A"])
    g = _table("p2_bess_sizing_grid.csv", out_root)
    rows = []
    for r in g.itertuples():
        e_use_ok = r.e_MWh >= req["E_nameplate_req_MWh"] - 1e-9
        ana = (r.p_MW >= req["P_req_MW"] - 1e-9) and e_use_ok
        sim = r.hours_over_limit == 0
        rows.append({"p_MW": r.p_MW, "e_MWh": r.e_MWh, "analytic_pass": ana, "simulation_pass": sim,
                     "agree": ana == sim, "sim_worst_margin_A": r.worst_margin_A})
    out = pd.DataFrame(rows)
    out.attrs.update(req)
    out.attrs["k_A_per_MW"] = k
    return out


# ------------------------------------------------------------------ cash flows
def df_factor(r, t):
    return 1.0 / (1 + r) ** t


def crf(r, n):
    return r / (1 - (1 + r) ** -n) if r > 0 else 1.0 / n


def loss_cost_series(fc, cols, econ, price=None, lf=None):
    lf = lf if lf is not None else econ["losses"]["load_factor"]
    llf = 0.3 * lf + 0.7 * lf ** 2
    price = price if price is not None else econ["losses"]["energy_price_CAD_per_MWh"]
    kw = sum(fc[c] for c in cols)
    mwh = kw * 8760 * llf / 1000
    return mwh * price, mwh


def strategies(fc, req, capex, econ, b, cand_capex: dict, overrides: dict | None = None) -> dict:
    """Build annual real cash flows for every strategy.  capex: dict from model.alt_capex at one
    level; cand_capex: {(P,E): {'total':..., 'equipment':...}} for BESS sizes."""
    o = overrides or {}
    fin, bes, fdr = econ["financial"], econ["bess"], econ["feeder"]
    T = int(o.get("T", fin["study_period_years"]))
    r = o.get("r", fin["real_discount_rate"])
    years = np.arange(0, T + 1)
    fcT = fc.set_index("year").reindex(years).ffill().reset_index()
    lim = CFG.planning_limit_A(b, "F-12") * o.get("limit_factor", 1.0)
    need = next((int(y) for y, i in zip(fcT.year, fcT.F12_F12_I_head_A) if i > lim + 1e-9), None)
    lead = econ["timing"]["capex_lead_years_before_need"]
    price = o.get("energy_price", econ["losses"]["energy_price_CAD_per_MWh"])
    loss12, mwh12 = loss_cost_series(fcT, ["F12_F12_losses_kW"], econ, price)
    lossC, mwhC = loss_cost_series(fcT, ["ALTC_F12_losses_kW", "ALTC_F14_losses_kW"], econ, price)
    c_life, f_life = econ["common"]["service_life_years"], fdr["service_life_years"]

    def base_frame():
        d = pd.DataFrame({"year": years, "calendar_year": years + fin["analysis_start_year"]})
        for c in ("capex_common", "capex_alt", "capex_bess", "capex_feeder", "om_common", "om_alt", "replacement",
                  "losses", "residual", "decommissioning"):
            d[c] = 0.0
        d.loc[d.year == econ["timing"]["common_capex_year"], "capex_common"] += capex["common_initial"]
        d.loc[d.year == econ["timing"]["future_phase2_year"], "capex_common"] += capex["common_future"]
        cum = d.capex_common.cumsum().shift(1, fill_value=0)
        d["om_common"] = cum * econ["common"]["om_pct_of_capex"]
        # residual of common assets
        rem0 = max(0, (c_life - T) / c_life)
        rem5 = max(0, (c_life - (T - econ["timing"]["future_phase2_year"])) / c_life)
        d.loc[d.year == T, "residual"] -= capex["common_initial"] * rem0 + capex["common_future"] * rem5
        d["losses"] = loss12.values
        return d

    def add_feeder(d, t_cap):
        cap = capex["ALT-C"] * o.get("feeder_factor", 1.0)
        if t_cap > T:
            return d
        d.loc[d.year == t_cap, "capex_feeder"] += cap
        d.loc[d.year > t_cap, "om_alt"] += cap * fdr["om_pct_of_capex"]
        d.loc[d.year > t_cap, "losses"] = lossC.values[d.year > t_cap]
        d.loc[d.year == T, "residual"] -= cap * max(0, (f_life - (T - t_cap)) / f_life)
        return d

    out = {}
    d = base_frame()
    out["REF"] = {"label": "No reinforcement (reference)", "cf": d, "need_year": need}
    out["ALT-A"] = {"label": "ALT-A extend F-12 (336.4 trunk)", "cf": base_frame(), "need_year": need}
    d = base_frame()
    d.loc[d.year == 0, "capex_alt"] += capex["ALT-A2"]
    d.loc[d.year > 0, "om_alt"] += capex["ALT-A2"] * econ["common"]["om_pct_of_capex"]
    out["ALT-A2"] = {"label": "ALT-A2 extend F-12 (477 trunk)", "cf": d, "need_year": need}
    if need is not None:
        tC = need - lead
        out["ALT-C"] = {"label": "ALT-C new dedicated feeder F-14 (in service at need year)",
                        "cf": add_feeder(base_frame(), tC), "need_year": need, "feeder_year": tC + lead}
        for (p, e), cc in cand_capex.items():
            dct, start, last = candidate_years(req, p, e, econ, b, augmentation=o.get("augmentation", bes["fom_includes_augmentation"]), need_year=need)
            key = f"BESS {p:g}/{e:g}"
            d = base_frame()
            tB = need - lead
            capB = cc["total"] * o.get("bess_factor", 1.0)
            eq = cc["equipment"] * o.get("bess_factor", 1.0)
            feasible_at_need = last >= need
            fy = last + 1                                # feeder needed in this year
            ret = min(fy, T + 1)                         # BESS retirement year (in service until fy-1)
            d.loc[d.year == tB, "capex_bess"] += capB
            inserv = (d.year > tB) & (d.year < ret)
            d.loc[inserv, "om_alt"] += cc["power_capex"] * o.get("bess_factor", 1.0) * bes["fom_pct_of_power_capex"] * o.get("bess_om_factor", 1.0)
            aux_mwh = bes["aux_load_kW_per_MWh"] * e * 8760 / 1000
            rt_mwh = req.set_index("year").E_dis_MWh.reindex(years).fillna(0).values * (1 / b["der"]["BESS"]["eta_rt"] - 1) * bes["peak_days_per_year"]
            d.loc[inserv, "losses"] += (aux_mwh + rt_mwh[inserv.values]) * price
            life = int(o.get("bess_life", bes["calendar_life_years"]))
            # replacement if still in service at end of calendar life
            t_rep = tB + life
            if t_rep < ret - 1 and t_rep <= T:
                d.loc[d.year == t_rep, "replacement"] += eq * (1 + o.get("rep_change", bes["replacement_real_cost_change_per_year"])) ** t_rep
            if ret <= T:   # retire and redeploy / resell
                age = (ret - tB - 1) % life
                d.loc[d.year == ret, "residual"] -= eq * max(0, 1 - age / life) * o.get("redeploy", bes["residual_redeploy_factor"])
                d.loc[d.year == ret, "decommissioning"] += eq * bes["decommissioning_pct"]
                d = add_feeder(d, fy - lead)
            else:
                age = (T - tB) % life
                d.loc[d.year == T, "residual"] -= eq * max(0, 1 - age / life)
            out[f"STAGED {key}"] = {"label": f"Staged: BESS {p:g} MW/{e:g} MWh at need year, then F-14 in {fy + fin['analysis_start_year']}"
                                    if fy <= T else f"BESS {p:g} MW/{e:g} MWh (feeder beyond study period)",
                                    "cf": d, "need_year": need, "bess_last_year": last, "feeder_year": fy if fy <= T else None,
                                    "feasible_at_need": feasible_at_need, "deferral_years": max(0, last - need + 1), "gates": dct,
                                    "P": p, "E": e}
    for k_, v in out.items():
        d = v["cf"]
        d["total"] = d[["capex_common", "capex_alt", "capex_bess", "capex_feeder", "om_common", "om_alt", "replacement",
                        "losses", "residual", "decommissioning"]].sum(axis=1)
        d["DF"] = [df_factor(r, t) for t in d.year]
        d["PV"] = d.total * d.DF
        v["PV"] = float(d.PV.sum())
        v["EAC"] = v["PV"] * crf(r, T)
        v["PV_components"] = {c: float((d[c] * d.DF).sum()) for c in ("capex_common", "capex_alt", "capex_bess", "capex_feeder",
                                                                       "om_common", "om_alt", "replacement", "losses", "residual", "decommissioning")}
        v["initial_capex"] = float(d.loc[d.year <= (need or 0), ["capex_common", "capex_alt", "capex_bess", "capex_feeder"]].sum().sum())
    return out


def nominal_check(cf: pd.DataFrame, r, i):
    rn = (1 + r) * (1 + i) - 1
    pv_nom = float(sum(v * (1 + i) ** t / (1 + rn) ** t for t, v in zip(cf.year, cf.total)))
    return pv_nom
