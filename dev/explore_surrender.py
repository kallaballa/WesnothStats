#!/usr/bin/env python3
"""Correlate [surrender] side_number with server messages and side identities."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text, _collect_commands  # noqa: E402

for p in sorted(Path(__file__).resolve().parent.glob("replays/*.bz2")):
    root = wml.parse(load_text(p))
    sides = {s.get("side"): s.get("current_player")
             for tag, s in root.children if tag == "side"}
    surs = [c.child("surrender").get("side_number")
            for c in _collect_commands(root) if c.child("surrender") is not None]
    if not surs:
        continue
    msgs = [c.child("speak").get("message")
            for c in _collect_commands(root)
            if c.child("speak") is not None and c.child("speak").get("id") == "server"]
    print(f"\n### {p.name}")
    print("  sides:", sides)
    print("  surrender side_number:", surs)
    for m in msgs:
        if "surrender" in m.lower() or "control" in m.lower() or "observer" in m.lower():
            print("   server:", m)
