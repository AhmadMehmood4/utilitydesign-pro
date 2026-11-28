"""Regenerate tests/baseline/phase2_baseline.json from the CURRENT design basis.
Only run this deliberately, after reviewing and documenting a result change."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import pandapower as pp
from udp import assets as A, config as CFG, mechanics as M
from udp.network import build, feeder_results, scenarios_from_basis
b = CFG.load_basis()
out = {"_note": "Phase 2 (design basis rev B) regression baseline. Guards against unintended change; not an independent verification.",
       "feeders": {}}
for sc in scenarios_from_basis(b):
    net = build(sc, b); pp.runpp(net, numba=False)
    out["feeders"][sc.sid] = {r["feeder"]: {k: r[k] for k in ("I_head_A", "V_min_pu", "losses_kW")} for r in feeder_results(net, b)}
a = A.build_all(b); m = M.run(b, a)
out["poles_total"] = len(a["poles"])
out["H_everyday_N"] = {f"{r.section_id}/{r.role}": r.H_everyday_N for r in m["sections"].itertuples()}
out["guyed_poles"] = sorted(m["poles"][m["poles"].guy_required].pole_id)
out["min_clear_margin_m"] = float(m["spans"].clear_margin_m.min())
CFG.dump_json(out, ROOT / "tests" / "baseline" / "phase2_baseline.json")
print("written")
