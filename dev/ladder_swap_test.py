#!/usr/bin/env python3
"""Characterise the [scenario].side.type vs the carryover leader mismatch:
is declared(N) == carry(the OTHER side) (a swap) or unrelated (random)?"""
import json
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


def analyze(job):
    file, players = job  # players: {side: player}
    try:
        root = wml.parse(load_text(REPLAYS / file))
    except Exception:  # noqa: BLE001
        return None
    scen = root.child("scenario")
    declared = {}
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                declared[n] = s.get("type", "") or ""
    carry = {}
    cs = root.child("carryover_sides_start")
    if cs:
        for s in cs.children_named("side"):
            pl = s.get("current_player", "") or ""
            units = [u.get("type", "") for t, u in s.children if t == "unit"]
            if pl:
                carry[pl] = units[0] if units else ""
    c = Counter()
    for n, p in players.items():
        d = declared.get(n, "")
        own = carry.get(p, "")
        if not d or not own:
            c["incomplete"] += 1
            continue
        if d == own:
            c["same"] += 1
        else:
            c["diff"] += 1
            # is declared the opponent's carry leader?
            others = {pp for nn, pp in players.items() if nn != n}
            opp = [carry.get(o, "") for o in others]
            c["diff_and_decl_is_opp_carry"] += int(d in opp)
    return {"file": file, "c": dict(c)}


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT g.file, s.side, s.player FROM games g JOIN sides s "
        "ON s.game_file=g.file WHERE g.kind='ladder' AND s.player<>''").fetchall()
    con.close()
    games = {}
    for f, n, p in rows:
        games.setdefault(f, {})[n] = p
    with Pool(min(os.cpu_count(), 16)) as pool:
        res = pool.map(analyze, list(games.items()), chunksize=100)
    g = Counter()
    s = Counter()
    for r in res:
        if r:
            g["games"] += 1
            for k, v in r["c"].items():
                s[k] += v
    print("games:", dict(g))
    print("sides:", dict(s))
    print("share same:", s["same"] / max(1, s["same"] + s["diff"]))


if __name__ == "__main__":
    main()
