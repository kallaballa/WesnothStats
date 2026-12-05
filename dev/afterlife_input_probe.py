#!/usr/bin/env python3
"""What are the terminal-`input` Afterlife games? Dump their tails and leaders."""
import bz2
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import collect_commands, terminal_command  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"


def human_leaders(root):
    scen = root.child("scenario")
    out = {}
    if scen:
        for s in scen.children_named("side"):
            if (s.get("controller") or "") == "human" and s.get("type"):
                out[s.get_int("side", 0)] = s.get("type")
    return out


def main():
    files = sorted(OUT.glob("*.bz2"))
    shown = 0
    input_attacks = Counter()
    input_cases = 0
    for p in files:
        root = wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))
        cmds = collect_commands(root)
        t = terminal_command(cmds)
        if t is None or t.child("input") is None:
            continue
        input_cases += 1
        hl = human_leaders(root)
        # find the most recent attack before the terminal command
        idx = cmds.index(t)
        prev = cmds[:idx]
        att = None
        for c in reversed(prev):
            a = c.child("attack")
            if a is not None:
                att = (c.get("from_side"), a.get("attacker_type"), a.get("defender_type"))
                break
        if att:
            _, at, dt = att
            input_attacks[(at in hl.values(), dt in hl.values(),
                           hl and (at in hl.values() or dt in hl.values()))] += 1
        if shown < 6:
            shown += 1
            print(f"===== {p.name} =====")
            print("  human leaders:", hl)
            for c in cmds[-10:]:
                ch = [(tt, dict(cc.attrs)) for tt, cc in c.children]
                print("   ", dict(c.attrs), ch)
    print(f"\nterminal-input cases: {input_cases}")
    print("(att is human leader, def is human leader, either):", dict(input_attacks))


if __name__ == "__main__":
    main()
