"""Engineering asset schedules and preliminary material quantity take-off.

Every row is generated from the asset model (udp.assets), the mechanical
results (udp.mechanics) and the network results (udp.studies2 tables), so the
schedules agree with GIS and CAD by construction. Output:
  outputs/schedules/*.csv  and  outputs/schedules/UDP_Asset_Schedules.xlsx

Quantity basis codes (column 'basis'):
  CALC      directly calculated from geometry / asset counts
  ASSEMBLY  derived from an assembly rule (e.g. one crossarm per tangent pole)
  ALLOW     placeholder allowance (percentage or lump) - to be refined
"""
from __future__ import annotations

import math

import pandas as pd

from . import config as CFG
from . import conductors as C


def pole_schedule(a, mech) -> pd.DataFrame:
    p = a["poles"].merge(mech["poles"], on="pole_id")
    cols = ["pole_id", "line_id", "x", "y", "chainage_m", "ground_elev_m", "pole_designation", "pole_length_m",
            "setting_depth_m", "height_ag_m", "primary_attach_h_m", "neutral_attach_h_m", "conductor",
            "deflection_deg", "structure", "back_pole", "ahead_pole", "span_back_m", "span_ahead_m", "wind_span_m",
            "mv_node", "governing_case", "transverse_N", "longitudinal_N", "vertical_wires_N",
            "M_factored_kNm", "M_capacity_factored_kNm", "utilization_unguyed", "guy_required", "n_guys",
            "guy_utilization", "further_assessment", "structural_status", "assumptions_ref"]
    return p[cols]


def span_schedule(mech) -> pd.DataFrame:
    s = mech["spans"]
    cols = ["span_id", "line_id", "section_id", "start_pole", "end_pole", "length_m", "ruling_span_m",
            "conductor", "nominal_kV", "r_ac75_ohm_per_km", "x1_ohm_per_km", "ampacity_A",
            "H_EVERYDAY_N", "H_HEAVY_N", "Tmax_HEAVY_N", "pctRBS_HEAVY", "pctRBS_COLD",
            "sag_EVERYDAY_m", "sag_HOT_m", "sag_COLD_m", "sag_ICE_m", "sag_HEAVY_m",
            "wind_load_heavy_N_per_cond", "vertical_load_heavy_N_per_cond",
            "min_clear_phase_m", "min_clear_neutral_m", "req_clear_phase_m", "clear_margin_m",
            "clearance_status", "calc_basis"]
    return s[cols]


def transformer_schedule(a, trafo_results: pd.DataFrame | None = None) -> pd.DataFrame:
    t = a["transformers"].copy()
    if trafo_results is not None and len(trafo_results):
        tr = trafo_results[~trafo_results.scenario_id.str.startswith("ALT")]
        idx = tr.groupby("tx_id").loading_pct.idxmax()
        mx = tr.loc[idx].set_index("tx_id")
        t["model_loading_pct_max"] = t.tx_id.map(mx.loading_pct).round(1)
        t["model_loading_scenario"] = t.tx_id.map(mx.scenario_id)
    return t


def ug_schedule(a) -> pd.DataFrame:
    return a["ug_cables"].drop(columns=["geometry"])


def equipment_schedule(a) -> pd.DataFrame:
    return a["equipment"]


