"""Page 2 - GIS & infrastructure explorer (local site grid in metres; NOT a geographic map)."""
import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .. import ui

LAYERS = [  # layer, label, default visible, colour
    ("site_development_boundary", "Development boundary", True, "#9ca3af"),
    ("site_subdivisions", "Residential subdivisions", True, "#c7d2fe"),
    ("site_road_centrelines", "Road centrelines", True, "#6b7280"),
    ("ex_f12_feeder_schematic", "Existing F-12 (schematic)", True, "#111827"),
    ("alt_f14_schematic", "ALT-C F-14 (schematic)", True, ui.SERIES[6]),
    ("oh_primary_lines", "Overhead primary lines", True, ui.SERIES[0]),
    ("ug_cables", "Underground cables", True, ui.SERIES[2]),
    ("oh_guys", "Guys", True, "#a16207"),
    ("oh_poles", "Poles", True, "#1f2937"),
    ("eq_transformers", "Transformers", True, ui.SERIES[1]),
    ("eq_switching_protection", "Switching / protection", True, ui.STATUS["critical"]),
    ("ld_commercial", "Commercial / school / EV hub", True, ui.SERIES[4]),
    ("der_sites", "PV / BESS sites", True, ui.SERIES[3]),
]


def _xy(geom):
    t = geom.geom_type
    if t == "Point":
        return [geom.x], [geom.y]
    if t in ("LineString", "LinearRing"):
        x, y = geom.xy
        return list(x), list(y)
    if t == "Polygon":
        x, y = geom.exterior.xy
        return list(x), list(y)
    xs, ys = [], []
    for g in getattr(geom, "geoms", []):
        a, b = _xy(g)
        xs += a + [None]
        ys += b + [None]
    return xs, ys


def _hover(row, skip=("geometry",)):
    parts = []
    for k, v in row.items():
        if k in skip or v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        parts.append(f"{k}: {v:.3f}" if isinstance(v, float) else f"{k}: {v}")
    return "<br>".join(parts[:14])


