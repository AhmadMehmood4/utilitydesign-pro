"""Pole placement along a route, structure classification and preliminary
wood-pole ground-line moment screening.

Structural screening follows the NESC (ANSI C2) Grade B load-and-resistance
factor format as a documented PROXY (ASM-P01..P05); CSA C22.3 No. 1 factors
must be substituted for an Ontario design. This is a screening tool to flag
poles that need guying or a stronger class -- it is NOT a pole design.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from shapely.geometry import LineString, Point


# ------------------------------------------------------------ placement ----
def place_poles(route: LineString, max_span_m: float, min_span_m: float = 15.0) -> list[Point]:
    """Put a pole at every route vertex, then add the minimum number of
    equally spaced intermediate poles on each leg so no span exceeds
    max_span_m. Vertices closer than min_span_m are rejected (route error)."""
    if max_span_m <= min_span_m:
        raise ValueError("max_span_m must exceed min_span_m")
    coords = list(route.coords)
    poles = [Point(coords[0])]
    for (x0, y0), (x1, y1) in zip(coords[:-1], coords[1:]):
        leg = math.hypot(x1 - x0, y1 - y0)
        if leg < min_span_m:
            raise ValueError(f"route leg of {leg:.1f} m is shorter than min span")
        n = math.ceil(leg / max_span_m)
        for k in range(1, n + 1):
            f = k / n
            poles.append(Point(x0 + f * (x1 - x0), y0 + f * (y1 - y0)))
    return poles


def deflection_angles_deg(poles: list[Point]) -> list[float]:
    """Line deflection angle at each pole (0 = straight). Ends return nan."""
    out = [float("nan")]
    for a, b, c in zip(poles[:-2], poles[1:-1], poles[2:]):
        v1 = np.array([b.x - a.x, b.y - a.y])
        v2 = np.array([c.x - b.x, c.y - b.y])
        cosang = np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2))
        out.append(math.degrees(math.acos(max(-1.0, min(1.0, cosang)))))
    out.append(float("nan"))
    return out


@dataclass(frozen=True)
class StructureRules:
    """Deflection thresholds for preliminary framing selection (ASM-P06)."""
    tangent_max_deg: float = 2.0
    small_angle_max_deg: float = 15.0
    large_angle_max_deg: float = 60.0


def classify(angle_deg: float, rules: StructureRules = StructureRules()) -> str:
    if math.isnan(angle_deg):
        return "DEAD-END"
    if angle_deg <= rules.tangent_max_deg:
        return "TANGENT"
    if angle_deg <= rules.small_angle_max_deg:
        return "SMALL ANGLE"
    if angle_deg <= rules.large_angle_max_deg:
        return "LARGE ANGLE"
    return "DEAD-END"


# ------------------------------------------------------- pole strength ----
@dataclass(frozen=True)
class WoodPole:
    length_m: float = 13.72              # 45 ft
    gl_circumference_m: float = 1.016    # ASSUMED (40 in) - verify ANSI O5.1 class table
    top_circumference_m: float = 0.686   # ASSUMED (27 in)
    fiber_stress_Pa: float = 41.4e6      # western red cedar designated stress 6000 psi

    @property
    def setting_depth_m(self) -> float:
        return 0.10 * self.length_m + 0.61   # common "10 % + 2 ft" rule of thumb

    @property
    def height_ag_m(self) -> float:
        return self.length_m - self.setting_depth_m

    def gl_moment_capacity_Nm(self) -> float:
        """M = f_b * C^3 / (32 pi^2)   (solid circular section)"""
        return self.fiber_stress_Pa * self.gl_circumference_m ** 3 / (32 * math.pi ** 2)


@dataclass(frozen=True)
class Attachment:
    name: str
    height_m: float          # above ground
    tension_N: float         # horizontal tension under the loaded case
    wind_N_per_m: float      # transverse wind load per metre of conductor


@dataclass(frozen=True)
class LoadFactors:
    wind: float = 2.50
    tension: float = 1.65
    strength_factor: float = 0.65


def pole_gl_moment(pole: WoodPole, attachments: list[Attachment], wind_span_m: float,
                   deflection_deg: float, wind_Pa_on_pole: float,
                   lf: LoadFactors = LoadFactors()) -> dict:
    """Factored transverse ground-line moment vs factored capacity (unguyed)."""
    th = math.radians(0.0 if math.isnan(deflection_deg) else deflection_deg)
    m_wind = sum(a.wind_N_per_m * wind_span_m * a.height_m for a in attachments) * lf.wind
    m_angle = sum(2 * a.tension_N * math.sin(th / 2) * a.height_m for a in attachments) * lf.tension
    # wind on pole: tapered pole, projected diameter linear from GL to top
    h = pole.height_ag_m
    d_gl = pole.gl_circumference_m / math.pi
    d_top = pole.top_circumference_m / math.pi
    # moment of a linearly varying distributed load about GL
    m_pole = wind_Pa_on_pole * h ** 2 * (d_gl / 6 + d_top / 3) * lf.wind
    m_total = m_wind + m_angle + m_pole
    m_cap = pole.gl_moment_capacity_Nm() * lf.strength_factor
    return {"M_wire_wind_Nm": m_wind, "M_angle_Nm": m_angle, "M_pole_wind_Nm": m_pole,
            "M_total_Nm": m_total, "M_capacity_Nm": m_cap,
            "utilization": m_total / m_cap, "needs_guy_or_upgrade": m_total > m_cap}


def required_gl_circumference(m_total_Nm: float, fiber_stress_Pa: float,
                              strength_factor: float = 0.65) -> float:
    return (32 * math.pi ** 2 * m_total_Nm / (fiber_stress_Pa * strength_factor)) ** (1 / 3)
