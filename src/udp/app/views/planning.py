"""Page 9 - project planning: WBS/CPM, interactive Gantt, schedule simulation, controls."""
import datetime as dt

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .. import ui
from ...econ import planning as PL
from ..services import schedule as S

LOGS = {"Issues": ["ID", "Issue", "Owner (role)", "Status"], "Actions": ["ID", "Action", "Owner (role)", "Due", "Status"],
        "RFI log": ["RFI", "Question", "To (role)", "Response", "Status"], "Design review comments": ["ID", "Document", "Comment", "Response", "Status"],
        "Scope changes": ["SC", "Description", "Cost impact", "Schedule impact", "Decision"]}


def gantt(df, base=None, height=640):
    fig = go.Figure()
    y = [f"{a.id} {a.name[:48]}" for a in df.itertuples()]
    for a, lab in zip(df.itertuples(), y):
        if a.kind == "milestone":
            fig.add_scatter(x=[a.start_date], y=[lab], mode="markers", marker=dict(symbol="diamond", size=13, color=ui.STATUS["warning"],
                            line=dict(color=ui.INK, width=1)), showlegend=False, hovertext=f"{a.id} milestone, week {a.ES} ({a.start_date})", hoverinfo="text")
            continue
        fig.add_bar(x=[(a.finish_date - a.start_date).days * 86400000], base=[a.start_date], y=[lab], orientation="h",
                    marker_color=ui.STATUS["critical"] if a.critical else ui.SERIES[0], showlegend=False,
                    hovertext=f"{a.id} {a.name}<br>{a.phase}<br>ES {a.ES} - EF {a.EF} wk ({a.start_date} - {a.finish_date})<br>float {a.float} wk",
                    hoverinfo="text")
    if base is not None:
        b = base.set_index("id")
        for a, lab in zip(df.itertuples(), y):
            if a.kind != "milestone" and a.id in b.index:
                r = b.loc[a.id]
                fig.add_scatter(x=[r.start_date, r.finish_date], y=[lab, lab], mode="lines", line=dict(color="#9ca3af", width=3, dash="dot"),
                                showlegend=False, hoverinfo="skip")
    fig.update_layout(height=height, xaxis=dict(type="date", title="Date"), yaxis=dict(autorange="reversed"), bargap=0.35,
                      title="Interactive Gantt (CPM): blue = activity, red = critical path, diamond = milestone" + (", dotted = baseline" if base is not None else ""))
    return fig


