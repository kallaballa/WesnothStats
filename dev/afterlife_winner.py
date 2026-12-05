#!/usr/bin/env python3
"""Can the winner of an Afterlife Rated game be determined from the replay?

Looks at: AfterBot message timing, embedded result tokens, terminal state,
leader deaths anywhere, surrender, and the carryover block.
"""
import bz2
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"

RESULT_TOKENS = ["victory", "defeat", "has won", "winner", "result=", "completion",
                 "endlevel", "leaderkill", "leader_side", "lost", "draw"]


def commands(root):
    out = []
    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                out.append(child)
            walk(child)
    walk(root)
    return out


def main():
    files = sorted(OUT.glob("*.bz2"))
    result_hits = Counter()
    afterbot_pos = Counter()   # fraction position of AfterBot speaks
    won_msg_pos = Counter()
    ratings_pos = Counter()
    turn_at_end = Counter()
    carry_has_end = 0
    n = 0
    for p in files:
        n += 1
        raw = bz2.decompress(p.read_bytes()).decode("utf-8", "replace")
        low = raw.lower()
        for tok in RESULT_TOKENS:
            if tok in low:
                result_hits[tok] += 1
        root = wml.parse(raw)
        cmds = commands(root)
        L = max(1, len(cmds))
        for i, c in enumerate(cmds):
            sp = c.child("speak")
            if sp and sp.get("id") == "AfterBot":
                msg = sp.get("message", "")
                if msg.startswith("Ratings:"):
                    ratings_pos[round(10 * i / L)] += 1
                if "/m AfterBot won" in msg:
                    won_msg_pos[round(10 * i / L)] += 1
        # turn at end
        turn = 0
        for c in cmds:
            for t, ch in c.children:
                if t in ("move", "attack", "init_side"):
                    turn = max(turn, ch.get_int("turn", 0))
        turn_at_end[turn] += 1
        carry = root.child("carryover_sides_start")
        if carry and carry.children:
            carry_has_end += 1

    print(f"files: {n}")
    print("\nresult-token presence (count / total):")
    for k, v in result_hits.most_common():
        print(f"  {v:5d}  {k}")
    print("\nAfterBot 'Ratings:' position deciles (0=start,9=end):", dict(ratings_pos))
    print("AfterBot '/m won' position deciles:", dict(won_msg_pos))
    print("\nturns at end (top):", dict(turn_at_end.most_common(15)))
    print("carryover_sides_start non-empty:", carry_has_end)

    # dump a game's full command sequence around the end + all AfterBot speaks
    for p in files[:3]:
        root = wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))
        cmds = commands(root)
        print(f"\n===== {p.name} ({len(cmds)} cmds) =====")
        for i, c in enumerate(cmds):
            sp = c.child("speak")
            if sp and sp.get("id") in ("AfterBot", "server"):
                print(f"  [{i:4d}/{len(cmds)}] {sp.get('id')}: {sp.get('message','')[:90]!r}")
        print("  ... last 12 commands:")
        for c in cmds[-12:]:
            print("   ", c.attrs, [(t, ch.attrs) for t, ch in c.children])


if __name__ == "__main__":
    main()
