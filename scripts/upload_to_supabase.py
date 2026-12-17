"""Upload the ResourceAI dataset to a shared Postgres database (Supabase).

One-time setup:   pip install sqlalchemy psycopg2-binary python-dotenv
Put your connection string in a file named .env (copy .env.example). Never commit .env.
Run from the project root:   python scripts/upload_to_supabase.py [history.csv]
Default history file: data/sample/demo_history.csv. Re-running REPLACES the app tables, so it asks first.
"""
import os
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, inspect, text

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

url = os.getenv("DATABASE_URL", "").strip()
if not url:
    sys.exit("DATABASE_URL is missing. Copy .env.example to .env and paste your Supabase connection string.")
for old in ("postgres://", "postgresql://"):
    if url.startswith(old):
        url = "postgresql+psycopg2://" + url[len(old):]
engine = create_engine(url, pool_pre_ping=True)
pg = engine.dialect.name == "postgresql"

S = Path("data/sample")
history_csv = sys.argv[1] if len(sys.argv) > 1 else str(S / "demo_history.csv")
locs = pd.read_csv("data/processed/locations.csv")[["location", "lat", "lng"]]
locs.insert(0, "location_id", range(1, len(locs) + 1))
hist = pd.read_csv(history_csv)
for c in ("rainfall_mm", "reservoir_pct", "groundwater_level_m", "production_t"):
    if c not in hist.columns:
        hist[c] = float("nan")
unknown = set(hist["location"]) - set(locs["location"])
if unknown:
    sys.exit(f"Add these districts to data/processed/locations.csv first: {sorted(unknown)}")
hist = hist.merge(locs[["location_id", "location"]], on="location")
hist = hist[["location_id", "resource_type", "category", "unit", "date", "available_quantity",
             "required_quantity", "rainfall_mm", "reservoir_pct", "groundwater_level_m", "production_t", "source"]]

if inspect(engine).has_table("resource_data"):
    with engine.connect() as c:
        n = c.execute(text("SELECT COUNT(*) FROM resource_data")).scalar()
    print(f"The database already has {n:,} rows in resource_data.")
    if input("Replacing them also removes any months added through the admin page. Type YES to continue: ").strip() != "YES":
        sys.exit("Cancelled. Nothing was changed.")

PK = "SERIAL PRIMARY KEY" if pg else "INTEGER PRIMARY KEY AUTOINCREMENT"
STATEMENTS = [
    "DROP TABLE IF EXISTS upload_log", "DROP TABLE IF EXISTS allocations", "DROP TABLE IF EXISTS predictions",
    "DROP TABLE IF EXISTS resource_data", "DROP TABLE IF EXISTS locations",
    "CREATE TABLE locations (location_id INTEGER PRIMARY KEY, location TEXT UNIQUE, lat DOUBLE PRECISION, lng DOUBLE PRECISION)",
    f"CREATE TABLE resource_data (record_id {PK}, location_id INTEGER REFERENCES locations(location_id), resource_type TEXT, "
    "category TEXT, unit TEXT, date TEXT, available_quantity DOUBLE PRECISION, required_quantity DOUBLE PRECISION, "
    "rainfall_mm DOUBLE PRECISION, reservoir_pct DOUBLE PRECISION, groundwater_level_m DOUBLE PRECISION, "
    "production_t DOUBLE PRECISION, source TEXT)",
    f"CREATE TABLE predictions (prediction_id {PK}, location_id INTEGER, resource_type TEXT, category TEXT, data_date TEXT, "
    "horizon TEXT, model TEXT, shortage_probability DOUBLE PRECISION, predicted_shortage INTEGER)",
    f"CREATE TABLE allocations (allocation_id {PK}, source_location TEXT, destination_location TEXT, resource_type TEXT, "
    "category TEXT, quantity DOUBLE PRECISION, estimated_cost DOUBLE PRECISION, status TEXT DEFAULT 'proposed')",
]
REFERENCE = {  # extra dataset files, uploaded as read-only reference tables
    "rainfall_monthly.csv": "rainfall_monthly", "reservoir_monthly.csv": "reservoir_monthly",
    "groundwater_monthly.csv": "groundwater_monthly", "water_supply_demand_monthly.csv": "water_supply_demand_monthly",
    "food_stock_monthly.csv": "food_stock_monthly", "agriculture_production_annual.csv": "agriculture_production_annual",
    "district_profile.csv": "district_profile",
}
with engine.begin() as conn:
    for s in STATEMENTS:
        conn.execute(text(s))
    locs.to_sql("locations", conn, if_exists="append", index=False)
    hist.to_sql("resource_data", conn, if_exists="append", index=False, method="multi", chunksize=500)
    for fn, table in REFERENCE.items():
        if (S / fn).exists():
            pd.read_csv(S / fn).to_sql(table, conn, if_exists="replace", index=False, method="multi", chunksize=500)
    if pg:  # keep the tables closed to Supabase's public web API; this app connects directly with the database password
        names = ["locations", "resource_data", "predictions", "allocations"] + [t for f, t in REFERENCE.items() if (S / f).exists()]
        for t in names:
            conn.execute(text(f'ALTER TABLE "{t}" ENABLE ROW LEVEL SECURITY'))

with engine.connect() as c:
    for t in ["locations", "resource_data"] + [t for f, t in REFERENCE.items() if (S / f).exists()]:
        print(f"{t}: {c.execute(text(f'SELECT COUNT(*) FROM {t}')).scalar():,} rows")
print("Done.")
