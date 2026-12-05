#!/usr/bin/env python3
"""Impact of first-strike on the terminal-attack rule.

For each 1.18 ladder game whose terminal meaningful command is an [attack],
classify: is the leader the ATTACKER, the DEFENDER, or BOTH?
  - exactly one is a leader  -> that one died (game ended at its death) => safe
  - both are leaders         -> which died needs firststrike/HP => ambiguous
  - earlier attacker-leader death missed by a defender-only rule => firststrike case
Also scan the whole corpus for terminal attacks where the ATTACKER is a leader
(retaliation-death shape) so we size the false-negative risk.
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

OUT = ROOT / "ladder_replays18"

cats = Counter()
examples = {}
attacker_leader_cases = []

for p in sorted(OUT.glob("*.bz2")):
    root = wml.parse(load_text(p))
    leaders = {}
    scen = root.child("scenario")
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                leaders[n] = s.get("type")
    ltypes = set(leaders.values())

    cmds = []
    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                cmds.append(child)
            walk(child)
    walk(root)
    meaningful = [c for c in cmds if not c.child("random_seed") and not c.child("countdown_update")]
    if not meaningful:
        continue
    last = meaningful[-1]
    a = last.child("attack")
    if a is None:
        continue

    att, dfn = a.get("attacker_type"), a.get("defender_type")
    att_is_leader = att in ltypes
    def_is_leader = dfn in ltypes
    if att_is_leader and def_is_leader:
        c = "BOTH leaders (needs firststrike to disambiguate)"
    elif def_is_leader:
        c = "defender is leader -> defender died (safe, defender-only rule works)"
    elif att_is_leader:
        c = "ATTACKER is leader -> attacker died (defender-only rule MISSES; firststrike shape)"
        attacker_leader_cases.append(p.name)
    else:
        c = "neither is leader (game did not end here)"
    cats[c] += 1
    examples.setdefault(c, (p.name, att, dfn, leaders))

print("terminal-attack cases by shape:")
for k, v in cats.most_common():
    print(f"  {v:4d}  {k}")
print("\nexamples:")
for k, (nm, att, dfn, ld) in examples.items():
    print(f"  {k}\n     {nm}: attacker={att!r} defender={dfn!r} leaders={ld}")

print(f"\nattacker-is-leader cases: {len(attacker_leader_cases)} -> {attacker_leader_cases}")

# Also: how often across ALL games does the terminal attack have the attacker as
# a leader (retaliation death) vs defender (normal kill)?
print("\n=== ALL terminal attacks (any game), attacker/defender leader status ===")
allc = Counter()
for p in sorted(OUT.glob("*.bz2")):
    root = wml.parse(load_text(p))
    leaders = set()
    scen = root.child("scenario")
    if scen:
        for s in scen.children_named("side"):
            if s.get("type"):
                leaders.add(s.get("type"))
    cmds = []
    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                cmds.append(child)
            walk(child)
    walk(root)
    meaningful = [c for c in cmds if not c.child("random_seed") and not c.child("countdown_update")]
    if not meaningful:
        continue
    a = meaningful[-1].child("attack")
    if a is None:
        allc["terminal cmd not an attack"] += 1
        continue
    att, dfn = a.get("attacker_type"), a.get("defender_type")
    key = ("att_leader" if att in leaders else "att_normal",
           "def_leader" if dfn in leaders else "def_normal")
    allc[key] += 1
for k, v in allc.most_common():
    print(f"  {v:4d}  {k}")
