#!/usr/bin/env python3
"""Decisive check: do replays carry [snapshot]/[replay_start] leader state that
could reveal whether a leader died? Writes /tmp/snapshots.txt."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

L = []
def out(*a):
    L.append(" ".join(str(x) for x in a))

def leaders_of(side):
    ls = []
    for tag, u in side.children:
        if tag == "unit" and u.get_bool("canrecruit", False):
            ls.append((u.get("id"), u.get("type"), u.get("hitpoints"),
                       u.get("side"), u.get("x"), u.get("y")))
    return ls

replays = sorted(Path(__file__).resolve().parent.glob("replays/*.bz2"))
for p in replays:
    root = wml.parse(load_text(p))
    top = [t for t, _ in root.children]
    n_snap = top.count("snapshot")
    n_rs = top.count("replay_start")
    out("=" * 70)
    out(f"{p.name}")
    out(f"  top-level tags: {top}")
    # replay_start
    for rs in root.children_named("replay_start"):
        out(f"  [replay_start] sides={len(rs.children_named('side'))}")
        for s in rs.children_named("side"):
            out(f"    side={s.get('side')} player={s.get('current_player')!r} "
                f"ctrl={s.get('controller')!r} lost={s.get('lost')!r} "
                f"leaders={leaders_of(s)}")
    # snapshots
    snaps = root.children_named("snapshot")
    for i, sn in enumerate(snaps):
        out(f"  [snapshot #{i}] sides={len(sn.children_named('side'))}")
        for s in sn.children_named("side"):
            out(f"    side={s.get('side')} player={s.get('current_player')!r} "
                f"ctrl={s.get('controller')!r} lost={s.get('lost')!r} "
                f"leaders={leaders_of(s)}")
    # carryover with units
    for cs in root.children_named("carryover_sides_start"):
        sides = cs.children_named("side")
        if sides:
            out(f"  [carryover_sides_start] sides={len(sides)}")
            for s in sides:
                out(f"    side={s.get('side')} player={s.get('current_player')!r} "
                    f"lost={s.get('lost')!r} leaders={leaders_of(s)}")

Path("/tmp/snapshots.txt").write_text("\n".join(L))
print("\n".join(L[:150]))
print("\nwrote /tmp/snapshots.txt")