def render(rs):
    st.title("GIS & infrastructure explorer")
    st.caption("Generated asset geometry from gis/cedar_ridge_engineering.gpkg, plotted in the LOCAL SITE GRID "
               "(easting/northing in metres, notional origin) - this is not a real geographic location.")
    avail = set(rs.layers())
    c1, c2 = st.columns([1, 4])
    with c1:
        st.markdown("**Layers**")
        vis = {lay: st.checkbox(lab, value=dv, key=f"lay_{lay}") for lay, lab, dv, _ in LAYERS if lay in avail}
        res_layer = st.selectbox("Colour poles by", ["structure", "utilization_unguyed", "n_guys"], key="pole_colour")
    fig = go.Figure()
    loaded = {}
    for lay, lab, _, col in LAYERS:
        if lay not in avail or not vis.get(lay):
            continue
        g = rs.layer(lay)
        loaded[lay] = g
        geoms = g.geometry
        if len(geoms) == 0:
            continue
        gt = geoms.iloc[0].geom_type
        if gt == "Point":
            if lay == "oh_poles" and res_layer in g.columns and res_layer != "structure":
                mk = dict(size=8, color=g[res_layer].astype(float), colorscale="Blues", showscale=True,
                          colorbar=dict(title=res_layer, x=1.02, len=0.5))
            else:
                mk = dict(size=8 if lay == "oh_poles" else 11, color=col, symbol="circle" if lay == "oh_poles" else "square",
                          line=dict(width=1, color="white"))
            fig.add_trace(go.Scatter(x=geoms.x, y=geoms.y, mode="markers", name=lab, marker=mk,
                                     text=[_hover(r) for _, r in g.drop(columns="geometry").iterrows()], hoverinfo="text",
                                     customdata=np.c_[np.full(len(g), lay), g.index]))
        else:
            fill = "toself" if "Polygon" in gt else None
            for i, (geom, (_, r)) in enumerate(zip(geoms, g.drop(columns="geometry").iterrows())):
                xs, ys = _xy(geom)
                fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", name=lab, legendgroup=lay, showlegend=i == 0,
                                         line=dict(color=col, width=3 if lay in ("oh_primary_lines", "ug_cables", "ex_f12_feeder_schematic", "alt_f14_schematic") else 1.2,
                                                   dash="dot" if lay in ("alt_f14_schematic", "ex_f12_feeder_schematic") else None),
                                         fill=fill, fillcolor="rgba(199,210,254,0.25)" if fill else None,
                                         text=_hover(r), hoverinfo="text"))
    fig.update_layout(height=720, xaxis_title="Site easting (m)", yaxis_title="Site northing (m)", dragmode="pan",
                      yaxis=dict(scaleanchor="x", scaleratio=1), legend=dict(orientation="h", x=0, y=-0.12, yanchor="top"), margin=dict(r=10))
    with c2:
        st.plotly_chart(fig, width="stretch", config={"scrollZoom": True, "displaylogo": False})
        ui.source(f"{rs.label}: gis/cedar_ridge_engineering.gpkg (equal-scale axes; scroll to zoom, drag to pan; hover for attributes).")
    st.subheader("Asset inspector and distance measurement")
    poles = rs.layer("oh_poles")
    pr = rs.poles().set_index("pole_id")
    a, b_, c = st.columns(3)
    pid = a.selectbox("Pole", poles.pole_id.tolist(), key="insp_pole")
    row = poles[poles.pole_id == pid].iloc[0]
    a.markdown(f"**{pid}** at E {row.geometry.x:.2f} m, N {row.geometry.y:.2f} m")
    detail = {k: v for k, v in row.drop("geometry").items() if pd.notna(v)}
    if pid in pr.index:
        r = pr.loc[pid]
        detail.update({"governing case": r.governing_case, "factored GL moment (kNm)": round(r.M_factored_kNm, 2),
                       "assumed capacity (kNm)": round(r.M_capacity_factored_kNm, 2), "utilization (unguyed)": round(r.utilization_unguyed, 3),
                       "screening status": r.structural_status})
    a.dataframe(pd.DataFrame(detail.items(), columns=["attribute", "value"]).astype(str), hide_index=True, width="stretch", height=320)
    ids = {f"pole {p}": (g.x, g.y) for p, g in zip(poles.pole_id, poles.geometry)}
    for lay, key in (("eq_transformers", "tx_id"), ("eq_switching_protection", "equip_id")):
        if lay in avail:
            gg = rs.layer(lay)
            k = key if key in gg.columns else gg.columns[0]
            ids.update({f"{lay.split('_')[1]} {i}": (g.x, g.y) for i, g in zip(gg[k], gg.geometry) if g.geom_type == "Point"})
    names = list(ids)
    p1 = b_.selectbox("Measure from", names, index=0, key="m_from")
    p2 = b_.selectbox("to", names, index=1, key="m_to")
    (x1, y1), (x2, y2) = ids[p1], ids[p2]
    b_.metric("Horizontal distance (site grid)", f"{math.hypot(x2 - x1, y2 - y1):.2f} m")
    b_.caption("Straight-line planimetric distance in the local grid (the QGIS project measures the same way, ellipsoid NONE).")
    sp = rs.spans()
    sid = c.selectbox("Span", sp.span_id.tolist(), key="insp_span")
    s = sp[sp.span_id == sid].iloc[0]
    c.dataframe(pd.DataFrame({"quantity": ["length (m)", "conductor", "ruling span (m)", "75 C sag (m)", "heavy-load sag (m)",
                                           "min phase clearance (m)", "clearance margin (m)", "screening"],
                              "value": [f"{s.length_m:.3f}", s.conductor, f"{s.ruling_span_m:.2f}", f"{s.sag_HOT_m:.3f}", f"{s.sag_HEAVY_m:.3f}",
                                        f"{s.min_clear_phase_m:.2f}", f"{s.clear_margin_m:.2f}", s.clearance_status]}),
                 hide_index=True, width="stretch")
