import osmnx as ox

ox.settings.log_console = True

# FIU Modesto A. Maidique Campus (MMC) center. Using coordinates avoids
# Nominatim failing to geocode the "MMC" address string.
CENTER = (25.7562, -80.3755)

G = ox.graph_from_point(CENTER, dist=1000, network_type="walk")
ox.save_graphml(G, filepath="data/campus.graphml")
print(f"Saved {len(G.nodes)} nodes, {len(G.edges)} edges")

G = ox.load_graphml("data/campus.graphml")
