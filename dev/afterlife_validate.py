#!/usr/bin/env python3
"""Prototype + validate the Afterlife decision rule on the sampled corpus.

Rule:
  surrender (exact):  server "[p] has surrendered." / [surrender]
  leader_death (high): last [attack]'s attacker/defender type is exactly one
                       HUMAN side's leader; that human loses, the other wins.
"""
import bz2
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import collect_commands  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"
SURR_RE = re.compile(r"^(?P<player>.+?)\s+has\s+surrendered\.?$", re.I)
LEFT_RE = re.compile(r"has\s+left\s+the\s+game", re.I)


def analysed(root):
    scen = root.child("scenario")
    sides = []
    for s in (scen.children_named("side") if scen else []):
        sides.append({"n": s.get_int("side", 0), "player": s.get("current_player", ""),
                      "ctrl": s.get("controller", ""), "leader": s.get("type", ""),
                      "faction": s.get("faction_name") or s.get("faction", "")})
    cmds = collect_commands(root)
    return sides, cmds


def decide(sides, cmds):
    humans = {s["n"]: s for s in sides if s["ctrl"] == "human"}
    by_player = {s["player"]: s["n"] for s in sides if s["player"]}
    msgs = [c.child("speak").get("message", "") for c in cmds
            if c.child("speak") and c.child("speak").get("id") == "server"]
    # surrender
    loser = None
    for m in msgs:
        mm = SURR_RE.match(m.strip())
        if mm and mm.group("player") in by_player:
            loser = by_player[mm.group("player")]
    got_sur = any(c.child("surrender") for c in cmds)
    if loser is not None:
        return "surrender", loser
    if got_sur:
        return "surrender_cmd_only", None
    # leader death: last attack
    last_attack = None
    for c in cmds:
        a = c.child("attack")
        if a is not None:
            last_attack = a
    if last_attack is None:
        return "no_attack", None
    at, dt = last_attack.get("attacker_type", ""), last_attack.get("defender_type", "")
    hl = {s["n"]: s["leader"] for s in humans.values()}
    hit_att = [n for n, t in hl.items() if t and t == at]
    hit_def = [n for n, t in hl.items() if t and t == dt]
    if len(hit_def) == 1 and not hit_att:
        return "leader_death_def", hit_def[0]
    if len(hit_att) == 1 and not hit_def:
        return "leader_death_att", hit_att[0]
    if hit_att and hit_def:
        return "leader_death_both", None
    # drop signal?
    if any(LEFT_RE.search(m) for m in msgs):
        return "dropped", None
    return "no_end", None


def main():
    files = sorted(OUT.glob("*.bz2"))
    outcomes = Counter()
    losers = Counter()
    winner_derivable = 0
    pairs = []
    for p in files:
        root = wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))
        sides, cmds = analysed(root)
        how, loser = decide(sides, cmds)
        outcomes[how] += 1
        if loser is not None:
            winner_derivable += 1
            others = [s["n"] for s in sides if s["ctrl"] == "human" and s["n"] != loser]
            losers[(how, loser, tuple(others))] += 1
    print(f"files: {len(files)}")
    print("outcomes:", dict(outcomes))
    print("winner derivable:", winner_derivable, "/", len(files))
    print("\n(how, loser_side, winner_candidates) top:")
    for k, v in losers.most_common(20):
        print(f"  {v:4d}  {k}")


if __name__ == "__main__":
    main()
