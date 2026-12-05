#!/usr/bin/env python3
"""Dump the command structure of one replay so we can see how deaths appear."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text, _collect_commands  # noqa: E402

p = Path(sys.argv[1])
root = wml.parse(load_text(p))
cmds = _collect_commands(root)
print(f"{len(cmds)} commands in {p.name}\n")

def render(node, indent=0):
    pad = "  " * indent
    for k, v in node.attrs.items():
        vv = v if len(v) < 60 else v[:57] + "..."
        print(f"{pad}{k}={vv!r}")
    for tag, child in node.children:
        print(f"{pad}[{tag}]")
        render(child, indent + 1)
        print(f"{pad}[/{tag}]")

# print the first command containing a checkup that has a death-ish result,
# then the last few commands
shown = 0
for i, cmd in enumerate(cmds):
    txt = " ".join(f"{k}={v}" for k, v in cmd.attrs.items())
    for tag, child in cmd.children:
        if tag == "attack":
            if shown < 2:
                print(f"--- command #{i} (attack) ---")
                render(cmd)
                shown += 1
            break

print("\n=== LAST 3 commands ===")
for cmd in cmds[-3:]:
    render(cmd)
    print("~~~")
