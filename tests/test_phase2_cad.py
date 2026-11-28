"""Phase 2 CAD validation (DXF package)."""
import json
import math

import ezdxf
import networkx as nx
import pandapower as pp
import pandapower.topology as top
import pytest

from udp.cad.common import LAYERS
from udp.network import Scenario, build


def docs(cad):
    for r in cad["reg"].itertuples():
        yield r, ezdxf.readfile(cad["dir"] / r.dxf)


def test_register_unique_and_complete(cad):
    reg = cad["reg"]
    assert reg.drawing_no.is_unique
    expected = {f"UDP-E-{n:03d}" for n in range(1, 15) if n != 8} | {"UDP-E-008-S1", "UDP-E-008-S2", "UDP-E-008-S3"}
    assert set(reg.drawing_no) == expected


def test_dxf_parse_audit_layers_units_titleblock(cad):
    for r, doc in docs(cad):
        aud = doc.audit()
        assert not aud.has_errors, (r.drawing_no, [e.message for e in aud.errors][:3])
        for name in LAYERS:
            assert name in doc.layers, (r.drawing_no, name)
        assert doc.header["$INSUNITS"] == (6 if r.units == "m" else 4)
        cv = dict(doc.header.custom_vars)
        assert cv["DRAWING_NO"] == r.drawing_no and cv["REVISION"] == "B"
        texts = " ".join(e.dxf.text for e in doc.modelspace().query("TEXT"))
        assert "PRELIMINARY ENGINEERING DESIGN" in texts and "NOT FOR CONSTRUCTION" in texts
        assert r.drawing_no in texts
        assert "NOT CHECKED" in texts and "NOT APPROVED" in texts
        assert "P.ENG" not in texts.upper() and "EME UTILITY" not in texts.upper()


def test_pole_symbols_and_labels_match_gis_coordinates(cad, p2):
    doc = ezdxf.readfile(cad["dir"] / "UDP-E-004.dxf")
    msp = doc.modelspace()
    circles = [(c.dxf.center.x, c.dxf.center.y) for c in msp.query('CIRCLE[layer=="E-POLE"]')]
    labels = {t.dxf.text: t for t in msp.query('TEXT[layer=="G-ANNO"]')}
    for r in p2["a"]["poles"].itertuples():
        assert r.pole_id in labels
        if r.structure == "TANGENT":
            assert min(math.hypot(x - r.x, y - r.y) for x, y in circles) < 1e-6, r.pole_id


def test_span_dimensions_match_engineering_lengths(cad, p2):
    doc = ezdxf.readfile(cad["dir"] / "UDP-E-004.dxf")
    dims = sorted(round(d.get_measurement(), 3) for d in doc.modelspace().query("DIMENSION"))
    lengths = sorted(round(v, 3) for v in p2["a"]["spans"].length_m)
    assert dims == pytest.approx(lengths, abs=2e-3)


def _named_graph(net):
    g = top.create_nxgraph(net, respect_switches=False, include_trafos=True)
    names = {"TS 27.6 kV bus": "TS", "F12-8": "F12-8", "SP": "SP", "J1": "J1", "J2": "J2", "J3": "J3", "J4": "J4",
             "J5": "J5", "N1 load centre": "N1", "N2 load centre": "N2", "N3 load centre": "N3", "N4 load centre": "N4",
             "PLAZA 600 V": "PLAZA", "SCHOOL 600 V": "SCHOOL", "EV_HUB 600 V": "EV_HUB", "PV 600 V": "PV", "BESS 600 V": "BESS"}
    idx = {names[n]: i for i, n in net.bus.name.items() if n in names}
    return g, idx


def test_sld_topology_matches_network_model(cad, p2):
    """Every SLD connection exists in the pandapower model and vice versa
    (adjacency between named nodes with all other named nodes removed)."""
    sld = json.loads((cad["dir"] / "UDP-E-001_connectivity.json").read_text())
    edges = {frozenset((e["from"], e["to"])) for e in sld}
    net = build(Scenario("all", existing_scale=1.0, buildout=True, dedicated_feeder=True, pv_mw=2.0, bess_mw=1.0), p2["b"])
    g, idx = _named_graph(net)
    model_edges = set()
    names = list(idx)
    for i, a in enumerate(names):
        for c in names[i + 1:]:
            h = g.copy()
            h.remove_nodes_from([idx[n] for n in names if n not in (a, c)])
            if nx.has_path(h, idx[a], idx[c]):
                model_edges.add(frozenset((a, c)))
    assert edges == model_edges


def test_sld_ratings_traceable_to_model(cad, p2):
    b = p2["b"]
    texts = " ".join(e.dxf.text for e in ezdxf.readfile(cad["dir"] / "UDP-E-001.dxf").modelspace().query("TEXT"))
    assert f"{b['commercial']['PLAZA']['xfmr_kVA']} kVA" in texts
    assert f"{b['commercial']['SCHOOL']['xfmr_kVA']} kVA" in texts
    assert f"PV-1 {b['der']['PV']['ac_MW']} MWac" in texts
    assert f"BESS-1 {b['der']['BESS']['p_MW']} MW / {b['der']['BESS']['e_MWh']} MWh" in texts
    n1 = int((p2["a"]["transformers"].serves == "N1").sum())
    assert f"{n1} x 50 kVA" in texts


def test_profile_sheets_use_calculated_conductor_curves(cad, p2):
    for no, line in (("UDP-E-008-S1", "OH-T1 Concession Rd"), ("UDP-E-008-S2", "OH-B1 Ridge Ave")):
        msp = ezdxf.readfile(cad["dir"] / f"{no}.dxf").modelspace()
        n_spans = int((p2["a"]["spans"].line_id == line).sum())
        for layer in ("M-SAG-HOT", "M-SAG-COLD", "M-SAG-HEAVY", "M-SAG-NEUT"):
            assert len(msp.query(f'LWPOLYLINE[layer=="{layer}"]')) == n_spans
        texts = " ".join(t.dxf.text for t in msp.query("TEXT"))
        assert "ASSUMED FLAT" in texts or "SYNTHETIC" in texts
    s3 = " ".join(t.dxf.text for t in ezdxf.readfile(cad["dir"] / "UDP-E-008-S3.dxf").modelspace().query("TEXT"))
    assert "SYNTHETIC" in s3 and "NOT SURVEY DATA" in s3


def test_schedule_drawing_lists_every_pole(cad, p2):
    texts = {t.dxf.text for t in ezdxf.readfile(cad["dir"] / "UDP-E-014.dxf").modelspace().query("TEXT")}
    assert set(p2["a"]["poles"].pole_id) <= texts


def test_detail_drawings_dimensions_consistent_with_basis(cad, p2):
    b = p2["b"]
    msp = ezdxf.readfile(cad["dir"] / "UDP-E-005.dxf").modelspace()
    meas = [round(d.get_measurement()) for d in msp.query("DIMENSION")]
    from udp.config import wood_pole
    p = wood_pole(b)
    assert round(p.height_ag_m * 1000) in meas
    assert round(p.setting_depth_m * 1000) in meas
    assert round(b["framing"]["crossarm_length_m"] * 1000) in meas
