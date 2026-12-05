#!/usr/bin/env python3
"""Does the terminal leader-kill attack really end the game?

For each leader_death case, check whether any *real* action (move/attack/
end_turn/init_side/recruit) follows the last attack. If so, the game continued
and the hit was not fatal -> a guarded rule must reject it.
"""
import bz2
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import collect_commands  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"
REAL = {"move", "attack", "end_turn", "init_side", "recruit"}


def main():
    files = sorted(OUT.glob("*.bz2"))
    after = Counter()
    for p in files:
        root = wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))
        scen = root.child("scenario")
        hl = {s.get_int("side", 0): s.get("type", "") for s in
              (scen.children_named("side") if scen else [])
              if s.get("controller") == "human"}
        cmds = collect_commands(root)
        # last attack index
        li = None
        for i, c in enumerate(cmds):
            if c.child("attack") is not None:
                li = i
        if li is None:
            continue
        la = cmds[li].child("attack")
        at, dt = la.get("attacker_type", ""), la.get("defender_type", "")
        hit = at in hl.values() or dt in hl.values()
        if not hit:
            continue
        # real actions after li
        real_after = 0
        for c in cmds[li + 1:]:
            if any(t in REAL for t, _ in c.children):
                real_after += 1
        after[min(real_after, 5)] += 1
    print("real actions AFTER the terminal leader-hit (capped at 5):")
    for k, v in sorted(after.items()):
        print(f"  after={k}: {v}")


if __name__ == "__main__":
    main()
