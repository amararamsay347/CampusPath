import json
from contextlib import asynccontextmanager
from pathlib import Path

import networkx as nx
import osmnx as ox
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
state = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    G = ox.load_graphml(ROOT / "data" / "campus.graphml")
    meta = json.loads((Path(__file__).parent / "buildings.json").read_text())
    buildings = {b["id"].upper(): b for b in meta["buildings"]}
    for b in buildings.values():  # snap each building to nearest walkable node
        b["node"] = int(ox.nearest_nodes(G, b["lon"], b["lat"]))
    state.update(G=G, campuses=meta["campuses"], buildings=buildings)
    yield


app = FastAPI(title="CampusPath API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"])


def public(b):
    return {k: v for k, v in b.items() if k != "node"}


def get_building(bid: str):
    b = state["buildings"].get(bid.upper())
    if not b:
        raise HTTPException(404, f"Unknown building '{bid}'")
    return b


@app.get("/health")
def health():
    return {"status": "ok", "nodes": len(state["G"].nodes), "edges": len(state["G"].edges)}


@app.get("/campuses")
def campuses():
    return state["campuses"]


@app.get("/buildings")
def buildings(campus: str | None = None):
    return [public(b) for b in state["buildings"].values() if campus in (None, b["campus"])]


@app.get("/search")
def search(q: str = Query(..., min_length=1)):
    q = q.lower()
    return [public(b) for b in state["buildings"].values() if q in b["name"].lower() or q in b["id"].lower()]


@app.get("/nearest")
def nearest(lat: float, lon: float, limit: int = Query(3, ge=1, le=20)):
    """Closest buildings to a point (straight-line, haversine)."""
    from math import asin, cos, radians, sin, sqrt

    def hav(b):
        dlat, dlon = radians(b["lat"] - lat), radians(b["lon"] - lon)
        a = sin(dlat / 2) ** 2 + cos(radians(lat)) * cos(radians(b["lat"])) * sin(dlon / 2) ** 2
        return 2 * 6371000 * asin(sqrt(a))

    ranked = sorted(state["buildings"].values(), key=hav)[:limit]
    return [{**public(b), "distance_m": round(hav(b), 1)} for b in ranked]


@app.get("/buildings/{id}")
def building(id: str):
    return public(get_building(id))


@app.get("/route")
def route(origin: str = Query(...), destination: str = Query(...)):
    G = state["G"]
    o, d = get_building(origin), get_building(destination)
    try:
        nodes = nx.shortest_path(G, o["node"], d["node"], weight="length")
    except nx.NetworkXNoPath:
        raise HTTPException(404, "No walking route found")
    meters = sum(min(e["length"] for e in G[u][v].values()) for u, v in zip(nodes, nodes[1:]))
    return {
        "origin": public(o),
        "destination": public(d),
        "distance_m": round(meters, 1),
        "walk_minutes": round(meters / 1.4 / 60, 1),  # ~1.4 m/s walking speed
        "path": [[G.nodes[n]["y"], G.nodes[n]["x"]] for n in nodes],  # [lat, lon]
    }


FRONTEND = ROOT / "frontend"


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(FRONTEND / "index.html")
