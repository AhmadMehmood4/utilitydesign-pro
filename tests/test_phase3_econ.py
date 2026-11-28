"""Phase 3 tests: cost library, BOM traceability, CAPEX, lifecycle, BESS method, gates,
decision rule, sensitivity, Monte Carlo, schedule and workbook validity.

Uses the committed stage-1 engineering outputs (outputs/tables, outputs/schedules) so the
economics can be tested without re-running the electrical studies."""
import copy
import json
import math
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook

from udp import config as CFG
from udp.econ import analysis as A, forecast as F, lifecycle as L, model as M, planning as PL

ROOT = CFG.ROOT
ALLOWED_CLASS = {"verified public", "manufacturer list price", "historical benchmark", "adjusted international",
                 "illustrative allowance", "unavailable"}


@pytest.fixture(scope="module")
def E():
    econ = M.econ_config()
    b = CFG.load_basis()
    fc = F.forecast(b, econ["forecast"])
    eng = A.Engine(b, econ, fc)
    st, cap, req = eng.run()
    feas = A.feasibility_matrix(st, fc, b, pd.read_csv(ROOT / "outputs/tables/p2_feeders.csv"), econ)
    return {"econ": econ, "b": b, "fc": fc, "eng": eng, "st": st, "cap": cap, "req": req, "feas": feas}


# ------------------------------------------------------------------ cost database
def test_cost_database_fields_and_classification():
    db = pd.read_csv(ROOT / "data/references/cost_database.csv")
    need = {"item_id", "description", "unit", "src_low", "src_base", "src_high", "src_currency", "source_year", "classification",
            "source_name", "url", "location_of_source", "includes_installation", "includes_labour", "includes_shipping", "confidence", "limitations"}
    assert need <= set(db.columns)
    assert db.item_id.is_unique
    assert set(db.classification) <= ALLOWED_CLASS | {"see TX-3PH-PAD"}
    pub = db[db.classification.isin(["verified public", "historical benchmark", "adjusted international"])]
    assert pub.url.fillna("").str.startswith("http").all(), "every public-source item must carry a URL"
    ill = db[db.classification == "illustrative allowance"]
    assert ill.limitations.fillna("").str.contains("ILLUSTRATIVE").all()


def test_cost_library_levels_ordered(E):
    lib = E["eng"].lib
    num = lib[~lib.unit.isin(["factor", "% of BESS equipment"])]
    assert (num.low <= num.base + 1e-9).all() and (num.base <= num.high + 1e-9).all()
    # FX applied to USD items only; escalation only to pre-base-year sources
    assert (lib[lib.src_currency == "USD"].fx_applied == E["econ"]["financial"]["fx_usd_cad"]).all()
    assert (lib[lib.source_year >= 2026].escalation_factor == 1).all()


# ------------------------------------------------------------------ BOM traceability
def test_bom_quantities_trace_to_schedules(E):
    bom = E["eng"].bom.set_index("bom_id")
    S = ROOT / "outputs/schedules"
    poles = pd.read_csv(S / "pole_schedule.csv")
    spans = pd.read_csv(S / "span_schedule.csv")
    tx = pd.read_csv(S / "transformer_schedule.csv")
    assert bom.loc["B-OH-01", "qty"] == len(poles) == 53
    assert bom.loc["B-OH-02", "qty"] == pytest.approx(spans.length_m.sum() / 1000)
    for sid in ("N1", "N2", "N3", "N4"):
        assert bom.loc[f"B-TX-{sid}", "qty"] == (tx.serves == sid).sum()
    assert bom.loc["B-TX-N4", "allocation"] == "FUTURE"
    mto = pd.read_csv(S / "material_takeoff.csv")
    memo = bom[bom.index.str.match(r"B-MEMO-\d")]
    assert not memo.priced.any(), "takeoff items inside the OH assembly must be MEMO (DC-01)"
    assert memo.qty.sum() == pytest.approx(mto[mto.category.isin(["Poles", "OH conductor", "Framing assemblies", "Insulators",
                                                                   "Crossarms", "Guying", "Grounding"])].quantity.sum())


