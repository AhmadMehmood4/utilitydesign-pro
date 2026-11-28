"""BESS feasibility screening for ALT-B (peak-shaving to defer F-12 reinforcement).

Quasi-static hourly power flow (pandapower) with a rule-based dispatch:
* DISCHARGE when the F-12 head current exceeds the shave target
  (shave_target_pct_of_limit x planning limit), limited by power rating and
  available energy above soc_min.
* CHARGE only while the head current, INCLUDING the charging load, stays
  below charge_ceiling_pct_of_limit x planning limit; limited by power rating
  and headroom below soc_max. Charging power is reduced iteratively until
  the ceiling is respected.
* PV-surplus absorption on PV days (reverse flow at SP).
Round-trip efficiency is split equally between charge and discharge
(sqrt(eta_rt) each way).

The study answers 'does the battery give enough operating margin?' across
consecutive peak days, an outage, degradation and growth sensitivities.
It does not evaluate economics (Phase 3) or battery chemistry/thermal limits.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace

import pandas as pd
import pandapower as pp

from . import config as CFG
from .network import Scenario, build, feeder_results, development_balance


@dataclass(frozen=True)
class BessCase:
    case_id: str
    description: str
    p_MW: float
    e_MWh: float
    available: bool = True
    days: int = 1
    growth_annual: float | None = None
    soc0: float = 0.95


def _hour_net(b, prof, season, h, growth, p_bess, pv_mw):
    res, com, ev, ex = (prof[season][k][h] for k in ("residential", "commercial", "ev_hub", "existing"))
    s = Scenario(f"{season} h{h}", existing_scale=growth * ex, buildout=True, pv_mw=pv_mw, bess_mw=p_bess)
    net = build(s, b)
    for i, ld in net.load.iterrows():
        nm = ld["name"]
        f = res if "residential" in nm else ev if "EV_HUB" in nm else com if ("PLAZA" in nm or "SCHOOL" in nm) else 1.0
        net.load.at[i, "p_mw"] *= f
        net.load.at[i, "q_mvar"] *= f
    pp.runpp(net, numba=False)
    return net


def _head(net, b):
    return next(r for r in feeder_results(net, b) if r["feeder"] == "F-12")


# Phase 3 correction D: memoised hourly evaluation.  An hour is fully defined by
# (season, hour, growth, BESS set-point, PV); repeated peak days and the sizing grid
# re-solve identical hours, so results are cached.  Results are bit-identical to an
# uncached run (same inputs -> same deterministic power flow); the cache only avoids
# rebuilding/solving the same network again.
_CACHE: dict = {}
STATS = {"solved": 0, "cached": 0}


def _eval(b, prof, season, h, growth, p_bess, pv_mw):
    key = (id(b), id(prof), season, h, round(growth, 12), round(p_bess, 12), round(pv_mw, 12))
    hit = _CACHE.get(key)
    if hit is not None:
        STATS["cached"] += 1
        return hit
    net = _hour_net(b, prof, season, h, growth, p_bess, pv_mw)
    out = (_head(net, b), development_balance(net))
    _CACHE[key] = out
    STATS["solved"] += 1
    return out


def clear_cache():
    _CACHE.clear()
    STATS.update(solved=0, cached=0)


def simulate(b: dict, prof: dict, case: BessCase, season: str = "winter") -> pd.DataFrame:
    bb = b["der"]["BESS"]
    st = b["bess_study"]
    eta = math.sqrt(bb["eta_rt"])
    lim = CFG.planning_limit_A(b, "F-12")
    target = st["shave_target_pct_of_limit"] / 100 * lim
    ceiling = st["charge_ceiling_pct_of_limit"] / 100 * lim
    growth = CFG.growth_factor(b, case.growth_annual)
    soc = case.soc0
    E = case.e_MWh
    rows = []
    a_per_mw = 1000 / (math.sqrt(3) * b["system"]["v_nominal_kV"] * 0.95)   # approx A per MW at head
    for day in range(case.days):
        for h in range(24):
            pv = prof[season]["pv"][h] * b["der"]["PV"]["ac_MW"] if season != "winter" else 0.0
            f0, dev0 = _eval(b, prof, season, h, growth, 0.0, pv)
            p_b, mode = 0.0, "idle"
            if case.available and E > 0:
                e_avail = max(0.0, (soc - bb["soc_min"]) * E * eta)          # MWh deliverable in 1 h
                e_room = max(0.0, (bb["soc_max"] - soc) * E / eta)           # MWh absorbable in 1 h
                if f0["I_head_A"] > target:
                    need = (f0["I_head_A"] - target) / a_per_mw
                    p_b, mode = min(case.p_MW, need * 1.05, e_avail), "shave"
                elif dev0.get("P_dev_import_MW", 1) < 0:
                    p_b, mode = -min(case.p_MW, -dev0["P_dev_import_MW"], e_room), "absorb PV"
                elif f0["I_head_A"] < ceiling and soc < bb["soc_max"]:
                    head_room = (ceiling - f0["I_head_A"]) / a_per_mw
                    p_b, mode = -min(case.p_MW, head_room, e_room), "charge"
            f1, dev1 = _eval(b, prof, season, h, growth, p_b, pv) if p_b else (f0, dev0)
            # enforce the charge ceiling exactly (approximation above may overshoot)
            it = 0
            while mode == "charge" and f1["I_head_A"] > ceiling and it < 5 and abs(p_b) > 1e-3:
                p_b *= 0.8
                f1, dev1 = _eval(b, prof, season, h, growth, p_b, pv)
                it += 1
            soc -= (p_b / eta if p_b > 0 else p_b * eta) / E if E else 0
            rows.append({"case_id": case.case_id, "season": season, "day": day + 1, "hour": h, "mode": mode,
                         "bess_discharge_MW": p_b, "soc_end": soc, "pv_MW": pv,
                         "I_head_noBESS_A": f0["I_head_A"], "I_head_A": f1["I_head_A"],
                         "planning_limit_A": lim, "margin_A": lim - f1["I_head_A"],
                         "P_dev_import_noBESS_MW": dev0.get("P_dev_import_MW"),
                         "P_dev_import_MW": dev1.get("P_dev_import_MW"),
                         "V_min_pu": f1["V_min_pu"]})
    return pd.DataFrame(rows)


def cases_from_basis(b: dict) -> list[BessCase]:
    bb, st = b["der"]["BESS"], b["bess_study"]
    base = BessCase("B0", "Base: rated BESS, single design peak day", bb["p_MW"], bb["e_MWh"])
    return [
        base,
        replace(base, case_id="B1", description=f"{st['consecutive_peak_days']} consecutive design peak days",
                days=st["consecutive_peak_days"]),
        replace(base, case_id="B2", description="BESS unavailable (outage / maintenance) on peak day",
                available=False),
        replace(base, case_id="B3", description=f"Energy faded to {st['degraded_energy_pct']:.0f}% (end-of-life proxy), consecutive days",
                e_MWh=bb["e_MWh"] * st["degraded_energy_pct"] / 100, days=st["consecutive_peak_days"]),
        replace(base, case_id="B4", description=f"Power limited to {st['reduced_power_MW']} MW (one PCS out)",
                p_MW=st["reduced_power_MW"]),
        replace(base, case_id="B5", description=f"Higher existing-load growth ({100*st['high_growth_annual']:.1f}%/yr), consecutive days",
                growth_annual=st["high_growth_annual"], days=st["consecutive_peak_days"]),
        replace(base, case_id="B6", description="Start of day at 50% SOC (missed overnight charge)", soc0=0.5),
    ]


def summarise(df: pd.DataFrame, case: BessCase, b: dict) -> dict:
    bb = b["der"]["BESS"]
    over = df[df.I_head_A > df.planning_limit_A + 1e-6]
    return {"case_id": case.case_id, "description": case.description, "p_MW": case.p_MW, "e_MWh": case.e_MWh,
            "available": case.available, "days": case.days,
            "peak_I_noBESS_A": df.I_head_noBESS_A.max(), "peak_I_A": df.I_head_A.max(),
            "planning_limit_A": df.planning_limit_A.iloc[0],
            "worst_margin_A": df.margin_A.min(),
            "worst_margin_pct": 100 * df.margin_A.min() / df.planning_limit_A.iloc[0],
            "hours_over_limit": int(len(over)), "hours_over_limit_noBESS": int((df.I_head_noBESS_A > df.planning_limit_A).sum()),
            "min_soc": df.soc_end.min(), "soc_at_end": df.soc_end.iloc[-1],
            "soc_floor_reached": bool(df.soc_end.min() <= bb["soc_min"] + 1e-3),
            "discharged_MWh": df.bess_discharge_MW.clip(lower=0).sum(),
            "charged_MWh": -df.bess_discharge_MW.clip(upper=0).sum()}


def run_all(b: dict, prof: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    hourly, summ = [], []
    for c in cases_from_basis(b):
        df = simulate(b, prof, c)
        hourly.append(df)
        summ.append(summarise(df, c, b))
    return pd.concat(hourly, ignore_index=True), pd.DataFrame(summ)


def minimum_size(b: dict, prof: dict, days: int = 5) -> pd.DataFrame:
    """Smallest power/energy pair (from a coarse grid) that keeps the head
    current within the planning limit for `days` consecutive peak days."""
    rows = []
    for p in (0.25, 0.5, 0.75, 1.0):
        for e in (0.5, 1.0, 2.0, 4.0):
            c = BessCase(f"P{p}E{e}", "sizing grid", p, e, days=days)
            df = simulate(b, prof, c)
            rows.append({"p_MW": p, "e_MWh": e, "hours_over_limit": int((df.I_head_A > df.planning_limit_A + 1e-6).sum()),
                         "worst_margin_A": df.margin_A.min(), "min_soc": df.soc_end.min()})
    return pd.DataFrame(rows)
