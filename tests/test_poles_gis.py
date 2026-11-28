"""Pole placement, structure classification, pole strength and GIS checks."""
import math

import geopandas as gpd
import pytest
from shapely.geometry import LineString

from udp import poles as P
from udp.site import ROOT, build_gis, load_basis, pole_schedule


def test_pole_placement_spans_within_limit():
    pts = P.place_poles(LineString([(0, 0), (100, 0)]), 45)
    spans = [a.distance(b) for a, b in zip(pts[:-1], pts[1:])]
    assert len(pts) == 4 and all(s == pytest.approx(100 / 3) for s in spans)


def test_pole_placement_rejects_short_leg():
    with pytest.raises(ValueError):
        P.place_poles(LineString([(0, 0), (5, 0), (100, 0)]), 45)


def test_deflection_and_classification():
    pts = P.place_poles(LineString([(0, 0), (40, 0), (40, 40)]), 45)
    ang = P.deflection_angles_deg(pts)
    assert ang[1] == pytest.approx(90)
    assert P.classify(ang[1]) == "DEAD-END"
    assert P.classify(1.0) == "TANGENT"
    assert P.classify(10.0) == "SMALL ANGLE"
    assert P.classify(30.0) == "LARGE ANGLE"
    assert P.classify(float("nan")) == "DEAD-END"


def test_pole_capacity_hand_calc():
    pole = P.WoodPole(gl_circumference_m=1.0, fiber_stress_Pa=41.4e6)
    assert pole.gl_moment_capacity_Nm() == pytest.approx(41.4e6 / (32 * math.pi ** 2))
    assert P.required_gl_circumference(pole.gl_moment_capacity_Nm() * 0.65, 41.4e6, 0.65) == pytest.approx(1.0)


def test_angle_load_increases_moment():
    pole = P.WoodPole()
    att = [P.Attachment("A", 11.4, 10_000, 5.0)]
    m0 = P.pole_gl_moment(pole, att, 40, 0, 190)["M_total_Nm"]
    m10 = P.pole_gl_moment(pole, att, 40, 10, 190)["M_total_Nm"]
    # added factored angle moment = 1.65 * 2 T sin(5 deg) * h
    assert m10 - m0 == pytest.approx(1.65 * 2 * 10_000 * math.sin(math.radians(5)) * 11.4)


def test_gis_span_lengths_match_route_geometry():
    """Sum of scheduled spans equals the independently computed route length."""
    b = load_basis()
    ps = pole_schedule(b)
    trunk = b["overhead_trunk"]["pole_line"]
    hand = sum(math.dist(a, c) for a, c in zip(trunk[:-1], trunk[1:]))
    assert hand == pytest.approx(600 + math.hypot(380, 49) + 320 + 300)
    assert ps[ps.pole_id.str.startswith("T")].span_back_m.sum() == pytest.approx(hand, abs=0.05)
    br = b["overhead_branch"]["pole_line"]
    hand_b = sum(math.dist(a, c) for a, c in zip(br[:-1], br[1:]))
    assert ps[ps.pole_id.str.startswith("B")].span_back_m.sum() == pytest.approx(hand_b, abs=0.05)
    assert ps.span_back_m.max() <= b["overhead"]["max_span_m"] + 1e-6


def test_gis_geopackage_roundtrip(tmp_path):
    b = load_basis()
    out = tmp_path / "t.gpkg"
    layers = build_gis(b, out)
    poles = gpd.read_file(out, layer="poles")
    assert len(poles) == len(layers["poles"])
    assert "hypothetical" in poles.crs.name.lower()
    assert (poles["status"].str.contains("HYPOTHETICAL")).all()
    oh = gpd.read_file(out, layer="oh_primary")
    assert oh.length.iloc[0] == pytest.approx(oh.length_m.iloc[0], abs=0.1)
