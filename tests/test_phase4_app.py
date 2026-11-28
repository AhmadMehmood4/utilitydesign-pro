"""Phase 4 application tests: startup, pages, services, experiment safety, sensitivities.

The slow tests (marked `slow`) run real background builds through the experiment manager:
an economics-only experiment and a quick engineering experiment with a 38 m maximum span.
They create experiments named ptest-* and delete them afterwards.
"""
import json
import os
import shutil
import time
from pathlib import Path

import pandas as pd
import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
from udp.app.services import data as D, editor as E, experiments as X, schedule as S, econ as EC, report as R  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MAIN = str(ROOT / "src" / "udp" / "app" / "main.py")
PAGES = ["1 Project overview", "2 GIS & infrastructure", "3 Electrical analysis", "4 Mechanical analysis", "5 Design configuration",
         "6 Experiments", "7 Engineering economics", "8 Sensitivity & risk", "9 Project planning", "10 Deliverables & reports",
         "11 Assumptions & validation"]


def _app(page, resultset="Baseline"):
    at = st_testing.AppTest.from_file(MAIN, default_timeout=180)
    at.session_state["page"] = page
    at.session_state["resultset"] = resultset
    at.run()
    return at


# ---------------------------------------------------------------- startup and pages
def test_app_startup_does_not_build():
    """Opening the app must not start a build: no lock files appear and no experiment state changes."""
    before = {e["name"]: e["state"] for e in X.list_experiments()}
    t = time.perf_counter()
    at = _app(PAGES[0])
    elapsed = time.perf_counter() - t
    assert not at.exception
    assert elapsed < 30, f"startup took {elapsed:.1f} s"
    assert {e["name"]: e["state"] for e in X.list_experiments()} == before
    assert not list((ROOT / "experiments").glob("*/.build.lock"))


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_baseline(page):
    at = _app(page)
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]


def test_overview_metrics_match_model_outputs():
    m = D.project_metrics(D.baseline())
    er = json.loads((ROOT / "outputs/econ/econ_results.json").read_text())
    assert m["preferred"] == er["decision"]["preferred"] == "ALT-C"
    assert round(m["pv_pref"]) == round(er["lcc"]["ALT-C"]["PV"]) == 30044041
    assert round(m["capex_pref_total"]) == 33456218
    assert m["n_poles"] == len(pd.read_csv(ROOT / "outputs/schedules/pole_schedule.csv")) == 53
    assert m["schedule_weeks"] == 135 and m["homes"] == 430


def test_metrics_shown_on_overview_page():
    at = _app(PAGES[0])
    text = " ".join(str(m.value) for m in at.markdown)
    assert "30,044,041" in text or "30.04" in text
    assert "ALT-C" in text


# ---------------------------------------------------------------- missing data handling
def test_missing_output_is_reported_not_substituted(tmp_path):
    rs = D.ResultSet(tmp_path, "empty", "empty")
    with pytest.raises(D.MissingOutput):
        rs.feeders()
    with pytest.raises(D.MissingOutput):
        rs.econ_results()


def test_missing_file_page_shows_error_not_exception(tmp_path, monkeypatch):
    d = ROOT / "experiments" / "ptest-missing"
    shutil.rmtree(d, ignore_errors=True)
    (d / "outputs").mkdir(parents=True)
    try:
        at = _app("3 Electrical analysis", "ptest-missing")
        assert not at.exception
        assert at.error and "missing" in at.error[0].value.lower()
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_csv_cache_invalidates_on_file_change(tmp_path):
    p = tmp_path / "outputs" / "tables"
    p.mkdir(parents=True)
    f = p / "x.csv"
    f.write_text("a\n1\n")
    rs = D.ResultSet(tmp_path, "t", "t")
    assert rs.csv("outputs/tables/x.csv").a.tolist() == [1]
    time.sleep(0.01)
    f.write_text("a\n2\n3\n")
    os.utime(f, ns=(time.time_ns(), time.time_ns() + 10_000_000))
    assert rs.csv("outputs/tables/x.csv").a.tolist() == [2, 3]


