#!/usr/bin/env python3
"""Why did terminal-attack leader deaths not decide? Dump every terminal attack."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import load_text, collect_commands, terminal_command, extract_sides  # noqa: E402
from wesnothstats.decide import decide, controller_timeline  # noqa: E402
from wesnothstats.parse import parse_game  # noqa: E402

OUT = ROOT / "ladder_replays18"

for p in sorted(OUT.glob("*.bz2")):
    text = load_text(p)
    root = wml.parse(text)
    cmds = collect_commands(root)
    term = terminal_command(cmds)
    if term is None:
        continue
    a = term.child("attack")
    if a is None:
        continue
    sides = extract_sides(root)
    lt = {s.number: s.leader_type for s in sides}
    att, dfn = a.get("attacker_type"), a.get("defender_type")
    att_hit = [s.number for s in sides if s.leader_type == att]
    def_hit = [s.number for s in sides if s.leader_type == dfn]
    ctrl = controller_timeline(cmds, sides)
    print(f"{p.name[:55]:55s} att={att!r} def={dfn!r} att_hit={att_hit} def_hit={def_hit} "
          f"leader={lt} ctrl={ctrl}")
