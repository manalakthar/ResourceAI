"""Load a monthly history CSV into database.db.   python scripts/build_db.py [history.csv]
Default is the simulated demo history; later pass your real cleaned file instead.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from modules.database import build_db

path = sys.argv[1] if len(sys.argv) > 1 else "data/sample/demo_history.csv"
print(f"Loaded {build_db(path)} rows from {path} into database.db")
