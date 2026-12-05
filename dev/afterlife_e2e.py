#!/usr/bin/env python3
"""End-to-end: decide the sampled Afterlife replays, build a Store, report."""
import bz2
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import analytics  # noqa: E402
from wesnothstats.decide import decide_text  # noqa: E402
from wesnothstats.report import build_report  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"


def main():
    files = sorted(OUT.glob("*.bz2"))
    games = []
    for p in files:
        text = bz2.decompress(p.read_bytes()).decode("utf-8", "replace")
        g = decide_text(text, file=p.name)
        # title often only lives in the day index; fake the date for the run
        g.date = p.name[:10]
        games.append(g)
    print(f"decided {len(games)} games")
    print("kinds:", dict(Counter(g.kind for g in games)))
    print("decided:", sum(1 for g in games if g.decided))
    print("reasons:", dict(Counter(g.decision_reason for g in games)))
    print("sources:", dict(Counter(g.decision_source for g in games if g.decided)))
    # store + analytics
    store = Store(ROOT / "afterlife_store")
    store.append(games, "run-e2e")
    sm = analytics.afterlife_summary(store)
    print("\nrated_games:", sm["rated_games"])
    print("team_belance:\n", sm["team_balance"])
    print("rating agreement:", sm["rating_agreement"])
    print("recruits head:\n", sm["recruits"].head(10) if not sm["recruits"].empty else "(none)")
    path = build_report(store, ROOT / "afterlife_report", afterlife=True)
    print("\nreport:", path)
    # ladder view must be empty on this store
    print("ladder load_decided:", len(analytics.load_decided(store, "all")))


if __name__ == "__main__":
    main()
