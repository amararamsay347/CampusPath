import itertools

import pytest

from conftest import APARTMENTS


def trip(client, stops, **params):
    q = "&".join(f"{k}={str(v).lower()}" for k, v in params.items())
    return client.get(f"/trip?stops={stops}" + (f"&{q}" if q else ""))


# ---------- happy paths ----------
def test_three_stop_trip(client):
    r = trip(client, "PG3,MANGO,GL")
    assert r.status_code == 200
    j = r.json()
    assert [s["id"] for s in j["stops"]] == ["PG3", "MANGO", "GL"]
    assert len(j["legs"]) == 2 and j["optimized"] is False


def test_two_stop_trip_matches_route(client):
    t = trip(client, "GL,GC").json()
    r = client.get("/route?origin=GL&destination=GC").json()
    assert t["distance_m"] == pytest.approx(r["distance_m"], abs=0.2)


def test_total_equals_sum_of_legs(client):
    j = trip(client, "PG3,MANGO,GL,GC").json()
    assert j["distance_m"] == pytest.approx(sum(l["distance_m"] for l in j["legs"]), abs=0.2)


def test_stops_are_visited_in_the_order_given(client):
    j = trip(client, "GL,PG3,GC").json()
    assert [s["id"] for s in j["stops"]] == ["GL", "PG3", "GC"]
    assert [(l["from"]["id"], l["to"]["id"]) for l in j["legs"]] == [("GL", "PG3"), ("PG3", "GC")]


def test_path_is_continuous_across_legs(client):
    j = trip(client, "PG3,MANGO,GL").json()
    path = j["path"]
    assert len(path) > 3
    for a, b in zip(path, path[1:]):  # no teleporting: consecutive points are close
        assert abs(a[0] - b[0]) < 0.01 and abs(a[1] - b[1]) < 0.01
    assert j["legs"][-1]["path_index_end"] == len(path) - 1


def test_path_starts_and_ends_near_the_first_and_last_stop(client):
    j = trip(client, "PG3,MANGO,GL").json()
    s0, sn = j["stops"][0], j["stops"][-1]
    assert abs(j["path"][0][0] - s0["lat"]) < 0.002 and abs(j["path"][-1][1] - sn["lon"]) < 0.002


def test_leg_fields(client):
    for l in trip(client, "PG3,MANGO,GL").json()["legs"]:
        assert l["straight_m"] > 0 and l["distance_m"] >= l["straight_m"] * 0.99
        assert l["detour_ratio"] == pytest.approx(l["distance_m"] / l["straight_m"], rel=0.02)


def test_ids_are_case_insensitive_and_whitespace_tolerant(client):
    a = trip(client, "pg3, mango ,gl").json()
    b = trip(client, "PG3,MANGO,GL").json()
    assert a["distance_m"] == b["distance_m"]


def test_indoor_false_is_not_shorter(client):
    on = trip(client, "PG3,MANGO,GL", indoor=True).json()
    off = trip(client, "PG3,MANGO,GL", indoor=False).json()
    assert on["distance_m"] <= off["distance_m"] + 0.1
    assert off["through_buildings"] == [] and off["indoor_legs"] == []


def test_indoor_leg_indices_are_offset_into_the_full_path(client):
    j = trip(client, "PG3,GL,GC,SASC", indoor=True).json()
    for leg in j["indoor_legs"]:
        assert 0 <= leg["from"] < leg["to"] < len(j["path"])


# ---------- validation / edge cases ----------
def test_needs_two_stops(client):
    assert trip(client, "GL").status_code == 422
    assert trip(client, "GL,").status_code == 422
    assert client.get("/trip?stops=").status_code == 422
    assert client.get("/trip?stops=,,,").status_code == 422
    assert client.get("/trip").status_code == 422


def test_too_many_stops(client):
    ids = ",".join(["GL"] * 12)
    assert trip(client, ids).status_code == 200  # exactly the limit
    assert trip(client, ids + ",GC").status_code == 422


def test_unknown_stop_anywhere_is_404(client):
    assert trip(client, "XX,GL").status_code == 404
    assert trip(client, "GL,XX,GC").status_code == 404
    assert trip(client, "GL,GC,XX").status_code == 404


def test_same_place_twice_is_a_zero_length_trip(client):
    j = trip(client, "GL,GL").json()
    assert j["distance_m"] == 0 and j["legs"][0]["detour_ratio"] is None


def test_returning_to_start_is_allowed(client):
    j = trip(client, "GL,GC,GL").json()
    assert [s["id"] for s in j["stops"]] == ["GL", "GC", "GL"]
    assert j["legs"][0]["distance_m"] == pytest.approx(j["legs"][1]["distance_m"], rel=0.05)


