"""Formula-driven Excel workbooks (openpyxl; no macros, no external links).

WB1  excel/UDP_Engineering_Cost_Estimate.xlsx
WB2  excel/UDP_Lifecycle_Economic_Analysis.xlsx
WB3  excel/UDP_Project_Planning.xlsx

openpyxl WRITES formulas but does not calculate them.  Every workbook is set to fully recalculate
on open (calcPr fullCalcOnLoad) and is independently recalculated with LibreOffice (headless) by
udp.econ.xlcheck, whose results are compared with the Python model (tolerance stated there).
Python-computed values that Excel does NOT recompute (one-way tornado, Monte Carlo, two-way
tables) are written as VALUES and labelled 'computed by udp.econ.analysis'.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference, ScatterChart, Series
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter as CL
from openpyxl.workbook.properties import CalcProperties

from . import xlsx_style as X

LEVELS = ("low", "base", "high")


def _finish(wb, path: Path):
    wb.calculation = CalcProperties(fullCalcOnLoad=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


# =============================================================================== WB1
def wb1(ctx: dict, path: Path):
    wb = Workbook()
    lib, pr, b, econ = ctx["lib"], ctx["priced"], ctx["basis"], ctx["econ"]
    ws = wb.active
    ws.title = "00 Cover"
    X.title(ws, "UDP Engineering Cost Estimate - Cedar Ridge 27.6 kV Distribution Extension (HYPOTHETICAL)",
            f"Project {b['meta']['project_no']} | price base {econ['meta']['base_date']} {econ['meta']['currency']} | {econ['meta']['location']}")
    rows = [("Purpose", "Conceptual (pre-design) capital cost estimate supporting the alternative comparison; low / base / high ranges."),
            ("Estimate maturity", "Conceptual / screening: quantities from a preliminary design model; unit costs from PUBLIC benchmarks adjusted to CAD, plus illustrative allowances. No AACE class is claimed."),
            ("Base date / currency", f"{econ['meta']['base_date']}, {econ['meta']['currency']} (real); FX and escalation inputs on sheet 03."),
            ("HST", econ["financial"]["hst_treatment"]),
            ("Not included", "Land, financing/AFUDC, TS capacity upgrade, DER-owner assets, customer secondary services, cost allocation / connection charges (see 04 BOM exclusions)."),
            ("Source of quantities", "outputs/schedules/material_takeoff.csv and UDP_Asset_Schedules.xlsx (generated from the design basis); IDs carried into 04 BOM."),
            ("Formulas", "All costs on 03-12 are formulas (INDEX/MATCH, SUMIFS, IF, IFERROR). Yellow cells with blue text are INPUTS. Workbook recalculates on open."),
            ("Reconciliation", "Sheet 12 compares every total with the Python model (udp.econ) - CHECK cell must read RECONCILED."),
            ("Status", econ["meta"]["status"])]
    X.header(ws, 5, ["Item", "Description"], widths=[24, 120])
    for i, (k, v) in enumerate(rows, 6):
        X.put(ws, i, 1, k, font=X.F_BOLD)
        X.put(ws, i, 2, v, wrap=True)
    r0 = 6 + len(rows) + 1
    X.put(ws, r0, 1, "Contents", font=X.F_BOLD, border=False)
    sheets = ["01 Design Basis", "02 Asset Schedules", "03 Unit Cost Library", "04 BOM", "05 Labour", "06 Civil", "07 Common CAPEX",
              "08 ALT-A CAPEX", "09 ALT-B CAPEX", "10 ALT-C CAPEX", "11 Engineering & Indirects", "12 Summary", "13 Dashboard", "14 References"]
    for i, s in enumerate(sheets, r0 + 1):
        c = ws.cell(row=i, column=1, value=s)
        c.hyperlink = f"#'{s}'!A1"
        c.font = Font(color="0563C1", underline="single")
    X.page(ws, False, title_txt="Cost estimate")

    # ------------------------------------------------------------ 01 Design Basis
    ws = wb.create_sheet("01 Design Basis")
    X.title(ws, "01 Design Basis (engineering inputs read from the stage-1 model)", "Values are linked to design_basis.json / study outputs at build time.")
    X.header(ws, 5, ["Parameter", "Value", "Unit", "Source"], widths=[52, 16, 12, 70])
    dbv = ctx["design_values"]
    for i, (k, v, u, s) in enumerate(dbv, 6):
        X.put(ws, i, 1, k)
        X.put(ws, i, 2, v, X.NUM2 if isinstance(v, float) else None)
        X.put(ws, i, 3, u)
        X.put(ws, i, 4, s, wrap=True)
        if k == "Trunk share of OH route length":
            X.name(wb, "TRUNK_SHARE", ws, f"$B${i}")
        if k == "Homes at build-out":
            X.name(wb, "HOMES", ws, f"$B${i}")
        if k == "Development peak demand at build-out (S2, P_dev_import)":
            X.name(wb, "DEV_MW", ws, f"$B${i}")
    X.page(ws, title_txt="Design basis")

    # ------------------------------------------------------------ 02 Asset Schedules
    ws = wb.create_sheet("02 Asset Schedules")
    X.title(ws, "02 Asset Schedules (extract - full schedules in outputs/schedules/UDP_Asset_Schedules.xlsx)")
    X.header(ws, 5, ["Asset class", "Count", "IDs", "Schedule file", "Drawing(s)"], widths=[30, 10, 60, 34, 28])
    for i, row in enumerate(ctx["asset_summary"], 6):
        for j, v in enumerate(row, 1):
            X.put(ws, i, j, v, wrap=j == 3)
    r = 6 + len(ctx["asset_summary"]) + 2
    poles = ctx["poles"]
    cols = ["pole_id", "line_id", "structure", "deflection_deg", "span_ahead_m", "utilization_unguyed", "n_guys", "guy_utilization"]
    X.put(ws, r - 1, 1, "Pole schedule extract", font=X.F_BOLD, border=False)
    X.header(ws, r, cols)
    for i, p in enumerate(poles[cols].itertuples(index=False), r + 1):
        for j, v in enumerate(p, 1):
            X.put(ws, i, j, None if (isinstance(v, float) and v != v) else v, X.NUM2 if isinstance(v, float) else None)
    ws.freeze_panes = "A6"
    X.page(ws, title_txt="Asset schedules")

    # ------------------------------------------------------------ 03 Unit Cost Library
    ws = wb.create_sheet("03 Unit Cost Library")
    X.title(ws, "03 Unit Cost Library (CAD, base date) - formulas convert source values with the inputs below")
    fin = econ["financial"]
    X.put(ws, 4, 1, "USD->CAD FX", font=X.F_BOLD); X.inp(ws, 4, 2, fin["fx_usd_cad"], "0.0000"); X.name(wb, "FX", ws, "$B$4")
    X.put(ws, 4, 3, "Escalation index /yr (illustrative)", font=X.F_BOLD); X.inp(ws, 4, 4, fin["escalation_nominal"], X.PCT); X.name(wb, "ESC", ws, "$D$4")
    X.put(ws, 4, 5, "Price base year", font=X.F_BOLD); X.inp(ws, 4, 6, fin["price_base_year"]); X.name(wb, "BASEYR", ws, "$F$4")
    X.put(ws, 5, 1, "Ref. poles per km", font=X.F_BOLD); X.inp(ws, 5, 2, econ["oh"]["reference_poles_per_km"], X.NUM1); X.name(wb, "DENS", ws, "$B$5")
    X.put(ws, 5, 3, "Labour loaded multiplier", font=X.F_BOLD); X.inp(ws, 5, 4, econ["estimate"]["labour_loaded_multiplier"], X.NUM2); X.name(wb, "LABMULT", ws, "$D$5")
    sf = econ["bess"]["small_system_scale_factor"]
    X.put(ws, 5, 5, "BESS small-system factor L/B/H", font=X.F_BOLD)
    for j, lv in enumerate(LEVELS):
        X.inp(ws, 5, 6 + j, sf[lv], X.NUM2)
    X.name(wb, "SF_LOW", ws, "$F$5"); X.name(wb, "SF_BASE", ws, "$G$5"); X.name(wb, "SF_HIGH", ws, "$H$5")
    hdr = ["item_id", "group", "category", "description", "unit", "src_low", "src_base", "src_high", "src_currency", "unit_conversion",
           "source_year", "is_factor", "FX_applied", "escalation_factor", "CAD_low", "CAD_base", "CAD_high", "includes_overheads",
           "classification", "confidence", "source", "URL", "limitations"]
    X.header(ws, 7, hdr, widths=[18, 7, 20, 46, 12, 12, 12, 12, 8, 10, 9, 7, 9, 10, 14, 14, 14, 9, 22, 10, 50, 40, 50])
    db = pd.read_csv(ctx["root"] / "data" / "references" / "cost_database.csv")
    r0 = 8
    rows_ = list(db.itertuples())
    extra = ["OH-REMAINDER-KM", "LAB-LOADED"]
    n = len(rows_) + len(extra)
    last = r0 + n - 1
    rng = lambda c: f"'03 Unit Cost Library'!${c}${r0}:${c}${last}"
    for nm, c in (("LIB_ID", "A"), ("LIB_LOW", "O"), ("LIB_BASE", "P"), ("LIB_HIGH", "Q"), ("LIB_OVH", "R"), ("LIB_GROUP", "B")):
        wb.defined_names[nm] = __import__("openpyxl").workbook.defined_name.DefinedName(nm, attr_text=rng(c))
    L = lambda item, col: f'INDEX(LIB_{col},MATCH("{item}",LIB_ID,0))'
    for i, r in enumerate(rows_):
        rr = r0 + i
        isf = "Y" if r.src_unit in ("factor", "fraction", "ratio") else "N"
        vals = [r.item_id, r.group, r.category, r.description, r.unit, r.src_low, r.src_base, r.src_high, r.src_currency,
                r.unit_conversion, int(r.source_year), isf]
        for j, v in enumerate(vals, 1):
            (X.inp if j in (6, 7, 8) else X.put)(ws, rr, j, v, X.NUM2 if j in (6, 7, 8, 10) else None)
            if j == 4:
                ws.cell(row=rr, column=j).alignment = X.WRAP
        X.put(ws, rr, 13, f'=IF(AND(I{rr}="USD",L{rr}<>"Y"),FX,1)', "0.0000", fill=X.FILL_CALC)
        X.put(ws, rr, 14, f'=IF(L{rr}="Y",1,(1+ESC)^MAX(0,BASEYR-K{rr}))', "0.0000", fill=X.FILL_CALC)
        std = lambda col: f"={col}{rr}*J{rr}*M{rr}*N{rr}"
        f = {lv: std(c) for lv, c in zip(LEVELS, "FGH")}
        if r.item_id in ("BESS-ENERGY", "BESS-POWER"):
            f = {"low": f"=G{rr}*J{rr}*M{rr}*N{rr}*SF_LOW*{L('BESS-RANGE', 'LOW')}",
                 "base": f"=G{rr}*J{rr}*M{rr}*N{rr}*SF_BASE*{L('BESS-RANGE', 'BASE')}",
                 "high": f"=G{rr}*J{rr}*M{rr}*N{rr}*SF_HIGH*{L('BESS-RANGE', 'HIGH')}"}
        if r.item_id == "OH-LINE-NEW":
            f["low"] = f"=MIN(F{rr}*J{rr}*M{rr}*N{rr},{L('OH-LINE-NEW-CMP', 'BASE')})"
        for j, lv in enumerate(LEVELS):
            X.put(ws, rr, 15 + j, f[lv], X.CAD2 if r.unit in ("kWh", "kW", "h", "MWh", "m") else (X.NUM3 if isf == "Y" else X.CAD), fill=X.FILL_CALC)
        for j, v in enumerate([r.includes_overheads, r.classification, r.confidence, r.source_name,
                               r.url if isinstance(r.url, str) else "", r.limitations if isinstance(r.limitations, str) else ""], 18):
            X.put(ws, rr, j, v, wrap=j >= 21)
    # derived rows
    rr = r0 + len(rows_)
    X.put(ws, rr, 1, "OH-REMAINDER-KM"); X.put(ws, rr, 2, "OH"); X.put(ws, rr, 3, "OH line (derived)")
    X.put(ws, rr, 4, "OH per-km remainder = OH-LINE-NEW - DENS x POLE-HONI(base), floor 30% of OH-LINE-NEW (DC-01)", wrap=True)
    X.put(ws, rr, 5, "km"); X.put(ws, rr, 12, "N")
    for j, (lv, col) in enumerate(zip(LEVELS, ("LOW", "BASE", "HIGH"))):
        X.put(ws, rr, 15 + j, f"=MAX(0.3*{L('OH-LINE-NEW', col)},{L('OH-LINE-NEW', col)}-DENS*{L('POLE-HONI', 'BASE')})", X.CAD, fill=X.FILL_CALC)
    X.put(ws, rr, 18, "N"); X.put(ws, rr, 19, "derived")
    rr += 1
    X.put(ws, rr, 1, "LAB-LOADED"); X.put(ws, rr, 2, "LAB"); X.put(ws, rr, 3, "Labour (derived)")
    X.put(ws, rr, 4, "Loaded crew-hour rate = LAB-LINE wage x LABMULT", wrap=True); X.put(ws, rr, 5, "h"); X.put(ws, rr, 12, "N")
    for j, col in enumerate(("LOW", "BASE", "HIGH")):
        X.put(ws, rr, 15 + j, f"={L('LAB-LINE', col)}*LABMULT", X.CAD2, fill=X.FILL_CALC)
    X.put(ws, rr, 18, "N"); X.put(ws, rr, 19, "derived")
    ws.freeze_panes = "B8"
    X.page(ws, title_txt="Unit cost library")

    # ------------------------------------------------------------ 11 Engineering & Indirects (named inputs used by CAPEX sheets)
    wsI = wb.create_sheet("11 Engineering & Indirects")
    est = econ["estimate"]
    X.title(wsI, "11 Engineering, Indirects and Contingency (inputs)")
    X.header(wsI, 5, ["Item", "Value", "Applies to", "Basis / note"], widths=[34, 12, 50, 70])
    items = [("Engineering & design", est["indirect_engineering_pct"], "IND_ENG"), ("Project / construction management", est["indirect_pm_cm_pct"], "IND_PM"),
             ("Owner's costs (utility staff, permits admin.)", est["indirect_owner_pct"], "IND_OWN")]
    for i, (k, v, nm) in enumerate(items, 6):
        X.put(wsI, i, 1, k); X.inp(wsI, i, 2, v, X.PCT); X.name(wb, nm, wsI, f"$B${i}")
        X.put(wsI, i, 3, "Direct-cost subtotal of BOM rows whose library rate EXCLUDES overheads (includes_overheads <> 'Y')", wrap=True)
        X.put(wsI, i, 4, "ILLUSTRATIVE ALLOWANCE - not a verified benchmark. " + est["indirect_basis"], wrap=True)
    for i, lv in enumerate(LEVELS, 9):
        X.put(wsI, i, 1, f"Contingency - {lv}"); X.inp(wsI, i, 2, est["contingency_pct"][lv], X.PCT); X.name(wb, f"CONT_{lv.upper()}", wsI, f"$B${i}")
        X.put(wsI, i, 3, "(Direct + indirect) of each allocation", wrap=True); X.put(wsI, i, 4, est["contingency_basis"], wrap=True)
    X.put(wsI, 13, 1, "Note", font=X.F_BOLD)
    X.put(wsI, 13, 2, "Percentages are not verified benchmarks; they are conceptual-stage allowances shown so they can be challenged and changed.", wrap=True)
    wsI.merge_cells("B13:D13")
    X.page(wsI, title_txt="Indirects")

    # ------------------------------------------------------------ 04 BOM
    ws = wb.create_sheet("04 BOM", 4)
    X.title(ws, "04 Bill of Materials / Quantities (traceable to material_takeoff.csv and the asset schedules)")
    hdr = ["bom_id", "allocation", "category", "description", "qty_low", "qty_base", "qty_high", "unit", "cost_item", "priced", "pricing_rule", "param",
           "unit_low", "unit_base", "unit_high", "ext_low", "ext_base", "ext_high", "incl_overheads", "qty_source", "asset_ids", "drawing", "dc_rule",
           "year_offset", "assumption / note"]
    X.header(ws, 5, hdr, widths=[11, 11, 18, 52, 10, 10, 10, 9, 22, 7, 10, 8, 12, 12, 12, 13, 13, 13, 8, 30, 28, 18, 8, 7, 50])
    r0 = 6
    last = r0 + len(pr) - 1
    ctx["bom_rows"] = (r0, last)
    lh = econ["labour_hours"]
    lab_key = {"B-LAB-01": "common_commissioning", "B-C-09": "altc_tie_in_and_commissioning", "B-C-10": "altc_temporary_switching", "B-B-06": "altb_commissioning"}
    rowmap = {}
    for i, r in enumerate(pr.itertuples()):
        rr = r0 + i
        rowmap[r.bom_id] = rr
    for i, r in enumerate(pr.itertuples()):
        rr = r0 + i
        rule = ("ug1ph" if r.cost_item == "UG-CABLE-DUCT*UG-1PH-FACTOR" else "tx3" if r.cost_item == "TX-3PH-PAD" else
                "bessadd" if r.cost_item == "BESS-FIRE-CIVIL" else "upsize" if r.cost_item == "OH-UPSIZE-PCT" else "lookup")
        q = (lh[lab_key[r.bom_id]] if r.bom_id in lab_key else [r.qty] * 3)
        vals = [r.bom_id, r.allocation, r.category, r.description]
        for j, v in enumerate(vals, 1):
            X.put(ws, rr, j, v, wrap=j == 4)
        for j, v in enumerate(q, 5):
            X.inp(ws, rr, j, float(v), X.NUM2)
        X.put(ws, rr, 8, r.unit); X.put(ws, rr, 9, r.cost_item); X.put(ws, rr, 10, "Y" if r.priced else "N"); X.put(ws, rr, 11, rule)
        X.put(ws, rr, 12, None if r.kva is None or (isinstance(r.kva, float) and r.kva != r.kva) else float(r.kva), X.NUM3)
        for j, col in enumerate(("LOW", "BASE", "HIGH")):
            if not r.priced or not r.cost_item:
                fml = "=0"
            elif rule == "ug1ph":
                fml = f"={L('UG-CABLE-DUCT', col)}*{L('UG-1PH-FACTOR', col)}"
            elif rule == "tx3":
                basef = f"({L('TX-3PH-PAD', 'LOW')}+({L('TX-3PH-PAD', 'HIGH')}-{L('TX-3PH-PAD', 'LOW')})*(MIN(MAX(L{rr},75),2500)-75)/2425)"
                fml = "=" + {"LOW": "0.85*", "BASE": "", "HIGH": "1.25*"}[col] + basef
            elif rule == "bessadd":
                ec = "PQR"[j]
                fml = (f"={L('BESS-FIRE-CIVIL', col)}*(SUMIFS(${ec}${r0}:${ec}${last},$B${r0}:$B${last},B{rr},$I${r0}:$I${last},\"BESS-ENERGY\")"
                       f"+SUMIFS(${ec}${r0}:${ec}${last},$B${r0}:$B${last},B{rr},$I${r0}:$I${last},\"BESS-POWER\"))")
            elif rule == "upsize":
                ec = "PQR"[j]
                fml = f"={L('OH-UPSIZE-PCT', col)}*({ec}{rowmap['B-OH-01']}+{ec}{rowmap['B-OH-02']})*L{rr}"
            else:
                fml = f'=IFERROR({L(r.cost_item, col)},0)'
            X.put(ws, rr, 13 + j, fml, X.CAD2, fill=X.FILL_CALC)
            X.put(ws, rr, 16 + j, f'=IF(J{rr}="Y",{"EFG"[j]}{rr}*{"MNO"[j]}{rr},0)', X.CAD, fill=X.FILL_CALC)
        X.put(ws, rr, 19, f'=IFERROR(INDEX(LIB_OVH,MATCH(I{rr},LIB_ID,0)),"N")', fill=X.FILL_CALC)
        for j, v in enumerate([r.qty_source, r.asset_ids, r.drawing, r.dc_rule, int(r.year_offset), r.assumption], 20):
            X.put(ws, rr, j, v, wrap=j in (20, 21, 25))
    tot = last + 2
    X.put(ws, tot, 4, "TOTAL priced direct cost (all allocations)", font=X.F_BOLD)
    for j, c in enumerate("PQR"):
        X.put(ws, tot, 16 + j, f"=SUM({c}{r0}:{c}{last})", X.CAD, font=X.F_BOLD)
    ws.freeze_panes = "E6"
    ws.auto_filter.ref = f"A5:Y{last}"
    # inclusion / exclusion matrix
    mr = tot + 3
    X.put(ws, mr - 1, 1, "INCLUSION / EXCLUSION MATRIX (Y = included in that strategy's CAPEX)", font=X.F_BOLD, border=False)
    strategies = ["REF / ALT-A", "ALT-A2", "ALT-B / staged BESS", "ALT-C"]
    allocs = ["COMMON", "FUTURE", "ALLOWANCE", "ALT-A2", "ALT-B", "ALT-C", "TEMPORARY", "OPTIONAL", "EXCLUDED"]
    inc = {"REF / ALT-A": {"COMMON", "FUTURE", "ALLOWANCE"}, "ALT-A2": {"COMMON", "FUTURE", "ALLOWANCE", "ALT-A2"},
           "ALT-B / staged BESS": {"COMMON", "FUTURE", "ALLOWANCE", "ALT-B", "ALT-C", "TEMPORARY"},
           "ALT-C": {"COMMON", "FUTURE", "ALLOWANCE", "ALT-C", "TEMPORARY"}}
    X.header(ws, mr, ["Allocation"] + strategies + ["Base direct cost", "Note"])
    notes = {"ALT-B / staged BESS": "", "FUTURE": "N4 phase 2 (year offset)", "ALLOWANCE": "civil - may be developer scope",
             "ALT-C": "in staged options F-14 is built at the END of the BESS period", "OPTIONAL": "not priced", "EXCLUDED": "not priced (see rows)"}
    for i, a in enumerate(allocs, mr + 1):
        X.put(ws, i, 1, a, font=X.F_BOLD)
        for j, s in enumerate(strategies, 2):
            X.put(ws, i, j, "Y" if a in inc[s] else "-", fill=X.FILL_OK if a in inc[s] else None)
        X.put(ws, i, 6, f'=SUMIFS($Q${r0}:$Q${last},$B${r0}:$B${last},A{i})', X.CAD)
        X.put(ws, i, 7, notes.get(a, ""))
    X.put(ws, mr + len(allocs) + 2, 1, "Double-counting rules: DC-01 OH structures + per-km remainder (takeoff items are MEMO rows); DC-02 riser pole overlap (small, conservative); "
          "DC-03 labour only for work outside installed rates; DC-04 BESS adders kept low; DC-05 indirects only on rates excluding overheads; DC-06 DER-owner assets excluded.", wrap=True)
    ws.merge_cells(start_row=mr + len(allocs) + 2, start_column=1, end_row=mr + len(allocs) + 2, end_column=12)
    ws.row_dimensions[mr + len(allocs) + 2].height = 45
    X.page(ws, title_txt="BOM")

    # ------------------------------------------------------------ 05 Labour / 06 Civil
    ws = wb.create_sheet("05 Labour", 5)
    X.title(ws, "05 Labour (priced separately ONLY where not inside installed unit rates - rule DC-03)")
    X.header(ws, 5, ["bom_id", "description", "crew-h low", "crew-h base", "crew-h high", "rate low", "rate base", "rate high", "cost low", "cost base", "cost high"],
             widths=[11, 52, 10, 10, 10, 11, 11, 11, 13, 13, 13])
    lab = [k for k in pr.bom_id if k in lab_key]
    for i, k in enumerate(lab, 6):
        br = rowmap[k]
        X.put(ws, i, 1, k); X.put(ws, i, 2, f"='04 BOM'!D{br}", wrap=True)
        for j, c in enumerate("EFG"):
            X.put(ws, i, 3 + j, f"='04 BOM'!{c}{br}", X.INT)
            X.put(ws, i, 6 + j, f"='04 BOM'!{'MNO'[j]}{br}", X.CAD2)
            X.put(ws, i, 9 + j, f"={'CDE'[j]}{i}*{'FGH'[j]}{i}", X.CAD, fill=X.FILL_CALC)
    i = 6 + len(lab)
    X.put(ws, i, 2, "Total separately priced labour", font=X.F_BOLD)
    for j, c in enumerate("IJK"):
        X.put(ws, i, 9 + j, f"=SUM({c}6:{c}{i - 1})", X.CAD, font=X.F_BOLD)
    X.put(ws, i + 2, 1, "Memo", font=X.F_BOLD)
    X.put(ws, i + 2, 2, "Line construction, cable pulling and equipment setting labour is INCLUDED in the installed unit rates (OH-LINE-NEW, POLE-HONI, NG equipment rates). "
          "Wage source: Job Bank NOC 72203 Ontario; loaded multiplier is illustrative (sheet 03).", wrap=True)
    ws.merge_cells(start_row=i + 2, start_column=2, end_row=i + 2, end_column=11)
    ws.row_dimensions[i + 2].height = 40
    X.page(ws, title_txt="Labour")
    ws = wb.create_sheet("06 Civil", 6)
    X.title(ws, "06 Civil (trench / duct allowance)")
    X.header(ws, 5, ["bom_id", "description", "route m", "rate low", "rate base", "rate high", "cost low", "cost base", "cost high"], widths=[11, 52, 10, 11, 11, 11, 13, 13, 13])
    br = rowmap["B-CIV-01"]
    X.put(ws, 6, 1, "B-CIV-01"); X.put(ws, 6, 2, f"='04 BOM'!D{br}", wrap=True); X.put(ws, 6, 3, f"='04 BOM'!F{br}", X.INT)
    for j in range(3):
        X.put(ws, 6, 4 + j, f"='04 BOM'!{'MNO'[j]}{br}", X.CAD2)
        X.put(ws, 6, 7 + j, f"='04 BOM'!{'PQR'[j]}{br}", X.CAD)
    X.put(ws, 8, 2, "ILLUSTRATIVE ALLOWANCE. In many Ontario subdivisions trench/duct work is developer-installed; if so remove this allocation (set qty to 0 on 04 BOM).", wrap=True)
    ws.row_dimensions[8].height = 40
    X.page(ws, title_txt="Civil")

    # ------------------------------------------------------------ CAPEX sheets 07-10
    def capex_block(ws, top, alloc, label):
        X.put(ws, top, 1, label, font=X.F_BOLD, border=False)
        X.header(ws, top + 1, ["Line", "Low", "Base", "High", "Formula / basis"], widths=[46, 15, 15, 15, 70])
        r1 = top + 2
        lines = [("Direct cost", lambda c: f'=SUMIFS(\'04 BOM\'!${c}${r0}:${c}${last},\'04 BOM\'!$B${r0}:$B${last},"{alloc}")', "SUMIFS of 04 BOM ext by allocation"),
                 ("Indirect base (rates excl. overheads)", lambda c: f'=SUMIFS(\'04 BOM\'!${c}${r0}:${c}${last},\'04 BOM\'!$B${r0}:$B${last},"{alloc}",\'04 BOM\'!$S${r0}:$S${last},"<>Y")', "DC-05"),
                 ("Indirects (eng. + PM/CM + owner)", None, "indirect base x (IND_ENG + IND_PM + IND_OWN), sheet 11"),
                 ("Contingency", None, "(direct + indirect) x CONT_level, sheet 11"),
                 ("TOTAL", None, "")]
        for k, (lab_, f, note) in enumerate(lines):
            rr = r1 + k
            X.put(ws, rr, 1, lab_, font=X.F_BOLD if lab_ == "TOTAL" else None)
            for j, (c, lv) in enumerate(zip("PQR", ("LOW", "BASE", "HIGH"))):
                col = CL(2 + j)
                if k == 0 or k == 1:
                    fml = f(c)
                elif k == 2:
                    fml = f"={col}{r1 + 1}*(IND_ENG+IND_PM+IND_OWN)"
                elif k == 3:
                    fml = f"=({col}{r1}+{col}{r1 + 2})*CONT_{lv}"
                else:
                    fml = f"={col}{r1}+{col}{r1 + 2}+{col}{r1 + 3}"
                X.put(ws, rr, 2 + j, fml, X.CAD, font=X.F_BOLD if k == 4 else None, fill=X.FILL_CALC)
            X.put(ws, rr, 5, note)
        return r1 + 4   # total row

    def cat_table(ws, top, allocs):
        cats = sorted(pr[pr.allocation.isin(allocs) & pr.priced].category.unique())
        X.put(ws, top, 1, "Direct cost by category (base)", font=X.F_BOLD, border=False)
        X.header(ws, top + 1, ["Category", "Low", "Base", "High"])
        for i, c in enumerate(cats, top + 2):
            X.put(ws, i, 1, c)
            for j, ec in enumerate("PQR"):
                parts = "+".join(f'SUMIFS(\'04 BOM\'!${ec}${r0}:${ec}${last},\'04 BOM\'!$B${r0}:$B${last},"{a}",\'04 BOM\'!$C${r0}:$C${last},A{i})' for a in allocs)
                X.put(ws, i, 2 + j, "=" + parts, X.CAD)
        return top + 2 + len(cats)

    totals = {}
    ws = wb.create_sheet("07 Common CAPEX", 7)
    X.title(ws, "07 Common CAPEX - development scope common to every alternative")
    t1 = capex_block(ws, 5, "COMMON", "COMMON (phase 1, year 0)")
    t2 = capex_block(ws, t1 + 2, "FUTURE", "FUTURE (N4 phase 2, year offset - see 04 BOM)")
    t3 = capex_block(ws, t2 + 2, "ALLOWANCE", "ALLOWANCE (civil trench/duct, may be developer scope)")
    X.put(ws, t3 + 2, 1, "COMMON TOTAL (common + future + allowance)", font=X.F_BOLD)
    for j in range(3):
        c = CL(2 + j)
        X.put(ws, t3 + 2, 2 + j, f"={c}{t1}+{c}{t2}+{c}{t3}", X.CAD, font=X.F_BOLD, fill=X.FILL_OK)
    totals["COMMON"] = ("07 Common CAPEX", t3 + 2)
    totals["COMMON_INITIAL"] = ("07 Common CAPEX", None, t1, t3)
    totals["COMMON_FUTURE"] = ("07 Common CAPEX", t2)
    cat_table(ws, t3 + 4, ["COMMON", "FUTURE", "ALLOWANCE"])
    X.page(ws, title_txt="Common CAPEX")
    ws = wb.create_sheet("08 ALT-A CAPEX", 8)
    X.title(ws, "08 ALT-A / ALT-A2 CAPEX - incremental to common")
    X.put(ws, 5, 1, "ALT-A (extend F-12 with 336.4 trunk) has NO incremental capital: its scope is the common development scope.", wrap=True)
    ws.merge_cells("A5:E5")
    t = capex_block(ws, 7, "ALT-A2", "ALT-A2 increment (477 kcmil trunk)")
    totals["ALT-A2"] = ("08 ALT-A CAPEX", t)
    X.put(ws, t + 2, 1, "Engineering note: both ALT-A and ALT-A2 FAIL the planning-limit gate (the constraint is the F-12 head, not the new trunk) - see WB2 03 Feasibility.", wrap=True)
    ws.merge_cells(start_row=t + 2, start_column=1, end_row=t + 2, end_column=5)
    X.page(ws, title_txt="ALT-A CAPEX")
    ws = wb.create_sheet("09 ALT-B CAPEX", 9)
    X.title(ws, "09 ALT-B CAPEX - BESS (original 1 MW / 4 MWh) and BESS design-space candidates")
    t = capex_block(ws, 5, "ALT-B", f"ALT-B as designed: {b['der']['BESS']['p_MW']:g} MW / {b['der']['BESS']['e_MWh']:g} MWh")
    totals["ALT-B"] = ("09 ALT-B CAPEX", t)
    # candidate table (formula-driven, same pricing rules)
    top = t + 3
    X.put(ws, top, 1, "BESS candidate sizes (sub-alternatives; the original ALT-B is NOT overwritten) - base level", font=X.F_BOLD, border=False)
    hdr = ["P (MW)", "E (MWh)", "Energy capital", "Power capital", "Site adders", "Transformer", "Recloser", "Commissioning", "UG cable", "Direct",
           "Indirect base", "Indirect", "Contingency", "TOTAL base", "Equipment (E+P) x (1+cont)"]
    X.header(ws, top + 1, hdr, widths=[10, 10, 14, 14, 13, 13, 13, 13, 12, 14, 13, 12, 13, 14, 16])
    ctx["cand_rows"] = {}
    for i, (p, e) in enumerate(econ["bess"]["candidates"]):
        rr = top + 2 + i
        ctx["cand_rows"][(p, e)] = rr
        X.inp(ws, rr, 1, p, X.NUM2); X.inp(ws, rr, 2, e, X.NUM2)
        X.put(ws, rr, 3, f"=B{rr}*1000*{L('BESS-ENERGY', 'BASE')}", X.CAD)
        X.put(ws, rr, 4, f"=A{rr}*1000*{L('BESS-POWER', 'BASE')}", X.CAD)
        X.put(ws, rr, 5, f"={L('BESS-FIRE-CIVIL', 'BASE')}*(C{rr}+D{rr})", X.CAD)
        X.put(ws, rr, 6, f"={L('TX-3PH-PAD', 'LOW')}+({L('TX-3PH-PAD', 'HIGH')}-{L('TX-3PH-PAD', 'LOW')})*(MIN(MAX(1500*A{rr},75),2500)-75)/2425", X.CAD)
        X.put(ws, rr, 7, f"={L('RECLOSER', 'BASE')}", X.CAD)
        X.put(ws, rr, 8, f"='04 BOM'!F{rowmap['B-B-06']}*{L('LAB-LOADED', 'BASE')}", X.CAD)
        X.put(ws, rr, 9, f"='04 BOM'!F{rowmap['B-B-07']}*{L('UG-CABLE-DUCT', 'BASE')}", X.CAD)
        X.put(ws, rr, 10, f"=SUM(C{rr}:I{rr})", X.CAD)
        X.put(ws, rr, 11, f"=E{rr}+F{rr}+G{rr}+H{rr}+I{rr}", X.CAD)
        X.put(ws, rr, 12, f"=K{rr}*(IND_ENG+IND_PM+IND_OWN)", X.CAD)
        X.put(ws, rr, 13, f"=(J{rr}+L{rr})*CONT_BASE", X.CAD)
        X.put(ws, rr, 14, f"=J{rr}+L{rr}+M{rr}", X.CAD, font=X.F_BOLD, fill=X.FILL_OK)
        X.put(ws, rr, 15, f"=(C{rr}+D{rr})*(1+CONT_BASE)", X.CAD)
    X.put(ws, top + 3 + len(econ["bess"]["candidates"]), 1,
          "BESS costs: NREL 2025 utility-scale reference (energy $/kWh + power $/kW, 2024 USD) x FX x escalation x small-system factor (illustrative). "
          "NREL energy/power costs include EPC per NREL boundary, hence 'includes_overheads = Y' (no extra indirects).", wrap=True)
    ws.merge_cells(start_row=top + 3 + len(econ["bess"]["candidates"]), start_column=1, end_row=top + 3 + len(econ["bess"]["candidates"]), end_column=15)
    ws.row_dimensions[top + 3 + len(econ["bess"]["candidates"])].height = 35
    X.page(ws, title_txt="ALT-B CAPEX")
    ws = wb.create_sheet("10 ALT-C CAPEX", 10)
    X.title(ws, "10 ALT-C CAPEX - new dedicated feeder F-14 (incremental to common)")
    tC = capex_block(ws, 5, "ALT-C", "ALT-C permanent works")
    tT = capex_block(ws, tC + 2, "TEMPORARY", "TEMPORARY works (cut-over switching)")
    X.put(ws, tT + 2, 1, "ALT-C INCREMENTAL TOTAL", font=X.F_BOLD)
    for j in range(3):
        c = CL(2 + j)
        X.put(ws, tT + 2, 2 + j, f"={c}{tC}+{c}{tT}", X.CAD, font=X.F_BOLD, fill=X.FILL_OK)
    totals["ALT-C"] = ("10 ALT-C CAPEX", tT + 2)
    cat_table(ws, tT + 4, ["ALT-C", "TEMPORARY"])
    X.put(ws, tT + 14, 1, "Dependencies: spare / expandable TS feeder position and TS capacity (FDR-POSITION is an ILLUSTRATIVE allowance); "
          "route, municipal consent and easements; no new TS assumed.", wrap=True)
    ws.merge_cells(start_row=tT + 14, start_column=1, end_row=tT + 14, end_column=5)
    ws.row_dimensions[tT + 14].height = 35
    X.page(ws, title_txt="ALT-C CAPEX")

    # ------------------------------------------------------------ 12 Summary
    ws = wb.create_sheet("12 Summary", 12)
    X.title(ws, "12 Summary - capital cost by alternative (CAD, base date, excl. HST) with Python reconciliation")
    X.header(ws, 5, ["Alternative", "Common - low", "Common - base", "Common - high", "Incremental - low", "Incremental - base", "Incremental - high",
                     "TOTAL - low", "TOTAL - base", "TOTAL - high", "Base $/home", "Base $/MW dev. peak", "Python TOTAL base", "Diff", "Check"],
             widths=[34, 14, 14, 14, 14, 14, 14, 15, 15, 15, 12, 14, 15, 10, 10])
    py = ctx["py_totals"]
    alts = [("ALT-A (extend F-12, 336.4)", None), ("ALT-A2 (477 trunk)", "ALT-A2"), ("ALT-B (BESS 1 MW / 4 MWh)", "ALT-B"), ("ALT-C (new feeder F-14)", "ALT-C")]
    cs, cr = totals["COMMON"]
    for i, (lab_, key) in enumerate(alts, 6):
        X.put(ws, i, 1, lab_, font=X.F_BOLD)
        for j in range(3):
            c = CL(2 + j)
            X.put(ws, i, 2 + j, f"='{cs}'!{c}{cr}", X.CAD)
            if key:
                s_, r_ = totals[key]
                X.put(ws, i, 5 + j, f"='{s_}'!{c}{r_}", X.CAD)
            else:
                X.put(ws, i, 5 + j, 0, X.CAD)
            X.put(ws, i, 8 + j, f"={CL(2 + j)}{i}+{CL(5 + j)}{i}", X.CAD, font=X.F_BOLD, fill=X.FILL_OK)
        X.put(ws, i, 11, f"=I{i}/HOMES", X.CAD)
        X.put(ws, i, 12, f"=I{i}/DEV_MW", X.CAD)
        X.put(ws, i, 13, py[key or "ALT-A"], X.CAD)
        X.put(ws, i, 14, f"=I{i}-M{i}", X.CAD)
        X.put(ws, i, 15, f'=IF(ABS(N{i})<=MAX(1,0.000001*M{i}),"OK","DIFF")')
    X.put(ws, 11, 1, "CHECK (all alternatives reconcile with Python)", font=X.F_BOLD)
    X.put(ws, 11, 2, '=IF(COUNTIF(O6:O9,"OK")=4,"RECONCILED","NOT RECONCILED")', font=X.F_BOLD)
    ws.conditional_formatting.add("B11", CellIsRule(operator="equal", formula=['"RECONCILED"'], fill=X.CF_OK))
    ws.conditional_formatting.add("B11", CellIsRule(operator="notEqual", formula=['"RECONCILED"'], fill=X.CF_BAD))
    ws.conditional_formatting.add("O6:O9", CellIsRule(operator="equal", formula=['"DIFF"'], fill=X.CF_BAD))
    X.put(ws, 13, 1, "Notes", font=X.F_BOLD)
    notes = ["Low / base / high columns are the sums of item low / base / high values (not statistically combined); see WB2 12 Risk-Adjusted for Monte Carlo percentiles.",
             "TOTAL = common + incremental. Incremental capital of a staged BESS strategy = BESS (sheet 09 candidates) + later F-14 (sheet 10).",
             "Capital cost alone is NOT the selection criterion: ALT-A / ALT-A2 are cheapest but FAIL the mandatory planning-limit gate.",
             "HST excluded; costs in real 2026 CAD; escalation applies only to converting older source values (sheet 03)."]
    for k, t_ in enumerate(notes, 14):
        X.put(ws, k, 1, t_, wrap=True)
        ws.merge_cells(start_row=k, start_column=1, end_row=k, end_column=12)
        ws.row_dimensions[k].height = 28
    ws.freeze_panes = "B6"
    X.page(ws, title_txt="Summary")

    # ------------------------------------------------------------ 13 Dashboard
    ws = wb.create_sheet("13 Dashboard", 13)
    X.title(ws, "13 Dashboard")
    X.header(ws, 5, ["Alternative", "Common (base)", "Incremental (base)", "Total low", "Total base", "Total high", "$ / home", "$ / MW"], widths=[30, 15, 15, 15, 15, 15, 12, 14])
    for i in range(4):
        rr = 6 + i
        X.put(ws, rr, 1, f"='12 Summary'!A{6 + i}")
        for j, c in enumerate(["C", "F", "H", "I", "J", "K", "L"]):
            X.put(ws, rr, 2 + j, f"='12 Summary'!{c}{6 + i}", X.CAD)
    ch = BarChart()
    ch.type, ch.grouping, ch.overlap = "col", "stacked", 100
    ch.title = "Capital cost by alternative (base, CAD) - common vs incremental"
    ch.y_axis.title = "CAD"
    ch.add_data(Reference(ws, min_col=2, max_col=3, min_row=5, max_row=9), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=6, max_row=9))
    ch.height, ch.width = 9, 18
    ws.add_chart(ch, "A12")
    ch2 = BarChart()
    ch2.title = "Total capital - low / base / high"
    ch2.add_data(Reference(ws, min_col=4, max_col=6, min_row=5, max_row=9), titles_from_data=True)
    ch2.set_categories(Reference(ws, min_col=1, min_row=6, max_row=9))
    ch2.height, ch2.width = 9, 18
    ws.add_chart(ch2, "J12")
    X.put(ws, 31, 1, "Capital cost is shown for transparency only; the decision uses feasibility gates first and lifecycle cost second (WB2).", wrap=True)
    ws.merge_cells("A31:H31")
    X.page(ws, title_txt="Dashboard")

    # ------------------------------------------------------------ 14 References
    ws = wb.create_sheet("14 References", 14)
    X.title(ws, "14 References (public sources used by the unit-cost library)")
    X.header(ws, 5, ["Ref", "Source", "URL", "Used for", "Accessed"], widths=[8, 70, 60, 40, 12])
    refs = ctx["references"]
    for i, (k, s, u, use) in enumerate(refs, 6):
        X.put(ws, i, 1, k); X.put(ws, i, 2, s, wrap=True); X.put(ws, i, 3, u, wrap=True); X.put(ws, i, 4, use, wrap=True)
        X.put(ws, i, 5, econ["meta"]["date"])
    X.page(ws, title_txt="References")
    wb.move_sheet("11 Engineering & Indirects", offset=0)
    order = ["00 Cover", "01 Design Basis", "02 Asset Schedules", "03 Unit Cost Library", "04 BOM", "05 Labour", "06 Civil", "07 Common CAPEX",
             "08 ALT-A CAPEX", "09 ALT-B CAPEX", "10 ALT-C CAPEX", "11 Engineering & Indirects", "12 Summary", "13 Dashboard", "14 References"]
    wb._sheets = [wb[s] for s in order]
    ctx["wb1_totals"] = totals
    return _finish(wb, path)


# =============================================================================== WB2
def wb2(ctx: dict, path: Path):
    wb = Workbook()
    econ, b, st, fc, req = ctx["econ"], ctx["basis"], ctx["st"], ctx["fc"], ctx["req"]
    fin, bes, fdr = econ["financial"], econ["bess"], econ["feeder"]
    T = fin["study_period_years"]
    NY = int(fc.year.max())
    ws = wb.active
    ws.title = "00 Executive Summary"

    # ---------------- 01 Assumptions
    wa = wb.create_sheet("01 Assumptions")
    X.title(wa, "01 Assumptions (INPUTS - yellow cells)", "Real terms, CAD 2026 price base; see estimate basis document.")
    X.header(wa, 5, ["Parameter", "Value", "Unit", "Name", "Source / note"], widths=[46, 14, 12, 14, 80])
    A = [("Real discount rate", fin["real_discount_rate"], "%/yr", "DISC_RATE", "Derived: OEB 2026 deemed WACC 6.40% nominal (40/56/4 structure) deflated by 2% inflation (BoC target midpoint) -> ~4.3% real. Sensitivity 3% / 7%."),
         ("Study period", T, "years", "STUDY_YRS", "Configurable 25 / 30"),
         ("Analysis start (year 0)", fin["analysis_start_year"], "year", "START_YEAR", "Phase-1 in service"),
         ("Inflation (nominal view only)", fin["inflation"], "%/yr", "INFL", "Bank of Canada 2% target midpoint (1-3% range)"),
         ("Loss energy price", econ["losses"]["energy_price_CAD_per_MWh"], "$/MWh", "PRICE", "OEB RPP average supply cost Nov-2025 to Oct-2026 $127.91/MWh"),
         ("Annual load factor (losses)", econ["losses"]["load_factor"], "-", "LF", "ASSUMPTION"),
         ("Loss load factor", "=0.3*LF+0.7*LF^2", "-", "LLF", econ["losses"]["loss_load_factor_formula"]),
         ("Common O&M", econ["common"]["om_pct_of_capex"], "% capex/yr", "OM_C", "ILLUSTRATIVE"),
         ("Common asset life", econ["common"]["service_life_years"], "years", "LIFE_C", "ILLUSTRATIVE (straight-line residual)"),
         ("Feeder O&M", fdr["om_pct_of_capex"], "% capex/yr", "OM_F", "ILLUSTRATIVE"),
         ("Feeder service life", fdr["service_life_years"], "years", "LIFE_F", "ILLUSTRATIVE (wood-pole lines ~60 yr cited by Hydro One for poles; 50 yr used)"),
         ("BESS fixed O&M (incl. augmentation)", bes["fom_pct_of_power_capex"], "% of $/kW capex/yr", "FOM", "NREL 2025 update: FOM = 4% of $/kW capacity cost, intended to cover augmentation"),
         ("BESS calendar life", bes["calendar_life_years"], "years", "LIFE_B", "NREL 2025 update: 15-year lifetime"),
         ("BESS replacement real cost change", bes["replacement_real_cost_change_per_year"], "%/yr", "REPCHG", "ILLUSTRATIVE (NREL mid case declines over time)"),
         ("BESS decommissioning", bes["decommissioning_pct"], "% of equipment", "DECOM", "ILLUSTRATIVE"),
         ("BESS residual redeploy factor", bes["residual_redeploy_factor"], "-", "REDEPLOY", "ILLUSTRATIVE - share of remaining book value recovered when the BESS is retired early"),
         ("BESS auxiliary load", bes["aux_load_kW_per_MWh"], "kW per MWh", "AUX", "ILLUSTRATIVE (HVAC/controls)"),
         ("BESS peak-shaving days per year", bes["peak_days_per_year"], "days", "PKDAYS", "ILLUSTRATIVE"),
         ("BESS PCS block (N-1 gate)", bes["pcs_block_MW"], "MW", "BLK", "design basis bess_study.reduced_power_MW = rated - one block"),
         ("BESS round-trip efficiency", b["der"]["BESS"]["eta_rt"], "-", "ETA", "design basis der.BESS.eta_rt"),
         ("BESS SOC min", b["der"]["BESS"]["soc_min"], "-", "SOCMIN", "design basis"),
         ("BESS SOC max", b["der"]["BESS"]["soc_max"], "-", "SOCMAX", "design basis"),
         ("F-12 planning limit", ctx["limit12"], "A", "LIM", "design basis: 50% of 659 A conductor ampacity (ASM-S05)"),
         ("Charge ceiling (% of limit)", b["bess_study"]["charge_ceiling_pct_of_limit"] / 100, "-", "CEILPCT", "design basis bess_study"),
         ("Head current reduction per MW BESS", ctx["k"], "A/MW", "KAMW", "from solved S2 vs S3 (p2_feeders.csv)"),
         ("Capex lead (years before need)", econ["timing"]["capex_lead_years_before_need"], "years", "LEAD", "ASSUMPTION"),
         ("Phase-2 (N4) capex year", econ["timing"]["future_phase2_year"], "year", "FUTYR", "ASSUMPTION"),
         ("Decision tie band (conditional vs unconditional)", econ["decision"]["tie_band"], "-", "TIE", "Decision rule step 3 (fixed before results); economics.json decision.tie_band")]
    for i, (k, v, u, nm, s) in enumerate(A, 6):
        X.put(wa, i, 1, k)
        c = X.inp(wa, i, 2, v, X.PCT if (isinstance(v, float) and v < 1 and u.startswith("%")) or nm in ("DISC_RATE", "INFL", "TIE") else X.NUM3)
        if isinstance(v, str):
            c.fill, c.font = X.FILL_CALC, X.F_B
        X.put(wa, i, 3, u); X.put(wa, i, 4, nm); X.put(wa, i, 5, s, wrap=True)
        X.name(wb, nm, wa, f"$B${i}")
    X.page(wa, title_txt="Assumptions")

    # ---------------- 02 CAPEX Inputs (synced from WB1)
    wc = wb.create_sheet("02 CAPEX Inputs")
    X.title(wc, "02 CAPEX Inputs - values SYNCED from WB1 (no external links)", "Update with: python scripts/sync_workbooks.py  (checks WB1 vs WB2 and rewrites these values)")
    X.header(wc, 5, ["Item", "Base (CAD)", "Name", "WB1 source"], widths=[46, 16, 14, 50])
    cap = ctx["capex_base"]
    C = [("Common capital, year 0 (common + allowance)", cap["common_initial"], "CAP_C0", "12 Summary / 07 Common CAPEX"),
         ("Common capital, phase 2 (N4)", cap["common_future"], "CAP_CF", "07 Common CAPEX (FUTURE)"),
         ("ALT-A2 increment", cap["ALT-A2"], "CAP_A2", "08 ALT-A CAPEX"),
         ("ALT-C incremental (F-14 + temporary)", cap["ALT-C"], "CAP_FDR", "10 ALT-C CAPEX")]
    for i, (k, v, nm, s) in enumerate(C, 6):
        X.put(wc, i, 1, k); X.inp(wc, i, 2, v, X.CAD); X.put(wc, i, 3, nm); X.put(wc, i, 4, s)
        X.name(wb, nm, wc, f"$B${i}")
    X.header(wc, 12, ["BESS candidate", "P (MW)", "E (MWh)", "Total capex", "Equipment x (1+cont)", "Power capital (direct)", "WB1 source"], widths=[46, 10, 10, 16, 18, 18, 30])
    ctx["cand_cap_rows"] = {}
    for i, ((p, e), cc) in enumerate(ctx["cand_capex"].items(), 13):
        X.put(wc, i, 1, f"BESS {p:g} MW / {e:g} MWh")
        X.inp(wc, i, 2, p, X.NUM2); X.inp(wc, i, 3, e, X.NUM2)
        X.inp(wc, i, 4, cc["total"], X.CAD); X.inp(wc, i, 5, cc["equipment"], X.CAD); X.inp(wc, i, 6, cc["power_capex"], X.CAD)
        X.put(wc, i, 7, "09 ALT-B CAPEX candidate table")
        ctx["cand_cap_rows"][(p, e)] = i
    X.page(wc, title_txt="CAPEX inputs")

    # ---------------- 04 Load Forecast (engineering values)
    wf = wb.create_sheet("04 Load Forecast")
    X.title(wf, "04 Load Forecast - feeder-head currents and losses from the solved power flow (values, outputs/tables/p3_load_forecast.csv)")
    cols = ["year", "calendar", "existing_scale", "dev_fraction", "F12 I (dev on F-12) A", "ALT-C F-12 I A", "ALT-C F-14 I A",
            "F12 losses kW (dev on F-12)", "ALT-C F-12 losses kW", "ALT-C F-14 losses kW", "Over limit (dev on F-12)", "ALT-C F-12 over limit"]
    X.header(wf, 5, cols, widths=[7, 9, 10, 10, 14, 13, 13, 14, 13, 13, 11, 11])
    f0 = 6
    for i, r in enumerate(fc.itertuples(), f0):
        vals = [r.year, None, r.existing_scale, r.dev_fraction, r.F12_F12_I_head_A, r.ALTC_F12_I_head_A, r.ALTC_F14_I_head_A,
                r.F12_F12_losses_kW, r.ALTC_F12_losses_kW, r.ALTC_F14_losses_kW]
        for j, v in enumerate(vals, 1):
            if j == 2:
                X.put(wf, i, 2, f"=START_YEAR+A{i}", "0")
            else:
                X.put(wf, i, j, float(v), X.NUM2 if j > 2 else "0")
        X.put(wf, i, 11, f"=IF(E{i}>LIM,1,0)", "0", fill=X.FILL_CALC)
        X.put(wf, i, 12, f"=IF(F{i}>LIM,1,0)", "0", fill=X.FILL_CALC)
    fl = f0 + len(fc) - 1
    rg = lambda c: f"'04 Load Forecast'!${c}${f0}:${c}${fl}"
    X.put(wf, fl + 2, 1, "Need year (first year F-12 > planning limit, development on F-12)", font=X.F_BOLD)
    X.put(wf, fl + 2, 5, f"=IF(COUNTIF(K{f0}:K{fl},1)=0,99,MINIFS(A{f0}:A{fl},K{f0}:K{fl},1))", "0", font=X.F_BOLD, fill=X.FILL_OK)
    X.name(wb, "NEED", wf, f"$E${fl + 2}")
    X.put(wf, fl + 3, 1, "ALT-C: year existing-only F-12 reaches its limit (background growth)", font=X.F_BOLD)
    X.put(wf, fl + 3, 5, f"=IF(COUNTIF(L{f0}:L{fl},1)=0,99,MINIFS(A{f0}:A{fl},L{f0}:L{fl},1))", "0", font=X.F_BOLD)
    wf.conditional_formatting.add(f"E{f0}:E{fl}", CellIsRule(operator="greaterThan", formula=["LIM"], fill=X.CF_BAD))
    wf.conditional_formatting.add(f"F{f0}:G{fl}", CellIsRule(operator="greaterThan", formula=["LIM"], fill=X.CF_BAD))
    lc = LineChart()
    lc.title = "Feeder-head current vs planning limit"
    lc.y_axis.title, lc.x_axis.title = "A", "Analysis year"
    lc.add_data(Reference(wf, min_col=5, max_col=7, min_row=5, max_row=fl), titles_from_data=True)
    lc.set_categories(Reference(wf, min_col=1, min_row=f0, max_row=fl))
    lc.height, lc.width = 9, 18
    wf.add_chart(lc, f"N{f0}")
    wf.freeze_panes = "B6"
    X.page(wf, title_txt="Load forecast")

    # ---------------- 08 Energy Losses
    wl = wb.create_sheet("08 Energy Losses")
    X.title(wl, "08 Energy Losses - annual MWh = peak loss kW x 8760 x LLF / 1000; cost = MWh x PRICE")
    X.header(wl, 5, ["year", "Dev on F-12: MWh", "Dev on F-12: cost", "ALT-C (F-12+F-14): MWh", "ALT-C: cost", "ALT-C saving"], widths=[7, 16, 15, 20, 15, 15])
    for i in range(len(fc)):
        rr, fr = f0 + i, f0 + i
        X.put(wl, rr, 1, f"='04 Load Forecast'!A{fr}", "0")
        X.put(wl, rr, 2, f"='04 Load Forecast'!H{fr}*8760*LLF/1000", X.NUM1)
        X.put(wl, rr, 3, f"=B{rr}*PRICE", X.CAD)
        X.put(wl, rr, 4, f"=('04 Load Forecast'!I{fr}+'04 Load Forecast'!J{fr})*8760*LLF/1000", X.NUM1)
        X.put(wl, rr, 5, f"=D{rr}*PRICE", X.CAD)
        X.put(wl, rr, 6, f"=C{rr}-E{rr}", X.CAD)
    X.page(wl, title_txt="Energy losses")

    # ---------------- 06 BESS Design Space (formula-driven gates)
    wbs = wb.create_sheet("06 BESS Design Space")
    X.title(wbs, "06 BESS Design Space - requirement per year and mandatory gates per candidate (formulas)",
            "Hourly design-day shape (normalised) from the quasi-static BESS power-flow study (p2_bess_hourly.csv, case B0), scaled to each year's planning peak.")
    X.put(wbs, 5, 1, "Hour", font=X.F_BOLD)
    X.put(wbs, 6, 1, "Shape (p.u. of peak)", font=X.F_BOLD)
    shape = ctx["shape"]
    for h in range(24):
        X.put(wbs, 5, 2 + h, h, "0", font=X.F_BOLD)
        X.inp(wbs, 6, 2 + h, float(shape[h]), "0.000")
    X.name(wb, "SHAPE", wbs, "$B$6:$Y$6")
    X.put(wbs, 7, 1, "Validation: analytic gate vs hourly power-flow sizing grid (yr 10)", font=X.F_BOLD)
    X.put(wbs, 7, 8, f"{int(ctx['validation'].agree.sum())} / {len(ctx['validation'])} grid points agree (computed by udp.econ.lifecycle)")
    hdr = ["year", "I_peak A", "P_req MW", "E_dis MWh", "E_name req MWh", "Charge needed MWh", "Headroom MWh", "Hours over"]
    cand = econ["bess"]["candidates"]
    for (p, e) in cand:
        hdr += [f"{p:g}/{e:g} pass"]
    X.header(wbs, 9, hdr, widths=[18] + [11] * (len(hdr) - 1))
    q0 = 10
    for i in range(len(fc)):
        rr = q0 + i
        fr = f0 + i
        X.put(wbs, rr, 1, f"='04 Load Forecast'!A{fr}", "0")
        X.put(wbs, rr, 2, f"='04 Load Forecast'!E{fr}", X.NUM1)
        X.put(wbs, rr, 3, f"=MAX(0,(B{rr}-LIM)/KAMW)", X.NUM3)
        X.put(wbs, rr, 4, f"=SUMPRODUCT((SHAPE*B{rr}>LIM)*(SHAPE*B{rr}-LIM))/KAMW", X.NUM3)
        X.put(wbs, rr, 5, f"=D{rr}/(SQRT(ETA)*(SOCMAX-SOCMIN))", X.NUM3)
        X.put(wbs, rr, 6, f"=D{rr}/ETA", X.NUM3)
        X.put(wbs, rr, 7, f"=SUMPRODUCT((CEILPCT*LIM>SHAPE*B{rr})*(CEILPCT*LIM-SHAPE*B{rr}))/KAMW", X.NUM2)
        X.put(wbs, rr, 8, f"=SUMPRODUCT(--(SHAPE*B{rr}>LIM))", "0")
        for k, (p, e) in enumerate(cand):
            pr_ = ctx["cand_cap_rows"][(p, e)]
            Pc, Ec = f"'02 CAPEX Inputs'!$B${pr_}", f"'02 CAPEX Inputs'!$C${pr_}"
            X.put(wbs, rr, 9 + k, f"=IF(AND(MAX(0,{Pc}-BLK)>=C{rr}-1E-9,{Ec}>=E{rr}-1E-9,G{rr}>=F{rr}-1E-9,{Pc}>=F{rr}/MAX(1,24-H{rr})-1E-9),1,0)", "0", fill=X.FILL_CALC)
    ql = q0 + len(fc) - 1
    for k in range(len(cand)):
        col = CL(9 + k)
        wbs.conditional_formatting.add(f"{col}{q0}:{col}{ql}", CellIsRule(operator="equal", formula=["0"], fill=X.CF_BAD))
        wbs.conditional_formatting.add(f"{col}{q0}:{col}{ql}", CellIsRule(operator="equal", formula=["1"], fill=X.CF_OK))
    # summary per candidate
    s0 = ql + 3
    X.header(wbs, s0, ["Candidate", "P MW", "E MWh", "Last year mandatory gates met", "Deferral years", "Feeder in service year", "Feasible at need year"])
    ctx["cand_sum_rows"] = {}
    for k, (p, e) in enumerate(cand):
        rr = s0 + 1 + k
        col = CL(9 + k)
        pr_ = ctx["cand_cap_rows"][(p, e)]
        X.put(wbs, rr, 1, f"BESS {p:g}/{e:g}")
        X.put(wbs, rr, 2, f"='02 CAPEX Inputs'!B{pr_}", X.NUM2)
        X.put(wbs, rr, 3, f"='02 CAPEX Inputs'!C{pr_}", X.NUM2)
        X.put(wbs, rr, 4, f"=IF(COUNTIFS({col}{q0}:{col}{ql},0,A{q0}:A{ql},\">=\"&NEED)=0,{NY},MINIFS(A{q0}:A{ql},{col}{q0}:{col}{ql},0,A{q0}:A{ql},\">=\"&NEED)-1)", "0", fill=X.FILL_CALC)
        X.put(wbs, rr, 5, f"=MAX(0,D{rr}-NEED+1)", "0", fill=X.FILL_CALC)
        X.put(wbs, rr, 6, f"=IF(D{rr}+1<=STUDY_YRS,D{rr}+1,\"beyond T\")", "0", fill=X.FILL_CALC)
        X.put(wbs, rr, 7, f'=IF(D{rr}>=NEED,"YES","NO")', fill=X.FILL_CALC)
        ctx["cand_sum_rows"][(p, e)] = rr
    X.put(wbs, s0 + len(cand) + 2, 1, "Gates: (1) P - one PCS block >= P_req; (2) nameplate E >= E required (augmentation maintains rated energy - NREL FOM basis); "
          "(3) recharge energy below the charge ceiling and recharge power available.  Complete BESS unavailability is NOT covered (conditional - see 03 Feasibility).", wrap=True)
    wbs.merge_cells(start_row=s0 + len(cand) + 2, start_column=1, end_row=s0 + len(cand) + 2, end_column=14)
    wbs.row_dimensions[s0 + len(cand) + 2].height = 35
    wbs.freeze_panes = "B10"
    X.page(wbs, title_txt="BESS design space")

    # ---------------- cash-flow sheets
    cf_specs = [("CF REF-ALT-A", "REF", None), ("CF ALT-A2", "ALT-A2", None), ("CF ALT-C", "ALT-C", None)]
    for (p, e) in cand:
        cf_specs.append((f"CF Staged {p:g}-{e:g}", f"STAGED BESS {p:g}/{e:g}", (p, e)))
    ctx["cf_sheets"] = {}
    for sname, key, pe in cf_specs:
        w = wb.create_sheet(sname)
        X.title(w, f"{sname} - {st[key]['label']} - annual real cash flows (formulas)")
        # parameter block rows 5..14
        X.header(w, 5, ["Parameter", "Value", "Note"], widths=[34, 16, 60])
        if pe:
            sr = ctx["cand_sum_rows"][pe]
            pr_ = ctx["cand_cap_rows"][pe]
            par = [("BESS present (1/0)", 1, ""), ("BESS capex year tB", "=NEED-LEAD", ""),
                   ("Feeder needed year fy", f"='06 BESS Design Space'!D{sr}+1", "last BESS year + 1"),
                   ("BESS retirement year ret", "=MIN(B8,STUDY_YRS+1)", ""), ("Feeder capex year tF", "=IF(B8<=STUDY_YRS,B8-LEAD,999)", ""),
                   ("BESS capex", f"='02 CAPEX Inputs'!D{pr_}", ""), ("BESS equipment x (1+cont)", f"='02 CAPEX Inputs'!E{pr_}", ""),
                   ("BESS power capital", f"='02 CAPEX Inputs'!F{pr_}", ""), ("E (MWh)", f"='02 CAPEX Inputs'!C{pr_}", ""),
                   ("Feeder capex", "=CAP_FDR", ""), ("ALT-A2 capex", 0, "")]
        elif key == "ALT-C":
            par = [("BESS present (1/0)", 0, ""), ("BESS capex year tB", 999, ""), ("Feeder needed year fy", "=NEED", ""),
                   ("BESS retirement year ret", 999, ""), ("Feeder capex year tF", "=NEED-LEAD", ""), ("BESS capex", 0, ""),
                   ("BESS equipment x (1+cont)", 0, ""), ("BESS power capital", 0, ""), ("E (MWh)", 0, ""), ("Feeder capex", "=CAP_FDR", ""), ("ALT-A2 capex", 0, "")]
        else:
            par = [("BESS present (1/0)", 0, ""), ("BESS capex year tB", 999, ""), ("Feeder needed year fy", 999, "never built (infeasible strategy)"),
                   ("BESS retirement year ret", 999, ""), ("Feeder capex year tF", 999, ""), ("BESS capex", 0, ""),
                   ("BESS equipment x (1+cont)", 0, ""), ("BESS power capital", 0, ""), ("E (MWh)", 0, ""), ("Feeder capex", 0, ""),
                   ("ALT-A2 capex", "=CAP_A2" if key == "ALT-A2" else 0, "")]
        for i, (k_, v, nt) in enumerate(par, 6):
            X.put(w, i, 1, k_); X.put(w, i, 2, v, X.CAD if isinstance(v, str) and "CAP" in v or "capex" in k_.lower() or "capital" in k_.lower() or "equipment" in k_.lower() else "0", fill=X.FILL_CALC)
            X.put(w, i, 3, nt)
        P_ = {k_: f"$B${6 + i}" for i, (k_, _, _) in enumerate(par)}
        bp, tB, fy, ret, tF = P_["BESS present (1/0)"], P_["BESS capex year tB"], P_["Feeder needed year fy"], P_["BESS retirement year ret"], P_["Feeder capex year tF"]
        capB, eq, pcap, Emwh, capF, capA2 = P_["BESS capex"], P_["BESS equipment x (1+cont)"], P_["BESS power capital"], P_["E (MWh)"], P_["Feeder capex"], P_["ALT-A2 capex"]
        hdr = ["year", "calendar", "DF", "capex common", "capex alt (A2)", "capex BESS", "capex feeder", "O&M common", "O&M alt",
               "replacement", "losses", "residual (credit)", "decommissioning", "TOTAL", "PV"]
        X.header(w, 19, hdr, widths=[34, 10, 9, 14, 13, 13, 14, 12, 12, 12, 12, 14, 13, 14, 14])
        c0 = 20
        cl = c0 + len(fc) - 1
        for i in range(len(fc)):
            rr, fr, lr, qr = c0 + i, f0 + i, f0 + i, q0 + i
            A_ = f"$A{rr}"
            X.put(w, rr, 1, f"='04 Load Forecast'!A{fr}", "0")
            X.put(w, rr, 2, f"=START_YEAR+A{rr}", "0")
            X.put(w, rr, 3, f"=IF(A{rr}<=STUDY_YRS,1/(1+DISC_RATE)^A{rr},0)", "0.0000")
            X.put(w, rr, 4, f"=IF(A{rr}=0,CAP_C0,0)+IF(A{rr}=FUTYR,CAP_CF,0)", X.CAD)
            X.put(w, rr, 5, f"=IF(A{rr}=0,{capA2},0)", X.CAD)
            X.put(w, rr, 6, f"=IF(A{rr}={tB},{capB},0)", X.CAD)
            X.put(w, rr, 7, f"=IF(A{rr}={tF},{capF},0)", X.CAD)
            X.put(w, rr, 8, f"=SUM(D${c0}:D{rr})*OM_C-D{rr}*OM_C" if i else "=0", X.CAD)
            X.put(w, rr, 9, f"=IF(AND({bp}=1,A{rr}>{tB},A{rr}<{ret}),{pcap}*FOM,0)+IF(A{rr}>{tF},{capF}*OM_F,0)+IF(A{rr}>0,{capA2}*OM_C,0)", X.CAD)
            X.put(w, rr, 10, f"=IF(AND({bp}=1,A{rr}={tB}+LIFE_B,A{rr}<{ret}-1,A{rr}<=STUDY_YRS),{eq}*(1+REPCHG)^A{rr},0)", X.CAD)
            X.put(w, rr, 11, f"=IF(A{rr}>{tF},'08 Energy Losses'!E{lr},'08 Energy Losses'!C{lr})"
                             f"+IF(AND({bp}=1,A{rr}>{tB},A{rr}<{ret}),(AUX*{Emwh}*8760/1000+'06 BESS Design Space'!D{qr}*(1/ETA-1)*PKDAYS)*PRICE,0)", X.CAD)
            X.put(w, rr, 12, f"=-IF(A{rr}=STUDY_YRS,CAP_C0*MAX(0,(LIFE_C-STUDY_YRS)/LIFE_C)+CAP_CF*MAX(0,(LIFE_C-(STUDY_YRS-FUTYR))/LIFE_C),0)"
                             f"-IF(AND(A{rr}=STUDY_YRS,{tF}<=STUDY_YRS),{capF}*MAX(0,(LIFE_F-(STUDY_YRS-{tF}))/LIFE_F),0)"
                             f"-IF(AND({bp}=1,{ret}<=STUDY_YRS,A{rr}={ret}),{eq}*MAX(0,1-MOD({ret}-{tB}-1,LIFE_B)/LIFE_B)*REDEPLOY,0)"
                             f"-IF(AND({bp}=1,{ret}>STUDY_YRS,A{rr}=STUDY_YRS),{eq}*MAX(0,1-MOD(STUDY_YRS-{tB},LIFE_B)/LIFE_B),0)", X.CAD)
            X.put(w, rr, 13, f"=IF(AND({bp}=1,{ret}<=STUDY_YRS,A{rr}={ret}),{eq}*DECOM,0)", X.CAD)
            X.put(w, rr, 14, f"=IF(A{rr}<=STUDY_YRS,SUM(D{rr}:M{rr}),0)", X.CAD, font=X.F_BOLD)
            X.put(w, rr, 15, f"=N{rr}*C{rr}", X.CAD)
        X.put(w, 17, 1, "PV of lifecycle cost (sum of PV column)", font=X.F_BOLD)
        X.put(w, 17, 2, f"=SUM(O{c0}:O{cl})", X.CAD, font=X.F_BOLD, fill=X.FILL_OK)
        X.put(w, 18, 1, "EAC = PV x DISC_RATE / (1-(1+DISC_RATE)^-STUDY_YRS)", font=X.F_BOLD)
        X.put(w, 18, 2, "=B17*DISC_RATE/(1-(1+DISC_RATE)^-STUDY_YRS)", X.CAD, font=X.F_BOLD)
        X.put(w, 17, 3, f"Python PV: {st[key]['PV']:,.0f}")
        ctx["cf_sheets"][key] = (sname, c0, cl)
        w.freeze_panes = "B20"
        X.page(w, title_txt=sname)

    # ---------------- 03 Feasibility
    wfz = wb.create_sheet("03 Feasibility")
    X.title(wfz, "03 Feasibility matrix - mandatory gates first, then conditions and dependencies (values from udp.econ.analysis)")
    feas = ctx["feas"]
    cols = ["strategy", "label", "status", "G1", "G2", "G3", "G4", "C1", "C2", "D1", "D2"]
    X.header(wfz, 5, cols + ["G1 note", "G4 note", "C1 note", "C2 note"], widths=[22, 44, 26, 8, 8, 8, 8, 8, 8, 12, 12, 50, 50, 50, 50])
    for i, r in enumerate(feas.itertuples(), 6):
        for j, c in enumerate(cols, 1):
            v = getattr(r, c)
            cell = X.put(wfz, i, j, v, wrap=j <= 3)
            if v in ("PASS",):
                cell.fill = X.FILL_OK
            if v in ("FAIL", "INFEASIBLE"):
                cell.fill = X.FILL_BAD
        for j, c in enumerate(["G1_note", "G4_note", "C1_note", "C2_note"], len(cols) + 1):
            X.put(wfz, i, j, getattr(r, c), wrap=True)
    gi = 6 + len(feas) + 2
    X.header(wfz, gi, ["Gate", "Definition", "Type"])
    from .analysis import GATES
    for i, (g, d, t) in enumerate(GATES, gi + 1):
        X.put(wfz, i, 1, g); X.put(wfz, i, 2, d, wrap=True); X.put(wfz, i, 3, t)
        wfz.merge_cells(start_row=i, start_column=2, end_row=i, end_column=11) if False else None
    X.page(wfz, title_txt="Feasibility")

    # ---------------- 07 O&M & Replacements
    wo = wb.create_sheet("07 O&M & Replacements")
    X.title(wo, "07 O&M, replacement and BESS degradation summary (PV, from the cash-flow sheets)")
    X.header(wo, 5, ["Strategy", "PV O&M common", "PV O&M alternative", "PV replacements", "PV decommissioning", "PV residual credit"], widths=[34, 16, 18, 16, 18, 18])
    for i, (key, (sname, c0, cl)) in enumerate(ctx["cf_sheets"].items(), 6):
        X.put(wo, i, 1, key)
        for j, col in enumerate(["H", "I", "J", "M", "L"]):
            X.put(wo, i, 2 + j, f"=SUMPRODUCT('{sname}'!{col}{c0}:{col}{cl},'{sname}'!C{c0}:C{cl})", X.CAD)
    r_ = 6 + len(ctx["cf_sheets"]) + 2
    X.put(wo, r_, 1, "BESS degradation / augmentation basis", font=X.F_BOLD)
    X.put(wo, r_ + 1, 1, "Base case: fixed O&M of 4%/yr of the power-related capital (NREL 2025 update) is assumed to fund augmentation so rated energy is maintained; "
          f"sensitivity 'no augmentation' fades usable energy by {bes['degradation_no_augmentation_pct_per_year']}%/yr (illustrative) - see 10 Sensitivity / break-even. "
          "Full replacement at the 15-year calendar life if the BESS is still in service.", wrap=True)
    wo.merge_cells(start_row=r_ + 1, start_column=1, end_row=r_ + 1, end_column=6)
    wo.row_dimensions[r_ + 1].height = 50
    X.page(wo, title_txt="O&M")

    # ---------------- 09 LCC Comparison
    wlc = wb.create_sheet("09 LCC Comparison")
    X.title(wlc, "09 Lifecycle cost comparison (PV, real CAD 2026) - formulas over the cash-flow sheets")
    comps = [("capex common", "D"), ("capex alt", "E"), ("capex BESS", "F"), ("capex feeder", "G"), ("O&M common", "H"), ("O&M alt", "I"),
             ("replacement", "J"), ("losses", "K"), ("residual", "L"), ("decommissioning", "M")]
    hdr = ["Strategy", "Status", "Unconditional (1/0)"] + [f"PV {c}" for c, _ in comps] + ["PV TOTAL", "EAC", "PV if not infeasible", "Incremental vs ALT-C", "Rank (feasible)", "Python PV", "Check"]
    X.header(wlc, 5, hdr, widths=[24, 26, 11] + [13] * len(comps) + [15, 13, 15, 15, 9, 15, 8])
    fz = feas.set_index("strategy")
    keys = list(ctx["cf_sheets"].keys())
    r1, rl = 6, 6 + len(keys) - 1
    altc_row = None
    for i, key in enumerate(keys, 6):
        sname, c0, cl = ctx["cf_sheets"][key]
        X.put(wlc, i, 1, key, font=X.F_BOLD)
        X.put(wlc, i, 2, fz.loc[key, "status"], wrap=True)
        X.put(wlc, i, 3, f'=IF(OR(B{i}="INFEASIBLE",B{i}="CONDITIONALLY FEASIBLE"),0,1)', "0")
        for j, (_, col) in enumerate(comps):
            X.put(wlc, i, 4 + j, f"=SUMPRODUCT('{sname}'!{col}{c0}:{col}{cl},'{sname}'!C{c0}:C{cl})", X.CAD)
        tc = 4 + len(comps)
        X.put(wlc, i, tc, f"=SUM({CL(4)}{i}:{CL(tc - 1)}{i})", X.CAD, font=X.F_BOLD, fill=X.FILL_OK)
        X.put(wlc, i, tc + 1, f"={CL(tc)}{i}*DISC_RATE/(1-(1+DISC_RATE)^-STUDY_YRS)", X.CAD)
        X.put(wlc, i, tc + 2, f'=IF(B{i}="INFEASIBLE","",{CL(tc)}{i})', X.CAD)
        if key == "ALT-C":
            altc_row = i
        X.put(wlc, i, tc + 5, st[key]["PV"], X.CAD)
        X.put(wlc, i, tc + 6, f'=IF(ABS({CL(tc)}{i}-{CL(tc + 5)}{i})<=MAX(1,0.000001*{CL(tc + 5)}{i}),"OK","DIFF")')
    tc = 4 + len(comps)
    for i in range(6, 6 + len(keys)):
        X.put(wlc, i, tc + 3, f"={CL(tc)}{i}-{CL(tc)}${altc_row}", X.CAD)
        X.put(wlc, i, tc + 4, f'=IF({CL(tc + 2)}{i}="","-",RANK({CL(tc + 2)}{i},${CL(tc + 2)}${r1}:${CL(tc + 2)}${rl},1))')
    pvc, pvf, unc = CL(tc), CL(tc + 2), "C"
    dr = rl + 2
    X.put(wlc, dr, 1, "Lowest PV among strategies passing mandatory gates", font=X.F_BOLD)
    X.put(wlc, dr, 4, f"=MIN({pvf}{r1}:{pvf}{rl})", X.CAD, font=X.F_BOLD)
    X.put(wlc, dr, 5, f"=INDEX(A{r1}:A{rl},MATCH(D{dr},{pvf}{r1}:{pvf}{rl},0))", font=X.F_BOLD)
    X.put(wlc, dr + 1, 1, "Lowest PV among UNCONDITIONALLY feasible strategies", font=X.F_BOLD)
    X.put(wlc, dr + 1, 4, f"=MINIFS({pvc}{r1}:{pvc}{rl},{unc}{r1}:{unc}{rl},1)", X.CAD, font=X.F_BOLD)
    X.put(wlc, dr + 1, 5, f"=INDEX(A{r1}:A{rl},MATCH(D{dr + 1},{pvc}{r1}:{pvc}{rl},0))", font=X.F_BOLD)
    X.put(wlc, dr + 2, 1, "PREFERRED (decision rule, tie band TIE)", font=X.F_BOLD)
    X.put(wlc, dr + 2, 4, f'=IF(AND(INDEX(B{r1}:B{rl},MATCH(E{dr},A{r1}:A{rl},0))="CONDITIONALLY FEASIBLE",(D{dr + 1}-D{dr})/D{dr}<=TIE),E{dr + 1},E{dr})',
          font=Font(bold=True, size=12, color="1F3864"), fill=X.FILL_OK)
    X.name(wb, "PREFERRED", wlc, f"$D${dr + 2}")
    X.put(wlc, dr + 3, 1, "CHECK vs Python", font=X.F_BOLD)
    X.put(wlc, dr + 3, 4, f'=IF(AND(COUNTIF({CL(tc + 6)}{r1}:{CL(tc + 6)}{rl},"OK")={len(keys)},D{dr + 2}="{ctx["decision"]["preferred"]}"),"RECONCILED","NOT RECONCILED")', font=X.F_BOLD)
    wlc.conditional_formatting.add(f"D{dr + 3}", CellIsRule(operator="equal", formula=['"RECONCILED"'], fill=X.CF_OK))
    wlc.conditional_formatting.add(f"D{dr + 3}", CellIsRule(operator="notEqual", formula=['"RECONCILED"'], fill=X.CF_BAD))
    ch = BarChart()
    ch.type = "bar"
    ch.title = "PV of lifecycle cost by strategy (CAD)"
    ch.add_data(Reference(wlc, min_col=tc, min_row=5, max_row=rl), titles_from_data=True)
    ch.set_categories(Reference(wlc, min_col=1, min_row=r1, max_row=rl))
    ch.height, ch.width = 10, 20
    wlc.add_chart(ch, f"A{dr + 6}")
    ctx["lcc_cells"] = {"pref": f"D{dr + 2}", "check": f"D{dr + 3}", "rows": (r1, rl), "pv_col": pvc}
    wlc.freeze_panes = "B6"
    X.page(wlc, title_txt="LCC comparison")

    # ---------------- 10 Sensitivity
    wsn = wb.create_sheet("10 Sensitivity")
    X.title(wsn, "10 Sensitivity analysis")
    X.put(wsn, 4, 1, "A. Discount-rate one-way table (FORMULAS: PV recomputed from each cash-flow TOTAL column)", font=X.F_BOLD, border=False)
    rates = [0.02, 0.03, 0.043, 0.05, 0.07, 0.10]
    X.header(wsn, 5, ["Strategy"] + [f"r = {x:.1%}" for x in rates], widths=[26] + [15] * len(rates))
    for i, key in enumerate(keys, 6):
        sname, c0, cl = ctx["cf_sheets"][key]
        X.put(wsn, i, 1, key)
        for j, x in enumerate(rates):
            X.put(wsn, i, 2 + j, f"=SUMPRODUCT('{sname}'!N{c0}:N{cl},1/(1+{x})^'{sname}'!A{c0}:A{cl})", X.CAD)
    t0 = 6 + len(keys) + 2
    tor = ctx["tornado"]
    X.put(wsn, t0, 1, "B. Tornado - Delta PV = PV(best feasible staged BESS) - PV(ALT-C); > 0 means ALT-C cheaper (VALUES computed by udp.econ.analysis - full model re-run per point)", font=X.F_BOLD, border=False)
    X.header(wsn, t0 + 1, ["Parameter", "Low input", "High input", "Delta at low", "Delta at high", "Base delta", "Swing"])
    for i, r in enumerate(tor.itertuples(), t0 + 2):
        for j, v in enumerate([r.parameter, r.low_input, r.high_input, r.metric_at_low, r.metric_at_high, r.base, r.swing], 1):
            X.put(wsn, i, j, v, X.CAD if j >= 4 else (X.NUM3 if isinstance(v, float) else None))
    te = t0 + 2 + len(tor) - 1
    ch = BarChart()
    ch.type = "bar"
    ch.title = "Tornado: Delta PV (staged BESS - ALT-C), CAD"
    ch.add_data(Reference(wsn, min_col=4, max_col=5, min_row=t0 + 1, max_row=te), titles_from_data=True)
    ch.set_categories(Reference(wsn, min_col=1, min_row=t0 + 2, max_row=te))
    ch.height, ch.width = 12, 20
    wsn.add_chart(ch, f"I{t0}")
    w0 = te + 3
    tw = ctx["two_way"]
    X.put(wsn, w0, 1, "C. Two-way table - Delta PV vs BESS cost factor (columns) and F-14 capital factor (rows) (VALUES)", font=X.F_BOLD, border=False)
    X.header(wsn, w0 + 1, ["feeder x \\ BESS x"] + [f"{c:.2f}" for c in tw.columns])
    for i, (idx, row) in enumerate(tw.iterrows(), w0 + 2):
        X.put(wsn, i, 1, float(idx), X.NUM2, font=X.F_BOLD)
        for j, v in enumerate(row.values, 2):
            X.put(wsn, i, j, float(v), X.CAD)
    wl_ = w0 + 2 + len(tw) - 1
    wsn.conditional_formatting.add(f"B{w0 + 2}:{CL(1 + len(tw.columns))}{wl_}", CellIsRule(operator="lessThan", formula=["0"], fill=X.CF_BAD))
    wsn.conditional_formatting.add(f"B{w0 + 2}:{CL(1 + len(tw.columns))}{wl_}", CellIsRule(operator="greaterThanOrEqual", formula=["0"], fill=X.CF_OK))
    X.put(wsn, wl_ + 1, 1, "Green: ALT-C has the lower PV; red: the best staged BESS strategy has the lower PV (feasibility gates still apply).", wrap=True)
    g0 = wl_ + 3
    gb = ctx["growth_be"]
    X.put(wsn, g0, 1, "D. Year (analysis year) F-14 must be in service vs existing-load growth - no BESS vs each BESS size (linearised; VALUES; STUDY_YRS+1 = beyond study period)", font=X.F_BOLD, border=False)
    piv = gb.pivot(index="growth", columns="strategy", values="feeder_needed_year")
    X.header(wsn, g0 + 1, ["growth /yr"] + list(piv.columns))
    for i, (gidx, row) in enumerate(piv.iterrows(), g0 + 2):
        X.put(wsn, i, 1, float(gidx), X.PCT)
        for j, v in enumerate(row.values, 2):
            X.put(wsn, i, j, None if v != v else int(v), "0")
    gl = g0 + 2 + len(piv) - 1
    lc = LineChart()
    lc.title = "F-14 needed year vs background growth"
    lc.add_data(Reference(wsn, min_col=2, max_col=1 + len(piv.columns), min_row=g0 + 1, max_row=gl), titles_from_data=True)
    lc.set_categories(Reference(wsn, min_col=1, min_row=g0 + 2, max_row=gl))
    lc.height, lc.width = 9, 18
    wsn.add_chart(lc, f"I{g0}")
    X.page(wsn, title_txt="Sensitivity")

    # ---------------- 11 Break-even
    wbe = wb.create_sheet("11 Break-even")
    X.title(wbe, "11 Break-even analysis (bisection on the full model; VALUES computed by udp.econ.analysis)")
    X.header(wbe, 5, ["Question", "Break-even value", "Interpretation"], widths=[60, 18, 80])
    for i, (q, v, interp) in enumerate(ctx["breakevens"], 6):
        X.put(wbe, i, 1, q, wrap=True)
        X.put(wbe, i, 2, v if v is not None else "no crossing in range", X.NUM3 if isinstance(v, float) else None)
        X.put(wbe, i, 3, interp, wrap=True)
    X.page(wbe, title_txt="Break-even")

    # ---------------- 12 Risk-Adjusted
    wr = wb.create_sheet("12 Risk-Adjusted")
    X.title(wr, "12 Risk-adjusted comparison - Monte Carlo on cost uncertainty (VALUES; seed reproducible)")
    mc = ctx["mc"]
    X.put(wr, 4, 1, f"Method: {mc['method']}. n = {mc['n']}, seed = {mc['seed']}. Engineering gates are NOT sampled.", wrap=True)
    wr.merge_cells("A4:F4"); wr.row_dimensions[4].height = 45
    X.header(wr, 6, ["Strategy", "P10 PV", "P50 PV", "P90 PV", "Deterministic PV", "P90 - P10"], widths=[26, 15, 15, 15, 16, 15])
    for i, (k_, pc) in enumerate(mc["percentiles"].items(), 7):
        X.put(wr, i, 1, k_)
        for j, p in enumerate((10, 50, 90), 2):
            X.put(wr, i, j, pc[p], X.CAD)
        X.put(wr, i, 5, st[k_]["PV"], X.CAD)
        X.put(wr, i, 6, f"=D{i}-B{i}", X.CAD)
    rr = 7 + len(mc["percentiles"]) + 1
    X.put(wr, rr, 1, "P(ALT-C PV < best feasible staged BESS PV)", font=X.F_BOLD)
    X.put(wr, rr, 2, mc["P_ALTC_lower_than_best_staged"], X.PCT, font=X.F_BOLD)
    X.header(wr, rr + 2, ["Cost group", "Triangular low", "mode", "high"])
    for i, (g, t_) in enumerate(mc["triangular_by_group"].items(), rr + 3):
        X.put(wr, i, 1, g)
        for j, v in enumerate(t_, 2):
            X.put(wr, i, j, v, X.NUM3)
    X.page(wr, title_txt="Risk-adjusted")

    # ---------------- 13 MCDA
    wm = wb.create_sheet("13 MCDA")
    X.title(wm, "13 Multi-criteria assessment - ONLY strategies that pass the mandatory gates; weights are inputs (formulas)")
    S, R_ = ctx["mcda_scores"], ctx["mcda_raw"]
    crit = list(S.columns)
    X.header(wm, 5, ["Strategy"] + [f"{c} (raw)" for c in crit], widths=[24] + [16] * len(crit))
    for i, k_ in enumerate(S.index, 6):
        X.put(wm, i, 1, k_)
        for j, c in enumerate(crit, 2):
            X.put(wm, i, j, float(R_.loc[k_, c]), X.CAD if "cost" in c or "capex" in c else X.NUM2)
    s0 = 6 + len(S) + 2
    X.header(wm, s0, ["Strategy"] + [f"{c} (0-10)" for c in crit])
    for i, k_ in enumerate(S.index, s0 + 1):
        X.put(wm, i, 1, k_)
        for j, c in enumerate(crit, 2):
            X.put(wm, i, j, float(S.loc[k_, c]), X.NUM2)
    sl = s0 + len(S)
    w0 = sl + 3
    profs = econ["mcda"]["profiles"]
    X.header(wm, w0, ["Weight profile (INPUTS)"] + crit + ["Sum"])
    for i, (pn, w_) in enumerate(profs.items(), w0 + 1):
        X.put(wm, i, 1, pn, font=X.F_BOLD)
        for j, c in enumerate(crit, 2):
            X.inp(wm, i, j, w_[c], X.PCT)
        X.put(wm, i, 2 + len(crit), f"=SUM(B{i}:{CL(1 + len(crit))}{i})", X.PCT)
    wl2 = w0 + len(profs)
    r0_ = wl2 + 3
    X.header(wm, r0_, ["Weighted score"] + list(profs.keys()))
    for i, k_ in enumerate(S.index, r0_ + 1):
        X.put(wm, i, 1, k_)
        srow = s0 + 1 + list(S.index).index(k_)
        for j, pn in enumerate(profs, 2):
            wrow = w0 + 1 + list(profs).index(pn)
            X.put(wm, i, j, f"=SUMPRODUCT($B${srow}:${CL(1 + len(crit))}${srow},$B${wrow}:${CL(1 + len(crit))}${wrow})", X.NUM2)
    rl_ = r0_ + len(S)
    X.put(wm, rl_ + 1, 1, "Top-ranked", font=X.F_BOLD)
    for j in range(len(profs)):
        c = CL(2 + j)
        X.put(wm, rl_ + 1, 2 + j, f"=INDEX($A${r0_ + 1}:$A${rl_},MATCH(MAX({c}{r0_ + 1}:{c}{rl_}),{c}{r0_ + 1}:{c}{rl_},0))", font=X.F_BOLD)
    X.put(wm, rl_ + 3, 1, "Scoring rubric", font=X.F_BOLD)
    from .analysis import RUBRIC
    for i, (k_, v) in enumerate(RUBRIC.items(), rl_ + 4):
        X.put(wm, i, 1, k_); X.put(wm, i, 2, v, wrap=True)
        wm.merge_cells(start_row=i, start_column=2, end_row=i, end_column=7)
    X.put(wm, rl_ + 9, 1, econ["mcda"]["note"], wrap=True)
    wm.merge_cells(start_row=rl_ + 9, start_column=1, end_row=rl_ + 9, end_column=7)
    X.page(wm, title_txt="MCDA")

    # ---------------- 14 Recommendation
    wrc = wb.create_sheet("14 Recommendation")
    X.title(wrc, "14 Recommendation")
    X.put(wrc, 5, 1, "Preferred strategy (formula, sheet 09):", font=X.F_BOLD)
    X.put(wrc, 5, 3, "=PREFERRED", font=Font(bold=True, size=13, color="1F3864"), fill=X.FILL_OK)
    for i, t_ in enumerate(ctx["recommendation_text"], 7):
        X.put(wrc, i, 1, t_, wrap=True)
        wrc.merge_cells(start_row=i, start_column=1, end_row=i, end_column=10)
        wrc.row_dimensions[i].height = 42
    wrc.column_dimensions["A"].width = 18
    X.page(wrc, title_txt="Recommendation")

    # ---------------- 15 References
    wref = wb.create_sheet("15 References")
    X.title(wref, "15 References")
    X.header(wref, 5, ["Ref", "Source", "URL", "Used for"], widths=[8, 70, 60, 40])
    for i, (k_, s_, u, use) in enumerate(ctx["references"], 6):
        X.put(wref, i, 1, k_); X.put(wref, i, 2, s_, wrap=True); X.put(wref, i, 3, u, wrap=True); X.put(wref, i, 4, use, wrap=True)
    X.page(wref, title_txt="References")

    # ---------------- 00 Executive Summary (formulas referencing the above)
    ws = wb["00 Executive Summary"]
    X.title(ws, "UDP Lifecycle Economic Analysis - Cedar Ridge 27.6 kV (HYPOTHETICAL)", "Real CAD 2026, PV at the real discount rate DISC_RATE over STUDY_YRS years (named inputs on 01 Assumptions).")
    X.header(ws, 5, ["Item", "Value", "Note"], widths=[52, 22, 80])
    r1, rl = ctx["lcc_cells"]["rows"]
    pvc = ctx["lcc_cells"]["pv_col"]
    items = [("Core question", "Can F-12 accommodate Cedar Ridge? If not, which feasible investment has the best long-term outcome?", ""),
             ("Need year (F-12 above planning limit with the development)", "=NEED", "analysis year; calendar = START_YEAR + value"),
             ("Calendar need year", "=START_YEAR+NEED", ""),
             ("F-12 can accommodate Cedar Ridge without reinforcement?", '=IF(NEED>STUDY_YRS,"YES","NO - from need year")', "ALT-A / ALT-A2 fail gate G1"),
             ("PREFERRED STRATEGY (decision rule)", "=PREFERRED", "gates -> lowest PV -> tie band for conditional feasibility"),
             ("PV lifecycle cost - ALT-C", f"=INDEX('09 LCC Comparison'!{pvc}{r1}:{pvc}{rl},MATCH(\"ALT-C\",'09 LCC Comparison'!A{r1}:A{rl},0))", "CAD"),
             ("Lowest PV among gate-passing strategies", f"='09 LCC Comparison'!D{rl + 2}", "CAD"),
             ("... strategy", f"='09 LCC Comparison'!E{rl + 2}", ""),
             ("Monte Carlo P(ALT-C cheaper than best staged BESS)", mc["P_ALTC_lower_than_best_staged"], "cost uncertainty only"),
             ("Real discount rate / study period", "=TEXT(DISC_RATE,\"0.0%\")&\" / \"&STUDY_YRS&\" yr\"", ""),
             ("Workbook check", f"='09 LCC Comparison'!{ctx['lcc_cells']['check']}", "Python vs Excel")]
    for i, (k_, v, nt) in enumerate(items, 6):
        X.put(ws, i, 1, k_, font=X.F_BOLD)
        X.put(ws, i, 2, v, X.CAD if "PV" in k_ else ("0%" if "P(" in k_ else ("0" if "year" in k_.lower() else None)), wrap=True)
        X.put(ws, i, 3, nt, wrap=True)
    ws.row_dimensions[6].height = 48
    order = ["00 Executive Summary", "01 Assumptions", "02 CAPEX Inputs", "03 Feasibility", "04 Load Forecast", "06 BESS Design Space"] + \
            [v[0] for v in ctx["cf_sheets"].values()] + ["07 O&M & Replacements", "08 Energy Losses", "09 LCC Comparison", "10 Sensitivity",
                                                         "11 Break-even", "12 Risk-Adjusted", "13 MCDA", "14 Recommendation", "15 References"]
    wb._sheets = [wb[s] for s in order]
    return _finish(wb, path)


# =============================================================================== WB3
def wb3(ctx: dict, path: Path):
    from . import planning as PL
    wb = Workbook()
    econ = ctx["econ"]
    ws = wb.active
    ws.title = "00 Cover"
    X.title(ws, "UDP Project Planning - Cedar Ridge 27.6 kV (HYPOTHETICAL)", "Conceptual plan for the preferred alternative; roles only (no named people).")
    info = [("Preferred alternative", ctx["decision"]["preferred"]), ("Project start (week 0)", "2027-01-04 (input on 02 Schedule)"),
            ("Required in-service", f"Before winter {ctx['need_calendar']} (need year from WB2)"),
            ("Status", "PRELIMINARY - illustrative durations and lead times; example log entries are ILLUSTRATIVE, not real records")]
    X.header(ws, 5, ["Item", "Value"], widths=[30, 100])
    for i, (k, v) in enumerate(info, 6):
        X.put(ws, i, 1, k, font=X.F_BOLD); X.put(ws, i, 2, v, wrap=True)
    sheets = ["01 WBS", "02 Schedule", "03 Gantt", "04 Milestones", "05 Procurement", "06 RACI", "07 Deliverables", "08 Risk Register",
              "09 Issues", "10 Actions", "11 RFI Log", "12 Design Review", "13 Scope Change", "14 Cost-Schedule Control", "15 Meeting Template"]
    for i, s in enumerate(sheets, 12):
        c = ws.cell(row=i, column=1, value=s)
        c.hyperlink = f"#'{s}'!A1"
        c.font = Font(color="0563C1", underline="single")
    X.page(ws, False, title_txt="Planning")
    acts = PL.cpm()
    # 01 WBS
    w = wb.create_sheet("01 WBS")
    X.title(w, "01 Work Breakdown Structure (initiation -> closeout)")
    X.header(w, 5, ["WBS", "Activity ID", "Name", "Discipline (role)", "Deliverable", "Type"], widths=[8, 10, 62, 14, 30, 10])
    for i, r in enumerate(acts.itertuples(), 6):
        for j, v in enumerate([r.wbs, r.id, r.name, r.discipline, r.deliverable, r.kind], 1):
            X.put(w, i, j, v, wrap=j == 3)
    X.page(w, title_txt="WBS")
    # 02 Schedule (CPM formulas)
    w = wb.create_sheet("02 Schedule")
    X.title(w, "02 Conceptual schedule - CPM forward/backward pass in FORMULAS (weeks); dates from the start date input")
    X.put(w, 4, 1, "Project start date", font=X.F_BOLD)
    import datetime as dt
    X.inp(w, 4, 2, dt.date(2027, 1, 4), "yyyy-mm-dd")
    X.name(wb, "START", w, "$B$4")
    hdr = ["ID", "Name", "Dur (wk)", "Pred 1", "Pred 2", "Pred 3", "ES", "EF", "LS", "LF", "Float", "Critical", "Start date", "Finish date", "Python ES", "Python float"]
    X.header(w, 6, hdr, widths=[8, 54, 8, 8, 8, 8, 7, 7, 7, 7, 7, 8, 12, 12, 9, 9])
    r0, rl = 7, 7 + len(acts) - 1
    ID, EF, LS = f"$A${r0}:$A${rl}", f"$H${r0}:$H${rl}", f"$I${r0}:$I${rl}"
    for i, r in enumerate(acts.itertuples(), r0):
        X.put(w, i, 1, r.id); X.put(w, i, 2, r.name, wrap=True); X.inp(w, i, 3, r.duration_wk, "0")
        preds = list(r.preds) + [""] * (3 - len(r.preds))
        for j, p in enumerate(preds[:3]):
            X.inp(w, i, 4 + j, p)
        es = "=MAX(0," + ",".join(f'IF({c}{i}="",0,INDEX({EF},MATCH({c}{i},{ID},0)))' for c in "DEF") + ")"
        X.put(w, i, 7, es, "0", fill=X.FILL_CALC)
        X.put(w, i, 8, f"=G{i}+C{i}", "0", fill=X.FILL_CALC)
        lf = ("=IF(COUNTIF($D${0}:$F${1},A{2})=0,MAX({3}),MIN(".format(r0, rl, i, EF) +
              ",".join(f"IF(COUNTIF(${c}${r0}:${c}${rl},A{i})=0,1E9,MINIFS({LS},${c}${r0}:${c}${rl},A{i}))" for c in "DEF") + "))")
        X.put(w, i, 10, lf, "0", fill=X.FILL_CALC)
        X.put(w, i, 9, f"=J{i}-C{i}", "0", fill=X.FILL_CALC)
        X.put(w, i, 11, f"=I{i}-G{i}", "0", fill=X.FILL_CALC)
        X.put(w, i, 12, f'=IF(K{i}=0,"YES","")', fill=X.FILL_CALC)
        X.put(w, i, 13, f"=START+7*G{i}", "yyyy-mm-dd")
        X.put(w, i, 14, f"=START+7*H{i}", "yyyy-mm-dd")
        X.put(w, i, 15, int(r.ES), "0")
        X.put(w, i, 16, int(r.float), "0")
    w.conditional_formatting.add(f"A{r0}:N{rl}", FormulaRule(formula=[f'$L{r0}="YES"'], fill=X.CF_BAD))
    X.put(w, rl + 2, 1, "Project duration (weeks)", font=X.F_BOLD)
    X.put(w, rl + 2, 3, f"=MAX(H{r0}:H{rl})", "0", font=X.F_BOLD)
    X.name(wb, "PROJ_WEEKS", w, f"$C${rl + 2}")
    X.put(w, rl + 3, 1, "Python CPM duration", font=X.F_BOLD)
    X.put(w, rl + 3, 3, int(acts.EF.max()), "0")
    X.put(w, rl + 4, 1, "Check", font=X.F_BOLD)
    X.put(w, rl + 4, 3, f'=IF(AND(C{rl + 2}=C{rl + 3},SUMPRODUCT(--(G{r0}:G{rl}<>O{r0}:O{rl}))=0,SUMPRODUCT(--(K{r0}:K{rl}<>P{r0}:P{rl}))=0),"RECONCILED","NOT RECONCILED")', font=X.F_BOLD)
    X.put(w, rl + 5, 1, "Latest F-14 in-service date to meet the need year (before 1 Dec of the year before the winter peak)", font=X.F_BOLD)
    X.put(w, rl + 5, 13, dt.date(ctx["need_calendar"] - 1, 12, 1), "yyyy-mm-dd")
    X.put(w, rl + 6, 1, "Latest project start (backward from in-service)", font=X.F_BOLD)
    X.put(w, rl + 6, 13, f"=M{rl + 5}-7*PROJ_WEEKS", "yyyy-mm-dd")
    X.put(w, rl + 7, 1, "Float vs latest start (weeks)", font=X.F_BOLD)
    X.put(w, rl + 7, 13, f"=(M{rl + 6}-START)/7", "0")
    w.freeze_panes = "C7"
    ctx["sched_rows"] = (r0, rl)
    X.page(w, title_txt="Schedule")
    # 03 Gantt
    # Phase 4 fix: (1) conditional-format fills now set bgColor (Excel ignores fgColor-only DXF fills,
    # which left the Phase 3 Gantt blank in Excel although LibreOffice drew it); (2) a same-sheet
    # helper table (ES, EF, critical, milestone) linked to 02 Schedule feeds simple same-sheet rules;
    # (3) planning horizon >= 4 years with an overflow warning instead of silent clipping.
    w = wb.create_sheet("03 Gantt")
    X.title(w, "03 Gantt - linked to 02 Schedule (helper columns C:F); 1 column = 2 weeks; blue = activity, red = critical, gold = milestone")
    STEP = 2
    horizon = max(208, int(math.ceil((int(acts.EF.max()) + 52) / 8.0) * 8))
    ncol = horizon // STEP
    G0 = 7   # first timeline column (G)
    X.header(w, 5, ["ID", "Name", "ES (wk)", "EF (wk)", "Critical", "Milestone"], widths=[7, 42, 7, 7, 7, 8])
    for k in range(ncol):
        c = w.cell(row=5, column=G0 + k, value=STEP * k)
        c.number_format = '0'
        c.font, c.fill, c.alignment = Font(size=7, bold=True, color="FFFFFF"), X.FILL_H, X.CENTER
        w.column_dimensions[CL(G0 + k)].width = 2.4
        if k % 4 == 0:
            d = w.cell(row=4, column=G0 + k, value=f"=START+7*{CL(G0 + k)}$5")
            d.number_format = "mmm-yy"
            d.font = Font(size=7, color="595959")
    w.row_dimensions[5].height = 30
    last_row = 5 + len(acts)
    for i in range(len(acts)):
        rr, sr = 6 + i, r0 + i
        X.put(w, rr, 1, f"='02 Schedule'!A{sr}")
        X.put(w, rr, 2, f"='02 Schedule'!B{sr}")
        X.put(w, rr, 3, f"='02 Schedule'!G{sr}", "0", fill=X.FILL_CALC)
        X.put(w, rr, 4, f"='02 Schedule'!H{sr}", "0", fill=X.FILL_CALC)
        X.put(w, rr, 5, f"=IF('02 Schedule'!L{sr}=\"YES\",1,0)", "0", fill=X.FILL_CALC)
        X.put(w, rr, 6, f"=IF('02 Schedule'!C{sr}=0,1,0)", "0", fill=X.FILL_CALC)
        for k in range(ncol):
            col = CL(G0 + k)
            f = (f"=IF($F{rr}=1,IF(AND({col}$5<=$C{rr},$C{rr}<{col}$5+{STEP}),3,0),"
                 f"IF(AND({col}$5+{STEP}>$C{rr},{col}$5<$D{rr}),IF($E{rr}=1,2,1),0))")
            c = w.cell(row=rr, column=G0 + k, value=f)
            c.number_format = ';;;'
    rng = f"{CL(G0)}6:{CL(G0 + ncol - 1)}{last_row}"
    w.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=["3"], fill=X.CF_MILE))
    w.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=["2"], fill=X.CF_CRIT))
    w.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=["1"], fill=X.CF_BAR))
    X.put(w, 3, 2, f'=IF(MAX(D6:D{last_row})>{horizon},"WARNING: schedule ("&MAX(D6:D{last_row})&" wk) exceeds the Gantt horizon ({horizon} wk) - see 02 Schedule",'
                   f'"Timeline OK: "&MAX(D6:D{last_row})&" of {horizon} weeks shown")', font=X.F_WARN, border=False)
    w.conditional_formatting.add("B3", FormulaRule(formula=['LEFT($B$3,7)="WARNING"'], fill=X.CF_BAD))
    ctx["gantt"] = {"horizon_weeks": horizon, "rows": (6, last_row), "first_col": G0, "ncol": ncol, "step": STEP}
    w.freeze_panes = "G6"
    X.page(w, title_txt="Gantt")
    # 04 Milestones
    w = wb.create_sheet("04 Milestones")
    X.title(w, "04 Milestones")
    X.header(w, 5, ["ID", "Milestone", "Week", "Date"], widths=[8, 60, 8, 14])
    ms = acts[acts.kind == "milestone"]
    for i, r in enumerate(ms.itertuples(), 6):
        sr = r0 + list(acts.id).index(r.id)
        X.put(w, i, 1, r.id); X.put(w, i, 2, r.name); X.put(w, i, 3, f"='02 Schedule'!G{sr}", "0"); X.put(w, i, 4, f"='02 Schedule'!M{sr}", "yyyy-mm-dd")
    X.page(w, title_txt="Milestones")
    # 05 Procurement
    w = wb.create_sheet("05 Procurement")
    X.title(w, "05 Procurement lead times (inputs) and order-by dates")
    X.header(w, 5, ["Item", "Lead time (wk)", "Basis / source", "URL", "Need-on-site week (from schedule)", "Order-by week"], widths=[40, 12, 70, 50, 16, 12])
    link = {"Pad-mounted distribution transformers (3-ph)": "A700", "Distribution transformers (new factory-built)": "A700", "Switchgear": "A700",
            "TS breaker + relays": "A720", "Poles, conductor, hardware": "A710", "BESS (ALT-B / staged options)": None}
    for i, (it, wk, src, url) in enumerate(PL.LEAD_TIMES, 6):
        X.put(w, i, 1, it); X.inp(w, i, 2, wk, "0"); X.put(w, i, 3, src, wrap=True); X.put(w, i, 4, url, wrap=True)
        a = link.get(it)
        if a:
            sr = r0 + list(acts.id).index(a)
            X.put(w, i, 5, f"='02 Schedule'!G{sr}", "0"); X.put(w, i, 6, f"=E{i}-B{i}", "0")
            w.conditional_formatting.add(f"F{i}", CellIsRule(operator="lessThan", formula=["0"], fill=X.CF_BAD))
        else:
            X.put(w, i, 5, "n/a (not in preferred scope)")
    X.page(w, title_txt="Procurement")
    # 06 RACI
    w = wb.create_sheet("06 RACI")
    X.title(w, "06 RACI (roles only; R = responsible, A = accountable, C = consulted, I = informed)")
    rc = PL.raci()
    X.header(w, 5, ["Activity", "Name"] + PL.SHORT, widths=[9, 52] + [6] * len(PL.SHORT))
    for i, r in enumerate(rc.itertuples(index=False), 6):
        for j, v in enumerate(r, 1):
            c = X.put(w, i, j, v, wrap=j == 2)
            if v == "A":
                c.font = X.F_BOLD
    lr = 6 + len(rc) + 1
    for k, (s_, full) in enumerate(zip(PL.SHORT, PL.ROLES), lr):
        X.put(w, k, 1, s_); X.put(w, k, 2, full)
    nA = 3 + len(PL.SHORT)
    X.put(w, 5, nA, "count A", font=X.F_H, fill=X.FILL_H)
    for i in range(6, 6 + len(rc)):
        X.put(w, i, nA, f'=COUNTIF(C{i}:{CL(nA - 1)}{i},"A")', "0", fill=X.FILL_CALC)
    X.put(w, lr + len(PL.ROLES) + 1, 1, "Check: exactly one 'A' per activity", font=X.F_BOLD)
    X.put(w, lr + len(PL.ROLES) + 1, 3, f'=IF(COUNTIF({CL(nA)}6:{CL(nA)}{5 + len(rc)},"<>1")=0,"OK","CHECK")')
    ctx["raci_check"] = f"C{lr + len(PL.ROLES) + 1}"
    X.page(w, title_txt="RACI")
    # 07 Deliverables
    w = wb.create_sheet("07 Deliverables")
    X.title(w, "07 Deliverables register")
    dl = PL.deliverables()
    X.header(w, 5, list(dl.columns), widths=[8, 56, 12, 50, 28])
    for i, r in enumerate(dl.itertuples(index=False), 6):
        for j, v in enumerate(r, 1):
            X.put(w, i, j, v, wrap=True)
    X.page(w, title_txt="Deliverables")
    # 08 Risk Register
    w = wb.create_sheet("08 Risk Register")
    X.title(w, "08 Risk register (qualitative 1-5 scales; rating = L x I by formula; no invented probabilities)")
    rk = PL.risk_register()
    cols = ["id", "description", "category", "likelihood_1_5", "impact_1_5", "rating", "mitigation", "owner_role", "residual_likelihood", "residual_impact", "residual_rating", "follow_up"]
    X.header(w, 5, cols, widths=[7, 50, 12, 9, 9, 8, 50, 9, 9, 9, 9, 30])
    for i, r in enumerate(rk.itertuples(), 6):
        for j, c in enumerate(cols, 1):
            if c == "rating":
                X.put(w, i, j, f"=D{i}*E{i}", "0", fill=X.FILL_CALC)
            elif c == "residual_rating":
                X.put(w, i, j, f"=I{i}*J{i}", "0", fill=X.FILL_CALC)
            elif c in ("likelihood_1_5", "impact_1_5", "residual_likelihood", "residual_impact"):
                X.inp(w, i, j, int(getattr(r, c)), "0")
            else:
                X.put(w, i, j, getattr(r, c), wrap=True)
    rl2 = 5 + len(rk)
    for col in ("F", "K"):
        w.conditional_formatting.add(f"{col}6:{col}{rl2}", CellIsRule(operator="greaterThanOrEqual", formula=["12"], fill=X.CF_BAD))
        w.conditional_formatting.add(f"{col}6:{col}{rl2}", CellIsRule(operator="lessThan", formula=["6"], fill=X.CF_OK))
    w.freeze_panes = "C6"
    X.page(w, title_txt="Risks")
    # 09-13 logs (templates with ILLUSTRATIVE example rows)
    logs = {
        "09 Issues": (["ID", "Date raised", "Issue", "Raised by (role)", "Owner (role)", "Priority", "Status", "Resolution"],
                      [["ISS-001", "(illustrative)", "ILLUSTRATIVE EXAMPLE: TS feeder-position availability not yet confirmed", "PLN", "LDC", "High", "Open", ""]]),
        "10 Actions": (["ID", "Action", "Owner (role)", "Due", "Status", "Source"],
                       [["ACT-001", "ILLUSTRATIVE EXAMPLE: request F-12 protection settings and TS one-line", "PLN", "(date)", "Open", "Kick-off (illustrative)"]]),
        "11 RFI Log": (["RFI", "Date", "Question", "Addressed to (role)", "Response", "Status"],
                       [["RFI-001", "(illustrative)", "ILLUSTRATIVE EXAMPLE: confirm host-utility planning limit basis for 27.6 kV feeders", "LDC", "", "Open"]]),
        "12 Design Review": (["Comment ID", "Drawing / document", "Reviewer (role)", "Comment", "Response", "Status"],
                             [["DRC-001", "UDP-E-004", "DES", "ILLUSTRATIVE EXAMPLE: confirm guy lead at T015 against road allowance", "", "Open"]]),
        "13 Scope Change": (["SC ID", "Description", "Requested by (role)", "Cost impact", "Schedule impact (wk)", "Decision", "Date"],
                            [["SC-001", "ILLUSTRATIVE EXAMPLE: SCADA-operable SW-SP (optional item B-O-01)", "LDC", "(TBD)", "(TBD)", "Pending", ""]]),
    }
    for sname, (cols, rows) in logs.items():
        w = wb.create_sheet(sname)
        X.title(w, f"{sname} (template - example rows are ILLUSTRATIVE, not real records)")
        X.header(w, 5, cols, widths=[10] + [30] * (len(cols) - 1))
        for i, r in enumerate(rows, 6):
            for j, v in enumerate(r, 1):
                X.put(w, i, j, v, wrap=True)
        for i in range(7, 26):
            for j in range(1, len(cols) + 1):
                X.put(w, i, j, None)
        X.page(w, title_txt=sname)
    # 14 Cost-Schedule control
    # Phase 4 fix: the control budget (BAC) is now derived from WB1 values through an explicit bridge.
    # Phase 3 used common_initial + ALT-C incremental without saying so, i.e. it excluded the N4 phase-2
    # (FUTURE) allocation that is inside the WB1 ALT-C total - a definition difference, not an error,
    # but it was unlabelled.
    w = wb.create_sheet("14 Cost-Schedule Control")
    X.title(w, "14 Cost and schedule control - control budget bridge, planned value and EVM (actuals are INPUTS, blank = no data)")
    cb = ctx["capex_base"]
    X.header(w, 4, ["Budget bridge (base, CAD 2026, excl. HST)", "Value", "Definition / source"], widths=[52, 16, 80])
    bridge = [("ALT-C total capital cost (WB1 12 Summary, TOTAL - base)", ctx["py_totals"]["ALT-C"], "Undiscounted capital: common (phase 1 + N4 phase 2 + civil allowance) + ALT-C incremental; incl. indirects and contingency"),
              ("less: N4 phase-2 development works (WB1 07, FUTURE allocation)", -cb["common_future"], "Separate later project (year 5) - not in this schedule's scope"),
              ("RESULT: PROJECT CONTROL BUDGET (BAC) for the scheduled scope", None, "Phase-1 development works + civil allowance + F-14 / ALT-C incremental; includes estimate contingency (no separate management reserve)"),
              ("check: phase-1 common + ALT-C incremental (WB1 values)", cb["common_initial"] + cb["ALT-C"], "must equal the BAC above")]
    for i, (k, v, d) in enumerate(bridge, 5):
        X.put(w, i, 1, k, font=X.F_BOLD if k.startswith("RESULT") else None)
        if v is None:
            X.put(w, i, 2, "=B5+B6", X.CAD, font=X.F_BOLD, fill=X.FILL_OK)
        else:
            X.inp(w, i, 2, float(v), X.CAD)
        X.put(w, i, 3, d, wrap=True)
    X.put(w, 9, 1, "Bridge check", font=X.F_BOLD)
    X.put(w, 9, 2, '=IF(ABS(B7-B8)<1,"BRIDGE OK","BRIDGE MISMATCH")', font=X.F_BOLD)
    X.name(wb, "BAC", w, "$B$7")
    ctx["bac_cells"] = {"bac": "B7", "check": "B9"}
    X.put(w, 10, 1, "Not interchangeable: undiscounted capital (WB1) / lifecycle PV (WB2) / control budget (this sheet) / contingency (inside BAC) / risk-adjusted P50-P90 (WB2 12) / actual cost (AC inputs below).", wrap=True)
    w.merge_cells("A10:C10")
    w.row_dimensions[10].height = 30
    phases = [("1-2 Initiation & studies", ["A100", "A110", "A200", "A210", "A300"], 0.03), ("3 Surveys & approvals", ["A400", "A410", "A420", "A430"], 0.05),
              ("4 Design", ["A500", "A510", "A520", "A530"], 0.08), ("5 Procurement", ["A600", "A610", "A620", "A630"], 0.40),
              ("6 Construction", ["A700", "A710", "A720"], 0.40), ("7-8 Commissioning & closeout", ["A800", "A810", "A900"], 0.04)]
    X.put(w, 12, 1, "Status week (input)", font=X.F_BOLD); X.inp(w, 12, 3, 52, "0")
    X.header(w, 13, ["WBS phase", "Share (input)", "Budget (BAC)", "Start wk", "Finish wk", "% planned at status wk", "PV", "% complete (input)", "EV", "AC (input)", "CPI", "SPI"])
    for col, wd in zip("ABCDEFGHIJKL", [30, 10, 15, 9, 9, 12, 14, 12, 14, 14, 9, 9]):
        w.column_dimensions[col].width = wd
    p0 = 14
    for i, (ph, ids, sh) in enumerate(phases, p0):
        rows_ = [r0 + list(acts.id).index(a) for a in ids]
        X.put(w, i, 1, ph); X.inp(w, i, 2, sh, X.PCT); X.put(w, i, 3, f"=B{i}*BAC", X.CAD)
        X.put(w, i, 4, "=MIN(" + ",".join(f"'02 Schedule'!G{r}" for r in rows_) + ")", "0")
        X.put(w, i, 5, "=MAX(" + ",".join(f"'02 Schedule'!H{r}" for r in rows_) + ")", "0")
        X.put(w, i, 6, f"=MAX(0,MIN(1,($C$12-D{i})/MAX(1,E{i}-D{i})))", X.PCT)
        X.put(w, i, 7, f"=C{i}*F{i}", X.CAD)
        X.inp(w, i, 8, None, X.PCT)
        X.put(w, i, 9, f'=IF(H{i}="","no data",C{i}*H{i})', X.CAD)
        X.inp(w, i, 10, None, X.CAD)
        X.put(w, i, 11, f'=IF(OR(H{i}="",J{i}=""),"no data",IF(J{i}=0,"n/a",I{i}/J{i}))', X.NUM2)
        X.put(w, i, 12, f'=IF(H{i}="","no data",IF(G{i}=0,"n/a",I{i}/G{i}))', X.NUM2)
    pl = p0 + len(phases) - 1
    X.put(w, pl + 1, 1, "TOTAL", font=X.F_BOLD)
    X.put(w, pl + 1, 2, f"=SUM(B{p0}:B{pl})", X.PCT, font=X.F_BOLD)
    for c in "CG":
        X.put(w, pl + 1, " ABCDEFGHIJ".index(c), f"=SUM({c}{p0}:{c}{pl})", X.CAD, font=X.F_BOLD)
    X.put(w, pl + 1, 9, f'=IF(COUNTBLANK(H{p0}:H{pl})={len(phases)},"no data",SUM(I{p0}:I{pl}))', X.CAD, font=X.F_BOLD)
    X.put(w, pl + 1, 10, f'=IF(COUNTBLANK(J{p0}:J{pl})={len(phases)},"no data",SUM(J{p0}:J{pl}))', X.CAD, font=X.F_BOLD)
    X.put(w, pl + 3, 1, "Shares are ILLUSTRATIVE allocations of the BAC to WBS phases. Blank % complete / AC = no progress data (shown as 'no data', not as zero performance). No actual costs or progress exist for this hypothetical project.", wrap=True)
    w.merge_cells(f"A{pl + 3}:L{pl + 3}")
    w.row_dimensions[pl + 3].height = 30
    X.page(w, title_txt="Control")
    # 15 Meeting template
    w = wb.create_sheet("15 Meeting Template")
    X.title(w, "15 Meeting agenda and minutes template (ILLUSTRATIVE - not a record of any real meeting)")
    rows = ["Meeting: (e.g. design review / coordination)", "Date / location: (to be completed)", "Attendees (ROLES only): PM, PLN, DES, PC, LDC, DEV",
            "Agenda: 1. Safety moment  2. Actions review  3. Design status (drawings E-001..E-014)  4. Schedule & procurement  5. Risks & issues  6. RFIs  7. AOB",
            "Minutes: (record decisions; label any example content as ILLUSTRATIVE)", "Actions: transfer to 10 Actions with owner role and due date"]
    for i, t_ in enumerate(rows, 5):
        X.put(w, i, 1, t_, wrap=True)
    w.column_dimensions["A"].width = 120
    X.page(w, title_txt="Meeting template")
    return _finish(wb, path)
