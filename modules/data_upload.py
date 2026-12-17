"""Check, apply, undo, and list monthly uploads made from the admin page."""
import math
import shutil
from datetime import datetime
from pathlib import Path

import pandas as pd

from modules import database

COLUMNS = [
    "date", "location", "resource_type", "category", "unit", "available_quantity",
    "required_quantity", "rainfall_mm", "reservoir_pct", "groundwater_level_m",
    "production_t", "source",
]
PENDING = Path("data/uploads/pending.csv")
PENDING_NAME = Path("data/uploads/pending_name.txt")
MAX_BYTES = 2 * 1024 * 1024


def page_state():
    database.ensure_upload_log()
    con = database.connect()
    try:
        latest = con.execute("SELECT MAX(date) FROM resource_data").fetchone()[0]
        total = con.execute("SELECT COUNT(*) FROM resource_data").fetchone()[0]
        districts = con.execute("SELECT COUNT(*) FROM locations").fetchone()[0]
        history = [
            {"filename": filename, "month": month, "rows": rows, "uploaded_at": uploaded_at, "status": status}
            for filename, month, rows, uploaded_at, status in con.execute(
                "SELECT filename, month, rows, uploaded_at, status FROM upload_log ORDER BY id DESC")
        ]
    finally:
        con.close()
    return {
        "latest": latest or "none",
        "total_rows": total,
        "districts": districts,
        "history": history,
        "db_backend": database.backend_label(),
        "errors": None,
        "success": None,
        "preview": None,
    }


def check_upload(file):
    """Save the upload as data/uploads/pending.csv, then run every check."""
    if file is None or not (file.filename or "").strip():
        return {"errors": ["Choose a .csv file."], "preview": None}
    name = _safe_name(file.filename)
    errors = []
    if not name.lower().endswith(".csv"):
        errors.append("File must end with .csv.")
    data = file.read(MAX_BYTES + 1)
    if len(data) >= MAX_BYTES:
        errors.append("File must be under 2 MB.")
    if errors:
        return {"errors": errors, "preview": None}
    PENDING.parent.mkdir(parents=True, exist_ok=True)
    PENDING.write_bytes(data)
    PENDING_NAME.write_text(name, encoding="utf-8")
    result = validate(PENDING, name)
    if not result["ok"]:
        return {"errors": result["errors"], "preview": None}
    return {"errors": None, "preview": result["preview"]}


def confirm_pending():
    """Run the checks again, back up the database, then add the pending month."""
    database.ensure_upload_log()
    if not PENDING.is_file():
        return {"errors": ["No checked file is waiting. Use Check file first."], "message": None}
    name = _pending_name()
    result = validate(PENDING, name)
    if not result["ok"]:
        return {"errors": result["errors"], "message": None}
    try:
        _backup_db()
    except OSError as exc:
        return {"errors": [f"Could not back up the database: {exc}"], "message": None}
    try:
        con = database.connect()
        try:
            database.add_month_rows(con, result["records"])
            p = database.ph()
            con.execute(
                f"INSERT INTO upload_log (filename, month, rows, uploaded_at, status) VALUES ({p},{p},{p},{p},{p})",
                (name, result["month"], len(result["records"]), _now(), "applied"))
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()
    except Exception as exc:
        return {"errors": [f"Could not add the rows, so nothing was saved: {exc}"], "message": None}
    cancel_pending()
    return {"errors": None, "message": f"Added {result['month']} ({len(result['records'])} rows)."}


def cancel_pending():
    PENDING.unlink(missing_ok=True)
    PENDING_NAME.unlink(missing_ok=True)


def undo_last():
    """Delete the rows from the latest upload that is still applied, and mark that log undone."""
    database.ensure_upload_log()
    con = database.connect()
    deleted = 0
    month = None
    try:
        row = con.execute(
            "SELECT id, month FROM upload_log WHERE status = 'applied' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return {
                "errors": ["Nothing to undo. Only an upload made on this page can be removed. The original data is unchanged."],
                "message": None,
            }
        log_id, month = row
        deleted = database.delete_month_rows(con, f"{month}-01")
        if deleted == 0:
            con.rollback()
            return {"errors": [f"No rows for {month} were found, so nothing was changed."], "message": None}
        p = database.ph()
        con.execute(f"UPDATE upload_log SET status = 'undone' WHERE id = {p}", (log_id,))
        con.commit()
    except Exception as exc:
        con.rollback()
        return {"errors": [f"Could not undo the upload, so the data is unchanged: {exc}"], "message": None}
    finally:
        con.close()
    return {"errors": None, "message": f"Undid {month} ({deleted} rows)."}


