#!/usr/bin/env python3
"""Dump the ladder leader-death candidates whose terminal attack contradicts the
shipped reconstruction, so the AL-LK-COPY question can be answered from evidence.

For every file in ladder_lk_scan.jsonl whose terminal-attack shape is
defender_unique / attacker_unique / both_leaders, print: the sides (leader type,
controller, player), the terminal [attack], the from_side, what the shipped
decider concluded (source/loser/reason), and whether the victim side names the
real losing leader.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import decide_text  # noqa: E402
from wesnothstats.parse import collect_commands, load_text  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"


def main():
    recs = [json.loads(l) for l in (ROOT / "ladder_lk_scan.jsonl").open()]
    interesting = [r for r in recs if r.get("shape") in
                   ("defender_unique", "attacker_unique", "both_leaders")]
    print("candidates:", len(interesting))

    con = Store(ROOT.parent / "var" / "store").connect()
    verdict = {f: (s, l, rr, wp, lp) for f, s, l, rr, wp, lp in con.execute(
        "SELECT file, decision_source, loser_side, decision_reason, "
        "winner_player, loser_player FROM games WHERE kind='ladder'").fetchall()}
    con.close()

    # split: did the shipped decider decide the game leader_death?
    dec = [r for r in interesting
           if verdict.get(r["file"], ("",))[0] == "leader_death"]
    undec = [r for r in interesting if r not in dec]
    print("shipped verdict leader_death:", len(dec),
          " other/undecided:", len(undec))

    def show(r):
        p = REPLAYS / r["file"]
        txt = load_text(p)
        root = wml.parse(txt)
        scen = root.child("scenario")
        sides = []
        if scen:
            for s in scen.children_named("side"):
                n = s.get_int("side", 0)
                if n:
                    sides.append((n, s.get("type"), s.get("controller"),
                                  s.get("current_player")))
        cmds = collect_commands(root)
        # terminal attack attrs
        from wesnothstats.parse import terminal_command
        term = terminal_command(cmds)
        a = term.child("attack") if term else None
        print("-" * 72)
        print(r["file"])
        for s in sides:
            print("   side", s)
        if a is not None:
            print("   terminal attack from_side=%r att=%r def=%r" % (
                term.get("from_side"), a.get("attacker_type"),
                a.get("defender_type")))
        print("   shape=%s role=%s victim=%s  store=%s" % (
            r.get("shape"), r.get("role"), r.get("victim"),
            verdict.get(r["file"])))

    print("\n===== DECIDED leader_death candidates (potential wrong verdicts) =====")
    for r in dec:
        show(r)

    print("\n===== UNDECIDED / other candidates =====")
    for r in undec:
        show(r)


if __name__ == "__main__":
    main()
