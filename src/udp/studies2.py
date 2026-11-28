"""Phase 2 engineering study runner.

    python -m udp.studies2            # full run (incl. ~4 min BESS study)
    python -m udp.studies2 --quick    # skips the multi-day BESS study

Writes:
  outputs/tables/p2_*.csv            scenario, feeder, bus, branch, transformer,
                                     short-circuit, mechanical, BESS results
  outputs/phase2_results.json        machine-readable summary (valid JSON, no NaN)
  outputs/figures/p2_*.png           engineering figures
All quantities use the sign conventions documented in udp.network.
"""
from __future__ import annotations

import argparse
import json
import time
import math
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pandapower as pp
import pandapower.shortcircuit as scm

from . import assets as A
from . import bess as BESS
from . import config as CFG
from . import progress as PR
from . import mechanics as M
from .network import (Scenario, build, development_balance, feeder_results, scenarios_from_basis,
                      summarize)

warnings.filterwarnings("ignore")
ROOT = CFG.ROOT
OUT = CFG.OUT_ROOT / "outputs"
T, F = OUT / "tables", OUT / "figures"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]
CRIT, INK, INK2, GRID = "#dc3c3d", "#1f1f1f", "#6b6b6b", "#e6e6e6"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": INK2,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "figure.dpi": 150, "savefig.bbox": "tight"})

# model element -> GIS / schedule identifier
BRANCH_ID = {"OH trunk SP-J1": "L-SP-J1", "OH trunk J1-J2": "L-J1-J2", "OH trunk J2-J3": "L-J2-J3",
             "OH trunk J3-J4": "L-J3-J4", "OH branch J2-J5": "L-J2-J5", "UG N1": "UG-N1", "UG N2": "UG-N2",
             "UG N3": "UG-N3", "UG N4": "UG-N4", "NEW feeder F-14 TS-SP": "F-14"}
BUS_ID = {"SP": "SP", "J1": "J1", "J2": "J2", "J3": "J3", "J4": "J4", "J5": "J5",
          "N1 load centre": "N1-LC", "N2 load centre": "N2-LC", "N3 load centre": "N3-LC", "N4 load centre": "N4-LC"}


def run_scenarios(b):
    feeders, devs, buses, branches, trafos, nets = [], [], [], [], [], {}
    scs = scenarios_from_basis(b)
    for k, sc in enumerate(scs, 1):
        PR.step(f"scenario {sc.sid} ({k}/{len(scs)})")
        net = build(sc, b)
        pp.runpp(net, numba=False)
        nets[sc.sid] = net
        for r in feeder_results(net, b):
            feeders.append({"scenario_id": sc.sid, **r})
        d = development_balance(net)
        s = summarize(net, b)
        devs.append({"scenario_id": sc.sid, "scenario": sc.name, **d,
                     "max_trafo_loading_pct": s["max_trafo_loading_pct"],
                     "mv_v_violation": s["mv_v_violation"], "total_losses_kW": s["losses_kW"]})
        for i, bus in net.bus.iterrows():
            if bus["name"] in BUS_ID:
                v = net.res_bus.vm_pu[i]
                buses.append({"scenario_id": sc.sid, "bus_id": BUS_ID[bus["name"]], "vm_pu": v,
                              "v_kV_LL": v * bus.vn_kv,
                              "v_violation": bool(v < b["system"]["mv_v_min_pu"] or v > b["system"]["mv_v_max_pu"])})
        for i, ln in net.line.iterrows():
            if ln["name"] in BRANCH_ID:
                rl = net.res_line.loc[i]
                branches.append({"scenario_id": sc.sid, "branch_id": BRANCH_ID[ln["name"]],
                                 "model_element": ln["name"], "I_A": rl.i_ka * 1000,
                                 "P_from_MW": rl.p_from_mw, "Q_from_Mvar": rl.q_from_mvar,
                                 "loading_pct_ampacity": rl.loading_percent, "losses_kW": rl.pl_mw * 1000,
                                 "overload": bool(rl.loading_percent > 100)})
        for i, tr in net.trafo.iterrows():
            rt = net.res_trafo.loc[i]
            trafos.append({"scenario_id": sc.sid, "tx_id": "TX-" + tr["name"][3:].replace("_", ""),
                           "sn_kVA": tr.sn_mva * 1000, "loading_pct": rt.loading_percent,
                           "P_hv_MW": rt.p_hv_mw, "losses_kW": rt.pl_mw * 1000,
                           "overload": bool(rt.loading_percent > 100)})
    return (pd.DataFrame(feeders), pd.DataFrame(devs), pd.DataFrame(buses), pd.DataFrame(branches),
            pd.DataFrame(trafos), nets)


