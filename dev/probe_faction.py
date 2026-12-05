#!/usr/bin/env python3
"""Probe faction derivation: faction_name distribution + recruit lists + leader types."""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

OUT = ROOT / "ladder_replays18"

fac = Counter()
fac_alt = Counter()
recruits = Counter()
recruit_first = Counter()
leaders = Counter()
sidekeys = Counter()

for p in sorted(OUT.glob("*.bz2")):
    root = wml.parse(load_text(p))
    scen = root.child("scenario")
    if not scen:
        continue
    for s in scen.children_named("side"):
        for k in s.attrs:
            sidekeys[k] += 1
        fac[s.get("faction_name")] += 1
        fac_alt[s.get("faction")] += 1
        r = s.get("recruit") or ""
        recruits[r] += 1
        rp = s.get("previous_recruits") or ""
        recruit_first[(r.split(",")[0] if r else "<none>")] += 1
        if rp:
            recruit_first[("PREV:" + rp.split(",")[0])] += 1
        leaders[s.get("type")] += 1

print("faction_name distribution:", dict(fac.most_common(20)))
print("faction distribution:", dict(fac_alt.most_common(10)))
print("\nside attr keys:", dict(sidekeys.most_common(40)))
print("\nfirst recruit token:", dict(recruit_first.most_common(40)))
print("\nleader types (top 40):", dict(leaders.most_common(40)))
