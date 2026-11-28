"""Overhead conductor library.

Phase 2: conductor data now lives in a JSON library under data/references/
with a per-field source attribution (see conductors_southwire.json). The
active library is selected by the design basis key "conductor_library" and
activated by udp.config.load_basis(). Importing this module activates the
default (Southwire) library.

Units (SI): diameter_m [m], area_m2 [m^2], mass_kg_per_m [kg/m], rbs_N [N],
r_ac_ohm_per_km = AC resistance at 75 degC [ohm/km], gmr_m [m], ampacity_A [A],
e_final_Pa [Pa], alpha_per_C [1/degC].
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

MU0_OVER_2PI = 2e-7  # H/m
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LIBRARY = ROOT / "data" / "references" / "conductors_southwire.json"


@dataclass(frozen=True)
class Conductor:
    code: str
    size: str
    stranding: str
    diameter_m: float
    area_m2: float
    mass_kg_per_m: float
    rbs_N: float
    r_ac_ohm_per_km: float
    gmr_m: float
    ampacity_A: float
    e_final_Pa: float
    alpha_per_C: float
    library_id: str = ""

    @property
    def weight_N_per_m(self) -> float:
        return self.mass_kg_per_m * 9.80665

    def x_ohm_per_km(self, gmd_m: float, f_hz: float = 60.0) -> float:
        """Positive-sequence reactance of a transposed 3-phase line:
        X = 2*pi*f * (mu0/2pi) * ln(GMD/GMR)  [ohm/m] -> x1000 for ohm/km"""
        if gmd_m <= self.gmr_m:
            raise ValueError("GMD must exceed conductor GMR")
        return 2 * math.pi * f_hz * MU0_OVER_2PI * math.log(gmd_m / self.gmr_m) * 1000.0


CONDUCTORS: dict[str, Conductor] = {}
ACTIVE_LIBRARY: dict = {"path": None, "id": None}


def load_library(path: str | Path) -> dict[str, Conductor]:
    raw = json.loads(Path(path).read_text())
    lib_id = raw.get("_meta", {}).get("library_id", Path(path).stem)
    out = {}
    for code, d in raw["conductors"].items():
        out[code] = Conductor(code=code, size=d["size"], stranding=d["stranding"],
                              diameter_m=d["diameter_m"], area_m2=d["area_m2"],
                              mass_kg_per_m=d["mass_kg_per_m"], rbs_N=d["rbs_N"],
                              r_ac_ohm_per_km=d["r_ac75_ohm_per_km"], gmr_m=d["gmr_m"],
                              ampacity_A=d["ampacity_A"], e_final_Pa=d["e_final_Pa"],
                              alpha_per_C=d["alpha_per_C"], library_id=lib_id)
    return out


def activate(path: str | Path | None = None) -> None:
    """Make a library the active one (mutates CONDUCTORS in place)."""
    path = Path(path) if path else DEFAULT_LIBRARY
    if not path.is_absolute():
        path = ROOT / path
    lib = load_library(path)
    CONDUCTORS.clear()
    CONDUCTORS.update(lib)
    ACTIVE_LIBRARY.update(path=str(path), id=next(iter(lib.values())).library_id)


def get(code: str) -> Conductor:
    try:
        return CONDUCTORS[code.upper()]
    except KeyError as exc:
        raise KeyError(f"Unknown conductor '{code}'. Options: {sorted(CONDUCTORS)}") from exc


def gmd_from_spacing(d_ab: float, d_bc: float, d_ca: float) -> float:
    """Geometric mean distance of three phase conductors [m]."""
    for d in (d_ab, d_bc, d_ca):
        if d <= 0:
            raise ValueError("Phase spacings must be positive")
    return (d_ab * d_bc * d_ca) ** (1.0 / 3.0)


activate(DEFAULT_LIBRARY)
