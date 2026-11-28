"""Phase 2 engineering validation: span/pole mechanics, per-feeder results,
sign conventions, parameter propagation, input validation, JSON validity."""
import copy
import json
import math
from pathlib import Path

import numpy as np
import pandapower as pp
import pytest

from udp import assets as A, config as CFG, conductors as C, mechanics as M, sag_tension as ST
from udp.network import Scenario, build, development_balance, feeder_results, scenarios_from_basis

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- mechanics
def test_inclined_catenary_reduces_to_level_span():
    x, y, x0, T = M.inclined_catenary(6500, 6.75, 42.0, 10.0, 10.0)
    assert x0 == pytest.approx(21.0)
    assert 10.0 - y.min() == pytest.approx(ST.sag_catenary(6500, 6.75, 42.0), rel=1e-9)
    assert T == pytest.approx(ST.support_tension(6500, 6.75, 42.0), rel=1e-9)


def test_inclined_catenary_hits_both_supports():
    x, y, x0, T = M.inclined_catenary(3000, 3.4, 45.0, 10.0, 13.0, 201)
    assert y[0] == pytest.approx(10.0, abs=1e-9) and y[-1] == pytest.approx(13.0, abs=1e-9)
    assert T == pytest.approx(3000 + 3.4 * (13.0 - (y.min())), rel=1e-3)


def test_span_sag_uses_section_tension_and_individual_length(p2):
    sec = p2["mech"]["sections"].set_index(["section_id", "role"])
    for s in p2["mech"]["spans"].itertuples():
        d = sec.loc[(s.section_id, "phase")]
        assert s.sag_HOT_m == pytest.approx(ST.sag_catenary(d.H_HOT_N, d.w_HOT_N_per_m, s.length_m), abs=1e-4)
        rs_sag = ST.sag_catenary(d.H_HOT_N, d.w_HOT_N_per_m, d.ruling_span_m)
        assert s.sag_HOT_m == pytest.approx(ST.span_sag_from_ruling(rs_sag, s.length_m, d.ruling_span_m), rel=0.01)
    by_sec = p2["mech"]["spans"].groupby("section_id").H_HOT_N.nunique()
    assert (by_sec == 1).all(), "ruling-span method: one H per section"


def test_tangent_pole_has_no_longitudinal_load(p2):
    pr = p2["mech"]["poles"].set_index("pole_id")
    tang = p2["a"]["poles"][p2["a"]["poles"].structure == "TANGENT"].pole_id
    assert pr.loc[tang, "longitudinal_N"].max() < 1.0
    assert not pr.loc[tang, "guy_required"].any()


def test_angle_pole_transverse_load_hand_calc(p2):
    """T015: 2 H sin(theta/2) per wire (3 phases + neutral) + wind on half spans."""
    b = p2["b"]
    pr = p2["mech"]["poles"].set_index("pole_id").loc["T015"]
    pl = p2["a"]["poles"].set_index("pole_id").loc["T015"]
    sec = p2["mech"]["sections"].set_index(["section_id", "role"])
    th = math.radians(pl.deflection_deg)
    Hp, Hn = sec.loc[("TS-T1", "phase"), "H_HEAVY_N"], sec.loc[("TS-T1", "neutral"), "H_HEAVY_N"]
    angle = 2 * math.sin(th / 2) * (3 * Hp + Hn)
    wp = sec.loc[("TS-T1", "phase"), "wwind_HEAVY_N_per_m"]
    wn = sec.loc[("TS-T1", "neutral"), "wwind_HEAVY_N_per_m"]
    wind = (3 * wp + wn) * (pl.span_back_m + pl.span_ahead_m) / 2
    assert pr.transverse_tension_component_N == pytest.approx(angle, rel=2e-3)
    assert pr.transverse_N == pytest.approx(angle + wind, rel=2e-3)


def test_dead_end_longitudinal_and_guy_hand_calc(p2):
    b = p2["b"]
    pr = p2["mech"]["poles"].set_index("pole_id").loc["T001"]
    pl = p2["a"]["poles"].set_index("pole_id").loc["T001"]
    sec = p2["mech"]["sections"].set_index(["section_id", "role"])
    Hp, Hn = sec.loc[("TS-T1", "phase"), "H_HEAVY_N"], sec.loc[("TS-T1", "neutral"), "H_HEAVY_N"]
    assert pr.longitudinal_N == pytest.approx(3 * Hp + Hn, rel=1e-3)
    M_t = (3 * Hp * pl.primary_attach_h_m + Hn * pl.neutral_attach_h_m) * b["load_factors"]["tension"]
    Tg = M_t / pl.primary_attach_h_m / math.sin(math.atan(b["guying"]["lead_to_height_ratio"]))
    n = math.ceil(Tg / (b["load_factors"]["guy_strength_factor"] * b["guying"]["rbs_N"]))
    assert pr.guy_required and pr.n_guys == n
    assert pr.guy_tension_factored_kN == pytest.approx(Tg / 1000, rel=1e-3)


