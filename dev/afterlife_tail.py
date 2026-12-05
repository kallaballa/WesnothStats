#!/usr/bin/env python3
"""Dump the tail and all non-server speaks of Afterlife Rated replays.

Goal: find how a Rated game ends and whether a result/winner is embedded.
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"


def commands(root):
    out = []
    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                out.append(child)
            walk(child)
    walk(root)
    return out


def load(p):
    import bz2
    return wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))


last_kinds = Counter()
last_children = Counter()
speaks = Counter()
afterbot_speak = Counter()
titles = []
n = 0
for p in sorted(OUT.glob("*.bz2")):
    n += 1
    root = load(p)
    cmds = commands(root)
    # non-server speaks
    for c in cmds:
        sp = c.child("speak")
        if sp and sp.get("id") != "server":
            speaks[(sp.get("id"), sp.get("message", "")[:80])] += 1
    # last few commands
    tail = cmds[-6:] if len(cmds) >= 6 else cmds
    if cmds:
        last_kinds[tuple(t for t, _ in cmds[-1].children)] += 1
        last_children[tuple(t for c in cmds[-3:] for t, _ in c.children)] += 1

print(f"files: {n}")
print("\n=== last command child tags ===")
for k, v in last_kinds.most_common(20):
    print(f"  {v:4d}  {k}")
print("\n=== last 3 commands' child tags ===")
for k, v in last_children.most_common(20):
    print(f"  {v:4d}  {k}")
print("\n=== non-server speaks (top 40) ===")
for k, v in speaks.most_common(40):
    print(f"  {v:4d}  {k}")

# dump one full tail
p = sorted(OUT.glob("*.bz2"))[0]
root = load(p)
cmds = commands(root)
print(f"\n=== full tail of {p.name} ({len(cmds)} commands) ===")
for c in cmds[-25:]:
    print("  cmd", c.attrs, [(t, ch.attrs) for t, ch in c.children])
print("\n=== top-level modifications / era snippet ===")
for tag, ch in root.children:
    if tag in ("modification", "era"):
        print(" ", tag, list(ch.attrs.items())[:8])
