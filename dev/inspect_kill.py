#!/usr/bin/env python3
"""Inspect terminal [kill] commands across the 1.18 ladder corpus."""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

OUT = ROOT / "ladder_replays18"


def commands(root):
    out = []
    def walk(n):
        for t, c in n.children:
            if t == "command":
                out.append(c)
            walk(c)
    walk(root)
    return out


def terminal(cmds):
    keep = [c for c in cmds if not all(t in ("random_seed", "countdown_update") for t, _ in c.children)]
    return keep[-1] if keep else None


def render(n, ind=0):
    pad = "  " * ind
    for k, v in n.attrs.items():
        vv = v if len(v) < 80 else v[:77] + "..."
        print(f"{pad}{k}={vv!r}")
    for t, c in n.children:
        print(f"{pad}[{t}]")
        render(c, ind + 1)
        print(f"{pad}[/{t}]")


shapes = Counter()
shown = 0
for p in sorted(OUT.glob("*.bz2")):
    root = wml.parse(load_text(p))
    cmds = commands(root)
    t = terminal(cmds)
    if t is None:
        continue
    k = t.child("kill")
    if k is None:
        continue
    shapes[tuple(sorted(k.attrs)) + tuple(sorted(x for x, _ in k.children))] += 1
    if shown < 6:
        shown += 1
        scen = root.child("scenario")
        ld = {s.get_int("side"): s.get("type") for s in (scen.children_named("side") if scen else [])}
        print("=" * 70)
        print(p.name, "leaders:", ld)
        print("cmd attrs:", t.attrs)
        render(k, 1)
print("\n\nkill shapes:", dict(shapes))
