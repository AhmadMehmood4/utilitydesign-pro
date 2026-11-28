"""Shared UI helpers: engineering visual language, units, status badges, Plotly template.

Colours follow the validated reference palette of the data-viz method (categorical slots in a
fixed order; reserved status colours always paired with a text label)."""
from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#8a6a00"]
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d"}
INK, MUTED, GRID = "#191919", "#666666", "#e5e7eb"
LIMIT = STATUS["critical"]

pio.templates["udp"] = go.layout.Template(layout=dict(
    font=dict(family="Segoe UI, Arial, sans-serif", size=12, color=INK),
    colorway=SERIES, plot_bgcolor="white", paper_bgcolor="white",
    xaxis=dict(gridcolor=GRID, linecolor=MUTED, zeroline=False, ticks="outside"),
    yaxis=dict(gridcolor=GRID, linecolor=MUTED, zeroline=False, ticks="outside"),
    legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, bgcolor="rgba(0,0,0,0)"),
    margin=dict(l=60, r=20, t=100, b=50), hoverlabel=dict(bgcolor="white", font_size=12),
    title=dict(font=dict(size=14), x=0, xanchor="left", y=0.985, yanchor="top")))
pio.templates.default = "udp"

CSS = """
<style>
.block-container{padding-top:1.2rem;padding-bottom:2rem;max-width:1500px}
h1{font-size:1.55rem!important;color:#1f3864}
h2{font-size:1.2rem!important;color:#1f3864;border-bottom:1px solid #d1d5db;padding-bottom:2px}
h3{font-size:1.02rem!important;color:#1f3864}
.udp-banner{background:#fff4e0;border-left:4px solid #f2a600;padding:6px 10px;font-size:0.8rem;color:#5c3d00;margin-bottom:8px}
.udp-kpi{border:1px solid #d1d5db;border-radius:4px;padding:6px 10px;background:#fafafa;min-height:74px}
.udp-kpi .l{font-size:0.72rem;color:#666;text-transform:uppercase;letter-spacing:.02em}
.udp-kpi .v{font-size:1.25rem;font-weight:600;color:#191919}
.udp-kpi .u{font-size:0.8rem;color:#666;margin-left:3px}
.udp-kpi .s{font-size:0.72rem;color:#666}
.udp-badge{display:inline-block;padding:1px 7px;border-radius:3px;font-size:0.75rem;font-weight:600;color:#191919}
.udp-src{font-size:0.72rem;color:#666}
[data-testid="stSidebar"]{background:#f4f6f9}
</style>
"""

DISCLAIMER = ("HYPOTHETICAL PROJECT - PRELIMINARY ENGINEERING - EDUCATIONAL PORTFOLIO WORK. NOT FOR CONSTRUCTION. "
              "No utility, regulatory or professional-engineering review or approval. Assumed planning limits, proxy mechanical "
              "factors and conceptual costs - see Assumptions & Validation.")


def setup():
    st.markdown(CSS, unsafe_allow_html=True)


def banner():
    pass


def kpi(col, label, value, unit="", sub="", help=None):
    col.markdown(f"<div class='udp-kpi' title='{help or ''}'><div class='l'>{label}</div><div class='v'>{value}"
                 f"<span class='u'>{unit}</span></div><div class='s'>{sub}</div></div>", unsafe_allow_html=True)


def badge(text, level):
    """Status text always shown with its colour (never colour alone)."""
    icon = {"good": "&#10003;", "warning": "!", "serious": "!", "critical": "&#10007;"}.get(level, "")
    return f"<span class='udp-badge' style='background:{STATUS.get(level, '#e5e7eb')}33;border:1px solid {STATUS.get(level, '#999')}'>{icon} {text}</span>"


def status_level(status: str) -> str:
    s = str(status).upper()
    if s.startswith("INFEASIBLE") or s in ("FAIL", "FAILED"):
        return "critical"
    if s.startswith("COND") or s in ("UNVERIFIED", "SKIPPED", "DEPENDENCY"):
        return "warning"
    if s.startswith("FEASIBLE") or s in ("PASS", "SUCCESS"):
        return "good"
    return "serious"


def money(x, m=True):
    return f"${x / 1e6:,.2f}" if m else f"${x:,.0f}"


def missing(e):
    st.error(f"Missing engineering output - {e}. No substitute data is shown. Run the corresponding build stage.")


def source(text):
    st.markdown(f"<div class='udp-src'>Source: {text}</div>", unsafe_allow_html=True)


def download_df(df, name, label="Download CSV"):
    st.download_button(label, df.to_csv(index=False).encode(), file_name=name, mime="text/csv", key=f"dl_{name}")
