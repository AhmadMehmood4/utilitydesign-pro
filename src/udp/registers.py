"""Generates the engineering registers in docs/ from the live design basis and
build outputs, so the registers cannot drift from the values actually used.

    python -m udp.registers
"""
from __future__ import annotations

import pandas as pd

from . import config as CFG
from . import conductors as C

DOCS = CFG.ROOT / "docs"
SW = "Southwire SPEC 80100 ACSR, rev 1.000.024 (web, accessed 2026-11-25) + Southwire ACSR catalogue sheet (PDF dated 2012-04-19)"


def assumptions(b) -> pd.DataFrame:
    s, f12 = b["system"], b["feeders"]["F-12"]
    w = b["weather_cases"]["HEAVY"]
    rows = [
        ("ASM-S01", "Nominal primary voltage", s["v_nominal_kV"], "kV", "IESO York Region planning letter (2017) - 27.6 kV distribution in Markham area", "2017", "Voltage class choice", "VERIFIED (context)", "Hypothetical LDC; actual feeder voltage depends on host utility"),
        ("ASM-S02", "Source Ik''max at TS 27.6 kV bus", s["source_isc_3ph_kA"], "kA", "Assumption", "-", "Short-circuit study", "ASSUMED", "Obtain from host LDC / IESO"),
        ("ASM-S02b", "Source X/R", s["source_x_over_r"], "-", "Assumption", "-", "Short-circuit peak current", "ASSUMED", ""),
        ("ASM-S03", "TS bus voltage set-point", s["source_v_pu"], "pu", "Assumption", "-", "Power flow", "ASSUMED", "No regulator/LTC modelled"),
        ("ASM-S04", "MV planning voltage band", f"{s['mv_v_min_pu']}-{s['mv_v_max_pu']}", "pu", "Planning assumption; CSA C235:19 governs voltage ranges at the point of connection (paywalled)", "C235:19", "Voltage screening", "ASSUMED", "Not a CSA value"),
        ("ASM-S05", "F-12/F-14 planning limit", round(CFG.planning_limit_A(b, "F-12"), 1), "A", f"{f12['planning']['pct']}% of conductor ampacity - loop-tie contingency rationale", "-", "Feeder capacity screening", "ASSUMED", "Not a breaker rating, not a protective setting; utility-specific"),
        ("ASM-S06", "F-12/F-14 emergency limit", round(CFG.emergency_limit_A(b, "F-12"), 1), "A", "100% of conductor ampacity", "-", "Reporting only", "ASSUMED", "Seasonal/emergency ratings not modelled"),
        ("ASM-S07", "F-12 breaker continuous rating", "not known", "A", "-", "-", "Not modelled", "UNKNOWN", "Must be obtained from host LDC"),
        ("ASM-F01", "F-12 existing peak (yr 0)", f12["existing_peak_MW"], "MW", "Assumption", "-", "Load forecast", "ILLUSTRATIVE", ""),
        ("ASM-L05", "Existing-load growth", b["growth"]["existing_annual"], "1/yr", "Assumption", "-", "Year-10 scenarios", "ILLUSTRATIVE", "Sensitivity 2%/yr in BESS study"),
        ("ASM-L01", "Residential diversified demand D(n)", f"{b['residential']['demand_model']['dinf_kw']} + {b['residential']['demand_model']['d1_kw'] - b['residential']['demand_model']['dinf_kw']}/sqrt(n)", "kW/home", "Illustrative coincidence curve", "-", "Padmount + feeder loads", "ILLUSTRATIVE", "Replace with LDC design standard / AMI data"),
        ("ASM-L02", "Home EV charger / coincidence", f"{b['residential']['demand_model']['ev_kw_per_home']} / {b['residential']['demand_model']['ev_coincidence']}", "kW / -", "Assumption", "-", "Loads", "ASSUMED", ""),
        ("ASM-L03", "EV penetration phase 1 / build-out", f"{b['residential']['ev_penetration_phase1']} / {b['residential']['ev_penetration_buildout']}", "-", "Assumption", "-", "Loads", "ASSUMED", ""),
        ("ASM-L04", "DCFC hub chargers / kW / coincidence", f"{b['commercial']['EV_HUB']['chargers_phase1']}->{b['commercial']['EV_HUB']['chargers_buildout']} / {b['commercial']['EV_HUB']['kW_each']} / {b['commercial']['EV_HUB']['coincidence']}", "- / kW / -", "Assumption", "-", "Loads", "ASSUMED", "No EVEMS modelled"),
        ("ASM-L06", "Hourly load and PV shapes", "profiles.json", "pu", "Illustrative", "-", "24 h / BESS studies", "ILLUSTRATIVE", "Not metered data"),
        ("ASM-D01", "PV-1 rating", b["der"]["PV"]["ac_MW"], "MWac", "Proponent assumption", "-", "DER studies", "ILLUSTRATIVE", "Unity pf; no Volt-VAr"),
        ("ASM-D02", "BESS-1 power / energy", f"{b['der']['BESS']['p_MW']} / {b['der']['BESS']['e_MWh']}", "MW / MWh", "Assumption", "-", "ALT-B", "ILLUSTRATIVE", ""),
        ("ASM-D03", "BESS SOC window / round-trip efficiency", f"{b['der']['BESS']['soc_min']}-{b['der']['BESS']['soc_max']} / {b['der']['BESS']['eta_rt']}", "- / -", "Typical Li-ion assumption", "-", "ALT-B", "ASSUMED", "No degradation model beyond energy-fade case"),
        ("ASM-N02", "F-12 representation", "8 x 1.0 km, uniform load", "-", "Modelling simplification", "-", "Power flow", "ASSUMED", "Real F-12 topology unknown"),
        ("ASM-N04", "UG loop electrical equivalent length", "entry + perimeter/8", "m", "Voltage-drop equivalent of open loop with mid NOP", "-", "Power flow", "METHOD", "Loss equivalence differs slightly"),
        ("ASM-N05", "Padmount 3-ph transformer impedances", "5.0-5.75 %", "%", "Typical", "-", "Power flow", "TYPICAL", "Verify with utility stock specs"),
        ("ASM-N06", "PV / BESS step-up ratings", f"{b['der']['PV']['xfmr_kVA']} / {b['der']['BESS']['xfmr_kVA']}", "kVA", "Assumption", "-", "Power flow", "ASSUMED", ""),
        ("ASM-C01", "ACSR conductor data (dia, mass, RBS, R, ampacity)", "see conductors_southwire.json", "SI", SW, "2026-11-25 access", "All", "VERIFIED (manufacturer)", "Ampacity at 75 C cond, 25 C amb, 0.61 m/s wind, sun"),
        ("ASM-C02", "ACSR GMR, final modulus, thermal coefficient", "see conductors_southwire.json", "SI", "Typical industry values", "-", "Reactance, sag-tension", "TYPICAL", "Not on cited sheets; obtain stress-strain data"),
        ("ASM-C05", "1/0 Al 28 kV TRXLPE cable R/X/C/ampacity", f"{b['ug_cable']['r_ohm_per_km']}/{b['ug_cable']['x_ohm_per_km']}/{b['ug_cable']['c_nf_per_km']}/{b['ug_cable']['ampacity_A']}", "ohm/km, nF/km, A", "Typical", "-", "Power flow", "TYPICAL", "Verify with manufacturer + installation conditions"),
        ("ASM-G01", "Maximum span", b["overhead"]["max_span_m"], "m", "Design assumption (urban arterial distribution)", "-", "Pole placement", "ASSUMED", ""),
        ("ASM-G02", "Phase spacing (GMD basis)", str(s["phase_spacing_m"]), "m", "Crossarm geometry assumption", "-", "Reactance; framing drawings", "ASSUMED", ""),
        ("ASM-G03", "Road corridor geometry", f"{b['road_corridor']['allowance_width_m']} m allowance, pole line {b['road_corridor']['pole_line_offset_from_cl_m']} m from CL", "m", "Illustrative", "-", "GIS/CAD", "ILLUSTRATIVE", "Not a municipal standard"),
        ("ASM-G04", "Terrain", "flat (baseline); synthetic (sensitivity)", "m", "Assumption", "-", "Clearance", "ASSUMED", "No survey"),
        ("ASM-M01", "Heavy loading case (ice / wind / temp / k)", f"{w['ice_mm']} mm / {w['wind_Pa']} Pa / {w['temp_C']} C / {w['k_N_per_m']} N/m", "-", "NESC (ANSI C2) Rule 250B Heavy district - PROXY", "NESC", "Sag-tension, pole loads", "PROXY", "CSA C22.3 No. 1 loading not verified (paywalled)"),
        ("ASM-M02", "Max operating temperature for sag", b["weather_cases"]["HOT"]["temp_C"], "degC", "Ampacity basis temperature", "-", "Clearance", "ASSUMED", ""),
        ("ASM-M05", "Tension limits loaded / everyday / cold", f"{b['tension_limits']['loaded_max_pct']} / {b['tension_limits']['everyday_max_pct']} / {b['tension_limits']['cold_max_pct']}", "% RBS", "60% NESC-style proxy; others design assumptions", "-", "Stringing tension", "PROXY / ASSUMED", ""),
        ("ASM-M07", "Min. phase-to-ground clearance (screening)", b["overhead"]["min_ground_clearance_m"], "m", "PLACEHOLDER", "-", "Clearance screen", "PLACEHOLDER", "Replace with CSA C22.3 No. 1 value"),
        ("ASM-M08", "Min. neutral-to-ground clearance (screening)", b["overhead"]["min_ground_clearance_neutral_m"], "m", "PLACEHOLDER (conservatively equal to phase)", "-", "Clearance screen", "PLACEHOLDER", "CSA gives separate values - not verified"),
        ("ASM-P01", "Pole: length / GL circumference / fibre stress", f"{b['pole']['length_m']} / {b['pole']['gl_circumference_m']} / {b['pole']['fiber_stress_Pa'] / 1e6:.1f}", "m / m / MPa", "Assumed; 41.4 MPa = ANSI O5.1 designated stress for WRC (not verified)", "-", "Pole screening", "ASSUMED", "Class dimensions not verified"),
        ("ASM-P02", "Load factors wind / tension / vertical; wood strength factor", f"{b['load_factors']['wind']} / {b['load_factors']['tension']} / {b['load_factors']['vertical']}; {b['load_factors']['wood_strength_factor']}", "-", "NESC Grade B style - PROXY", "NESC", "Pole screening", "PROXY", "CSA C22.3 No. 1 factors not verified"),
        ("ASM-P03", "Setting depth rule", b["pole"]["setting_depth_rule"], "-", "Rule of thumb", "-", "Pole heights", "ASSUMED", "Geotechnical design required"),
        ("ASM-P06", "Structure classification thresholds", f"{b['structure_rules']['tangent_max_deg']} / {b['structure_rules']['small_angle_max_deg']} / {b['structure_rules']['large_angle_max_deg']}", "deg", "Design assumption", "-", "Framing", "ASSUMED", ""),
        ("ASM-P07", "Guy strand RBS / guy strength factor / lead:height", f"{b['guying']['rbs_N'] / 1000:.1f} / {b['load_factors']['guy_strength_factor']} / {b['guying']['lead_to_height_ratio']}", "kN / - / -", "3/8 in EHS typical; factor NESC-style PROXY", "-", "Guying screen", "TYPICAL / PROXY", "Anchor capacity not assessed"),
    ]
    return pd.DataFrame(rows, columns=["id", "parameter", "value", "units", "source", "source_date_or_revision",
                                       "applicability", "status", "limitations"])