def render(rs):
    st.title("Project planning and control")
    st.caption("Conceptual schedule for the preferred alternative (illustrative durations; roles only). CPM forward/backward pass by "
               "udp.econ.planning.cpm - the same calculation reconciled against WB3.")
    base = S.simulate()
    st.subheader("Schedule simulation")
    acts = [a for a in PL.ACTIVITIES if a[7] != "milestone"]
    c1, c2 = st.columns([2, 3])
    ver = st.session_state.setdefault("dur_ver", 0)
    with c1:
        edit = st.data_editor(pd.DataFrame({"id": [a[0] for a in acts], "baseline wk": [a[4] for a in acts],
                                            "duration wk": [a[4] for a in acts], "activity": [a[2] for a in acts]}),
                              column_config={"duration wk": st.column_config.NumberColumn("duration wk (edit)", min_value=0, max_value=260, step=1),
                                             "id": st.column_config.TextColumn(width="small"),
                                             "baseline wk": st.column_config.NumberColumn(width="small")},
                              disabled=["id", "activity", "baseline wk"], hide_index=True, key=f"dur_editor_{ver}", height=420)
        st.caption("Example: set A630 (TS breaker + relays procurement) from 52 to 62 weeks -> 135 -> 145 weeks.")
        if st.button("Restore baseline durations", key="dur_restore"):
            st.session_state["dur_ver"] = ver + 1
            st.rerun()
    durations = {r[0]: int(r[2]) for r in edit[["id", "baseline wk", "duration wk"]].itertuples(index=False) if int(r[2]) != int(r[1])}
    try:
        mod = S.simulate(durations)
    except ValueError as e:
        st.error(str(e))
        return
    sb, sm = S.summary(base), S.summary(mod)
    with c2:
        c = st.columns(3)
        ui.kpi(c[0], "Project duration", f"{sm['weeks']}", "weeks", f"baseline {sb['weeks']} ({sm['weeks'] - sb['weeks']:+d})")
        ui.kpi(c[1], "F-14 in service (M3)", f"week {sm['f14_in_service_week']}", "", f"{sm['f14_in_service_date']} (baseline week {sb['f14_in_service_week']})")
        ui.kpi(c[2], "Completion", f"{sm['completion_date']}", "", f"baseline {sb['completion_date']}")
        need = rs.econ_results()["need_calendar_year"]
        if sm["f14_in_service_date"] >= dt.date(need - 1, 12, 1):
            st.error(f"F-14 in service after 1 Dec {need - 1} - misses the {need} need year.")
        else:
            latest = dt.date(need - 1, 12, 1)
            st.success(f"F-14 in service {sm['f14_in_service_date']} - before the {need} winter need year. "
                       f"Margin of M3 to 1 Dec {need - 1}: {(latest - sm['f14_in_service_date']).days // 7} weeks. "
                       f"WB3 'float vs latest start' (whole {sm['weeks']}-week project incl. closeout, M39): "
                       f"{((latest - S.START).days / 7 - sm['weeks']):.0f} weeks.")
        st.markdown(f"Critical path: {' -> '.join(sm['critical'])}")
    st.plotly_chart(gantt(mod, base if durations else None), width="stretch", config={"scrollZoom": True})
    t = mod[["wbs", "id", "name", "phase", "discipline", "duration_wk", "preds", "ES", "EF", "LS", "LF", "float", "critical", "start_date", "finish_date", "deliverable"]].copy()
    t["preds"] = t.preds.apply(lambda p: ", ".join(p))
    st.dataframe(t, hide_index=True, width="stretch", height=360)
    ui.download_df(t, "schedule_cpm.csv", "Export schedule (CSV)")
    tabs = st.tabs(["Milestones", "Procurement", "RACI", "Risks", "Cost & schedule control", "Logs (templates)"])
    with tabs[0]:
        st.dataframe(mod[mod.kind == "milestone"][["id", "name", "ES", "start_date"]], hide_index=True)
    with tabs[1]:
        lt = pd.DataFrame(PL.LEAD_TIMES, columns=["item", "lead time (wk)", "basis", "url"])
        st.dataframe(lt, hide_index=True, width="stretch")
    with tabs[2]:
        r = PL.raci()
        st.dataframe(r, hide_index=True, width="stretch")
        st.caption("Roles: " + "; ".join(PL.ROLES))
    with tabs[3]:
        st.dataframe(PL.risk_register(), hide_index=True, width="stretch")
    with tabs[4]:
        cap = rs.econ_results()["capex"]["base"]
        wb1 = cap["common_initial"] + cap["common_future"] + cap["ALT-C"]
        bac = cap["common_initial"] + cap["ALT-C"]
        st.markdown("**Budget definitions (not interchangeable)**")
        st.dataframe(pd.DataFrame([
            ("Undiscounted capital cost - ALT-C total (WB1)", wb1, "common (phase 1 + N4 + civil) + ALT-C incremental, incl. indirects and contingency"),
            ("less N4 phase-2 works (separate later project)", -cap["common_future"], "not in this schedule's scope"),
            ("Project control budget (BAC) for the scheduled scope", bac, "includes estimate contingency; no separate management reserve"),
            ("Lifecycle PV - ALT-C (WB2)", rs.econ_results()["lcc"]["ALT-C"]["PV"], "discounted, includes O&M, losses, residual - NOT a budget"),
            ("Risk-adjusted P90 PV - ALT-C", rs.econ_results()["monte_carlo"]["percentiles"]["ALT-C"]["90"] if "90" in rs.econ_results()["monte_carlo"]["percentiles"]["ALT-C"]
             else rs.econ_results()["monte_carlo"]["percentiles"]["ALT-C"].get(90), "probabilistic, cost uncertainty only"),
            ("Actual cost to date", None, "no actual data (hypothetical project)")], columns=["quantity", "CAD", "definition"])
            .style.format({"CAD": lambda v: "no data" if v is None or v != v else f"{v:,.0f}"}), hide_index=True, width="stretch")
        status_wk = st.number_input("Status week", 0, 200, 52, key="evm_wk")
        phases = [("1-2 Initiation & studies", ["A100", "A110", "A200", "A210", "A300"], 0.03), ("3 Surveys & approvals", ["A400", "A410", "A420", "A430"], 0.05),
                  ("4 Design", ["A500", "A510", "A520", "A530"], 0.08), ("5 Procurement", ["A600", "A610", "A620", "A630"], 0.40),
                  ("6 Construction", ["A700", "A710", "A720"], 0.40), ("7-8 Commissioning & closeout", ["A800", "A810", "A900"], 0.04)]
        m = mod.set_index("id")
        rows = []
        for ph, ids, sh in phases:
            s0, s1 = m.loc[ids].ES.min(), m.loc[ids].EF.max()
            pv = sh * bac * max(0, min(1, (status_wk - s0) / max(1, s1 - s0)))
            rows.append({"phase": ph, "BAC share": sh, "BAC": sh * bac, "start wk": s0, "finish wk": s1, "PV (planned value)": pv,
                         "% complete": None, "AC": None})
        ev = st.data_editor(pd.DataFrame(rows), disabled=["phase", "BAC share", "BAC", "start wk", "finish wk", "PV (planned value)"],
                            column_config={"% complete": st.column_config.NumberColumn(min_value=0, max_value=100, step=1),
                                           "AC": st.column_config.NumberColumn(min_value=0, step=1000)}, hide_index=True, key="evm_editor")
        ev["EV"] = [r["BAC"] * r["% complete"] / 100 if pd.notna(r["% complete"]) else None for _, r in ev.iterrows()]
        ev["CPI"] = [r["EV"] / r["AC"] if pd.notna(r["EV"]) and pd.notna(r["AC"]) and r["AC"] else None for _, r in ev.iterrows()]
        ev["SPI"] = [r["EV"] / r["PV (planned value)"] if pd.notna(r["EV"]) and r["PV (planned value)"] else None for _, r in ev.iterrows()]
        st.dataframe(ev[["phase", "PV (planned value)", "EV", "AC", "CPI", "SPI"]].style.format(lambda v: "no data" if v is None or v != v else f"{v:,.2f}",
                                                                                     subset=["PV (planned value)", "EV", "AC", "CPI", "SPI"]),
                     hide_index=True, width="stretch")
        st.caption("EV = BAC x % complete; CPI = EV / AC; SPI = EV / PV. Blank inputs mean NO DATA (not zero performance). No actual progress exists for this hypothetical project.")
    with tabs[5]:
        st.caption("Templates only - the example rows in WB3 are ILLUSTRATIVE; no real meetings, RFIs or approvals exist.")
        for k, cols in LOGS.items():
            st.markdown(f"**{k}**")
            st.data_editor(pd.DataFrame(columns=cols), num_rows="dynamic", key=f"log_{k}", width="stretch")
