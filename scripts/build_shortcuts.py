"""Find walk-through-building shortcuts and save them to backend/shortcuts.json.

For each building in the ALLOW list, look for pairs of walkway nodes near its
footprint whose straight line lies inside the footprint and that is much shorter
than the outdoor path. Run: python scripts/build_shortcuts.py
"""
import itertools, json, warnings
from pathlib import Path

import networkx as nx
import osmnx as ox
from shapely.geometry import Point

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
# Buildings assumed open to the public / students. Edit to match reality.
ALLOW = {"GC", "GL", "PC", "DM", "CASE", "RB", "CBC", "WRC", "VH", "RDB", "ZEB", "CP", "OE",
         "AHC1", "AHC2", "AHC3", "AHC4", "AHC5", "PCA", "SASC", "MARC", "SS"}
INDOOR_FACTOR = 1.25   # indoor walking is slower than outdoors (doors, crowds)
NEAR = 12              # meters: node counts as an entrance if this close to the footprint
MIN_SAVING = 40        # meters of equivalent walking that a shortcut must save

G = ox.load_graphml(ROOT / "data" / "campus.graphml")
Gp = ox.project_graph(G, to_crs="EPSG:32617")
feats = ox.features_from_point((25.7562, -80.3755), tags={"building": True}, dist=1400)
feats = feats[feats.geometry.type.isin(["Polygon", "MultiPolygon"])].to_crs("EPSG:32617")
blds = json.loads((ROOT / "backend" / "buildings.json").read_text(encoding="utf-8"))["buildings"]
pts = {b["id"]: ox.projection.project_geometry(Point(b["lon"], b["lat"]), to_crs="EPSG:32617")[0]
       for b in blds if b["id"] in ALLOW}

out = []
for bid, pt in pts.items():
    hit = feats[feats.contains(pt)]
    if hit.empty:
        print("no footprint for", bid); continue
    poly = hit.geometry.union_all().buffer(2)
    near = [n for n, d in Gp.nodes(data=True) if poly.distance(Point(d["x"], d["y"])) <= NEAR]
    for a, b in itertools.combinations(near, 2):
        pa, pb = Point(Gp.nodes[a]["x"], Gp.nodes[a]["y"]), Point(Gp.nodes[b]["x"], Gp.nodes[b]["y"])
        from shapely.geometry import LineString
        line = LineString([pa, pb])
        inside = line.intersection(poly).length
        straight = line.length
        if straight < 25 or inside < 0.8 * straight:
            continue
        try:
            outdoor = nx.shortest_path_length(G, a, b, weight="length")
        except nx.NetworkXNoPath:
            continue
        indoor = straight * INDOOR_FACTOR
        if outdoor - indoor >= MIN_SAVING and outdoor > 1.3 * indoor:
            out.append({"building": bid, "a": int(a), "b": int(b), "length": round(indoor, 1),
                        "outdoor": round(outdoor, 1)})
    print(bid, "near nodes:", len(near), "shortcuts so far:", len(out), flush=True)

(ROOT / "backend" / "shortcuts.json").write_text(json.dumps(out, indent=1))
print("saved", len(out))
