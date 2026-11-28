"""Runs every Phase 1 study and writes tables (outputs/tables) and figures
(outputs/figures). Usage:  python -m udp.studies
"""
from __future__ import annotations

import json
import math
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pandapower as pp
import pandapower.shortcircuit as sc_mod

from . import conductors as C
from . import poles as P
from . import sag_tension as ST
from .electrical import ResidentialDemandModel, radial_feeder_drop
from .network import Scenario, build, summarize, oh_line_params
from .site import ROOT, build_gis, load_basis, pole_schedule, residential_transformers

warnings.filterwarnings("ignore")
OUT_T = ROOT / "outputs" / "tables"
OUT_F = ROOT / "outputs" / "figures"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]   # validated categorical order
CRIT = "#dc3c3d"
INK, INK2, GRID = "#1f1f1f", "#6b6b6b", "#e6e6e6"
GROWTH = 1.015 ** 10

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": INK2,
                     "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "figure.dpi": 150, "savefig.bbox": "tight"})


def run_pf(net):
    pp.runpp(net, numba=False)
    return net


def scenarios() -> list[Scenario]:
    return [
        Scenario("S0 Existing F-12 only", include_development=False),
        Scenario("S1 Phase 1 winter peak"),
        Scenario("S2 Build-out winter peak (yr 10)", existing_scale=GROWTH, buildout=True),
        Scenario("S3 Build-out + BESS 1 MW peak-shave", existing_scale=GROWTH, buildout=True, bess_mw=1.0),
        Scenario("S4 Light load (30%) + PV 2 MW", load_scale=0.30, pv_mw=2.0),
        Scenario("S5 Light load (30%) + PV 2 MW + BESS charging 1 MW", load_scale=0.30, pv_mw=2.0, bess_mw=-1.0),
    ]


def alternatives() -> list[Scenario]:
    return [
        Scenario("ALT-A Extend F-12, 336.4 Linnet trunk", existing_scale=GROWTH, buildout=True),
        Scenario("ALT-A2 Extend F-12, 477 Hawk trunk", existing_scale=GROWTH, buildout=True, trunk_conductor="HAWK"),
        Scenario("ALT-B Extend F-12 + BESS peak-shave", existing_scale=GROWTH, buildout=True, bess_mw=1.0),
        Scenario("ALT-C New dedicated feeder F-14", existing_scale=GROWTH, buildout=True, dedicated_feeder=True),
    ]


# ------------------------------------------------------------------ studies
def study_powerflow(basis):
    rows, nets = [], {}
    for s in scenarios() + alternatives():
        net = run_pf(build(s, basis))
        rows.append(summarize(net, basis))
        nets[s.name] = net
    df = pd.DataFrame(rows)
    df.to_csv(OUT_T / "powerflow_summary.csv", index=False)
    return df, nets


def voltage_profile_fig(nets):
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    keys = ["S1 Phase 1 winter peak", "S2 Build-out winter peak (yr 10)",
            "S3 Build-out + BESS 1 MW peak-shave", "S4 Light load (30%) + PV 2 MW"]
    styles = ["-", "-", "--", ":"]
    for k, col, ls in zip(keys, SERIES, styles):
        net = nets[k]
        path = ["TS 27.6 kV bus"] + [f"F12-{i}" for i in range(1, 9)] + ["J1", "J2", "J3", "J4"]
        def bi(n):
            return net.bus.index[net.bus.name == ("SP" if n == "F12-8" else n)][0]
        dist = [0.0]
        for a, b in zip(path[:-1], path[1:]):
            ln = net.line[(net.line.from_bus == bi(a)) & (net.line.to_bus == bi(b))]
            dist.append(dist[-1] + float(ln.length_km.iloc[0]))
        v = [float(net.res_bus.vm_pu[bi(n)]) for n in path]
        ax.plot(dist, v, ls, color=col, lw=2, marker="o", ms=3.5, label=k)
        ax.annotate(f"{v[-1]:.3f}", (dist[-1], v[-1]), xytext=(4, {"S2": -5, "S3": 5}.get(k[:2], 0)), textcoords="offset points",
                    va="center", fontsize=8, color=INK)
    ax.axhline(0.95, color=CRIT, lw=1, ls="--")
    ax.text(9.9, 0.952, "MV planning minimum 0.95 pu (ASM-S04)", color=INK2, fontsize=8, ha="right")
    ax.axvline(8.0, color=INK2, lw=0.8, ls=":")
    ax.text(8.05, 1.028, "SP: end of existing F-12 /\nstart of Cedar Ridge extension", fontsize=7.5, color=INK2, va="top")
    ax.set_ylim(0.94, 1.03)
    ax.set_xlabel("Distance from transformer station along main feeder path [km]")
    ax.set_ylabel("Bus voltage [pu of 27.6 kV]")
    ax.set_title("Feeder F-12 + Cedar Ridge extension: primary voltage profile", loc="left", fontsize=10, color=INK)
    ax.legend(fontsize=7.5, loc="lower left", bbox_to_anchor=(0, 0.1), frameon=False)
    fig.savefig(OUT_F / "fig01_voltage_profile.png")
    plt.close(fig)


