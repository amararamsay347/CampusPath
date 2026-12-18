import json
from math import asin, cos, radians, sin, sqrt
from contextlib import asynccontextmanager
from pathlib import Path

import networkx as nx
import osmnx as ox
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

WALK_MPS = 1.4  # walking speed in meters per second (~3.1 mph)
DETOUR_WARN = 2.0  # warn when a leg is more than 2x the straight-line distance...
DETOUR_MIN_M = 150  # ...and longer than this (short legs are naturally indirect)
SNAP_WARN_M = 50  # warn when a building is this far from its nearest walkway
OFF_CAMPUS_M = 1000  # /route_from rejects a start point this far from every mapped walkway


def haversine(lat1, lon1, lat2, lon2):
    a = sin(radians(lat2 - lat1) / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(a))


ROOT = Path(__file__).resolve().parent.parent
state = {}


APT_ENTRANCE_M = 60  # an apartment complex has several entrances: link it to every walkway node this close


def connect_complex(G, b):
    """Give an apartment its own node linked to all walkway nodes within APT_ENTRANCE_M (and always the nearest),
    so one badly placed nearest node (e.g. a footpath that only links out the long way round) can't distort routes."""
    near = [(haversine(b["lat"], b["lon"], d["y"], d["x"]), n) for n, d in G.nodes(data=True)]
    near = [(m, n) for m, n in near if m <= APT_ENTRANCE_M] or [min(near)]
    v = f"apt:{b['id']}"
    G.add_node(v, x=b["lon"], y=b["lat"])
    for m, n in near:
        G.add_edge(v, n, length=max(m, 1.0))
        G.add_edge(n, v, length=max(m, 1.0))
    b["node"] = v


@asynccontextmanager
async def lifespan(app: FastAPI):
    G = ox.load_graphml(ROOT / "data" / "campus.graphml")
    meta = json.loads((Path(__file__).parent / "buildings.json").read_text())
    buildings = {b["id"].upper(): b for b in meta["buildings"]}
    for b in buildings.values():  # snap each building to nearest walkable node
        b["node"] = int(ox.nearest_nodes(G, b["lon"], b["lat"]))
        n = G.nodes[b["node"]]
        b["snap_m"] = round(haversine(b["lat"], b["lon"], n["y"], n["x"]), 1)
    for b in buildings.values():
        if b.get("category") == "off-campus":
            connect_complex(G, b)
    G_in = G.copy()  # same walkway graph plus walk-through-building shortcuts
    sc = Path(__file__).parent / "shortcuts.json"
    for e in json.loads(sc.read_text()) if sc.exists() else []:
        for u, v in ((e["a"], e["b"]), (e["b"], e["a"])):
            G_in.add_edge(u, v, length=e["length"], through=e["building"])
    state.update(G_in=G_in, G=G, campuses=meta["campuses"], buildings=buildings)
    yield


app = FastAPI(title="CampusPath API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"])


def public(b):
    return {k: v for k, v in b.items() if k not in ("node", "snap_m")}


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
    def hav(b):
        return haversine(lat, lon, b["lat"], b["lon"])

    ranked = sorted(state["buildings"].values(), key=hav)[:limit]
    return [{**public(b), "distance_m": round(hav(b), 1)} for b in ranked]


@app.get("/buildings/{id}")
def building(id: str):
    return public(get_building(id))


def walk(G, o, d):
    nodes = nx.shortest_path(G, o, d, weight="length")
    meters, legs = 0.0, []
    for i, (u, v) in enumerate(zip(nodes, nodes[1:])):
        e = min(G[u][v].values(), key=lambda x: x["length"])
        meters += e["length"]
        if e.get("through"):
            legs.append({"building": e["through"], "from": i, "to": i + 1})
    return nodes, meters, legs


def summary(meters):
    return {"distance_m": round(meters, 1), "walk_minutes": round(meters / WALK_MPS / 60, 1)}  


