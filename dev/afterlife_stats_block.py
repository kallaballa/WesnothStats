#!/usr/bin/env python3
"""Inspect the [statistics] block and the surrender->side mapping for Afterlife."""
import bz2
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"


def main():
    files = sorted(OUT.glob("*.bz2"))
    # Dump the statistics block of the first game
    p = files[0]
    root = wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))
    st = root.child("statistics")
    print("statistics present:", st is not None)
    if st is not None:
        for tag, ch in st.children:
            print(" stat child:", tag, dict(ch.attrs))
            for t2, c2 in ch.children:
                print("    ", t2, dict(c2.attrs), [(t3, dict(c3.attrs)) for t3, c3 in c2.children])
    # statistics across corpus: does it hold damage?
    n_st = 0
    keys = Counter()
    team_stats = Counter()
    for p in files:
        root = wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))
        st = root.child("statistics")
        if st is not None:
            n_st += 1
            for tag, ch in st.children:
                keys[tag] += 1
                if tag == "team":
                    team_stats[tuple(sorted(ch.attrs))] += 1
    print("\ngames with [statistics]:", n_st, "/", len(files))
    print("statistics child tags:", dict(keys))
    print("team stat key-sets:", list(team_stats.items())[:3])

    # surrender -> side mapping: for each game, compare [surrender side_number]
    # with the side whose current_player the server names as surrendering.
    mapping = Counter()
    n_sur = 0
    for p in files:
        root = wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))
        scen = root.child("scenario")
        by_player = {}
        if scen:
            for s in scen.children_named("side"):
                by_player[s.get("current_player")] = s.get_int("side", 0)
        cmds = []
        def walk(node):
            for tag, child in node.children:
                if tag == "command":
                    cmds.append(child)
                walk(child)
        walk(root)
        raw = None
        loser_msg = None
        for c in cmds:
            for t, ch in c.children:
                if t == "surrender":
                    raw = ch.get_int("side_number", -999)
                if t == "speak" and ch.get("id") == "server":
                    m = ch.get("message", "")
                    if m.endswith("has surrendered."):
                        loser_msg = m[:-len(" has surrendered.")]
        if raw is not None or loser_msg is not None:
            n_sur += 1
            ls = by_player.get(loser_msg)
            mapping[(raw, ls, (raw + 1 == ls), (raw == ls))] += 1
    print(f"\ngames with surrender signal: {n_sur}")
    print("(raw side_number, msg_loser_side, raw+1==ls, raw==ls):")
    for k, v in mapping.most_common(20):
        print(f"  {v:4d}  {k}")


if __name__ == "__main__":
    main()
