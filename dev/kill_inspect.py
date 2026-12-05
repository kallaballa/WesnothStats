#!/usr/bin/env python3
"""Examine games whose last command is [kill]: what does the kill target?"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

OUT = ROOT / "ladder_replays18"


def render(n, ind=0):
    pad = "  " * ind
    for k, v in n.attrs.items():
        vv = v if len(v) < 70 else v[:67] + "..."
        print(f"{pad}{k}={vv!r}")
    for t, c in n.children:
        print(f"{pad}[{t}]")
        render(c, ind + 1)
        print(f"{pad}[/{t}]")


shown = 0
for p in sorted(OUT.glob("*.bz2")):
    root = wml.parse(load_text(p))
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
    if not last.child("kill"):
        continue
    shown += 1
    if shown > 4:
        break
    # leaders
    leader = {}
    scen = root.child("scenario")
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                leader[n] = (s.get("type"), s.get("current_player"))
    print("=" * 70)
    print(p.name, " leaders:", leader)
    print("--- LAST command (the kill) ---")
    render(last)
    print("--- 2 commands before ---")
    for c in meaningful[-3:-1]:
        render(c)
        print("  ~~~")
