#!/usr/bin/env python3
"""Test the stateful 'game ends at leader death' reconstruction heuristic.

For each 2p replay:
  - leader types + controllers from [side]
  - surrenders from [surrender]
  - the LAST few attack commands (attacker_type, defender_type, from_side)
Then check whether the final attack's attacker/defender matches a leader type.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402


def sides_of(root):
    scen = root.child("scenario")
    out = {}
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                out[n] = {"type": s.get("type"), "ctrl": s.get("controller"),
                          "player": s.get("current_player")}
    return out


def attacks_of(root):
    atts = []
    for tag, node in root.children:
        if tag != "replay":
            continue
        for ctag, cmd in node.children:
            a = cmd.child("attack")
            if a is None:
                continue
            atts.append({"from": cmd.get("from_side"),
                         "att": a.get("attacker_type"),
                         "def": a.get("defender_type"),
                         "turn": a.get("turn")})
    return atts


def surrenders(root):
    out = []
    for tag, node in root.children:
        if tag != "replay":
            continue
        for ctag, cmd in node.children:
            s = cmd.child("surrender")
            if s is not None:
                out.append(s.get("side_number"))
    return out


for p in sorted(Path(__file__).resolve().parent.glob("replays/*.bz2")):
    root = wml.parse(load_text(p))
    sides = sides_of(root)
    atts = attacks_of(root)
    surs = surrenders(root)
    if len(sides) != 2:
        # still show
        pass
    lt = {n: d["type"] for n, d in sides.items()}
    print(f"\n### {p.name[:46]}")
    print(f"  leader types: {lt}")
    print(f"  surrenders: {surs}")
    if atts:
        a = atts[-1]
        match = []
        if a["def"] in lt.values():
            who = [n for n, t in lt.items() if t == a["def"]]
            match.append(f"DEFENDER {a['def']!r}=leader of side {who}  -> that side lost")
        if a["att"] in lt.values():
            who = [n for n, t in lt.items() if t == a["att"]]
            match.append(f"ATTACKER {a['att']!r}=leader of side {who}  -> possible retaliation death")
        print(f"  last attack: {a}")
        print(f"  reconstruction: {match or 'NO leader-type match on final attack'}")
        print(f"  last 3 attacks: {atts[-3:]}")
