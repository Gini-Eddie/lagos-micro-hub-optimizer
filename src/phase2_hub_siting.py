from pathlib import Path
import numpy as np
import pandas as pd
import networkx as nx
import osmnx as ox
import matplotlib.pyplot as plt
from sklearn.cluster import KMeans

ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = ROOT / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

GRAPH_PATH = PROCESSED_DIR / "lagos_drive.graphml"
RANDOM_SEED = 42

def haversine_vec(lat1, lon1, lat2_arr, lon2_arr):
    r = 6371.0
    dlat = np.radians(lat2_arr - lat1)
    dlon = np.radians(lon2_arr - lon1)
    a = (
        np.sin(dlat / 2.0) ** 2
        + np.cos(np.radians(lat1)) * np.cos(np.radians(lat2_arr)) * np.sin(dlon / 2.0) ** 2
    )
    return 2.0 * r * np.arcsin(np.sqrt(a))

def main():
    deliveries = pd.read_csv(PROCESSED_DIR / "deliveries_150.csv")
    coords = deliveries[["latitude", "longitude"]].to_numpy()
    weights = deliveries["weight_kg"].to_numpy()

    # 1. Elbow Method across K = 2..8
    k_values = list(range(2, 9))
    inertias = []
    for k in k_values:
        km = KMeans(n_clusters=k, n_init=10, random_state=RANDOM_SEED)
        km.fit(coords, sample_weight=weights)
        inertias.append(km.inertia_)

    p1 = np.array([k_values[0], inertias[0]])
    p2 = np.array([k_values[-1], inertias[-1]])
    line_vec = p2 - p1
    line_len = np.linalg.norm(line_vec)

    perpendicular_dists = []
    for k, iner in zip(k_values, inertias):
        point_vec = p1 - np.array([k, iner])
        cross_2d = np.abs(line_vec[0] * point_vec[1] - line_vec[1] * point_vec[0])
        perpendicular_dists.append(cross_2d / line_len)

    optimal_k = k_values[int(np.argmax(perpendicular_dists))]

    plt.figure(figsize=(7, 4))
    plt.plot(k_values, inertias, marker="o", linewidth=2)
    plt.axvline(optimal_k, color="red", linestyle="--", label=f"Optimal Elbow (K={optimal_k})")
    plt.title("Elbow Method: Optimal Lagos Micro-Hub Count")
    plt.xlabel("Number of Hubs (K)")
    plt.ylabel("Weight-Adjusted Inertia")
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(OUTPUT_DIR / "elbow_curve.png", dpi=150)
    plt.close()

    # 2. Fit final K-Means
    km_final = KMeans(n_clusters=optimal_k, n_init=15, random_state=RANDOM_SEED)
    km_final.fit(coords, sample_weight=weights)
    centroids = km_final.cluster_centers_

    # 3. Load local Lagos road network (auto-recovering if cached file is 0 bytes/corrupted)
    existing_ali_graph = (
            ROOT.parents[1]
            / "Project-2-African-Logistics-Intelligence"
            / "african-logistics-intelligence-start"
            / "data"
            / "processed"
            / "phase5_network"
            / "osm_road_network.graphml"
    )

    G = None
    if GRAPH_PATH.exists() and GRAPH_PATH.stat().st_size > 0:
        try:
            print(f"Loading cached road network from {GRAPH_PATH}...")
            G = ox.load_graphml(GRAPH_PATH)
        except Exception as err:
            print(f"Cached graph unreadable ({err}); rebuilding...")
            GRAPH_PATH.unlink(missing_ok=True)

    if G is None:
        if existing_ali_graph.exists() and existing_ali_graph.stat().st_size > 0:
            print("Copying existing Lagos road network from ALI project and caching locally...")
            G = ox.load_graphml(existing_ali_graph)
            ox.save_graphml(G, GRAPH_PATH)
        else:
            print("Downloading Lagos drivable road network via bounding box...")
            ox.settings.requests_timeout = 180
            pad = 0.03
            bbox = (
                float(deliveries["longitude"].min() - pad),
                float(deliveries["latitude"].min() - pad),
                float(deliveries["longitude"].max() + pad),
                float(deliveries["latitude"].max() + pad),
            )
            G = ox.graph_from_bbox(bbox=bbox, network_type="drive")
            ox.save_graphml(G, GRAPH_PATH)

    # Filter to largest strongly connected road network and extract node coordinates
    G = ox.truncate.largest_component(G, strongly=True)
    node_ids = np.array(list(G.nodes))
    node_lats = np.array([float(G.nodes[n]["y"]) for n in node_ids])
    node_lons = np.array([float(G.nodes[n]["x"]) for n in node_ids])

    # 4. Select best two road-connected locations closest to each centroid
    used_nodes = set()
    hub_records = []

    for cid, (c_lat, c_lon) in enumerate(centroids):
        dists_to_c = haversine_vec(c_lat, c_lon, node_lats, node_lons)
        sorted_indices = np.argsort(dists_to_c)

        # Site A: Closest unused road node to centroid
        idx_a = next(i for i in sorted_indices if node_ids[i] not in used_nodes)
        node_a = node_ids[idx_a]
        used_nodes.add(node_a)

        # Site B: Second closest distinct road node at least 400m away from Site A
        dists_from_a = haversine_vec(node_lats[idx_a], node_lons[idx_a], node_lats, node_lons)
        idx_b = next(
            i for i in sorted_indices
            if node_ids[i] not in used_nodes and dists_from_a[i] >= 0.40
        )
        node_b = node_ids[idx_b]
        used_nodes.add(node_b)

        hub_records.append({
            "hub_id": f"HUB_{cid + 1}",
            "cluster_id": cid,
            "centroid_lat": round(c_lat, 6),
            "centroid_lon": round(c_lon, 6),
            "site_a_node": node_a,
            "site_a_lat": node_lats[idx_a],
            "site_a_lon": node_lons[idx_a],
            "site_a_dist_to_centroid_km": round(dists_to_c[idx_a], 3),
            "site_b_node": node_b,
            "site_b_lat": node_lats[idx_b],
            "site_b_lon": node_lons[idx_b],
            "site_b_dist_to_centroid_km": round(dists_to_c[idx_b], 3),
        })

    hubs_df = pd.DataFrame(hub_records)
    hubs_df.to_csv(PROCESSED_DIR / "candidate_hubs.csv", index=False)

    print(f"Phase 2 Complete: Selected K = {optimal_k} hubs with 2 road-connected sites each.")
    print(hubs_df[["hub_id", "site_a_lat", "site_a_lon", "site_b_lat", "site_b_lon"]].to_string(index=False))

if __name__ == "__main__":
    main()