REFERENCES = [
    ("REF-01", "IESO - Markham/Richmond Hill regional planning letter of support (York Region, 230 kV TS to 27.6 kV)", "Public PDF", "2017", "Voltage level context", "Accessed"),
    ("REF-02", "CSA C235:19 Preferred voltage levels for AC systems, 0 to 50 000 V", "Paywalled", "2019", "Voltage criteria", "NOT accessed - planning band assumed"),
    ("REF-03", "Hydro-Quebec 'Influencing factors of power quality' (reproduces CAN3-C235-83 ranges)", "Public web", "-", "Customer voltage range context", "Accessed (Phase 1)"),
    ("REF-04", "CSA C22.3 No. 1 Overhead systems (editions 2015, 2020, 2025)", "Paywalled", "2015/2020/2025", "Loading, clearances, strength", "NOT accessed - proxies/placeholders used"),
    ("REF-05", "Ontario Regulation 22/04 Electrical Distribution Safety, s.5 (references CSA C22.3 No. 1-15 and No. 7-15)", "ontario.ca e-Laws", "Consolidated to O. Reg. 220/17", "Regulatory context", "Accessed 2026-11-25"),
    ("REF-06", "ESA Distributor Flash Notice DFN-01-26 (CSA C22.3 No. 1:25 and No. 7:25 published)", "esasafe.com", "2026-02-20", "Standards currency", "Accessed (search summary)"),
    ("REF-07", "Southwire SPEC 80100 ACSR", "cabletechsupport.southwire.com", "rev 1.000.024", "Conductor data", "Accessed 2026-11-25"),
    ("REF-08", "Southwire ACSR catalogue sheet (AC resistance 75 C, ampacity)", "assets.southwire.com PDF", "printed 2012-04-19", "Conductor data", "Accessed 2026-11-25"),
    ("REF-09", "ANSI C2 National Electrical Safety Code - Rule 250B, Table 253-1, Rule 261 (used as PROXY values)", "Paywalled; values widely published", "-", "Proxy loading/factors", "Values not verified against the code text"),
    ("REF-10", "ANSI O5.1 Wood poles - designated fibre stress", "Paywalled", "-", "Pole strength", "Value not verified against the standard text"),
    ("REF-11", "pandapower documentation (power flow, IEC 60909 short circuit)", "pandapower.org", "v3.5.6", "Methods", "Software used"),
    ("REF-12", "York Region utility relocation design guideline", "york.ca", "-", "Context (concept B)", "Accessed (Phase 1)"),
]

