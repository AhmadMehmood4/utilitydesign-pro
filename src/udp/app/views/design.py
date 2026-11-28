"""Page 5 - design configuration editor (validated inputs -> pending changes -> experiment)."""
import pandas as pd
import streamlit as st

from ..services import editor as E


def _widget(p, base_v, cur_v):
    key = f"in_{p.pid}"
    help_ = f"{p.help} Baseline: {base_v * p.scale if p.kind != 'choice' else base_v:g} {p.unit}." if p.kind != "choice" else f"{p.help} Baseline: {base_v}."
    if p.kind == "choice":
        ch = list(p.choices or E.conductor_choices())
        return st.selectbox(f"{p.label} ({p.unit})", ch, index=ch.index(cur_v) if cur_v in ch else 0, key=key, help=help_)
    if p.kind == "int":
        return st.number_input(f"{p.label} ({p.unit})", min_value=int(p.lo), max_value=int(p.hi), value=int(cur_v * p.scale),
                               step=int(p.step or 1), key=key, help=help_) / p.scale
    return st.number_input(f"{p.label} ({p.unit})", min_value=float(p.lo), max_value=float(p.hi), value=float(cur_v * p.scale),
                           step=float(p.step or 0.1), key=key, help=help_, format="%.4g") / p.scale


def render(rs):
    st.title("Design configuration")
    st.caption("Edit supported design inputs. Changes are collected as a PENDING change set; nothing is calculated or written until you "
               "create and run an experiment on the Experiments page. The baseline is never modified. Only inputs that the engineering "
               "engine actually uses are offered (weather cases are always all evaluated; breaker ratings are unknown and not editable).")
    b0, e0 = E.raw_baseline()
    pending = st.session_state.setdefault("pending_changes", {})
    if st.button("Reset all inputs to baseline", key="reset_all"):
        for p in E.PARAMS:
            st.session_state.pop(f"in_{p.pid}", None)
        st.session_state["pending_changes"] = {}
        st.rerun()
    tabs = st.tabs(["Electrical", "Mechanical", "Economic"])
    new = {}
    for tab, grp in zip(tabs, ("Electrical", "Mechanical", "Economic")):
        with tab:
            ps = [p for p in E.PARAMS if p.group == grp]
            cols = st.columns(3)
            for i, p in enumerate(ps):
                base_v = E.get_value(p, b0, e0)
                cur = pending.get(p.pid, base_v)
                with cols[i % 3]:
                    v = _widget(p, base_v, cur)
                if (p.kind == "choice" and v != base_v) or (p.kind != "choice" and abs(float(v) - float(base_v)) > 1e-12 * max(1, abs(float(base_v)))):
                    new[p.pid] = v
    st.session_state["pending_changes"] = new
    res = E.apply_changes(new, (b0, e0))
    st.subheader("Pending change set")
    if res.changes:
        df = pd.DataFrame([{"group": c["group"], "parameter": c["label"], "unit": c["unit"],
                            "baseline": c["baseline"] * c["scale"] if isinstance(c["baseline"], (int, float)) else c["baseline"],
                            "new": c["new"] * c["scale"] if isinstance(c["new"], (int, float)) else c["new"],
                            "requires": "engineering build" if c["target"] == "basis" else "economics only"} for c in res.changes])
        st.dataframe(df.astype({"baseline": str, "new": str}), hide_index=True, width="stretch")
    else:
        st.info("No changes - the configuration equals the baseline.")
    if res.errors:
        for e in res.errors:
            st.error(e)
    elif res.changes:
        st.success("Inputs valid. " + ("An ENGINEERING build is required (design basis changed)." if res.needs_engineering
                                       else "Economics-only recalculation is sufficient."))
        st.markdown("Continue on **6 Experiments** to save this change set as a named experiment and run it.")
