#!/usr/bin/env python3
"""Run the existing decide() on Afterlife Rated replays; inspect terminal shapes."""
import bz2
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import decide_text  # noqa: E402
from wesnothstats.parse import collect_commands, terminal_command  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"


def main():
    files = sorted(OUT.glob("*.bz2"))
    reasons = Counter()
    sources = Counter()
    term_kinds = Counter()
    term_attack_leaders = Counter()
    n = 0
    for p in files:
        n += 1
        text = bz2.decompress(p.read_bytes()).decode("utf-8", "replace")
        g = decide_text(text, file=p.name)
        reasons[(g.decision_reason, g.decision_source or "-")] += 1
        if g.decided:
            sources[g.decision_source] += 1
        root = wml.parse(text)
        cmds = collect_commands(root)
        t = terminal_command(cmds)
        kinds = [k for k, _ in t.children] if t else []
        term_kinds[kinds[0] if kinds else "<none>"] += 1
        a = t.child("attack") if t is not None else None
        if a is not None:
            lt = {s.leader_type for s in g.sides if s.leader_type}
            att = a.get("attacker_type", "")
            dfn = a.get("defender_type", "")
            term_attack_leaders[(att in lt, dfn in lt)] += 1
    print(f"files: {n}")
    print("\ndecision (reason, source):")
    for k, v in reasons.most_common():
        print(f"  {v:5d}  {k}")
    print("\nterminal command kind:")
    for k, v in term_kinds.most_common(20):
        print(f"  {v:5d}  {k}")
    print("\nterminal attack (attacker_is_leader, defender_is_leader):", dict(term_attack_leaders))
    print("\nall leader types seen:")
    lt = Counter()
    for p in files:
        g = decide_text(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"), file=p.name)
        for s in g.sides:
            lt[(s.number, s.leader_type, s.controller)] += 1
    for k, v in lt.most_common(30):
        print(f"  {v:4d}  {k}")


if __name__ == "__main__":
    main()