ISSUES = [
    ("OI-01", "Canadian standards verification", "Replace NESC proxies and 6.0 m clearance placeholders with CSA C22.3 No. 1 (current edition) loading districts, clearances, load and strength factors.", "High", "Open"),
    ("OI-02", "Manufacturer equipment data", "Obtain stress-strain/creep data (sag-tension), cable data sheets (R, X, C, ampacity for installation), transformer impedances, switchgear ratings.", "High", "Open (ACSR basic data verified)"),
    ("OI-03", "Actual surveyed terrain", "Survey/LiDAR profile along both pole lines; baseline assumes flat ground. Synthetic sensitivity shows a 3 m embankment cuts neutral clearance margin to about 0.8 m.", "High", "Open"),
    ("OI-04", "Geotechnical conditions", "Soil data for pole embedment and guy anchor capacity (12 guys/anchors screened).", "High", "Open"),
    ("OI-05", "Detailed structural design", "Non-linear (P-delta) pole analysis, buckling under guy compression, crossarm/insulator/hardware checks, pole class selection to the governing standard.", "High", "Open"),
    ("OI-06", "Protection coordination", "Fuse/recloser/breaker ratings and settings, coordination with F-12/F-14 breakers, DER anti-islanding and reverse-flow protection.", "High", "Open"),
    ("OI-07", "Three-phase imbalance modelling", "Single-phase laterals/padmounts modelled as balanced 3-phase equivalents; unbalanced (OpenDSS) study required.", "Medium", "Open"),
    ("OI-08", "Utility interconnection approval", "Connection Impact Assessment for PV/BESS; host LDC planning limits and breaker ratings; OEB Distribution System Code processes.", "High", "Open"),
    ("OI-09", "Construction feasibility", "Road-allowance conflicts, existing utilities, tree clearing, municipal consent, traffic management, staging.", "Medium", "Open"),
    ("OI-10", "Detailed cost estimates", "Phase 3 conceptual estimate done from public US/Canadian benchmarks + illustrative allowances (WB1). Replace with host-utility unit costs and quotes at 30% design.", "High", "Partly addressed (Phase 3)"),
    ("OI-11", "Planning-limit sensitivity", "Phase 3 tornado varies the planning limit +/-5%: it moves the need year and the ALT-C vs staged-BESS margin; obtain the LDC criterion.", "High", "Sensitivity done - criterion still assumed"),
    ("OI-12", "Secondary / service design", "120/240 V secondary voltage drop and service sizing not performed.", "Medium", "Open"),
    ("OI-13", "QGIS 3.44 desktop verification", "Phase 3: root cause found (ENGCRS has no geodetic datum -> QGIS cannot build the internal EPSG:4326 operation for CRS bounds / full extent, code 4096). Site grid re-expressed as local TM with notional origin; verified headless on QGIS 3.34.4 and 3.44.14 (zero transform messages, canvas zoomToFullExtent OK). Not executed on 3.44.15 by the developer.", "Medium", "Resolved in build - user to confirm on 3.44.15"),
    ("OI-14", "AutoCAD verification", "DXF files validated with ezdxf (parse + audit + Phase 3 composition check) and rendered to PDF; user opened 6 representative sheets in AutoCAD Electrical 2027 in Phase 2. Phase 3 composition changes not yet opened in AutoCAD.", "Medium", "Open - user acceptance"),
    ("OI-15", "TS feeder position for F-14", "Availability of a spare / expandable 27.6 kV feeder position and TS capacity is a dependency of ALT-C (and of every staged option); cost is an illustrative allowance.", "High", "Open"),
    ("OI-16", "F-14 route", "Route length 8 km assumed; route survey, municipal consent and easements required. Route length is a top-3 driver of the ALT-C vs staged-BESS comparison.", "High", "Open"),
    ("OI-17", "BESS ownership / regulatory treatment", "Utility-owned BESS for deferral (staged options) requires confirmation of regulatory treatment and operating agreements.", "Medium", "Open"),
]