def short_circuit(b):
    rows = []
    for sc in scenarios_from_basis(b):
        if sc.sid not in ("S2", "ALT-C"):
            continue
        net = build(sc, b)
        scm.calc_sc(net, case="max", fault="3ph", ip=True)
        for i, bus in net.bus.iterrows():
            if bus.vn_kv > 1 and (bus["name"] in BUS_ID or bus["name"].startswith("TS")):
                rows.append({"scenario_id": sc.sid, "bus_id": BUS_ID.get(bus["name"], "TS"),
                             "ikss_kA": net.res_bus_sc.ikss_ka[i], "ip_kA": net.res_bus_sc.ip_ka[i]})
    return pd.DataFrame(rows)


def phase1_comparison(b, feeders, devs):
    """Phase 1 baseline vs Phase 2 (same scenario definitions)."""
    p1 = json.loads((ROOT / "tests" / "baseline" / "phase1_baseline.json").read_text())["powerflow"]
    name_map = {"S0": "S0 Existing F-12 only", "S1": "S1 Phase 1 winter peak",
                "S2": "S2 Build-out winter peak (yr 10)", "S3": "S3 Build-out + BESS 1 MW peak-shave",
                "S4": "S4 Light load (30%) + PV 2 MW", "S5": "S5 Light load (30%) + PV 2 MW + BESS charging 1 MW",
                "ALT-A": "ALT-A Extend F-12, 336.4 Linnet trunk", "ALT-A2": "ALT-A2 Extend F-12, 477 Hawk trunk",
                "ALT-B": "ALT-B Extend F-12 + BESS peak-shave", "ALT-C": "ALT-C New dedicated feeder F-14"}
    rows = []
    for sid, p1name in name_map.items():
        f = feeders[(feeders.scenario_id == sid)]
        d = devs[devs.scenario_id == sid].iloc[0]
        rows.append({"scenario_id": sid, "I_max_head_P1_A": p1[p1name]["I_head_A"],
                     "I_max_head_P2_A": f.I_head_A.max(),
                     "delta_A": f.I_head_A.max() - p1[p1name]["I_head_A"],
                     "Vmin_P1_pu": p1[p1name]["V_min_pu"], "Vmin_P2_pu": f.V_min_pu.min(),
                     "losses_P1_kW": p1[p1name]["losses_kW"], "losses_P2_kW": d.total_losses_kW})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ figures
def fig_feeders(feeders, b):
    order = [s["id"] for s in b["scenarios"]]
    fig, ax = plt.subplots(figsize=(8.6, 3.6))
    x = np.arange(len(order))
    for k, (fid, col) in enumerate((("F-12", SERIES[0]), ("F-14", SERIES[1]))):
        vals = [feeders[(feeders.scenario_id == s) & (feeders.feeder == fid)].I_head_A.sum() or np.nan for s in order]
        ax.bar(x + (k - 0.5) * 0.36, vals, 0.34, color=col, label=f"{fid} head current")
    lim = CFG.planning_limit_A(b, "F-12")
    ax.axhline(lim, color=CRIT, lw=1, ls="--")
    ax.text(len(order) - 0.5, lim + 6, f"Assumed planning limit {lim:.1f} A (ASM-S05, not a breaker rating)",
            ha="right", fontsize=7.5, color=INK2)
    ax.set_xticks(x, order)
    ax.set_ylabel("Feeder head current at TS [A]")
    ax.set_ylim(0, 420)
    ax.set_title("Feeder head current by scenario (F-14 exists only in ALT-C)", loc="left", fontsize=10)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.savefig(F / "p2_fig01_feeder_loading.png")
    plt.close(fig)


