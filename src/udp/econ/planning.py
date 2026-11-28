"""Project planning data: WBS, conceptual schedule (CPM), procurement lead times, RACI,
deliverables, risk register and coordination templates.

Durations, lead times and risk ratings are ILLUSTRATIVE planning assumptions for a hypothetical
project; public lead-time observations are cited where used.  Roles only - no named people,
no real company commitments.  Example rows in coordination templates are labelled ILLUSTRATIVE.
"""
from __future__ import annotations

import pandas as pd

ROLES = ["Project Manager (PM)", "Distribution Planning Engineer (PLN)", "Distribution Design Engineer (DES)",
         "Protection & Control Engineer (PC)", "GIS / CAD Technologist (GIS)", "Cost Estimator (EST)",
         "Procurement Lead (PRO)", "Construction Manager (CM)", "Host Utility (LDC) Planning - client role (LDC)",
         "Developer's Consultant - client role (DEV)", "Municipality / Road Authority (MUN)"]
SHORT = ["PM", "PLN", "DES", "PC", "GIS", "EST", "PRO", "CM", "LDC", "DEV", "MUN"]

# id, wbs, name, discipline, duration_wk, preds, deliverable, kind
ACTIVITIES = [
    ("A100", "1.1", "Project initiation, charter and scope confirmation", "PM", 2, [], "Project charter", "task"),
    ("A110", "1.2", "Kick-off with host utility and developer (meeting)", "PM", 1, ["A100"], "Kick-off minutes", "task"),
    ("A200", "2.1", "Data request: F-12 model, protection, TS data; model validation", "PLN", 6, ["A110"], "Validated feeder model", "task"),
    ("A210", "2.2", "Development load and phasing confirmation", "PLN", 4, ["A110"], "Load forecast memo", "task"),
    ("A300", "2.3", "Planning study: power flow, short circuit, BESS, alternatives, economics", "PLN", 6, ["A200", "A210"], "Planning report + workbooks", "task"),
    ("M1", "2.4", "DECISION GATE: preferred alternative approved", "PM", 0, ["A300"], "Decision memo", "milestone"),
    ("A400", "3.1", "F-14 route selection, topographic and utility-locate survey", "DES", 8, ["M1"], "Survey base plan", "task"),
    ("A410", "3.2", "Geotechnical investigation (anchors, pole setting)", "DES", 6, ["A400"], "Geotechnical report", "task"),
    ("A420", "3.3", "Municipal consent, road-occupancy and easements", "MUN", 26, ["A400"], "Consents / easements", "task"),
    ("A430", "3.4", "TS feeder-position and capacity confirmation (host utility)", "LDC", 12, ["M1"], "TS position confirmation", "task"),
    ("A500", "4.1", "Detailed design - development OH/UG (phase 1)", "DES", 12, ["M1"], "IFC drawings (development)", "task"),
    ("A510", "4.2", "Detailed design - F-14 overhead line", "DES", 16, ["A400", "A410"], "IFC drawings (F-14)", "task"),
    ("A520", "4.3", "Protection & control design and settings", "PC", 10, ["A430", "A510"], "P&C package + settings", "task"),
    ("A530", "4.4", "Design reviews (60 / 90 / IFC) and issue for construction", "DES", 6, ["A510", "A520"], "IFC package", "task"),
    ("M2", "4.5", "MILESTONE: IFC issued (F-14)", "PM", 0, ["A530"], "", "milestone"),
    ("A600", "5.1", "Procure 3-ph / 1-ph padmount transformers (long lead)", "PRO", 60, ["A500"], "PO + delivery", "task"),
    ("A610", "5.2", "Procure 28 kV padmounted switchgear", "PRO", 44, ["A500"], "PO + delivery", "task"),
    ("A620", "5.3", "Procure poles, conductor, hardware (F-14)", "PRO", 20, ["M2"], "PO + delivery", "task"),
    ("A630", "5.4", "Procure TS breaker, relays (F-14 position)", "PRO", 52, ["A520"], "PO + delivery", "task"),
    ("A700", "6.1", "Construct development OH/UG phase 1", "CM", 26, ["A600", "A610"], "Energized phase 1", "task"),
    ("A710", "6.2", "Construct F-14 overhead line", "CM", 30, ["A620", "A420"], "Line complete", "task"),
    ("A720", "6.3", "Install TS feeder position", "CM", 12, ["A630", "M2"], "Position installed", "task"),
    ("A800", "7.1", "Testing and commissioning (F-14, P&C, SW-SP tie)", "PC", 6, ["A710", "A720"], "Commissioning records", "task"),
    ("A810", "7.2", "Energization and load transfer of Cedar Ridge to F-14", "CM", 2, ["A800"], "Switching order", "task"),
    ("M3", "7.3", "MILESTONE: F-14 in service", "PM", 0, ["A810"], "", "milestone"),
    ("A900", "8.1", "As-built drawings, GIS update, closeout and lessons learned", "GIS", 8, ["M3"], "Closeout report", "task"),
]

