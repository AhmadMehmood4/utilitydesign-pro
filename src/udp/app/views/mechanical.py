"""Page 4 - mechanical analysis (spans, tension sections, sag/clearance, pole loading screening)."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .. import ui
from ..services import data as D

CASES = ["EVERYDAY", "COLD", "HOT", "ICE", "HEAVY"]


def render(rs):
    st.title("Mechanical analysis (screening)")
    b = rs.basis()
    lf = b["load_factors"]
    st.caption(f"Ruling-span change of state + inclined catenary per span; vector pole loads. Load factors (PROXY, NESC Grade-B style; CSA not verified): "
               f"wind {lf['wind']}, tension {lf['tension']}, vertical {lf['vertical']}, wood strength {lf['wood_strength_factor']}. "
               f"Clearance screening value {b['overhead']['min_ground_clearance_m']} m is a PLACEHOLDER. Results are screening, not compliance.")
    sp, po, sec = rs.spans(), rs.poles(), rs.sections()
    c = st.columns(6)
    ui.kpi(c[0], "Spans", f"{len(sp)}", "", f"max design span {b['overhead']['max_span_m']:g} m")
    ui.kpi(c[1], "Span length", f"{sp.length_m.min():.1f}-{sp.length_m.max():.1f}", "m")
    ui.kpi(c[2], "Max 75 C sag", f"{sp.sag_HOT_m.max():.2f}", "m")
    ui.kpi(c[3], "Min clearance margin", f"{sp.clear_margin_m.min():.2f}", "m", "vs placeholder")
    ui.kpi(c[4], "Structures flagged", f"{int(po.further_assessment.astype(str).eq('True').sum())}", "", "further assessment")
    ui.kpi(c[5], "Preliminary guys", f"{int(po.n_guys.sum())}", "")
    comp = None
    others = [e for e in ("span38",) if (D.ROOT / "experiments" / e / "outputs" / "tables" / "p2_span_results.csv").exists()]
    if rs.experiment is None and others:
        if st.checkbox("Compare with the SPAN38 example experiment (max span 38 m)", value=False, key="cmp38"):
            comp = D.for_experiment("span38")
    c1, c2 = st.columns(2)
    fig = go.Figure()
    fig.add_histogram(x=sp.length_m, name=rs.label, marker_color=ui.SERIES[0], xbins=dict(size=1))
    if comp is not None:
        fig.add_histogram(x=comp.spans().length_m, name="span38", marker_color=ui.SERIES[1], xbins=dict(size=1), opacity=0.7)
    fig.update_layout(title="Span length distribution", xaxis_title="Span length (m)", yaxis_title="Spans", barmode="overlay", height=360)
    c1.plotly_chart(fig, width="stretch")
    t = sec.melt(id_vars=["section_id"], value_vars=[f"H_{k}_N" for k in CASES], var_name="case", value_name="H")
    t["case"] = t.case.str[2:-2]
    fig = go.Figure()
    for i, s in enumerate(sec.section_id):
        d = t[t.section_id == s]
        fig.add_bar(x=d.case, y=d.H / 1000, name=s, marker_color=ui.SERIES[i])
    fig.update_layout(title="Horizontal conductor tension by weather case (per tension section)", yaxis_title="H (kN)", barmode="group", height=360)
    c2.plotly_chart(fig, width="stretch")
    st.subheader("Span inspector - sag profile")
    sid = st.selectbox("Span", sp.span_id.tolist(), key="mech_span")
    s = sp[sp.span_id == sid].iloc[0]
    L = s.length_m
    x = np.linspace(0, L, 61)
    h_att = b["overhead"]["pole_length_m"] - (b["overhead"]["pole_length_m"] * 0.1 + 0.61) - b["overhead"]["primary_attach_below_top_m"]
    fig = go.Figure()
    for i, k in enumerate(CASES):
        sag = s[f"sag_{k}_m"]
        y = s.ground_start_m + (s.ground_end_m - s.ground_start_m) * x / L + h_att - 4 * sag * x * (L - x) / L ** 2
        fig.add_scatter(x=x, y=y, name=f"{k} (sag {sag:.2f} m)", line=dict(color=ui.SERIES[i]))
    gy = s.ground_start_m + (s.ground_end_m - s.ground_start_m) * x / L
    fig.add_scatter(x=x, y=gy, name="ground", line=dict(color="#6b7280", width=2), fill="tozeroy", fillcolor="rgba(107,114,128,0.12)")
    fig.add_scatter(x=x, y=gy + s.req_clear_phase_m, name=f"screening clearance {s.req_clear_phase_m:g} m (placeholder)", line=dict(color=ui.LIMIT, dash="dash"))
    fig.update_layout(title=f"{sid}: {L:.3f} m, {s.conductor}, ruling span {s.ruling_span_m:.2f} m - phase conductor (parabolic display of calculated sags)",
                      xaxis_title="Distance along span (m)", yaxis_title="Height (m, site datum)", height=420)
    st.plotly_chart(fig, width="stretch")
    ui.source("p2_span_results.csv: sag per weather case from the engine's catenary calculation; the curve shape is drawn as a parabola through the "
              "calculated mid-span sag (display only). Attachment height from the design-basis pole length and setting-depth rule.")
    st.subheader("Pole loading and guying (screening)")
    c1, c2 = st.columns([3, 2])
    fig = go.Figure(go.Bar(x=po.pole_id, y=po.utilization_unguyed,
                           marker_color=[ui.STATUS["critical"] if a == True or str(a) == "True" else ui.SERIES[0] for a in po.further_assessment],
                           customdata=po[["governing_case", "n_guys", "structural_status"]],
                           hovertemplate="%{x}: %{y:.2f}<br>%{customdata[0]}<br>guys %{customdata[1]}<br>%{customdata[2]}"))
    fig.add_hline(y=1.0, line=dict(color=ui.LIMIT, dash="dash"), annotation_text="factored moment = assumed capacity")
    fig.update_layout(title="Unguyed ground-line moment utilization (factored / assumed capacity)", yaxis_title="Utilization (-)", yaxis_type="log", height=400)
    c1.plotly_chart(fig, width="stretch")
    pid = c2.selectbox("Pole", po.pole_id.tolist(), key="mech_pole")
    r = po[po.pole_id == pid].iloc[0]
    c2.dataframe(pd.DataFrame({"quantity": ["governing case", "transverse load (N)", "longitudinal load (N)", "factored moment (kNm)",
                                            "assumed capacity (kNm)", "utilization unguyed", "guys", "guy utilization", "status"],
                               "value": [r.governing_case, f"{r.transverse_N:,.0f}", f"{r.longitudinal_N:,.0f}", f"{r.M_factored_kNm:.2f}",
                                         f"{r.M_capacity_factored_kNm:.2f}", f"{r.utilization_unguyed:.3f}", int(r.n_guys),
                                         f"{r.guy_utilization:.3f}" if pd.notna(r.guy_utilization) else "-", r.structural_status]}),
                 hide_index=True, width="stretch")
    flagged = po[po.further_assessment.astype(str) == "True"][["pole_id", "screening_reason", "n_guys", "structural_status"]]
    st.markdown(f"**Structures requiring further assessment ({len(flagged)})**")
    st.dataframe(flagged, hide_index=True, width="stretch")
    st.subheader("Clearance margins")
    fig = go.Figure(go.Bar(x=sp.span_id, y=sp.clear_margin_m, marker_color=[ui.STATUS["critical"] if v < 0 else ui.SERIES[2] for v in sp.clear_margin_m]))
    fig.update_layout(title="Minimum clearance margin per span (governing of phases / neutral, vs PLACEHOLDER screening value)",
                      yaxis_title="Margin (m)", height=340, xaxis=dict(showticklabels=False, title="Spans (hover for ID)"))
    st.plotly_chart(fig, width="stretch")
    if comp is not None:
        st.subheader("Baseline vs SPAN38 experiment")
        a, bb = rs.spans(), comp.spans()
        pa, pb = rs.poles(), comp.poles()
        cmp = pd.DataFrame({"metric": ["poles", "spans", "max span (m)", "max 75 C sag (m)", "min clearance margin (m)", "guys", "structures flagged"],
                            "baseline": [len(pa), len(a), a.length_m.max(), a.sag_HOT_m.max(), a.clear_margin_m.min(), pa.n_guys.sum(),
                                         int(pa.further_assessment.astype(str).eq("True").sum())],
                            "span38": [len(pb), len(bb), bb.length_m.max(), bb.sag_HOT_m.max(), bb.clear_margin_m.min(), pb.n_guys.sum(),
                                       int(pb.further_assessment.astype(str).eq("True").sum())]})
        st.dataframe(cmp.style.format({"baseline": "{:.3f}", "span38": "{:.3f}"}), hide_index=True)
