#!/usr/bin/env python3
"""Characterise the undecided buckets (dropped / no_end / no_play).

The next coverage lever is ``dropped`` (1,923) and ``no_end`` (299).  This
dumps, per reason: the terminal command kind, whether the terminal attack names
a leader, the turn-count mix, and (for dropped) whether the "has left the game"
message precedes or follows the last real action.  Pure CPU, files only.

Usage:  python dev/bucket_audit.py
"""
from __future__ import annotations

import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import (  # noqa: E402
    load_text, collect_commands, terminal_command, extract_sides,
)
from wesnothstats.decide import decide_text  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"
STORE = ROOT.parent / "var" / "store" / "games"
REAL_ACTIONS = {"move", "attack", "end_turn", "init_side", "recruit"}


def files(reason: str) -> list[str]:
    import duckdb
    con = duckdb.connect()
    con.execute(
        f"CREATE VIEW raw AS SELECT *, filename AS _shard "
        f"FROM read_parquet('{STORE}/*.parquet', filename=true)")
    con.execute("CREATE VIEW g AS SELECT * EXCLUDE _shard FROM raw "
                "QUALIFY row_number() OVER (PARTITION BY file ORDER BY _shard DESC)=1")
    rows = con.execute(
        "SELECT file FROM g WHERE decision_reason=?", [reason]).fetchall()
    con.close()
    return sorted(r[0] for r in rows)


def last_index_of(commands, pred) -> int | None:
    idx = None
    for i, c in enumerate(commands):
        if pred(c):
            idx = i
    return idx


def audit(reason: str) -> dict:
    term_kind = collections.Counter()
    lead_in_combat = collections.Counter()
    turns = collections.Counter()
    leave_order = collections.Counter()
    n = 0
    for name in files(reason):
        p = REPLAYS / name
        if not p.exists():
            continue
        text = load_text(p)
        root = wml.parse(text)
        cmds = collect_commands(root)
        sides = extract_sides(root)
        g = decide_text(text, file=name)
        n += 1
        term = terminal_command(cmds)
        tags = [t for t, _ in term.children] if term and term.children else []
        term_kind[tags[0] if tags else "(none)"] += 1
        if term is not None and term.child("attack") is not None:
            a = term.child("attack")
            lt = {s.leader_type for s in sides if s.leader_type}
            hit = ("att" if a.get("attacker_type") in lt else "") + \
                  ("def" if a.get("defender_type") in lt else "")
            lead_in_combat[hit or "(no leader)"] += 1
        turns["0-1" if g.turns_played <= 1 else "2+"] += 1

        attack_idx = last_index_of(cmds, lambda c: c.child("attack") is not None)
        leave_idx = None
        for i, c in enumerate(cmds):
            sp = c.child("speak")
            if sp is not None and sp.get("id") == "server" \
                    and "has left the game" in (sp.get("message") or ""):
                if leave_idx is None:
                    leave_idx = i
        if leave_idx is None:
            leave_order["no_leave_msg"] += 1
        elif attack_idx is None:
            leave_order["leave_no_attack"] += 1
        elif leave_idx < attack_idx:
            leave_order["leave_before_last_attack"] += 1
        else:
            leave_order["leave_after_or_at_last_attack"] += 1
    return {"n": n, "terminal_kind": dict(term_kind.most_common()),
            "terminal_attack_leader": dict(lead_in_combat),
            "turns": dict(turns), "leave_order": dict(leave_order)}


def main() -> None:
    import json
    for reason in ("dropped", "no_end"):
        print(f"=== {reason} ===")
        print(json.dumps(audit(reason), indent=2))


if __name__ == "__main__":
    main()
