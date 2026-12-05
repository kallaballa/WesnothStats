#!/usr/bin/env python3
"""How do 1.18 LADDER games actually end? Categorise every ending."""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

OUT = ROOT / "ladder_replays18"


def analyse(p):
    root = wml.parse(load_text(p))
    # leader types + controllers
    leader = {}
    scen = root.child("scenario")
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                leader[n] = {"type": s.get("type"), "ctrl": s.get("controller"),
                             "player": s.get("current_player")}
    cmds = []
    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                cmds.append(child)
            walk(child)
    walk(root)

    last_tags = [t for t, _ in cmds[-1].children] if cmds else []
    # surrenders
    sur = []
    msgs = []
    attacks = []
    for c in cmds:
        if c.child("surrender"):
            sur.append(c.child("surrender").get("side_number"))
        sp = c.child("speak")
        if sp and sp.get("id") == "server":
            msgs.append(sp.get("message", ""))
        a = c.child("attack")
        if a:
            attacks.append((c.get("from_side"), a.get("attacker_type"), a.get("defender_type")))
    sur_msg = any("surrender" in m.lower() for m in msgs)
    left_msg = any("has left the game" in m for m in msgs)
    # last meaningful command (skip random_seed/countdown_update)
    meaningful = [c for c in cmds if not c.child("random_seed") and not c.child("countdown_update")]
    last_kind = None
    for t, _ in (meaningful[-1].children if meaningful else []):
        last_kind = t
        break
    # does the final attack's defender match a leader type?
    last_attack_leader = False
    if attacks:
        _, att, dfn = attacks[-1]
        for n, d in leader.items():
            if d["type"] == dfn:
                last_attack_leader = n
    return {"file": p.name, "leaders": leader, "sur": sur, "sur_msg": sur_msg,
            "left_msg": left_msg, "last_tag": tuple(last_tags), "last_kind": last_kind,
            "last_attack_leader": last_attack_leader, "n_attacks": len(attacks)}


rows = [analyse(p) for p in sorted(OUT.glob("*.bz2"))]

end_kind = Counter()
for r in rows:
    if r["sur"] or r["sur_msg"]:
        end_kind["surrender (explicit)"] += 1
    elif r["left_msg"]:
        end_kind["player left / drop"] += 1
    elif r["last_attack_leader"]:
        end_kind["ends on attack hitting a leader type"] += 1
    elif r["last_kind"] in ("move",):
        end_kind["ends on a move"] += 1
    else:
        end_kind[f'other (last={r["last_kind"]})'] += 1

print(f"ladder games analysed: {len(rows)}")
print("\n=== ending categories ===")
for k, v in end_kind.most_common():
    print(f"  {v:5d}  {k}")

print("\n=== last meaningful command tag ===")
for k, v in Counter(r["last_kind"] for r in rows).most_common():
    print(f"  {v:5d}  {k}")

print("\n=== last command child tags ===")
for k, v in Counter(r["last_tag"] for r in rows).most_common(10):
    print(f"  {v:5d}  {k}")

print("\n=== games ending on an attack whose defender matches a leader type ===")
print("  ", sum(1 for r in rows if r["last_attack_leader"]))
print("=== games with explicit surrender ===", sum(1 for r in rows if r["sur"] or r["sur_msg"]))
print("=== games with 'has left the game' ===", sum(1 for r in rows if r["left_msg"]))
