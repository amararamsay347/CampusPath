import sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
warnings.filterwarnings("ignore")
from fastapi.testclient import TestClient
from backend.main import app

with TestClient(app) as c:
    assert c.get("/health").json()["status"] == "ok"
    assert len(c.get("/buildings").json()) >= 93
    assert c.get("/buildings/gl").status_code == 200
    assert c.get("/search?q=library").json()[0]["id"] == "GL"
    assert c.get("/nearest?lat=25.75717&lon=-80.37386").json()[0]["id"] == "GL"
    r = c.get("/route?origin=GL&destination=GC")
    assert r.status_code == 200 and r.json()["distance_m"] > 0 and len(r.json()["path"]) > 1
    assert c.get("/route?origin=GL&destination=XX").status_code == 404
    t = c.get("/trip?stops=PG3,MANGO,GL").json()
    assert len(t["legs"]) == 2 and len(t["stops"]) == 3 and len(t["path"]) > 2
    assert abs(t["distance_m"] - sum(l["distance_m"] for l in t["legs"])) < 0.2
    assert c.get("/trip?stops=GL").status_code == 422
    assert c.get("/trip?stops=GL,XX").status_code == 404
    # optimizer: start/end fixed, never worse than the given order
    ids = "PG3,GL,MANGO,GC,SASC"
    a, b = c.get(f"/trip?stops={ids}").json(), c.get(f"/trip?stops={ids}&optimize=true").json()
    assert b["optimized"] and b["stops"][0]["id"] == "PG3" and b["stops"][-1]["id"] == "SASC"
    assert sorted(x["id"] for x in b["stops"]) == sorted(ids.split(","))
    assert b["distance_m"] <= a["distance_m"] + 0.2
    # off-campus apartments are routable
    for apt in ("LAPIS", "TERRAZUL", "109T", "ONE", "IDENT", "4SC"):
        r = c.get(f"/trip?stops={apt},GL").json()
        assert r["distance_m"] > 0, apt
    assert c.get("/buildings").json() and any(b.get("category") == "off-campus" for b in c.get("/buildings").json())
    assert c.get("/").status_code == 200
    print("All tests passed")