# ---------------------------------------------------------------- configuration / editor validation
def test_config_loads_and_baseline_values():
    b, e = E.raw_baseline()
    vals = {p.pid: E.get_value(p, b, e) for p in E.PARAMS}
    assert vals["max_span"] == 45.0 and vals["disc"] == pytest.approx(0.043) and vals["tie"] == pytest.approx(0.05)
    assert all(p.unit for p in E.PARAMS), "every editable parameter has a unit"


def test_editor_range_and_dependency_validation():
    assert E.apply_changes({"max_span": 10}).errors                       # below range
    assert E.apply_changes({"disc": 0.5}).errors                          # 50 % discount rate out of range
    assert E.apply_changes({"bess_p": 1.5, "bess_e": 1.0}).errors         # E < P
    assert E.apply_changes({"ev_p1": 0.9, "ev_bo": 0.5}).errors           # phase 1 > build-out
    assert E.apply_changes({"T": 30}).errors == []
    assert E.apply_changes({"nonexistent": 1}).errors
    assert E.apply_changes({"max_span": "abc"}).errors


def test_editor_does_not_mutate_baseline():
    b, e = E.raw_baseline()
    snap = json.dumps(b, sort_keys=True), json.dumps(e, sort_keys=True)
    r = E.apply_changes({"max_span": 38.0, "disc": 0.05, "c_tx1": 25000}, (b, e))
    assert not r.errors and len(r.changes) == 3 and r.needs_engineering
    assert (json.dumps(b, sort_keys=True), json.dumps(e, sort_keys=True)) == snap
    assert r.basis["overhead"]["max_span_m"] == 38.0
    assert r.econ["cost_overrides"]["TX-1PH-PAD"]["src_base"] == 25000


# ---------------------------------------------------------------- experiment safety
@pytest.mark.parametrize("bad", ["../evil", "..", "a/b", "A", "x", "configs", "baseline", "con", "with space", "x" * 41, "a.b", "/abs"])
def test_experiment_name_validation(bad):
    with pytest.raises(X.ExperimentError):
        X.exp_dir(bad)


def _cleanup(name):
    shutil.rmtree(ROOT / "experiments" / name, ignore_errors=True)


def test_experiment_create_refuses_overwrite_and_invalid():
    name = "ptest-dup"
    _cleanup(name)
    try:
        X.create(name, E.apply_changes({"disc": 0.05}), "economics")
        with pytest.raises(X.ExperimentError, match="already exists"):
            X.create(name, E.apply_changes({"disc": 0.06}), "economics")
        with pytest.raises(X.ExperimentError):
            X.create("ptest-bad", E.apply_changes({"max_span": 10}), "full")
        with pytest.raises(X.ExperimentError, match="engineering build"):
            X.create("ptest-bad2", E.apply_changes({"max_span": 40}), "economics")
        assert not (ROOT / "experiments" / "ptest-bad").exists()
        cfg = json.loads((ROOT / "experiments" / name / "config" / "economics.json").read_text())
        assert cfg["financial"]["real_discount_rate"] == 0.05
    finally:
        _cleanup(name)


def test_duplicate_build_refused_by_lock():
    name = "ptest-lock"
    _cleanup(name)
    try:
        d = X.create(name, E.apply_changes({"disc": 0.05}), "economics")
        (d / ".build.lock").write_text(str(os.getpid()))                 # a live PID holds the lock
        with pytest.raises(X.ExperimentError, match="already running"):
            X.start_build(name)
        with pytest.raises(X.ExperimentError):
            X.delete(name)
    finally:
        _cleanup(name)


def test_stale_lock_reported_as_failed_not_success():
    name = "ptest-stale"
    _cleanup(name)
    try:
        d = X.create(name, E.apply_changes({"disc": 0.05}), "economics")
        (d / "status.json").write_text(json.dumps({"state": "running"}))
        (d / ".build.lock").write_text("999999")                          # dead PID
        st = X.read_status(name)
        assert st["state"] == "failed" and "stale" in st["error"]
        assert name not in [n for n in _selectable()]
    finally:
        _cleanup(name)


def _selectable():
    return [e["name"] for e in X.list_experiments() if e["state"] in ("success", "legacy")]


