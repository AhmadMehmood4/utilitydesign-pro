"""Legacy reproduction test (Phase 2).

Runs the REFACTORED Phase 2 network code with the FROZEN Phase 1 design basis
and Phase 1 conductor library, and checks that it reproduces the stored
Phase 1 baseline. This proves that differences between Phase 1 and Phase 2
results come from deliberate input changes (documented in
docs/phase1_to_phase2_changes.md), not from refactoring errors."""
import json
from pathlib import Path

import pandapower as pp
import pytest

from udp import conductors as C
from udp.config import load_basis
from udp.network import build, summarize
from udp.studies import alternatives, scenarios

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT / "tests" / "baseline" / "phase1_baseline.json").read_text())


@pytest.fixture(scope="module")
def legacy_basis():
    b = load_basis(ROOT / "data" / "inputs" / "design_basis_phase1_frozen.json")
    yield b
    C.activate()   # restore default (Southwire) library for other tests


@pytest.mark.parametrize("sc", scenarios() + alternatives(), ids=lambda s: s.name[:6])
def test_phase2_code_reproduces_phase1_with_phase1_inputs(sc, legacy_basis):
    C.activate(legacy_basis["conductor_library"])
    net = build(sc, legacy_basis)
    pp.runpp(net, numba=False)
    s = summarize(net, legacy_basis)
    ref = BASE["powerflow"][sc.name]
    assert s["I_head_A"] == pytest.approx(ref["I_head_A"], rel=1e-6)
    assert s["V_min_pu"] == pytest.approx(ref["V_min_pu"], abs=1e-7)
    assert s["losses_kW"] == pytest.approx(ref["losses_kW"], rel=1e-6)
    C.activate()


def test_phase1_sag_tension_reproduced(legacy_basis):
    """Phase 1 stringing tension (whole-line ruling span) with Phase 1 conductor data."""
    from udp import sag_tension as ST
    from udp.site import pole_schedule
    C.activate(legacy_basis["conductor_library"])
    ps = pole_schedule(legacy_basis)
    assert len(ps) == BASE["poles_total"]
    for code, prefix in (("LINNET", "T"), ("PIGEON", "B")):
        rs = ST.ruling_span(ps[ps.pole_id.str.startswith(prefix)].span_back_m.dropna().tolist())
        d = ST.design_stringing_tension(C.get(code), rs)
        assert d["H_everyday_N"] == pytest.approx(BASE["sag_H_everyday_N"][code], rel=1e-4)
    C.activate()
