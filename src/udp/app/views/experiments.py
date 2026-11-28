"""Page 6 - scenario / experiment manager (isolated builds in experiments/<name>/)."""
import json
import time

import pandas as pd
import streamlit as st

from .. import ui
from ..services import data as D
from ..services import editor as E
from ..services import experiments as X


def _compare(name):
    base, ex = D.baseline(), D.for_experiment(name)
    rows = []

    def add(metric, f, unit, fmt="{:,.2f}"):
        try:
            a, b = f(base), f(ex)
            rows.append({"metric": metric, "unit": unit, "baseline": fmt.format(a) if isinstance(a, (int, float)) else a,
                         name: fmt.format(b) if isinstance(b, (int, float)) else b,
                         "change": fmt.format(b - a) if isinstance(a, (int, float)) and isinstance(b, (int, float)) else ""})
        except Exception as e:
            rows.append({"metric": metric, "unit": unit, "baseline": "", name: f"missing ({e.__class__.__name__})", "change": ""})
    add("Poles", lambda r: len(r.schedule("pole_schedule")), "ea", "{:,.0f}")
    add("Spans", lambda r: len(r.schedule("span_schedule")), "ea", "{:,.0f}")
    add("Max span", lambda r: r.spans().length_m.max(), "m", "{:.3f}")
    add("Guys", lambda r: r.poles().n_guys.sum(), "ea", "{:,.0f}")
    add("Min clearance margin", lambda r: r.spans().clear_margin_m.min(), "m", "{:.2f}")
    add("F-12 head current S2", lambda r: r.feeders().query("scenario_id=='S2' and feeder=='F-12'").I_head_A.iloc[0], "A", "{:.1f}")
    add("F-12 loading S2", lambda r: r.feeders().query("scenario_id=='S2' and feeder=='F-12'").loading_pct_of_planning_limit.iloc[0], "% limit", "{:.1f}")
    add("Need year", lambda r: r.econ_results()["need_calendar_year"], "year", "{:.0f}")
    add("Common capex (yr 0)", lambda r: r.econ_results()["capex"]["base"]["common_initial"], "CAD")
    add("ALT-C incremental capex", lambda r: r.econ_results()["capex"]["base"]["ALT-C"], "CAD")
    add("ALT-C lifecycle PV", lambda r: r.econ_results()["lcc"]["ALT-C"]["PV"], "CAD")
    add("Best staged BESS PV", lambda r: r.econ_results()["lcc"][r.econ_results()["best_staged"]]["PV"] if r.econ_results()["best_staged"] else float("nan"), "CAD")
    add("Preferred", lambda r: r.econ_results()["decision"]["preferred"], "")
    return pd.DataFrame(rows)


def render(rs):
    st.title("Scenario & experiment manager")
    st.caption("Each experiment is an isolated build in experiments/<name>/ with its own configuration, results, workbooks, log and "
               "provenance. The baseline deliverables are hashed before and after every build; any change fails the isolation check. "
               "Builds run in a separate process only when you press Run - never on widget changes.")
    st.subheader("Experiments")
    exps = X.list_experiments()
    if exps:
        st.dataframe(pd.DataFrame(exps), hide_index=True, width="stretch")
    else:
        st.info("No experiments yet.")
    t1, t2 = st.tabs(["Create from pending design changes", "Inspect / run an experiment"])
    with t1:
        pending = st.session_state.get("pending_changes", {})
        res = E.apply_changes(pending)
        st.markdown(f"Pending changes from **5 Design configuration**: {len(res.changes)}")
        if res.changes:
            st.dataframe(pd.DataFrame(res.changes)[["group", "label", "unit", "baseline", "new", "target"]].astype(str), hide_index=True)
        for e in res.errors:
            st.error(e)
        name = st.text_input("Experiment name (lowercase, digits, - or _)", key="exp_name", placeholder="e.g. span38-app")
        modes = list(X.MODES) if res.needs_engineering else list(X.MODES)
        mode = st.selectbox("Build mode", modes, index=modes.index("quick") if res.needs_engineering else 0,
                            format_func=lambda m: X.MODES[m]["label"], key="exp_mode")
        if res.needs_engineering and mode == "economics":
            st.warning("Design-basis changes need an engineering mode.")
        if mode == "quick":
            st.caption("Quick mode skips the multi-day BESS study and CAD; BESS hourly shape / sizing validation are taken from the baseline study. "
                       "Use a full mode when changing loads, PV or BESS.")
        desc = st.text_input("Description (optional)", key="exp_desc")
        if st.button("Create experiment", type="primary", key="exp_create", disabled=not res.changes or bool(res.errors)):
            try:
                X.create(name, res, mode, desc)
                st.success(f"Experiment '{name}' created. Open the second tab to run it.")
            except X.ExperimentError as e:
                st.error(str(e))
    with t2:
        names = [e["name"] for e in exps]
        if not names:
            return
        name = st.selectbox("Experiment", names, key="exp_sel")
        d = X.exp_dir(name)
        st_ = X.read_status(name) if (d / "status.json").exists() else {"state": "legacy (created by the Phase 3 CLI)"}
        prov = json.loads((d / "provenance.json").read_text()) if (d / "provenance.json").exists() else {}
        c = st.columns(4)
        ui.kpi(c[0], "State", st_.get("state", "?"), "")
        ui.kpi(c[1], "Mode", prov.get("mode", "-"), "")
        ui.kpi(c[2], "Elapsed", f"{st_.get('elapsed_s', '-')}", "s")
        ui.kpi(c[3], "Baseline isolation", (prov.get("isolation_check") or {}).get("status", "-"), "",
               f"{(prov.get('isolation_check') or {}).get('files_checked', '')} files hashed")
        if st_.get("error"):
            st.error(st_["error"])
        if prov.get("changes"):
            st.dataframe(pd.DataFrame(prov["changes"])[["label", "unit", "baseline", "new"]].astype(str), hide_index=True)
        b1, b2, b3 = st.columns(3)
        running = st_.get("state") in ("queued", "running")
        if b1.button("Run build", type="primary", disabled=running or st_.get("state") in ("success",) or not prov, key="exp_run"):
            try:
                pid = X.start_build(name)
                st.success(f"Build started (process {pid}).")
                time.sleep(1)
                st.rerun()
            except X.ExperimentError as e:
                st.error(str(e))
        if b2.button("Refresh status / log", key="exp_refresh"):
            st.rerun()
        if b3.button("Delete experiment", disabled=running, key="exp_del"):
            st.session_state["confirm_del"] = name
        if st.session_state.get("confirm_del") == name:
            st.warning(f"Delete experiments/{name}/ permanently? (Baseline is unaffected.)")
            if st.button("Confirm delete", key="exp_del_ok"):
                X.delete(name)
                st.session_state.pop("confirm_del")
                st.rerun()
        st.markdown("**Build log (tail)**")
        st.code(X.log_tail(name, 40) or "(no log yet)", language="text")
        if running:
            st.info("Build running - press Refresh to update the log. The application stays usable meanwhile.")
        if st_.get("state") in ("success", "legacy (created by the Phase 3 CLI)") and (d / "outputs" / "econ" / "econ_results.json").exists():
            st.subheader("Baseline vs experiment")
            cmp = _compare(name)
            st.dataframe(cmp, hide_index=True, width="stretch")
            ui.download_df(cmp, f"{name}_vs_baseline.csv", "Export comparison (CSV)")
            st.caption(f"Select '{name}' as the result set in the sidebar to explore every page with this experiment's results.")
        elif st_.get("state") == "failed":
            st.error("This build FAILED - its outputs are incomplete and are not offered as results.")
