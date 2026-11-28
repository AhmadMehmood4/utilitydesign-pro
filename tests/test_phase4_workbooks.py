"""Regression tests for the Phase 3 workbook defects corrected in Phase 4.

* Lifecycle workbook: defined name 'R' (reserved by Excel) removed with every formula using it.
* Conditional-format fills without bgColor (blank Excel Gantt and other highlights).
* Gantt horizon clipped at week 140.
* Unlabelled control-budget definition (WB3 BAC vs WB1 ALT-C total).
The structural layer is pure Python; the sensitivity tests need LibreOffice (skipped, never
passed, when it is absent) and compare the recalculated live formulas with the Python engine
run on the same changed assumptions."""
import copy
import json
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

from udp import config as CFG
from udp.econ import analysis as A, forecast as F, model as M
from udp.econ import xlcheck as XC
from udp.econ.xlvalidate import name_problem, structural, formula_problems

ROOT = CFG.ROOT
XL = ROOT / "excel"
FIX = ROOT / "tests" / "fixtures" / "phase3_defective"
WB1, WB2, WB3 = (XL / f for f in ("UDP_Engineering_Cost_Estimate.xlsx", "UDP_Lifecycle_Economic_Analysis.xlsx", "UDP_Project_Planning.xlsx"))
needs_lo = pytest.mark.skipif(XC.soffice() is None, reason="LibreOffice not available - calculation layer SKIPPED (not a pass)")


# ------------------------------------------------------------------ layer 1 rules
@pytest.mark.parametrize("nm,bad", [("R", True), ("c", True), ("A1", True), ("XFD1048576", True), ("R1C1", True), ("R2", True),
                                    ("DISC_RATE", False), ("FX", False), ("LIM", False), ("START_YEAR", False), ("1ABC", True), ("A B", True)])
def test_excel_defined_name_rules(nm, bad):
    assert (name_problem(nm) is not None) == bad


def test_formula_checker_flags_reserved_name_and_missing_prefix():
    names = {"R", "DISC_RATE"}
    assert any(p.startswith("F5") for p in formula_problems("=1/(1+R)^A5", {"S"}, names))
    assert any(p.startswith("F2") for p in formula_problems("=MINIFS(A1:A3,B1:B3,1)", {"S"}, names))
    assert any(p.startswith("F1") for p in formula_problems("='Missing'!A1", {"S"}, names))
    assert not formula_problems("=1/(1+DISC_RATE)^A5+'S'!B2+SUM(A:A)", {"S"}, names)


def test_layer1_detects_the_phase3_defects():
    """The validator must FAIL the original Phase 3 files for the reported reasons."""
    r2 = structural(FIX / "UDP_Lifecycle_Economic_Analysis.xlsx")
    assert r2["status"] == "FAIL"
    assert any(i.startswith("N2") and "'R'" in i for i in r2["issues"])
    assert sum(i.startswith("F5") for i in r2["issues"]) > 100      # formulas Excel removed
    r3 = structural(FIX / "UDP_Project_Planning.xlsx")
    assert any(i.startswith("C1") and "03 Gantt" in i for i in r3["issues"])


@pytest.mark.parametrize("wb", [WB1, WB2, WB3])
def test_layer1_current_workbooks_pass(wb):
    r = structural(wb)
    assert r["status"] == "PASS", r["issues"][:10]
    assert not any(name_problem(n) for n in r["defined_names"])


def test_validation_report_distinguishes_statuses():
    rep = json.loads((ROOT / "outputs/econ/workbook_validation.json").read_text())
    s = rep["summary"]
    assert s["structural"] == "PASS"
    assert s["libreoffice_calculation"] in ("PASS", "SKIPPED")
    native = ROOT / "outputs/econ/excel_native_validation.json"
    if not native.exists():
        assert s["native_excel"] == "UNVERIFIED" and s["excel_compatibility"] == "UNVERIFIED"


