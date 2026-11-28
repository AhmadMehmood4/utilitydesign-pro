"""Page 7 - engineering economics (Python economics outputs, not the workbooks)."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .. import ui

COMP = [("capex_common", "Capital - common"), ("capex_alt", "Capital - ALT-A2"), ("capex_bess", "Capital - BESS"), ("capex_feeder", "Capital - F-14"),
        ("om_common", "O&M - common"), ("om_alt", "O&M - alternative"), ("replacement", "BESS replacement"), ("losses", "Energy losses"),
        ("residual", "Residual value (credit)"), ("decommissioning", "Decommissioning")]


def render(rs):
    st.title("Engineering economics")
    econ = rs.econ()
    er = rs.econ_results()
    fin = econ["financial"]
    st.caption(f"Real {fin['price_base_year']} CAD, excl. HST. Undiscounted CAPITAL COST (estimate) and discounted LIFECYCLE PRESENT VALUE "
               f"(r = {fin['real_discount_rate']:.1%}, {fin['study_period_years']} years, year 0 = {fin['analysis_start_year']}) are different quantities "
               "and are labelled separately. Source: outputs/econ/*.")
    tabs = st.tabs(["Capital cost", "Lifecycle cost", "Decision", "Cost sources"])
    with tabs[0]:
        s = rs.csv("outputs/econ/capex_summary.csv")
        cap = er["capex"]
        homes = sum(x["homes"] for x in rs.basis()["subdivisions"].values())
        dev = rs.development().set_index("scenario_id").loc["S2"].P_dev_import_MW
        rows = []
        for alt, inc in (("ALT-A", 0.0), ("ALT-A2", cap["base"]["ALT-A2"]), ("ALT-B (1/4)", cap["base"]["ALT-B"]), ("ALT-C", cap["base"]["ALT-C"])):
            key = alt.split(" ")[0]
            lo = cap["low"]["common_initial"] + cap["low"]["common_future"] + (cap["low"].get(key, 0.0) if key != "ALT-A" else 0)
            hi = cap["high"]["common_initial"] + cap["high"]["common_future"] + (cap["high"].get(key, 0.0) if key != "ALT-A" else 0)
            base = cap["base"]["common_initial"] + cap["base"]["common_future"] + inc
            rows.append({"Alternative": alt, "Common (CAD)": cap["base"]["common_initial"] + cap["base"]["common_future"], "Incremental (CAD)": inc,
                         "Total low": lo, "Total base": base, "Total high": hi, "Base per home (CAD)": base / homes, "Base per MW dev. peak (CAD/MW)": base / dev})
        t = pd.DataFrame(rows)
        st.dataframe(t.style.format({c: "{:,.0f}" for c in t.columns if c != "Alternative"}), hide_index=True, width="stretch")
        ui.source("capex_summary.csv; totals = common + incremental, incl. indirects and contingency; low/base/high are sums of item ranges (not statistical).")
        fig = go.Figure()
        fig.add_bar(x=t.Alternative, y=t["Common (CAD)"] / 1e6, name="Common development", marker_color=ui.SERIES[0])
        fig.add_bar(x=t.Alternative, y=t["Incremental (CAD)"] / 1e6, name="Incremental", marker_color=ui.SERIES[1],
                    error_y=dict(type="data", symmetric=False, array=(t["Total high"] - t["Total base"]) / 1e6, arrayminus=(t["Total base"] - t["Total low"]) / 1e6))
        fig.update_layout(barmode="stack", title="Capital cost (undiscounted, base; whiskers = low-high)", yaxis_title="M CAD", height=380)
        st.plotly_chart(fig, width="stretch")
        bp = rs.csv("outputs/econ/bom_priced.csv")
        bp = bp[bp.priced]
        g = bp.groupby(["allocation", "category"]).direct_base.sum().reset_index()
        c1, c2 = st.columns([3, 2])
        fig = go.Figure()
        for i, a in enumerate(g.allocation.unique()):
            d = g[g.allocation == a]
            fig.add_bar(x=d.category, y=d.direct_base / 1e6, name=a, marker_color=ui.SERIES[i % 8])
        fig.update_layout(barmode="stack", title="Direct cost by category and allocation (base, before indirects/contingency)", yaxis_title="M CAD", height=400)
        c1.plotly_chart(fig, width="stretch")
        sb = s[s.level == "base"][["allocation", "direct", "indirect", "contingency", "total"]]
        c2.dataframe(sb.style.format({c: "{:,.0f}" for c in ["direct", "indirect", "contingency", "total"]}), hide_index=True, width="stretch")
        c2.caption("Indirects (engineering 8%, PM/CM 5%, owner 3%) apply only to items whose rates exclude overheads; contingency 25% base "
                   "- illustrative allowances, not benchmarks.")
        st.markdown("**Bill of materials (priced rows)**")
        st.dataframe(bp[["bom_id", "allocation", "category", "description", "qty", "unit", "cost_item", "unit_base", "direct_base", "asset_ids", "drawing"]]
                     .style.format({"qty": "{:,.2f}", "unit_base": "{:,.2f}", "direct_base": "{:,.0f}"}), hide_index=True, width="stretch", height=300)
        ui.download_df(bp, "bom_priced.csv", "Export BOM (CSV)")
    with tabs[1]:
        lcc = rs.csv("outputs/econ/lcc_summary.csv")
        t = lcc[["strategy", "status", "PV_base", "PV_low_capex", "PV_high_capex", "EAC_base", "incremental_vs_ALT-C", "feeder_in_service_year", "deferral_years"]]
        st.dataframe(t.style.format({c: "{:,.0f}" for c in ["PV_base", "PV_low_capex", "PV_high_capex", "EAC_base", "incremental_vs_ALT-C"]}),
                     hide_index=True, width="stretch")
        fig = go.Figure()
        for i, (c, lab) in enumerate(COMP):
            fig.add_bar(x=lcc.strategy, y=lcc[f"PV_{c}"] / 1e6, name=lab, marker_color=ui.SERIES[i % 8] if i < 8 else ["#475569", "#9ca3af"][i - 8])
        fig.update_layout(barmode="relative", title="Present value by component (residual value is a credit)", yaxis_title="PV (M CAD)", height=440)
        st.plotly_chart(fig, width="stretch")
        strat = st.selectbox("Annual cash flows for", lcc.strategy.tolist(), index=lcc.strategy.tolist().index("ALT-C"), key="cf_sel")
        cf = rs.csv(f"outputs/econ/cashflow_{strat.replace(' ', '_').replace('/', '-')}.csv")
        fig = go.Figure()
        for i, (c, lab) in enumerate(COMP):
            if cf[c].abs().sum() > 0:
                fig.add_bar(x=cf.calendar_year, y=cf[c] / 1e6, name=lab, marker_color=ui.SERIES[i % 8] if i < 8 else "#475569")
        fig.add_scatter(x=cf.calendar_year, y=cf.PV.cumsum() / 1e6, name="cumulative PV", line=dict(color=ui.INK, width=2), yaxis="y2")
        fig.update_layout(barmode="relative", title=f"{strat}: undiscounted annual cash flows and cumulative PV", yaxis_title="Annual (M CAD)",
                          yaxis2=dict(overlaying="y", side="right", title="Cumulative PV (M CAD)"), height=440)
        st.plotly_chart(fig, width="stretch")
        ui.download_df(cf, f"cashflow_{strat}.csv", "Export cash flows (CSV)")
    with tabs[2]:
        dec = er["decision"]
        feas = rs.csv("outputs/econ/feasibility_matrix.csv")
        st.markdown(f"### Preferred: {dec['preferred']}")
        st.markdown(f"**Reason:** {dec['reason']}.")
        st.markdown(f"**Decision rule (fixed before results):** (1) remove strategies failing any MANDATORY gate; (2) rank by lifecycle PV; "
                    f"(3) if the cheapest is only CONDITIONALLY feasible and an unconditionally feasible strategy is within the tie band "
                    f"({econ.get('decision', {}).get('tie_band', 0.05):.0%}) - inside estimate uncertainty - prefer the unconditional one. "
                    "The least expensive strategies (no reinforcement, ALT-A, ALT-A2) are NOT eligible: they leave F-12 above its planning limit.")
        g = feas[["strategy", "status", "G1", "G2", "G3", "G4", "C1", "C2", "D1", "D2"]]
        st.markdown(g.to_html(index=False, escape=True).replace("<td>PASS</td>", f"<td>{ui.badge('PASS', 'good')}</td>")
                    .replace("<td>FAIL</td>", f"<td>{ui.badge('FAIL', 'critical')}</td>")
                    .replace("<td>DEPENDENCY</td>", f"<td>{ui.badge('DEPENDENCY', 'warning')}</td>"), unsafe_allow_html=True)
        with st.expander("Gate definitions and notes"):
            from ...econ.analysis import GATES
            st.dataframe(pd.DataFrame(GATES, columns=["gate", "definition", "type"]), hide_index=True, width="stretch")
            st.dataframe(feas[[c for c in feas.columns if c.endswith("_note")] + ["strategy"]], hide_index=True, width="stretch")
        rk = pd.DataFrame(er["ranking"])
        rk["rank"] = range(1, len(rk) + 1)
        st.markdown("**Ranking of gate-passing strategies (lowest PV first)**")
        st.dataframe(rk.style.format({"PV": "{:,.0f}"}), hide_index=True)
        st.markdown("**Unresolved real-world dependencies:** TS feeder position / capacity (D1), F-14 route and consents (D2), host-utility "
                    "planning criterion, protection coordination, BESS regulatory treatment (staged options).")
    with tabs[3]:
        lib = rs.csv("outputs/econ/cost_library_cad.csv")
        st.dataframe(lib[["item_id", "description", "unit", "low", "base", "high", "classification", "confidence", "source_year", "src_currency", "source_name", "url"]]
                     .style.format({"low": "{:,.2f}", "base": "{:,.2f}", "high": "{:,.2f}"}), hide_index=True, width="stretch", height=520)
        ui.source("data/references/cost_database.csv converted with FX / escalation / scale factors (cost_library_cad.csv). "
                  "'illustrative allowance' items are assumptions, not benchmarks.")