def material_takeoff(b, a, mech) -> pd.DataFrame:
    poles = a["poles"].merge(mech["poles"][["pole_id", "n_guys", "guy_required"]], on="pole_id")
    spans = a["spans"]
    neutral = b.get("framing", {}).get("neutral_conductor", "PIGEON")
    slack = b.get("ug_layout", {}).get("cable_slack_allowance_pct", 5.0)
    rows = []

    def add(cat, item, qty, unit, basis, note):
        rows.append({"category": cat, "item": item, "quantity": qty, "unit": unit, "basis": basis, "note": note})
    n_poles = len(poles)
    add("Poles", b.get("pole", {}).get("designation", "45 ft wood pole"), n_poles, "ea", "CALC",
        "One per scheduled pole location (tap structure shared by trunk and branch)")
    for code, g in spans.groupby("conductor"):
        L = g.length_m.sum()
        add("OH conductor", f"{C.get(code).size} ACSR '{code.title()}' - phase", round(3 * L, 1), "m", "CALC",
            f"3 phases x {L:.1f} m route (horizontal span length; no sag/jumper allowance)")
        add("OH conductor", f"{C.get(code).size} ACSR '{code.title()}' - sag, jumpers, dead-end loops", round(0.02 * 3 * L, 1), "m",
            "ALLOW", "2% allowance on phase length - placeholder")
    Lall = spans.length_m.sum()
    add("OH conductor", f"{C.get(neutral).size} ACSR '{neutral.title()}' - neutral", round(Lall, 1), "m", "CALC",
        "One neutral on all spans")
    n_t = int((poles.structure == "TANGENT").sum())
    n_sa = int(poles.structure.str.startswith("SMALL ANGLE").sum())
    n_de = int(poles.structure.str.startswith(("DEAD-END", "LARGE ANGLE")).sum())
    add("Framing assemblies", "Tangent assembly (crossarm + 3 pin/post insulators + neutral bracket)", n_t, "ea", "ASSEMBLY",
        "One per TANGENT pole")
    add("Framing assemblies", "Small-angle assembly (double crossarm + 3 post insulators)", n_sa, "ea", "ASSEMBLY",
        "One per SMALL ANGLE pole (incl. tap pole)")
    add("Framing assemblies", "Dead-end assembly (double crossarm + 3 polymer strain insulators)", n_de, "ea", "ASSEMBLY",
        "One per DEAD-END / LARGE ANGLE pole")
    add("Framing assemblies", "Branch tap dead-end on trunk pole (3 strain insulators + jumpers)",
        int(poles.structure.str.contains("TAP").sum()), "ea", "ASSEMBLY", "Tap structure at J2")
    add("Insulators", "Pin/post insulators, 27.6 kV class", 3 * n_t + 3 * n_sa, "ea", "ASSEMBLY", "3 per tangent/small-angle pole")
    add("Insulators", "Polymer strain (dead-end) insulators, 27.6 kV class",
        3 * n_de + 3 * int(poles.structure.str.contains("TAP").sum()), "ea", "ASSEMBLY",
        "3 per dead-end + 3 per tap; double dead-end at line-through strain poles not included")
    add("Crossarms", "Crossarm 2.44 m (8 ft)", n_t + 2 * n_sa + 2 * n_de, "ea", "ASSEMBLY", "1 tangent; 2 angle/dead-end")
    guys = int(poles.n_guys.sum())
    add("Guying", f"Down guy, {b['guying']['strand']}, lead/height {b['guying']['lead_to_height_ratio']}", guys, "ea", "CALC",
        "Count from mechanical screening (n_guys); length below")
    h = poles.primary_attach_h_m.iloc[0]
    lead = h * b["guying"]["lead_to_height_ratio"]
    add("Guying", "Guy strand length", round(guys * math.hypot(h, lead) * 1.1, 1), "m", "CALC",
        f"sqrt(h^2 + lead^2) = {math.hypot(h, lead):.1f} m per guy + 10% allowance")
    add("Guying", "Guy anchor (type TBD - geotechnical input needed)", guys, "ea", "CALC", "One anchor per guy (no shared anchors assumed)")
    ug = a["ug_cables"]
    res = ug[ug.cable_id.str.match(r"UG-N\d")]
    add("UG cable", b["ug_cable"]["id"] + " - residential loops", round(res.route_length_m.sum(), 1), "m", "CALC",
        "Route length incl. both riser legs")
    add("UG cable", b["ug_cable"]["id"] + " - 3-ph services (3 single-core)", round(3 * ug[~ug.index.isin(res.index)].route_length_m.sum(), 1),
        "m", "CALC", "3 x straight-line route length")
    add("UG cable", "Cable slack / terminations allowance", round(slack / 100 * (res.route_length_m.sum() + 3 * ug[~ug.index.isin(res.index)].route_length_m.sum()), 1),
        "m", "ALLOW", f"{slack}% of the above")
    t = a["transformers"]
    for (cat, kva), g in t.groupby(["category", "kVA"]):
        add("Transformers", f"{cat}, {kva:g} kVA", len(g), "ea", "CALC", ", ".join(g.tx_id.head(4)) + ("..." if len(g) > 4 else ""))
    eq = a["equipment"]
    for typ, g in eq[eq.status == "PROPOSED"].groupby("type"):
        add("Switching / protection (conceptual)", typ, len(g), "ea", "CALC", ", ".join(g.equip_id))
    add("Riser", "Riser pole cable guard + terminations set", int(eq.equip_id.str.startswith("FCO").sum()), "ea", "ASSEMBLY",
        "One per riser pole")
    add("Grounding", "Pole grounds (driven rod + ground wire)", n_poles, "ea", "ALLOW",
        "Placeholder: one per pole; actual grounding design not performed")
    return pd.DataFrame(rows)


