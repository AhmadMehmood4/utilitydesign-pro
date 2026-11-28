"""Layered workbook validation (Phase 4).

Layer 1 - STRUCTURAL (always runs, pure Python, reads the OOXML parts directly):
    ZIP integrity, well-formed XML, defined-name validity against Excel's rules, formula
    references (sheets, defined names, function names / _xlfn prefixes), conditional-formatting
    differential fills, chart source ranges, external links, required formula cells.
Layer 2 - CALCULATION (LibreOffice headless, udp.econ.xlcheck): recalculates and compares with
    Python.  PASS here does NOT prove Microsoft Excel compatibility.
Layer 3 - NATIVE EXCEL (Windows only, scripts/validate_excel_native.ps1 via COM): opens copies in
    desktop Excel, recalculates, checks names/formulas survived, compares with Python.  Until that
    report exists the Excel-compatibility status is UNVERIFIED.

Statuses: PASS / FAIL / SKIPPED / UNVERIFIED.  A SKIPPED layer is never counted as a pass.

The Phase 3 lifecycle workbook defined a name "R" (and used it in every cash-flow formula).
Excel reserves R and C (R1C1 notation), so Excel discarded the name and every formula using it
("Removed Records: Named range ... Formula ...").  LibreOffice accepts the name, which is why the
Phase 3 recalculation check passed.  Layer 1 rule N2 now rejects such names.
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}

# functions Excel accepts without a prefix (subset sufficient for these workbooks + common ones)
FUNCS = set("""ABS AND AVERAGE CHOOSE COLUMN COLUMNS COUNT COUNTA COUNTBLANK COUNTIF COUNTIFS DATE EXP IF IFERROR INDEX
INT ISBLANK ISERROR ISNUMBER LEFT LEN LN LOG MATCH MAX MEDIAN MID MIN MOD N NOT NPV OFFSET OR PMT POWER
RANK RIGHT ROUND ROUNDDOWN ROUNDUP ROW ROWS SQRT SUM SUMIF SUMIFS SUMPRODUCT TEXT TODAY TRUE FALSE VALUE
VLOOKUP HLOOKUP WEEKDAY YEAR MONTH DAY""".split())
XLFN_REQUIRED = {"MINIFS", "MAXIFS", "IFS", "SWITCH", "XLOOKUP", "XMATCH", "CONCAT", "TEXTJOIN", "FILTER", "SORT", "UNIQUE", "SEQUENCE", "LET"}
MAX_ROW, MAX_COL = 1048576, 16384


def col_num(s):
    n = 0
    for ch in s.upper():
        n = n * 26 + ord(ch) - 64
    return n


def name_problem(nm: str) -> str | None:
    """Excel defined-name rules (Microsoft 'Names in formulas' syntax rules)."""
    if not nm or len(nm) > 255:
        return "N1 empty or longer than 255 characters"
    if nm.upper() in ("R", "C"):
        return "N2 'R' and 'C' are reserved by Excel (R1C1 notation)"
    if not re.match(r"^[A-Za-z_\\][A-Za-z0-9_.\\?]*$", nm):
        return "N3 must start with a letter, _ or \\ and contain only letters, digits, _ . \\ ?"
    m = re.match(r"^([A-Za-z]{1,3})(\d+)$", nm)
    if m and col_num(m.group(1)) <= MAX_COL and 1 <= int(m.group(2)) <= MAX_ROW:
        return "N4 looks like an A1 cell reference"
    if re.match(r"^[Rr](\d*)[Cc](\d*)$", nm) or re.match(r"^[RrCc]\d+$", nm):
        return "N5 looks like an R1C1 reference"
    return None


def _strip_strings(f: str) -> str:
    return re.sub(r'"[^"]*"', '""', f)


def formula_problems(f: str, sheets: set, names: set) -> list:
    out = []
    g = _strip_strings(f)
    # sheet references
    for q, u in re.findall(r"'((?:[^']|'')+)'!|(?<![A-Za-z0-9_.'])([A-Za-z_][A-Za-z0-9_.]*)!", g):
        s = (q or u).replace("''", "'")
        if s not in sheets:
            out.append(f"F1 reference to missing sheet '{s}'")
    g2 = re.sub(r"'(?:[^']|'')+'!", "", g)
    g2 = re.sub(r"[A-Za-z_][A-Za-z0-9_.]*!", "", g2)
    # functions
    for fn in re.findall(r"([A-Za-z_][A-Za-z0-9_.]*)\(", g2):
        base = fn.upper()
        if base.startswith("_XLFN."):
            continue
        if base in XLFN_REQUIRED:
            out.append(f"F2 {fn} must be stored as _xlfn.{fn}")
        elif base not in FUNCS:
            out.append(f"F3 unknown function {fn}")
    # identifiers: cell refs, booleans or defined names
    for m in re.finditer(r"(?<![A-Za-z0-9_.$])(\$?[A-Za-z_][A-Za-z0-9_.]*(?:\$\d+)?)(?![A-Za-z0-9_.(])", g2):
        t = m.group(1).replace("$", "")
        if re.match(r"^[A-Za-z]{1,3}\d+$", t) and col_num(re.match(r"^[A-Za-z]+", t).group(0)) <= MAX_COL:
            continue                                   # A1 reference
        if t.upper() in ("TRUE", "FALSE") or t.startswith("_xlfn"):
            continue
        nxt = g2[m.end():m.end() + 1]
        prv = g2[m.start() - 1:m.start()] if m.start() else ""
        if re.match(r"^[A-Za-z]{1,3}$", t) and (nxt == ":" or prv == ":"):
            continue                                   # whole-column range A:A
        if re.match(r"^\d", t):
            continue
        if t not in names:
            out.append(f"F4 undefined name '{t}'")
        elif name_problem(t):
            out.append(f"F5 formula uses invalid name '{t}'")
    return out


def structural(path: Path, required_formula_cells: list | None = None) -> dict:
    issues, warn = [], []
    res = {"file": path.name, "layer": "1-structural"}
    try:
        z = zipfile.ZipFile(path)
        bad = z.testzip()
        if bad:
            issues.append(f"Z1 corrupt ZIP member {bad}")
    except zipfile.BadZipFile as e:
        return {**res, "status": "FAIL", "issues": [f"Z0 not a ZIP: {e}"]}
    parts = {}
    for n in z.namelist():
        if n.endswith(".xml") or n.endswith(".rels"):
            try:
                parts[n] = ET.fromstring(z.read(n))
            except ET.ParseError as e:
                issues.append(f"X1 malformed XML {n}: {e}")
    if any(n.startswith("xl/externalLinks") for n in z.namelist()):
        issues.append("E1 external links present")
    if any("vbaProject" in n for n in z.namelist()):
        issues.append("E2 macros present")
    wbx = parts["xl/workbook.xml"]
    rels = {r.get("Id"): r.get("Target") for r in parts["xl/_rels/workbook.xml.rels"]}
    sheets = {}
    for s in wbx.find("m:sheets", NS):
        tgt = rels[s.get(f"{{{NS['r']}}}id")]
        tgt = tgt.lstrip("/")
        sheets[s.get("name")] = tgt if tgt.startswith("xl/") else "xl/" + tgt
    names = {}
    dn = wbx.find("m:definedNames", NS)
    for d in (dn if dn is not None else []):
        nm = d.get("name")
        if nm.startswith("_xlnm."):
            continue
        names[nm] = d.text or ""
        p = name_problem(nm)
        if p:
            issues.append(f"{p}: name '{nm}'")
        for q, u in re.findall(r"'((?:[^']|'')+)'!|^([A-Za-z_][A-Za-z0-9_.]*)!", d.text or ""):
            if (q or u).replace("''", "'") not in sheets:
                issues.append(f"N6 name '{nm}' refers to missing sheet")
    # dxf fills (conditional formatting)
    st = parts.get("xl/styles.xml")
    dxf_bad = []
    if st is not None:
        dx = st.find("m:dxfs", NS)
        for i, d in enumerate(dx if dx is not None else []):
            pf = d.find("m:fill/m:patternFill", NS)
            if pf is not None and pf.get("patternType", "solid") == "solid" and pf.find("m:bgColor", NS) is None:
                dxf_bad.append(i)
    nform, per_sheet, cf_rules = 0, {}, 0
    for sname, part in sheets.items():
        x = parts.get(part)
        if x is None:
            issues.append(f"X2 missing part for sheet {sname}")
            continue
        cnt = 0
        for c in x.iter(f"{{{NS['m']}}}c"):
            f = c.find("m:f", NS)
            if f is not None and f.text:
                cnt += 1
                for p in formula_problems(f.text, set(sheets), set(names)):
                    issues.append(f"{p} at '{sname}'!{c.get('r')}")
        for cf in x.findall("m:conditionalFormatting", NS):
            for rule in cf.findall("m:cfRule", NS):
                cf_rules += 1
                did = rule.get("dxfId")
                if did is not None and int(did) in dxf_bad:
                    issues.append(f"C1 conditional format on '{sname}'!{cf.get('sqref')} uses a solid fill without bgColor (invisible in Excel)")
                for fr in rule.findall("m:formula", NS):
                    for p in formula_problems(fr.text or "", set(sheets), set(names)):
                        issues.append(f"{p} in conditional format '{sname}'!{cf.get('sqref')}")
        per_sheet[sname] = cnt
        nform += cnt
    # charts
    nchart = 0
    for n, x in parts.items():
        if n.startswith("xl/charts/chart"):
            nchart += 1
            for f in x.iter(f"{{{NS['c']}}}f"):
                m = re.match(r"^'?((?:[^']|'')+?)'?!", f.text or "")
                if m and m.group(1).replace("''", "'") not in sheets:
                    issues.append(f"G1 chart {n} references missing sheet '{m.group(1)}'")
    # required formula cells (key results must stay formulas)
    if required_formula_cells:
        from openpyxl import load_workbook
        wb = load_workbook(path)
        for sh, cell in required_formula_cells:
            v = wb[sh][cell].value
            if not (isinstance(v, str) and v.startswith("=")):
                issues.append(f"R1 key cell '{sh}'!{cell} is not a formula")
    return {**res, "status": "PASS" if not issues else "FAIL", "issues": issues[:200], "n_issues": len(issues),
            "formulas": nform, "formulas_by_sheet": per_sheet, "defined_names": sorted(names), "conditional_rules": cf_rules,
            "charts": nchart}


def combine(struct: dict, calc: dict, native_path: Path | None) -> dict:
    """Overall report. Excel compatibility is UNVERIFIED until the native (COM) report exists."""
    native = None
    if native_path and native_path.exists():
        try:
            native = json.loads(native_path.read_text(encoding="utf-8-sig"))
        except Exception as e:     # malformed native report
            native = {"overall": "FAIL", "error": str(e)}
    out = {"layer1_structural": struct, "layer2_libreoffice": calc,
           "layer3_native_excel": native or {"overall": "UNVERIFIED",
                                             "note": "Run scripts\\validate_excel_native.ps1 on Windows with desktop Excel."}}
    s1 = "PASS" if all(v["status"] == "PASS" for v in struct.values()) else "FAIL"
    s2 = calc.get("overall", "SKIPPED")
    s3 = (native or {}).get("overall", "UNVERIFIED")
    out["summary"] = {"structural": s1, "libreoffice_calculation": s2, "native_excel": s3,
                      "excel_compatibility": "PASS" if s3 == "PASS" else ("FAIL" if s3 == "FAIL" or s1 == "FAIL" else "UNVERIFIED")}
    return out
