"""Generate SIMULATED monthly history for the demo. Not real observations.
Run from the project root:  python scripts/generate_sample_data.py
Fixed seed, so everyone gets identical files.
"""
from pathlib import Path
import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
MONTHS = pd.date_range("2022-01-01", "2026-10-01", freq="MS")
RAIN_SHAPE = [2, 3, 8, 30, 90, 520, 780, 520, 260, 150, 50, 8]  # mm by month, monsoon peak Jun-Sep
YEAR_FACTOR = {2022: 1.0, 2023: 0.65, 2024: 1.05, 2025: 0.9, 2026: 0.8}  # 2023 = weak monsoon
# name: (rain scale, water demand ML/month, reservoir cap ML, rice demand tonnes/month, rice supply factor)
D = {
    "Dakshina Kannada": (1.00, 100, 260, 420, 1.00),
    "Udupi":            (1.10, 85, 215, 380, 0.93),
    "Mysuru":           (0.15, 95, 200, 450, 1.00),
    "Kodagu":           (1.00, 70, 250, 200, 1.12),
    "Hassan":           (0.25, 80, 170, 300, 0.92),
}
rows = []
for loc, (scale, w_dem, cap, r_dem, r_sup) in D.items():
    storage, stock = 0.5 * cap, 1.1 * r_dem
    c = 0.1 * cap * 2.0 / (780 * scale)
    for d in MONTHS:
        m = d.month
        rain = RAIN_SHAPE[m - 1] * scale * YEAR_FACTOR[d.year] * rng.lognormal(0, 0.3)
        storage = float(np.clip(0.9 * storage + c * rain + rng.normal(0, 3), 0, cap))
        w_req = w_dem * (1 + (0.15 if m in (3, 4, 5) else 0) + rng.normal(0, 0.04))
        rows.append([d.date(), loc, "water", "reservoir", "ML", round(storage, 1), round(w_req, 1), round(rain, 1)])
        f_req = r_dem * (1 + rng.normal(0, 0.03))
        proc = f_req * r_sup * (1.7 if m in (10, 11, 12, 3, 4) else 0.65) * rng.uniform(0.9, 1.1)
        stock = float(max(0, 0.99 * stock + proc - f_req * rng.uniform(0.95, 1.05)))
        rows.append([d.date(), loc, "food", "rice", "tonnes", round(stock, 1), round(f_req, 1), round(rain, 1)])

hist = pd.DataFrame(rows, columns=["date", "location", "resource_type", "category", "unit",
                                   "available_quantity", "required_quantity", "rainfall_mm"])
hist["source"] = "SAMPLE"
Path("data/sample").mkdir(parents=True, exist_ok=True)
hist.to_csv("data/sample/demo_history.csv", index=False)
latest = hist[hist["date"] == hist["date"].max()].drop(columns="rainfall_mm")
latest.to_csv("data/sample/demo_data_simulated.csv", index=False)
print(f"history: {len(hist)} rows, {hist['date'].min()} to {hist['date'].max()}")