def test_bom_no_double_counting_and_exclusions(E):
    bom = E["eng"].bom
    lib = E["eng"].lib
    priced = bom[bom.priced]
    for ci in priced.cost_item:
        assert ci.split("*")[0] in lib.index
    # each asset priced once per allocation
    assert not priced.duplicated(["allocation", "bom_id"]).any()
    ex = bom[bom.allocation == "EXCLUDED"]
    assert not ex.priced.any() and ex.asset_ids.str.contains("PV-1").any()
    assert set(bom.allocation) <= set(M.ALLOC)


def test_indirects_only_on_rates_without_overheads(E):
    pr, s, cap = E["eng"].capex()
    est = E["econ"]["estimate"]
    pct = est["indirect_engineering_pct"] + est["indirect_pm_cm_pct"] + est["indirect_owner_pct"]
    for alloc, g in pr.groupby("allocation"):
        row = s[(s.allocation == alloc) & (s.level == "base")].iloc[0]
        assert row.indirect == pytest.approx(g.loc[g.includes_overheads != "Y", "direct_base"].sum() * pct)
        assert row.total == pytest.approx(row.direct + row.indirect + row.contingency)


def test_capex_low_base_high_and_alt_a_has_no_increment(E):
    pr, s, _ = E["eng"].capex()
    for alloc, g in s.groupby("allocation"):
        t = g.set_index("level").total
        assert t["low"] <= t["base"] <= t["high"]
    assert "ALT-A" not in set(pr.allocation)


def test_span_change_propagates_to_pole_quantity_and_cost(tmp_path):
    """Experiment 45 -> 38 m: pole count 53 -> 61 must flow into the BOM and the OH cost."""
    from udp import assets as As, mechanics as Me, schedules as Sc
    b = CFG.load_basis()
    b["overhead"]["max_span_m"] = 38.0
    CFG.validate(b)
    a = As.build_all(b)
    mech = Me.run(b, a)
    tr = pd.read_csv(ROOT / "outputs/tables/p2_transformer_results.csv")
    Sc.write_all(b, a, mech, tr, outdir=tmp_path / "outputs" / "schedules")
    econ = M.econ_config()
    lib = M.cost_library(econ)
    bom38 = M.build_bom(b, econ, out_root=tmp_path)
    bom45 = M.build_bom(CFG.load_basis(), econ)
    assert bom38.set_index("bom_id").loc["B-OH-01", "qty"] == 61
    c38 = M.price_bom(bom38, lib, econ)
    c45 = M.price_bom(bom45, lib, econ)
    oh = lambda c: c[c.bom_id.isin(["B-OH-01", "B-OH-02"])].direct_base.sum()
    # +8 structures; the per-km remainder changes only by span-length rounding (< CAD 50)
    assert oh(c38) - oh(c45) == pytest.approx(8 * lib.loc["POLE-HONI", "base"], abs=50)


# ------------------------------------------------------------------ forecast / BESS method
def test_forecast_matches_phase2_year10(E):
    fc = E["fc"].set_index("year")
    f = pd.read_csv(ROOT / "outputs/tables/p2_feeders.csv").set_index(["scenario_id", "feeder"]).I_head_A
    assert fc.loc[10, "F12_F12_I_head_A"] == pytest.approx(f[("S2", "F-12")], abs=0.05)
    assert fc.loc[10, "ALTC_F12_I_head_A"] == pytest.approx(f[("ALT-C", "F-12")], abs=0.05)
    assert fc.loc[10, "ALTC_F14_I_head_A"] == pytest.approx(f[("ALT-C", "F-14")], abs=0.05)
    assert F.need_year(E["fc"]) == E["st"]["ALT-C"]["need_year"] == 8


def test_bess_analytic_gate_agrees_with_hourly_simulation(E):
    v = L.validate_against_simulation(E["b"], E["econ"])
    assert v.agree.all(), v[~v.agree]
    assert v.attrs["k_A_per_MW"] == pytest.approx(20.03, abs=0.05)


