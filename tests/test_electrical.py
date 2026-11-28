"""Unit tests for distribution electrical calculations (hand-calc checks)."""
import cmath
import math

import pytest

from udp import conductors as C
from udp.electrical import (ResidentialDemandModel, homes_per_transformer, line_current_3ph,
                            loss_3ph_kw, radial_feeder_drop, size_transformer, voltage_drop_3ph)


def test_line_current_hand_calc():
    # I = 1000 kW / (sqrt3 * 27.6 kV * 1.0) = 20.918 A
    assert line_current_3ph(1000, 27.6, 1.0) == pytest.approx(20.918, abs=1e-3)


def test_voltage_drop_approx_vs_exact_phasor():
    """Approximate formula vs exact phasor solution for a 10 km Linnet line."""
    c = C.get("LINNET")
    x = c.x_ohm_per_km(C.gmd_from_spacing(0.76, 0.76, 1.52))
    r, L, pf, vll = c.r_ac_ohm_per_km, 10.0, 0.95, 27.6
    i = line_current_3ph(4000, vll, pf)
    approx = voltage_drop_3ph(i, r, x, L, pf, vll)["dv_pct"]
    # exact: Vs = Vr + I Z  with receiving-end voltage fixed at nominal
    vr = vll * 1000 / math.sqrt(3)
    I = i * cmath.exp(-1j * math.acos(pf))
    vs = vr + I * complex(r, x) * L
    exact = 100 * (abs(vs) - vr) / vr
    assert approx == pytest.approx(exact, abs=0.02)


def test_loss_hand_calc():
    # 3 * 100^2 * 0.2 ohm/km * 5 km = 30 kW
    assert loss_3ph_kw(100, 0.2, 5) == pytest.approx(30.0)


def test_radial_feeder_cumulative():
    segs = [{"length_km": 1, "r": 0.2, "x": 0.4, "load_kw": 500}] * 3
    out = radial_feeder_drop(segs, 27.6, 0.95)
    assert out[0]["I_A"] > out[1]["I_A"] > out[2]["I_A"]
    assert out[-1]["cum_dv_pct"] == pytest.approx(sum(o["dv_pct"] for o in out))


@pytest.mark.parametrize("pf", [0, -0.5, 1.2])
def test_invalid_pf_rejected(pf):
    with pytest.raises(ValueError):
        line_current_3ph(100, 27.6, pf)


def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        voltage_drop_3ph(10, 0.2, 0.4, -1, 0.9, 27.6)
    with pytest.raises(ValueError):
        line_current_3ph(100, 0, 0.9)
    with pytest.raises(ValueError):
        size_transformer(-5)
    with pytest.raises(ValueError):
        ResidentialDemandModel().per_home_kw(0)
    with pytest.raises(ValueError):
        ResidentialDemandModel().per_home_kw(5, ev_penetration=1.5)
    with pytest.raises(ValueError):
        C.gmd_from_spacing(0, 1, 1)
    with pytest.raises(KeyError):
        C.get("NOT_A_CONDUCTOR")


def test_transformer_sizing():
    assert size_transformer(46)["rating_kVA"] == 50
    assert size_transformer(50)["rating_kVA"] == 50
    assert size_transformer(51)["rating_kVA"] == 75
    over = size_transformer(200)
    assert over["ok"] is False and over["loading_pct"] > 100


def test_homes_per_transformer_is_tight():
    m = ResidentialDemandModel()
    n = homes_per_transformer(50, m, pf=0.95, ev_penetration=0.6)
    assert m.group_kw(n, 0.6) / 0.95 <= 50
    assert m.group_kw(n + 1, 0.6) / 0.95 > 50


def test_diversity_reduces_per_home_demand():
    m = ResidentialDemandModel()
    vals = [m.per_home_kw(n) for n in (1, 5, 20, 100, 1000)]
    assert all(a > b for a, b in zip(vals, vals[1:]))
    assert vals[0] == pytest.approx(m.d1_kw)
    assert vals[-1] == pytest.approx(m.dinf_kw, rel=0.06)


def test_reactance_hand_calc():
    # X = 0.0754 * ln(GMD/GMR) ohm/km at 60 Hz
    c = C.get("HAWK")
    gmd = 1.0
    assert c.x_ohm_per_km(gmd) == pytest.approx(2 * math.pi * 60 * 2e-7 * 1000 * math.log(1 / c.gmr_m))
    assert c.x_ohm_per_km(gmd) == pytest.approx(0.0754 * math.log(1 / c.gmr_m), rel=1e-3)