@app.get("/route")
def route(origin: str = Query(...), destination: str = Query(...), indoor: bool = True):
    """Fastest walk. indoor=true allows cutting through buildings (see scripts/build_shortcuts.py)."""
    o, d = get_building(origin), get_building(destination)
    try:
        outdoor_nodes, outdoor_m, _ = walk(state["G"], o["node"], d["node"])
        nodes, meters, legs = walk(state["G_in"], o["node"], d["node"]) if indoor else (outdoor_nodes, outdoor_m, [])
    except nx.NetworkXNoPath:
        raise HTTPException(404, "No walking route found")
    G = state["G_in"]
    return {
        "origin": public(o),
        "destination": public(d),
        **summary(meters),
        "through_buildings": [state["buildings"][l["building"]]["name"] for l in legs],
        "indoor_legs": legs,  # indices into path: segment path[from]->path[to] is inside a building
        "outdoor_only": summary(outdoor_m),
        "minutes_saved": round((outdoor_m - meters) / WALK_MPS / 60, 1),
        "path": [[G.nodes[n]["y"], G.nodes[n]["x"]] for n in nodes],  # [lat, lon]
    }


def snap_user_point(lat, lon):
    """Join a raw GPS point to the nearest mapped walkway node. Returns (gap_m, node).
    422 if it is more than OFF_CAMPUS_M from every walkway (the user isn't on campus)."""
    snap_m, node = min((haversine(lat, lon, a["y"], a["x"]), n) for n, a in state["G"].nodes(data=True) if not isinstance(n, str))
    if snap_m > OFF_CAMPUS_M:
        raise HTTPException(422, f"You appear to be {snap_m / 1000:.1f} km from the mapped campus walkways")
    return snap_m, node


@app.get("/route_from")
def route_from(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180),
               destination: str = Query(...), indoor: bool = True):
    """Fastest walk from an arbitrary point (e.g. the user's GPS fix) to a building.
    The point is joined to the nearest mapped walkway; that gap is counted in the distance.
    422 if the point is more than OFF_CAMPUS_M from any walkway (the user isn't on campus)."""
    d = get_building(destination)
    G0 = state["G"]
    snap_m, start = snap_user_point(lat, lon)
    try:
        nodes, meters, legs = walk(state["G_in"] if indoor else G0, start, d["node"])
    except nx.NetworkXNoPath:
        raise HTTPException(404, "No walking route found")
    G = state["G_in"]
    meters += snap_m
    return {
        "destination": public(d),
        **summary(meters),
        "snap_m": round(snap_m, 1),
        "through_buildings": [state["buildings"][l["building"]]["name"] for l in legs],
        # path[0] is the user's own point, so walkway indices shift by one
        "indoor_legs": [{**l, "from": l["from"] + 1, "to": l["to"] + 1} for l in legs],
        "path": [[lat, lon]] + [[G.nodes[n]["y"], G.nodes[n]["x"]] for n in nodes],
    }


def best_order(G, bs):
    """Reorder the middle stops (start and end stay fixed) for the shortest total walk.
    Held-Karp DP over pairwise walking distances. Returns (new_order, original_m, optimized_m)."""
    n = len(bs)
    inf = float("inf")
    d = []
    for a in bs:
        lens = nx.single_source_dijkstra_path_length(G, a["node"], weight="length")
        d.append([lens.get(b["node"], inf) for b in bs])
    k = n - 2
    orig = sum(d[i][i + 1] for i in range(n - 1))
    if k < 2:
        return list(range(n)), orig, orig
    last = n - 1
    dp = {(1 << j, j): (d[0][j + 1], None) for j in range(k)}
    for mask in range(1, 1 << k):
        for j in range(k):
            if (mask, j) not in dp:
                continue
            cost = dp[(mask, j)][0]
            for t in range(k):
                if mask & (1 << t):
                    continue
                key = (mask | (1 << t), t)
                c = cost + d[j + 1][t + 1]
                if key not in dp or c < dp[key][0]:
                    dp[key] = (c, j)
    full = (1 << k) - 1
    j = min(range(k), key=lambda j: dp[(full, j)][0] + d[j + 1][last])
    total = dp[(full, j)][0] + d[j + 1][last]
    order, mask = [], full
    while j is not None:
        order.append(j + 1)
        mask, j = mask ^ (1 << j), dp[(mask, j)][1]
    return [0] + order[::-1] + [last], orig, total


def leg_warnings(a, b, meters, straight):
    """Sanity checks: flag legs that are suspiciously indirect or start/end far from a walkway."""
    out = []
    if straight > 1 and meters > DETOUR_MIN_M and meters / straight > DETOUR_WARN:
        out.append(f"{a['id']} → {b['id']} is {meters / straight:.1f}x the straight-line distance "
                   f"({round(meters)} m vs {round(straight)} m): a walkway may be missing from the map.")
    for x in (a, b):
        if x["snap_m"] > SNAP_WARN_M:
            out.append(f"{x['id']} is {round(x['snap_m'])} m from the nearest mapped walkway, so its start/end point is approximate.")
    return out


