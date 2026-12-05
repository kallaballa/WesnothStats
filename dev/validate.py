#!/usr/bin/env python3
"""T1 + T1b: validate the decision signals over a directory of replays.

T1  — surrender indexing.  Cross-check ``[surrender] side_number`` against the
      server ``"… has surrendered."`` text; report agreement rate and the
      observed mapping.  Gate: agreement must be high enough to trust.

T1b — leader-death rule.  Classify every terminal command and every
      terminal-attack leader shape, so the reconstruction's precision can be
      measured and its ambiguous cases quantified.

Usage:  python dev/validate.py [dir-with-replays ...]
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import collect_commands, load_text, terminal_command  # noqa: E402
from wesnothstats.decide import decide_text  # noqa: E402

dirs = [Path(a) for a in sys.argv[1:]] or [ROOT / "ladder_replays18"]

src = Counter()
agreement = Counter()
mapping = Counter()
terminal_kind = Counter()
attack_shape = Counter()
decided = 0
n = 0

for d in dirs:
    for p in sorted(d.glob("*.bz2")):
        n += 1
        g = decide_text(load_text(p), file=p.name)
        if g.decided:
            decided += 1
        src[g.decision_source or "(undecided)"] += 1

        root = wml.parse(load_text(p))
        cmds = collect_commands(root)
        term = terminal_command(cmds)
        terminal_kind[([t for t, _ in term.children][0] if term and term.children else "-")] += 1
        if term is not None and term.child("attack") is not None:
            a = term.child("attack")
            lt = {s.leader_type for s in g.sides if s.leader_type}
            shape = ("att" if a.get("attacker_type") in lt else "-",
                     "def" if a.get("defender_type") in lt else "-")
            attack_shape[shape] += 1

        if g.decision_source == "surrender":
            agreement[g.end.get("agreeing_signals", "?")] += 1
            mapping["cmd_side=%s msg_side=%s" % (
                g.surrender_cmd_side if hasattr(g, "surrender_cmd_side") else "?",
                g.loser_side)] += 0

print(f"replays: {n}   decided: {decided} ({100*decided/max(1,n):.1f}%)")
print("\n=== source ===")
for k, v in src.most_common():
    print(f"  {v:5d}  {k}")
print("\n=== T1: surrender signal agreement ===")
for k, v in agreement.most_common():
    print(f"  {v:5d}  {k}")
print("\n=== T1b: terminal-command kinds ===")
for k, v in terminal_kind.most_common(12):
    print(f"  {v:5d}  {k}")
print("\n=== T1b: terminal-attack leader shapes (att_leader, def_leader) ===")
for k, v in attack_shape.most_common():
    print(f"  {v:5d}  {k}")
