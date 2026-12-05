#!/usr/bin/env python3
"""Cross-check: does [scenario].side(N).type track side N's own units, or the
OTHER side's?  Arbiter: each side's recruit-list race.  This decides whether the
field is *swapped* (implementation bug) or merely unrelated."""
import os
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import load_text  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"
RACE = [
    ("Dwarvish", "K"), ("Drake", "D"), ("Saurian", "D"), ("Elvish", "R"),
    ("Merman", "R"), ("Orcish", "N"), ("Goblin", "N"), ("Naga", "N"),
    ("Troll", "N"), ("Wolf", "N"), ("Bone Shooter", "U"), ("Skeleton", "U"),
    ("Deathblade", "U"), ("Revenant", "U"), ("Dark Sorcerer", "U"),
    ("Dark Adept", "U"), ("Ghost", "U"), ("Wraith", "U"), ("Vampire", "U"),
    ("Walking Corpse", "U"), ("Ghoul", "U"), ("Lieutenant", "L"),
    ("Swordsman", "L"), ("Longbowman", "L"), ("Javelin", "L"), ("Horseman", "L"),
    ("Cavalryman", "L"), ("Spearman", "L"), ("Fencer", "L"), ("Thief", "L"),
    ("Footpad", "L"), ("Poacher", "L"), ("Gryphon", "L"), ("Bowman", "L"),
    ("Pikeman", "L"), ("Halberdier", "L"),
]


def race(u):
    for p, r in RACE:
        if p in u:
            return r
    return "?"


def _walk(n):
    for t, c in n.children:
        yield t, c
        yield from _walk(c)


def work(item):
    f, players = item
    try:
        root = wml.parse(load_text(REPLAYS / f))
    except Exception:  # noqa: BLE001
        return None
    scen = root.child("scenario")
    decl = {}
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                decl[n] = s.get("type", "") or ""
    recr = {}
    for t, c in _walk(root):
        if t == "command":
            r = c.child("recruit")
            if r is not None:
                recr.setdefault(c.get("from_side", ""), set()).add(r.get("type", ""))
    out = {}
    for n in players:
        rs = {race(u) for u in recr.get(str(n), set())}
        rs.discard("?")
        out[n] = (decl.get(n, ""), rs)
    return (f, out)


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT g.file, s.side, s.player FROM games g JOIN sides s "
        "ON s.game_file=g.file WHERE g.kind='ladder' AND s.player<>''").fetchall()
    con.close()
    games = {}
    for f, n, p in rows:
        games.setdefault(f, {})[n] = p
    items = [(f, {int(k): v for k, v in pl.items()}) for f, pl in games.items()]
    with Pool(min(os.cpu_count(), 16)) as pool:
        res = [r for r in pool.map(work, items, chunksize=100) if r]

    c = Counter()
    for f, out in res:
        nums = sorted(out)
        if len(nums) != 2:
            c["not_2p"] += 1
            continue
        a, b = nums
        da, ra = out[a]
        db, rb = out[b]
        if not ra or not rb:
            c["no_recruits"] += 1
            continue
        c["total_2p"] += 1
        c["decl_a_matches_own_recruits"] += race(da) in ra
        c["decl_a_matches_own_NOT"] += race(da) not in ra
        c["decl_a_matches_OTHER_recruits"] += race(da) in rb
        c["decl_b_matches_own_recruits"] += race(db) in rb
        c["decl_b_matches_own_NOT"] += race(db) not in rb
        c["decl_b_matches_OTHER_recruits"] += race(db) in ra
        # both-heads: is declared of BOTH sides the *opposite* side's race?
        if race(da) in rb and race(db) in ra and race(da) not in ra:
            c["SWAPPED (both declared = other side race)"] += 1
    print(dict(c))


if __name__ == "__main__":
    main()