def study_short_circuit(basis):
    net = build(Scenario("SC build-out", existing_scale=GROWTH, buildout=True), basis)
    sc_mod.calc_sc(net, case="max", fault="3ph", ip=True)
    res = net.res_bus_sc.join(net.bus[["name", "vn_kv"]])
    res = res[res.vn_kv > 1][["name", "ikss_ka", "ip_ka"]]
    res.to_csv(OUT_T / "short_circuit_3ph_max.csv", index=False)
    return res


def bess_day(basis, season="winter"):
    """Hourly quasi-static power flow with rule-based BESS dispatch."""
    prof = json.loads((ROOT / "data" / "inputs" / "profiles.json").read_text())
    b = basis["der"]["BESS"]
    eta = math.sqrt(b["eta_rt"])
    limit_A = basis["system"]["feeder_planning_limit_pct_ampacity"] / 100 * C.get("HAWK").ampacity_A
    target_A = 0.97 * limit_A
    soc = 0.5 if season == "winter" else 0.3
    rows = []
    for h in range(24):
        res, com, ev, ex = (prof[season][k][h] for k in ("residential", "commercial", "ev_hub", "existing"))
        pv = prof[season]["pv"][h] * basis["der"]["PV"]["ac_MW"] if season != "winter" else 0.0

        def run(p_bess):
            s = Scenario(f"{season} h{h}", existing_scale=GROWTH * ex, buildout=True, pv_mw=pv, bess_mw=p_bess)
            net = build(s, basis)
            # scale development loads by their own profiles
            for i, ld in net.load.iterrows():
                f = res if "residential" in ld["name"] else ev if "EV_HUB" in ld["name"] else \
                    com if ("PLAZA" in ld["name"] or "SCHOOL" in ld["name"]) else 1.0
                net.load.at[i, "p_mw"] *= f
                net.load.at[i, "q_mvar"] *= f
            run_pf(net)
            return net
        net = run(0.0)
        s0 = summarize(net, basis)
        p_b = 0.0
        e_avail = (soc - b["soc_min"]) * b["e_MWh"] * eta
        e_room = (b["soc_max"] - soc) * b["e_MWh"] / eta
        if s0["I_head_A"] > target_A:                       # peak-shave
            need = (s0["I_head_A"] - target_A) * math.sqrt(3) * 27.6 * 0.95 / 1000
            p_b = min(b["p_MW"], need * 1.05, e_avail)
        elif s0.get("P_into_development_MW", 1) < 0:        # absorb reverse flow
            p_b = -min(b["p_MW"], -s0["P_into_development_MW"], e_room)
        elif season == "winter" and (h < 6 or h >= 23) and s0["I_head_A"] < 0.75 * limit_A:
            p_b = -min(b["p_MW"], e_room)                   # overnight charge
        if p_b:
            net = run(p_b)
        s1 = summarize(net, basis)
        soc -= (p_b / eta if p_b > 0 else p_b * eta) / b["e_MWh"]
        rows.append({"hour": h, "season": season, "pv_MW": pv, "bess_MW": p_b, "soc": soc,
                     "I_head_noBESS_A": s0["I_head_A"], "I_head_A": s1["I_head_A"],
                     "P_into_dev_noBESS_MW": s0.get("P_into_development_MW"),
                     "P_into_dev_MW": s1.get("P_into_development_MW"),
                     "V_min_pu": s1["V_min_pu"], "V_max_pu": s1["V_max_pu"], "limit_A": limit_A})
    return pd.DataFrame(rows)


