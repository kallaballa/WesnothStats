#!/usr/bin/env python3
"""T1b — internal label audit of the leader_death reconstruction.

There is no external winner/loser label for the 1.18 corpus (the legacy
``data/ladder.csv`` spans 2007-2019; the replays span 2024-2026), so the rule's
error rate must be measured *from the documents themselves*.  This script
quantifies the structural risks the plan names:

1. **Naming uniqueness** — the terminal attack names a *type*; the rule calls
   the game decided because exactly one side's leader has that type.  If the
   same type is also a recruitable/common unit, a non-leader unit could have
   died and the reconstruction could be wrong.  Ladder-era leader types carry an
   ``L_`` prefix (``L_Dark Sorcerer``) that the recruitable base unit does not,
   so an ``L_``-prefixed victim is leader-only by construction.

2. **Competing explanations** — a ``"has left the game"`` server message in the
   same replay means the game could have ended in a drop rather than the
   reconstructed kill.

It also classifies the victim role (defender vs first-strike-retaliation
attacker) and confirms the terminal attack really is terminal.

Usage:  python dev/t1b_audit.py
"""
from __future__ import annotations

import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import (  # noqa: E402
    load_text, collect_commands, extract_sides,
)
from wesnothstats.decide import decide_text, controller_timeline  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"
STORE = ROOT.parent / "var" / "store" / "games"
REAL_ACTIONS = {"move", "attack", "end_turn", "init_side", "recruit"}


def files_for(where: str) -> list[str]:
    import duckdb
    con = duckdb.connect()
    con.execute(f"CREATE VIEW raw AS SELECT *, filename AS _shard "
                f"FROM read_parquet('{STORE}/*.parquet', filename=true)")
    con.execute("CREATE VIEW g AS SELECT * EXCLUDE _shard FROM raw "
                "QUALIFY row_number() OVER (PARTITION BY file ORDER BY _shard DESC)=1")
    rows = con.execute("SELECT file FROM g WHERE " + where).fetchall()
    con.close()
    return sorted(r[0] for r in rows)


def era_leader_types(root) -> set[str]:
    """Every ``leader=`` unit type declared by the replay's ``[era]`` blocks."""
    out: set[str] = set()
    for era in root.children_named("era"):
        for ms in era.children_named("multiplayer_side"):
            for lt in (ms.get("leader", "") or "").split(","):
                lt = lt.strip()
                if lt:
                    out.add(lt)
    return out


def recruited_types(commands) -> set[str]:
    out: set[str] = set()
    for cmd in commands:
        for tag, child in cmd.children:
            if tag == "recruit":
                t = child.get("type", "") or ""
                if t:
                    out.add(t)
    return out


def last_attack_cmd(commands):
    last = None
    for c in commands:
        if c.child("attack") is not None:
            last = c
    return last


def activity_after(commands, holder) -> bool:
    try:
        idx = commands.index(holder)
    except ValueError:
        return False
    return any(any(tag in REAL_ACTIONS for tag, _ in cmd.children)
               for cmd in commands[idx + 1:])


def audit_leader_death() -> dict:
    stats = collections.Counter()
    ambiguous, attacker_role = [], []
    for name in files_for("decision_source='leader_death'"):
        p = REPLAYS / name
        if not p.exists():
            stats["missing"] += 1
            continue
        text = load_text(p)
        root = wml.parse(text)
        cmds = collect_commands(root)
        sides = extract_sides(root)
        g = decide_text(text, file=name)
        stats["n"] += 1
        if g.decision_source != "leader_death":
            stats["reclassified"] += 1
            continue

        victim_type = g.end.get("victim_leader_type", "")
        role = g.end.get("victim_role", "")
        stats[f"role:{role}"] += 1
        recruited = recruited_types(cmds)
        era_leaders = era_leader_types(root)

        # Independent checks that the named type really identifies a *leader*:
        # (a) the ladder era prefixes leader types with ``L_`` and recruitable
        #     units do not carry it;
        # (b) the type is declared as a ``leader=`` of some era faction;
        # (c) it was never recruited in this game (a player could still own the
        #     base unit by other means, so this is the weakest of the three).
        l_pre = victim_type.startswith("L_")
        in_era = victim_type in era_leaders
        not_recruited = victim_type not in recruited
        if l_pre:
            stats["chk_L_prefix"] += 1
        if in_era:
            stats["chk_in_era_leader_set"] += 1
        if not_recruited:
            stats["chk_not_recruited"] += 1
        if not (l_pre or in_era or not_recruited):
            # The type is a plain recruitable unit, not marked a leader and not
            # declared in the era: the only evidence it is a leader is the side
            # block's ``type=``.  Record for manual review.
            stats["residual_ambiguous"] += 1
            if len(ambiguous) < 20:
                ambiguous.append((name, victim_type, role))

        if any("has left the game" in (m or "") for m in g.server_messages):
            stats["has_left_message"] += 1

        holder = last_attack_cmd(cmds)
        if holder is not None and activity_after(cmds, holder):
            stats["activity_after_kill"] += 1

        if role == "attacker" and len(attacker_role) < 12:
            attacker_role.append(
                (name, g.end.get("attacker_type"), g.end.get("defender_type"),
                 [(s.number, s.leader_type, s.controller) for s in sides]))
    return {"stats": stats, "ambiguous": ambiguous, "attacker_role": attacker_role}


def show_non_human(limit: int = 3) -> None:
    files = files_for("decision_reason='non_human_loss'")
    print(f"\n=== discarded non_human_loss games (showing {limit}/{len(files)}) ===")
    for name in files[:limit]:
        p = REPLAYS / name
        if not p.exists():
            continue
        text = load_text(p)
        root = wml.parse(text)
        cmds = collect_commands(root)
        sides = extract_sides(root)
        g = decide_text(text, file=name)
        print(" ", name)
        print("    sides:", [(s.number, s.player, s.controller, s.leader_type)
                             for s in sides])
        print("    final controllers:", controller_timeline(cmds, sides))
        print("    reason:", g.decision_reason, " non_human_sides:",
              g.end.get("non_human_sides"))
        print("    terminal:", g.end.get("via"), g.end.get("attacker_type"),
              "->", g.end.get("defender_type"))


def main() -> None:
    r = audit_leader_death()
    print("=== T1b internal audit: leader_death ===")
    for k, v in sorted(r["stats"].items()):
        if not k.startswith("chk_"):
            print(f"  {k:40s} {v}")
    print("  independent leader-type checks:")
    for k, v in sorted(r["stats"].items()):
        if k.startswith("chk_"):
            print(f"  {k:40s} {v}")
    n = r["stats"].get("n", 0) or 1
    resid = r["stats"].get("residual_ambiguous", 0)
    print(f"\n  residual (no independent leader evidence) = {resid}/{n} = {100*resid/n:.2f}%")
    print(f"  drop co-occurrence (any) = {r['stats'].get('has_left_message', 0)}/{n}")
    print(f"  activity-after-kill = {r['stats'].get('activity_after_kill', 0)}/{n}")
    print("\n  residual examples (manual review):")
    for e in r["ambiguous"]:
        print("   ", e)
    print("\n  attacker-role (first-strike retaliation) examples:")
    for e in r["attacker_role"]:
        print("   ", e)
    if not r["attacker_role"]:
        print("    (none observed)")
    show_non_human()


if __name__ == "__main__":
    main()
