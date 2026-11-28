"""Page 11 - assumptions, provenance and validation status."""
import json
import xml.etree.ElementTree as ET

import pandas as pd
import streamlit as st

from .. import ui
from ..services import data as D
from ..services.report import LIMITATIONS


def _junit(p):
    r = ET.parse(p).getroot()
    s = r if r.tag == "testsuite" else r.find("testsuite")
    return {k: s.get(k) for k in ("tests", "failures", "errors", "skipped", "time", "timestamp")}


def render(rs):
    st.title("Assumptions, provenance and validation")
    tabs = st.tabs(["Limitations", "Assumptions register", "Sources & confidence", "Outstanding issues", "Validation status", "Build & provenance"])
    with tabs[0]:
        st.markdown("**Classification used throughout:** VERIFIED SOURCE (public document cited) - ASSUMPTION (engineering judgement) - "
                    "ILLUSTRATIVE (placeholder value) - PROXY (substitute method/factor) - UNVERIFIED REGULATORY REQUIREMENT - "
                    "CONDITIONAL FEASIBILITY - EXTERNAL DEPENDENCY.")
        for x in LIMITATIONS:
            st.markdown(f"- {x}")
        st.markdown("- Conditional feasibility: every BESS strategy depends on battery availability on peak days.\n"
                    "- External dependencies: TS feeder position/capacity, F-14 route/consents, host-utility criteria.")
    with tabs[1]:
        p = D.ROOT / "docs" / "assumptions_register.csv"
        if p.exists():
            a = pd.read_csv(p)
            q = st.text_input("Filter", key="ass_q")
            if q:
                a = a[a.apply(lambda r: q.lower() in " ".join(map(str, r.values)).lower(), axis=1)]
            st.dataframe(a, hide_index=True, width="stretch", height=520)
        else:
            ui.missing("docs/assumptions_register.csv")
    with tabs[2]:
        lib = rs.csv("outputs/econ/cost_library_cad.csv")
        st.dataframe(lib.groupby(["classification", "confidence"]).size().rename("items").reset_index(), hide_index=True)
        st.dataframe(lib[["item_id", "classification", "confidence", "source_name", "url", "limitations"]], hide_index=True, width="stretch")
        p = D.ROOT / "docs" / "references_register.csv"
        if p.exists():
            st.markdown("**Engineering references register**")
            st.dataframe(pd.read_csv(p), hide_index=True, width="stretch")
    with tabs[3]:
        p = D.ROOT / "docs" / "outstanding_issues_register.csv"
        st.dataframe(pd.read_csv(p), hide_index=True, width="stretch") if p.exists() else ui.missing(p.name)
    with tabs[4]:
        st.markdown("Statuses: **PASS** (executed and met), **FAIL**, **SKIPPED** (not executed - never counted as a pass), "
                    "**UNVERIFIED** (pending a check that can only run elsewhere, e.g. desktop Excel).")
        try:
            v = rs.json("outputs/econ/workbook_validation.json")
            s = v["summary"]
            c = st.columns(4)
            for col, (k, lab) in zip(c, [("structural", "Layer 1 structural (OOXML)"), ("libreoffice_calculation", "Layer 2 LibreOffice recalculation"),
                                         ("native_excel", "Layer 3 native Excel (COM)"), ("excel_compatibility", "Excel compatibility")]):
                col.markdown(f"{lab}<br>{ui.badge(s[k], ui.status_level(s[k]))}", unsafe_allow_html=True)
            rows = []
            for fn, r in v["layer1_structural"].items():
                l2 = v["layer2_libreoffice"].get("workbooks", {}).get(fn, {})
                rows.append({"workbook": fn, "formulas": r["formulas"], "defined names": len(r["defined_names"]), "structural": r["status"],
                             "structural issues": r["n_issues"], "LibreOffice": l2.get("status", "SKIPPED"),
                             "checks passed": f"{sum(c['pass'] for c in l2.get('checks', []))}/{len(l2.get('checks', []))}" if l2 else "-"})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            st.caption("Run scripts\\validate_excel_native.ps1 on Windows with desktop Excel, then `python -m udp.build --only econ`, to change Layer 3 from UNVERIFIED.")
        except D.MissingOutput as e:
            ui.missing(e)
        for name in ("test_results_windows.xml", "test_results_phase4.xml", "test_results_phase3.xml"):
            p = D.ROOT / "outputs" / name
            if p.exists():
                j = _junit(p)
                st.markdown(f"**Automated tests ({name})**: {j['tests']} tests, {j['failures']} failures, {j['errors']} errors, {j['skipped']} skipped, "
                            f"{float(j['time']):.0f} s ({j['timestamp']}) - developer run; rerun locally with scripts\\run_tests.ps1.")
                break
    with tabs[5]:
        for rel in ("outputs/build_timing.json",):
            if rs.has(rel):
                bt = rs.json(rel)
                st.markdown(f"**Last stage-1 build**: {bt['status']} in {bt['total_s']} s")
                st.dataframe(pd.DataFrame(bt["stages"]), hide_index=True)
        if rs.has("outputs/MANIFEST.txt"):
            lines = rs.path("outputs/MANIFEST.txt").read_text().splitlines()
            st.markdown(f"**Output manifest** ({len(lines) - 1} files, SHA-256 prefixes): `{lines[0]}`")
            st.dataframe(pd.DataFrame([l.split("  ", 1) for l in lines[1:] if "  " in l], columns=["sha256 (16)", "file"]), hide_index=True,
                         width="stretch", height=300)
        if rs.experiment:
            p = rs.root / "provenance.json"
            if p.exists():
                st.json(json.loads(p.read_text()))
        else:
            st.markdown(f"Baseline design basis: data/inputs/design_basis.json (revision {rs.basis()['meta'].get('revision')}); "
                        "economics: data/inputs/economics.json; cost library: data/references/cost_database.csv.")
