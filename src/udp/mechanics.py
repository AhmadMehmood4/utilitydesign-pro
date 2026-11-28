"""Span-level and pole-level preliminary mechanical analysis (Phase 2).

Method summary (see docs/mechanical_methods.md):
1. Lines are split into TENSION SECTIONS at dead-end and large-angle
   structures. Each section's ruling span RS = sqrt(sum L^3 / sum L).
2. Stringing tension for each conductor in a section is found at RS against
   the tension limits (sag_tension.design_stringing_tension). Horizontal
   tension H for every weather case follows from the catenary change of
   state at RS (ruling-span method: H is assumed equal in all spans of a
   section because suspension insulators/pins equalise it).
3. INDIVIDUAL SPAN results use that section H with the individual span
   length and the actual support elevations (inclined catenary). They are
   not a single line-wide sag.
4. Pole loads use the pole-loading weather case: conductor tension vectors
   (horizontal tension H toward each adjacent pole), wind on half of each
   adjacent span, wind on the pole, vertical weight on half spans.
   Factored ground-line moments are compared with an assumed wood-pole
   capacity. This is SCREENING, not a structural design: no buckling, no
   P-delta / non-linear analysis, no foundation or anchor check.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import config as CFG
from . import conductors as C
from . import sag_tension as ST
from .assets import ground_elevation

CASES = ("EVERYDAY", "COLD", "HOT", "ICE", "HEAVY")


# ------------------------------------------------------------ catenary
def inclined_catenary(H: float, w: float, L: float, z1: float, z2: float, n: int = 101):
    """Conductor elevation y(x) for supports at (0, z1) and (L, z2).

    y = c + a cosh((x - x0)/a),  a = H/w
    x0 = L/2 - a asinh( dz / (2 a sinh(L/2a)) )
    Returns x, y, x0 (low point; may lie outside the span), max support tension.
    """
    if H <= 0 or w <= 0 or L <= 0:
        raise ValueError("H, w, L must be positive")
    a = H / w
    dz = z2 - z1
    x0 = L / 2 - a * math.asinh(dz / (2 * a * math.sinh(L / (2 * a))))
    c = z1 - a * math.cosh(x0 / a)
    x = np.linspace(0, L, n)
    y = c + a * np.cosh((x - x0) / a)
    y_low = c + a if 0 <= x0 <= L else min(z1, z2)
    T_max = H + w * (max(z1, z2) - y_low)
    return x, y, x0, T_max


# ------------------------------------------------------------ sections
def section_designs(b: dict, spans: pd.DataFrame) -> pd.DataFrame:
    """Stringing design and case tensions for every (section, conductor role)."""
    limits = CFG.tension_limits(b)
    lc = {k: CFG.load_case(b, k) for k in CASES}
    neutral = b.get("framing", {}).get("neutral_conductor", "PIGEON")
    rows = []
    for sec, g in spans.groupby("section_id"):
        rs = ST.ruling_span(g.length_m.tolist())
        for role, code in (("phase", g.conductor.iloc[0]), ("neutral", neutral)):
            c = C.get(code)
            d = ST.design_stringing_tension(c, rs, limits, loaded=lc["HEAVY"], everyday=lc["EVERYDAY"],
                                            cold=lc["COLD"])
            w0 = lc["EVERYDAY"].unit_load(c)["w_res"]
            row = {"section_id": sec, "line_id": g.line_id.iloc[0], "role": role, "conductor": code,
                   "n_spans": len(g), "ruling_span_m": rs, "H_everyday_N": d["H_everyday_N"],
                   "governing_limit": d["governs"], "rbs_N": c.rbs_N}
            for k in CASES:
                u = lc[k].unit_load(c)
                H = ST.change_of_state_catenary(c, rs, d["H_everyday_N"], w0, lc["EVERYDAY"].temp_C,
                                                u["w_res"], lc[k].temp_C)
                row[f"H_{k}_N"] = H
                row[f"w_{k}_N_per_m"] = u["w_res"]
                row[f"wvert_{k}_N_per_m"] = u["w_vert"]
                row[f"wwind_{k}_N_per_m"] = u["w_wind"]
                row[f"pctRBS_RS_{k}"] = 100 * ST.support_tension(H, u["w_res"], rs) / c.rbs_N
            rows.append(row)
    return pd.DataFrame(rows)


# ------------------------------------------------------------ spans
def span_results(b: dict, assets: dict, sections: pd.DataFrame, terrain: str = "baseline") -> pd.DataFrame:
    poles = assets["poles"].set_index("pole_id")
    sec = sections.set_index(["section_id", "role"])
    req_p = b["overhead"]["min_ground_clearance_m"]
    req_n = b["overhead"].get("min_ground_clearance_neutral_m", req_p)
    sp = b.get("system", {}).get("phase_spacing_m", [0.76, 0.76, 1.52])
    out = []
    for s in assets["spans"].itertuples():
        c = C.get(s.conductor)
        line_key = s.line_id
        g1 = ground_elevation(b, line_key, s.ch_start_m, terrain)
        g2 = ground_elevation(b, line_key, s.ch_end_m, terrain)
        h_pri = poles.at[s.start_pole, "primary_attach_h_m"]
        h_neu = poles.at[s.start_pole, "neutral_attach_h_m"]
        row = {"span_id": s.span_id, "line_id": s.line_id, "section_id": s.section_id,
               "start_pole": s.start_pole, "end_pole": s.end_pole, "length_m": s.length_m,
               "conductor": s.conductor, "nominal_kV": b["system"]["v_nominal_kV"],
               "r_ac75_ohm_per_km": c.r_ac_ohm_per_km,
               "x1_ohm_per_km": c.x_ohm_per_km(C.gmd_from_spacing(*sp)),
               "ampacity_A": c.ampacity_A, "ruling_span_m": sec.at[(s.section_id, "phase"), "ruling_span_m"],
               "terrain": terrain, "ground_start_m": g1, "ground_end_m": g2,
               "calc_basis": "individual span: section H (ruling-span method) + inclined catenary with actual support elevations"}
        min_clear = {}
        for role, h_att, cond in (("phase", h_pri, c), ("neutral", h_neu, C.get(sec.at[(s.section_id, "neutral"), "conductor"]))):
            dsec = sec.loc[(s.section_id, role)]
            for k in CASES:
                H = dsec[f"H_{k}_N"]
                w = dsec[f"w_{k}_N_per_m"]
                x, y, x0, Tmax = inclined_catenary(H, w, s.length_m, g1 + h_att, g2 + h_att)
                ground = np.array([ground_elevation(b, line_key, s.ch_start_m + xi, terrain) for xi in x]) \
                    if terrain != "baseline" else np.full_like(x, g1)
                clr = float(np.min(y - ground))
                if role == "phase":
                    row[f"H_{k}_N"] = round(H, 1)
                    row[f"Tmax_{k}_N"] = round(Tmax, 1)
                    row[f"pctRBS_{k}"] = round(100 * Tmax / cond.rbs_N, 2)
                    row[f"sag_{k}_m"] = round(ST.sag_catenary(H, w, s.length_m), 4)
                    row[f"clear_{k}_m"] = round(clr, 3)
                min_clear.setdefault(role, []).append((clr, k))
        dph = sec.loc[(s.section_id, "phase")]
        row["w_heavy_resultant_N_per_m"] = round(dph["w_HEAVY_N_per_m"], 3)
        row["wind_load_heavy_N_per_cond"] = round(dph["wwind_HEAVY_N_per_m"] * s.length_m, 1)
        row["vertical_load_heavy_N_per_cond"] = round(dph["wvert_HEAVY_N_per_m"] * s.length_m, 1)
        cp, kp = min(min_clear["phase"])
        cn, kn = min(min_clear["neutral"])
        row.update({"min_clear_phase_m": round(cp, 3), "min_clear_phase_case": kp,
                    "min_clear_neutral_m": round(cn, 3), "min_clear_neutral_case": kn,
                    "req_clear_phase_m": req_p, "req_clear_neutral_m": req_n,
                    "clear_margin_m": round(min(cp - req_p, cn - req_n), 3),
                    "clearance_status": ("MEETS SCREENING VALUE (placeholder criterion)"
                                         if cp >= req_p and cn >= req_n else
                                         "BELOW SCREENING VALUE - REVIEW")})
        out.append(row)
    return pd.DataFrame(out)


# ------------------------------------------------------------ poles
def _unit(dx, dy):
    n = math.hypot(dx, dy)
    return np.array([dx / n, dy / n])


def pole_results(b: dict, assets: dict, sections: pd.DataFrame) -> pd.DataFrame:
    poles = assets["poles"].set_index("pole_id")
    spans = assets["spans"]
    sec = sections.set_index(["section_id", "role"])
    case = b.get("pole_loading_case", "HEAVY")
    lc = CFG.load_case(b, case)
    lf = CFG.load_factors(b)
    pole = CFG.wood_pole(b)
    gy = b.get("guying", {"rbs_N": 68503.0, "lead_to_height_ratio": 1.0})
    phi_g = b.get("load_factors", {}).get("guy_strength_factor", 0.9)
    beta = math.atan(gy["lead_to_height_ratio"])          # guy angle from vertical
    cap_f = pole.gl_moment_capacity_Nm() * lf.strength_factor
    rows = []
    for pid, p in poles.iterrows():
        adj = spans[(spans.start_pole == pid) | (spans.end_pole == pid)]
        F_vec = np.zeros(2)           # sum of tension vectors (unfactored), N
        M_vec = np.zeros(2)           # sum of tension moments about GL, N*m (as vector of forces x height)
        wind_F, wind_M, vert_F = 0.0, 0.0, 0.0
        dirs, wires = [], 0
        for s in adj.itertuples():
            other = s.end_pole if s.start_pole == pid else s.start_pole
            u = _unit(poles.at[other, "x"] - p.x, poles.at[other, "y"] - p.y)
            dirs.append((s.line_id, u))
            for role, n, h in (("phase", 3, p.primary_attach_h_m), ("neutral", 1, p.neutral_attach_h_m)):
                d = sec.loc[(s.section_id, role)]
                H = d[f"H_{case}_N"]
                F_vec += n * H * u
                M_vec += n * H * h * u
                ww = d[f"wwind_{case}_N_per_m"] * s.length_m / 2
                wind_F += n * ww
                wind_M += n * ww * h
                vert_F += n * d[f"wvert_{case}_N_per_m"] * s.length_m / 2
                wires += n
        # pole axes: along-line (longitudinal) and transverse
        trunk_dirs = [u for (ln, u) in dirs if ln == p.line_id] or [u for (_, u) in dirs]
        if len(trunk_dirs) >= 2:
            fwd = trunk_dirs[1] - trunk_dirs[0]
            fwd = fwd / np.linalg.norm(fwd) if np.linalg.norm(fwd) > 1e-9 else trunk_dirs[1]
        else:
            fwd = trunk_dirs[0]
        trn = np.array([-fwd[1], fwd[0]])
        F_long, F_trans = float(F_vec @ fwd), float(F_vec @ trn)
        M_long, M_trans_t = float(M_vec @ fwd), float(M_vec @ trn)
        h_ag = pole.height_ag_m
        d_gl, d_top = pole.gl_circumference_m / math.pi, pole.top_circumference_m / math.pi
        M_pole_wind = lc.wind_Pa * h_ag ** 2 * (d_gl / 6 + d_top / 3)
        # factored, wind taken in the same direction as the transverse tension resultant (worst case)
        Mt_f = abs(M_trans_t) * lf.tension + (wind_M + M_pole_wind) * lf.wind
        Ml_f = abs(M_long) * lf.tension
        M_f = math.hypot(Mt_f, Ml_f)
        util = M_f / cap_f
        dead_end = p.structure.startswith(("DEAD-END", "LARGE ANGLE")) or "TAP" in p.structure
        guy_req = bool(util > 1.0 or dead_end)
        n_guys, guy_T, guy_util, resid = 0, 0.0, 0.0, None
        if guy_req:
            h_g = p.primary_attach_h_m
            Hg = math.hypot(*M_vec) * lf.tension / h_g      # factored horizontal guy component, N
            guy_T = Hg / math.sin(beta)
            n_guys = max(1, math.ceil(guy_T / (phi_g * gy["rbs_N"])))
            guy_util = guy_T / (n_guys * phi_g * gy["rbs_N"])
            resid = (wind_M + M_pole_wind) * lf.wind / cap_f
        reasons = []
        if dead_end:
            reasons.append("strain structure (conductor termination / tap)")
        if util > 1:
            reasons.append(f"unguyed factored GL moment {util:.2f} x assumed capacity")
        further = guy_req      # guyed poles always need anchor/buckling/soil checks
        if not guy_req:
            status = "SCREENED - WITHIN ASSUMED UNGUYED CAPACITY"
        elif guy_util <= 1 and (resid or 0) <= 1:
            status = f"PRELIMINARY GUYING: {n_guys} x guy; FURTHER STRUCTURAL ASSESSMENT REQUIRED"
        else:
            status = "FURTHER STRUCTURAL ASSESSMENT REQUIRED (guy/pole screening exceeded)"
        rows.append({"pole_id": pid, "governing_case": lc.name, "n_wires_attached": wires,
                     "transverse_N": round(abs(F_trans) + wind_F, 1),
                     "transverse_tension_component_N": round(abs(F_trans), 1),
                     "transverse_wind_on_wires_N": round(wind_F, 1),
                     "longitudinal_N": round(abs(F_long), 1),
                     "horizontal_resultant_tension_N": round(float(np.linalg.norm(F_vec)), 1),
                     "tension_resultant_dir_deg": round(math.degrees(math.atan2(F_vec[1], F_vec[0])), 2),
                     "vertical_wires_N": round(vert_F, 1),
                     "M_trans_factored_kNm": round(Mt_f / 1000, 2), "M_long_factored_kNm": round(Ml_f / 1000, 2),
                     "M_factored_kNm": round(M_f / 1000, 2), "M_capacity_factored_kNm": round(cap_f / 1000, 2),
                     "utilization_unguyed": round(util, 3), "guy_required": guy_req, "n_guys": n_guys,
                     "guy_tension_factored_kN": round(guy_T / 1000, 2), "guy_utilization": round(guy_util, 3),
                     "residual_util_with_guy": None if resid is None else round(resid, 3),
                     "guy_axial_compression_kN": round(guy_T * math.cos(beta) / 1000, 2) if guy_req else 0.0,
                     "further_assessment": further, "screening_reason": "; ".join(reasons) or "-",
                     "structural_status": status,
                     "assumptions_ref": "ASM-M01, ASM-M05, ASM-P01, ASM-P02, ASM-P07"})
    return pd.DataFrame(rows)


def run(b: dict, assets: dict, terrain: str = "baseline") -> dict:
    sec = section_designs(b, assets["spans"])
    return {"sections": sec, "spans": span_results(b, assets, sec, terrain),
            "poles": pole_results(b, assets, sec)}
