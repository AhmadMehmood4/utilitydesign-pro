"""UtilityDesign Pro workstation - entry point.

    streamlit run src/udp/app/main.py        (Windows: .\\scripts\\launch_app.ps1)

Opening the application never starts an engineering build: it reads the included baseline
outputs (or a completed experiment's outputs).  Builds run only from the Experiments page.
"""
from __future__ import annotations

import sys
from pathlib import Path

# allow `streamlit run src/udp/app/main.py` without an installed package
_SRC = Path(__file__).resolve().parents[2]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import streamlit as st  # noqa: E402

from udp.app import ui  # noqa: E402
from udp.app.services import data as D  # noqa: E402
from udp.app.services import experiments as X  # noqa: E402

PAGES = {
    "1 Project overview": "overview",
    "2 GIS & infrastructure": "gis",
    "3 Electrical analysis": "electrical",
    "4 Mechanical analysis": "mechanical",
    "5 Design configuration": "design",
    "6 Experiments": "experiments",
    "7 Engineering economics": "economics",
    "8 Sensitivity & risk": "sensitivity",
    "9 Project planning": "planning",
    "10 Deliverables & reports": "deliverables",
    "11 Assumptions & validation": "assumptions",
}

st.set_page_config(page_title="UtilityDesign Pro - Cedar Ridge 27.6 kV", layout="wide", initial_sidebar_state="expanded")
ui.setup()

with st.sidebar:
    st.markdown("### UtilityDesign Pro")
    st.caption("Cedar Ridge 27.6 kV distribution extension - preliminary engineering workstation (hypothetical project)")
    page = st.radio("Page", list(PAGES), key="page", label_visibility="collapsed")
    st.divider()
    exps = [e for e in X.list_experiments() if e["state"] in ("success", "legacy")]
    options = ["Baseline"] + [e["name"] for e in exps]
    src = st.selectbox("Result set", options, key="resultset",
                       help="Baseline = released deliverables. Experiments are isolated builds in experiments/<name>/ "
                            "(only successfully completed builds are listed).")
    rs = D.baseline() if src == "Baseline" else D.for_experiment(src)
    if src != "Baseline":
        st.info(f"Viewing EXPERIMENT '{src}' - not a baseline deliverable.")
    try:
        er = rs.econ_results()
        st.caption(f"Basis rev {rs.basis()['meta'].get('revision')} - preferred: {er['decision']['preferred']}")
    except Exception as e:  # missing outputs are reported on the pages
        st.caption(f"Result set incomplete: {e}")
    st.divider()
    st.caption(ui.DISCLAIMER)

ui.banner()
mod = __import__(f"udp.app.views.{PAGES[page]}", fromlist=["render"])
try:
    mod.render(rs)
except D.MissingOutput as e:
    ui.missing(e)
