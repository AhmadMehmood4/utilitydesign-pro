"""Cost library, bill of materials (BOM) and CAPEX build-up (low / base / high).

Data flow (single source of truth):
    cost_database.csv  --(FX, escalation, scale factors from economics.json)-->  unit-cost library (CAD, base date)
    material_takeoff.csv + *_schedule.csv + design basis  -->  BOM rows (quantity, asset IDs, drawing, allocation)
    BOM x library  -->  direct cost  -> + indirects (only on items whose rate excludes overheads)
                                     -> + contingency  -> CAPEX by alternative (common / incremental / total)

Double-counting rules (also in the BOM 'dc_rule' column and docs/estimate_basis.md):
  DC-01  OH line priced as structures (poles) + per-km remainder; poles, conductor, framing,
         insulators, crossarms, guys, anchors and grounds from the takeoff are MEMO rows (cost in assembly).
  DC-02  Riser equipment priced per riser; the riser pole itself is also one of the OH structures
         (conservative overlap, small).
  DC-03  Labour is priced separately ONLY for work not inside installed unit rates (commissioning,
         tie-in, temporary switching).
  DC-04  BESS site adders kept low because NREL power/BOS costs already include part of that scope.
  DC-05  Indirect percentages apply only to items whose source rate excludes overheads/EPC.
  DC-06  DER-owner assets (PV-1, TX-PV) and the shared DER recloser are EXCLUDED from utility cost;
         a BESS interconnection recloser is carried in ALT-B only.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from .. import config as CFG

LEVELS = ("low", "base", "high")
ROOT = CFG.ROOT


def econ_config(path=None) -> dict:
    p = Path(path or os.environ.get("UDP_ECON_CONFIG") or ROOT / "data" / "inputs" / "economics.json")
    e = json.loads(p.read_text())
    e["_path"] = str(p)
    return e


# ------------------------------------------------------------------ cost library
def cost_library(econ: dict) -> pd.DataFrame:
    """Convert every library item to CAD at the base date. Columns low/base/high (CAD per unit)."""
    db = pd.read_csv(ROOT / "data" / "references" / "cost_database.csv")
    # optional per-item overrides of SOURCE values (used by experiments / the application):
    #   economics.json "cost_overrides": {"TX-1PH-PAD": {"src_base": 25000}}
    for item, ov in (econ.get("cost_overrides") or {}).items():
        if item not in set(db.item_id):
            raise ValueError(f"cost_overrides: unknown cost item {item!r}")
        for k, v in ov.items():
            if k not in ("src_low", "src_base", "src_high"):
                raise ValueError(f"cost_overrides[{item}]: only src_low/src_base/src_high may be overridden, not {k!r}")
            if not isinstance(v, (int, float)) or v < 0:
                raise ValueError(f"cost_overrides[{item}].{k} must be a non-negative number")
            db.loc[db.item_id == item, k] = float(v)
    fin = econ["financial"]
    base_year = fin["price_base_year"]
    esc = fin["escalation_nominal"]
    out = []
    for r in db.itertuples():
        fx = fin["fx_usd_cad"] if r.src_currency == "USD" else 1.0
        e_factor = (1 + esc) ** max(0, base_year - int(r.source_year)) if r.src_unit not in ("factor", "fraction", "ratio") else 1.0
        conv = float(r.unit_conversion)
        vals = {}
        for lv in LEVELS:
            v = float(getattr(r, f"src_{lv}"))
            if r.src_unit in ("factor", "fraction", "ratio"):
                vals[lv] = v
                continue
            vals[lv] = v * conv * fx * e_factor
        out.append({"item_id": r.item_id, "group": r.group, "category": r.category, "description": r.description,
                    "unit": r.unit, **vals, "fx_applied": fx, "escalation_factor": round(e_factor, 4),
                    "source_year": int(r.source_year), "src_currency": r.src_currency,
                    "scale_adj_key": r.scale_adj_key if isinstance(r.scale_adj_key, str) else "",
                    "classification": r.classification, "includes_overheads": r.includes_overheads,
                    "source_name": r.source_name, "url": r.url if isinstance(r.url, str) else "",
                    "confidence": r.confidence, "limitations": r.limitations if isinstance(r.limitations, str) else ""})
    lib = pd.DataFrame(out).set_index("item_id")
    # BESS: utility-scale reference -> small-system scale factor x NREL low/mid/high range ratio
    sf = econ["bess"]["small_system_scale_factor"]
    rng = lib.loc["BESS-RANGE", list(LEVELS)]
    for it in ("BESS-ENERGY", "BESS-POWER"):
        b0 = float(lib.loc[it, "base"])
        for lv in LEVELS:
            lib.loc[it, lv] = b0 * sf[lv] * rng[lv]
    # OH decomposition: per-km remainder after the reference pole density (DC-01)
    # OH-LINE-NEW low = lower of the NG range and the CMP 2022 benchmark (escalated) -> wider, honest range
    lib.loc["OH-LINE-NEW", "low"] = min(lib.loc["OH-LINE-NEW", "low"], lib.loc["OH-LINE-NEW-CMP", "base"])
    dens = econ["oh"]["reference_poles_per_km"]
    pb = lib.loc["POLE-HONI", "base"]     # base pole rate used for the split so low <= base <= high is preserved
    rem = {lv: max(0.3 * lib.loc["OH-LINE-NEW", lv], lib.loc["OH-LINE-NEW", lv] - dens * pb) for lv in LEVELS}
    lib.loc["OH-REMAINDER-KM"] = {**lib.loc["OH-LINE-NEW"].to_dict(), **rem,
                                  "description": f"OH line per-km remainder (conductor, framing share, typical guying, stringing): OH-LINE-NEW minus {dens} poles/km x POLE-HONI",
                                  "classification": "derived (adjusted international - verified public)", "unit": "km"}
    # labour: loaded crew-hour rate
    m = econ["estimate"]["labour_loaded_multiplier"]
    lib.loc["LAB-LOADED"] = {**lib.loc["LAB-LINE"].to_dict(), **{lv: lib.loc["LAB-LINE", lv] * m for lv in LEVELS},
                             "description": f"Loaded crew-hour rate = Job Bank wage x {m} (illustrative multiplier)",
                             "classification": "derived (verified public wage x illustrative multiplier)", "unit": "h"}
    return lib


def tx3_unit(lib, kva, lv):
    """3-ph padmount: linear-in-kVA interpolation inside the published 75-2,500 kVA range (assumption)."""
    lo, hi = lib.loc["TX-3PH-PAD", "low"], lib.loc["TX-3PH-PAD", "high"]
    base = lo + (hi - lo) * (min(max(kva, 75), 2500) - 75) / (2500 - 75)
    return {"low": base * 0.85, "base": base, "high": base * 1.25}[lv]


# ------------------------------------------------------------------ BOM
ALLOC = ("COMMON", "FUTURE", "ALT-A2", "ALT-B", "ALT-C", "TEMPORARY", "ALLOWANCE", "OPTIONAL", "EXCLUDED")


def _row(**k):
    base = {"bom_id": "", "allocation": "COMMON", "category": "", "description": "", "qty": 0.0, "unit": "",
            "cost_item": "", "priced": True, "qty_source": "", "asset_ids": "", "drawing": "", "dc_rule": "",
            "year_offset": 0, "assumption": "", "kva": None}
    base.update(k)
    return base


def build_bom(b: dict, econ: dict, out_root: Path | None = None, bess=(1.0, 4.0), f14_km=None) -> pd.DataFrame:
    out_root = out_root or CFG.OUT_ROOT
    S = out_root / "outputs" / "schedules"
    mto = pd.read_csv(S / "material_takeoff.csv")
    poles = pd.read_csv(S / "pole_schedule.csv")
    spans = pd.read_csv(S / "span_schedule.csv")
    tx = pd.read_csv(S / "transformer_schedule.csv")
    ug = pd.read_csv(S / "ug_cable_schedule.csv")
    eq = pd.read_csv(S / "equipment_schedule.csv")
    rows = []
    km = spans.groupby("line_id").length_m.sum() / 1000.0
    n_poles = len(poles)
    # --- OH (DC-01)
    rows.append(_row(bom_id="B-OH-01", category="OH structures", description="Installed wood pole structures incl. framing (trunk + branch)",
                     qty=n_poles, unit="ea", cost_item="POLE-HONI", qty_source="pole_schedule.csv (row count)",
                     asset_ids=f"{poles.pole_id.iloc[0]}..{poles.pole_id.iloc[-1]} ({n_poles})", drawing="UDP-E-004, E-005..E-008, E-014", dc_rule="DC-01"))
    rows.append(_row(bom_id="B-OH-02", category="OH line", description="OH line per-km remainder (conductor, stringing, framing share) - OH-T1 + OH-B1",
                     qty=float(km.sum()), unit="km", cost_item="OH-REMAINDER-KM", qty_source="span_schedule.csv sum(length_m)",
                     asset_ids=", ".join(km.index), drawing="UDP-E-003, E-004, E-008", dc_rule="DC-01"))
    for i, r in enumerate(mto.itertuples(), 1):
        if r.category in ("Poles", "OH conductor", "Framing assemblies", "Insulators", "Crossarms", "Guying", "Grounding"):
            rows.append(_row(bom_id=f"B-MEMO-{i:02d}", category=f"MEMO - {r.category}", description=r.item, qty=r.quantity,
                             unit=r.unit, cost_item="(in B-OH-01/02)", priced=False, qty_source=f"material_takeoff.csv [{r.basis}]",
                             drawing="UDP-E-004/E-014", dc_rule="DC-01", assumption=r.note))
    # --- risers, switches, switchgear
    risers = eq[eq.equip_id.str.startswith("FCO-")]
    rows.append(_row(bom_id="B-EQ-01", category="Equipment", description="Riser structures (3-ph cutouts, arresters, terminations, guard)",
                     qty=len(risers), unit="ea", cost_item="RISER-3PH", qty_source="equipment_schedule.csv FCO-*",
                     asset_ids=", ".join(risers.equip_id), drawing="UDP-E-009", dc_rule="DC-02"))
    rows.append(_row(bom_id="B-EQ-02", category="Equipment", description="SW-SP 3-ph gang-operated load-break switch (development isolation; ALT-C N.O. tie)",
                     qty=1, unit="ea", cost_item="OH-SW-GANG", qty_source="equipment_schedule.csv SW-SP", asset_ids="SW-SP", drawing="UDP-E-001"))
    pms = eq[eq.equip_id.str.startswith("PMS-")]
    rows.append(_row(bom_id="B-EQ-03", category="Equipment", description="28 kV pad-mounted switchgear", qty=len(pms), unit="ea",
                     cost_item="PMS-SWGR", qty_source="equipment_schedule.csv PMS-*", asset_ids=", ".join(pms.equip_id), drawing="UDP-E-009"))
    nops = eq[eq.equip_id.str.startswith("NOP-")]
    rows.append(_row(bom_id="B-MEMO-NOP", category="MEMO - switching", description="UG loop normally-open points (padmount elbows)", qty=len(nops),
                     unit="ea", cost_item="(in TX-1PH-PAD)", priced=False, qty_source="equipment_schedule.csv NOP-*", asset_ids=", ".join(nops.equip_id),
                     drawing="UDP-E-009"))
    # --- transformers
    for sid, grp in tx[tx.category == "Residential padmount"].groupby("serves"):
        future = b["subdivisions"][sid]["phase"] == 2
        rows.append(_row(bom_id=f"B-TX-{sid}", allocation="FUTURE" if future else "COMMON", category="Transformers",
                         description=f"1-ph 50 kVA residential padmounts - {sid}", qty=len(grp), unit="ea", cost_item="TX-1PH-PAD",
                         qty_source="transformer_schedule.csv", asset_ids=f"{grp.tx_id.iloc[0]}..{grp.tx_id.iloc[-1]}", drawing="UDP-E-009, E-014",
                         year_offset=econ["timing"]["future_phase2_year"] if future else 0))
    for r in tx[tx.category == "3-ph padmount (commercial/EV)"].itertuples():
        rows.append(_row(bom_id=f"B-TX-{r.serves}", category="Transformers", description=f"3-ph padmount {int(r.kVA)} kVA - {r.tx_id}",
                         qty=1, unit="ea", cost_item="TX-3PH-PAD", kva=float(r.kVA), qty_source="transformer_schedule.csv",
                         asset_ids=r.tx_id, drawing="UDP-E-001, E-011", assumption="Assumed utility-owned (secondary-metered customer)."))
    # --- UG cable + civil
    one = ug[ug.phases.str.startswith("1-ph")]
    three = ug[ug.phases.str.startswith("3-ph") & ~ug.cable_id.isin(["UG-PV", "UG-BESS"])]
    for r in one.itertuples():
        sid = r.cable_id.split("-")[1]
        future = b["subdivisions"].get(sid, {}).get("phase") == 2
        rows.append(_row(bom_id=f"B-UG-{sid}", allocation="FUTURE" if future else "COMMON", category="UG cable",
                         description=f"1-ph 28 kV loop cable {r.cable_id} (route km x UG rate x 1-ph factor)", qty=r.route_length_m / 1000, unit="km",
                         cost_item="UG-CABLE-DUCT*UG-1PH-FACTOR", qty_source="ug_cable_schedule.csv route_length_m", asset_ids=r.cable_id,
                         drawing="UDP-E-009", year_offset=econ["timing"]["future_phase2_year"] if future else 0))
    rows.append(_row(bom_id="B-UG-3PH", category="UG cable", description="3-ph 28 kV cable: riser legs, PLAZA, SCHOOL, EV hub",
                     qty=three.route_length_m.sum() / 1000, unit="km", cost_item="UG-CABLE-DUCT", qty_source="ug_cable_schedule.csv 3-ph",
                     asset_ids=", ".join(three.cable_id), drawing="UDP-E-001, E-009"))
    rows.append(_row(bom_id="B-UG-SLACK", category="MEMO - UG cable", description="Cable slack / terminations (order length - route length)",
                     qty=(ug.order_length_m - ug.route_length_m).sum(), unit="m", cost_item="(in UG rate)", priced=False,
                     qty_source="ug_cable_schedule.csv", drawing="UDP-E-009"))
    civ_route = (one.route_length_m.sum() + three.route_length_m.sum())
    rows.append(_row(bom_id="B-CIV-01", allocation="ALLOWANCE", category="Civil", description="Trench + duct (if not developer-installed) - phase 1 routes + services",
                     qty=civ_route, unit="m", cost_item="CIV-TRENCH", qty_source="ug_cable_schedule.csv route lengths (excl. PV/BESS)",
                     drawing="UDP-E-009, E-013", assumption="Included as an allowance; may be developer scope."))
    # --- labour priced separately (DC-03)
    lh = econ["labour_hours"]
    rows.append(_row(bom_id="B-LAB-01", category="Labour", description="Commissioning, testing, energization - development scope",
                     qty=lh["common_commissioning"][1], unit="h", cost_item="LAB-LOADED", qty_source="economics.json labour_hours (illustrative)", dc_rule="DC-03"))
    # --- ALT-A2
    rows.append(_row(bom_id="B-A2-01", allocation="ALT-A2", category="OH line", description="Trunk conductor upsizing to 477 kcmil Hawk (increment on OH-T1 cost)",
                     qty=1, unit="factor x OH-T1 cost", cost_item="OH-UPSIZE-PCT", qty_source="design basis scenario ALT-A2",
                     asset_ids="OH-T1", drawing="UDP-E-001",
                     kva=float(km[[i for i in km.index if i.startswith("OH-T")]].sum() / km.sum()),
                     assumption="'kva' column holds the trunk share of OH route length for this row"))
    # --- ALT-B (BESS, parameterised)
    p, e = bess
    rows += bess_rows(b, econ, p, e, alloc="ALT-B")
    # --- ALT-C
    f14 = f14_km if f14_km is not None else econ["feeder"]["route_length_km"]["base"]
    np14 = round(f14 * econ["oh"]["f14_poles_per_km"])
    rows += [
        _row(bom_id="B-C-01", allocation="ALT-C", category="Dedicated feeder", description=f"F-14 OH structures ({econ['oh']['f14_poles_per_km']}/km x {f14:.1f} km; route not surveyed)",
             qty=np14, unit="ea", cost_item="POLE-HONI", qty_source="economics.json feeder.route_length_km x f14_poles_per_km", asset_ids="F-14 (schematic)", drawing="UDP-E-012", dc_rule="DC-01"),
        _row(bom_id="B-C-02", allocation="ALT-C", category="Dedicated feeder", description="F-14 OH line per-km remainder (477 kcmil Hawk)",
             qty=f14, unit="km", cost_item="OH-REMAINDER-KM", qty_source="design basis feeders.F-14.length_km (ASSUMED)", asset_ids="F-14", drawing="UDP-E-012", dc_rule="DC-01"),
        _row(bom_id="B-C-03", allocation="ALT-C", category="Dedicated feeder", description="TS feeder position CB-F14 (breaker, relays, bus work, egress) - allowance",
             qty=1, unit="ea", cost_item="FDR-POSITION", qty_source="equipment_schedule.csv CB-F14", asset_ids="CB-F14", drawing="UDP-E-001, E-012"),
        _row(bom_id="B-C-04", allocation="ALT-C", category="Dedicated feeder", description="P&C changes: F-14 relay + SW-SP tie / F-12 adjustments",
             qty=2, unit="ea", cost_item="PC-RELAY", asset_ids="CB-F14, SW-SP", drawing="UDP-E-012"),
        _row(bom_id="B-C-05", allocation="ALT-C", category="Dedicated feeder", description="Protection settings / coordination update (F-12, F-14)",
             qty=2, unit="ea", cost_item="PC-SETTINGS", asset_ids="CB-F12, CB-F14", drawing="UDP-E-012"),
        _row(bom_id="B-C-06", allocation="ALT-C", category="Dedicated feeder", description="Feeder metering, SCADA / communications", qty=1, unit="lot",
             cost_item="METERING-COMMS", asset_ids="CB-F14", drawing="UDP-E-012"),
        _row(bom_id="B-C-07", allocation="ALT-C", category="Dedicated feeder", description="Easements / municipal consent / ROW (per km)", qty=f14, unit="km",
             cost_item="ROW-EASEMENT", asset_ids="F-14 route", drawing="UDP-E-012"),
        _row(bom_id="B-C-08", allocation="ALT-C", category="Dedicated feeder", description="F-14 sectionalizing switch (mid-route)", qty=1, unit="ea",
             cost_item="OH-SW-GANG", asset_ids="SW-F14-1 (new)", drawing="UDP-E-012"),
        _row(bom_id="B-C-09", allocation="ALT-C", category="Labour", description="Tie-in, cut-over and commissioning of F-14", qty=lh["altc_tie_in_and_commissioning"][1],
             unit="h", cost_item="LAB-LOADED", qty_source="economics.json labour_hours (illustrative)", dc_rule="DC-03"),
        _row(bom_id="B-C-10", allocation="TEMPORARY", category="Labour", description="Temporary switching / load transfer during F-14 cut-over (ALT-C)",
             qty=lh["altc_temporary_switching"][1], unit="h", cost_item="LAB-LOADED", qty_source="economics.json labour_hours (illustrative)", dc_rule="DC-03"),
    ]
    # --- OPTIONAL / EXCLUDED (zero cost, documented)
    rows += [
        _row(bom_id="B-X-01", allocation="EXCLUDED", category="DER (owner)", description="PV-1 2 MWac array and TX-PV 2500 kVA step-up", qty=1, unit="lot",
             cost_item="", priced=False, asset_ids="PV-1, TX-PV", drawing="UDP-E-010", dc_rule="DC-06", assumption="DER-owner cost responsibility."),
        _row(bom_id="B-X-02", allocation="EXCLUDED", category="DER (owner)", description="REC-DER shared PV interconnection recloser (PV share)", qty=1, unit="ea",
             cost_item="", priced=False, asset_ids="REC-DER", drawing="UDP-E-010", dc_rule="DC-06"),
        _row(bom_id="B-X-03", allocation="EXCLUDED", category="Exclusion", description="HST, land purchase, financing/AFUDC, TS transformer capacity upgrade, customer secondary services, connection cost recovery/allocation",
             qty=1, unit="lot", cost_item="", priced=False),
        _row(bom_id="B-O-01", allocation="OPTIONAL", category="Optional", description="Remote-controlled (SCADA) SW-SP for faster ALT-C load transfer - not priced", qty=1, unit="ea",
             cost_item="", priced=False, asset_ids="SW-SP"),
    ]
    return pd.DataFrame(rows)


def bess_rows(b, econ, p, e, alloc="ALT-B"):
    kva = 1500.0 * p   # same kVA/MW ratio as TX-BESS (1500 kVA for 1 MW) in the design basis
    lh = econ["labour_hours"]
    tag = f"{p:g}MW/{e:g}MWh"
    return [
        _row(bom_id="B-B-01", allocation=alloc, category="BESS", description=f"BESS energy capital {tag}", qty=e * 1000, unit="kWh",
             cost_item="BESS-ENERGY", qty_source="economics.json bess candidate / design basis der.BESS", asset_ids="BESS-1", drawing="UDP-E-010"),
        _row(bom_id="B-B-02", allocation=alloc, category="BESS", description=f"BESS power capital (PCS, BOP) {tag}", qty=p * 1000, unit="kW",
             cost_item="BESS-POWER", asset_ids="BESS-1", drawing="UDP-E-010"),
        _row(bom_id="B-B-03", allocation=alloc, category="BESS", description="BESS site adders (pad, fencing, fire interface, EMS-SCADA) x BESS equipment",
             qty=1, unit="factor", cost_item="BESS-FIRE-CIVIL", drawing="UDP-E-010", dc_rule="DC-04"),
        _row(bom_id="B-B-04", allocation=alloc, category="BESS", description=f"BESS MV step-up transformer {kva:.0f} kVA", qty=1, unit="ea",
             cost_item="TX-3PH-PAD", kva=kva, qty_source="transformer_schedule.csv TX-BESS (scaled 1500 kVA/MW)", asset_ids="TX-BESS", drawing="UDP-E-010"),
        _row(bom_id="B-B-05", allocation=alloc, category="BESS", description="BESS interconnection recloser (utility-owned BESS)", qty=1, unit="ea",
             cost_item="RECLOSER", asset_ids="REC-DER (BESS share)", drawing="UDP-E-010", dc_rule="DC-06"),
        _row(bom_id="B-B-06", allocation=alloc, category="Labour", description="BESS commissioning / utility integration testing", qty=lh["altb_commissioning"][1],
             unit="h", cost_item="LAB-LOADED", qty_source="economics.json labour_hours (illustrative)", dc_rule="DC-03"),
        _row(bom_id="B-B-07", allocation=alloc, category="BESS", description="UG cable PMS-J4 -> BESS (UG-BESS)", qty=0.1627, unit="km",
             cost_item="UG-CABLE-DUCT", qty_source="ug_cable_schedule.csv UG-BESS", asset_ids="UG-BESS", drawing="UDP-E-010"),
    ]


# ------------------------------------------------------------------ pricing
def price_bom(bom: pd.DataFrame, lib: pd.DataFrame, econ: dict, factors: dict | None = None) -> pd.DataFrame:
    """Unit costs and extended direct costs for each level. `factors` = optional multipliers by
    library group or item id (used by the sensitivity / Monte Carlo engines)."""
    factors = factors or {}
    df = bom.copy()
    lh = econ["labour_hours"]
    oh_t1_cost = {}
    for lv in LEVELS:
        units, ext = [], []
        for r in df.itertuples():
            u = 0.0
            if r.priced and r.cost_item:
                ci = r.cost_item
                if ci == "UG-CABLE-DUCT*UG-1PH-FACTOR":
                    u = lib.loc["UG-CABLE-DUCT", lv] * lib.loc["UG-1PH-FACTOR", lv]
                    g = "UG"
                elif ci == "TX-3PH-PAD":
                    u = tx3_unit(lib, r.kva, lv)
                    g = "EQ"
                elif ci == "BESS-FIRE-CIVIL":
                    beq = df[(df.allocation == r.allocation) & df.cost_item.isin(["BESS-ENERGY", "BESS-POWER"])]
                    u = lib.loc[ci, lv] * sum(lib.loc[x.cost_item, lv] * x.qty * _f(factors, lib, x.cost_item) for x in beq.itertuples())
                    g = "BESS"
                elif ci == "OH-UPSIZE-PCT":
                    trunk = df[df.bom_id.isin(["B-OH-01", "B-OH-02"])]
                    t1 = sum(lib.loc[x.cost_item, lv] * x.qty * _f(factors, lib, x.cost_item) for x in trunk.itertuples())
                    u = lib.loc[ci, lv] * t1 * r.kva   # trunk share of the OH line (by route length)
                    g = "OH"
                else:
                    u = lib.loc[ci, lv]
                    g = lib.loc[ci, "group"]
                u *= _f(factors, lib, ci if ci in lib.index else None)
            qty = r.qty
            if r.cost_item == "LAB-LOADED":   # crew-hours have their own low/high quantities
                key = {"B-LAB-01": "common_commissioning", "B-C-09": "altc_tie_in_and_commissioning",
                       "B-C-10": "altc_temporary_switching", "B-B-06": "altb_commissioning"}.get(r.bom_id)
                if key:
                    qty = lh[key][LEVELS.index(lv)]
            units.append(u)
            ext.append(u * qty if r.priced else 0.0)
        df[f"unit_{lv}"] = units
        df[f"direct_{lv}"] = ext
    df["includes_overheads"] = [lib.loc[c.split("*")[0], "includes_overheads"] if c and c.split("*")[0] in lib.index else "N"
                                for c in df.cost_item.fillna("")]
    return df


def _f(factors, lib, item):
    if not factors or item is None:
        return 1.0
    f = factors.get(item, 1.0)
    if item in lib.index:
        f *= factors.get("group:" + str(lib.loc[item, "group"]), 1.0)
    return f


def capex_summary(priced: pd.DataFrame, econ: dict, factors=None) -> pd.DataFrame:
    """Direct, indirect (DC-05), contingency and total by allocation and level."""
    est = econ["estimate"]
    factors = factors or {}
    ind_pct = est["indirect_engineering_pct"] + est["indirect_pm_cm_pct"] + est["indirect_owner_pct"]
    ind_pct *= factors.get("indirect_pct", 1.0)
    rows = []
    for alloc, g in priced.groupby("allocation"):
        for lv in LEVELS:
            d = g[f"direct_{lv}"].sum()
            d_no = g.loc[g.includes_overheads != "Y", f"direct_{lv}"].sum()
            ind = d_no * ind_pct
            cont = (d + ind) * est["contingency_pct"][lv] * factors.get("contingency", 1.0)
            rows.append({"allocation": alloc, "level": lv, "direct": d, "indirect_base_subtotal": d_no, "indirect": ind,
                         "contingency": cont, "total": d + ind + cont})
    return pd.DataFrame(rows)


def alt_capex(summary: pd.DataFrame, lv="base") -> dict:
    s = summary[summary.level == lv].set_index("allocation").total
    g = lambda k: float(s.get(k, 0.0))
    common = g("COMMON") + g("ALLOWANCE")
    return {"common_initial": common, "common_future": g("FUTURE"), "ALT-A2": g("ALT-A2"), "ALT-B": g("ALT-B"),
            "ALT-C": g("ALT-C") + g("TEMPORARY")}
