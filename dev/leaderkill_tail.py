#!/usr/bin/env python3
"""Games whose LAST meaningful command is an attack: dump the tail verbatim."""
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
        vv = v if len(v) < 60 else v[:57] + "..."
        print(f"{pad}{k}={vv!r}")
    for t, c in n.children:
        print(f"{pad}[{t}]")
        render(c, ind + 1)
        print(f"{pad}[/{t}]")


n_shown = 0
for p in sorted(OUT.glob("*.bz2")):
    root = wml.parse(load_text(p))
    leader = {}
    scen = root.child("scenario")
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                leader[n] = s.get("type")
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
    if a.get("defender_type") not in leader.values():
        continue
    n_shown += 1
    print("=" * 70)
    print(p.name, " leaders:", leader)
    print("--- last 2 meaningful commands ---")
    for c in meaningful[-2:]:
        render(c)
        print("  ~~~")
    if n_shown >= 3:
        break
print("shown:", n_shown)
