#!/usr/bin/env python3
"""Validate: does the scenario's [leaderkill] agree with the reconstruction's
'trustworthy' defender role and disagree with the first-strike attacker role?"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats.store import Store  # noqa: E402

con = Store(ROOT.parent / "var" / "store").connect()
rows = {f: (s, json.loads(e)) for f, s, e in con.execute(
    "SELECT file, decision_source, \"end\" FROM games WHERE kind='afterlife_rated'").fetchall()}
con.close()

recs = [json.loads(x) for x in (ROOT / "lk_signals.jsonl").open()]
c = Counter()
for r in recs:
    src, end = rows.get(r["file"], ("", {}))
    lk = r.get("kills", [])
    lkside = int(lk[0]) if len(lk) == 1 else None
    if src != "leader_death":
        continue
    role = end.get("victim_role")
    if lkside is None:
        c[(role, "no_leaderkill")] += 1
    else:
        c[(role, "agree" if str(r["loser"]) == str(lkside) else "DISAGREE")] += 1
print("reconstruction victim_role vs [leaderkill]:")
for k, v in c.most_common():
    print(f"  {v:7d}  {k}")
