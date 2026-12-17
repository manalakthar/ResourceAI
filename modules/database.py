import os
import sqlite3
import pandas as pd
from config import get_database_url

try:
    import psycopg
except ImportError:
    psycopg = None

DB_PATH = "database.db"

_SQLITE_DDL = [
    "CREATE TABLE IF NOT EXISTS locations (location_id INTEGER PRIMARY KEY, location TEXT UNIQUE, lat REAL, lng REAL)",
    "CREATE TABLE IF NOT EXISTS resource_data ("
    "record_id INTEGER PRIMARY KEY AUTOINCREMENT, location_id INTEGER, resource_type TEXT, category TEXT, "
    "unit TEXT, date TEXT, available_quantity REAL, required_quantity REAL, rainfall_mm REAL, source TEXT, "
    "FOREIGN KEY (location_id) REFERENCES locations(location_id))",
    "CREATE TABLE IF NOT EXISTS predictions ("
    "prediction_id INTEGER PRIMARY KEY AUTOINCREMENT, location_id INTEGER, resource_type TEXT, category TEXT, "
    "data_date TEXT, horizon TEXT, model TEXT, shortage_probability REAL, predicted_shortage INTEGER)",
    "CREATE TABLE IF NOT EXISTS allocations ("
    "allocation_id INTEGER PRIMARY KEY AUTOINCREMENT, source_location TEXT, destination_location TEXT, "
    "resource_type TEXT, category TEXT, quantity REAL, estimated_cost REAL, status TEXT DEFAULT 'proposed')",
]

_PG_DDL = [
    "CREATE TABLE IF NOT EXISTS locations (location_id INTEGER PRIMARY KEY, location TEXT UNIQUE, lat DOUBLE PRECISION, lng DOUBLE PRECISION)",
    "CREATE TABLE IF NOT EXISTS resource_data ("
    "record_id SERIAL PRIMARY KEY, location_id INTEGER REFERENCES locations(location_id), resource_type TEXT, category TEXT, "
    "unit TEXT, date TEXT, available_quantity DOUBLE PRECISION, required_quantity DOUBLE PRECISION, rainfall_mm DOUBLE PRECISION, source TEXT)",
    "CREATE TABLE IF NOT EXISTS predictions ("
    "prediction_id SERIAL PRIMARY KEY, location_id INTEGER, resource_type TEXT, category TEXT, "
    "data_date TEXT, horizon TEXT, model TEXT, shortage_probability DOUBLE PRECISION, predicted_shortage INTEGER)",
    "CREATE TABLE IF NOT EXISTS allocations ("
    "allocation_id SERIAL PRIMARY KEY, source_location TEXT, destination_location TEXT, "
    "resource_type TEXT, category TEXT, quantity DOUBLE PRECISION, estimated_cost DOUBLE PRECISION, status TEXT DEFAULT 'proposed')",
]

REQUIRED = {"date", "location", "resource_type", "category", "unit",
            "available_quantity", "required_quantity", "source"}


def is_postgres() -> bool:
    return bool(get_database_url())


def backend_label() -> str:
    return "Supabase (PostgreSQL)" if is_postgres() else f"Local SQLite ({DB_PATH})"


def _ph() -> str:
    return "%s" if is_postgres() else "?"


def connect():
    url = get_database_url()
    if url:
        if psycopg is None:
            raise RuntimeError("psycopg is required for Supabase/PostgreSQL. Run: pip install psycopg[binary]")
        return psycopg.connect(url)
    return sqlite3.connect(DB_PATH)


def _ensure_schema(con):
    ddl = _PG_DDL if is_postgres() else _SQLITE_DDL
    for stmt in ddl:
        con.execute(stmt)


def _drop_tables(con):
    for tbl in ("allocations", "predictions", "resource_data", "locations"):
        con.execute(f"DROP TABLE IF EXISTS {tbl}")


def _clean_float(val):
    return None if pd.isna(val) else float(val)


