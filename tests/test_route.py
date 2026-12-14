import pytest


def test_route_happy_path(client):
    r = client.get("/route?origin=GL&destination=GC")
    assert r.status_code == 200
    j = r.json()
    assert j["origin"]["id"] == "GL" and j["destination"]["id"] == "GC"
    assert j["distance_m"] > 0 and j["walk_minutes"] > 0
    assert len(j["path"]) > 1 and all(len(p) == 2 for p in j["path"])


def test_walk_minutes_matches_distance_and_speed(client):
    j = client.get("/route?origin=GL&destination=PG3").json()
    assert j["walk_minutes"] == pytest.approx(j["distance_m"] / 1.4 / 60, abs=0.06)


def test_route_is_case_insensitive(client):
    a = client.get("/route?origin=gl&destination=gc").json()
    b = client.get("/route?origin=GL&destination=GC").json()
    assert a["distance_m"] == b["distance_m"]


def test_route_unknown_building_is_404(client):
    assert client.get("/route?origin=GL&destination=XX").status_code == 404
    assert client.get("/route?origin=XX&destination=GL").status_code == 404


def test_route_missing_params_is_422(client):
    assert client.get("/route?origin=GL").status_code == 422
    assert client.get("/route").status_code == 422


def test_route_to_itself_is_zero(client):
    j = client.get("/route?origin=GL&destination=GL").json()
    assert j["distance_m"] == 0 and j["walk_minutes"] == 0


def test_route_is_roughly_symmetric(client):
    a = client.get("/route?origin=GL&destination=PG3").json()["distance_m"]
    b = client.get("/route?origin=PG3&destination=GL").json()["distance_m"]
    assert a == pytest.approx(b, rel=0.02)


def test_indoor_never_longer_than_outdoor(client):
    for o, d in [("GL", "GC"), ("PG3", "GL"), ("AHC1", "PG3"), ("SASC", "MANGO")]:
        indoor = client.get(f"/route?origin={o}&destination={d}&indoor=true").json()
        outdoor = client.get(f"/route?origin={o}&destination={d}&indoor=false").json()
        assert indoor["distance_m"] <= outdoor["distance_m"] + 0.1
        assert outdoor["through_buildings"] == [] and outdoor["indoor_legs"] == []
        assert indoor["minutes_saved"] >= 0


def test_indoor_legs_index_into_path(client):
    j = client.get("/route?origin=PG3&destination=GL&indoor=true").json()
    for leg in j["indoor_legs"]:
        assert 0 <= leg["from"] < leg["to"] < len(j["path"])