def validate(path, original_name):
    """Run every content check. Nothing is written to the database."""
    errors = []
    if not original_name or not str(original_name).lower().endswith(".csv"):
        errors.append("File must end with .csv.")
    if not path.is_file():
        errors.append("File could not be read.")
        return _done(errors)
    if path.stat().st_size >= MAX_BYTES:
        errors.append("File must be under 2 MB.")
        return _done(errors)
    try:
        df = pd.read_csv(path)
    except Exception:
        errors.append("File could not be read.")
        return _done(errors)
    if len(df.columns) == 0:
        errors.append("File could not be read.")
        return _done(errors)

    errors.extend(_column_errors(df))
    ref = _reference()
    if "date" in df.columns:
        errors.extend(_date_errors(df, ref))
    if {"location", "resource_type"}.issubset(df.columns):
        errors.extend(_district_errors(df, ref))
    if {"location", "resource_type", "category", "unit"}.issubset(df.columns):
        errors.extend(_type_errors(df, ref))
    if {"location", "resource_type"}.issubset(df.columns):
        errors.extend(_number_errors(df))
    if errors:
        return _done(errors)
    preview, records = _rows(df, ref, original_name)
    return {"ok": True, "errors": [], "preview": preview, "records": records, "month": preview["month"]}


def _column_errors(df):
    missing = [col for col in COLUMNS if col not in df.columns]
    extra = [col for col in df.columns if col not in COLUMNS]
    errors = []
    if missing:
        word = "column" if len(missing) == 1 else "columns"
        errors.append(f"Missing {word}: {', '.join(missing)}.")
    if extra:
        word = "column" if len(extra) == 1 else "columns"
        errors.append(f"Extra {word}: {', '.join(extra)}.")
    return errors


def _date_errors(df, ref):
    errors = []
    expected, latest = ref["expected"], ref["latest"]
    if not expected:
        errors.append("The database has no months yet, so the next month cannot be checked.")
        return errors
    parsed = pd.to_datetime(df["date"], errors="coerce")
    if parsed.isna().any() and "location" in df.columns:
        names = _names(df.loc[parsed.isna(), "location"])
        errors.append(f"Date could not be read for: {names}.")
    elif parsed.isna().any():
        errors.append("Date could not be read for one or more rows.")
    valid = parsed.dropna()
    if valid.empty:
        errors.append(f"Expected month is {expected} (the month after {latest}). No usable dates were found.")
        return errors
    not_first = valid[valid.dt.day != 1]
    if not not_first.empty and "location" in df.columns:
        names = _names(df.loc[not_first.index, "location"])
        errors.append(f"Every date must be the 1st of the month. Not the 1st: {names}.")
    elif not not_first.empty:
        errors.append("Every date must be the 1st of the month.")
    months = sorted(set(valid.dt.strftime("%Y-%m")))
    if len(months) != 1:
        errors.append(
            f"Expected month is {expected} (the month after {latest}). "
            f"Every date must be in that single month. Found: {', '.join(months)}.")
    elif months[0] != expected:
        errors.append(f"Expected month is {expected} (the month after {latest}). This file is {months[0]}.")
    return errors


def _district_errors(df, ref):
    errors = []
    known = list(ref["districts"])
    known_set = set(known)
    locations = df["location"].map(_cell_str)
    unknown = sorted({name for name in locations if name and name not in known_set})
    types = df["resource_type"].map(_cell_str)
    missing_water, missing_food, dupes = [], [], []
    for name in known:
        for rt, missing in (("water", missing_water), ("food", missing_food)):
            count = int(((locations == name) & (types == rt)).sum())
            if count == 0:
                missing.append(name)
            elif count > 1:
                dupes.append(f"{name} ({rt})")
    for name in unknown:
        for rt in ("water", "food"):
            count = int(((locations == name) & (types == rt)).sum())
            if count > 1:
                dupes.append(f"{name} ({rt})")
    food_missing = set(missing_food)
    water_missing = set(missing_water)
    labels = [name for name in missing_water if name in food_missing]
    labels += [f"{name} (water)" for name in missing_water if name not in food_missing]
    labels += [f"{name} (food)" for name in missing_food if name not in water_missing]
    if labels:
        word = "district" if len(labels) == 1 else "districts"
        errors.append(f"Missing {word}: {', '.join(labels)}.")
    if unknown:
        word = "district" if len(unknown) == 1 else "districts"
        errors.append(f"Unknown {word}: {', '.join(unknown)}.")
    if dupes:
        word = "district" if len(dupes) == 1 else "districts"
        errors.append(f"Duplicate {word}: {', '.join(dupes)}.")
    return errors


def _type_errors(df, ref):
    errors = []
    for row in df.itertuples(index=False):
        loc = _cell_str(row.location) or "unknown district"
        rt = _cell_str(row.resource_type)
        if rt not in ("water", "food"):
            shown = rt or "blank"
            errors.append(f"{loc}: resource_type must be water or food (got {shown}).")
            continue
        allowed = ref["pairs"].get(rt, set())
        pair = (_cell_str(row.category), _cell_str(row.unit))
        if pair not in allowed:
            shown = " or ".join(f"category '{cat}', unit '{unit}'" for cat, unit in sorted(allowed)) or "a category already in the database"
            errors.append(f"{loc} ({rt}): category and unit must be {shown}.")
    return errors


