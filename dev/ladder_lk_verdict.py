#!/usr/bin/env python3
"""Impact of the crossed leader-type field on ladder leader-death verdicts.

decide.py picks the victim by matching the terminal [attack]'s
attacker_type/defender_type against each played side's leader_type (the
[scenario].side.type attribute).  We re-run that exact role logic twice — once
with the declared types, once with the [carryover_sides_start] leader units —
and score each resulting victim against the from_side invariant:

    defender branch (victim_role=defender) is correct iff victim != from_side
    attacker branch (victim_role=attacker) is correct iff victim == from_side

(An attack at hex X,Y; from_side attacks another side's unit.  A defender's
death is the other side's loss; the attacker's death is its own side's loss.)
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
from wesnothstats.parse import collect_commands, load_text, terminal_command  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"


def pick_victim(played, ltype, att, dfn):
    """decide.py's role logic, parameterised on the leader-type map."""
    att_hit = [n for n in played if ltype.get(n) and ltype.get(n) == att]
    def_hit = [n for n in played if ltype.get(n) and ltype.get(n) == dfn]
    if len(def_hit) == 1 and not att_hit:
        return def_hit[0], "defender"
    if len(att_hit) == 1 and not def_hit:
        return att_hit[0], "attacker"
    if att_hit and def_hit:
        return None, "both_leaders"
    return None, "neither"


def consistent(role, victim, fs):
    if victim is None or not fs:
        return None
    if role == "defender":
        return str(victim) != fs
    if role == "attacker":
        return str(victim) == fs
    return None


def analyze(job):
    file, loser, players = job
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
                if t == "unit":
                    carry[pl] = u.get("type", "") or ""
                    break
    # carryover keyed by side number (via the player)
    by_player = {p: n for n, p in players.items()}
    carry_by_side = {}
    for pl, typ in carry.items():
        if pl in by_player:
            carry_by_side[by_player[pl]] = typ

    cmds = collect_commands(root)
    term = terminal_command(cmds)
    a = term.child("attack") if term else None
    if a is None:
        return {"file": file, "state": "no_attack"}
    att = a.get("attacker_type", "") or ""
    dfn = a.get("defender_type", "") or ""
    fs = term.get("from_side", "") or ""
    played = sorted(players)
    if len(played) != 2 or not fs.isdigit():
        return {"file": file, "state": "not_2p"}

    dv, drole = pick_victim(played, declared, att, dfn)
    cv, crole = pick_victim(played, carry_by_side, att, dfn) if carry_by_side else (None, "no_carry")
    return {
        "file": file, "from_side": fs, "att": att, "dfn": dfn,
        "engine_loser": str(loser),
        "decl_victim": None if dv is None else str(dv), "decl_role": drole,
        "decl_ok": consistent(drole, dv, fs),
        "carry_victim": None if cv is None else str(cv), "carry_role": crole,
        "carry_ok": consistent(crole, cv, fs),
        "has_carry": bool(carry_by_side),
    }


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT g.file, g.loser_side, s.side, s.player FROM games g "
        "JOIN sides s ON s.game_file=g.file "
        "WHERE g.kind='ladder' AND g.decision_source='leader_death'").fetchall()
    # all ladder games, to also see the undecided ones
    con.close()
    games = {}
    for f, ls, n, p in rows:
        g = games.setdefault(f, {"loser": ls, "players": {}})
        if p:
            g["players"][n] = p
    jobs = [(f, d["loser"], d["players"]) for f, d in games.items()]
    with Pool(min(os.cpu_count(), 16)) as pool:
        res = pool.map(analyze, jobs, chunksize=20)
    res = [r for r in res if r]

    c = Counter()
    for r in res:
        if r.get("state"):
            c[r["state"]] += 1
            continue
        c["total"] += 1
        c["decl_role=%s" % r["decl_role"]] += 1
        c["decl_ok=%s" % r["decl_ok"]] += 1
        if r["has_carry"]:
            c["carry_ok=%s" % r["carry_ok"]] += 1
            c["carry_role=%s" % r["carry_role"]] += 1
        else:
            c["no_carry_block"] += 1
    print("ladder leader_death games:", len(res))
    for k, v in sorted(c.items()):
        print("  %-28s %d" % (k, v))
    print("\nverdicts where declared-role outcome contradicts from_side:")
    for r in res:
        if r.get("state"):
            continue
        if r["decl_ok"] is False:
            print("  %-56s engine_loser=%s decl=(%s,%s) carry=%s fs=%s att=%s dfn=%s" % (
                r["file"][:56], r["engine_loser"], r["decl_victim"],
                r["decl_role"], r["carry_victim"], r["from_side"], r["att"], r["dfn"]))
    out = ROOT / "ladder_lk_verdict.jsonl"
    with out.open("w") as fh:
        for r in res:
            fh.write(json.dumps(r) + "\n")
    print("wrote", out)


if __name__ == "__main__":
    main()
