#!/usr/bin/env python3
"""Independent check of the leader-type field.

For every ladder game, for each played side N:
  * declared = [scenario].side(N).type   (parse.py leader_type)
  * carry   = [carryover_sides_start] leader unit for N's player
  * recruits = unit types the side RECRUITED (from_side == N)

If the sided recruit list is race-consistent with `declared`, then from_side is
the attacker's side and `declared` is the side's leader.  If it is consistent
with `carry` instead, the declared type is crossed.
"""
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

RACE = [
    ("L_Dwarvish", "Knalgan"), ("Dwarvish", "Knalgan"),
    ("L_Drake", "Drake"), ("Drake", "Drake"), ("Saurian", "Drake"),
    ("Elvish", "Rebels"), ("Merman", "Rebels"),
    ("Orcish", "Northerner"), ("Naga", "Northerner"), ("Troll", "Northerner"),
    ("Bone Shooter", "Undead"), ("Skeleton", "Undead"), ("Deathblade", "Undead"),
    ("Revenant", "Undead"), ("Dark Sorcerer", "Undead"), ("Dark Adept", "Undead"),
    ("Ghost", "Undead"), ("Wraith", "Undead"), ("Vampire", "Undead"),
    ("Walking Corpse", "Undead"), ("Ghoul", "Undead"),
    ("Lieutenant", "Loyalist"), ("Swordsman", "Loyalist"),
    ("Longbowman", "Loyalist"), ("Javelineer", "Loyalist"),
    ("Horseman", "Loyalist"), ("Cavalryman", "Loyalist"), ("Spearman", "Loyalist"),
    ("Fencer", "Loyalist"), ("Thief", "Loyalist"), ("Footpad", "Loyalist"),
    ("Poacher", "Loyalist"), ("Gryphon Rider", "Loyalist"),
    ("Bowman", "Loyalist"), ("Pikeman", "Loyalist"), ("Halberdier", "Loyalist"),
]


def race(unit):
    for pre, r in RACE:
        if unit.startswith(pre) or pre in unit:
            return r
    return "?"


def parse(root):
    scen = root.child("scenario")
    declared = {}
    players = {}
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                declared[n] = s.get("type", "") or ""
                players[n] = s.get("current_player", "") or s.get("player_id", "") or ""
    carry = {}
    cs = root.child("carryover_sides_start")
    if cs:
        for s in cs.children_named("side"):
            pl = s.get("current_player", "") or ""
            units = [u.get("type", "") for t, u in s.children if t == "unit"]
            if pl and units:
                carry[pl] = units[0]
    recruits = {}
    for cmd in [c for t, c in _walk(root) if t == "command"]:
        r = cmd.child("recruit")
        if r is not None:
            fs = cmd.get("from_side", "")
            recruits.setdefault(fs, set()).add(r.get("type", ""))
    return declared, players, carry, recruits


def _walk(n):
    for t, c in n.children:
        yield t, c
        yield from _walk(c)


def analyze(job):
    file, sids = job
    try:
        root = wml.parse(load_text(REPLAYS / file))
    except Exception:  # noqa: BLE001
        return None
    declared, players, carry, recruits = parse(root)
    out = []
    for n in sids:
        d = declared.get(n, "")
        c = carry.get(players.get(n, ""), "")
        rec = recruits.get(str(n), set())
        races = {race(u) for u in rec if u}
        races.discard("?")
        out.append({"side": n, "declared": d, "carry": c,
                    "recruit_races": sorted(races),
                    "decl_race": race(d) if d else "",
                    "carry_race": race(c) if c else "",
                    "decl_ok": (race(d) in races) if (d and races) else None,
                    "carry_ok": (race(c) in races) if (c and races) else None})
    return {"file": file, "sides": out}


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT g.file, s.side FROM games g JOIN sides s ON s.game_file=g.file "
        "WHERE g.kind='ladder' AND s.player<>''").fetchall()
    con.close()
    games = {}
    for f, n in rows:
        games.setdefault(f, []).append(n)
    with Pool(min(os.cpu_count(), 16)) as pool:
        res = pool.map(analyze, list(games.items()), chunksize=100)
    res = [r for r in res if r]

    c = Counter()
    for r in res:
        for s in r["sides"]:
            if s["decl_ok"] is None and s["carry_ok"] is None:
                c["no_recruits"] += 1
                continue
            c[("decl", s["decl_ok"])] += 1
            c[("carry", s["carry_ok"])] += 1
            if s["decl_ok"] and not s["carry_ok"]:
                c["decl_only"] += 1
            elif s["carry_ok"] and not s["decl_ok"]:
                c["carry_only"] += 1
            elif s["decl_ok"] and s["carry_ok"]:
                c["both"] += 1
            else:
                c["neither"] += 1
    print("side-level race-consistency:", dict(c))
    out = ROOT / "ladder_race_check.jsonl"
    with out.open("w") as fh:
        for r in res:
            fh.write(json.dumps(r) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
