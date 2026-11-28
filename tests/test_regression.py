"""Regression tests.

Phase 1 (rev A) baseline -> tests/test_legacy_phase1.py (Phase 1 inputs must
reproduce tests/baseline/phase1_baseline.json exactly).
Phase 2 (rev B) baseline -> this file: current inputs must reproduce
tests/baseline/phase2_baseline.json. A failure means results changed: review
whether the change was intended (and documented in docs/CHANGELOG.md), then
regenerate the baseline deliberately with scripts/make_phase2_baseline.py.
The baseline guards against unintended change; it is not an independent
proof of correctness (that is what the hand-calculation tests are for)."""
import json
from pathlib import Path

import pandapower as pp
import pytest

from udp import assets as A, config as CFG, mechanics as M
from udp.network import build, feeder_results, scenarios_from_basis

BASE = json.loads((Path(__file__).parent / "baseline" / "phase2_baseline.json").read_text())


@pytest.fixture(scope="module")
def basis():
    return CFG.load_basis()


@pytest.mark.parametrize("sid", list(BASE["feeders"]))
def test_feeder_regression(basis, sid):
    sc = next(s for s in scenarios_from_basis(basis) if s.sid == sid)
    net = build(sc, basis)
    pp.runpp(net, numba=False)
    got = {r["feeder"]: r for r in feeder_results(net, basis)}
    for fid, ref in BASE["feeders"][sid].items():
        assert got[fid]["I_head_A"] == pytest.approx(ref["I_head_A"], rel=1e-6)
        assert got[fid]["V_min_pu"] == pytest.approx(ref["V_min_pu"], abs=1e-7)
        assert got[fid]["losses_kW"] == pytest.approx(ref["losses_kW"], rel=1e-6)


def test_mechanical_regression(basis):
    a = A.build_all(basis)
    m = M.run(basis, a)
    assert len(a["poles"]) == BASE["poles_total"]
    for r in m["sections"].itertuples():
        assert r.H_everyday_N == pytest.approx(BASE["H_everyday_N"][f"{r.section_id}/{r.role}"], rel=1e-6)
    assert sorted(m["poles"][m["poles"].guy_required].pole_id) == BASE["guyed_poles"]
    assert m["spans"].clear_margin_m.min() == pytest.approx(BASE["min_clear_margin_m"], abs=1e-6)
