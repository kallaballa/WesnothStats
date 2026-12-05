#!/usr/bin/env python3
"""Is [scenario].side.type (parse.py's leader_type, decide.py's match key) the
side's real leader?  The real starting leader is the [unit] under
carryover_sides_start/side (matched by current_player).  Tally agreement on the
whole ladder corpus, and characterise the disagreements."""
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


def parse_sides(root):
    """shallow [scenario] side: {num: type}; carryover: {player: unit_type}."""
    scen = root.child("scenario")
    shallow = {}
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                shallow[n] = s.get("type", "") or ""
    carry = {}
    cs = root.child("carryover_sides_start")
    if cs:
        for s in cs.children_named("side"):
            pl = s.get("current_player", "") or ""
            for t, u in s.children:
                if t == "unit":
                    carry[pl] = u.get("type", "") or ""
    return shallow, carry


def analyze(job):
    file, players = job
    try:
        root = wml.parse(load_text(REPLAYS / file))
    except Exception as e:  # noqa: BLE001
        return {"file": file, "err": f"{type(e).__name__}"}
    shallow, carry = parse_sides(root)
    # map side number -> player, from the store's perspective
    out = {"file": file, "has_carry": bool(carry), "sides": []}
    for n, p in players.items():
        attr = shallow.get(n, "")
        real = carry.get(p, "")
        out["sides"].append({"side": n, "player": p, "attr_type": attr,
                             "real_leader": real,
                             "agree": (attr == real) if real else None})
    return out


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT g.file, s.side, s.player FROM games g JOIN sides s "
        "ON s.game_file=g.file WHERE g.kind='ladder' AND s.player<>''").fetchall()
    con.close()
    games = {}
    for f, n, p in rows:
        games.setdefault(f, {})[n] = p
    jobs = list(games.items())
    with Pool(min(os.cpu_count(), 16)) as pool:
        res = pool.map(analyze, jobs, chunksize=100)

    c = Counter()
    sides_c = Counter()
    examples = []
    for r in res:
        if r.get("err"):
            c["parse_error"] += 1
            continue
        if not r["has_carry"]:
            c["no_carryover"] += 1
            continue
        c["has_carryover"] += 1
        for s in r["sides"]:
            if s["real_leader"] is None:
                sides_c["side_without_carry_leader"] += 1
            elif s["agree"]:
                sides_c["agree"] += 1
            else:
                sides_c["DISAGREE"] += 1
        if any(s["real_leader"] and not s["agree"] for s in r["sides"]):
            if len(examples) < 15:
                examples.append(r)
    print("games:", dict(c))
    print("sides:", dict(sides_c))
    for r in examples:
        print("=" * 70)
        print(r["file"])
        for s in r["sides"]:
            print("   side %s player=%r attr_type=%r real_leader=%r agree=%s" % (
                s["side"], s["player"], s["attr_type"], s["real_leader"], s["agree"]))
    out = ROOT / "ladder_leader_probe.jsonl"
    with out.open("w") as fh:
        for r in res:
            fh.write(json.dumps(r) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