def test_native_expectations_manifest():
    m = json.loads((ROOT / "outputs/econ/excel_native_expectations.json").read_text())["workbooks"]
    assert set(m) == {WB1.name, WB2.name, WB3.name}
    assert "DISC_RATE" in m[WB2.name]["defined_names"] and "R" not in m[WB2.name]["defined_names"]
    assert m[WB3.name]["gantt"]["horizon_weeks"] >= 145


# ------------------------------------------------------------------ Gantt and budget (structure)
def test_gantt_rules_and_horizon():
    wb = load_workbook(WB3)
    ws = wb["03 Gantt"]
    rules = [r for cf in ws.conditional_formatting for r in cf.rules]
    assert len(rules) >= 3
    for r in rules[:3]:
        assert r.dxf.fill.bgColor.rgb not in (None, "00000000")
    last_week = max(c.value for c in ws[5] if isinstance(c.value, int))
    assert last_week + 2 >= 200, "Gantt horizon must accommodate schedule extensions (>= ~4 years)"
    assert str(ws["C6"].value).startswith("='02 Schedule'!G")   # helper table linked to CPM


def test_control_budget_bridge_explains_difference():
    res = json.loads((ROOT / "outputs/econ/econ_results.json").read_text())
    cap = res["capex"]["base"]
    wb1_altc = cap["common_initial"] + cap["common_future"] + cap["ALT-C"]
    bac = cap["common_initial"] + cap["ALT-C"]
    assert wb1_altc - bac == pytest.approx(cap["common_future"])      # the 1.85 M difference = N4 phase 2
    ws = load_workbook(WB3)["14 Cost-Schedule Control"]
    assert ws["B5"].value == pytest.approx(wb1_altc) and ws["B6"].value == pytest.approx(-cap["common_future"])
    assert ws["B7"].value == "=B5+B6"


# ------------------------------------------------------------------ layer 2 sensitivity (live formulas vs Python)
@pytest.fixture(scope="module")
def ENG():
    econ = M.econ_config()
    b = CFG.load_basis()
    fc = F.forecast(b, econ["forecast"])
    eng = A.Engine(b, econ, fc)
    return {"econ": econ, "b": b, "fc": fc, "eng": eng}


def _py(ENG, overrides=None, tie=None):
    st, _, _ = ENG["eng"].run(overrides=overrides or {})
    feas = A.feasibility_matrix(st, ENG["fc"], ENG["b"], pd.read_csv(ROOT / "outputs/tables/p2_feeders.csv"), ENG["econ"])
    d = A.decide(st, feas, None, tie_pct=ENG["econ"]["decision"]["tie_band"] if tie is None else tie)
    return st, d


CF = {"REF": "CF REF-ALT-A", "ALT-A2": "CF ALT-A2", "ALT-C": "CF ALT-C", "STAGED BESS 1/4": "CF Staged 1-4", "STAGED BESS 1.5/4": "CF Staged 1.5-4",
      "STAGED BESS 1.5/6": "CF Staged 1.5-6", "STAGED BESS 2/4": "CF Staged 2-4", "STAGED BESS 2/8": "CF Staged 2-8"}


@needs_lo
@pytest.mark.parametrize("label,changes,overrides,tie", [
    ("discount 7%", {("01 Assumptions", "B6"): 0.07}, {"r": 0.07}, None),
    ("horizon 25 yr", {("01 Assumptions", "B7"): 25}, {"T": 25}, None),
    ("BESS life 10 yr, no cost decline", {("01 Assumptions", "B18"): 10, ("01 Assumptions", "B19"): 0.0}, {"bess_life": 10, "rep_change": 0.0}, None),
    ("tie band 0", {("01 Assumptions", "B33"): 0.0}, {}, 0.0),
    ("F-14 capital +20%", "CAPFDR*1.2", {"feeder_factor": 1.2}, None),
])
def test_lifecycle_workbook_responds_like_python(ENG, tmp_path, label, changes, overrides, tie):
    if changes == "CAPFDR*1.2":
        v = load_workbook(WB2)["02 CAPEX Inputs"]["B9"].value
        changes = {("02 CAPEX Inputs", "B9"): v * 1.2}
    out = XC.recalc_with_changes(WB2, changes, tmp_path)
    st, d = _py(ENG, overrides, tie)
    for key, sheet in CF.items():
        assert out[sheet]["B17"].value == pytest.approx(st[key]["PV"], rel=1e-6), (label, key)
    assert out["09 LCC Comparison"]["D17"].value == d["preferred"], label
    base_pref = json.loads((ROOT / "outputs/econ/econ_results.json").read_text())["decision"]["preferred"]
    # a changed assumption must be flagged against the fixed Python baseline
    assert out["09 LCC Comparison"]["D18"].value == "NOT RECONCILED", label
    if label == "tie band 0":
        assert d["preferred"] == "STAGED BESS 2/4" != base_pref