def bess_fig(dw, ds):
    fig, axes = plt.subplots(3, 2, figsize=(9.5, 6.2), sharex=True,
                             gridspec_kw={"height_ratios": [2.2, 1, 1]})
    for col, df, title in ((0, dw, "Winter weekday peak (build-out, yr 10)"),
                           (1, ds, "Spring weekday, light load + 2 MW PV")):
        ax = axes[0, col]
        if col == 0:
            ax.plot(df.hour, df.I_head_noBESS_A, color=SERIES[0], lw=2, label="Without BESS")
            ax.plot(df.hour, df.I_head_A, color=SERIES[1], lw=2, ls="--", label="With BESS dispatch")
            ax.axhline(df.limit_A[0], color=CRIT, lw=1, ls="--")
            ax.text(0, df.limit_A[0] + 5, f"Planning limit {df.limit_A[0]:.0f} A (ASM-S05)",
                    fontsize=7.5, color=INK2)
            ax.set_ylim(100, 370)
            ax.set_ylabel("F-12 breaker current [A]")
        else:
            ax.plot(df.hour, df.P_into_dev_noBESS_MW, color=SERIES[0], lw=2, label="Without BESS")
            ax.plot(df.hour, df.P_into_dev_MW, color=SERIES[1], lw=2, ls="--", label="With BESS dispatch")
            ax.axhline(0, color=CRIT, lw=1, ls="--")
            ax.text(23, -0.08, "reverse flow below 0", fontsize=7.5, color=INK2, ha="right", va="top")
            ax.set_ylabel("Power into extension\nat SP [MW]")
        ax.set_title(title, loc="left", fontsize=9.5, color=INK)
        ax.legend(fontsize=7.5, frameon=False, loc="lower center" if col == 0 else "upper left")
        a2 = axes[1, col]
        a2.bar(df.hour, df.bess_MW, color=[SERIES[2] if v > 0 else SERIES[3] for v in df.bess_MW], width=0.8)
        a2.axhline(0, color=INK2, lw=0.8)
        a2.set_ylim(-1.15, 1.15)
        a2.set_ylabel("BESS [MW]\n+dis / -chg")
        a3 = axes[2, col]
        a3.plot(df.hour, 100 * df.soc, color=SERIES[0], lw=2)
        a3.set_ylim(0, 100)
        a3.set_ylabel("SOC [%]")
        a3.set_xlabel("Hour of day (end-of-hour values)")
    fig.tight_layout()
    fig.savefig(OUT_F / "fig02_bess_dispatch.png")
    plt.close(fig)


def study_sag_tension(basis):
    ps = pole_schedule(basis)
    out = {}
    for line, code in (("T", "LINNET"), ("B", "PIGEON")):
        spans = ps[ps.pole_id.str.startswith(line)].span_back_m.dropna().tolist()
        rs = ST.ruling_span(spans)
        c = C.get(code)
        d = ST.design_stringing_tension(c, rs)
        cases = [ST.COLD_BARE, ST.BARE_15C, ST.HOT_75C, ST.ICE_NO_WIND, ST.HEAVY_ICE]
        tab = pd.DataFrame(ST.sag_tension_table(c, rs, d["H_everyday_N"], cases))
        tab.insert(0, "conductor", code)
        tab.insert(1, "ruling_span_m", rs)
        out[code] = {"ruling_span_m": rs, "design": d, "table": tab, "spans": spans}
    pd.concat([v["table"] for v in out.values()]).to_csv(OUT_T / "sag_tension.csv", index=False)
    return out


