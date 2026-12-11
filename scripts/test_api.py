import warnings; warnings.filterwarnings("ignore")
from fastapi.testclient import TestClient
from backend.main import app

with TestClient(app) as c:
    for u in ["/health", "/campuses", "/buildings", "/buildings/gl",
              "/route?origin=GL&destination=GC", "/route?origin=GL&destination=XX"]:
        r = c.get(u); j = r.json()
        if isinstance(j, dict) and "path" in j:
            j["path"] = f"<{len(j['path'])} points>"
        print(r.status_code, u, str(j)[:250], flush=True)