def _wait(name, timeout=900):
    t = time.time()
    while X.read_status(name)["state"] in ("queued", "running", "created"):
        assert time.time() - t < timeout, "build timed out"
        time.sleep(3)
    return X.read_status(name)


def test_failed_build_is_never_valid(monkeypatch):
    """A build whose engine exits non-zero must end 'failed' and not be selectable."""
    name = "ptest-fail"
    _cleanup(name)
    try:
        d = X.create(name, E.apply_changes({"disc": 0.05}), "economics")
        cfg = d / "config" / "economics.json"
        c = json.loads(cfg.read_text())
        c["financial"]["study_period_years"] = "not-a-number"            # corrupt the stored config -> engine error
        cfg.write_text(json.dumps(c))
        X.start_build(name)
        st = _wait(name, 300)
        assert st["state"] == "failed" and st["exit_code"] not in (0, None)
        assert name not in _selectable()
    finally:
        _cleanup(name)


@pytest.mark.slow
def test_economics_experiment_end_to_end_with_isolation():
    name = "ptest-econ"
    _cleanup(name)
    base = X.baseline_hashes()
    try:
        X.create(name, E.apply_changes({"disc": 0.07}), "economics", "test: 7 % discount")
        X.start_build(name)
        st = _wait(name)
        assert st["state"] == "success", X.log_tail(name)
        prov = json.loads((ROOT / "experiments" / name / "provenance.json").read_text())
        assert prov["isolation_check"]["status"] == "PASS"
        assert X.baseline_hashes() == base
        rs = D.for_experiment(name)
        er = rs.econ_results()
        assert er["lcc"]["ALT-C"]["PV"] < 30044041 - 1e5                   # higher discount rate -> lower PV
        v = rs.json("outputs/econ/workbook_validation.json")["summary"]
        assert v["structural"] == "PASS" and v["libreoffice_calculation"] in ("PASS", "SKIPPED")
        with pytest.raises(X.ExperimentError):
            X.start_build(name)                                            # a successful build cannot be rebuilt in place
        at = _app("7 Engineering economics", name)
        assert not at.exception and not at.error
    finally:
        _cleanup(name)


@pytest.mark.slow
def test_quick_engineering_experiment_span38():
    name = "ptest-span38"
    _cleanup(name)
    try:
        X.create(name, E.apply_changes({"max_span": 38.0}), "quick", "test: max span 38 m")
        X.start_build(name)
        st = _wait(name)
        assert st["state"] == "success", X.log_tail(name)
        rs = D.for_experiment(name)
        assert rs.spans().length_m.max() <= 38.0 + 1e-6
        assert len(rs.poles()) == 61                                       # Phase 3 span38 result
        assert len(D.baseline().poles()) == 53
        assert json.loads((ROOT / "experiments" / name / "provenance.json").read_text())["isolation_check"]["status"] == "PASS"
        for page in ("2 GIS & infrastructure", "4 Mechanical analysis", "11 Assumptions & validation"):
            at = _app(page, name)
            assert not at.exception, (page, [e.value for e in at.exception])
    finally:
        _cleanup(name)


# ---------------------------------------------------------------- engineering / economic sensitivities (in memory, same engine)
@pytest.fixture(scope="module")
def rs():
    return D.baseline()


def test_engine_baseline_reproduces_build(rs):
    r = EC.evaluate(rs)
    pv = r["lcc"].set_index("strategy").PV
    for k, v in {"REF": 18180698, "ALT-A2": 18532978, "ALT-C": 30044041, "STAGED BESS 2/4": 29807096}.items():
        assert round(pv[k]) == v
    assert r["decision"]["preferred"] == "ALT-C"


def test_sensitivity_discount_rate(rs):
    lo = EC.evaluate(rs, {("financial", "real_discount_rate"): 0.02})["lcc"].set_index("strategy").PV["ALT-C"]
    hi = EC.evaluate(rs, {("financial", "real_discount_rate"): 0.07})["lcc"].set_index("strategy").PV["ALT-C"]
    assert lo > 30044041 > hi


