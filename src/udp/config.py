"""Design-basis loading, normalisation and typed accessors.

The design basis (data/inputs/design_basis.json) is the single source of
truth. Every module reads engineering parameters through this module, so a
change in the JSON propagates to calculations, simulations, schedules, GIS
and CAD on the next build. See docs/parameter_propagation.md for the
dependency map and the items that are still NOT propagated.
"""
from __future__ import annotations

import copy
import json
import os
import math
from pathlib import Path

from . import conductors as C

ROOT = Path(__file__).resolve().parents[2]
BASELINE_BASIS = ROOT / "data" / "inputs" / "design_basis.json"
# Experiment support (Phase 3 correction D): UDP_BASIS selects an alternative design
# basis and UDP_OUT_ROOT redirects every generated output (outputs/, gis/, cad/) to a
# separate directory so baseline deliverables are never overwritten by an experiment.
DEFAULT_BASIS = Path(os.environ["UDP_BASIS"]).resolve() if os.environ.get("UDP_BASIS") else BASELINE_BASIS
OUT_ROOT = Path(os.environ["UDP_OUT_ROOT"]).resolve() if os.environ.get("UDP_OUT_ROOT") else ROOT


class DesignBasisError(ValueError):
    pass


def load_basis(path: str | Path | None = None, activate_library: bool = True) -> dict:
    path = Path(path) if path else DEFAULT_BASIS
    if not path.is_absolute():
        path = ROOT / path
    try:
        b = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise DesignBasisError(f"{path.name} is not valid JSON: {e}") from e
    b = normalise(b)
    b["_path"] = str(path)
    if activate_library:
        C.activate(b.get("conductor_library"))
    validate(b)
    return b


def normalise(b: dict) -> dict:
    """Fill keys that Phase 1 (schema 1.0) bases do not have, so legacy bases
    still run. Explicit Phase 2 values always win."""
    b = copy.deepcopy(b)
    s = b["system"]
    ef = b.get("existing_feeder", {})
    if "feeders" not in b:
        b["feeders"] = {
            "F-12": {"status": "existing", "conductor": ef["conductor"], "length_km": ef["length_km"],
                     "n_sections": ef["n_sections"], "existing_peak_MW": ef["existing_peak_MW"],
                     "existing_pf": ef["existing_pf"], "breaker_id": "CB-F12",
                     "planning": {"basis": "pct_of_conductor_ampacity",
                                  "pct": s["feeder_planning_limit_pct_ampacity"]},
                     "emergency_pct_of_ampacity": 100.0, "breaker_continuous_rating_A": None},
            "F-14": {"status": "alternative (ALT-C)", "conductor": "HAWK", "length_km": ef["length_km"],
                     "breaker_id": "CB-F14",
                     "planning": {"basis": "pct_of_conductor_ampacity",
                                  "pct": s["feeder_planning_limit_pct_ampacity"]},
                     "emergency_pct_of_ampacity": 100.0, "breaker_continuous_rating_A": None}}
    if "growth" not in b:
        b["growth"] = {"existing_annual": ef.get("annual_growth", 0.015),
                       "horizon_yr": ef.get("planning_horizon_yr", 10)}
    b.setdefault("conductor_library", "data/references/conductors_southwire.json")
    b.setdefault("meta", {"schema": "UDP-DB-1.0", "revision": "A"})
    return b


