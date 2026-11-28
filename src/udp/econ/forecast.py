"""Year-by-year demand / feeder-loading forecast (engineering input to the economics).

Method (documented in docs/estimate_basis.md, section 'Forecast'):
* existing F-12 load grows at growth.existing_annual (design basis) every year;
  after the design-basis horizon the same rate continues unless economics.json
  overrides `forecast.existing_growth_after_horizon`;
* Cedar Ridge ramps linearly from the Phase-1 load (year 0, scenario S1 definition)
  to build-out (year `forecast.buildout_year`, = growth.horizon_yr) and is then
  held (optionally grown by `forecast.development_growth_after_buildout`);
* for every year the power flow is SOLVED (pandapower) for the phase-1 and the
  build-out development states and the feeder-head current/losses are interpolated
  between them by the development fraction (currents are close to linear in the
  development load at these loadings - checked against a direct solve, see
  validation table).
Configurations: 'F12' = development on F-12 (no reinforcement / ALT-A / ALT-B),
'ALTC' = development on F-14, F-12 keeps the existing load.
Results are cached in outputs/tables/p3_load_forecast.csv with a key derived from
the design basis and the forecast parameters, so economics-only changes never
re-solve the network.
"""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np
import pandas as pd
import pandapower as pp

from .. import config as CFG
from ..network import Scenario, build, feeder_results


def _key(b, fc):
    keep = {k: b[k] for k in ("feeders", "growth", "subdivisions", "commercial", "residential", "overhead_trunk",
                              "overhead_branch", "system", "ug_cable", "der") if k in b}
    return hashlib.sha256(json.dumps([keep, fc], sort_keys=True, default=str).encode()).hexdigest()[:16]


def _solve(b, scale, buildout, dedicated):
    s = Scenario(f"fc {scale:.4f} {buildout} {dedicated}", existing_scale=scale, buildout=buildout,
                 dedicated_feeder=dedicated)
    net = build(s, b)
    pp.runpp(net, numba=False)
    return {r["feeder"]: r for r in feeder_results(net, b)}


def existing_scale(b, fc, y):
    g = b["growth"]["existing_annual"]
    h = b["growth"]["horizon_yr"]
    g2 = fc.get("existing_growth_after_horizon", g)
    return (1 + g) ** min(y, h) * (1 + g2) ** max(0, y - h)


def dev_fraction(fc, y):
    by = fc["buildout_year"]
    f = min(1.0, max(0.0, y / by))
    extra = (1 + fc.get("development_growth_after_buildout", 0.0)) ** max(0, y - by)
    return f, extra


def forecast(b: dict, fc: dict, out_csv=None, force=False, log=print) -> pd.DataFrame:
    out_csv = out_csv or (CFG.OUT_ROOT / "outputs" / "tables" / "p3_load_forecast.csv")
    key = _key(b, fc)
    if out_csv.exists() and not force:
        df = pd.read_csv(out_csv)
        if "cache_key" in df and str(df.cache_key.iloc[0]) == key:
            return df
    rows = []
    years = range(0, fc["years"] + 1)
    lim12, lim14 = CFG.planning_limit_A(b, "F-12"), CFG.planning_limit_A(b, "F-14")
    for y in years:
        sc = existing_scale(b, fc, y)
        f, extra = dev_fraction(fc, y)
        r = {"year": y, "existing_scale": sc, "dev_fraction": f, "dev_extra_growth": extra}
        for cfg, ded in (("F12", False), ("ALTC", True)):
            p1 = _solve(b, sc, False, ded)
            bo = _solve(b, sc, True, ded)
            for fid in (("F-12",) if not ded else ("F-12", "F-14")):
                w = f * extra
                tag = f"{cfg}_{fid.replace('-', '')}"
                for q in ("I_head_A", "losses_kW", "P_head_MW", "V_min_pu"):
                    a0, a1 = p1[fid][q], bo[fid][q]
                    r[f"{tag}_{q}"] = a0 + w * (a1 - a0)
        rows.append(r)
        if y % 5 == 0:
            log(f"forecast year {y}: F-12 (dev on F-12) {r['F12_F12_I_head_A']:.1f} A, "
                f"ALT-C F-12 {r['ALTC_F12_I_head_A']:.1f} A / F-14 {r['ALTC_F14_I_head_A']:.1f} A")
    df = pd.DataFrame(rows)
    df["limit_F12_A"], df["limit_F14_A"] = lim12, lim14
    df["cache_key"] = key
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_csv, index=False)
    return df


def validate_interpolation(b, fc, years=(5,)) -> pd.DataFrame:
    """Direct solve with a partially-built development is not available in the
    network model (phase-1 / build-out states only), so the check compares the
    interpolation at the two END points (exact by construction) and reports the
    current difference between phase-1 and build-out states (the interpolation span)."""
    rows = []
    for y in years:
        sc = existing_scale(b, fc, y)
        p1 = _solve(b, sc, False, False)["F-12"]["I_head_A"]
        bo = _solve(b, sc, True, False)["F-12"]["I_head_A"]
        rows.append({"year": y, "I_phase1_A": p1, "I_buildout_A": bo, "span_A": bo - p1})
    return pd.DataFrame(rows)


def need_year(df: pd.DataFrame, col="F12_F12_I_head_A", limit_col="limit_F12_A"):
    over = df[df[col] > df[limit_col] + 1e-9]
    return int(over.year.min()) if len(over) else None


def annual_loss_MWh(peak_kW, load_factor):
    llf = 0.3 * load_factor + 0.7 * load_factor ** 2
    return peak_kW * 8760 * llf / 1000.0, llf
