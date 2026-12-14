"""Run every named query in sql/queries.sql and print the results as tables.

Usage:  python sql/run_queries.py              (all queries)
        python sql/run_queries.py top_zones    (one query)
"""
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_queries(path=ROOT / "sql" / "queries.sql"):
    """Return {name: sql} from '-- name: xyz' blocks."""
    parts = re.split(r"^-- name:\s*(\w+)\s*$", path.read_text(), flags=re.M)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


def print_table(cursor):
    cols = [c[0] for c in cursor.description]
    rows = [["" if v is None else str(v) for v in r] for r in cursor.fetchall()]
    widths = [max(len(c), *(len(r[i]) for r in rows)) if rows else len(c) for i, c in enumerate(cols)]
    print("  ".join(c.ljust(w) for c, w in zip(cols, widths)))
    print("  ".join("-" * w for w in widths))
    for r in rows:
        print("  ".join(v.ljust(w) for v, w in zip(r, widths)))


if __name__ == "__main__":
    con = sqlite3.connect(ROOT / "ebolaguard.db")
    queries = load_queries()
    wanted = sys.argv[1:] or list(queries)
    for name in wanted:
        print(f"\n=== {name} ===")
        print_table(con.execute(queries[name]))