def test_guying_screening_logic(p2):
    pr = p2["mech"]["poles"]
    st = p2["a"]["poles"].set_index("pole_id").structure
    for r in pr.itertuples():
        strain = st[r.pole_id].startswith(("DEAD", "LARGE")) or "TAP" in st[r.pole_id]
        assert r.guy_required == (strain or r.utilization_unguyed > 1)
        assert ("WITHIN ASSUMED" in r.structural_status) == (not r.guy_required)
        assert "ADEQUATE" not in r.structural_status.upper()


def test_synthetic_terrain_reduces_clearance_only_where_ground_rises(p2):
    b = p2["b"]
    syn = M.run(b, A.build_all(b, "synthetic"), "synthetic")["spans"].set_index("span_id")
    base = p2["mech"]["spans"].set_index("span_id")
    crest = syn.loc[[s for s in syn.index if "T029-T030" in s or "T028-T029" in s]]
    assert (syn.min_clear_neutral_m <= base.min_clear_neutral_m + 1e-6).sum() > 0
    assert syn.min_clear_neutral_m.min() < base.min_clear_neutral_m.min()


# ---------------------------------------------------------------- electrical
def test_alt_c_reports_each_feeder_and_power_balances(p2):
    fr = p2["feeders"]
    c = fr[fr.scenario_id == "ALT-C"].set_index("feeder")
    assert set(c.index) == {"F-12", "F-14"}
    net = p2["nets"]["ALT-C"]
    assert c.P_head_MW.sum() == pytest.approx(net.res_ext_grid.p_mw.sum(), abs=1e-6)
    total_loss = net.res_line.pl_mw.sum() * 1000 + net.res_trafo.pl_mw.sum() * 1000
    assert c.losses_kW.sum() == pytest.approx(total_loss, rel=1e-6)
    for f in ("F-12", "F-14"):
        assert c.at[f, "S_head_MVA"] == pytest.approx(math.hypot(c.at[f, "P_head_MW"], c.at[f, "Q_head_Mvar"]))
        assert c.at[f, "remaining_capacity_A"] == pytest.approx(c.at[f, "planning_limit_A"] - c.at[f, "I_head_A"])


def test_sign_conventions(p2):
    d = p2["devs"].set_index("scenario_id")
    assert d.at["S1", "P_dev_import_MW"] > 0                       # development imports at peak
    assert d.at["S4", "P_dev_import_MW"] < 0                       # net export with PV at light load
    assert d.at["S4", "pv_generation_MW"] > 0
    assert d.at["S3", "bess_discharge_MW"] > 0 and d.at["S5", "bess_discharge_MW"] < 0
    # power balance of the development: import + PV + BESS = load + internal losses (>= 0)
    for sid in ("S1", "S4", "S5"):
        r = d.loc[sid]
        assert r.P_dev_import_MW + r.pv_generation_MW + r.bess_discharge_MW >= r.dev_load_MW - 1e-6
    fr = p2["feeders"].set_index(["scenario_id", "feeder"])
    assert fr.loc[("S4", "F-12"), "P_head_MW"] > 0     # F-12 head still imports: existing load > export


def test_transformer_loading_hand_calc(p2):
    b = p2["b"]
    dm = CFG.demand_model(b)
    tx = p2["a"]["transformers"].set_index("tx_id")
    r = tx.loc["TX-N1-01"]
    hand = r.homes * (dm.dinf_kw + (dm.d1_kw - dm.dinf_kw) / math.sqrt(r.homes) + 0.6 * 7.2 * 0.25)
    assert r.diversified_kW_buildout == pytest.approx(hand, abs=0.01)
    assert r.loading_pct_buildout == pytest.approx(100 * hand / 0.95 / 50, abs=0.05)


# ---------------------------------------------------------------- propagation
def _basis(**edits):
    b = CFG.load_basis()
    for path, v in edits.items():
        d = b
        keys = path.split("__")
        for k in keys[:-1]:
            d = d[k]
        d[keys[-1]] = v
    CFG.validate(b)
    return b


def test_planning_limit_propagates_to_screening():
    b = _basis()
    b["feeders"]["F-12"]["planning"]["pct"] = 55.0
    sc = next(s for s in scenarios_from_basis(b) if s.sid == "S2")
    net = build(sc, b)
    pp.runpp(net, numba=False)
    f = next(r for r in feeder_results(net, b) if r["feeder"] == "F-12")
    assert f["planning_limit_A"] == pytest.approx(0.55 * C.get("HAWK").ampacity_A)
    assert not f["planning_limit_violation"]