def _executemany(con, sql, params):
    cur = con.cursor()
    try:
        cur.executemany(sql, params)
    finally:
        cur.close()


def import_dataframe(hist: pd.DataFrame, locations_csv="data/processed/locations.csv", mode="replace") -> int:
    """Validate and load a resource DataFrame into the active database (Supabase or SQLite)."""
    if mode not in ("replace", "append"):
        raise ValueError("mode must be 'replace' or 'append'")
    hist = hist.copy()
    missing = REQUIRED - set(hist.columns)
    if missing:
        raise ValueError(f"Missing columns: {sorted(missing)}")
    if hist.empty:
        raise ValueError("The uploaded CSV has no rows.")
    if "rainfall_mm" not in hist.columns:
        hist["rainfall_mm"] = None

    locs = pd.read_csv(locations_csv)
    unknown = set(hist["location"]) - set(locs["location"])
    if unknown:
        raise ValueError(f"Add these to locations.csv first: {sorted(unknown)}")

    ph = _ph()
    with connect() as con:
        if mode == "replace":
            _drop_tables(con)
        _ensure_schema(con)

        existing = dict(con.execute("SELECT location, location_id FROM locations").fetchall())
        next_id = max(existing.values(), default=0) + 1
        new_locs = []
        for row in locs.itertuples(index=False):
            if row.location not in existing:
                existing[row.location] = next_id
                new_locs.append((next_id, row.location, float(row.lat), float(row.lng)))
                next_id += 1
        if new_locs:
            _executemany(
                con,
                f"INSERT INTO locations (location_id, location, lat, lng) VALUES ({ph},{ph},{ph},{ph})",
                new_locs,
            )

        records = [
            (
                existing[r.location],
                str(r.resource_type),
                str(r.category),
                str(r.unit),
                str(r.date),
                float(r.available_quantity),
                float(r.required_quantity),
                _clean_float(r.rainfall_mm),
                str(r.source),
            )
            for r in hist.itertuples(index=False)
        ]
        _executemany(
            con,
            f"INSERT INTO resource_data (location_id, resource_type, category, unit, date, "
            f"available_quantity, required_quantity, rainfall_mm, source) "
            f"VALUES ({ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph})",
            records,
        )
        con.commit()
    return len(records)


def build_db(history_csv, locations_csv="data/processed/locations.csv"):
    hist = pd.read_csv(history_csv)
    return import_dataframe(hist, locations_csv=locations_csv, mode="replace")


def db_has_data():
    if not is_postgres() and not os.path.exists(DB_PATH):
        return False
    try:
        with connect() as con:
            return con.execute("SELECT COUNT(*) FROM resource_data").fetchone()[0] > 0
    except Exception:
        return False


def get_history():
    if not db_has_data():
        raise RuntimeError("No database yet. Upload a CSV on Resource data or run: python scripts/build_db.py")
    with connect() as con:
        cur = con.execute(
            "SELECT l.location, l.lat, l.lng, r.resource_type, r.category, r.unit, r.date, "
            "r.available_quantity, r.required_quantity, r.rainfall_mm, r.source "
            "FROM resource_data r JOIN locations l USING (location_id)"
        )
        cols = [d[0] for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)


def get_latest_snapshot():
    h = get_history()
    return h[h["date"] == h["date"].max()].reset_index(drop=True)


def save_predictions(resource_type, rows, model, horizon):
    ph = _ph()
    with connect() as con:
        _ensure_schema(con)
        ids = dict(con.execute("SELECT location, location_id FROM locations").fetchall())
        con.execute(f"DELETE FROM predictions WHERE resource_type = {ph}", (resource_type,))
        _executemany(
            con,
            f"INSERT INTO predictions (location_id, resource_type, category, data_date, horizon, model, "
            f"shortage_probability, predicted_shortage) VALUES ({ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph})",
            [(ids[r["location"]], resource_type, r["category"], r["data_date"], horizon, model,
              r["probability"], int(r["predicted_shortage"])) for r in rows],
        )
        con.commit()
