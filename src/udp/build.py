"""Stage 1 build: regenerate every engineering output that runs in ordinary
Python (no QGIS needed).

    python -m udp.build                       # full build (includes the BESS study)
    python -m udp.build --quick               # skip the multi-day BESS study (reuses last results)
    python -m udp.build --only econ           # economics + workbooks only (seconds; no simulations)
    python -m udp.build --only gis,cad        # selected stages only (reuses existing study tables)
    python -m udp.build --verbose --profile   # per-scenario messages + cProfile top 25
    python -m udp.build --basis experiments/span38.json --experiment span38
                                              # experiment -> experiments/span38/{outputs,gis,cad}

Stages (single source of truth -> deliverables):
  basis -> studies (assets, mechanics, power flow, short circuit, BESS) -> schedules
  -> gis (GeoPackage) -> cad (DXF + PDF) -> econ (cost, lifecycle, decision, workbooks)
  -> registers -> manifest

Baseline protection: a non-default --basis is refused unless --experiment is given,
so experiments never overwrite the baseline deliverables in outputs/, gis/, cad/, excel/.
Stage 2 (QGIS project + layout PDFs) runs in the QGIS Python runtime:
  see gis/build_qgis_project.py and docs/WINDOWS_SETUP.md.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import sys
import time
from pathlib import Path

REQUIRED = ["numpy", "scipy", "pandas", "pandapower", "shapely", "geopandas", "pyogrio", "matplotlib",
            "openpyxl", "ezdxf", "networkx"]
STAGES = ["studies", "schedules", "gis", "cad", "econ", "registers"]
ROOT = Path(__file__).resolve().parents[2]


def check_dependencies() -> None:
    missing = []
    for m in REQUIRED:
        try:
            importlib.import_module(m)
        except ImportError:
            missing.append(m)
    if missing:
        sys.exit("Missing Python packages: " + ", ".join(missing) +
                 "\nInstall them with:  python -m pip install -r requirements.txt\n"
                 "(PyQGIS is NOT needed for stage 1; it is only used by gis/build_qgis_project.py.)")


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="skip the multi-day BESS feasibility study")
    ap.add_argument("--no-cad", action="store_true", help="skip DXF/PDF drawing generation")
    ap.add_argument("--only", default="", help=f"comma list of stages to run: {','.join(STAGES)}")
    ap.add_argument("--verbose", "-v", action="store_true", help="per-scenario / per-case progress messages")
    ap.add_argument("--profile", action="store_true", help="run under cProfile and print the 25 slowest calls")
    ap.add_argument("--basis", default=None, help="alternative design basis JSON (requires --experiment)")
    ap.add_argument("--experiment", default=None, help="experiment name -> outputs to experiments/<name>/")
    ap.add_argument("--econ-config", default=None, help="alternative economics config JSON (cost/financial inputs)")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse(argv)
    if args.basis and not args.experiment:
        sys.exit("Refusing to build a non-default design basis into the baseline deliverables.\n"
                 "Add --experiment NAME (outputs go to experiments/NAME/).")
    if args.experiment:
        out = ROOT / "experiments" / args.experiment
        out.mkdir(parents=True, exist_ok=True)
        os.environ["UDP_OUT_ROOT"] = str(out)
        if args.basis:
            os.environ["UDP_BASIS"] = str(Path(args.basis).resolve())
    if args.econ_config:
        os.environ["UDP_ECON_CONFIG"] = str(Path(args.econ_config).resolve())
    if args.profile:
        import cProfile
        import pstats
        pr = cProfile.Profile()
        pr.enable()
        try:
            _run(args)
        finally:
            pr.disable()
            pstats.Stats(pr).sort_stats("cumulative").print_stats(25)
    else:
        _run(args)


def _run(args):
    check_dependencies()
    from . import config as CFG
    from . import progress as PR
    only = [s.strip() for s in args.only.split(",") if s.strip()] or list(STAGES)
    bad = [s for s in only if s not in STAGES]
    if bad:
        sys.exit(f"Unknown stage(s) {bad}; choose from {STAGES}")
    if args.no_cad and "cad" in only:
        only.remove("cad")
    if args.experiment and "registers" in only:
        only.remove("registers")          # registers describe the baseline only
    PR.reset(len(only) + 2, args.verbose)
    t0 = time.perf_counter()
    status = "FAILED"
    try:
        import pandas as pd
        from . import assets as A, gis_export as G, mechanics as M, schedules as S, studies2
        with PR.stage(f"design basis + asset model ({Path(CFG.DEFAULT_BASIS).name}"
                      f"{', experiment ' + args.experiment if args.experiment else ''})"):
            b = CFG.load_basis()
            a = A.build_all(b)
            mech = M.run(b, a)
            PR.step(f"{len(a['poles'])} poles, {len(a['spans'])} spans, output root {CFG.OUT_ROOT}", force=True)
        T = CFG.OUT_ROOT / "outputs" / "tables"
        if "studies" in only:
            with PR.stage("engineering studies: mechanics, power flow, short circuit" + ("" if args.quick else ", BESS")):
                studies2.main(quick=args.quick)
        need = {"schedules", "gis", "cad"} & set(only)
        if need and not (T / "p2_feeders.csv").exists():
            sys.exit(f"{T} has no study results - run the 'studies' stage first.")
        sch = None
        if {"schedules", "gis", "cad"} & set(only):
            with PR.stage("engineering schedules + asset workbook"):
                sch = S.write_all(b, a, mech, pd.read_csv(T / "p2_transformer_results.csv"))
        if "gis" in only:
            with PR.stage("GeoPackage"):
                results = {"feeders": pd.read_csv(T / "p2_feeders.csv"), "branches": pd.read_csv(T / "p2_branch_results.csv"),
                           "buses": pd.read_csv(T / "p2_bus_results.csv"), **sch}
                layers = G.build_layers(b, a, mech, results)
                G.write_gpkg(layers, G.table_layers(b, results), CFG.OUT_ROOT / "gis" / G.GPKG_NAME)
        if "cad" in only:
            with PR.stage("DXF drawings + PDF exports (16 sheets)"):
                from .cad import drawings
                results = {"feeders": pd.read_csv(T / "p2_feeders.csv"), "branches": pd.read_csv(T / "p2_branch_results.csv"),
                           "buses": pd.read_csv(T / "p2_bus_results.csv"), **sch}
                drawings.build_all(b, a, mech, results)
        if "econ" in only:
            with PR.stage("economics: cost estimate, lifecycle, feasibility, decision, workbooks"):
                from .econ import run as ECON
                ECON.main(verbose=args.verbose)
        if "registers" in only:
            with PR.stage("registers"):
                from . import registers
                registers.write_all()
        with PR.stage("manifest"):
            files = sorted(p for d in ("outputs", "gis", "cad", "excel") for p in (CFG.OUT_ROOT / d).rglob("*")
                           if p.is_file() and p.suffix in {".csv", ".json", ".png", ".gpkg", ".dxf", ".pdf", ".xlsx"}
                           and p.name != "build_timing.json")
            lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()[:16]}  {p.relative_to(CFG.OUT_ROOT).as_posix()}" for p in files]
            (CFG.OUT_ROOT / "outputs").mkdir(parents=True, exist_ok=True)
            (CFG.OUT_ROOT / "outputs" / "MANIFEST.txt").write_text(
                f"# Stage 1 build, basis revision {b['meta'].get('revision')}, stages {','.join(only)}\n" + "\n".join(lines) + "\n")
        status = "SUCCESS"
    finally:
        total = time.perf_counter() - t0
        try:
            from . import config as CFG
            (CFG.OUT_ROOT / "outputs").mkdir(parents=True, exist_ok=True)
            (CFG.OUT_ROOT / "outputs" / "build_timing.json").write_text(json.dumps(
                {"status": status, "total_s": round(total, 1), "stages": PR.TIMES}, indent=1))
        except Exception:
            pass
        print("-" * 60)
        for t in PR.TIMES:
            print(f"  {t['stage'][:48]:<48} {t['seconds']:>8.1f} s  {t['status']}")
        print(f"BUILD {status} in {total:.1f} s")


if __name__ == "__main__":
    main()