LEAD_TIMES = [
    ("Pad-mounted distribution transformers (3-ph)", 75, "Wood Mackenzie opinion article (date not confirmed): padmount lead times ~75 weeks ARO on average; EEPower (2025) reports distribution lead times averaged 30 weeks in Q2-2025. Plan uses the conservative value.",
     "https://www.woodmac.com/zh/news/opinion/4-years-into-a-difficult-transformers-market-in-the-us-is-there-a-potential-end-in-sight/"),
    ("Distribution transformers (new factory-built)", 60, "Power Magazine partner content (2025): new distribution transformers can run 60-80 weeks.",
     "https://www.powermag.com/partner-content/beating-the-transformer-bottleneck-remanufacturing-build-to-stock-and-smart-procurement/"),
    ("Switchgear", 44, "Power Magazine (2026) citing Wood Mackenzie Q2-2025: switchgear averaged 44 weeks.",
     "https://powermag.com/transformers-in-2026-shortage-scramble-or-self-inflicted-crisis/"),
    ("TS breaker + relays", 52, "ILLUSTRATIVE planning assumption (no public figure retrieved).", ""),
    ("Poles, conductor, hardware", 20, "ILLUSTRATIVE planning assumption.", ""),
    ("BESS (ALT-B / staged options)", 40, "ILLUSTRATIVE planning assumption.", ""),
]


def cpm(acts=ACTIVITIES) -> pd.DataFrame:
    df = pd.DataFrame(acts, columns=["id", "wbs", "name", "discipline", "duration_wk", "preds", "deliverable", "kind"])
    es, ef = {}, {}
    for r in df.itertuples():
        es[r.id] = max([ef[p] for p in r.preds], default=0)
        ef[r.id] = es[r.id] + r.duration_wk
    finish = max(ef.values())
    succ = {i: [] for i in df.id}
    for r in df.itertuples():
        for p in r.preds:
            succ[p].append(r.id)
    lf, ls = {}, {}
    for r in reversed(list(df.itertuples())):
        lf[r.id] = min([ls[s] for s in succ[r.id]], default=finish)
        ls[r.id] = lf[r.id] - r.duration_wk
    df["ES"] = df.id.map(es)
    df["EF"] = df.id.map(ef)
    df["LS"] = df.id.map(ls)
    df["LF"] = df.id.map(lf)
    df["float"] = df.LS - df.ES
    df["critical"] = df["float"] == 0
    return df


def raci() -> pd.DataFrame:
    m = {  # activity id -> {role: letter}
        "A100": {"PM": "A", "PLN": "C", "DES": "C", "EST": "C", "LDC": "C", "DEV": "C"},
        "A200": {"PM": "A", "PLN": "R", "LDC": "C", "GIS": "C"}, "A300": {"PM": "A", "PLN": "R", "DES": "C", "EST": "R", "LDC": "C"},
        "M1": {"PM": "R", "LDC": "A", "DEV": "C", "PLN": "C", "EST": "C"}, "A400": {"DES": "R", "GIS": "R", "PM": "A", "MUN": "I"},
        "A420": {"PM": "A", "DES": "R", "MUN": "C", "LDC": "C"}, "A430": {"LDC": "R", "PLN": "C", "PC": "C", "PM": "A"},
        "A510": {"DES": "R", "PM": "A", "GIS": "R", "PC": "C", "CM": "C"}, "A520": {"PC": "R", "PM": "A", "LDC": "C", "DES": "C"},
        "A530": {"DES": "R", "PM": "A", "LDC": "C", "PC": "C", "CM": "C"}, "A600": {"PRO": "R", "PM": "A", "DES": "C"},
        "A710": {"CM": "R", "PM": "A", "DES": "C", "MUN": "I"}, "A800": {"PC": "R", "CM": "R", "PM": "A", "LDC": "C"},
        "A810": {"CM": "R", "LDC": "A", "PC": "C", "DEV": "I"}, "A900": {"GIS": "R", "PM": "A", "DES": "C", "LDC": "I"},
    }
    names = {a[0]: a[2] for a in ACTIVITIES}
    rows = []
    for aid, d in m.items():
        rows.append({"activity": aid, "name": names[aid], **{s: d.get(s, "") for s in SHORT}})
    return pd.DataFrame(rows)


