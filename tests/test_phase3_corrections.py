"""Phase 3 regression tests for the Phase 2 corrections: site CRS, QGIS layout QA,
CAD composition (boundaries / title-block keep-out) and build tooling."""
import json
import sqlite3

import pyproj
import pytest

from udp import build as B
from udp import config as CFG
from udp.site import SITE_CRS_WKT

ROOT = CFG.ROOT


def test_site_crs_is_projected_metres_and_hypothetical():
    c = pyproj.CRS(SITE_CRS_WKT)
    assert c.is_projected and not c.is_geographic
    assert c.axis_info[0].unit_name == "metre"
    assert "hypothetical" in c.name.lower() and "notional" in c.name.lower()
    # identity on site coordinates at the notional origin's scale (k0 = 1, FE = FN = 0):
    tr = pyproj.Transformer.from_crs(c, c.geodetic_crs, always_xy=True)
    back = pyproj.Transformer.from_crs(c.geodetic_crs, c, always_xy=True)
    lon, lat = tr.transform(1600.0, 640.0)
    x, y = back.transform(lon, lat)
    assert (x, y) == pytest.approx((1600.0, 640.0), abs=1e-6)


def test_gpkg_uses_site_crs_and_keeps_coordinates(p2):
    con = sqlite3.connect(p2["gpkg"])
    srs = dict(con.execute("select srs_name, definition from gpkg_spatial_ref_sys where srs_id > 0 and organization = 'NONE'").fetchall())
    con.close()
    assert any("Cedar Ridge Site Grid" in k for k in srs)
    poles = p2["layers"]["oh_poles"]
    t1 = poles[poles.pole_id == "T001"].geometry.iloc[0]
    assert (t1.x, t1.y) == (0.0, 11.0)
    assert pyproj.CRS(poles.crs).name == pyproj.CRS(SITE_CRS_WKT).name


def test_qgis_layout_qa_report():
    p = ROOT / "gis" / "layout_qa.json"
    if not p.exists():
        pytest.skip("QGIS stage not run in this environment")
    rep = json.loads(p.read_text())
    assert len(rep) == 8
    for lid, v in rep.items():
        assert not v["items_outside_border"], lid
        assert not v["zone_overlaps"], lid
        assert v["legend_within_zone"], lid
        assert v["legend"] and not v["legend"][0]["auto_update"], lid
        assert len(v["legend"][0]["layers"]) <= 13, lid
    assert len(rep["UDP-GIS-L06"]["legend"][0]["layers"]) == 4
    assert len(rep["UDP-GIS-L07"]["legend"][0]["layers"]) == 3


def test_qgis_project_crs_in_saved_qgz():
    import zipfile
    q = ROOT / "gis" / "cedar_ridge_phase2.qgz"
    if not q.exists():
        pytest.skip("QGIS project not built")
    x = zipfile.ZipFile(q).read("cedar_ridge_phase2.qgs").decode()
    assert "notional origin 0N 0E" in x
    assert "ENGCRS" not in x
    assert "<ellipsoid>NONE</ellipsoid>" in x or 'ellipsoid="NONE"' in x or ">NONE<" in x


def test_cad_composition_all_sheets(cad):
    qa = json.loads((cad["dir"].parent / "composition_qa.json").read_text())
    assert len(qa) == 16
    bad = {q["drawing_no"]: (q["outside_border"][:2], q["in_titleblock_notes"][:2]) for q in qa if not q["pass"]}
    assert not bad, bad


def test_composition_check_detects_violations():
    from udp.cad.common import Sheet, composition_check
    sh = Sheet("TEST", "test", "A3", 1.0, "NTS", "mm", notes=["n"])
    sh.text("OUTSIDE", (2.0, 2.0), 2.5)                  # left of the 10 mm border
    sh.text("IN TITLE BLOCK", (300.0, 30.0), 2.5)        # inside the title-block column
    sh.frame({"revision": "C", "date": "2026-11-26", "project_no": "X", "project_name": "X", "client": "X", "prepared_by": "X"}, [])
    q = composition_check(sh)
    assert not q["pass"]
    assert any("OUTSIDE" in o[0] for o in q["outside_border"])
    assert any("IN TITLE BLOCK" in o[0] for o in q["in_titleblock_notes"])


def test_cad_text_style_configurable(monkeypatch):
    from udp.cad.common import Sheet
    monkeypatch.setenv("UDP_CAD_FONT", "romans.shx")
    sh = Sheet("T", "t", "A3")
    assert sh.doc.styles.get("UDP").dxf.font == "romans.shx"


def test_build_refuses_experiment_basis_into_baseline(tmp_path):
    with pytest.raises(SystemExit) as e:
        B.main(["--basis", str(tmp_path / "x.json"), "--only", "econ"])
    assert "experiment" in str(e.value).lower()


def test_build_rejects_unknown_stage():
    with pytest.raises(SystemExit):
        B._run(B.parse(["--only", "nonsense"]))


def test_progress_reporter_records_stage_times(capsys):
    from udp import progress as PR
    PR.reset(2, verbose=False)
    with PR.stage("alpha"):
        pass
    with pytest.raises(ValueError):
        with PR.stage("beta"):
            raise ValueError("x")
    out = capsys.readouterr().out
    assert "[ 1/2] alpha" in out and "FAILED" in out
    assert [t["status"] for t in PR.TIMES] == ["ok", "FAILED"]


def test_bess_cache_gives_identical_results():
    """Memoised hourly evaluation must not change BESS results."""
    import pandas as pd
    from udp import bess as BS
    b = CFG.load_basis()
    prof = json.loads((ROOT / "data/inputs/profiles.json").read_text())
    BS.clear_cache()
    c = BS.cases_from_basis(b)[0]
    d1 = BS.simulate(b, prof, c)
    solved = BS.STATS["solved"]
    d2 = BS.simulate(b, prof, c)
    assert BS.STATS["solved"] == solved, "second identical run must be served from the cache"
    pd.testing.assert_frame_equal(d1, d2)
    ref = pd.read_csv(ROOT / "outputs/tables/p2_bess_hourly.csv")
    ref = ref[(ref.case_id == "B0")].reset_index(drop=True)
    assert d1.I_head_A.to_numpy() == pytest.approx(ref.I_head_A.to_numpy(), abs=1e-6)
