from pathlib import Path
import numpy as np
import pandas as pd
import networkx as nx
import osmnx as ox

ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = ROOT / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

CAPACITY_BUFFER_MULTIPLIER = 1.35  # Ensures total hub capacity > total order weight
DENSITY_RADIUS_KM = 4.0

def main():
    deliveries = pd.read_csv(PROCESSED_DIR / "deliveries_150.csv")
    hubs = pd.read_csv(PROCESSED_DIR / "candidate_hubs.csv")
    G = ox.truncate.largest_component(ox.load_graphml(PROCESSED_DIR / "lagos_drive.graphml"), strongly=True)

    # Snap deliveries to road network
    deliveries["osm_node"] = ox.distance.nearest_nodes(
        G, X=deliveries["longitude"].to_numpy(), Y=deliveries["latitude"].to_numpy()
    )

    # Compute road-network distance (km) from each hub's Site A to all deliveries
    num_hubs = len(hubs)
    road_dist_matrix = np.zeros((len(deliveries), num_hubs))
    nearby_counts = []

    for h_idx, row in hubs.iterrows():
        lengths_m = nx.single_source_dijkstra_path_length(G, int(row["site_a_node"]), weight="length")
        dists_km = deliveries["osm_node"].map(lambda n: lengths_m.get(n, 999_000) / 1000.0).to_numpy()
        road_dist_matrix[:, h_idx] = dists_km
        nearby_counts.append(int((dists_km <= DENSITY_RADIUS_KM).sum()))

    hubs["nearby_customers"] = nearby_counts

    # Set total hub capacity comfortably above total order weight (~1.35x)
    total_order_weight = deliveries["weight_kg"].sum()
    target_total_cap = np.ceil((total_order_weight * CAPACITY_BUFFER_MULTIPLIER) / 50.0) * 50.0

    # Allocate higher weight caps to denser hubs, standard caps to others
    density_weights = hubs["nearby_customers"].to_numpy() + 10.0
    raw_caps = (density_weights / density_weights.sum()) * target_total_cap
    hubs["capacity_kg"] = np.ceil(raw_caps / 25.0) * 25.0  # Round up to neat 25 kg increments

    assert hubs["capacity_kg"].sum() > total_order_weight, "Total hub capacity must exceed total order weight."

    # Sort orders by weight DESCENDING (heavier orders get priority for nearest hub)
    deliveries["orig_idx"] = deliveries.index
    sorted_orders = deliveries.sort_values("weight_kg", ascending=False).copy()

    remaining_cap = hubs["capacity_kg"].to_numpy().copy()
    assigned_hub_ids = [""] * len(deliveries)
    assigned_road_km = np.zeros(len(deliveries))
    got_nearest_hub = [False] * len(deliveries)

    for _, order in sorted_orders.iterrows():
        i = int(order["orig_idx"])
        w = float(order["weight_kg"])
        ranked_hubs = np.argsort(road_dist_matrix[i])

        placed = False
        for rank, h_idx in enumerate(ranked_hubs):
            if remaining_cap[h_idx] >= w:
                remaining_cap[h_idx] -= w
                assigned_hub_ids[i] = hubs.loc[h_idx, "hub_id"]
                assigned_road_km[i] = round(road_dist_matrix[i, h_idx], 3)
                got_nearest_hub[i] = (rank == 0)
                placed = True
                break
        if not placed:
            raise RuntimeError(f"Order {order['delivery_id']} ({w} kg) could not fit in any hub.")

    deliveries["assigned_hub"] = assigned_hub_ids
    deliveries["hub_road_km"] = assigned_road_km
    deliveries["got_nearest_hub"] = got_nearest_hub
    deliveries.drop(columns=["orig_idx"]).to_csv(PROCESSED_DIR / "assigned_deliveries.csv", index=False)

    # Save hub utilization audit
    summary_rows = []
    for h_idx, h in hubs.iterrows():
        sub = deliveries[deliveries["assigned_hub"] == h["hub_id"]]
        load = sub["weight_kg"].sum()
        summary_rows.append({
            "hub_id": h["hub_id"],
            "assigned_orders": len(sub),
            "total_load_kg": round(load, 1),
            "capacity_kg": h["capacity_kg"],
            "utilization_pct": round((load / h["capacity_kg"]) * 100.0, 1),
            "avg_customer_dist_km": round(sub["hub_road_km"].mean(), 2),
        })

    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(OUTPUT_DIR / "hub_capacity_summary.csv", index=False)

    print(f"Phase 3 Complete | Total Order Weight: {total_order_weight:.1f} kg | Total Hub Capacity: {hubs['capacity_kg'].sum():.1f} kg")
    print(summary_df.to_string(index=False))

if __name__ == "__main__":
    main()