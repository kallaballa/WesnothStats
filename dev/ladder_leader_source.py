#!/usr/bin/env python3
"""Which field identifies a side's leader: [scenario].side.type (declared) or
[carryover_sides_start] [unit] (carry)?  Arbiter: the side's own recruit-list
race.  Split by whether a carryover block exists."""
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
    ("Dwarvish", "Knalgan"), ("Drake", "Drake"), ("Saurian", "Drake"),
    ("Elvish", "Rebels"), ("Merman", "Rebels"),
    ("Orcish", "Northerner"), ("Goblin", "Northerner"), ("Naga", "Northerner"),
    ("Troll", "Northerner"), ("Wolf", "Northerner"),
    ("Bone Shooter", "Undead"), ("Skeleton", "Undead"), ("Deathblade", "Undead"),
    ("Revenant", "Undead"), ("Dark Sorcerer", "Undead"), ("Dark Adept", "Undead"),
    ("Ghost", "Undead"), ("Wraith", "Undead"), ("Vampire", "Undead"),
    ("Walking Corpse", "Undead"), ("Ghoul", "Undead"), ("Necrophage", "Undead"),
    ("Lieutenant", "Loyalist"), ("Swordsman", "Loyalist"),
    ("Longbowman", "Loyalist"), ("Javelineer", "Loyalist"),
    ("Horseman", "Loyalist"), ("Cavalryman", "Loyalist"), ("Spearman", "Loyalist"),
    ("Fencer", "Loyalist"), ("Thief", "Loyalist"), ("Footpad", "Loyalist"),
    ("Poacher", "Loyalist"), ("Gryphon", "Loyalist"),
    ("Bowman", "Loyalist"), ("Pikeman", "Loyalist"), ("Halberdier", "Loyalist"),
    ("Saurian", "Drake"),
]


def race(unit):
    if not unit:
        return ""
    for pre, r in RACE:
        if pre in unit:
            return r
    return "?"


def _walk(n):
    for t, c in n.children:
        yield t, c
        yield from _walk(c)


def analyze(job):
    file, players = job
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
            for t, u in s.children:
                if t == "unit" and u.get_bool("canrecruit", False):
                    carry[pl] = u.get("type", "") or ""
                elif t == "unit" and pl not in carry:
                    carry[pl] = u.get("type", "") or ""
    recruits = {}
    for t, c in _walk(root):
        if t == "command":
            r = c.child("recruit")
            if r is not None:
                recruits.setdefault(c.get("from_side", ""), set()).add(r.get("type", ""))
    rows = []
    for n, p in players.items():
        rec = recruits.get(str(n), set())
        races = {race(u) for u in rec}
        races.discard("")
        d, c = declared.get(n, ""), carry.get(p, "")
        rec.update([])
        rows.append({
            "side": n, "has_carry": bool(carry), "decl": d, "carry": c,
            "races": sorted(races),
            "decl_ok": (race(d) in races) if (d and races) else None,
            "carry_ok": (race(c) in races) if (c and races) else None,
        })
    return {"file": file, "has_carry": bool(carry), "sides": rows}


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
    res = [r for r in res if r]

    for label, pred in [("WITH carryover", lambda r: r["has_carry"]),
                        ("NO carryover", lambda r: not r["has_carry"])]:
        c = Counter()
        for r in res:
            if not pred(r):
                continue
            for s in r["sides"]:
                if s["decl_ok"] is None and s["carry_ok"] is None:
                    c["no_recruits"] += 1
                    continue
                c[f"decl_ok={s['decl_ok']}"] += 1
                c[f"carry_ok={s['carry_ok']}"] += 1
        print(label, "->", dict(c))
    out = ROOT / "ladder_leader_source.jsonl"
    with out.open("w") as fh:
        for r in res:
            fh.write(json.dumps(r) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
