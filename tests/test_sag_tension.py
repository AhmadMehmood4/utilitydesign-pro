"""Verification of sag-tension calculations against closed-form results."""
import math

import pytest

from udp import conductors as C
from udp import sag_tension as ST


def test_catenary_sag_closed_form():
    # H = 10 kN, w = 10 N/m, L = 100 m -> D = 1000 (cosh 0.05 - 1) = 1.25052 m
    assert ST.sag_catenary(10_000, 10, 100) == pytest.approx(1000 * (math.cosh(0.05) - 1))
    assert ST.sag_parabolic(10_000, 10, 100) == pytest.approx(1.25)


def test_catenary_exceeds_parabola_and_converges():
    for L in (30, 100, 300):
        cat, par = ST.sag_catenary(8000, 7, L), ST.sag_parabolic(8000, 7, L)
        assert cat > par
    # relative error -> 0 as wL/H -> 0
    assert (ST.sag_catenary(8000, 7, 30) - ST.sag_parabolic(8000, 7, 30)) / ST.sag_parabolic(8000, 7, 30) < 1e-4


def test_arc_length_vs_parabolic_slack():
    H, w, L = 9000, 7, 60
    D = ST.sag_catenary(H, w, L)
    assert ST.arc_length_catenary(H, w, L) == pytest.approx(L + 8 * D ** 2 / (3 * L), rel=1e-7)


def test_support_tension_identity():
    # T = H + w*D for a level catenary span (exact identity)
    H, w, L = 9000, 7, 60
    assert ST.support_tension(H, w, L) == pytest.approx(H + w * ST.sag_catenary(H, w, L))


def test_ruling_span_hand_calc():
    assert ST.ruling_span([40, 40, 40]) == pytest.approx(40)
    assert ST.ruling_span([30, 40, 50]) == pytest.approx(math.sqrt(1800))
    with pytest.raises(ValueError):
        ST.ruling_span([30, -5])


def test_ice_load_hand_calc():
    c = C.get("LINNET")
    u = ST.HEAVY_ICE.unit_load(c)
    t, d = 0.0127, c.diameter_m
    w_ice = 913 * 9.80665 * math.pi * t * (d + t)
    assert u["w_ice"] == pytest.approx(w_ice)
    assert u["w_wind"] == pytest.approx(190 * (d + 2 * t))
    assert u["w_res"] == pytest.approx(math.hypot(c.weight_N_per_m + w_ice, 190 * (d + 2 * t)) + 4.38)


def test_change_of_state_identity_both_methods():
    c = C.get("LINNET")
    w = c.weight_N_per_m
    assert ST.change_of_state_parabolic(c, 45, 8000, w, 15, w, 15) == pytest.approx(8000, rel=1e-6)
    assert ST.change_of_state_catenary(c, 45, 8000, w, 15, w, 15) == pytest.approx(8000, rel=1e-6)


def test_heating_reduces_tension_increases_sag():
    c = C.get("PIGEON")
    w = c.weight_N_per_m
    H_hot = ST.change_of_state_catenary(c, 45, 3000, w, 15, w, 75)
    assert H_hot < 3000
    assert ST.sag_catenary(H_hot, w, 45) > ST.sag_catenary(3000, w, 45)


@pytest.mark.parametrize("code", ["RAVEN", "PIGEON", "LINNET", "HAWK"])
@pytest.mark.parametrize("case", [ST.COLD_BARE, ST.HOT_75C, ST.HEAVY_ICE])
def test_parabolic_and_catenary_change_of_state_agree(code, case):
    """Independent methods (closed-form cubic vs numerical length matching)."""
    c = C.get(code)
    w0 = c.weight_N_per_m
    H0 = 0.12 * c.rbs_N
    w = case.unit_load(c)["w_res"]
    hp = ST.change_of_state_parabolic(c, 45, H0, w0, 15, w, case.temp_C)
    hc = ST.change_of_state_catenary(c, 45, H0, w0, 15, w, case.temp_C)
    assert hc == pytest.approx(hp, rel=0.01)


def test_design_tension_respects_every_limit():
    for code in ("PIGEON", "LINNET"):
        c = C.get(code)
        lim = ST.TensionLimits()
        d = ST.design_stringing_tension(c, 42.2, lim)
        rows = {r["case"]: r for r in ST.sag_tension_table(
            c, 42.2, d["H_everyday_N"], [ST.BARE_15C, ST.HEAVY_ICE, ST.COLD_BARE])}
        assert rows[ST.BARE_15C.name]["pct_rbs"] <= lim.everyday_max_pct + 1e-6
        assert rows[ST.HEAVY_ICE.name]["pct_rbs"] <= lim.loaded_max_pct + 1e-6
        assert rows[ST.COLD_BARE.name]["pct_rbs"] <= lim.cold_max_pct + 1e-3


def test_individual_span_sag_scaling():
    assert ST.span_sag_from_ruling(0.5, 2 * 40, 40) == pytest.approx(2.0)


def test_invalid_mechanical_inputs():
    with pytest.raises(ValueError):
        ST.sag_catenary(0, 7, 40)
    with pytest.raises(ValueError):
        ST.LoadCase("bad", 0, ice_mm=-1).unit_load(C.get("RAVEN"))