def _number_errors(df):
    errors = []
    for row in df.itertuples(index=False):
        loc = _cell_str(getattr(row, "location", "")) or "unknown district"
        rt = _cell_str(getattr(row, "resource_type", ""))
        label = f"{loc} ({rt})" if rt else loc
        for col in ("available_quantity", "required_quantity", "rainfall_mm"):
            if hasattr(row, col):
                _require_non_negative(errors, label, col, getattr(row, col))
        if hasattr(row, "reservoir_pct"):
            _check_reservoir(errors, label, rt, row.reservoir_pct)
        if hasattr(row, "groundwater_level_m"):
            _check_groundwater(errors, label, rt, row.groundwater_level_m)
        if hasattr(row, "production_t"):
            _check_production(errors, label, rt, row.production_t)
    return errors


def _require_non_negative(errors, label, col, value):
    kind, number = _number(value)
    if kind == "blank":
        errors.append(f"{label}: {col} is blank.")
    elif kind == "bad":
        errors.append(f"{label}: {col} must be numeric.")
    elif number < 0:
        errors.append(f"{label}: {col} must not be negative.")


def _check_reservoir(errors, label, rt, value):
    kind, number = _number(value)
    if kind == "blank":
        if rt == "water":
            errors.append(f"{label}: reservoir_pct is blank.")
        return
    if kind == "bad":
        errors.append(f"{label}: reservoir_pct must be numeric.")
        return
    if number < 0 or number > 100:
        errors.append(f"{label}: reservoir_pct must be between 0 and 100.")


def _check_groundwater(errors, label, rt, value):
    kind, number = _number(value)
    if kind == "blank":
        if rt == "water":
            errors.append(f"{label}: groundwater_level_m is blank.")
        return
    if kind == "bad":
        errors.append(f"{label}: groundwater_level_m must be numeric.")
        return
    if number < 0:
        errors.append(f"{label}: groundwater_level_m must not be negative.")


def _check_production(errors, label, rt, value):
    kind, number = _number(value)
    if kind == "blank":
        if rt == "food":
            errors.append(f"{label}: production_t is blank.")
    elif kind == "bad":
        errors.append(f"{label}: production_t must be numeric.")


def _rows(df, ref, original_name):
    month = pd.Timestamp(df["date"].iloc[0]).strftime("%Y-%m")
    table, records = [], []
    for row in df.itertuples(index=False):
        cells = {}
        for col in COLUMNS:
            cells[col] = _display(getattr(row, col))
        table.append(cells)
        loc = _cell_str(row.location)
        records.append((
            ref["ids"][loc],
            _cell_str(row.resource_type),
            _cell_str(row.category),
            _cell_str(row.unit),
            pd.Timestamp(row.date).strftime("%Y-%m-%d"),
            _number(row.available_quantity)[1],
            _number(row.required_quantity)[1],
            _number(row.rainfall_mm)[1],
            _number(row.reservoir_pct)[1],
            _number(row.groundwater_level_m)[1],
            _number(row.production_t)[1],
            None if _is_blank(row.source) else str(row.source),
        ))
    preview = {
        "filename": original_name,
        "month": month,
        "rows": len(table),
        "columns": COLUMNS,
        "table": table,
    }
    return preview, records


def _reference():
    con = database.connect()
    try:
        latest = con.execute("SELECT MAX(date) FROM resource_data").fetchone()[0]
        districts = [row[0] for row in con.execute("SELECT location FROM locations ORDER BY location")]
        pairs = {}
        for rt, cat, unit in con.execute("SELECT DISTINCT resource_type, category, unit FROM resource_data"):
            pairs.setdefault(rt, set()).add((cat, unit))
        ids = dict(con.execute("SELECT location, location_id FROM locations"))
    finally:
        con.close()
    latest_ym = expected = None
    if latest:
        latest_ts = pd.Timestamp(latest)
        latest_ym = latest_ts.strftime("%Y-%m")
        expected = (latest_ts.to_period("M") + 1).to_timestamp().strftime("%Y-%m")
    return {"latest": latest_ym, "expected": expected, "districts": districts, "pairs": pairs, "ids": ids}


def _backup_db():
    if database.is_postgres():
        return
    folder = Path("backups")
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    shutil.copy2(database.DB_PATH, folder / f"database_before_{stamp}.db")


def _pending_name():
    try:
        name = PENDING_NAME.read_text(encoding="utf-8").strip()
    except OSError:
        name = ""
    return _safe_name(name) if name else "pending.csv"


def _safe_name(filename):
    return (filename or "").replace("\\", "/").split("/")[-1].strip()


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _names(values):
    names = sorted({_cell_str(value) for value in values if _cell_str(value)})
    return ", ".join(names) if names else "one or more rows"


def _is_blank(value):
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    try:
        return bool(pd.isna(value))
    except TypeError:
        return False


def _cell_str(value):
    if _is_blank(value):
        return ""
    return str(value).strip()


def _display(value):
    if _is_blank(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return value


def _number(value):
    if _is_blank(value):
        return "blank", None
    if isinstance(value, str):
        value = value.strip()
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "bad", None
    if math.isnan(number):
        return "blank", None
    return "ok", number


def _done(errors):
    return {"ok": False, "errors": errors, "preview": None, "records": None, "month": None}
