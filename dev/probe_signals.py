#!/usr/bin/env python3
"""Probe: controller distribution, surrender signal mapping, terminal shapes."""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

OUT = ROOT / "ladder_replays18"


def commands(root):
    out = []
    def walk(n):
        for t, c in n.children:
            if t == "command":
                out.append(c)
            walk(c)
    walk(root)
    return out


def terminal(cmds):
    keep = [c for c in cmds if not all(t in ("random_seed", "countdown_update") for t, _ in c.children)]
    return keep[-1] if keep else None


ctrl = Counter()
n_sides = Counter()
sur_cmd = 0
sur_msg = 0
both = 0
mapping = Counter()
last_kind = Counter()
term_attack_shapes = Counter()
flags = Counter()

for p in sorted(OUT.glob("*.bz2")):
    try:
        root = wml.parse(load_text(p))
    except Exception as e:  # noqa: BLE001
        flags[f"parse_error: {type(e).__name__}"] += 1
        continue
    scen = root.child("scenario")
    sides = {}
    if scen:
        for s in scen.children_named("side"):
            n = s.get_int("side", 0)
            if n:
                sides[n] = s
    n_sides[len(sides)] += 1
    for n, s in sides.items():
        ctrl[s.get("controller")] += 1

    cmds = commands(root)
    surs = [c.child("surrender").get("side_number") for c in cmds if c.child("surrender")]
    msgs = [c.child("speak").get("message", "") for c in cmds
            if c.child("speak") and c.child("speak").get("id") == "server"]
    loser_msg = None
    for m in msgs:
        if m.lower().endswith("has surrendered."):
            loser_msg = m[: -len(" has surrendered.")]
    has_cmd = bool(surs)
    has_msg = loser_msg is not None
    if has_cmd:
        sur_cmd += 1
    if has_msg:
        sur_msg += 1
    if has_cmd and has_msg:
        both += 1
        raw = int(surs[0])
        # which side (1-based) does player loser_msg play?
        loser_side = None
        for n, s in sides.items():
            if s.get("current_player") == loser_msg:
                loser_side = n
        if loser_side is not None:
            if raw + 1 == loser_side:
                mapping["cmd == msg_side - 1 (0-based)"] += 1
            elif raw == loser_side:
                mapping["cmd == msg_side (1-based)"] += 1
            else:
                mapping[f"other raw={raw} loser_side={loser_side}"] += 1
        else:
            mapping["msg loser not an initial player"] += 1

    t = terminal(cmds)
    if t is None:
        last_kind["<none>"] += 1
    else:
        kinds = [k for k, _ in t.children]
        last_kind[kinds[0] if kinds else "<empty>"] += 1
        a = t.child("attack")
        if a is not None:
            lt = {s.get("type") for s in sides.values()}
            att, dfn = a.get("attacker_type"), a.get("defender_type")
            term_attack_shapes[("att" if att in lt else "-", "def" if dfn in lt else "-")] += 1

print("files:", sum(n_sides.values()))
print("controller distribution:", dict(ctrl))
print("n_sides distribution:", dict(n_sides))
print("surrender: cmd-only", sur_cmd, "msg-only", sur_msg, "both", both)
print("surrender mapping:", dict(mapping))
print("last meaningful command kind:", dict(last_kind.most_common(12)))
print("terminal attack shapes (att_leader, def_leader):", dict(term_attack_shapes))
print("flags:", dict(flags))
