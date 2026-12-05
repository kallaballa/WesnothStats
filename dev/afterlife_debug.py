#!/usr/bin/env python3
"""Debug the ambiguous_surrender and ratings-join issues."""
import bz2
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import afterlife as al  # noqa: E402
from wesnothstats.decide import decide_text  # noqa: E402
from wesnothstats.parse import parse_game  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"

files = sorted(OUT.glob("*.bz2"))
shown = 0
for p in files:
    text = bz2.decompress(p.read_bytes()).decode("utf-8", "replace")
    cmds_box = []
    root_box = []
    g = decide_text(text, file=p.name)
    parse_game(text, file=p.name, commands=cmds_box, root_out=root_box)
    if g.decision_reason == "ambiguous_surrender":
        by_player = {s.player: s.number for s in g.sides if s.player}
        surs = [c.child("surrender").get_int("side_number", -1)
                for c in cmds_box if c.child("surrender")]
        if shown < 8:
            shown += 1
            print("=====", p.name)
            print("  sides:", [(s.number, s.player, s.controller) for s in g.sides])
            print("  ratings:", g.ratings)
            print("  server msgs:", g.server_messages)
            print("  surrender raws:", surs)
            print("  end:", g.end)