def study_clearance(basis, st):
    o = basis["overhead"]
    pole = P.WoodPole(length_m=o["pole_length_m"])
    attach = pole.height_ag_m - o["primary_attach_below_top_m"]
    rows = []
    for code, v in st.items():
        tab = v["table"]
        for _, r in tab.iterrows():
            max_span = max(v["spans"])
            sag = ST.span_sag_from_ruling(r.sag_catenary_m, max_span, v["ruling_span_m"])
            rows.append({"conductor": code, "case": r.case, "longest_span_m": max_span,
                         "sag_in_longest_span_m": sag, "attach_height_m": attach,
                         "low_point_m": attach - sag, "required_m": o["min_ground_clearance_m"],
                         "margin_m": attach - sag - o["min_ground_clearance_m"],
                         "pass": attach - sag >= o["min_ground_clearance_m"]})
    df = pd.DataFrame(rows)
    df.to_csv(OUT_T / "ground_clearance_screening.csv", index=False)
    return df, attach


def study_pole_loading(basis, st):
    ps = pole_schedule(basis)
    o = basis["overhead"]
    pole = P.WoodPole(length_m=o["pole_length_m"])
    h_pri = pole.height_ag_m - o["primary_attach_below_top_m"]
    h_neu = h_pri - o["neutral_below_primary_m"]
    rows = []
    for _, p in ps.iterrows():
        code = p.conductor
        ph = C.get(code)
        heavy = st[code]["table"].set_index("case").loc[ST.HEAVY_ICE.name]
        neu = st["PIGEON"]["table"].set_index("case").loc[ST.HEAVY_ICE.name]
        w_ph = ST.HEAVY_ICE.unit_load(ph)["w_wind"]
        w_ne = ST.HEAVY_ICE.unit_load(C.get("PIGEON"))["w_wind"]
        att = [P.Attachment(f"Ph{k}", h_pri, heavy.H_N, w_ph) for k in "ABC"] + \
              [P.Attachment("Neutral (3/0 ACSR proxy)", h_neu, neu.H_N, w_ne)]
        defl = p.deflection_deg if p.deflection_deg is not None and not pd.isna(p.deflection_deg) else float("nan")
        if p.structure.startswith("DEAD"):
            # dead-end: full unbalanced longitudinal tension -> always guyed
            m = sum(a.tension_N * a.height_m for a in att) * P.LoadFactors().tension
            cap = pole.gl_moment_capacity_Nm() * P.LoadFactors().strength_factor
            r = {"M_total_Nm": m, "M_capacity_Nm": cap, "utilization": m / cap,
                 "needs_guy_or_upgrade": True}
        else:
            r = P.pole_gl_moment(pole, att, p.wind_span_m, defl, ST.HEAVY_ICE.wind_Pa)
            if "TAP" in p.structure:
                # branch conductors dead-ended on this pole (perpendicular-ish pull)
                br = st["PIGEON"]["table"].set_index("case").loc[ST.HEAVY_ICE.name]
                m_tap = (3 * br.H_N * h_pri + br.H_N * h_neu) * P.LoadFactors().tension
                r = dict(r, M_total_Nm=r["M_total_Nm"] + m_tap)
                r["utilization"] = r["M_total_Nm"] / r["M_capacity_Nm"]
                r["needs_guy_or_upgrade"] = True
        rows.append({"pole_id": p.pole_id, "structure": p.structure, "deflection_deg": p.deflection_deg,
                     "wind_span_m": p.wind_span_m, "M_total_kNm": r["M_total_Nm"] / 1000,
                     "M_capacity_kNm": r["M_capacity_Nm"] / 1000, "utilization": r["utilization"],
                     "guy_or_assess": bool(r["needs_guy_or_upgrade"])})
    df = pd.DataFrame(rows)
    df.to_csv(OUT_T / "pole_loading_screening.csv", index=False)
    ps.to_csv(OUT_T / "pole_schedule.csv", index=False)
    return df


