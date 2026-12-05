#!/usr/bin/env python3
"""Dump only the ladder terminal-attack candidates where the reconstruction
CONTRADICTS the command's own from_side.  Evidence for AL-LK-COPY."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import collect_commands, load_text, terminal_command  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"
REAL = {"move", "attack", "end_turn", "init_side", "recruit"}


def render(n, ind=0, maxattr=90):
    pad = "  " * ind
    for k, v in n.attrs.items():
        vv = v if len(v) < maxattr else v[:maxattr - 3] + "..."
        print(f"{pad}{k}={vv!r}")
    for t, c in n.children:
        print(f"{pad}[{t}]"); render(c, ind + 1); print(f"{pad}[/{t}]")


def inconsistent(r):
    if r.get("shape") not in ("defender_unique", "attacker_unique"):
        return False
    fs, v = str(r.get("from_side")), str(r.get("victim"))
    if r["shape"] == "defender_unique":
        return fs == v          # defender died but the attacker's side == victim
    return fs != v              # attacker died but victim != the attacking side


def main():
    recs = [json.loads(l) for l in (ROOT / "ladder_lk_scan.jsonl").open()]
    bad = [r for r in recs if inconsistent(r)]
    print("inconsistent candidates:", len(bad))

    con = Store(ROOT.parent / "var" / "store").connect()
    verdict = {f: (s, l, rr, wp, lp) for f, s, l, rr, wp, lp in con.execute(
        "SELECT file, decision_source, loser_side, decision_reason, "
        "winner_player, loser_player FROM games WHERE kind='ladder'").fetchall()}
    con.close()

    from collections import Counter
    c = Counter()
    for r in bad:
        c[(r["shape"], verdict.get(r["file"], ("",))[0] or "(undecided)",
           verdict.get(r["file"], ("", "", ""))[2])] += 1
    print("breakdown:", dict(c))

    only = [r for r in bad if verdict.get(r["file"], ("",))[0] == "leader_death"]
    print("\nDECIDED leader_death inconsistent games:", len(only))
    for r in only:
        print("=" * 72)
        print(r["file"], "  store=", verdict.get(r["file"]))
        p = REPLAYS / r["file"]
        root = wml.parse(load_text(p))
        scen = root.child("scenario")
        if scen:
            for s in scen.children_named("side"):
                if s.get_int("side"):
                    print("   side %s type=%r ctrl=%r player=%r" % (
                        s.get_int("side"), s.get("type"),
                        s.get("controller"), s.get("current_player")))
        cmds = collect_commands(root)
        meaningful = [x for x in cmds if any(t in REAL for t, _ in x.children)
                      or any(t not in ("random_seed", "countdown_update")
                             for t, _ in x.children)]
        print("   --- last 4 meaningful commands ---")
        for cmd in meaningful[-4:]:
            render(cmd, 3)
            print("     ~~~")


if __name__ == "__main__":
    main()
