#!/usr/bin/env python3
"""AL-LK-COPY, upgraded: is the ladder sides' *leader_type* (from the shallow
[side].type attribute, what decide.py trusts) actually the side's leader unit?

The replay_start carries, per played side, two independent statements of the
leader:
  * shallow [side] with side="N":  type="..."  (what parse.py reads)
  * deep   [side] (add="no", same player) with a [unit] child: the real leader

If these disagree, the reconstruction's leader_type is not the side's leader and
every type-based victim match is suspect.  Count the disagreement over the whole
ladder corpus and dump examples.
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


def side_states(root):
    """Return (shallow: {n: (type, player)}, deep: {player: [unit types]})."""
    shallow = {}
    deep = {}

    def walk(node):
        for tag, c in node.children:
            if tag == "side":
                n = c.get_int("side", 0)
                if n and c.get("type"):
                    shallow[n] = (c.get("type"), c.get("current_player", "") or "")
                else:
                    player = c.get("current_player", "") or ""
                    add = c.get("add", "") or ""
                    units = [u.get("type", "") for t, u in c.children
                             if t == "unit" and u.get("type")]
                    if player and add != "yes":
                        deep.setdefault(player, []).extend(units)
            walk(c)
    walk(root)
    return shallow, deep


def analyze(job):
    file, leaders = job
    try:
        root = wml.parse(load_text(REPLAYS / file))
    except Exception as e:  # noqa: BLE001
        return {"file": file, "err": f"{type(e).__name__}:{e}"[:60]}
    shallow, deep = side_states(root)
    rec = {"file": file, "n_sides": len(leaders)}
    det = {}
    for n, (typ, player) in shallow.items():
        units = deep.get(player, [])
        # leader unit = a unit whose type matches the shallow type; else any unit
        match = typ in units
        det[n] = {"attr_type": typ, "player": player, "units": units,
                  "match": match}
    rec["detail"] = det
    rec["all_match"] = all(v["match"] for v in det.values())
    rec["any_mismatch"] = any(not v["match"] for v in det.values())
    # Is the attr_type the OTHER side's leader unit?
    units_all = set()
    for v in det.values():
        units_all.update(v["units"])
    swapped = False
    for n, v in det.items():
        if v["match"]:
            continue
        others = set()
        for m, w in det.items():
            if m != n:
                others.update(w["units"])
        if v["attr_type"] in others:
            swapped = True
    rec["crossed"] = swapped
    return rec


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT g.file, s.side, s.leader_type, s.player "
        "FROM games g JOIN sides s ON s.game_file=g.file "
        "WHERE g.kind='ladder'").fetchall()
    con.close()
    games = {}
    for f, n, lt, pl in rows:
        games.setdefault(f, {})[n] = (lt or "", pl or "")
    jobs = list(games.items())
    print("ladder games:", len(jobs))
    with Pool(min(os.cpu_count(), 16)) as pool:
        res = pool.map(analyze, jobs, chunksize=100)

    c = Counter()
    examples = []
    for r in res:
        if r.get("err"):
            c["parse_error"] += 1
            continue
        if r["all_match"]:
            c["all_sides_match"] += 1
        elif r["crossed"]:
            c["crossed (attr=opponent leader)"] += 1
            if len(examples) < 12:
                examples.append(r)
        elif r["any_mismatch"]:
            c["mismatch (other)"] += 1
            if len(examples) < 20:
                examples.append(r)
    print("verdict:", dict(c))
    print()
    for r in examples:
        print("=" * 70)
        print(r["file"])
        for n, v in sorted(r["detail"].items()):
            print("   side %s attr_type=%r player=%r units=%s match=%s" % (
                n, v["attr_type"], v["player"], v["units"], v["match"]))
    out = ROOT / "ladder_leader_truth.jsonl"
    with out.open("w") as fh:
        for r in res:
            fh.write(json.dumps(r) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
