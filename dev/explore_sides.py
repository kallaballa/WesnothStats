#!/usr/bin/env python3
"""Show side-number -> player mapping and surrender commands for replays."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text, _collect_commands  # noqa: E402

for p in sorted(Path(__file__).resolve().parent.glob("replays/*.bz2")):
    root = wml.parse(load_text(p))
    # top-level sides (setup)
    print(f"\n### {p.name}")
    print("  init sides:",
          [(s.get("side"), s.get("current_player"), s.get("controller"), s.get("team_name"))
           for tag, s in root.children if tag == "side"])
    # game title / scenario
    print("  title:", root.get("mp_game_title"), "| scenario:", root.get("scenario"))
    # surrenders + server msgs
    surs = []
    for cmd in _collect_commands(root):
        sc = cmd.child("surrender")
        if sc is not None:
            surs.append(sc.get("side_number"))
    if surs:
        print("  SURRENDERS:", surs)
