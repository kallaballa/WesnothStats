#!/usr/bin/env python3
"""Inspect checkup/result contents and look for leader-death evidence."""
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text, _collect_commands  # noqa: E402

p = Path(sys.argv[1])
root = wml.parse(load_text(p))

result_attrs = Counter()
checkupX = Counter()

def walk(node):
    for tag, child in node.children:
        if tag == "result":
            for k in child.attrs:
                result_attrs[k] += 1
        if tag.startswith("checkup"):
            checkupX[tag] += 1
        walk(child)
walk(root)

print("=== result attribute names ===")
for k, v in result_attrs.most_common():
    print(f"  {v:7d}  {k}")
print("=== checkup* tags in whole doc ===", dict(checkupX))

# Show any result that mentions death-ish
print("\n=== sample results with death-ish attrs ===")
shown = 0
def walk2(node):
    global shown
    for tag, child in node.children:
        if tag == "result" and any(
            "kill" in k or "die" in k or "hp" in k or "advance" in k
            for k in child.attrs
        ):
            if shown < 15:
                print("  ", dict(child.attrs))
                shown += 1
        walk2(child)
walk2(root)

# Look for the leader unit's fate: any [unit] with canrecruit in whole doc
print("\n=== [unit] blocks (attrs keys) sample ===")
n = 0
def walk3(node):
    global n
    for tag, child in node.children:
        if tag == "unit" and n < 8:
            keys = list(child.attrs)[:12]
            print("  unit attrs:", keys)
            # inside unit, look for canrecruit
            print("     canrecruit:", child.get("canrecruit"), "side:", child.get("side"),
                  "type:", child.get("type"), "id:", child.get("id"))
            n += 1
        walk3(child)
walk3(root)
