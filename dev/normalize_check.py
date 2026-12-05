#!/usr/bin/env python3
"""Would a normalised leader-type match recover extra terminal kills?

The side block records a leader type with era noise (``L_`` prefix and a
`` Ladder_N`` suffix); the terminal ``[attack]`` may record the same unit
without it.  The decision rule matches the two types **exactly**.  This probes
whether relaxing the match (strip ``L_`` and `` Ladder_N`` on both sides) would
turn any currently-undecided game into a leader death - i.e. whether exact
matching is losing real kills, or the undecided buckets are genuinely
undecidable.

Usage:  python dev/normalize_check.py
"""
from __future__ import annotations

import collections
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import (  # noqa: E402
    load_text, collect_commands, terminal_command, extract_sides,
)

REPLAYS = ROOT.parent / "var" / "replays"
STORE = ROOT.parent / "var" / "store" / "games"

_SUFFIX = re.compile(r"\s+Ladder_\d+\s*$")


def norm(t: str) -> str:
    t = (t or "").strip()
    t = t.removeprefix("L_")
    t = _SUFFIX.sub("", t)
    return t


def files_for(where: str, limit: int = 0) -> list[str]:
    import duckdb
    con = duckdb.connect()
    con.execute(
        f"CREATE VIEW raw AS SELECT *, filename AS _shard "
        f"FROM read_parquet('{STORE}/*.parquet', filename=true)")
    con.execute("CREATE VIEW g AS SELECT * EXCLUDE _shard FROM raw "
                "QUALIFY row_number() OVER (PARTITION BY file ORDER BY _shard DESC)=1")
    rows = con.execute("SELECT file FROM g WHERE " + where).fetchall()
    con.close()
    names = sorted(r[0] for r in rows)
    return names[:limit] if limit else names


def main() -> None:
    for reason in ("dropped", "no_end"):
        recovered = []
        n = 0
        for name in files_for(f"decision_reason='{reason}'"):
            p = REPLAYS / name
            if not p.exists():
                continue
            n += 1
            root = wml.parse(load_text(p))
            cmds = collect_commands(root)
            term = terminal_command(cmds)
            if term is None or term.child("attack") is None:
                continue
            a = term.child("attack")
            sides = extract_sides(root)
            played = [s for s in sides if s.player]
            if len(played) != 2:
                continue
            leaders = {s.number: norm(s.leader_type) for s in played if s.leader_type}
            att = norm(a.get("attacker_type", "") or "")
            dfn = norm(a.get("defender_type", "") or "")
            att_hit = [k for k, v in leaders.items() if v and v == att]
            def_hit = [k for k, v in leaders.items() if v and v == dfn]
            if (len(def_hit) == 1 and not att_hit) or (len(att_hit) == 1 and not def_hit):
                recovered.append((name, a.get("attacker_type"), a.get("defender_type"),
                                  [(s.number, s.leader_type) for s in played]))
        print(f"=== {reason}: n={n}, normalised-match recoverable={len(recovered)}")
        for r in recovered[:20]:
            print("   ", r)


if __name__ == "__main__":
    main()
