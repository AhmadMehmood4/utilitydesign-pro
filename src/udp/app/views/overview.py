"""Page 1 - project overview (all metrics from generated outputs)."""
import plotly.graph_objects as go
import streamlit as st

from .. import ui
from ..services import data as D


def render(rs):
    m = D.project_metrics(rs)
    er = rs.econ_results()
    st.title(f"{m['project_name']}")
    st.caption(f"Project {m['project_no']} - design basis revision {m['revision']} - {rs.label} - "
               f"{m['v_kV']:g} kV - the engineering question: can existing feeder F-12 accommodate Cedar Ridge, and if not, "
               "which feasible alternative gives the best long-term outcome?")
    c = st.columns(6)
    ui.kpi(c[0], "Preferred alternative", m["preferred"], "", "gates -> lifecycle PV -> tie band")
    ui.kpi(c[1], "F-12 at build-out (ALT-A)", f"{m['f12_S2_A']:.1f}", "A", f"{m['f12_S2_pct']:.1f}% of {m['limit_A']:.1f} A planning limit")
    ui.kpi(c[2], "Limit first exceeded", f"{m['need_year']}", "", "development on F-12")
    ui.kpi(c[3], "Capital cost (preferred, base)", ui.money(m["capex_pref_total"]) if m["capex_pref_total"] else "n/a", "M CAD",
           "undiscounted, common + incremental")
    ui.kpi(c[4], "Lifecycle PV (preferred)", ui.money(m["pv_pref"]), "M CAD", "real 2026, discounted")
    ui.kpi(c[5], "Project duration", f"{m['schedule_weeks']}", "weeks", "conceptual CPM")
    c = st.columns(6)
    ui.kpi(c[0], "Poles / spans", f"{m['n_poles']} / {m['n_spans']}", "", f"{m['n_guys']} preliminary guys")
    ui.kpi(c[1], "Homes served", f"{m['homes']}", "", "4 subdivisions (N4 = phase 2)")
    ui.kpi(c[2], "OH / UG route", f"{m['oh_km']:.2f} / {m['ug_km']:.2f}", "km")
    ui.kpi(c[3], "Installed transformers", f"{m['tx_kVA']:,.0f}", "kVA", f"{m['n_tx']} units")
    ui.kpi(c[4], "Development peak (S2)", f"{m['dev_peak_MW']:.2f}", "MW", "net import at SP, winter")
    ui.kpi(c[5], "PV / BESS (design basis)", f"{m['pv_MW']:g} / {m['bess_MW']:g}", "MW", f"BESS {m['bess_MWh']:g} MWh")

    st.subheader("Original feeder condition vs preferred alternative")
    left, right = st.columns([3, 2])
    f = rs.feeders()
    rows = [("F-12 today (S0)", "S0", "F-12"), ("F-12 + Cedar Ridge (ALT-A, yr 10)", "S2", "F-12"), ("ALT-A2 (477 trunk)", "ALT-A2", "F-12"),
            ("ALT-C: F-12", "ALT-C", "F-12"), ("ALT-C: new F-14", "ALT-C", "F-14")]
    vals, labs, cols = [], [], []
    for lab, sid, fid in rows:
        r = f[(f.scenario_id == sid) & (f.feeder == fid)]
        if len(r):
            v = float(r.I_head_A.iloc[0])
            vals.append(v)
            labs.append(lab)
            cols.append(ui.STATUS["critical"] if v > m["limit_A"] else ui.SERIES[0])
    fig = go.Figure(go.Bar(x=vals, y=labs, orientation="h", marker_color=cols, text=[f"{v:.1f} A" for v in vals], textposition="outside"))
    fig.add_vline(x=m["limit_A"], line=dict(color=ui.LIMIT, dash="dash"), annotation_text=f"assumed planning limit {m['limit_A']:.1f} A",
                  annotation_position="top")
    fig.update_layout(title="Feeder-head current at the year-10 winter peak", xaxis_title="Feeder-head current (A)", height=330,
                      yaxis=dict(autorange="reversed"), xaxis=dict(range=[0, max(vals) * 1.2]))
    left.plotly_chart(fig, width="stretch")
    ui.source("outputs/tables/p2_feeders.csv (pandapower). Red bars exceed the ASSUMED planning limit (50% of conductor ampacity) - not a breaker rating.")
    with right:
        st.markdown("**Key engineering constraints**")
        dec = er["decision"]
        st.markdown(
            f"- F-12 exceeds its planning limit from **{m['need_year']}**; voltage is not binding (Vmin {m['vmin_S2']:.3f} pu).\n"
            f"- ALT-A / ALT-A2 fail gate G1 - a larger trunk does not relieve the F-12 head section.\n"
            f"- ALT-C moves Cedar Ridge to F-14: F-12 {m['f12_altc_A']:.1f} A, F-14 {m['f14_altc_A']:.1f} A.\n"
            f"- BESS options only defer F-14 and depend on battery availability (conditional feasibility).\n"
            f"- Decision: **{dec['preferred']}** - {dec['reason']}.")
        st.markdown("**Real-world dependencies (unresolved)**: TS feeder position and capacity (D1); F-14 route, consents, easements (D2); "
                    "host-utility planning criterion; protection study.")
    st.subheader("Lifecycle cost by strategy")
    lcc = rs.csv("outputs/econ/lcc_summary.csv")
    colr = [ui.STATUS["critical"] if s == "INFEASIBLE" else (ui.STATUS["warning"] if s.startswith("COND") else ui.SERIES[2]) for s in lcc.status]
    fig = go.Figure(go.Bar(x=lcc.strategy, y=lcc.PV_base / 1e6, marker_color=colr,
                           text=[f"{v / 1e6:.2f}<br>{s.split(' (')[0].lower()}" for v, s in zip(lcc.PV_base, lcc.status)], textposition="outside"))
    fig.update_layout(yaxis_title="Lifecycle PV (M CAD, real 2026)", height=380, yaxis=dict(range=[0, lcc.PV_base.max() / 1e6 * 1.25]))
    st.plotly_chart(fig, width="stretch")
    ui.source("outputs/econ/lcc_summary.csv. Red = infeasible (not eligible), amber = conditionally feasible, green = feasible.")
    st.caption("Navigate with the sidebar: Electrical (3) and Mechanical (4) for engineering detail, Economics (7) for the decision, "
               "Experiments (6) to test design changes without touching the baseline.")