@needs_lo
def test_lifecycle_workbook_baseline_reconciles(tmp_path):
    out = XC.recalc_with_changes(WB2, {}, tmp_path)
    res = json.loads((ROOT / "outputs/econ/econ_results.json").read_text())
    assert out["09 LCC Comparison"]["D17"].value == "ALT-C"
    assert out["09 LCC Comparison"]["D18"].value == "RECONCILED"
    assert out["CF ALT-C"]["B17"].value == pytest.approx(res["lcc"]["ALT-C"]["PV"], rel=1e-9)
    assert out["CF ALT-C"]["B17"].value == pytest.approx(30044041, abs=1)


@needs_lo
def test_schedule_a630_extension_and_gantt(tmp_path):
    base = XC.recalc_with_changes(WB3, {}, tmp_path / "b")
    mod = XC.recalc_with_changes(WB3, {("02 Schedule", "C25"): 62}, tmp_path / "m")
    assert base["02 Schedule"]["C34"].value == 135 and mod["02 Schedule"]["C34"].value == 145
    assert base["02 Schedule"]["G31"].value == 127 and mod["02 Schedule"]["G31"].value == 137     # M3 F-14 in service
    assert mod["02 Schedule"]["C36"].value == "NOT RECONCILED"
    g_b, g_m = base["03 Gantt"], mod["03 Gantt"]
    assert str(g_m["B3"].value).startswith("Timeline OK: 145")
    row = 6 + [g_b.cell(r, 1).value for r in range(6, 40)].index("A630")
    cells = lambda ws: [ws.cell(row, c).value for c in range(7, ws.max_column + 1)]
    assert sum(1 for v in cells(g_m) if v in (1, 2)) == sum(1 for v in cells(g_b) if v in (1, 2)) + 5   # +10 weeks = +5 columns
    mrow = 6 + [g_b.cell(r, 1).value for r in range(6, 40)].index("M3")
    assert 3 in [g_m.cell(mrow, c).value for c in range(7, g_m.max_column + 1)]                       # milestone marker


@needs_lo
def test_cost_workbook_transformer_change_matches_python(ENG, tmp_path):
    out = XC.recalc_with_changes(WB1, {("03 Unit Cost Library", "G15"): 25000}, tmp_path)
    econ2 = copy.deepcopy(ENG["econ"])
    econ2["cost_overrides"] = {"TX-1PH-PAD": {"src_base": 25000}}
    eng2 = A.Engine(ENG["b"], econ2, ENG["fc"])
    _, s, cap = eng2.capex()
    py_altc = cap["common_initial"] + cap["common_future"] + cap["ALT-C"]
    assert out["12 Summary"]["I9"].value == pytest.approx(py_altc, rel=1e-9)
    base = json.loads((ROOT / "outputs/econ/econ_results.json").read_text())["capex"]["base"]
    delta = py_altc - (base["common_initial"] + base["common_future"] + base["ALT-C"])
    assert delta == pytest.approx(739521, abs=1)                       # value observed by the user in Excel
    assert out["12 Summary"]["B11"].value == "NOT RECONCILED"