def sag_fig(basis, st, attach):
    """Plan-and-profile style elevation of the trunk's first tension section."""
    ps = pole_schedule(basis)
    t = ps[ps.pole_id.str.startswith("T")].reset_index(drop=True)
    # first tension section: from T001 to the first non-tangent structure
    end = next(i for i in range(1, len(t)) if t.structure[i] != "TANGENT")
    sec = t.iloc[: end + 1]
    v = st["LINNET"]
    tab = v["table"].set_index("case")
    c = C.get("LINNET")
    fig, ax = plt.subplots(figsize=(10, 3.4))
    x0 = 0.0
    req = basis["overhead"]["min_ground_clearance_m"]
    for i in range(len(sec) - 1):
        L = math.dist((sec.x[i], sec.y[i]), (sec.x[i + 1], sec.y[i + 1]))
        for (case, col, ls) in ((ST.BARE_15C.name, SERIES[0], "-"), (ST.HOT_75C.name, SERIES[1], "--"),
                                (ST.ICE_NO_WIND.name, SERIES[2], ":")):
            r = tab.loc[case]
            w = ST.LoadCase(case, r.temp_C, 12.7 if "Ice" in case else 0).unit_load(c)["w_res"]
            xs, ys = ST.profile_catenary(r.H_N, w, L, 60, attach)
            ax.plot(x0 + xs, ys, ls, color=col, lw=1.6, label=case if i == 0 else None)
        ax.plot([x0, x0], [0, attach + 0.3], color=INK, lw=2.5)
        ax.text(x0, attach + 0.6, sec.pole_id[i], ha="center", fontsize=7)
        x0 += L
    ax.plot([x0, x0], [0, attach + 0.3], color=INK, lw=2.5)
    ax.text(x0, attach + 0.6, f"{sec.pole_id.iloc[-1]}\n({sec.structure.iloc[-1].lower()})", ha="center", fontsize=7)
    ax.axhline(0, color=INK2, lw=1)
    ax.axhline(req, color=CRIT, lw=1, ls="--")
    ax.text(2, req + 0.15, f"Assumed min. ground clearance {req} m (ASM-M07, verify vs CSA C22.3 No. 1)",
            fontsize=7.5, color=INK2)
    ax.set_ylim(-0.3, attach + 1.8)
    ax.set_xlim(-5, x0 + 5)
    ax.set_xlabel("Chainage along pole line [m]   (flat terrain assumed)")
    ax.set_ylabel("Height above grade [m]")
    ax.set_title(f"Trunk OH-T1, 336.4 kcmil ACSR 'Linnet' - tension section {sec.pole_id[0]}-{sec.pole_id.iloc[-1]}"
                 f", ruling span {v['ruling_span_m']:.1f} m (vertical exaggeration)", loc="left", fontsize=9.5)
    ax.legend(fontsize=7.5, frameon=True, facecolor="white", edgecolor="none", loc="center", bbox_to_anchor=(0.5, 0.3), ncol=3)
    fig.savefig(OUT_F / "fig03_sag_profile_trunk.png")
    plt.close(fig)


def catenary_vs_parabola_fig():
    c = C.get("LINNET")
    w = c.weight_N_per_m
    H = 0.20 * c.rbs_N
    spans = np.linspace(20, 600, 60)
    err = [100 * (ST.sag_catenary(H, w, L) - ST.sag_parabolic(H, w, L)) / ST.sag_catenary(H, w, L)
           for L in spans]
    fig, ax = plt.subplots(figsize=(6, 3))
    ax.plot(spans, err, color=SERIES[0], lw=2)
    ax.axvspan(20, 80, color=SERIES[0], alpha=0.08)
    ax.text(24, max(err) * 0.85, "typical distribution\nspans (20-80 m)", fontsize=7.5, color=INK2)
    ax.set_xlabel("Span length [m]")
    ax.set_ylabel("Parabolic sag error vs catenary [%]")
    ax.set_title("Linnet, bare, H = 20% RBS: parabolic approximation under-predicts sag",
                 loc="left", fontsize=9.5)
    fig.savefig(OUT_F / "fig04_catenary_vs_parabola.png")
    plt.close(fig)
    return dict(zip([int(s) for s in spans], err))


def voltage_level_comparison(basis):
    """Why 27.6 kV: same 4.1 MW development, same 336.4 Linnet, 8 km + 1.6 km."""
    p = oh_line_params("LINNET", basis["system"]["phase_spacing_m"])
    rows = []
    for kv in (8.32, 13.8, 27.6, 44.0):
        segs = [{"length_km": 9.6, "r": p["r_ohm_per_km"], "x": p["x_ohm_per_km"], "load_kw": 4130}]
        r = radial_feeder_drop(segs, kv, 0.95)[0]
        rows.append({"V_kV": kv, "I_A": r["I_A"], "dV_pct": r["dv_pct"], "loss_kW": r["loss_kW"]})
    df = pd.DataFrame(rows)
    df.to_csv(OUT_T / "voltage_level_comparison.csv", index=False)
    return df