def validate(b: dict) -> None:
    errs = []
    s = b["system"]
    if s["v_nominal_kV"] <= 0:
        errs.append("system.v_nominal_kV must be > 0")
    if not 0 < s["mv_v_min_pu"] < 1 < s["mv_v_max_pu"]:
        errs.append("MV voltage band must bracket 1.0 pu")
    for fid, f in b["feeders"].items():
        pct = f["planning"]["pct"]
        if not 0 < pct <= 100:
            errs.append(f"{fid}: planning pct must be in (0, 100]")
        if f["conductor"].upper() not in C.CONDUCTORS:
            errs.append(f"{fid}: conductor {f['conductor']} not in active library")
    for key in ("overhead_trunk", "overhead_branch"):
        if b[key]["conductor"].upper() not in C.CONDUCTORS:
            errs.append(f"{key}: conductor {b[key]['conductor']} not in active library")
    o = b["overhead"]
    if o["max_span_m"] <= o.get("min_span_m", 15.0):
        errs.append("overhead.max_span_m must exceed min_span_m")
    for sid, sd in b["subdivisions"].items():
        if sd["homes"] < 1:
            errs.append(f"{sid}: homes must be >= 1")
    if "der" in b and "BESS" in b["der"]:
        bb = b["der"]["BESS"]
        if not 0 <= bb["soc_min"] < bb["soc_max"] <= 1:
            errs.append("BESS soc_min/soc_max invalid")
        if not 0 < bb["eta_rt"] <= 1:
            errs.append("BESS eta_rt must be in (0, 1]")
    if errs:
        raise DesignBasisError("; ".join(errs))


# ------------------------------------------------------------- accessors
def growth_factor(b: dict, annual: float | None = None) -> float:
    g = b["growth"]
    return (1 + (g["existing_annual"] if annual is None else annual)) ** g["horizon_yr"]


def feeder_ampacity_A(b: dict, fid: str) -> float:
    return C.get(b["feeders"][fid]["conductor"]).ampacity_A


def planning_limit_A(b: dict, fid: str) -> float:
    f = b["feeders"][fid]
    if f["planning"]["basis"] == "pct_of_conductor_ampacity":
        return f["planning"]["pct"] / 100 * feeder_ampacity_A(b, fid)
    if f["planning"]["basis"] == "fixed_A":
        return float(f["planning"]["value_A"])
    raise DesignBasisError(f"unknown planning basis {f['planning']['basis']}")


def emergency_limit_A(b: dict, fid: str) -> float:
    return b["feeders"][fid].get("emergency_pct_of_ampacity", 100.0) / 100 * feeder_ampacity_A(b, fid)


def load_case(b: dict, key: str):
    from .sag_tension import LoadCase
    w = b["weather_cases"][key] if "weather_cases" in b else None
    if w is None:
        from . import sag_tension as ST
        return {"HEAVY": ST.HEAVY_ICE, "EVERYDAY": ST.BARE_15C, "COLD": ST.COLD_BARE,
                "HOT": ST.HOT_75C, "ICE": ST.ICE_NO_WIND}[key]
    return LoadCase(w["name"], w["temp_C"], w.get("ice_mm", 0.0), w.get("wind_Pa", 0.0),
                    w.get("k_N_per_m", 0.0))


def tension_limits(b: dict):
    from .sag_tension import TensionLimits
    t = b.get("tension_limits", {})
    return TensionLimits(**t) if t else TensionLimits()


def demand_model(b: dict):
    from .electrical import ResidentialDemandModel
    dm = b["residential"].get("demand_model")
    return ResidentialDemandModel(**dm) if dm else ResidentialDemandModel()


def wood_pole(b: dict):
    from .poles import WoodPole
    p = b.get("pole")
    if not p:
        return WoodPole(length_m=b["overhead"]["pole_length_m"])
    return WoodPole(length_m=p["length_m"], gl_circumference_m=p["gl_circumference_m"],
                    top_circumference_m=p["top_circumference_m"], fiber_stress_Pa=p["fiber_stress_Pa"])


def load_factors(b: dict):
    from .poles import LoadFactors
    f = b.get("load_factors")
    if not f:
        return LoadFactors()
    return LoadFactors(wind=f["wind"], tension=f["tension"], strength_factor=f["wood_strength_factor"])


def structure_rules(b: dict):
    from .poles import StructureRules
    r = b.get("structure_rules")
    return StructureRules(**r) if r else StructureRules()


def json_safe(obj):
    """Recursively replace NaN/inf with None so json.dumps emits valid JSON."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    if hasattr(obj, "item"):          # numpy scalar
        return json_safe(obj.item())
    return obj


def dump_json(obj, path: Path) -> None:
    Path(path).write_text(json.dumps(json_safe(obj), indent=2, allow_nan=False))
