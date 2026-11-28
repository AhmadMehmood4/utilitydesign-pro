"""Page 8 - sensitivity & risk (stored build results + explicit in-memory re-evaluation)."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .. import ui
from ..services import econ as EC


def render(rs):
    st.title("Sensitivity & risk")
    st.caption("DETERMINISTIC results (single values from the base estimate) and PROBABILISTIC results (Monte Carlo on cost uncertainty, "
               "triangular group multipliers, seeded) are shown separately. Engineering gates are not sampled. "
               "Re-runs below use the same economics engine in memory and never write to the baseline.")
    er = rs.econ_results()
    tabs = st.tabs(["Tornado & break-even", "Monte Carlo", "Two-way & growth", "Re-run analysis", "MCDA", "Risk register"])
    with tabs[0]:
        tor = rs.csv("outputs/econ/tornado_delta_pv.csv").head(15).iloc[::-1]
        base = tor.base.iloc[0] / 1e6
        fig = go.Figure()
        fig.add_bar(y=tor.parameter, x=(tor.metric_at_low - tor.base) / 1e6, base=base, orientation="h", name="low input", marker_color=ui.SERIES[0])
        fig.add_bar(y=tor.parameter, x=(tor.metric_at_high - tor.base) / 1e6, base=base, orientation="h", name="high input", marker_color=ui.SERIES[1])
        fig.add_vline(x=0, line=dict(color=ui.LIMIT))
        fig.update_layout(barmode="overlay", title="Tornado: Delta PV = PV(best feasible staged BESS) - PV(ALT-C); > 0 -> ALT-C cheaper",
                          xaxis_title="Delta PV (M CAD)", height=520)
        st.plotly_chart(fig, width="stretch")
        ui.source("tornado_delta_pv.csv - full model re-run per input (deterministic). Growth / development load / planning limit use a linearised forecast transform.")
        st.dataframe(pd.DataFrame(er["breakevens"]), hide_index=True, width="stretch")
    with tabs[1]:
        mc = er["monte_carlo"]
        st.markdown(f"n = {mc.get('n')}, seed = {mc.get('seed')}. Method: {mc.get('method')}.")
        try:
            smp = rs.csv("outputs/econ/monte_carlo_samples.csv")
            staged = [c for c in smp.columns if c.startswith("STAGED")]
            best = smp[staged].min(axis=1)
            fig = go.Figure()
            fig.add_histogram(x=smp["ALT-C"] / 1e6, name="ALT-C", marker_color=ui.SERIES[2], opacity=0.75, nbinsx=60)
            fig.add_histogram(x=best / 1e6, name="best staged BESS (per draw)", marker_color=ui.SERIES[6], opacity=0.6, nbinsx=60)
            fig.update_layout(barmode="overlay", title=f"PV distribution - P(ALT-C cheaper) = {mc['P_ALTC_lower_than_best_staged']:.0%}",
                              xaxis_title="Lifecycle PV (M CAD)", yaxis_title="draws", height=400)
            st.plotly_chart(fig, width="stretch")
        except Exception as e:
            ui.missing(e)
        pc = pd.DataFrame(mc["percentiles"]).T.rename(columns=str)
        pc.columns = ["P10", "P50", "P90"]
        st.dataframe(pc.style.format("{:,.0f}"), width="stretch")
        st.markdown("**Distribution assumptions (triangular low / mode / high multipliers per cost group)**")
        st.dataframe(pd.DataFrame(mc["triangular_by_group"], index=["low", "mode", "high"]).T.style.format("{:.3f}"))
    with tabs[2]:
        tw = rs.csv("outputs/econ/two_way_bess_vs_feeder.csv").set_index(rs.csv("outputs/econ/two_way_bess_vs_feeder.csv").columns[0])
        fig = go.Figure(go.Heatmap(z=tw.values / 1e6, x=[f"{float(c):.2f}" for c in tw.columns], y=[f"{float(i):.2f}" for i in tw.index],
                                   colorscale=[[0, "#f47230"], [0.5, "#ffffff"], [1, "#257de0"]], zmid=0,
                                   colorbar=dict(title="Delta PV (M CAD)"), text=np.round(tw.values / 1e6, 2), texttemplate="%{text}"))
        fig.update_layout(title="Two-way: Delta PV vs BESS cost factor (x) and F-14 cost factor (y); blue = ALT-C cheaper", xaxis_title="BESS capital x",
                          yaxis_title="F-14 capital x", height=420)
        st.plotly_chart(fig, width="stretch")
        g = rs.csv("outputs/econ/bess_deferral_vs_growth.csv")
        fig = go.Figure()
        y0 = rs.econ()["financial"]["analysis_start_year"]
        for i, (k, d) in enumerate(g.groupby("strategy", sort=False)):
            fig.add_scatter(x=100 * d.growth, y=d.feeder_needed_year + y0, name=k, line=dict(color=(["#191919"] + ui.SERIES)[i % 9], dash="dash" if "ALT-C" in k else None))
        fig.update_layout(title="Year F-14 must be in service vs existing-load growth (BESS N-1 PCS gate)", xaxis_title="Growth (%/yr, linearised)",
                          yaxis_title="Year", height=420)
        st.plotly_chart(fig, width="stretch")
    with tabs[3]:
        st.markdown("Change supported economic assumptions and re-evaluate lifecycle cost and the decision (seconds; nothing is written).")
        econ = rs.econ()
        c = st.columns(5)
        r = c[0].number_input("Real discount rate (%)", 0.5, 12.0, econ["financial"]["real_discount_rate"] * 100, 0.1, key="s_r") / 100
        T = c[1].number_input("Horizon (years)", 10, 30, int(econ["financial"]["study_period_years"]), 1, key="s_T")
        tie = c[2].number_input("Tie band (%)", 0.0, 20.0, econ.get("decision", {}).get("tie_band", 0.05) * 100, 0.5, key="s_tie") / 100
        bf = c[3].number_input("BESS capital factor (x)", 0.3, 3.0, 1.0, 0.05, key="s_bf")
        ff = c[4].number_input("F-14 capital factor (x)", 0.3, 3.0, 1.0, 0.05, key="s_ff")
        c = st.columns(4)
        life = c[0].number_input("BESS life (years)", 5, 25, int(econ["bess"]["calendar_life_years"]), 1, key="s_life")
        g = c[1].number_input("Existing-load growth (%/yr)", 0.0, 4.0, rs.basis()["growth"]["existing_annual"] * 100, 0.1, key="s_g") / 100
        price = c[2].number_input("Loss energy price ($/MWh)", 20.0, 400.0, float(econ["losses"]["energy_price_CAD_per_MWh"]), 1.0, key="s_price")
        if st.button("Re-run lifecycle analysis", type="primary", key="s_run"):
            with st.spinner("Re-evaluating with udp.econ ..."):
                out = EC.evaluate(rs, {("decision", "tie_band"): tie, ("financial", "study_period_years"): int(T)},
                                  {"r": r, "T": int(T), "bess_factor": bf, "feeder_factor": ff, "bess_life": int(life), "energy_price": price},
                                  growth=g if abs(g - rs.basis()["growth"]["existing_annual"]) > 1e-12 else None)
            st.session_state["sens_out"] = out
        out = st.session_state.get("sens_out")
        if out:
            base = pd.read_csv(rs.path("outputs/econ/lcc_summary.csv"))[["strategy", "PV_base"]]
            t = out["lcc"].merge(base, on="strategy")
            t["change vs stored"] = t.PV - t.PV_base
            st.success(f"Preferred under these assumptions: **{out['decision']['preferred']}** - {out['decision']['reason']}")
            st.dataframe(t.style.format({"PV": "{:,.0f}", "EAC": "{:,.0f}", "PV_base": "{:,.0f}", "change vs stored": "{:+,.0f}"}), hide_index=True, width="stretch")
            fig = go.Figure()
            fig.add_bar(x=t.strategy, y=t.PV_base / 1e6, name="stored build", marker_color="#9ca3af")
            fig.add_bar(x=t.strategy, y=t.PV / 1e6, name="re-run", marker_color=ui.SERIES[0])
            fig.update_layout(barmode="group", yaxis_title="Lifecycle PV (M CAD)", height=380)
            st.plotly_chart(fig, width="stretch")
        st.markdown("**Monte Carlo re-run** (reproducible: same seed -> same result)")
        c = st.columns(3)
        seed = c[0].number_input("Seed", 0, 2 ** 31 - 1, int(er["monte_carlo"].get("seed", 1)), 1, key="s_seed")
        n = c[1].number_input("Draws", 500, 20000, 2000, 500, key="s_n")
        if c[2].button("Run Monte Carlo", key="s_mc"):
            with st.spinner("Sampling ..."):
                m = EC.monte_carlo(rs, seed, n)
            st.write(f"P(ALT-C cheaper than best staged BESS) = **{m['P_ALTC_lower_than_best_staged']:.1%}** (n = {m['n']}, seed = {m['seed']})")
    with tabs[4]:
        sc = rs.csv("outputs/econ/mcda_scores.csv")
        piv = sc.pivot(index="strategy", columns="profile", values="score")
        fig = go.Figure()
        for i, p in enumerate(piv.columns):
            fig.add_bar(x=piv.index, y=piv[p], name=p, marker_color=ui.SERIES[i % 8])
        fig.update_layout(barmode="group", title="Weighted MCDA score (0-10) by client-priority profile - gate-passing strategies only", height=420)
        st.plotly_chart(fig, width="stretch")
        st.dataframe(pd.DataFrame(rs.econ()["mcda"]["profiles"]).T.style.format("{:.0%}"), width="stretch")
        st.caption(rs.econ()["mcda"]["note"] + " MCDA is reported for transparency; it does not override the decision rule.")
    with tabs[5]:
        rk = rs.csv("outputs/econ/risk_register.csv")
        st.dataframe(rk, hide_index=True, width="stretch")
        fig = go.Figure(go.Scatter(x=rk.impact_1_5 + np.random.default_rng(1).uniform(-0.12, 0.12, len(rk)),
                                   y=rk.likelihood_1_5 + np.random.default_rng(2).uniform(-0.12, 0.12, len(rk)), mode="markers+text", text=rk.id,
                                   textposition="top center", marker=dict(size=12, color=rk.rating, colorscale="YlOrRd", showscale=True, colorbar=dict(title="L x I"))))
        fig.update_layout(title="Risk matrix (qualitative 1-5 scales; no invented probabilities)", xaxis=dict(title="Impact", range=[0.5, 5.5], dtick=1),
                          yaxis=dict(title="Likelihood", range=[0.5, 5.5], dtick=1), height=420)
        st.plotly_chart(fig, width="stretch")