@app.get("/trip")
def trip(stops: str = Query(..., description="Comma-separated building ids in visit order, e.g. PG3,MANGO,GL"),
         indoor: bool = True, optimize: bool = False,
         from_lat: float | None = Query(None, ge=-90, le=90), from_lon: float | None = Query(None, ge=-180, le=180)):
    """Multi-stop walk: start -> stop(s) -> end, visited in the order given.
    optimize=true keeps the first and last stop fixed and reorders the ones in between for the shortest walk.
    With from_lat/from_lon the walk starts at that point (e.g. the user's GPS fix) and `stops` are only the places to visit."""
    ids = [s.strip() for s in stops.split(",") if s.strip()]
    if (from_lat is None) != (from_lon is None):
        raise HTTPException(422, "Give both from_lat and from_lon")
    gps = from_lat is not None
    if len(ids) < (1 if gps else 2):
        raise HTTPException(422, "Give at least one destination" if gps else "Give at least two stops (start and end)")
    if len(ids) + gps > 12:
        raise HTTPException(422, "At most 12 stops")
    bs = [get_building(i) for i in ids]
    snap_m = 0.0
    if gps:
        snap_m, node = snap_user_point(from_lat, from_lon)
        me = {"id": "YOU", "name": "Your location", "lat": from_lat, "lon": from_lon, "node": node, "snap_m": 0}
        bs = [me] + bs
    G = state["G_in"]
    optimized, saved_min = False, 0.0
    if optimize and len(bs) > 3:
        order, before, after = best_order(G if indoor else state["G"], bs)
        if after == float("inf"):
            raise HTTPException(404, "No walking route found between two of the stops")
        optimized, saved_min = True, round((before - after) / WALK_MPS / 60, 1)
        bs = [bs[i] for i in order]
    path, indoor_legs, through, legs = [], [], [], []
    total_m = outdoor_total_m = 0.0
    warnings = []
    try:
        for a, b in zip(bs, bs[1:]):
            out_nodes, out_m, _ = walk(state["G"], a["node"], b["node"])
            nodes, m, il = walk(G, a["node"], b["node"]) if indoor else (out_nodes, out_m, [])
            offset = len(path) - 1 if path else 0  # legs share their junction point
            path += [[G.nodes[n]["y"], G.nodes[n]["x"]] for n in (nodes[1:] if path else nodes)]
            indoor_legs += [{**l, "from": l["from"] + offset, "to": l["to"] + offset} for l in il]
            through += [state["buildings"][l["building"]]["name"] for l in il]
            straight = haversine(a["lat"], a["lon"], b["lat"], b["lon"])
            ratio = round(m / straight, 2) if straight > 1 else None
            if gps and a is bs[0]:  # the gap between the user's point and the walkway counts towards the first leg
                m += snap_m
                out_m += snap_m
            legs.append({"from": public(a), "to": public(b), **summary(m), "straight_m": round(straight, 1),
                         "detour_ratio": ratio, "path_index_end": len(path) - 1})
            warnings += leg_warnings(a, b, m, straight)
            total_m += m
            outdoor_total_m += out_m
    except nx.NetworkXNoPath:
        raise HTTPException(404, "No walking route found between two of the stops")
    if gps:  # path starts at the user's own point, so every path index shifts by one
        path = [[from_lat, from_lon]] + path
        indoor_legs = [{**l, "from": l["from"] + 1, "to": l["to"] + 1} for l in indoor_legs]
        legs = [{**l, "path_index_end": l["path_index_end"] + 1} for l in legs]
    return {
        "stops": [public(b) for b in bs],
        "optimized": optimized,
        "optimize_saved_minutes": saved_min,
        "legs": legs,
        "warnings": list(dict.fromkeys(warnings)),
        **summary(total_m),
        "through_buildings": through,
        "indoor_legs": indoor_legs,
        "outdoor_only": summary(outdoor_total_m),
        "minutes_saved": round((outdoor_total_m - total_m) / WALK_MPS / 60, 1),
        "path": path,
    }


FRONTEND = ROOT / "frontend"


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(FRONTEND / "index.html")
