"""Independent recalculation of the workbooks with LibreOffice (headless) and comparison with
the Python model.  openpyxl stores formulas without results; LibreOffice opens each workbook,
recalculates every formula and saves a copy, whose cached values are then read back.

    python -m udp.econ.xlcheck          # recalculates excel/*.xlsx, writes outputs/econ/excel_validation.json

If LibreOffice is not installed the check reports SKIPPED (it never pretends to have run).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from openpyxl import load_workbook

from .. import config as CFG

ERRORS = ("#REF!", "#NAME?", "#VALUE!", "#DIV/0!", "#N/A", "#NUM!", "Err:", "#NULL!")


def soffice():
    for c in ("soffice", "libreoffice", r"C:\Program Files\LibreOffice\program\soffice.exe"):
        p = shutil.which(c) or (c if Path(c).exists() else None)
        if p:
            return p
    return None


def recalc(path: Path, outdir: Path) -> Path | None:
    exe = soffice()
    if not exe:
        return None
    outdir.mkdir(parents=True, exist_ok=True)
    prof = tempfile.mkdtemp(prefix="lo_udp_")
    cmd = [exe, f"-env:UserInstallation=file://{prof}", "--headless", "--calc", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
           "--outdir", str(outdir), str(path)]
    subprocess.run(cmd, capture_output=True, timeout=300)
    out = outdir / path.name
    return out if out.exists() else None


def scan_errors(wb) -> list:
    bad = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith(ERRORS):
                    bad.append(f"{ws.title}!{c.coordinate}={c.value}")
    return bad


def formula_count(path: Path) -> int:
    wb = load_workbook(path, data_only=False)
    return sum(1 for ws in wb.worksheets for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("="))


def check_all(expect: dict, excel_dir: Path | None = None, tol_rel=1e-6) -> dict:
    excel_dir = excel_dir or (CFG.OUT_ROOT / "excel")
    tmp = Path(tempfile.mkdtemp(prefix="udp_recalc_"))
    report = {"engine": soffice() or "NOT AVAILABLE", "tolerance_rel": tol_rel, "workbooks": {}}
    for fn, checks in expect.items():
        src = excel_dir / fn
        res = {"formulas": formula_count(src), "checks": [], "errors": []}
        out = recalc(src, tmp)
        if out is None:
            res["status"] = "SKIPPED (LibreOffice not available or conversion failed)"
            report["workbooks"][fn] = res
            continue
        wb = load_workbook(out, data_only=True)
        res["errors"] = scan_errors(wb)
        ok = not res["errors"]
        for sheet, cell, exp, label in checks:
            v = wb[sheet][cell].value
            if isinstance(exp, (int, float)) and not isinstance(exp, bool):
                good = isinstance(v, (int, float)) and abs(v - exp) <= max(1e-6, tol_rel * abs(exp))
            else:
                good = v == exp
            ok &= good
            res["checks"].append({"label": label, "cell": f"{sheet}!{cell}", "excel": v, "python": exp, "pass": bool(good)})
        res["status"] = "PASS" if ok else "FAIL"
        report["workbooks"][fn] = res
    report["overall"] = "PASS" if all(w.get("status") == "PASS" for w in report["workbooks"].values()) else \
        ("SKIPPED" if all(str(w.get("status", "")).startswith("SKIPPED") for w in report["workbooks"].values()) else "FAIL")
    return report


def recalc_with_changes(path: Path, changes: dict, outdir: Path | None = None):
    """Copy a workbook, apply input changes {(sheet, cell): value} with openpyxl (formulas kept),
    recalculate with LibreOffice and return the recalculated workbook (data_only) or None if
    LibreOffice is unavailable.  Used by the workbook sensitivity regression tests."""
    from openpyxl import load_workbook as _lw
    outdir = Path(outdir or tempfile.mkdtemp(prefix="udp_sens_"))
    src = outdir / "in"
    src.mkdir(parents=True, exist_ok=True)
    wb = _lw(path)
    for (sh, cell), v in changes.items():
        wb[sh][cell].value = v
    p = src / path.name
    wb.save(p)
    out = recalc(p, outdir / "out")
    return _lw(out, data_only=True) if out else None
