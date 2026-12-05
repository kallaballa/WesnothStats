#!/usr/bin/env python3
"""Definitive census: is *any* death/HP/outcome signal recorded in a replay?

Writes a full report to /tmp/replay_census.txt and prints a summary.
"""
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

L = []
def out(*a):
    L.append(" ".join(str(x) for x in a))

replays = sorted(Path(__file__).resolve().parent.glob("replays/*.bz2"))

attr_names = Counter()
tag_names = Counter()
attr_samples = {}          # attr -> one sample value
cmd_child_tags = Counter()

INTEREST = ("kill", "die", "dead", "death", "hit", "hp", "damage", "casualt",
            "advance", "result", "victory", "defeat", "lost", "alive", "status",
            "statistics", "summar", "slain", "destroy")

for p in replays:
    try:
        root = wml.parse(load_text(p))
    except Exception as e:
        out("FAIL", p.name, e)
        continue

    def walk(node):
        for tag, child in node.children:
            tag_names[tag] += 1
            for k, v in child.attrs.items():
                attr_names[k] += 1
                if k not in attr_samples:
                    attr_samples[k] = v[:80]
            walk(child)

    walk(root)

    # command child tags
    for tag, node in root.children:
        if tag != "replay":
            continue
        for ctag, cmd in node.children:
            for ct, _ in cmd.children:
                cmd_child_tags[ct] += 1

out("REPLAYS:", len(replays))
out("=" * 70)
out("\nATTRIBUTES whose NAME is interesting (kill/die/hp/damage/...):")
for k in sorted(attr_names, key=lambda x: -attr_names[x]):
    if any(s in k.lower() for s in INTEREST):
        out(f"  {attr_names[k]:7d}  {k:32s}  sample={attr_samples[k]!r}")

out("\nALL attribute names (count):")
for k in sorted(attr_names, key=lambda x: -attr_names[x]):
    out(f"  {attr_names[k]:7d}  {k}")

out("\nALL command child tags:")
for k in sorted(cmd_child_tags, key=lambda x: -cmd_child_tags[x]):
    out(f"  {cmd_child_tags[k]:7d}  [{k}]")

out("\nALL tag names:")
for k in sorted(tag_names, key=lambda x: -tag_names[x]):
    out(f"  {tag_names[k]:7d}  [{k}]")

Path("/tmp/replay_census.txt").write_text("\n".join(L))

# summary to stdout
print(f"replays={len(replays)} distinct_attrs={len(attr_names)} distinct_tags={len(tag_names)}")
print("\nInteresting attribute names:")
for k in sorted(attr_names, key=lambda x: -attr_names[x]):
    if any(s in k.lower() for s in INTEREST):
        print(f"  {attr_names[k]:7d}  {k:32s} = {attr_samples[k]!r}")
print("\nCommand child tags:", dict(cmd_child_tags))
print("\nwrote /tmp/replay_census.txt")
