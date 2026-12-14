from pathlib import Path
import numpy as np
import pandas as pd
import networkx as nx
import osmnx as ox
import folium

ROOT = Path(__file__).resolve().parents[1]
DATA_RAW = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = ROOT / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

LINEHAUL_SPEED_KMH = 28.0
HUB_HANDOFF_MIN = 15.0  # Unloading/sorting buffer per hub stop

def main():
    depot = pd.read_csv(DATA_RAW / "depot.csv").iloc[0]
    depot_lat = float(depot.get("latitude", 6.4483))
    depot_lon = float(depot.get("longitude", 3.3590))
    depot_name = str(depot.get("depot_name", "Apapa Central Depot"))

    riders = pd.read_csv(DATA_RAW / "riders.csv")
    if "available" in riders.columns:
        active_riders = riders[riders["available"] == True].reset_index(drop=True)
    else:
        active_riders = riders.head(5).reset_index(drop=True)

    hubs = pd.read_csv(PROCESSED_DIR / "candidate_hubs.csv")
    deliveries = pd.read_csv(PROCESSED_DIR / "assigned_deliveries.csv")
    G = ox.truncate.largest_component(ox.load_graphml(PROCESSED_DIR / "lagos_drive.graphml"), strongly=True)

    depot_node = ox.distance.nearest_nodes(G, X=depot_lon, Y=depot_lat)
    apapa_paths_m = nx.single_source_dijkstra_path_length(G, depot_node, weight="length")

    # Baseline centralized distance (Apapa -> every customer directly)
    deliveries["apapa_direct_km"] = deliveries["osm_node"].map(
        lambda n: round(apapa_paths_m.get(int(n), 0) / 1000.0, 2)
    )

    # Calculate driver linehaul distance and time (Apapa -> each Micro-Hub)
    linehaul_rows = []
    for idx, h in hubs.iterrows():
        dist_km = apapa_paths_m.get(int(h["site_a_node"]), 0) / 1000.0
        drive_min = (dist_km / LINEHAUL_SPEED_KMH) * 60.0
        total_min = drive_min + HUB_HANDOFF_MIN
        rider_id = active_riders.loc[idx % len(active_riders), "rider_id"]

        linehaul_rows.append({
            "hub_id": h["hub_id"],
            "assigned_driver": rider_id,
            "apapa_to_hub_km": round(dist_km, 2),
            "drive_time_min": round(drive_min, 1),
            "total_turnaround_min": round(total_min, 1),
        })

    linehaul_df = pd.DataFrame(linehaul_rows)
    linehaul_df.to_csv(OUTPUT_DIR / "driver_linehaul_schedule.csv", index=False)

    # --- MAP 1: Legacy Centralized Apapa Network ---
    m1 = folium.Map(location=[6.51, 3.37], zoom_start=11, tiles="CartoDB positron")
    folium.Marker(
        [depot_lat, depot_lon],
        popup=f"<b>{depot_name}</b><br>Centralized Dispatch ({len(deliveries)} orders)",
        icon=folium.Icon(color="black", icon="home", prefix="fa"),
    ).add_to(m1)

    for _, row in deliveries.iterrows():
        folium.PolyLine(
            [[depot_lat, depot_lon], [row["latitude"], row["longitude"]]],
            color="#d9534f", weight=1.0, opacity=0.35
        ).add_to(m1)
        folium.CircleMarker(
            [row["latitude"], row["longitude"]],
            radius=3.5, color="#d9534f", fill=True, fill_opacity=0.75,
            popup=f"{row['delivery_id']} ({row['weight_kg']} kg) | Apapa Dist: {row['apapa_direct_km']} km"
        ).add_to(m1)

    m1.save(OUTPUT_DIR / "map1_apapa_centralized.html")

    # --- MAP 2: Decentralized Micro-Hub Network ---
    palette = ["#e6194b", "#3cb44b", "#4363d8", "#f58231", "#911eb4", "#42d4f4"]
    m2 = folium.Map(location=[6.51, 3.37], zoom_start=11, tiles="CartoDB positron")

    folium.Marker(
        [depot_lat, depot_lon],
        popup=f"<b>{depot_name}</b><br>Bulk Linehaul Origin",
        icon=folium.Icon(color="black", icon="warehouse", prefix="fa"),
    ).add_to(m2)

    hubs_merged = hubs.merge(linehaul_df, on="hub_id")
    for idx, h in hubs_merged.iterrows():
        color = palette[idx % len(palette)]
        sub = deliveries[deliveries["assigned_hub"] == h["hub_id"]]

        # Linehaul route from Apapa Depot -> Micro-Hub Site A
        folium.PolyLine(
            [[depot_lat, depot_lon], [h["site_a_lat"], h["site_a_lon"]]],
            color="#111111", weight=3.5, dash_array="8, 6",
            tooltip=f"{h['assigned_driver']} -> {h['hub_id']}: {h['apapa_to_hub_km']} km ({h['drive_time_min']} min drive)"
        ).add_to(m2)

        # Primary Site A Marker
        folium.Marker(
            [h["site_a_lat"], h["site_a_lon"]],
            popup=(
                f"<b>{h['hub_id']} (Primary Site A)</b><br>"
                f"Driver: {h['assigned_driver']}<br>"
                f"Linehaul: {h['apapa_to_hub_km']} km ({h['drive_time_min']} mins)<br>"
                f"Orders: {len(sub)} | Load: {sub['weight_kg'].sum():.1f} kg"
            ),
            icon=folium.Icon(color="blue", icon="star", prefix="fa"),
        ).add_to(m2)

        # Secondary Backup Site B Marker
        folium.Marker(
            [h["site_b_lat"], h["site_b_lon"]],
            popup=f"<b>{h['hub_id']} (Backup Site B)</b><br>Alternative road-connected site",
            icon=folium.Icon(color="cadetblue", icon="map-pin", prefix="fa"),
        ).add_to(m2)

        # Customer pickup spokes
        for _, row in sub.iterrows():
            folium.PolyLine(
                [[h["site_a_lat"], h["site_a_lon"]], [row["latitude"], row["longitude"]]],
                color=color, weight=1.3, opacity=0.55
            ).add_to(m2)
            tier_label = "Nearest Hub (Heavy Priority)" if row["got_nearest_hub"] else "Secondary Hub (Capacity Overflow)"
            folium.CircleMarker(
                [row["latitude"], row["longitude"]],
                radius=4, color=color, fill=True, fill_opacity=0.85,
                popup=(
                    f"{row['delivery_id']} ({row['weight_kg']} kg)<br>"
                    f"Assigned: {h['hub_id']} ({row['hub_road_km']} km)<br>"
                    f"Status: {tier_label}"
                )
            ).add_to(m2)

    m2.save(OUTPUT_DIR / "map2_lagos_microhubs.html")

    print("Phase 4 Complete — Driver Linehaul Schedule:")
    print(linehaul_df.to_string(index=False))
    print(f"\nCentralized Apapa Total Road Distance: {deliveries['apapa_direct_km'].sum():.1f} km")
    print(f"Decentralized Bulk Linehaul Distance: {linehaul_df['apapa_to_hub_km'].sum():.1f} km")
    print(f"Total Driver Drive Time (All Hubs): {linehaul_df['drive_time_min'].sum():.1f} mins")

if __name__ == "__main__":
    main()