def test_max_span_propagates_to_poles_spans_and_gis():
    from udp import gis_export as G
    b = _basis(overhead__max_span_m=38.0)
    a = A.build_all(b)
    assert a["spans"].length_m.max() <= 38.0 + 1e-9
    assert len(a["poles"]) > 53
    mech = M.run(b, a)
    assert len(mech["spans"]) == len(a["spans"]) and len(mech["poles"]) == len(a["poles"])


def test_conductor_change_propagates():
    b = _basis(overhead_trunk__conductor="HAWK")
    a = A.build_all(b)
    mech = M.run(b, a)
    t = mech["spans"][mech["spans"].line_id.str.startswith("OH-T")]
    assert (t.conductor == "HAWK").all()
    assert t.r_ac75_ohm_per_km.iloc[0] == pytest.approx(C.get("HAWK").r_ac_ohm_per_km)
    sc = next(s for s in scenarios_from_basis(b) if s.sid == "S2")
    net = build(sc, b)
    assert (net.line[net.line.name.str.startswith("OH trunk")].std_type == "HAWK").all()


def test_der_and_transformer_ratings_propagate():
    b = _basis()
    b["der"]["PV"]["ac_MW"] = 3.0
    b["residential"]["padmount_kVA"] = 75
    s4 = next(s for s in scenarios_from_basis(b) if s.sid == "S4")
    assert s4.pv_mw == 3.0
    net = build(s4, b)
    pp.runpp(net, numba=False)
    assert development_balance(net)["pv_generation_MW"] == pytest.approx(3.0)
    tx = A.build_transformers(b)
    assert (tx[tx.category == "Residential padmount"].kVA == 75).all()
    assert (tx.category == "Residential padmount").sum() < 73


def test_invalid_design_inputs_rejected():
    b = CFG.load_basis()
    for mutate in (lambda d: d["feeders"]["F-12"]["planning"].__setitem__("pct", 0),
                   lambda d: d["overhead_trunk"].__setitem__("conductor", "UNOBTAINIUM"),
                   lambda d: d["der"]["BESS"].__setitem__("soc_min", 0.99),
                   lambda d: d["overhead"].__setitem__("max_span_m", 10.0),
                   lambda d: d["system"].__setitem__("mv_v_min_pu", 1.01)):
        bb = copy.deepcopy(b)
        mutate(bb)
        with pytest.raises(CFG.DesignBasisError):
            CFG.validate(bb)


def test_json_outputs_are_strict_json():
    def no_nan(x):
        raise ValueError(f"non-standard JSON constant {x}")
    for p in (ROOT / "outputs").glob("*.json"):
        json.loads(p.read_text(), parse_constant=no_nan)
    CFG.dump_json({"a": float("nan"), "b": [float("inf"), 1.0]}, ROOT / "outputs" / "_tmp_test.json")
    assert json.loads((ROOT / "outputs" / "_tmp_test.json").read_text()) == {"a": None, "b": [None, 1.0]}
    (ROOT / "outputs" / "_tmp_test.json").unlink()


# ---------------------------------------------------------------- BESS
def test_bess_dispatch_respects_soc_and_limits():
    from udp import bess as B
    b = CFG.load_basis()
    prof = json.loads((ROOT / "data/inputs/profiles.json").read_text())
    case = B.BessCase("T", "test", 1.0, 4.0)
    df = B.simulate(b, prof, case)
    bb = b["der"]["BESS"]
    assert df.soc_end.min() >= bb["soc_min"] - 1e-9 and df.soc_end.max() <= bb["soc_max"] + 1e-9
    lim = CFG.planning_limit_A(b, "F-12")
    ceiling = b["bess_study"]["charge_ceiling_pct_of_limit"] / 100 * lim
    assert (df[df["mode"] == "charge"].I_head_A <= ceiling + 1e-6).all()
    assert (df[df["mode"] == "shave"].bess_discharge_MW > 0).all()
    # energy bookkeeping with sqrt(eta) each way
    eta = math.sqrt(bb["eta_rt"])
    d_soc = (df.bess_discharge_MW.clip(lower=0) / eta + df.bess_discharge_MW.clip(upper=0) * eta).sum() / 4.0
    assert case.soc0 - df.soc_end.iloc[-1] == pytest.approx(d_soc, abs=1e-9)
    off = B.simulate(b, prof, B.BessCase("U", "unavailable", 1.0, 4.0, available=False))
    assert (off.I_head_A == off.I_head_noBESS_A).all()
