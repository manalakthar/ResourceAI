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
# The first five stay in this order so the fixed seed reproduces their history.
D = {
    "Dakshina Kannada": (1.00, 100, 260, 420, 1.00),
    "Udupi":            (1.10, 85, 215, 380, 0.93),
    "Mysuru":           (0.15, 95, 200, 450, 1.00),
    "Kodagu":           (1.00, 70, 250, 200, 1.12),
    "Hassan":           (0.25, 80, 170, 300, 0.92),
    # coastal
    "Uttara Kannada":   (1.05, 90, 245, 280, 1.04),
    # hills
    "Chikkamagaluru":   (0.95, 72, 235, 230, 1.08),
    "Shivamogga":       (0.88, 86, 225, 310, 1.02),
    # south interior
    "Mandya":           (0.20, 105, 175, 500, 1.12),
    "Chamarajanagara":  (0.16, 74, 125, 230, 0.84),
    "Tumakuru":         (0.18, 100, 145, 300, 0.86),
    "Bengaluru Urban":  (0.22, 210, 125, 160, 0.50),
    "Bengaluru Rural":  (0.20, 95, 135, 240, 0.82),
    "Ramanagara":       (0.18, 72, 125, 200, 0.88),
    "Kolar":            (0.12, 85, 100, 160, 0.70),
    "Chikkaballapura":  (0.14, 74, 108, 155, 0.76),
    # north dry
    "Ballari":          (0.12, 105, 125, 270, 0.78),
    "Koppal":           (0.10, 70, 100, 200, 0.72),
    "Raichur":          (0.11, 92, 155, 290, 0.95),
    "Yadgir":           (0.09, 68, 90, 185, 0.68),
    "Kalaburagi":       (0.12, 115, 120, 250, 0.74),
    "Bidar":            (0.15, 78, 115, 200, 0.78),
    "Vijayapura":       (0.08, 95, 105, 210, 0.66),
    "Bagalkote":        (0.10, 82, 150, 255, 0.88),
    "Gadag":            (0.09, 62, 92, 165, 0.70),
    "Dharwad":          (0.32, 88, 150, 235, 0.90),
    "Belagavi":         (0.42, 115, 185, 350, 0.96),
    "Haveri":           (0.28, 76, 145, 265, 0.93),
    "Davanagere":       (0.22, 94, 160, 330, 1.00),
    "Chitradurga":      (0.13, 74, 115, 195, 0.76),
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
