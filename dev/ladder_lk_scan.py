#!/usr/bin/env python3
"""Scan the whole ladder corpus for the AL-LK-COPY defect.

The ladder leader-death rule (wesnothstats/decide.py::_decide_leader_death)
resolves the victim by matching the terminal [attack]'s
attacker_type/defender_type against each played side's leader_type.  The
Afterlife corpus exposed that this kind of *shape* inference is wrong whenever a
non-leader unit shares a leader's unit type.  Two questions:

1. How often does a ladder leader-death verdict contradict the terminal
   command's own from_side?  (A defender-victim must belong to the side that was
   NOT attacking; an attacker-victim must belong to the attacking side.)  A
   contradiction is a false match, the Afterlife failure mode.
2. Does the ladder corpus carry any explicit leader-death / game-over signal
   analogous to Afterlife's [leaderkill]?

Also record every terminal-attack "shape" (att/def leader-match set size) so a
mirror match or a copy collision is visible as a distinct bucket.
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
from wesnothstats.parse import (  # noqa: E402
    collect_commands, load_text, terminal_command,
)
from wesnothstats.store import Store  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"
REAL = {"move", "attack", "end_turn", "init_side", "recruit"}


def analyze(job):
    file, leaders, played = job
    p = REPLAYS / file
    try:
        root = wml.parse(load_text(p))
    except Exception as e:  # noqa: BLE001
        return {"file": file, "err": f"{type(e).__name__}: {e}"[:80]}
    cmds = collect_commands(root)
    term = terminal_command(cmds)
    rec = {"file": file, "n_cmds": len(cmds),
           "leaders": leaders, "played": played}
    if term is None:
        rec["shape"] = "no_terminal"
        return rec
    a = term.child("attack")
    rec["term_tags"] = [t for t, _ in term.children]
    if a is None:
        rec["shape"] = "terminal_not_attack"
        return rec
    att = a.get("attacker_type", "") or ""
    dfn = a.get("defender_type", "") or ""
    from_side = term.get("from_side", "") or ""
    att_hit = sorted(s for s, lt in leaders.items() if lt and lt == att)
    def_hit = sorted(s for s, lt in leaders.items() if lt and lt == dfn)
    rec.update({"att": att, "dfn": dfn, "att_hit": att_hit,
                "def_hit": def_hit, "from_side": from_side})
    if len(def_hit) == 1 and not att_hit:
        rec["shape"] = "defender_unique"
        rec["victim"] = def_hit[0]
        rec["role"] = "defender"
    elif len(att_hit) == 1 and not def_hit:
        rec["shape"] = "attacker_unique"
        rec["victim"] = att_hit[0]
        rec["role"] = "attacker"
    elif att_hit and def_hit:
        rec["shape"] = "both_leaders"
    else:
        rec["shape"] = "neither"

    # -- explicit-signal hunt (document-wide) ------------------------------
    txt = load_text(p)
    for tok in ("[leaderkill]", "[kill]", "game_over", "no_leader_left",
                "[side_defeat]", "has lost the game", "defeated"):
        c = txt.count(tok)
        if c:
            rec.setdefault("tokens", {})[tok] = c
    return rec


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    files = [f for (f,) in con.execute(
        "SELECT file FROM games WHERE kind='ladder' ORDER BY file").fetchall()]
    rows = con.execute(
        "SELECT s.game_file, s.side, s.leader_type, s.player "
        "FROM sides s JOIN games g ON g.file=s.game_file WHERE g.kind='ladder'"
    ).fetchall()
    con.close()
    sides = {}
    for gf, n, lt, pl in rows:
        sides.setdefault(gf, {})[n] = (lt or "", pl or "")

    jobs = []
    for f in files:
        sd = sides.get(f, {})
        leaders = {n: lt for n, (lt, pl) in sd.items()}
        played = sorted(n for n, (lt, pl) in sd.items() if pl)
        jobs.append((f, leaders, played))

    with Pool(min(os.cpu_count(), 16)) as pool:
        res = pool.map(analyze, jobs, chunksize=100)

    shapes = Counter()
    tok = Counter()
    inconsistent = []
    both = []
    for r in res:
        if r.get("err"):
            shapes["parse_error"] += 1
            continue
        shapes[r.get("shape", "?")] += 1
        for t, c in (r.get("tokens") or {}).items():
            tok[t] += 1
        if r.get("shape") in ("defender_unique", "attacker_unique"):
            fs = r.get("from_side")
            v = str(r.get("victim"))
            if r["role"] == "defender" and fs == v:
                inconsistent.append(r)
            if r["role"] == "attacker" and fs != v:
                inconsistent.append(r)
        if r.get("shape") == "both_leaders":
            both.append(r)

    print("files:", len(files))
    print("shapes:", dict(shapes.most_common()))
    print("token presence (games):", dict(tok.most_common()))
    print("\ncandidate inconsistent leader-death verdicts:",
          len(inconsistent))
    for r in inconsistent[:10]:
        print("  ", r["file"][:60], r.get("role"), "victim", r.get("victim"),
              "from_side", r.get("from_side"), r.get("att"), "/", r.get("dfn"))
    print("\nboth_leaders (quarantined):", len(both))
    for r in both[:10]:
        print("  ", r["file"][:60], r.get("att"), "/", r.get("dfn"),
              "leaders", r.get("leaders"))
    out = ROOT / "ladder_lk_scan.jsonl"
    with out.open("w") as fh:
        for r in res:
            fh.write(json.dumps(r) + "\n")
    print("\nwrote", out)


if __name__ == "__main__":
    main()
