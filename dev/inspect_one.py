#!/usr/bin/env python3
"""Print the structural skeleton of one replay for grounding."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

p = Path(sys.argv[1]) if len(sys.argv) > 1 else sorted((ROOT / "ladder_replays18").glob("*.bz2"))[0]
text = load_text(p)
root = wml.parse(text)
print("FILE", p.name, "bytes", len(text))
print("top-level tags:", [t for t, _ in root.children])
for t, n in root.children:
    print(f"  [{t}] attrs={list(n.attrs)[:12]} nchildren={len(n.children)}")
scen = root.child("scenario")
if scen:
    print("\n[scenario] attrs:", dict(list(scen.attrs.items())[:20]))
    for t, n in scen.children:
        print(f"  [scenario/{t}] attrs={list(n.attrs)[:15]} nchildren={len(n.children)}")
    for s in scen.children_named("side"):
        print("  side:", {k: s.get(k) for k in ("side", "current_player", "controller", "faction_name", "team_name", "type", "defeat_condition")})
# second replay: command stream
reps = root.children_named("replay")
print("\n# replay blocks:", len(reps))
if len(reps) >= 2:
    cmds = reps[1].children_named("command")
    print("# commands:", len(cmds))
    print("last 3 commands:")
    for c in cmds[-3:]:
        print("  cmd attrs:", c.attrs, "children:", [(t, dict(x.attrs)) for t, x in c.children])
