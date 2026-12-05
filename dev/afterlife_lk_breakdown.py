#!/usr/bin/env python3
"""Exact breakdown: of the games carrying the scenario's [leaderkill], how does
the NEW rule decide each?"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats.store import Store  # noqa: E402

con = Store(ROOT.parent / "var" / "store").connect()
rows = {f: (s, r, l) for f, s, r, l in con.execute(
    "SELECT file, decision_source, decision_reason, loser_side FROM games "
    "WHERE kind='afterlife_rated'").fetchall()}
con.close()
recs = [json.loads(x) for x in (ROOT / "lk_signals.jsonl").open()]

c = Counter()
for r in recs:
    has_lk = bool(r.get("kills"))
    if not has_lk:
        continue
    s, reason, _l = rows[r["file"]]
    c[s or reason] += 1
print("games carrying [leaderkill]:", sum(c.values()))
for k, v in c.most_common():
    print(f"  {v:7d}  {k}")
