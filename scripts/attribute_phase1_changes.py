"""Step-wise attribution of Phase 1 -> Phase 2 result changes.
Starts from the frozen Phase 1 basis and applies each Phase 2 input change
cumulatively, re-running the same scenarios after each step.
Run:  python scripts/attribute_phase1_changes.py   (writes outputs/tables/p2_change_attribution.csv)"""
import copy, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import pandas as pd, pandapower as pp
from udp import conductors as C
from udp.config import load_basis, normalise
from udp.network import Scenario, build, summarize, feeder_results

legacy = load_basis(ROOT / "data/inputs/design_basis_phase1_frozen.json")
p2 = load_basis()
g = (1.015) ** 10
scs = {"S2": Scenario("S2", existing_scale=g, buildout=True),
       "S4": Scenario("S4", load_scale=0.3, pv_mw=2.0),
       "ALT-C": Scenario("ALT-C", existing_scale=g, buildout=True, dedicated_feeder=True)}
steps = []
b = copy.deepcopy(legacy); steps.append(("0 Phase 1 inputs (frozen)", copy.deepcopy(b)))
b["conductor_library"] = "data/references/conductors_southwire.json"; steps.append(("1 + Southwire conductor data", copy.deepcopy(b)))
for sd in b["subdivisions"].values(): sd.pop("cable_km", None)
b["ug_layout"] = p2["ug_layout"]; b["switchgear"] = p2["switchgear"]
steps.append(("2 + UG equivalent lengths from loop geometry", copy.deepcopy(b)))
b["der"] = p2["der"]; b["transformer_impedance"] = p2["transformer_impedance"]
steps.append(("3 + PV/BESS step-up transformers modelled", copy.deepcopy(b)))
steps.append(("4 Phase 2 basis (complete)", copy.deepcopy(p2)))
rows = []
for label, bb in steps:
    C.activate(bb["conductor_library"])
    for sid, sc in scs.items():
        net = build(sc, bb); pp.runpp(net, numba=False)
        s = summarize(net, bb)
        rows.append({"step": label, "scenario": sid, "I_max_head_A": round(s["I_head_A"], 3),
                     "V_min_pu": round(s["V_min_pu"], 5), "losses_kW": round(s["losses_kW"], 2)})
C.activate()
df = pd.DataFrame(rows)
df.to_csv(ROOT / "outputs/tables/p2_change_attribution.csv", index=False)
print(df.pivot(index="step", columns="scenario", values=["I_max_head_A", "losses_kW"]).to_string())
