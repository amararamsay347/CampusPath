import pytest


def gl(client):
    return client.get("/buildings/GL").json()


def test_route_from_a_building_location(client):
    b = gl(client)
    j = client.get(f"/route_from?lat={b['lat']}&lon={b['lon']}&destination=GC").json()
    assert j["destination"]["id"] == "GC"
    assert j["walk_minutes"] > 0 and len(j["path"]) > 1
    assert j["path"][0] == [b["lat"], b["lon"]]  # starts at the user's own point


def test_route_from_distance_includes_snap_gap(client):
    b = gl(client)
    j = client.get(f"/route_from?lat={b['lat']}&lon={b['lon']}&destination=GC").json()
    ref = client.get("/route?origin=GL&destination=GC").json()
    # GL's own snap gap is similar; allow a generous margin for different start nodes
    assert j["distance_m"] == pytest.approx(ref["distance_m"], abs=80)
    assert j["snap_m"] >= 0


def test_route_from_at_destination_is_short(client):
    b = client.get("/buildings/GC").json()
    j = client.get(f"/route_from?lat={b['lat']}&lon={b['lon']}&destination=GC").json()
    assert j["walk_minutes"] < 3


def test_route_from_off_campus_is_422(client):
    r = client.get("/route_from?lat=40.7&lon=-74.0&destination=GC")  # New York
    assert r.status_code == 422 and "km" in r.json()["detail"]


def test_route_from_validation(client):
    assert client.get("/route_from?lat=25.75&lon=-80.37&destination=XX").status_code == 404
    assert client.get("/route_from?lat=999&lon=-80.37&destination=GC").status_code == 422
    assert client.get("/route_from?lat=25.75&destination=GC").status_code == 422


def test_route_from_indoor_leg_indices_point_into_path(client):
    b = gl(client)
    j = client.get(f"/route_from?lat={b['lat']}&lon={b['lon']}&destination=PG3&indoor=true").json()
    for l in j["indoor_legs"]:
        assert 1 <= l["from"] < l["to"] < len(j["path"])


def trip_from(client, extra=""):
    b = gl(client)
    return client.get(f"/trip?from_lat={b['lat']}&from_lon={b['lon']}{extra}")


def test_trip_from_gps_single_destination(client):
    j = trip_from(client, "&stops=GC").json()
    assert [s["id"] for s in j["stops"]] == ["YOU", "GC"]
    assert j["path"][0] == [gl(client)["lat"], gl(client)["lon"]]
    ref = client.get("/route_from?lat=%s&lon=%s&destination=GC" % (gl(client)["lat"], gl(client)["lon"])).json()
    assert j["distance_m"] == pytest.approx(ref["distance_m"], abs=1)


def test_trip_from_gps_multi_stop_and_optimize(client):
    j = trip_from(client, "&stops=PG3,MANGO,GC,RDB&optimize=true").json()
    assert j["stops"][0]["id"] == "YOU" and j["stops"][-1]["id"] == "RDB"
    assert j["optimized"] is True and j["optimize_saved_minutes"] >= 0
    assert len(j["legs"]) == 4
    assert j["distance_m"] == pytest.approx(sum(l["distance_m"] for l in j["legs"]), abs=1)
    for l in j["indoor_legs"]:
        assert 1 <= l["from"] < l["to"] < len(j["path"])
    assert j["legs"][-1]["path_index_end"] == len(j["path"]) - 1


def test_trip_from_gps_indoor_toggle(client):
    a = trip_from(client, "&stops=PG3&indoor=true").json()
    b = trip_from(client, "&stops=PG3&indoor=false").json()
    assert a["distance_m"] <= b["distance_m"] and b["indoor_legs"] == []


def test_trip_from_gps_validation(client):
    assert client.get("/trip?from_lat=25.75&stops=GC").status_code == 422        # lon missing
    assert client.get("/trip?from_lat=25.75&from_lon=-80.37&stops=").status_code == 422
    assert client.get("/trip?from_lat=40.7&from_lon=-74.0&stops=GC").status_code == 422  # off campus
    assert client.get("/trip?from_lat=25.75&from_lon=-80.37&stops=XX").status_code == 404
