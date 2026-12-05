#!/usr/bin/env python3
"""Where do end-of-scenario records live, and do any carry an OUTCOME?"""
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

OUT = ROOT / "ladder_replays18"

last_cmd_tag = Counter()
endlevel_ctx = Counter()
result_vals = Counter()
tail_examples = {}

for p in sorted(OUT.glob("*.bz2")):
    text = load_text(p)
    root = wml.parse(text)

    # the command stream = every [command] under any [replay]
    cmds = []
    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                cmds.append(child)
            walk(child)
    walk(root)

    # last command's child tags
    if cmds:
        tags = [t for t, _ in cmds[-1].children]
        last_cmd_tag[tuple(sorted(tags))] += 1

    # find [endlevel] contexts by ancestor path
    paths = Counter()
    def w2(node, path):
        for tag, child in node.children:
            if tag == "endlevel":
                key = "/".join(path + [tag])
                paths[key] += 1
                r = child.get("result")
                if r:
                    result_vals[(key, r)] += 1
                    if (key, r) not in tail_examples:
                        tail_examples[(key, r)] = p.name
            w2(child, path + [tag])
    w2(root, [])
    for k, v in paths.items():
        endlevel_ctx[k] += v

print("=== last-command child tags (top) ===")
for k, v in last_cmd_tag.most_common(15):
    print(f"  {v:5d}  {k}")

print("\n=== [endlevel] ancestor paths ===")
for k, v in endlevel_ctx.most_common():
    print(f"  {v:5d}  {k}")

print("\n=== [endlevel] with result= (path, value) ===")
for (k, r), v in result_vals.most_common():
    print(f"  {v:5d}  path={k}  result={r!r}  eg={tail_examples[(k,r)]}")

# Are there commands with endlevel / game over / results?
print("\n=== command children containing outcome-ish tags across corpus ===")
oc = Counter()
for p in sorted(OUT.glob("*.bz2")):
    text = load_text(p)
    root = wml.parse(text)
    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                for t, _ in child.children:
                    if any(s in t for s in ("end", "victory", "defeat", "result", "over", "finish")):
                        oc[t] += 1
            walk(child)
    walk(root)
print("  ", dict(oc))
