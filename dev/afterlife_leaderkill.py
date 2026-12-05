#!/usr/bin/env python3
"""Is there an in-replay leaderkill signal, and what precedes a terminal input?"""
import bz2
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import collect_commands  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"


def main():
    files = sorted(OUT.glob("*.bz2"))
    lk_cmd = Counter()       # leaderkill as a command child
    lk_raw = Counter()       # leaderkill occurrences in raw
    leader_side_vals = Counter()
    fire_event_names = Counter()
    # for terminal input: what is the command just before it, and its from_side
    before_input = Counter()
    input_from_side = Counter()
    last_three_before_input = Counter()
    for p in files:
        raw = bz2.decompress(p.read_bytes()).decode("utf-8", "replace")
        lk_raw[raw.count("[leaderkill]")] += 1
        root = wml.parse(raw)
        cmds = collect_commands(root)
        for c in cmds:
            for t, ch in c.children:
                if t == "leaderkill":
                    lk_cmd[1] += 1
                    leader_side_vals[ch.get("leader_side")] += 1
                if t == "fire_event":
                    fire_event_names[ch.get("name", "")] += 1
        # terminal input analysis
        term = None
        for c in reversed(cmds):
            if c.children:
                term = c
                break
        if term is not None and term.child("input") is not None:
            input_from_side[term.get("from_side")] += 1
            # preceding commands
            i = cmds.index(term)
            prev = cmds[max(0, i - 4):i]
            tags = tuple(tuple(t for t, _ in c.children) for c in prev)
            last_three_before_input[tags] += 1
            for c in prev[-2:]:
                for t, ch in c.children:
                    before_input[t] += 1
    print(f"files: {len(files)}")
    print("raw [leaderkill] count distribution:", dict(lk_raw))
    print("leaderkill as command child (total):", dict(lk_cmd))
    print("leader_side values:", dict(leader_side_vals))
    print("fire_event names:", dict(fire_event_names.most_common(20)))
    print("\nterminal input from_side:", dict(input_from_side))
    print("tags in the 2 commands before terminal input:", dict(before_input))
    print("\nlast-4 tags before terminal input (top 15):")
    for k, v in last_three_before_input.most_common(15):
        print(f"  {v:4d}  {k}")


if __name__ == "__main__":
    main()
