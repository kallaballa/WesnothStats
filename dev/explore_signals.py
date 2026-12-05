#!/usr/bin/env python3
"""Exploration: what signals of unit/leader death exist in modern replays?"""
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text, _collect_commands  # noqa: E402

replays = sorted(Path(__file__).resolve().parent.glob("replays/*.bz2"))
print(f"examining {len(replays)} replays\n")

all_attr = Counter()
all_checkup_tags = Counter()
all_result_children = Counter()
all_tags = Counter()

for p in replays:
    try:
        text = load_text(p)
        root = wml.parse(text)
    except Exception as e:
        print("FAIL", p.name, e)
        continue

    def walk(node):
        for tag, child in node.children:
            all_tags[tag] += 1
            for k in child.attrs:
                all_attr[k] += 1
            walk(child)
    walk(root)

    cmds = _collect_commands(root)
    for cmd in cmds:
        cu = cmd.child("checkup")
        if cu is None:
            continue
        for tag, child in cu.children:
            all_checkup_tags[tag] += 1
            for ctag, _ in child.children:
                all_result_children[ctag] += 1
            for k in child.attrs:
                all_attr["checkup." + k] += 1

print("=== attribute names mentioning kill/die/hp/leader/defeat ===")
for k, v in sorted(all_attr.items()):
    if any(x in k.lower() for x in ("kill", "die", "hp", "leader", "defeat", "lost", "dead")):
        print(f"  {v:6d}  {k}")

print("\n=== checkup child tags ===", dict(all_checkup_tags))
print("=== result children ===", dict(all_result_children))

print("\n=== top-level tag counts (top 40) ===")
for k, v in all_tags.most_common(40):
    print(f"  {v:7d}  [{k}]")
