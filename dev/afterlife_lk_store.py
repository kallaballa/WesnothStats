#!/usr/bin/env python3
"""Decision distribution of the Afterlife corpora, straight from the store."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats.store import Store  # noqa: E402

con = Store(ROOT.parent / "var" / "store").connect()
print("== by kind ==")
for row in con.execute(
        "SELECT kind, COUNT(*) n FROM games GROUP BY 1 ORDER BY 2 DESC").fetchall():
    print("  ", row)
print("== afterlife_rated by decision_source / reason ==")
for row in con.execute(
        "SELECT decision_source, decision_reason, COUNT(*) n FROM games "
        "WHERE kind='afterlife_rated' GROUP BY 1,2 ORDER BY 3 DESC").fetchall():
    print("  ", row)
print("== afterlife_rated decided by loser_side ==")
for row in con.execute(
        "SELECT loser_side, COUNT(*) n FROM games "
        "WHERE kind='afterlife_rated' AND decided GROUP BY 1 ORDER BY 1").fetchall():
    print("  ", row)
con.close()
