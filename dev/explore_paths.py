#!/usr/bin/env python3
"""Report where the interesting blocks live (ancestor paths)."""
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

out = []
p = Path(sys.argv[1])
root = wml.parse(load_text(p))

out.append("ROOT children:")
for tag, child in root.children:
    out.append(f"  [{tag}] kids={len(child.children)} attrs={sorted(child.attrs)[:8]}")

# ancestor path of [command], [side], [statistics], [carryover_sides_start]
targets = {"command", "side", "statistics", "carryover_sides_start", "multiplayer_side"}
paths = Counter()

def walk(node, path):
    for tag, child in node.children:
        if tag in targets:
            paths["/".join(path + [tag])] += 1
        walk(child, path + [tag])

walk(root, [])
out.append("\nAncestor paths for interesting tags:")
for k, v in paths.most_common():
    out.append(f"  {v:6d}  {k}")

Path("/tmp/structure.txt").write_text("\n".join(out))
print("\n".join(out[:60]))
