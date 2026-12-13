import sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
warnings.filterwarnings("ignore")
from fastapi.testclient import TestClient
from backend.main import app

with TestClient(app) as c:
    assert c.get("/health").json()["status"] == "ok"
    assert len(c.get("/buildings").json()) >= 70
    assert c.get("/buildings/gl").status_code == 200
    assert c.get("/search?q=library").json()[0]["id"] == "GL"
    assert c.get("/nearest?lat=25.75717&lon=-80.37386").json()[0]["id"] == "GL"
    r = c.get("/route?origin=GL&destination=GC")
    assert r.status_code == 200 and r.json()["distance_m"] > 0 and len(r.json()["path"]) > 1
    assert c.get("/route?origin=GL&destination=XX").status_code == 404
    assert c.get("/").status_code == 200
    print("All tests passed")