def asset_register(a, mech) -> pd.DataFrame:
    """One row per engineering asset with its ID, type, location and the
    drawings / GIS layer that show it (cross-reference index)."""
    rows = []
    for r in a["poles"].itertuples():
        rows.append((r.pole_id, "Pole", r.structure, r.x, r.y, r.line_id, "oh_poles", "UDP-E-004, E-008, E-014"))
    for r in a["spans"].itertuples():
        rows.append((r.span_id, "OH span", r.conductor, (r.x1 + r.x2) / 2, (r.y1 + r.y2) / 2, r.line_id, "oh_spans", "UDP-E-004, E-008"))
    for r in a["transformers"].itertuples():
        rows.append((r.tx_id, "Transformer", f"{r.kVA:g} kVA {r.phases}", r.x, r.y, r.serves, "eq_transformers", "UDP-E-001, E-003, E-014"))
    for r in a["ug_cables"].itertuples():
        c = r.geometry.centroid
        rows.append((r.cable_id, "UG cable", r.cable_type, c.x, c.y, r.feeder, "ug_cables", "UDP-E-003, E-009"))
    for r in a["equipment"].itertuples():
        rows.append((r.equip_id, "Switching/protection", r.type, r.x, r.y, r.feeder, "eq_switching_protection", r.drawing))
    return pd.DataFrame(rows, columns=["asset_id", "asset_class", "description", "x_m", "y_m", "associated", "gis_layer", "drawings"])


def write_all(b, a, mech, trafo_results=None, outdir=None) -> dict[str, pd.DataFrame]:
    outdir = outdir or (CFG.OUT_ROOT / "outputs" / "schedules")
    outdir.mkdir(parents=True, exist_ok=True)
    sch = {"pole_schedule": pole_schedule(a, mech), "span_schedule": span_schedule(mech),
           "transformer_schedule": transformer_schedule(a, trafo_results), "ug_cable_schedule": ug_schedule(a),
           "equipment_schedule": equipment_schedule(a), "material_takeoff": material_takeoff(b, a, mech),
           "asset_register": asset_register(a, mech)}
    for k, df in sch.items():
        df.to_csv(outdir / f"{k}.csv", index=False)
    with pd.ExcelWriter(outdir / "UDP_Asset_Schedules.xlsx", engine="openpyxl") as xw:
        pd.DataFrame({"field": ["Project", "Basis revision", "Status", "Generated by", "Quantity basis codes"],
                      "value": [b["meta"].get("project_name", ""), b["meta"].get("revision", ""),
                                b["meta"].get("status", ""), "python -m udp.build (stage 1)",
                                "CALC = calculated; ASSEMBLY = assembly rule; ALLOW = placeholder allowance"]}
                     ).to_excel(xw, sheet_name="README", index=False)
        for k, df in sch.items():
            df.to_excel(xw, sheet_name=k[:31], index=False)
            ws = xw.sheets[k[:31]]
            ws.freeze_panes = "B2"
            for col in ws.columns:
                w = max(len(str(c.value or "")) for c in col[:60])
                ws.column_dimensions[col[0].column_letter].width = min(48, max(9, w + 2))
    return sch
