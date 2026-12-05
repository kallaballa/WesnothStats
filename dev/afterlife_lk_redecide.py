#!/usr/bin/env python3
"""Re-decide the Afterlife Rated corpus with the NEW rule and diff against the
stored (old-rule) decisions, to quantify the change."""
import os
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats.decide import decide_text  # noqa: E402
from wesnothstats.parse import decompress_bytes  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"


def redecide(job):
    file, old_src, old_loser = job
    text = decompress_bytes((REPLAYS / file).read_bytes(), file).decode("utf-8", "replace")
    g = decide_text(text)
    return (file, old_src or "", old_loser, g.kind, g.decision_source or "",
            g.decision_reason, g.loser_side, g.decided)


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT file, decision_source, loser_side FROM games "
        "WHERE kind='afterlife_rated'").fetchall()
    con.close()
    with Pool(os.cpu_count()) as pool:
        res = pool.map(redecide, rows, chunksize=200)

    trans = Counter()
    for f, osrc, oloser, kind, nsrc, nreason, nloser, ndec in res:
        oldkey = osrc or "undecided"
        newkey = nsrc or ("undecided:%s" % nreason)
        trans[(oldkey, newkey)] += 1
    print("old -> new (decision_source) transitions:")
    for k, v in trans.most_common():
        print(f"  {v:7d}  {k[0]:22s} -> {k[1]}")
    old_dec = sum(1 for r in res if r[1] == "surrender" or r[1] == "leader_death")
    new_dec = sum(1 for r in res if r[7])
    print(f"\ndecided: old={old_dec}  new={new_dec}  delta=+{new_dec-old_dec}")
    # winner changes among games decided by both
    flip = 0
    for f, osrc, oloser, kind, nsrc, nreason, nloser, ndec in res:
        if (osrc in ("surrender", "leader_death")) and ndec and str(oloser) != str(nloser):
            flip += 1
    print(f"loser_side changed among old-decided: {flip}")
    # new source mix
    print("\nnew source mix:")
    mix = Counter()
    for r in res:
        mix[r[4] or ("undecided:" + r[5])] += 1
    for k, v in mix.most_common():
        print(f"  {v:7d}  {k}")


if __name__ == "__main__":
    main()
