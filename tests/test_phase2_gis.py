"""Phase 2 GIS validation (GeoPackage + QGIS project file)."""
import math
import re
import sqlite3
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pyogrio
import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = {"site_development_boundary": "Polygon", "site_road_centrelines": "LineString", "site_road_allowance": "Polygon",
            "site_subdivisions": "Polygon", "site_lots_indicative": "Point", "ex_f12_feeder_schematic": "LineString",
            "oh_primary_lines": "LineString", "oh_spans": "LineString", "oh_poles": "Point", "oh_guys": "LineString",
            "ug_cables": "LineString", "eq_transformers": "Point", "eq_switching_protection": "Point",
            "ld_commercial": "Point", "der_sites": "Polygon", "el_buses": "Point", "el_branches": "LineString",
            "alt_f14_schematic": "LineString", "anno_points": "Point"}


def read(p2, layer):
    return gpd.read_file(p2["gpkg"], layer=layer)


def test_gpkg_valid_and_required_layers(p2):
    layers = dict(pyogrio.list_layers(p2["gpkg"]))
    for name, gtype in REQUIRED.items():
        assert name in layers, name
        assert layers[name] == gtype, (name, layers[name])
    assert layers["el_feeder_results"] is None and layers["el_scenarios"] is None   # attribute tables
    con = sqlite3.connect(p2["gpkg"])
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    desc = dict(con.execute("select table_name, description from gpkg_contents").fetchall())
    assert all(desc[n] for n in REQUIRED), "every layer documents its content/units"


def test_single_local_crs_in_metres(p2):
    crss = {read(p2, n).crs.to_wkt() for n in REQUIRED}
    assert len(crss) == 1
    crs = read(p2, "oh_poles").crs
    assert "hypothetical" in crs.name.lower()
    assert not crs.is_geographic
    assert crs.axis_info[0].unit_name in ("metre", "meter")


@pytest.mark.parametrize("layer,key", [("oh_poles", "pole_id"), ("oh_spans", "span_id"), ("eq_transformers", "tx_id"),
                                       ("eq_switching_protection", "equip_id"), ("site_lots_indicative", "lot_id"),
                                       ("ug_cables", "cable_id"), ("el_buses", "bus_id"), ("el_branches", "branch_id")])
def test_ids_unique(p2, layer, key):
    g = read(p2, layer)
    assert g[key].is_unique and g[key].notna().all()


def test_baseline_counts(p2):
    """53 poles / 52 spans / 430 lots / 73 residential padmounts are the Phase 2 baseline
    (unchanged from Phase 1 for poles and lots)."""
    assert len(read(p2, "oh_poles")) == 53
    assert len(read(p2, "oh_spans")) == 52
    assert len(read(p2, "site_lots_indicative")) == sum(s["homes"] for s in p2["b"]["subdivisions"].values()) == 430
    tx = read(p2, "eq_transformers")
    assert (tx.category == "Residential padmount").sum() == 73


def test_pole_coordinates_match_asset_model_and_schedule(p2):
    g = read(p2, "oh_poles").set_index("pole_id")
    a = p2["a"]["poles"].set_index("pole_id")
    s = p2["sch"]["pole_schedule"].set_index("pole_id")
    for pid in a.index:
        assert g.geometry[pid].x == pytest.approx(a.at[pid, "x"], abs=1e-6)
        assert g.geometry[pid].y == pytest.approx(a.at[pid, "y"], abs=1e-6)
        assert g.at[pid, "utilization_unguyed"] == pytest.approx(s.at[pid, "utilization_unguyed"])
        assert bool(g.at[pid, "guy_required"]) == bool(s.at[pid, "guy_required"])


def test_span_geometry_matches_engineering_lengths(p2):
    g = read(p2, "oh_spans").set_index("span_id")
    poles = read(p2, "oh_poles").set_index("pole_id")
    for sid, r in g.iterrows():
        assert r.geometry.length == pytest.approx(r.length_m, abs=2e-3)
        d = poles.geometry[r.start_pole].distance(poles.geometry[r.end_pole])
        assert d == pytest.approx(r.length_m, abs=2e-3)
    m = p2["mech"]["spans"].set_index("span_id")
    assert np.allclose(g.loc[m.index, "sag_HOT_m"], m.sag_HOT_m)


def test_areas_in_square_metres(p2):
    for layer in ("site_subdivisions", "site_road_allowance", "site_development_boundary"):
        g = read(p2, layer)
        assert np.allclose(g.geometry.area, g.area_m2, rtol=1e-6)
    sub = read(p2, "site_subdivisions").set_index("subdivision")
    assert sub.at["N1", "area_m2"] == pytest.approx(550 * 390)


def test_electrical_results_associated_with_correct_assets(p2):
    eb = read(p2, "el_buses").set_index("bus_id")
    bu = p2["buses"]
    for r in bu[bu.scenario_id == "S2"].itertuples():
        assert eb.at[r.bus_id, "V_S2_pu"] == pytest.approx(r.vm_pu, abs=1e-4)
    br = read(p2, "el_branches").set_index("branch_id")
    for r in p2["branches"][p2["branches"].scenario_id == "S2"].itertuples():
        assert br.at[r.branch_id, "I_S2_A"] == pytest.approx(r.I_A, abs=0.06)
    f12 = read(p2, "ex_f12_feeder_schematic").iloc[0]
    fr = p2["feeders"]
    assert f12["I_S2_A"] == pytest.approx(fr[(fr.scenario_id == "S2") & (fr.feeder == "F-12")].I_head_A.iloc[0], abs=0.06)


def test_lots_assigned_to_transformers_of_same_subdivision(p2):
    lots = read(p2, "site_lots_indicative")
    assert (lots.nearest_tx_id.str.split("-").str[1] == lots.subdivision).all()


QGZ = ROOT / "gis" / "cedar_ridge_phase2.qgz"


@pytest.mark.skipif(not QGZ.exists(), reason="stage-2 QGIS project not built in this checkout")
def test_qgis_project_portable_and_local_crs():
    z = zipfile.ZipFile(QGZ)
    qgs = z.read([n for n in z.namelist() if n.endswith(".qgs")][0]).decode()
    sources = re.findall(r"<datasource>([^<]+)</datasource>", qgs)
    assert sources and all(s.startswith("./cedar_ridge_engineering.gpkg") for s in sources), "relative paths only"
    assert not re.search(r"(/home/|[A-Za-z]:\\\\|/Users/)", "".join(sources))
    proj_crs = qgs[qgs.find("<projectCrs>"):qgs.find("</projectCrs>")]
    assert "Cedar Ridge Site Grid" in proj_crs and "<wkt></wkt>" not in proj_crs
    blocks = re.findall(r'<maplayer [^>]*geometry="([^"]+)"[^>]*>(.*?)</maplayer>', qgs, flags=re.S)
    spatial = [body for geom, body in blocks if geom != "No geometry"]
    assert len(spatial) >= 20
    for body in spatial:
        srs = body[body.find("<srs>"):body.find("</srs>")]
        assert "Cedar Ridge Site Grid" in srs and "<wkt></wkt>" not in srs, "spatial layer saved without CRS"
    assert "EPSG:4326" not in proj_crs
    assert len(re.findall(r'<Layout [^>]*name="UDP-GIS-L0', qgs)) == 8
    assert QGZ.name != "cedar_ridge_phase1.qgz"
