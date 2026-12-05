#!/usr/bin/env python3
"""Real end-to-end run: catalogue -> download -> decide_all -> report.

Uses the actual production pipeline (net, download, multiprocessing decide,
store, report) on a spread sample of Afterlife Rated games.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import analytics  # noqa: E402
from wesnothstats.crawl import Catalogue  # noqa: E402
from wesnothstats.download import Downloader, select_from_catalogue  # noqa: E402
from wesnothstats.net import HttpClient  # noqa: E402
from wesnothstats.pipeline import decide_all  # noqa: E402
from wesnothstats.report import build_report  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 600
RUN = ROOT / "afterlife_run"
RUN.mkdir(exist_ok=True)
replays = RUN / "replays"
replays.mkdir(exist_ok=True)


def main():
    cat = Catalogue(ROOT.parent / "var" / "catalogue.sqlite")
    rows = select_from_catalogue(cat, release="1.18", filter_mode="afterlife")
    step = max(1, len(rows) // N)
    rows = rows[::step][:N]
    cat.close()
    print(f"selected {len(rows)} rated games across {rows[0]['date']}..{rows[-1]['date']}")

    client = HttpClient(ROOT.parent / "var" / "cache")
    dl = Downloader(replays, client)
    res = dl.run(rows, workers=12, progress=lambda *a: None)
    print(f"downloaded {res['downloaded']} ok, {res['failed']} failed")

    from wesnothstats.pipeline import iter_replay_paths
    pairs = iter_replay_paths(replays.parent / "replays.jsonl")
    print(f"deciding {len(pairs)} replays")
    store = Store(RUN / "store")
    out = decide_all(pairs, store, progress=lambda *a: None)
    print(f"decided {out['games']} ({out['seconds']}s) sources={out['by_source']}")

    s = store.summary()
    print("store by_source:", s["by_source"])
    cov = analytics.afterlife_coverage(store)
    print("\ncoverage by kind/reason:\n", cov.to_string(index=False))
    sm = analytics.afterlife_summary(store)
    print(f"\nrated decided: {sm['rated_games']}")
    print("team balance:\n", sm["team_balance"].to_string(index=False))
    print("faction strength:\n",
          sm["faction_strength"].to_string(index=False)
          if not sm["faction_strength"].empty else "(none)")
    print("rating agreement:", sm["rating_agreement"])
    print("ladder view (must be ladder only):",
          len(analytics.load_decided(store, "all")))
    path = build_report(store, RUN / "report", afterlife=True, bootstrap=20)
    print("report:", path)


if __name__ == "__main__":
    main()
