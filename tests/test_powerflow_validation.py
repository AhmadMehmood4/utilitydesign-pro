"""Power-flow and short-circuit validation: pandapower vs independent hand calcs,
plus scenario behaviour checks."""
import math

import pandapower as pp
import pandapower.shortcircuit as sc
import pytest

from udp import conductors as C
from udp.electrical import line_current_3ph, loss_3ph_kw, voltage_drop_3ph
from udp.network import Scenario, build, oh_line_params, summarize
from udp.site import load_basis

SPACING = (0.76, 0.76, 1.52)


def _single_line(p_mw=3.0, pf=0.95, km=10.0, code="LINNET"):
    net = pp.create_empty_network(f_hz=60)
    pp.create_std_type(net, {**oh_line_params(code, SPACING), "c_nf_per_km": 0.0}, code, "line")
    b0, b1 = pp.create_bus(net, 27.6), pp.create_bus(net, 27.6)
    pp.create_ext_grid(net, b0, vm_pu=1.0)
    pp.create_line(net, b0, b1, km, code)
    pp.create_load(net, b1, p_mw, p_mw * math.tan(math.acos(pf)))
    pp.runpp(net, numba=False)
    return net


def test_powerflow_voltage_drop_matches_hand_calc():
    net = _single_line()
    p = oh_line_params("LINNET", SPACING)
    v_r = net.res_bus.vm_pu[1]
    # hand calc uses the actual receiving-end voltage for current
    i = line_current_3ph(3000, 27.6 * v_r, 0.95)
    hand = voltage_drop_3ph(i, p["r_ohm_per_km"], p["x_ohm_per_km"], 10, 0.95, 27.6)["dv_pct"]
    pf_drop = 100 * (1 - v_r)
    assert pf_drop == pytest.approx(hand, abs=0.02)


def test_powerflow_losses_match_3I2R():
    net = _single_line()
    p = oh_line_params("LINNET", SPACING)
    i = net.res_line.i_ka[0] * 1000
    assert net.res_line.pl_mw[0] * 1000 == pytest.approx(loss_3ph_kw(i, p["r_ohm_per_km"], 10), rel=1e-3)


def test_power_balance_full_network():
    net = build(Scenario("bal", buildout=True, pv_mw=2.0, bess_mw=0.5))
    pp.runpp(net, numba=False)
    p_in = net.res_ext_grid.p_mw.sum() + net.res_sgen.p_mw.sum() - net.res_storage.p_mw.sum()
    p_out = net.res_load.p_mw.sum() + net.res_line.pl_mw.sum() + net.res_trafo.pl_mw.sum()
    assert p_in == pytest.approx(p_out, abs=1e-4)


def test_short_circuit_matches_hand_calc():
    """IEC 60909 style: Ik'' = c Un / (sqrt3 |Zs + Zline|), c = 1.1 (MV, max)."""
    b = load_basis()
    s = b["system"]
    net = build(Scenario("sc"), b)
    sc.calc_sc(net, case="max", fault="3ph")
    ts = net.bus.index[net.bus.name == "TS 27.6 kV bus"][0]
    assert net.res_bus_sc.ikss_ka[ts] == pytest.approx(s["source_isc_3ph_kA"], rel=1e-3)
    un = 27.6e3
    zs_mag = 1.1 * un / (math.sqrt(3) * s["source_isc_3ph_kA"] * 1e3)
    xr = s["source_x_over_r"]
    rs = zs_mag / math.sqrt(1 + xr ** 2)
    zs = complex(rs, rs * xr)
    p = oh_line_params("HAWK", SPACING)
    zl = complex(p["r_ohm_per_km"], p["x_ohm_per_km"]) * b["existing_feeder"]["length_km"]
    ik_sp = 1.1 * un / (math.sqrt(3) * abs(zs + zl)) / 1000
    sp = net.bus.index[net.bus.name == "SP"][0]
    assert net.res_bus_sc.ikss_ka[sp] == pytest.approx(ik_sp, rel=0.01)


def test_scenario_behaviour():
    b = load_basis()
    g = 1.015 ** 10
    res = {}
    for sc_ in [Scenario("S0", include_development=False), Scenario("S2", existing_scale=g, buildout=True),
                Scenario("S3", existing_scale=g, buildout=True, bess_mw=1.0),
                Scenario("S4", load_scale=0.3, pv_mw=2.0),
                Scenario("C", existing_scale=g, buildout=True, dedicated_feeder=True)]:
        net = build(sc_, b)
        pp.runpp(net, numba=False)
        res[sc_.name] = summarize(net, b)
    assert not res["S0"]["head_limit_violation"]
    assert res["S2"]["head_limit_violation"]            # overload identified
    assert not res["S3"]["head_limit_violation"]        # BESS mitigates
    assert res["S3"]["I_head_A"] < res["S2"]["I_head_A"]
    assert res["S4"]["P_into_development_MW"] < 0       # reverse flow detected
    assert res["C"]["I_head_A"] < res["S2"]["I_head_A"]  # new feeder relieves F-12
    for r in res.values():
        assert not r["mv_v_violation"]


def test_high_load_stress_creates_voltage_violation():
    """Stress test: tripling all load must push the far end below 0.95 pu."""
    net = build(Scenario("stress", buildout=True, load_scale=3.0))
    pp.runpp(net, numba=False)
    s = summarize(net)
    assert s["mv_v_violation"] and s["V_min_pu"] < 0.95


def test_unknown_trunk_conductor_rejected():
    with pytest.raises(Exception):
        build(Scenario("bad", trunk_conductor="NOT_A_CONDUCTOR"))
