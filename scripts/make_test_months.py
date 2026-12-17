"""Create upload-test files that continue data/sample/demo_history.csv month by month (simulated).
Each new month is built from a randomly chosen past year's month-to-month change for the same district
("analogue year"), so supply, demand, reservoirs, groundwater, rain and crops stay consistent with each other.
Run from the project root:  python scripts/make_test_months.py
"""
from pathlib import Path
import numpy as np
import pandas as pd

rng = np.random.default_rng(7)
SRC, OUT = "data/sample/demo_history.csv", Path("data/test_uploads")
MONTHS_TO_MAKE = 3
h = pd.read_csv(SRC, parse_dates=["date"]).sort_values(["location", "resource_type", "date"]).reset_index(drop=True)
cols = list(pd.read_csv(SRC, nrows=0).columns)
MB = pd.offsets.MonthBegin(1)


def next_month(cur):
    nd = cur["date"].iloc[0] + MB
    out = []
    for (loc, rt), grp in h.groupby(["location", "resource_type"]):
        prev = cur[(cur.location == loc) & (cur.resource_type == rt)].iloc[0]
        s = grp.set_index("date")
        ok = [y for y in range(2005, 2026) if pd.Timestamp(y, nd.month, 1) in s.index and pd.Timestamp(y, nd.month, 1) - MB in s.index]
        y = int(rng.choice(ok))
        a, b = s.loc[pd.Timestamp(y, nd.month, 1)], s.loc[pd.Timestamp(y, nd.month, 1) - MB]
        ratio = lambda c: float(np.clip(a[c] / b[c], .6, 1.6)) if pd.notna(b[c]) and b[c] > 0 else 1.0
        new = prev.copy()
        new["date"] = nd
        for c in ("available_quantity", "required_quantity"):
            new[c] = round(max(0.0, prev[c] * ratio(c) * rng.lognormal(0, .03)), 1)
        new["rainfall_mm"] = round(a["rainfall_mm"] * rng.lognormal(0, .2), 1)
        if rt == "water":
            new["reservoir_pct"] = round(float(np.clip(prev["reservoir_pct"] * ratio("reservoir_pct") * rng.lognormal(0, .03), 0, 100)), 1)
            new["groundwater_level_m"] = round(max(.1, prev["groundwater_level_m"] + (a["groundwater_level_m"] - b["groundwater_level_m"]) + rng.normal(0, .05)), 2)
        else:
            new["production_t"] = round(a["production_t"] * rng.lognormal(0, .1), 1)
        out.append(new)
    return pd.DataFrame(out)[cols].reset_index(drop=True)


def save(df, name):
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
    d.to_csv(OUT / name, index=False)


OUT.mkdir(parents=True, exist_ok=True)
cur, made = h[h["date"] == h["date"].max()][cols], []
for _ in range(MONTHS_TO_MAKE):
    cur = next_month(cur)
    made.append(cur)
    save(cur, f"{cur['date'].iloc[0]:%Y-%m}_update.csv")

good = made[0].copy()
good["date"] = good["date"].dt.strftime("%Y-%m-%d")
bad = good.copy(); bad["location"] = bad["location"].replace("Hassan", "Hasan"); bad.to_csv(OUT / "bad_unknown_district.csv", index=False)
good.drop(columns="required_quantity").to_csv(OUT / "bad_missing_column.csv", index=False)
good[~good["location"].isin(["Kolar", "Udupi", "Bidar", "Gadag", "Mandya"])].to_csv(OUT / "bad_incomplete_month.csv", index=False)
bad = good.copy()
bad.loc[0, "available_quantity"] = -50
bad.loc[2, "required_quantity"] = np.nan
bad.loc[bad[bad.resource_type == "water"].index[3], "reservoir_pct"] = 140
bad.to_csv(OUT / "bad_negative_and_blank.csv", index=False)
oct_ = h[h["date"] == h["date"].max()][cols].copy(); oct_["date"] = oct_["date"].dt.strftime("%Y-%m-%d")
oct_.to_csv(OUT / "bad_duplicate_month.csv", index=False)
for f in sorted(OUT.glob("*.csv")):
    print(f.name, len(pd.read_csv(f)), "rows")
