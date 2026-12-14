# Lagos Micro-Hub Optimizer

A two-echelon spatial optimization and facility-location engine designed to decentralize last-mile e-commerce distribution from a single central depot (Apapa, Lagos) into capacity-constrained, road-accessible pickup micro-hubs.

---

## Business Problem

Last-mile delivery fleets operating out of a single central warehouse in Lagos face high fuel burn, cross-city traffic bottlenecks, and long rider turnaround times before reaching customer clusters.

**Core Engineering Question:**  
*If a delivery company operating from a central depot in Apapa decides to decentralize into smaller neighborhood pickup hubs, how many hubs should it open, where should those hubs sit on the real road network, and how should orders be allocated without overcrowding any single location?*

---

## System Architecture & Pipeline

The project is structured into four modular execution phases:

1. **Phase 1 — Demand Scaling (`src/phase1_expand_data.py`)**
   * Retains baseline Lagos delivery records (`D001`–`D060`) and expands daily demand to **150 orders** (`1,155.7 kg` total payload) across 10 Lagos neighborhoods while preserving realistic parcel weight and size distributions (`SMALL`, `MEDIUM`, `LARGE`).
2. **Phase 2 — Optimal Hub Siting (`src/phase2_hub_siting.py`)**
   * Applies demand-weighted **K-Means clustering** paired with the **Elbow Method** to determine the optimal hub count ($K = 4$).
   * Filters the Lagos OpenStreetMap drivable road graph (`OSMnx` / `NetworkX`) to its largest strongly connected component and selects **two distinct road-connected candidate sites** (`Site A` primary and `Site B` backup, spaced $\ge 400\text{ m}$ apart) closest to each centroid.
3. **Phase 3 — Capacity-Constrained Heavy-First Assignment (`src/phase3_assign_caps.py`)**
   * Sizes total network weight capacity (`1,650.0 kg`) comfortably above daily order demand (`1,155.7 kg`), scaling individual hub limits according to local customer density.
   * Ranks orders by weight descending so **heavier parcels receive priority placement** at their nearest pickup hub via shortest road-network distance (`Dijkstra`), while lighter overflow parcels route cleanly to secondary hubs with spare capacity.
4. **Phase 4 — Linehaul Scheduling & Interactive Mapping (`src/phase4_routing_maps.py` / Notebook)**
   * Calculates driver bulk linehaul distances and turnaround times from **Apapa Central Depot** to each micro-hub.
   * Generates static diagnostic plots (`Matplotlib` / `Seaborn`) and interactive `Folium` web maps comparing centralized Apapa dispatch against the decentralized 4-hub pickup network.

---

## Experimental Results (150 Daily Orders)

| Hub ID | Assigned Orders | Assigned Load (kg) | Max Weight Cap (kg) | Utilization (%) | Avg Customer Pickup Dist (km) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **HUB_1** | 27 | 299.3 | 300.0 | **99.8%** | 4.59 km |
| **HUB_2** | 18 | 173.3 | 375.0 | **46.2%** | 2.37 km |
| **HUB_3** | 25 | 142.2 | 225.0 | **63.2%** | 4.95 km |
| **HUB_4** | 80 | 540.9 | 750.0 | **72.1%** | 5.15 km |
| **Total / Avg** | **150** | **1,155.7 kg** | **1,650.0 kg** | **70.0%** | **4.68 km (weighted)** |

### Key Takeaways
* **Zero Overcrowding:** All four hubs operate strictly within physical weight limits, with `HUB_1` reaching **99.8%** capacity utilization and overflow orders automatically routed to neighboring hubs.
* **Last-Mile Compression:** Customer pickup distance averages **4.68 km** across the road network (dropping as low as **2.37 km** in `HUB_2`), replacing 150 scattered cross-city trips from Apapa with four direct bulk linehaul runs.

---

## Repository Structure

```text
lagos-microhub-optimizer/
├── data/
│   ├── raw/                     # Original depot.csv, riders.csv, and baseline deliveries.csv
│   └── processed/               # Generated deliveries_150.csv, candidate_hubs.csv, assigned_deliveries.csv, lagos_drive.graphml
├── src/
│   ├── phase1_expand_data.py    # Demand scaling and package-size classification
│   ├── phase2_hub_siting.py     # Elbow Method, weighted K-Means, and dual road-node snapping
│   ├── phase3_assign_caps.py    # Density-tiered weight caps and heavy-first road assignment
│   └── phase4_routing_maps.py   # Driver linehaul audit and Folium/Matplotlib map generation
├── outputs/
│   ├── elbow_curve.png
│   ├── phase2_hub_siting_plot.png
│   ├── hub_capacity_summary.csv
│   ├── driver_linehaul_schedule.csv
│   ├── map1_apapa_centralized.html
│   └── map2_lagos_microhubs.html
├── requirements.txt
└── README.md
```

---

## Setup & Execution

1. **Clone the repository and install dependencies:**
   ```bash
   git clone https://github.com/<your-username>/lagos-microhub-optimizer.git
   cd lagos-microhub-optimizer
   pip install -r requirements.txt
   ```

2. **Run the pipeline sequentially:**
   ```bash
   python src/phase1_expand_data.py
   python src/phase2_hub_siting.py
   python src/phase3_assign_caps.py
   python src/phase4_routing_maps.py
   ```

3. **Inspect outputs:** Open `outputs/map1_apapa_centralized.html` and `outputs/map2_lagos_microhubs.html` in any web browser to explore customer assignments, candidate sites (`Site A` and `Site B`), and linehaul routes.

---

## Current Limitations & Future Extensions

* **Synthetic Demand Coordinates:** Expanded orders (`D061`–`D150`) use neighborhood-level spatial jitter around baseline coordinates; integrating building footprints, land-use polygons, and population rasters will anchor synthetic demand to exact residential/commercial structures.
* **Hybrid Door-to-Door Tier:** Add a secondary Vehicle Routing Problem (VRP) layer for customers who opt into premium home delivery from their local micro-hub rather than station pickup.
* **Traffic & Flood-Risk Costing:** Incorporate time-of-day congestion predictions and seasonal flood-risk layers onto OpenStreetMap road edges for dynamic linehaul scheduling.