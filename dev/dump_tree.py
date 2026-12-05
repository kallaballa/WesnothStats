#!/usr/bin/env python3
"""Dump the top-level node structure of a replay."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

p = Path(sys.argv[1])
root = wml.parse(load_text(p))

print(f"ROOT attrs ({len(root.attrs)}): {sorted(root.attrs)}")
print()

def show(node, depth=0, count=[0]):
    for tag, child in node.children:
        count[0] += 1
        if count[0] > 120:
            return
        pad = "  " * depth
        attrs = ",".join(list(child.attrs)[:6])
        nkids = len(child.children)
        print(f"{pad}[{tag}] kids={nkids} attrs={attrs}")
        if depth < 2:
            show(child, depth + 1, count)

show(root)
print(f"\n(total shown: {count[0]})")
