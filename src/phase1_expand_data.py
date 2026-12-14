from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data" / "raw" / "deliveries.csv"
PROCESSED_DIR = ROOT / "data" / "processed"
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

TARGET_ORDERS = 150
RANDOM_SEED = 42

# Columns relevant to micro-hub pickup optimization (door-to-door windows & priority excluded)
KEEP_COLUMNS = [
    "delivery_id",
    "customer_id",
    "area",
    "latitude",
    "longitude",
    "weight_kg",
    "package_size",
]


def classify_package_size(weight_kg: float) -> str:
    """Match exact package_size thresholds from the original 60-order dataset."""
    if weight_kg < 5.0:
        return "SMALL"
    if weight_kg < 13.0:
        return "MEDIUM"
    return "LARGE"


def main():
    df_raw = pd.read_csv(RAW_PATH)
    base = df_raw[KEEP_COLUMNS].copy()

    rng = np.random.default_rng(RANDOM_SEED)
    extra_count = max(0, TARGET_ORDERS - len(base))

    # Sample existing orders to preserve realistic Lagos neighborhood (area) density
    sampled = base.sample(n=extra_count, replace=True, random_state=RANDOM_SEED).copy()

    # Apply tight local jitter (~450m) so synthetic orders stay within their assigned area
    sampled["latitude"] = np.round(sampled["latitude"] + rng.normal(0, 0.0045, size=extra_count), 6)
    sampled["longitude"] = np.round(sampled["longitude"] + rng.normal(0, 0.0045, size=extra_count), 6)

    # Sample weights near existing order weights so total payload scales naturally (~1,150 kg)
    weight_noise = rng.normal(0, 0.8, size=extra_count)
    sampled["weight_kg"] = np.round(np.clip(sampled["weight_kg"] + weight_noise, 1.5, 22.0), 1)
    sampled["package_size"] = sampled["weight_kg"].apply(classify_package_size)

    # Assign sequential IDs from D061/C061 to D150/C150
    start_idx = len(base) + 1
    end_idx = len(base) + extra_count
    sampled["delivery_id"] = [f"D{i:03d}" for i in range(start_idx, end_idx + 1)]
    sampled["customer_id"] = [f"C{i:03d}" for i in range(start_idx, end_idx + 1)]

    expanded = pd.concat([base, sampled], ignore_index=True)

    out_path = PROCESSED_DIR / "deliveries_150.csv"
    expanded.to_csv(out_path, index=False)

    print(f"Phase 1 Complete: Saved {len(expanded)} orders to {out_path}")
    print(f"Total Daily Order Weight: {expanded['weight_kg'].sum():.1f} kg")
    print("\nPackage Size Breakdown:")
    print(expanded["package_size"].value_counts().to_string())
    print("\nOrders per Lagos Area:")
    print(expanded["area"].value_counts().to_string())


if __name__ == "__main__":
    main()