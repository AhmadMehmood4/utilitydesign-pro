"""Shared fixtures: build the Phase 2 pipeline once per test session into a
temporary directory (independent of the committed outputs)."""
import warnings
from pathlib import Path

import pandas as pd
import pytest

warnings.filterwarnings("ignore")


@pytest.fixture(scope="session")
def p2(tmp_path_factory):
    from udp import assets as A, config as CFG, gis_export as G, mechanics as M, schedules as S, studies2
    b = CFG.load_basis()
    a = A.build_all(b)
    mech = M.run(b, a)
    feeders, devs, buses, branches, trafos, nets = studies2.run_scenarios(b)
    tmp = tmp_path_factory.mktemp("p2")
    sch = S.write_all(b, a, mech, trafos, outdir=tmp / "schedules")
    results = {"feeders": feeders, "branches": branches, "buses": buses, **sch}
    layers = G.build_layers(b, a, mech, results)
    gp = G.write_gpkg(layers, G.table_layers(b, results), tmp / "gis" / G.GPKG_NAME)
    return {"b": b, "a": a, "mech": mech, "feeders": feeders, "devs": devs, "buses": buses, "branches": branches,
            "trafos": trafos, "nets": nets, "sch": sch, "results": results, "layers": layers, "gpkg": gp, "tmp": tmp}


@pytest.fixture(scope="session")
def cad(p2):
    from udp.cad import drawings
    reg = drawings.build_all(p2["b"], p2["a"], p2["mech"], p2["results"], outdir=p2["tmp"] / "cad", pdf=False)
    return {"reg": reg, "dir": p2["tmp"] / "cad" / "dxf"}