def site_plan_fig(layers):
    fig, ax = plt.subplots(figsize=(10, 6.6))
    ax.set_facecolor("#fbfbf8")
    layers["road_allowance"].plot(ax=ax, color="#ececec", edgecolor="#cfcfcf", lw=0.5)
    layers["roads"].plot(ax=ax, color="#9a9a9a", lw=1.0, ls="-.")
    layers["subdivisions"].plot(ax=ax, facecolor="none", edgecolor=INK2, lw=0.8, ls="--")
    layers["lots_indicative"].plot(ax=ax, color="#c9c9c9", markersize=2)
    for _, s in layers["subdivisions"].iterrows():
        cx, cy = s.geometry.centroid.coords[0]
        ax.text(cx, cy, f"{s.subdivision}\n{s.homes} homes\n{s.n_padmounts} x 50 kVA padmount\n(phase {s.phase})",
                ha="center", va="center", fontsize=7, color=INK,
                bbox=dict(fc="white", ec="none", alpha=0.8, pad=1.5))
    layers["der_sites"].plot(ax=ax, facecolor=SERIES[3], alpha=0.25, edgecolor=SERIES[3], lw=1)
    layers["ug_primary_schematic"].plot(ax=ax, color=SERIES[2], lw=1.6, ls="--")
    trunk = layers["oh_primary"]
    trunk.iloc[[0]].plot(ax=ax, color=SERIES[0], lw=2.6)
    trunk.iloc[[1]].plot(ax=ax, color=SERIES[1], lw=2.0)
    p = layers["poles"]
    tang = p[p.structure == "TANGENT"]
    other = p[p.structure != "TANGENT"]
    ax.scatter(tang.geometry.x, tang.geometry.y, s=10, c="white", edgecolors=INK, lw=0.8, zorder=5)
    ax.scatter(other.geometry.x, other.geometry.y, s=34, marker="s", c=INK, zorder=6)
    for _, r in other.iterrows():
        ax.annotate(f"{r.pole_id}\n{r.structure.lower()}", (r.geometry.x, r.geometry.y), xytext=(4, -16),
                    textcoords="offset points", fontsize=6, color=INK)
    for _, r in layers["commercial_loads"].iterrows():
        ax.scatter(r.geometry.x, r.geometry.y, marker="^", s=50, c=SERIES[1], edgecolors=INK, zorder=6)
        ax.annotate(r.load_id.replace("_", " "), (r.geometry.x, r.geometry.y), xytext=(5, 4),
                    textcoords="offset points", fontsize=7)
    for _, r in layers["der_sites"].iterrows():
        cx, cy = r.geometry.centroid.coords[0]
        ax.text(cx, cy, f"{r.der_id}\n{r.rating}", ha="center", va="center", fontsize=7)
    ax.annotate("SP - connection to existing\nfeeder F-12 (8 km to TS)", (0, 11), xytext=(-90, 120),
                fontsize=7, arrowprops=dict(arrowstyle="->", color=INK2))
    # north arrow + scale bar
    ax.annotate("N", xy=(1960, 640), xytext=(1960, 560), ha="center", fontsize=10, weight="bold",
                arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.5))
    ax.plot([-80, 120], [-500, -500], color=INK, lw=3)
    ax.text(20, -525, "0        200 m", ha="center", va="top", fontsize=7)
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], color=SERIES[0], lw=2.6, label="27.6 kV OH trunk, 336.4 ACSR"),
               Line2D([], [], color=SERIES[1], lw=2.0, label="27.6 kV OH branch, 3/0 ACSR"),
               Line2D([], [], color=SERIES[2], lw=1.6, ls="--", label="27.6 kV UG primary (schematic)"),
               Line2D([], [], marker="o", ls="", mfc="white", mec=INK, label="Tangent pole"),
               Line2D([], [], marker="s", ls="", color=INK, label="Angle / dead-end / tap pole"),
               Line2D([], [], marker="^", ls="", color=SERIES[1], mec=INK, label="Commercial / EV load"),
               Line2D([], [], color="#9a9a9a", ls="-.", label="Road centreline (hypothetical)")]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=7, frameon=False)
    ax.set_aspect("equal")
    ax.set_xlim(-200, 2050)
    ax.set_ylim(-560, 700)
    ax.set_xlabel("Site grid X [m]")
    ax.set_ylabel("Site grid Y [m]")
    ax.set_title("UDP-2026-001  Cedar Ridge 27.6 kV distribution extension - preliminary layout\n"
                 "HYPOTHETICAL SITE AND ASSETS - local site grid, not a real location - NOT FOR CONSTRUCTION",
                 loc="left", fontsize=9.5)
    fig.savefig(OUT_F / "fig00_site_plan_preview.png")
    plt.close(fig)