def fig_bess(hourly, summ):
    fig, axes = plt.subplots(2, 1, figsize=(9, 5.4), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    ax = axes[0]
    lim = hourly.planning_limit_A.iloc[0]
    for cid, col, ls in (("B1", SERIES[0], "-"), ("B2", CRIT, "--"), ("B5", SERIES[1], "-.")):
        d = hourly[hourly.case_id == cid].reset_index(drop=True)
        t = (d.day - 1) * 24 + d.hour
        lbl = summ.set_index("case_id").at[cid, "description"]
        ax.plot(t, d.I_head_A, ls, color=col, lw=1.6, label=f"{cid}: {lbl}")
    d0 = hourly[hourly.case_id == "B1"].reset_index(drop=True)
    ax.plot((d0.day - 1) * 24 + d0.hour, d0.I_head_noBESS_A, color=INK2, lw=0.9, ls=":", label="No BESS (reference)")
    ax.axhline(lim, color=CRIT, lw=1)
    ax.text(1, lim + 2, f"Assumed planning limit {lim:.1f} A", fontsize=7.5, color=INK2)
    ax.set_ylabel("F-12 head current [A]")
    ax.set_ylim(150, 380)
    ax.legend(fontsize=7, frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2)
    ax.set_title("ALT-B BESS feasibility: consecutive design-peak days (5 days, hourly)", loc="left", fontsize=10, pad=34)
    a2 = axes[1]
    for cid, col in (("B1", SERIES[0]), ("B5", SERIES[1])):
        d = hourly[hourly.case_id == cid]
        a2.plot((d.day - 1) * 24 + d.hour, 100 * d.soc_end, color=col, lw=1.5, label=cid)
    a2.set_ylabel("SOC [%]")
    a2.set_ylim(0, 100)
    a2.set_xlabel("Hour from start of study")
    a2.legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(F / "p2_fig02_bess_feasibility.png")
    plt.close(fig)


def fig_clearance(spans, spans_syn, b):
    fig, ax = plt.subplots(figsize=(9, 3.2))
    for df, col, lbl in ((spans, SERIES[0], "Baseline: flat terrain"),
                         (spans_syn, SERIES[1], "Sensitivity: synthetic terrain (illustrative)")):
        ax.plot(range(len(df)), df.min_clear_neutral_m, "o-", ms=3, color=col, lw=1.2, label=lbl + " - neutral")
    ax.axhline(b["overhead"]["min_ground_clearance_m"], color=CRIT, ls="--", lw=1)
    ax.text(0, b["overhead"]["min_ground_clearance_m"] + 0.15, "6.0 m PLACEHOLDER screening value (ASM-M07/M08) - not a CSA value",
            fontsize=7.5, color=INK2)
    ax.set_xticks(range(0, len(spans), 4), spans.span_id.iloc[::4], rotation=60, fontsize=6.5)
    ax.set_ylabel("Min. conductor-to-ground [m]")
    ax.set_ylim(0, 11)
    ax.set_title("Lowest-conductor (neutral) clearance per span, worst of 75 C / ice cases", loc="left", fontsize=10)
    ax.legend(fontsize=7.5, frameon=False, loc="lower right")
    fig.savefig(F / "p2_fig03_span_clearance.png")
    plt.close(fig)


def main(quick: bool = False):
    T.mkdir(parents=True, exist_ok=True)
    F.mkdir(parents=True, exist_ok=True)
    b = CFG.load_basis()
    a = A.build_all(b)
    mech = M.run(b, a)
    a_syn = A.build_all(b, "synthetic")
    mech_syn = M.run(b, a_syn, "synthetic")
    mech["sections"].to_csv(T / "p2_tension_sections.csv", index=False)
    mech["spans"].to_csv(T / "p2_span_results.csv", index=False)
    mech_syn["spans"].to_csv(T / "p2_span_results_synthetic_terrain.csv", index=False)
    mech["poles"].to_csv(T / "p2_pole_results.csv", index=False)
    PR.step("power-flow scenarios", force=True)
    feeders, devs, buses, branches, trafos, nets = run_scenarios(b)
    for name, df in (("feeders", feeders), ("development_balance", devs), ("bus_results", buses),
                     ("branch_results", branches), ("transformer_results", trafos)):
        df.to_csv(T / f"p2_{name}.csv", index=False)
    PR.step("IEC 60909 short circuit", force=True)
    scr = short_circuit(b)
    scr.to_csv(T / "p2_short_circuit.csv", index=False)
    cmp_ = phase1_comparison(b, feeders, devs)
    cmp_.to_csv(T / "p2_phase1_vs_phase2.csv", index=False)
    fig_feeders(feeders, b)
    fig_clearance(mech["spans"], mech_syn["spans"], b)
    summary = {"basis_revision": b["meta"].get("revision"), "conductor_library": b["conductor_library"],
               "planning_limit_F12_A": CFG.planning_limit_A(b, "F-12"),
               "feeders": feeders.to_dict(orient="records"),
               "development_balance": devs.to_dict(orient="records"),
               "short_circuit": scr.to_dict(orient="records"),
               "phase1_vs_phase2": cmp_.to_dict(orient="records"),
               "mechanical": {"sections": mech["sections"][["section_id", "role", "conductor", "ruling_span_m",
                                                             "H_everyday_N", "governing_limit"]].to_dict(orient="records"),
                              "min_clear_margin_baseline_m": float(mech["spans"].clear_margin_m.min()),
                              "min_clear_margin_synthetic_m": float(mech_syn["spans"].clear_margin_m.min()),
                              "poles_guy_required": mech["poles"][mech["poles"].guy_required].pole_id.tolist(),
                              "max_util_unguyed_tangent": float(mech["poles"][~mech["poles"].guy_required].utilization_unguyed.max())}}
    if not quick:
        prof = json.loads((ROOT / "data" / "inputs" / "profiles.json").read_text())
        BESS.clear_cache()
        hourly, summ = [], []
        cases = BESS.cases_from_basis(b)
        for i, c in enumerate(cases, 1):
            t1 = time.perf_counter()
            df = BESS.simulate(b, prof, c)
            hourly.append(df)
            summ.append(BESS.summarise(df, c, b))
            PR.step(f"BESS case {c.case_id} ({i}/{len(cases)}, {c.days} day(s)) {time.perf_counter() - t1:.1f} s "
                    f"[solved {BESS.STATS['solved']}, cache hits {BESS.STATS['cached']}]", force=True)
        hourly, summ = pd.concat(hourly, ignore_index=True), pd.DataFrame(summ)
        hourly.to_csv(T / "p2_bess_hourly.csv", index=False)
        summ.to_csv(T / "p2_bess_cases.csv", index=False)
        t1 = time.perf_counter()
        size = BESS.minimum_size(b, prof, days=1)
        PR.step(f"BESS sizing grid (16 points) {time.perf_counter() - t1:.1f} s", force=True)
        size.to_csv(T / "p2_bess_sizing_grid.csv", index=False)
        fig_bess(hourly, summ)
        summary["bess_cases"] = summ.to_dict(orient="records")
        summary["bess_sizing_grid"] = size.to_dict(orient="records")
    elif (OUT / "phase2_results.json").exists():
        prev = json.loads((OUT / "phase2_results.json").read_text())
        if "bess_cases" in prev:
            summary["bess_cases"] = prev["bess_cases"]
            summary["bess_sizing_grid"] = prev.get("bess_sizing_grid")
            summary["bess_note"] = "BESS results carried over from the last FULL build (quick build skipped the BESS study)"
    CFG.dump_json(summary, OUT / "phase2_results.json")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    main(ap.parse_args().quick)