def deliverables() -> pd.DataFrame:
    d = [
        ("D-01", "Planning study report (power flow, short circuit, BESS)", "PLN", "docs/electrical_studies_phase2.md", "Issued - preliminary"),
        ("D-02", "Engineering cost estimate workbook", "EST", "excel/UDP_Engineering_Cost_Estimate.xlsx", "Issued - preliminary"),
        ("D-03", "Lifecycle economic analysis workbook", "EST", "excel/UDP_Lifecycle_Economic_Analysis.xlsx", "Issued - preliminary"),
        ("D-04", "Project planning workbook", "PM", "excel/UDP_Project_Planning.xlsx", "Issued - preliminary"),
        ("D-05", "Decision memo (preferred alternative)", "PM", "docs/decision_memo.md", "Issued - preliminary"),
        ("D-06", "Engineering proposal", "PM", "docs/engineering_proposal.md", "Issued - preliminary"),
        ("D-07", "Estimate basis document", "EST", "docs/estimate_basis.md", "Issued - preliminary"),
        ("D-08", "Drawing package UDP-E-001..E-014 (DXF + PDF)", "DES", "cad/", "Preliminary - not for construction"),
        ("D-09", "QGIS project and 8 layouts", "GIS", "gis/cedar_ridge_phase2.qgz", "Preliminary"),
        ("D-10", "Asset schedules workbook", "DES", "outputs/schedules/UDP_Asset_Schedules.xlsx", "Preliminary"),
        ("D-11", "IFC drawing package (F-14)", "DES", "(future)", "Not started"),
        ("D-12", "P&C settings package", "PC", "(future)", "Not started"),
    ]
    return pd.DataFrame(d, columns=["id", "deliverable", "owner_role", "file_or_location", "status"])


def risk_register() -> pd.DataFrame:
    R = [
        ("R-01", "Load growth higher than forecast (EV adoption, densification)", "Technical", 3, 4,
         "Monitor annual peaks; trigger points tied to need year; ALT-C leaves ~240 A on F-14", "PLN", 2, 3, "Annual load review"),
        ("R-02", "BESS unavailable during peak (staged options)", "Technical", 2, 4,
         "PCS N-1 sizing, availability KPI in O&M contract, emergency rating / transfer plan", "PLN", 2, 3, "Only if a staged option is pursued"),
        ("R-03", "No spare TS feeder position / TS capacity for F-14", "Dependency", 3, 5,
         "Early confirmation (A430); alternatives: bus extension, adjacent TS", "LDC", 2, 4, "Decision gate M1 condition"),
        ("R-04", "Municipal consent / easements delay for F-14 route", "Approvals", 3, 4,
         "Early engagement, route options, road-allowance alignment", "PM", 2, 3, "Start A420 immediately after M1"),
        ("R-05", "Transformer and switchgear lead times exceed plan", "Procurement", 4, 3,
         "Order long-lead items at 60% design; framework agreements; standard ratings", "PRO", 3, 2, "Track lead-time indices quarterly"),
        ("R-06", "Unit-cost basis (US-derived benchmarks) not representative of Ontario 27.6 kV", "Estimate", 4, 3,
         "Replace with host-utility unit costs at next estimate update; ranges carried", "EST", 2, 2, "Estimate update at 30% design"),
        ("R-07", "F-14 route length differs from the 8 km assumption", "Estimate", 3, 3,
         "Route survey A400; sensitivity shows impact", "DES", 2, 2, ""),
        ("R-08", "Pole loading / guying worse than screening (anchors, buckling not checked)", "Technical", 3, 3,
         "Detailed structural analysis with utility standards; geotechnical input", "DES", 2, 2, ""),
        ("R-09", "Protection coordination issues on F-12/F-14 tie and DER", "Technical", 2, 3,
         "P&C study before IFC", "PC", 1, 2, ""),
        ("R-10", "Regulatory / ownership treatment of a utility BESS (staged options)", "Regulatory", 3, 3,
         "Confirm treatment with host utility before choosing a staged option", "LDC", 2, 3, ""),
        ("R-11", "Construction disruption on Concession Rd / Ridge Ave", "Construction", 3, 2,
         "Traffic management plan, staging, off-peak outages", "CM", 2, 1, ""),
        ("R-12", "Background F-12 growth reaches limit (~year 28) independent of the development", "Technical", 3, 3,
         "Use F-14 spare capacity via SW-SP load transfer; long-term plan", "LDC", 2, 2, "Long-term planning item"),
    ]
    df = pd.DataFrame(R, columns=["id", "description", "category", "likelihood_1_5", "impact_1_5", "mitigation", "owner_role",
                                  "residual_likelihood", "residual_impact", "follow_up"])
    df["rating"] = df.likelihood_1_5 * df.impact_1_5
    df["residual_rating"] = df.residual_likelihood * df.residual_impact
    return df
