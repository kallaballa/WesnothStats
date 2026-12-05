#!/usr/bin/env python3
"""Where do hitpoints / kill / result / status / choose live? Show contexts."""
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

replays = sorted(Path(__file__).resolve().parent.glob("replays/*.bz2"))

# For each interesting attr, record the ancestor path where it appears.
paths = Counter()
samples = {}

def walk(node, path):
    for tag, child in node.children:
        for k in child.attrs:
            if k in ("hitpoints", "kill", "result", "status", "damage_inflicted",
                     "damage_taken", "lost", "max_hitpoints", "increase_damage",
                     "remove_advancement", "add_advancement", "restore", "unstore"):
                key = "/".join(path + [tag]) + "@" + k
                paths[key] += 1
                if key not in samples:
                    samples[key] = dict(child.attrs)
        walk(child, path + [tag])

for p in replays:
    try:
        root = wml.parse(load_text(p))
        walk(root, [])
    except Exception:
        pass

print("=== ancestor path @ attr -> count ===")
for k, v in paths.most_common():
    print(f"  {v:5d}  {k}")

print("\n=== samples ===")
for k in sorted(samples):
    d = samples[k]
    d2 = {kk: (vv[:50] if isinstance(vv, str) else vv) for kk, vv in list(d.items())[:14]}
    print(f"  {k}: {d2}")

# Show all [choose] commands and their siblings
print("\n=== [choose] command examples ===")
shown = 0
for p in replays:
    root = wml.parse(load_text(p))
    for tag, node in root.children:
        if tag != "replay":
            continue
        for ctag, cmd in node.children:
            if cmd.has("choose") and shown < 5:
                print(f"-- {p.name}")
                def r(n, ind=4):
                    for k, v in n.attrs.items():
                        print(" " * ind + f"{k}={v[:60]!r}")
                    for t, c in n.children:
                        print(" " * ind + f"[{t}]")
                        r(c, ind + 2)
                r(cmd)
                shown += 1
    if shown >= 5:
        break

# Show any command containing hitpoints or kill
print("\n=== commands containing hitpoints/kill ===")
shown = 0
for p in replays:
    root = wml.parse(load_text(p))
    for tag, node in root.children:
        if tag != "replay":
            continue
        for ctag, cmd in node.children:
            txt = str(cmd)
            if (cmd.has("modify_unit") or cmd.has("store_unit") or cmd.has("kill")
                    or "hitpoints" in txt or cmd.has("unit")) and shown < 6:
                print(f"-- {p.name}")
                def r2(n, ind=4):
                    for k, v in list(n.attrs.items())[:10]:
                        print(" " * ind + f"{k}={v[:50]!r}")
                    for t, c in n.children[:6]:
                        print(" " * ind + f"[{t}] kids={len(c.children)}")
                r2(cmd)
                shown += 1
    if shown >= 6:
        break