def main():
    OUT_T.mkdir(parents=True, exist_ok=True)
    OUT_F.mkdir(parents=True, exist_ok=True)
    basis = load_basis()
    layers = build_gis(basis, ROOT / "gis" / "cedar_ridge.gpkg")
    residential_transformers(basis).to_csv(OUT_T / "residential_transformers.csv", index=False)
    pf, nets = study_powerflow(basis)
    voltage_profile_fig(nets)
    scr = study_short_circuit(basis)
    dw, ds = bess_day(basis, "winter"), bess_day(basis, "spring")
    pd.concat([dw, ds]).to_csv(OUT_T / "bess_24h.csv", index=False)
    bess_fig(dw, ds)
    st = study_sag_tension(basis)
    clr, attach = study_clearance(basis, st)
    pl = study_pole_loading(basis, st)
    sag_fig(basis, st, attach)
    cvp = catenary_vs_parabola_fig()
    vl = voltage_level_comparison(basis)
    site_plan_fig(layers)
    summary = {
        "powerflow": pf.round(4).to_dict(orient="records"),
        "short_circuit": scr.round(3).to_dict(orient="records"),
        "bess_winter_peak_I_noBESS_A": float(dw.I_head_noBESS_A.max()),
        "bess_winter_peak_I_A": float(dw.I_head_A.max()),
        "bess_winter_hours_over_limit_noBESS": int((dw.I_head_noBESS_A > dw.limit_A).sum()),
        "bess_winter_hours_over_limit": int((dw.I_head_A > dw.limit_A).sum()),
        "bess_winter_min_soc": float(dw.soc.min()),
        "spring_reverse_flow_hours_noBESS": int((ds.P_into_dev_noBESS_MW < 0).sum()),
        "spring_reverse_flow_hours": int((ds.P_into_dev_MW < -1e-3).sum()),
        "spring_min_P_into_dev_noBESS_MW": float(ds.P_into_dev_noBESS_MW.min()),
        "spring_Vmax_pu": float(ds.V_max_pu.max()),
        "sag_design": {k: {"ruling_span_m": v["ruling_span_m"], **v["design"]} for k, v in st.items()},
        "sag_table": {k: v["table"].round(3).to_dict(orient="records") for k, v in st.items()},
        "clearance_min_margin_m": float(clr.margin_m.min()),
        "clearance_all_pass": bool(clr["pass"].all()),
        "poles_total": int(len(pl)),
        "poles_by_structure": pl.structure.value_counts().to_dict(),
        "poles_flagged": pl[pl.guy_or_assess].pole_id.tolist(),
        "pole_max_util_unflagged": float(pl[~pl.guy_or_assess].utilization.max()),
        "tangent_util_max": float(pl[pl.structure == "TANGENT"].utilization.max()),
        "catenary_parabola_err_pct_at": {k: cvp[k] for k in list(cvp)[::10]},
        "voltage_level_comparison": vl.round(3).to_dict(orient="records"),
        "residential_transformers": residential_transformers(basis).to_dict(orient="records"),
    }
    from .config import dump_json
    dump_json(summary, ROOT / "outputs" / "phase1_results.json")   # Phase 2 fix: NaN -> null (strict JSON)
    print(json.dumps(summary, indent=1, default=float))


if __name__ == "__main__":
    main()
