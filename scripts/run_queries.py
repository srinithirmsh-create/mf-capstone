"""
Runs every query in sql/queries.sql against data/db/bluestock_mf.db and prints the results.

    python scripts/run_queries.py
"""
import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "db" / "bluestock_mf.db"
QUERIES_PATH = ROOT / "sql" / "queries.sql"

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 20)


def split_queries(sql_text):
    """Split the file into (title, sql) pairs using the '-- Q<n>.' comment headers."""
    parts = re.split(r"^-- (Q\d+\..*)$", sql_text, flags=re.MULTILINE)
    return [(parts[i].strip(), parts[i + 1].strip().rstrip(";")) for i in range(1, len(parts), 2)]


def main():
    if not DB_PATH.exists():
        print(f"Database not found at {DB_PATH}. Run: python scripts/etl_pipeline.py")
        return 1
    queries = split_queries(QUERIES_PATH.read_text(encoding="utf-8"))
    failed = 0
    with sqlite3.connect(DB_PATH) as conn:
        for title, sql in queries:
            print("\n" + "=" * 90 + f"\n{title}\n" + "=" * 90)
            try:
                print(pd.read_sql_query(sql, conn).to_string(index=False))
            except Exception as e:
                failed += 1
                print(f"FAILED: {e}")
    print(f"\n{len(queries) - failed} of {len(queries)} queries ran successfully.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
