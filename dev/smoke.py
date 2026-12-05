#!/usr/bin/env python3
"""End-to-end smoke test on the local 196-replay corpus (offline)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))

from wesnothstats import analytics, report  # noqa: E402
from wesnothstats.pipeline import decide_files  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

state = ROOT / "_smoke"
store = Store(state / "store")
paths = [str(p) for p in sorted((ROOT / "ladder_replays18").glob("*.bz2"))[:120]]
res = decide_files(store, paths, workers=4, progress=lambda *a: None)
print("decide:", res)

df = analytics.load_decided(store, "all")
print("decided rows:", len(df))
fs = analytics.faction_strength(df)
print("\nfaction strength:\n", fs.to_string(index=False))
mm = analytics.matchup_matrix(df)
print("\nmatchup P (row beats col):\n", (mm["p"] * 100).round(0).fillna(-1).astype(int).to_string())
print("\nmatchup n:\n", mm["n"].to_string())
r = analytics.ratings(df, by="faction", bootstrap=20)
print("\nfaction ratings:\n", r.to_string(index=False))
print("\ntempo:", analytics.tempo(df))
print("\ncoverage:\n", analytics.coverage(store).to_string(index=False))

p = report.build_report(store, state / "report", counts={"crawled": 500, "downloaded": len(paths)})
print("\nreport:", p, p.stat().st_size, "bytes")
