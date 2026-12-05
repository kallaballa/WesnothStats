#!/usr/bin/env python3
"""Comprehensive exploration of replay internals -> /tmp/explore_all.txt"""
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text, _collect_commands  # noqa: E402

lines = []
def out(*a):
    lines.append(" ".join(str(x) for x in a))

replays = sorted(Path(__file__).resolve().parent.glob("replays/*.bz2"))
for p in replays:
    root = wml.parse(load_text(p))
    out("\n" + "=" * 70)
    out("FILE:", p.name)
    out("  title:", root.get("mp_game_title"), "| version:", root.get("version"),
        "| era:", root.get("era_id"))

    scen = root.child("scenario")
    if scen:
        for s in scen.children_named("side"):
            out(f"  init side: side={s.get('side')} player={s.get('current_player')!r} "
                f"ctrl={s.get('controller')!r} type={s.get('type')!r} "
                f"faction={s.get('faction_name')!r} defeat_cond={s.get('defeat_condition')!r} "
                f"team={s.get('team_name')!r} is_host={s.get('is_host')}")

    # carryover snapshots
    for cs in root.children_named("carryover_sides_start"):
        for s in cs.children_named("side"):
            out(f"  FINAL side: side={s.get('side')} player={s.get('current_player')!r} "
                f"ctrl={s.get('controller')!r} type={s.get('type')!r} "
                f"defeat_cond={s.get('defeat_condition')!r} lost={s.get('lost')!r} "
                f"num_units={s.get('num_units')}")

    # controller deltas inside commands
    ctrl_deltas = []
    # leader-attack detection
    leader_attacks = []
    last_cmd_kind = None
    init_sides = []
    end_turns = []
    for cmd in _collect_commands(root):
        for tag, ch in cmd.children:
            if tag == "side":
                ctrl_deltas.append({k: ch.get(k) for k in ("side", "controller", "current_player")})
            if tag == "init_side":
                init_sides.append((ch.get("side"), ch.get("turn")))
            if tag == "end_turn":
                end_turns.append(ch.get("turn"))
            if tag == "attack":
                leader_attacks.append({
                    "from_side": cmd.get("from_side"),
                    "attacker": ch.get("attacker_type"),
                    "defender": ch.get("defender_type"),
                    "turn": ch.get("turn"),
                })
    if ctrl_deltas:
        out("  ctrl deltas in cmds:", ctrl_deltas)
    if init_sides:
        out("  init_side seq:", init_sides[:6], "... last:", init_sides[-3:])
    if end_turns:
        out("  end_turn seq:", end_turns[:4], "... last:", end_turns[-3:])
    out("  #attacks:", len(leader_attacks), " last attacks:",
        leader_attacks[-3:] if leader_attacks else None)

    msgs = [c.child("speak").get("message") for c in _collect_commands(root)
            if c.child("speak") is not None and c.child("speak").get("id") == "server"]
    if msgs:
        out("  server msgs:", msgs)

Path("/tmp/explore_all.txt").write_text("\n".join(lines))
print("wrote /tmp/explore_all.txt", len(lines), "lines")
