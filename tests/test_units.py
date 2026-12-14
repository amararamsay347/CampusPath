"""Unit tests for the helper functions (no HTTP)."""
import pytest

from backend import main
from backend.main import best_order, haversine, leg_warnings


def test_haversine_zero_and_known_distance():
    assert haversine(25.75, -80.37, 25.75, -80.37) == 0
    # 0.001 degrees of latitude is ~111 m
    assert haversine(25.0, -80.0, 25.001, -80.0) == pytest.approx(111.2, abs=0.5)


def test_haversine_is_symmetric():
    assert haversine(25.75, -80.37, 25.76, -80.38) == pytest.approx(haversine(25.76, -80.38, 25.75, -80.37))


def test_walk_speed_constant():
    assert main.WALK_MPS == 1.4
    assert main.summary(84) == {"distance_m": 84.0, "walk_minutes": 1.0}


def _b(i, snap=0):
    return {"id": i, "snap_m": snap}


def test_leg_warning_for_big_detour():
    w = leg_warnings(_b("A"), _b("B"), meters=600, straight=100)
    assert len(w) == 1 and "6.0x" in w[0]


def test_no_warning_for_short_indirect_leg():
    assert leg_warnings(_b("A"), _b("B"), meters=100, straight=20) == []  # under the 150 m floor


def test_no_warning_for_direct_leg():
    assert leg_warnings(_b("A"), _b("B"), meters=500, straight=400) == []


def test_no_warning_when_endpoints_coincide():
    assert leg_warnings(_b("A"), _b("A"), meters=0, straight=0) == []


def test_snap_warning_names_the_building():
    w = leg_warnings(_b("A", snap=80), _b("B", snap=5), meters=100, straight=100)
    assert len(w) == 1 and w[0].startswith("A ")


def test_snap_exactly_at_threshold_is_fine():
    assert leg_warnings(_b("A", snap=main.SNAP_WARN_M), _b("B"), meters=100, straight=100) == []


def test_best_order_picks_the_short_arrangement(client):
    bs = [main.state["buildings"][i] for i in ("PG3", "GL", "MANGO", "GC")]
    order, before, after = best_order(main.state["G_in"], bs)
    assert order[0] == 0 and order[-1] == 3 and sorted(order) == [0, 1, 2, 3]
    assert after <= before


def test_best_order_with_no_middle_stops_is_identity(client):
    bs = [main.state["buildings"][i] for i in ("GL", "GC")]
    assert best_order(main.state["G_in"], bs)[0] == [0, 1]


def test_apartment_virtual_node_connects_to_graph(client):
    G, b = main.state["G"], main.state["buildings"]["ONE"]
    assert b["node"] == "apt:ONE" and G.degree(b["node"]) >= 2
    assert all(G.nodes[b["node"]][k] for k in ("x", "y"))