def test_original_alt_b_not_overwritten_and_candidates_present(E):
    assert E["b"]["der"]["BESS"]["p_MW"] == 1.0 and E["b"]["der"]["BESS"]["e_MWh"] == 4.0
    keys = [k for k in E["st"] if k.startswith("STAGED")]
    assert "STAGED BESS 1/4" in keys and len(keys) == len(E["econ"]["bess"]["candidates"])


def test_bess_n1_gate_limits_deferral(E):
    st = E["st"]
    # 1 MW with one 0.5 MW block out cannot carry year-10 requirement (~0.87 MW)
    assert st["STAGED BESS 1/4"]["bess_last_year"] < 10
    assert st["STAGED BESS 2/4"]["deferral_years"] > st["STAGED BESS 1/4"]["deferral_years"]


# ------------------------------------------------------------------ lifecycle maths
def test_discounting_year0_and_pv_sum(E):
    cf = E["st"]["ALT-C"]["cf"]
    r = E["econ"]["financial"]["real_discount_rate"]
    assert cf.loc[cf.year == 0, "DF"].iloc[0] == 1.0
    assert E["st"]["ALT-C"]["PV"] == pytest.approx(sum(v / (1 + r) ** t for t, v in zip(cf.year, cf.total)))
    T = E["econ"]["financial"]["study_period_years"]
    assert E["st"]["ALT-C"]["EAC"] == pytest.approx(E["st"]["ALT-C"]["PV"] * r / (1 - (1 + r) ** -T))


def test_nominal_and_real_pv_identical(E):
    i = E["econ"]["financial"]["inflation"]
    r = E["econ"]["financial"]["real_discount_rate"]
    for k, v in E["st"].items():
        assert L.nominal_check(v["cf"], r, i) == pytest.approx(v["PV"], rel=1e-9)


def test_pv_components_sum_to_total(E):
    for k, v in E["st"].items():
        assert sum(v["PV_components"].values()) == pytest.approx(v["PV"])


def test_altc_reduces_losses(E):
    fc = E["fc"]
    assert (fc.ALTC_F12_losses_kW + fc.ALTC_F14_losses_kW < fc.F12_F12_losses_kW).all()


# ------------------------------------------------------------------ gates and decision
def test_gates_reject_alt_a_even_though_cheapest(E):
    fz = E["feas"].set_index("strategy")
    for k in ("REF", "ALT-A", "ALT-A2"):
        assert fz.loc[k, "status"] == "INFEASIBLE"
    assert E["st"]["ALT-A"]["PV"] < E["st"]["ALT-C"]["PV"]
    d = A.decide(E["st"], E["feas"], None)
    assert d["preferred"] not in ("REF", "ALT-A", "ALT-A2")
    assert fz.loc["ALT-C", "status"].startswith("FEASIBLE")
    assert all(fz.loc[k, "status"] == "CONDITIONALLY FEASIBLE" for k in fz.index if k.startswith("STAGED"))


def test_decision_rule_tie_band_behaviour(E):
    st = copy.deepcopy({k: {"PV": v["PV"], "label": v["label"]} for k, v in E["st"].items()})
    feas = E["feas"]
    best_staged = min((v["PV"], k) for k, v in st.items() if k.startswith("STAGED"))[1]
    # conditional option much cheaper than ALT-C -> it wins
    st[best_staged]["PV"] = st["ALT-C"]["PV"] * 0.80
    assert A.decide(st, feas, None, tie_pct=0.05)["preferred"] == best_staged
    # within the tie band -> unconditional ALT-C wins
    st[best_staged]["PV"] = st["ALT-C"]["PV"] * 0.99
    assert A.decide(st, feas, None, tie_pct=0.05)["preferred"] == "ALT-C"
    # with zero tie band the cheapest feasible wins
    assert A.decide(st, feas, None, tie_pct=0.0)["preferred"] == best_staged