def write_all():
    b = CFG.load_basis()
    DOCS.mkdir(exist_ok=True)
    assumptions(b).to_csv(DOCS / "assumptions_register.csv", index=False)
    pd.DataFrame(REFERENCES, columns=["id", "reference", "access", "edition_or_date", "used_for", "status"]).to_csv(
        DOCS / "references_register.csv", index=False)
    pd.DataFrame(ISSUES, columns=["id", "topic", "description", "priority", "status"]).to_csv(
        DOCS / "outstanding_issues_register.csv", index=False)
    reg = []
    cad_reg = CFG.OUT_ROOT / "cad" / "drawing_register.csv"
    if cad_reg.exists():
        d = pd.read_csv(cad_reg)
        for r in d.itertuples():
            reg.append({"id": r.drawing_no, "type": "CAD (DXF + PDF)", "title": r.title, "sheet": r.sheet, "scale": r.scale,
                        "native_file": f"cad/dxf/{r.dxf}", "pdf": f"cad/pdf/{r.pdf}", "revision": r.revision, "status": r.status})
    layouts = ["Overall utility infrastructure site plan", "Overhead 27.6 kV distribution network plan",
               "Utility pole and span arrangement (trunk OH-T1, T001-T016)", "Underground 27.6 kV distribution infrastructure plan",
               "Solar PV, BESS and EV charging infrastructure plan", "Pole mechanical loading and guying screening",
               "Electrical voltage and equipment loading map - scenario S2", "Dedicated feeder F-14 alternative (ALT-C)"]
    for i, t in enumerate(layouts, 1):
        reg.append({"id": f"UDP-GIS-L0{i}", "type": "QGIS layout", "title": t, "sheet": "A3", "scale": "see layout",
                    "native_file": "gis/cedar_ridge_phase2.qgz", "pdf": f"gis/layouts_pdf/UDP-GIS-L0{i}.pdf",
                    "revision": b["meta"]["revision"], "status": "PRELIMINARY - NOT FOR CONSTRUCTION"})
    df = pd.DataFrame(reg)
    df.to_csv(DOCS / "drawing_register.csv", index=False)
    rev = df[["id", "title"]].copy()
    rev["rev"] = "B"
    rev["date"] = b["meta"]["date"]
    rev["description"] = "Phase 2 first issue for preliminary design review"
    rev["prepared_by"] = b["meta"]["prepared_by"]
    rev["checked_by"] = "Not checked"
    rev["approved_by"] = "Not approved (educational)"
    rev.to_csv(DOCS / "drawing_revision_register.csv", index=False)
    print(f"registers written to {DOCS.relative_to(CFG.ROOT)}")


if __name__ == "__main__":
    write_all()
