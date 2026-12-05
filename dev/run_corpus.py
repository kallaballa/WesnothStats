#!/usr/bin/env python3
"""Run the new parse+decide pipeline over the 196-replay 1.18 ladder corpus."""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats.decide import decide_text  # noqa: E402
from wesnothstats.parse import load_text  # noqa: E402

OUT = ROOT / "ladder_replays18"

src = Counter()
reason = Counter()
conf = Counter()
errors = 0
agree = Counter()
rows = []

for p in sorted(OUT.glob("*.bz2")):
    try:
        text = load_text(p)
    except Exception as e:  # noqa: BLE001
        errors += 1
        print("LOAD FAIL", p.name, e)
        continue
    g = decide_text(text, file=p.name)
    src[g.decision_source or "(undecided)"] += 1
    reason[g.decision_reason] += 1
    conf[g.decision_confidence or "-"] += 1
    if g.decision_source == "surrender":
        agree[g.end.get("agreeing_signals")] += 1
    if g.decided:
        fac = tuple(sorted(s.faction or "?" for s in g.sides))
        rows.append((fac, g.winner_side, g.decision_source))

print("files:", sum(src.values()), "load errors:", errors)
print("source:", dict(src))
print("confidence:", dict(conf))
print("reason:", dict(reason.most_common()))
print("surrender agreement:", dict(agree))
print("\ndecided:", len(rows))
for fac, w, s in rows[:20]:
    print("  ", fac, "winner", w, s)