def test_economics_change_without_rerunning_power_flow(E, monkeypatch):
    """A unit-cost / FX change must update CAPEX and PV using the cached forecast only."""
    called = {"n": 0}
    import udp.econ.forecast as Fm
    monkeypatch.setattr(Fm, "_solve", lambda *a, **k: called.__setitem__("n", called["n"] + 1))
    econ2 = copy.deepcopy(E["econ"])
    econ2["financial"]["fx_usd_cad"] = 1.50
    fc = Fm.forecast(E["b"], econ2["forecast"])          # cache hit (forecast keys unchanged)
    eng2 = A.Engine(E["b"], econ2, fc)
    st2, cap2, _ = eng2.run()
    assert called["n"] == 0
    assert cap2["ALT-C"] > E["cap"]["ALT-C"] and st2["ALT-C"]["PV"] > E["st"]["ALT-C"]["PV"]


# ------------------------------------------------------------------ sensitivity / risk / MCDA
def test_breakeven_is_a_real_crossing(E):
    eng = E["eng"]
    x, _, _ = A.breakeven(eng, "factor:group:BESS", 0.3, 2.5)
    assert x is not None
    st, _, _ = A._apply(eng, "factor:group:BESS", x)
    assert abs(A.delta_metric(st)) < 2e4


def test_monte_carlo_reproducible(E):
    m1 = A.monte_carlo(E["eng"], E["econ"])
    m2 = A.monte_carlo(E["eng"], E["econ"])
    assert m1["P_ALTC_lower_than_best_staged"] == m2["P_ALTC_lower_than_best_staged"]
    assert m1["seed"] == E["econ"]["monte_carlo"]["seed"]
    for k, p in m1["percentiles"].items():
        assert p[10] <= p[50] <= p[90]


def test_mcda_weights_sum_to_one_and_gates_first(E):
    for prof, w in E["econ"]["mcda"]["profiles"].items():
        assert sum(w.values()) == pytest.approx(1.0)
    R, S, sc = A.mcda(E["st"], E["feas"], E["econ"], E["b"], E["fc"])
    assert not set(sc.strategy) & {"REF", "ALT-A", "ALT-A2"}


def test_schedule_cpm_and_raci():
    s = PL.cpm()
    assert s.EF.max() == s[s.critical].EF.max()
    assert (s["float"] >= 0).all()
    r = PL.raci()
    letters = r[PL.SHORT]
    assert ((letters == "A").sum(axis=1) == 1).all(), "exactly one Accountable role per activity"


# ------------------------------------------------------------------ workbooks
WBS = ["UDP_Engineering_Cost_Estimate.xlsx", "UDP_Lifecycle_Economic_Analysis.xlsx", "UDP_Project_Planning.xlsx"]


@pytest.mark.parametrize("fn", WBS)
def test_workbook_structure_no_macros_no_external_links(fn):
    p = ROOT / "excel" / fn
    assert p.exists()
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        assert not any("vbaProject" in n for n in names)
        assert not any(n.startswith("xl/externalLinks") for n in names)
        wbxml = z.read("xl/workbook.xml").decode()
        assert 'fullCalcOnLoad="1"' in wbxml
    wb = load_workbook(p)
    n = sum(1 for ws in wb.worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("="))
    assert n > 300


def test_wb1_required_sheets():
    wb = load_workbook(ROOT / "excel" / WBS[0])
    req = ["00 Cover", "01 Design Basis", "02 Asset Schedules", "03 Unit Cost Library", "04 BOM", "05 Labour", "06 Civil", "07 Common CAPEX",
           "08 ALT-A CAPEX", "09 ALT-B CAPEX", "10 ALT-C CAPEX", "11 Engineering & Indirects", "12 Summary", "13 Dashboard", "14 References"]
    assert wb.sheetnames == req


def test_excel_recalculation_matches_python():
    rep = json.loads((ROOT / "outputs/econ/excel_validation.json").read_text())
    if rep["overall"] == "SKIPPED":
        pytest.skip("LibreOffice not available when the deliverables were built")
    assert rep["overall"] == "PASS", rep
    for fn, w in rep["workbooks"].items():
        assert not w["errors"], (fn, w["errors"][:5])
        assert all(c["pass"] for c in w["checks"])
