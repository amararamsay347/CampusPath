"""Check every building pair for map problems. Run: python scripts/sanity_check.py

Reports (1) pairs with no walking route, (2) routes much longer than the straight line
(a walkway is probably missing from the map), (3) buildings far from any walkway, and
(4) routes that disagree with a second algorithm (A*), which would indicate a routing bug.
"""
import itertools, sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
warnings.filterwarnings("ignore")
import networkx as nx
from fastapi.testclient import TestClient
from backend.main import app, state, haversine, DETOUR_WARN, DETOUR_MIN_M, SNAP_WARN_M

with TestClient(app):
    G, B = state["G_in"], list(state["buildings"].values())
    print(f"Checking {len(B)} buildings, {len(B) * (len(B) - 1) // 2} pairs...")
    far = [b for b in B if b["snap_m"] > SNAP_WARN_M]
    unreachable, detours, mismatch = [], [], []
    for a in B:
        lens = nx.single_source_dijkstra_path_length(G, a["node"], weight="length")
        for b in B:
            if a["id"] >= b["id"]:
                continue
            m = lens.get(b["node"])
            if m is None:
                unreachable.append((a["id"], b["id"])); continue
            st = haversine(a["lat"], a["lon"], b["lat"], b["lon"])
            if st > 1 and m > DETOUR_MIN_M and m / st > DETOUR_WARN:
                detours.append((m / st, a["id"], b["id"], m, st))
    # independent algorithm must agree with Dijkstra (sampled)
    for a, b in itertools.islice(itertools.combinations(B, 2), 0, None, 40):
        try:
            d = nx.dijkstra_path_length(G, a["node"], b["node"], weight="length")
            h = lambda u, v: haversine(G.nodes[u]["y"], G.nodes[u]["x"], G.nodes[v]["y"], G.nodes[v]["x"]) * 0.99
            s = nx.astar_path_length(G, a["node"], b["node"], heuristic=h, weight="length")
        except nx.NetworkXNoPath:
            continue
        if abs(d - s) > 0.5:
            mismatch.append((a["id"], b["id"], d, s))

    print(f"\nBuildings > {SNAP_WARN_M} m from a walkway: {len(far)}")
    for b in far: print(f"  {b['id']:6} {b['snap_m']:6.0f} m  {b['name']}")
    print(f"\nPairs with no route: {len(unreachable)}")
    for a, b in unreachable[:20]: print(f"  {a} <-> {b}")
    print(f"\nPairs > {DETOUR_WARN}x straight-line (and > {DETOUR_MIN_M} m): {len(detours)}")
    for r, a, b, m, st in sorted(detours, reverse=True)[:20]: print(f"  {a:6} {b:6} {r:4.1f}x  {m:5.0f} m vs {st:5.0f} m")
    print(f"\nDijkstra vs A* disagreements (sampled): {len(mismatch)}")
    for x in mismatch: print("  ", x)
