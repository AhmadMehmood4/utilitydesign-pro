"""In-memory economics re-evaluation for the Sensitivity page (no files are written; the
engine is udp.econ.analysis - the same code the build uses)."""
from __future__ import annotations

import copy

import pandas as pd

from ...econ import analysis as A
from ...econ import forecast as F


def engine(rs, econ_changes: dict | None = None):
    econ = copy.deepcopy(rs.econ())
    for path, v in (econ_changes or {}).items():
        d = econ
        for k in path[:-1]:
            d = d.setdefault(k, {})
        d[path[-1]] = v
    b = rs.basis()
    fc = rs.forecast()
    return A.Engine(b, econ, fc, out_root=rs.root), econ, b, fc


def evaluate(rs, econ_changes=None, overrides=None, growth=None):
    eng, econ, b, fc = engine(rs, econ_changes)
    st, cap, req = eng.run(overrides=overrides or {}, growth=growth)
    feas = A.feasibility_matrix(st, fc, b, rs.feeders(), econ, out_root=rs.root)
    d = A.decide(st, feas, None, tie_pct=econ.get("decision", {}).get("tie_band", 0.05))
    lcc = pd.DataFrame([{"strategy": k, "PV": v["PV"], "EAC": v["EAC"], "status": feas.set_index("strategy").loc[k, "status"]}
                        for k, v in st.items()])
    return {"st": st, "cap": cap, "feas": feas, "decision": d, "lcc": lcc, "econ": econ}


def monte_carlo(rs, seed: int, n: int):
    eng, econ, b, fc = engine(rs, {("monte_carlo", "seed"): int(seed), ("monte_carlo", "n"): int(n)})
    return A.monte_carlo(eng, econ)


def tornado(rs):
    eng, *_ = engine(rs)
    return A.tornado(eng, A.delta_metric)
