import os
import sqlite3
import pandas as pd

DB_PATH = "database.db"

SCHEMA = """
CREATE TABLE locations (location_id INTEGER PRIMARY KEY, location TEXT UNIQUE, lat REAL, lng REAL);
CREATE TABLE resource_data (
  record_id INTEGER PRIMARY KEY AUTOINCREMENT, location_id INTEGER, resource_type TEXT, category TEXT,
  unit TEXT, date TEXT, available_quantity REAL, required_quantity REAL, rainfall_mm REAL, reservoir_pct REAL, groundwater_level_m REAL, production_t REAL, source TEXT,
  FOREIGN KEY (location_id) REFERENCES locations(location_id));
CREATE TABLE predictions (
  prediction_id INTEGER PRIMARY KEY AUTOINCREMENT, location_id INTEGER, resource_type TEXT, category TEXT,
  data_date TEXT, horizon TEXT, model TEXT, shortage_probability REAL, predicted_shortage INTEGER);
CREATE TABLE allocations (
  allocation_id INTEGER PRIMARY KEY AUTOINCREMENT, source_location TEXT, destination_location TEXT,
  resource_type TEXT, category TEXT, quantity REAL, estimated_cost REAL, status TEXT DEFAULT 'proposed');
CREATE TABLE upload_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT, month TEXT, rows INTEGER, uploaded_at TEXT, status TEXT);
"""
EXTRA_COLS = ["rainfall_mm", "reservoir_pct", "groundwater_level_m", "production_t"]
REQUIRED = {"date", "location", "resource_type", "category", "unit",
            "available_quantity", "required_quantity", "source"}


def connect():
    return sqlite3.connect(DB_PATH)


def ensure_upload_log():
    """Create upload_log on an existing database that was built before this table existed."""
    con = connect()
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS upload_log ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT, month TEXT, "
            "rows INTEGER, uploaded_at TEXT, status TEXT)")
        con.commit()
    finally:
        con.close()


def add_month_rows(con, rows):
    """Insert one month of resource_data rows on the caller's connection (one transaction)."""
    con.executemany(
        "INSERT INTO resource_data (location_id, resource_type, category, unit, date, available_quantity, "
        "required_quantity, rainfall_mm, reservoir_pct, groundwater_level_m, production_t, source) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        rows)


def delete_month_rows(con, date):
    """Delete resource_data rows for one date (YYYY-MM-DD). Returns how many were deleted."""
    return con.execute("DELETE FROM resource_data WHERE date = ?", (date,)).rowcount


def build_db(history_csv, locations_csv="data/processed/locations.csv"):
    hist = pd.read_csv(history_csv)
    missing = REQUIRED - set(hist.columns)
    if missing:
        raise ValueError(f"Missing columns: {missing}")
    for c in EXTRA_COLS:
        if c not in hist.columns:
            hist[c] = float("nan")
    locs = pd.read_csv(locations_csv)
    locs.insert(0, "location_id", range(1, len(locs) + 1))
    unknown = set(hist["location"]) - set(locs["location"])
    if unknown:
        raise ValueError(f"Add these to locations.csv first: {sorted(unknown)}")
    hist = hist.merge(locs[["location_id", "location"]], on="location")
    with connect() as con:
        con.executescript("DROP TABLE IF EXISTS upload_log; DROP TABLE IF EXISTS allocations; DROP TABLE IF EXISTS predictions; "
                          "DROP TABLE IF EXISTS resource_data; DROP TABLE IF EXISTS locations;" + SCHEMA)
        locs.to_sql("locations", con, if_exists="append", index=False)
        hist[["location_id", "resource_type", "category", "unit", "date", "available_quantity", "required_quantity"] + EXTRA_COLS + ["source"]].to_sql("resource_data", con, if_exists="append", index=False)
    return len(hist)


def db_has_data():
    if not os.path.exists(DB_PATH):
        return False
    try:
        with connect() as con:
            return con.execute("SELECT COUNT(*) FROM resource_data").fetchone()[0] > 0
    except sqlite3.Error:
        return False


def get_history():
    if not db_has_data():
        raise RuntimeError("No database yet. Run: python scripts/build_db.py")
    with connect() as con:
        return pd.read_sql_query(
            "SELECT l.location, l.lat, l.lng, r.resource_type, r.category, r.unit, r.date, "
            "r.available_quantity, r.required_quantity, r.rainfall_mm, r.reservoir_pct, r.groundwater_level_m, r.production_t, r.source "
            "FROM resource_data r JOIN locations l USING (location_id)", con)


def get_latest_snapshot():
    h = get_history()
    return h[h["date"] == h["date"].max()].reset_index(drop=True)


def save_predictions(resource_type, rows, model, horizon):
    with connect() as con:
        ids = dict(con.execute("SELECT location, location_id FROM locations").fetchall())
        con.execute("DELETE FROM predictions WHERE resource_type = ?", (resource_type,))
        con.executemany(
            "INSERT INTO predictions (location_id, resource_type, category, data_date, horizon, model, "
            "shortage_probability, predicted_shortage) VALUES (?,?,?,?,?,?,?,?)",
            [(ids[r["location"]], resource_type, r["category"], r["data_date"], horizon, model,
              r["probability"], int(r["predicted_shortage"])) for r in rows])