def test_repeated_stop_in_the_middle(client):
    assert trip(client, "GL,GC,GC,PG3").status_code == 200


# ---------- optimizer ----------
def test_optimize_with_too_few_stops_changes_nothing(client):
    for stops in ("GL,GC", "PG3,MANGO,GL"):
        j = trip(client, stops, optimize=True).json()
        assert j["optimized"] is False and [s["id"] for s in j["stops"]] == stops.split(",")


def test_optimize_keeps_first_and_last_and_all_stops(client):
    ids = ["PG3", "GL", "MANGO", "GC", "SASC"]
    j = trip(client, ",".join(ids), optimize=True).json()
    got = [s["id"] for s in j["stops"]]
    assert j["optimized"] and got[0] == "PG3" and got[-1] == "SASC" and sorted(got) == sorted(ids)


def test_optimize_is_never_worse_and_reports_the_saving(client):
    ids = "PG3,GL,MANGO,GC,SASC"
    given, opt = trip(client, ids).json(), trip(client, ids, optimize=True).json()
    assert opt["distance_m"] <= given["distance_m"] + 0.2
    assert opt["optimize_saved_minutes"] >= 0
    assert opt["optimize_saved_minutes"] == pytest.approx((given["distance_m"] - opt["distance_m"]) / 1.4 / 60, abs=0.15)


def test_optimize_is_idempotent(client):
    first = trip(client, "PG3,GL,MANGO,GC,SASC", optimize=True).json()
    again = trip(client, ",".join(s["id"] for s in first["stops"]), optimize=True).json()
    assert again["distance_m"] == pytest.approx(first["distance_m"], abs=0.2)
    assert again["optimize_saved_minutes"] == 0


def test_optimize_matches_brute_force(client):
    ids = ["PG3", "GL", "MANGO", "GC", "SASC"]
    s, e, mid = ids[0], ids[-1], ids[1:-1]
    best = min(trip(client, ",".join([s, *p, e])).json()["distance_m"] for p in itertools.permutations(mid))
    assert trip(client, ",".join(ids), optimize=True).json()["distance_m"] == pytest.approx(best, abs=0.2)


def test_optimize_independent_of_input_order_of_middle_stops(client):
    a = trip(client, "PG3,GL,MANGO,GC,SASC", optimize=True).json()["distance_m"]
    b = trip(client, "PG3,GC,GL,MANGO,SASC", optimize=True).json()["distance_m"]
    assert a == pytest.approx(b, abs=0.2)


def test_optimize_with_duplicate_middle_stops(client):
    j = trip(client, "PG3,GL,GL,MANGO,SASC", optimize=True).json()
    assert sorted(s["id"] for s in j["stops"]) == sorted(["PG3", "GL", "GL", "MANGO", "SASC"])


def test_optimize_with_ten_middle_stops_is_fast_enough(client):
    mids = ["GL", "GC", "PC", "AHC1", "AHC2", "MANGO", "SASC", "CP", "OE", "RB"]
    r = trip(client, ",".join(["PG3", *mids, "DM"]), optimize=True)
    assert r.status_code == 200 and r.json()["optimized"]


# ---------- off-campus apartments ----------
@pytest.mark.parametrize("apt", APARTMENTS)
def test_apartment_to_campus_and_back(client, apt):
    there = trip(client, f"{apt},GL").json()
    back = trip(client, f"GL,{apt}").json()
    assert 0 < there["walk_minutes"] < 30
    assert there["distance_m"] == pytest.approx(back["distance_m"], rel=0.03)


def test_apartment_pairs_across_the_street_are_close(client):
    j = trip(client, "ONE,109T").json()  # ~70 m apart; regression for the bad-snap bug
    assert j["walk_minutes"] < 5


def test_multi_stop_trip_from_apartment(client):
    j = trip(client, "LAPIS,MANGO,GL,PG3", optimize=True).json()
    assert j["stops"][0]["id"] == "LAPIS" and j["stops"][-1]["id"] == "PG3"


# ---------- sanity-check warnings ----------
def test_warnings_is_a_list_of_strings_without_duplicates(client):
    w = trip(client, "PG3,SS,GL,SS").json()["warnings"]
    assert isinstance(w, list) and all(isinstance(x, str) for x in w) and len(w) == len(set(w))


def test_far_from_walkway_building_triggers_a_warning(client):
    assert any("approximate" in w for w in trip(client, "GL,SS").json()["warnings"])


def test_clean_core_route_has_no_warnings(client):
    assert trip(client, "GL,GC").json()["warnings"] == []
