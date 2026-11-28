"""Preliminary sag-tension calculations for bare overhead conductors.

Methods
-------
* Catenary:   y(x) = (H/w) [cosh(w x / H) - 1],   sag D = (H/w)[cosh(wL/2H) - 1]
* Parabolic:  D = w L^2 / (8 H)
* Change of state (parabolic, elastic + thermal, no creep):
      H2^2 [ H2 - H1 + EA w1^2 L^2 / (24 H1^2) + EA*alpha*(t2 - t1) ] = EA w2^2 L^2 / 24
* Change of state (catenary, numerical): equate the unstressed conductor
  length between the two states and solve for H2 with Brent's method.
* Ruling span: RS = sqrt( sum(L^3) / sum(L) )

LIMITATIONS: level spans only in the closed-form sag functions; elastic
modulus is a single linear "final" modulus (no stress-strain polynomials,
no creep, no separate Al/steel behaviour, no high-temperature knee point).
Results are preliminary screening values, not a certified sag-tension design
(that requires e.g. PLS-CADD/SAG10 with manufacturer stress-strain data).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import brentq

from .conductors import Conductor

G = 9.80665
RHO_ICE = 913.0  # kg/m^3 (glaze ice density commonly used in line design)


@dataclass(frozen=True)
class LoadCase:
    name: str
    temp_C: float
    ice_mm: float = 0.0          # radial ice thickness
    wind_Pa: float = 0.0         # wind pressure on projected (iced) diameter
    k_N_per_m: float = 0.0       # additive constant (NESC-style), 0 if not used

    def unit_load(self, c: Conductor) -> dict:
        """Resultant load per metre [N/m] on the conductor."""
        if self.ice_mm < 0 or self.wind_Pa < 0:
            raise ValueError("ice and wind must be non-negative")
        t = self.ice_mm / 1000.0
        d = c.diameter_m
        w_ice = RHO_ICE * G * math.pi * t * (d + t)
        w_vert = c.weight_N_per_m + w_ice
        w_wind = self.wind_Pa * (d + 2 * t)
        w_res = math.hypot(w_vert, w_wind) + self.k_N_per_m
        return {"w_bare": c.weight_N_per_m, "w_ice": w_ice, "w_vert": w_vert,
                "w_wind": w_wind, "w_res": w_res}


# Default load cases (see docs/references_and_assumptions.md ASM-M01..M04).
# HEAVY_ICE uses the NESC (ANSI C2) Rule 250B "Heavy" district values as a
# documented, publicly-described proxy; CSA C22.3 No. 1 loading values must be
# substituted once the standard is available (paywalled).
HEAVY_ICE = LoadCase("Heavy ice + wind (NESC 250B Heavy proxy)", -17.8, 12.7, 190.0, 4.38)
BARE_15C = LoadCase("Everyday, bare, 15 C", 15.0)
COLD_BARE = LoadCase("Cold, bare, -40 C", -40.0)
HOT_75C = LoadCase("Max operating, bare, 75 C", 75.0)
ICE_NO_WIND = LoadCase("Ice only, 0 C (max iced sag)", 0.0, 12.7)


def ruling_span(spans_m: list[float]) -> float:
    if not spans_m or any(s <= 0 for s in spans_m):
        raise ValueError("spans must be positive")
    s = np.asarray(spans_m, dtype=float)
    return float(math.sqrt((s ** 3).sum() / s.sum()))


def sag_catenary(H: float, w: float, L: float) -> float:
    _check(H, w, L)
    return (H / w) * (math.cosh(w * L / (2 * H)) - 1.0)


def sag_parabolic(H: float, w: float, L: float) -> float:
    _check(H, w, L)
    return w * L ** 2 / (8 * H)


def arc_length_catenary(H: float, w: float, L: float) -> float:
    _check(H, w, L)
    return 2 * (H / w) * math.sinh(w * L / (2 * H))


def support_tension(H: float, w: float, L: float) -> float:
    """Maximum tension at a level-span support: T = H cosh(wL/2H)."""
    _check(H, w, L)
    return H * math.cosh(w * L / (2 * H))


def profile_catenary(H: float, w: float, L: float, n: int = 101,
                     attach_height_m: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """Conductor elevation along a level span (x from left support)."""
    x = np.linspace(0, L, n)
    # supports at attach_height, low point at attach_height - sag
    y =attach_height_m - sag_catenary(H, w, L) + (H / w) * (np.cosh(w * (x - L / 2) / H) - 1)
    return x, y


def _check(H, w, L):
    if H <= 0 or w <= 0 or L <= 0:
        raise ValueError("H, w and L must all be positive")


# ------------------------------------------------------- change of state ----
def change_of_state_parabolic(c: Conductor, L: float, H1: float, w1: float, t1: float,
                              w2: float, t2: float) -> float:
    """Solve the classic cubic for H2 [N]."""
    EA = c.e_final_Pa * c.area_m2
    a = -H1 + EA * w1 ** 2 * L ** 2 / (24 * H1 ** 2) + EA * c.alpha_per_C * (t2 - t1)
    b = EA * w2 ** 2 * L ** 2 / 24
    roots = np.roots([1.0, a, 0.0, -b])
    real = [r.real for r in roots if abs(r.imag) < 1e-6 * max(1.0, abs(r.real)) and r.real > 0]
    if not real:
        raise RuntimeError("no positive real root for change-of-state equation")
    return float(max(real))


def _unstressed_length(c: Conductor, L, H, w, t, t_ref=15.0):
    EA = c.e_final_Pa * c.area_m2
    S = arc_length_catenary(H, w, L)
    # average tension along a near-level span ~ H (+ small w*sag term)
    T_avg = H + w * sag_catenary(H, w, L) * 2 / 3
    return S / ((1 + c.alpha_per_C * (t - t_ref)) * (1 + T_avg / EA))


def change_of_state_catenary(c: Conductor, L: float, H1: float, w1: float, t1: float,
                             w2: float, t2: float) -> float:
    U1 = _unstressed_length(c, L, H1, w1, t1)
    f = lambda H2: _unstressed_length(c, L, H2, w2, t2) - U1
    lo, hi = 1.0, c.rbs_N * 2
    return float(brentq(f, lo, hi, xtol=1e-6))


# ---------------------------------------------------- design-tension search ----
@dataclass(frozen=True)
class TensionLimits:
    """Percent-of-RBS limits on SUPPORT tension (design assumptions ASM-M05..M06).

    loaded_max_pct   : heavy ice + wind case (NESC Rule 261H1 style 60 % proxy)
    everyday_max_pct : bare 15 C - aeolian vibration / final-tension proxy
    cold_max_pct     : bare -40 C - conservative cold-curve limit (assumption)
    """
    loaded_max_pct: float = 60.0
    everyday_max_pct: float = 20.0
    cold_max_pct: float = 33.3


def design_stringing_tension(c: Conductor, ruling_span_m: float,
                             limits: TensionLimits = TensionLimits(),
                             loaded: LoadCase = HEAVY_ICE,
                             everyday: LoadCase = BARE_15C,
                             cold: LoadCase = COLD_BARE) -> dict:
    """Largest bare 15 C horizontal tension H0 for which every limit holds.

    Each constraint's support tension rises monotonically with H0, so for each
    one we solve T_case(H0) = limit with Brent's method and keep the minimum.
    """
    L = ruling_span_m
    w0 = everyday.unit_load(c)["w_res"]

    def T_case(H0, lc):
        w = lc.unit_load(c)["w_res"]
        H = change_of_state_catenary(c, L, H0, w0, everyday.temp_C, w, lc.temp_C)
        return support_tension(H, w, L)

    caps = {}
    for lc, pct, label in ((everyday, limits.everyday_max_pct, "everyday (bare 15 C)"),
                           (loaded, limits.loaded_max_pct, "heavy loaded"),
                           (cold, limits.cold_max_pct, "cold (bare -40 C)")):
        target = pct / 100 * c.rbs_N
        caps[f"{label} <= {pct:g}% RBS"] = brentq(lambda h: T_case(h, lc) - target, 0.02 * c.rbs_N,
                                                  c.rbs_N, xtol=1e-3)
    governs = min(caps, key=caps.get)
    H0 = caps[governs]
    return {"H_everyday_N": H0, "governs": governs,
            "candidate_H0_N": caps,
            "loaded_support_T_N": T_case(H0, loaded),
            "loaded_pct_rbs": 100 * T_case(H0, loaded) / c.rbs_N,
            "cold_pct_rbs": 100 * T_case(H0, cold) / c.rbs_N}


def sag_tension_table(c: Conductor, ruling_span_m: float, H0: float,
                      cases: list[LoadCase], ref: LoadCase = BARE_15C) -> list[dict]:
    w0 = ref.unit_load(c)["w_res"]
    rows = []
    for lc in cases:
        w = lc.unit_load(c)["w_res"]
        H = change_of_state_catenary(c, ruling_span_m, H0, w0, ref.temp_C, w, lc.temp_C)
        Hp = change_of_state_parabolic(c, ruling_span_m, H0, w0, ref.temp_C, w, lc.temp_C)
        T = support_tension(H, w, ruling_span_m)
        rows.append({"case": lc.name, "temp_C": lc.temp_C, "w_N_per_m": w,
                     "H_N": H, "H_parabolic_N": Hp, "T_support_N": T,
                     "pct_rbs": 100 * T / c.rbs_N,
                     "sag_catenary_m": sag_catenary(H, w, ruling_span_m),
                     "sag_parabolic_m": sag_parabolic(Hp, w, ruling_span_m)})
    return rows


def span_sag_from_ruling(sag_rs_m: float, span_m: float, ruling_span_m: float) -> float:
    """Sag in an individual span of a tension section: D = D_RS (L/RS)^2."""
    return sag_rs_m * (span_m / ruling_span_m) ** 2
