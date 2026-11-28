"""Python <-> Excel reconciliation / synchronisation (WB1 -> WB2).

WB2 deliberately has NO external links; its '02 CAPEX Inputs' sheet holds VALUES taken from WB1.
After a user edits WB1 in Excel (unit costs, quantities, percentages) and saves it:

    python scripts/sync_workbooks.py            # report differences only
    python scripts/sync_workbooks.py --write    # copy WB1 values into WB2 '02 CAPEX Inputs'

The script reads WB1's cached results (Excel saves them); if the file has never been calculated
(fresh from Python) it is recalculated with LibreOffice first.  Formulas in WB2 are preserved.
Note: Python (udp.econ) remains the source of truth for the deliverable build - unit-cost changes
intended to persist belong in data/references/cost_database.csv / data/inputs/economics.json.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from openpyxl import load_workbook

from .. import config as CFG


def _cached(path: Path):
    wb = load_workbook(path, data_only=True)
    probe = wb["12 Summary"]["I6"].value
    if probe is None:
        from .xlcheck import recalc
        out = recalc(path, Path(tempfile.mkdtemp(prefix="udp_sync_")))
        if out is None:
            raise SystemExit("WB1 has no cached values and LibreOffice is not available - open and save WB1 in Excel first.")
        wb = load_workbook(out, data_only=True)
    return wb


def sync(write=False, excel_dir: Path | None = None) -> list[dict]:
    excel_dir = excel_dir or CFG.OUT_ROOT / "excel"
    cm = json.loads((excel_dir / "wb_cellmap.json").read_text())
    w1 = _cached(excel_dir / "UDP_Engineering_Cost_Estimate.xlsx")
    p2 = excel_dir / "UDP_Lifecycle_Economic_Analysis.xlsx"
    w2 = load_workbook(p2)
    rows = []
    for item in cm["map"]:
        src = sum(float(w1[s][c].value or 0) for s, c in item["wb1"])
        s2, c2 = item["wb2"]
        cur = float(w2[s2][c2].value or 0)
        rows.append({"item": item["label"], "wb1": src, "wb2": cur, "diff": src - cur, "in_sync": abs(src - cur) <= max(1.0, 1e-6 * abs(src))})
        if write:
            w2[s2][c2].value = src
    if write:
        w2.save(p2)
    return rows


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    res = sync(a.write)
    for r in res:
        print(f"{'OK  ' if r['in_sync'] else 'DIFF'} {r['item']:<45} WB1 {r['wb1']:>16,.0f}  WB2 {r['wb2']:>16,.0f}")
    print("ALL IN SYNC" if all(r["in_sync"] for r in res) else ("WB2 UPDATED from WB1" if a.write else "OUT OF SYNC - rerun with --write"))
