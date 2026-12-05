#!/usr/bin/env python3
"""Validate the Afterlife decision rule against the scenario's own [leaderkill].

The scenario (dev/addons/Afterlife_random/_main.cfg) emits, on a side-1/3 leader
death, a deterministic sync input:  [command] > [input] > [leaderkill]
leader_side=<dead side>.  The current decider ignores it and reconstructs the
leader death from the last attack.  This probe measures agreement over the whole
decided corpus, read from the store, parsing each raw replay.
"""
import os
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import decompress_bytes  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"


def leaderkills(root):
    """Every [leaderkill].leader_side anywhere in the tree, ignoring empty."""
    out = []

    def walk(node):
        for tag, child in node.children:
            if tag == "leaderkill":
                v = child.get("leader_side", "") or ""
                if v:
                    out.append(v.strip())
            walk(child)

    walk(root)
    return out


def probe(job):
    file, source, loser, reason = job
    p = REPLAYS / file
    try:
        text = decompress_bytes(p.read_bytes(), file).decode("utf-8", "replace")
        root = wml.parse(text)
    except Exception as e:  # noqa: BLE001
        return (source, reason, "parse_error", None, str(e)[:60])
    lks = leaderkills(root)
    return (source, reason, ",".join(lks) if lks else "", loser, "")


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT file, decision_source, loser_side, decision_reason FROM games "
        "WHERE kind='afterlife_rated'").fetchall()
    con.close()
    print("rated games:", len(rows))
    with Pool(os.cpu_count()) as pool:
        res = pool.map(probe, rows, chunksize=200)

    # agreement between leader_death decision and a single leaderkill
    agree = disagree = 0
    lk_on_nondeath = Counter()
    no_lk_on_death = 0
    multi_lk = Counter()
    side_match = Counter()
    for source, reason, lks, loser, err in res:
        if source == "leader_death":
            if not lks:
                no_lk_on_death += 1
                continue
            vals = lks.split(",")
            if len(vals) > 1:
                multi_lk[len(vals)] += 1
            if str(loser) in vals:
                agree += 1
            else:
                disagree += 1
        else:
            if lks:
                lk_on_nondeath[(source or "(undecided)", reason, lks)] += 1
    print(f"\nleader_death decision: agree_with_[leaderkill]={agree} "
          f"disagree={disagree} no_leaderkill_in_replay={no_lk_on_death}")
    print("multi-[leaderkill] cases:", dict(multi_lk))
    print("\n[leaderkill] present but game NOT decided leader_death:")
    for k, v in lk_on_nondeath.most_common(20):
        print(f"  {v:6d}  {k}")


if __name__ == "__main__":
    main()