def test_sensitivity_tie_band(rs):
    assert EC.evaluate(rs, {("decision", "tie_band"): 0.0})["decision"]["preferred"] == "STAGED BESS 2/4"
    assert EC.evaluate(rs, {("decision", "tie_band"): 0.05})["decision"]["preferred"] == "ALT-C"


def test_sensitivity_bess_life(rs):
    b = EC.evaluate(rs)["lcc"].set_index("strategy").PV
    s = EC.evaluate(rs, {("bess", "calendar_life_years"): 10})["lcc"].set_index("strategy").PV
    assert s["STAGED BESS 2/4"] > b["STAGED BESS 2/4"]                    # earlier replacement costs more
    assert s["ALT-C"] == pytest.approx(b["ALT-C"])                        # no BESS in ALT-C


def test_sensitivity_transformer_cost(rs):
    r0 = EC.evaluate(rs)["cap"]
    r1 = EC.evaluate(rs, {("cost_overrides",): {"TX-1PH-PAD": {"src_base": 25000}}})["cap"]
    tot = lambda c, a: c["common_initial"] + c["common_future"] + c[a]   # noqa: E731
    for a in ("ALT-A2", "ALT-C"):
        assert round(tot(r1, a) - tot(r0, a)) == 739521


def test_sensitivity_demand_growth(rs):
    b = EC.evaluate(rs)["lcc"].set_index("strategy").PV
    g = EC.evaluate(rs, growth=0.03)["lcc"].set_index("strategy").PV
    assert g["ALT-C"] > b["ALT-C"]


def test_sensitivity_procurement_duration():
    s0, s1 = S.summary(S.simulate()), S.summary(S.simulate({"A630": 62}))
    assert (s0["weeks"], s0["f14_in_service_week"], str(s0["completion_date"])) == (135, 127, "2029-08-06")
    assert (s1["weeks"], s1["f14_in_service_week"], str(s1["completion_date"])) == (145, 137, "2029-10-15")
    assert S.summary(S.simulate({"A630": 52})) == s0                     # restore
    with pytest.raises(ValueError):
        S.simulate({"A630": -1})


def test_monte_carlo_seeded_reproducible(rs):
    a = EC.monte_carlo(rs, 7, 300)
    b = EC.monte_carlo(rs, 7, 300)
    assert json.dumps(a["percentiles"], sort_keys=True, default=str) == json.dumps(b["percentiles"], sort_keys=True, default=str)


# ---------------------------------------------------------------- charts, export, report
def test_gantt_chart_data():
    from udp.app.views.planning import gantt
    df = S.simulate({"A630": 62})
    fig = gantt(df, S.simulate())
    assert len([t for t in fig.data if t.type == "bar"]) == int((df.kind != "milestone").sum())
    assert len([t for t in fig.data if t.type == "scatter" and t.mode == "markers"]) == int((df.kind == "milestone").sum())
    crit_bars = [t for t, a in zip([t for t in fig.data if t.type == "bar"], df[df.kind != "milestone"].itertuples()) if a.critical]
    assert crit_bars and len({t.marker.color for t in crit_bars}) == 1
    from udp.app import ui
    assert crit_bars[0].marker.color == ui.STATUS["critical"]
    assert len([t for t in fig.data if t.type == "scatter" and t.mode == "lines"]) > 0      # baseline overlay


def test_report_generation_dynamic(rs):
    md, html = R.build(rs)
    for s in ("Executive summary", "Electrical", "Mechanical", "Economic comparison", "Schedule", "Preferred alternative", "background", "demand", "Assumptions", "Next steps"):
        assert s.lower() in md.lower()
    assert "30,044,041" in md and "ALT-C" in md and "135" in md
    assert html.startswith("<!DOCTYPE html>") and "<table" in html
    assert "hypothetical" in md.lower()


def test_report_reflects_experiment():
    if "span38" not in _selectable():
        pytest.skip("span38 example experiment not present")
    md, _ = R.build(D.for_experiment("span38"))
    assert "span38" in md and "61" in md


def test_schedule_export_columns():
    df = S.simulate()
    assert {"ES", "EF", "LS", "LF", "float", "critical", "start_date", "finish_date"} <= set(df.columns)
