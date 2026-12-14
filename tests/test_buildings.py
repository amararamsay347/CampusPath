import pytest

from conftest import APARTMENTS


def test_health(client):
    j = client.get("/health").json()
    assert j["status"] == "ok" and j["nodes"] > 1000 and j["edges"] > 1000


def test_campuses(client):
    assert any(c["id"] == "mmc" for c in client.get("/campuses").json())


def test_list_buildings_has_expected_count_and_fields(client):
    bs = client.get("/buildings").json()
    assert len(bs) >= 93
    for b in bs:
        assert {"id", "name", "lat", "lon", "campus"} <= b.keys()
        assert "node" not in b and "snap_m" not in b  # internals are not exposed
        assert 25.7 < b["lat"] < 25.8 and -80.4 < b["lon"] < -80.3


def test_building_ids_are_unique(client):
    ids = [b["id"].upper() for b in client.get("/buildings").json()]
    assert len(ids) == len(set(ids))


def test_filter_by_campus(client):
    assert client.get("/buildings?campus=mmc").json()
    assert client.get("/buildings?campus=nowhere").json() == []


@pytest.mark.parametrize("bid", ["GL", "gl", "Gl"])
def test_building_lookup_is_case_insensitive(client, bid):
    r = client.get(f"/buildings/{bid}")
    assert r.status_code == 200 and r.json()["id"] == "GL"


def test_building_unknown_is_404(client):
    r = client.get("/buildings/NOPE")
    assert r.status_code == 404 and "NOPE" in r.json()["detail"]


def test_search_by_name_and_id(client):
    assert client.get("/search?q=library").json()[0]["id"] == "GL"
    assert any(b["id"] == "GL" for b in client.get("/search?q=gl").json())
    assert client.get("/search?q=LIBRARY").json() == client.get("/search?q=library").json()


def test_search_no_match_is_empty_list(client):
    r = client.get("/search?q=zzzzqqqq")
    assert r.status_code == 200 and r.json() == []


def test_search_requires_nonempty_query(client):
    assert client.get("/search?q=").status_code == 422
    assert client.get("/search").status_code == 422


def test_nearest_happy_path(client):
    r = client.get("/nearest?lat=25.75717&lon=-80.37386").json()
    assert r[0]["id"] == "GL" and len(r) == 3
    d = [b["distance_m"] for b in r]
    assert d == sorted(d)


def test_nearest_limit_bounds(client):
    assert len(client.get("/nearest?lat=25.7562&lon=-80.3755&limit=1").json()) == 1
    assert len(client.get("/nearest?lat=25.7562&lon=-80.3755&limit=20").json()) == 20
    assert client.get("/nearest?lat=25.7562&lon=-80.3755&limit=0").status_code == 422
    assert client.get("/nearest?lat=25.7562&lon=-80.3755&limit=21").status_code == 422


def test_nearest_rejects_bad_coordinates(client):
    assert client.get("/nearest?lat=abc&lon=-80").status_code == 422
    assert client.get("/nearest?lat=25.7").status_code == 422


def test_nearest_far_away_point_still_answers(client):
    r = client.get("/nearest?lat=0&lon=0")
    assert r.status_code == 200 and r.json()[0]["distance_m"] > 1_000_000


@pytest.mark.parametrize("apt", APARTMENTS)
def test_apartments_exist_and_are_marked_off_campus(client, apt):
    b = client.get(f"/buildings/{apt}").json()
    assert b["category"] == "off-campus"


def test_soccer_stadium_exists(client):
    assert client.get("/search?q=soccer").json()[0]["id"] == "SS"


def test_root_serves_the_page(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"] and "CampusPath" in r.text
