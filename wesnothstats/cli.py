"""``wstats`` — the WesnothStats 2.0 command line.

    wstats crawl    --release 1.18 [--year 2026 --month 12 | --months 3]
    wstats download --release 1.18 [--filter ladder|all] [--limit N]
    wstats decide   [--manifest var/replays.jsonl]
    wstats report   [--source all|surrender|leader_death] [--bootstrap 200]
    wstats all      --months 1          # crawl -> download -> decide -> report

Ladder-only, two-player is the default scope; ``--filter all`` widens it.
Nothing here opens a display or touches a GPU (H1/H4).
"""

from __future__ import annotations

import argparse
import datetime as _dt
import sys
from pathlib import Path

from . import analytics, report
from .crawl import Catalogue, crawl
from .download import Downloader, select_from_catalogue
from .net import DEFAULT_UA, HttpClient
from .pipeline import decide_all, iter_replay_paths
from .store import Store

DEFAULT_RELEASE = "1.18"


class Layout:
    """Where a run keeps its cache, catalogue, replays, store and report."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.cache = self.root / "cache"
        self.replays = self.root / "replays"
        self.store = self.root / "store"
        self.report = self.root / "report"
        self.catalogue = self.root / "catalogue.sqlite"
        for p in (self.cache, self.replays, self.store, self.report):
            p.mkdir(parents=True, exist_ok=True)


def _recent_months(n: int) -> list[tuple[str, str]]:
    today = _dt.date.today()
    out = []
    y, m = today.year, today.month
    for _ in range(n):
        out.append((str(y), f"{m:02d}"))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return list(reversed(out))


def _log(verbose):
    def _p(*a):
        if verbose:
            print(*a, flush=True)
    return _p

# ---------------------------------------------------------------------------
# Sub-commands
# ---------------------------------------------------------------------------

def cmd_crawl(args) -> int:
    lay = Layout(args.state_root)
    client = HttpClient(lay.cache, ua=args.ua, min_delay=args.delay, timeout=args.timeout)
    cat = Catalogue(lay.catalogue)
    months = ([(str(args.year), f"{args.month:02d}")] if args.month
              else _recent_months(args.months))
    grand = {"days": 0, "entries": 0, "ladder": 0}
    for y, m in months:
        print(f"crawl {args.release}/{y}/{m}", flush=True)
        r = crawl(client, cat, args.release, year=y, month=m,
                  only_ladder=not args.filter_all, force=args.force,
                  verbose=_log(args.verbose))
        for k in grand:
            grand[k] += r[k]
        print(f"  → {r['entries']} files, {r['ladder']} ladder", flush=True)
    print(f"catalogue: {cat.count()} entries, {cat.count_ladder()} ladder "
          f"(total crawled days this run: {grand['days']})")
    cat.close()
    return 0


def cmd_download(args) -> int:
    lay = Layout(args.state_root)
    cat = Catalogue(lay.catalogue)
    if cat.count() == 0:
        print("catalogue is empty — run `wstats crawl` first", file=sys.stderr)
        return 2
    if args.afterlife:
        mode = "afterlife"
    elif args.filter_all:
        mode = "all"
    else:
        mode = "ladder"
    rows = select_from_catalogue(
        cat, release=args.release, filter_mode=mode,
        only_2p=not (args.any_players or args.afterlife),
        date_from=args.date_from, date_to=args.date_to, limit=args.limit)
    print(f"selected {len(rows)} games (filter={mode}, "
          f"{'any' if args.any_players or args.afterlife else '2'}-player)")
    if not rows:
        return 0
    client = HttpClient(lay.cache, ua=args.ua, min_delay=args.delay, timeout=args.timeout)
    dl = Downloader(lay.replays, client)
    res = dl.run(rows, workers=args.workers, progress=_log(True))
    print(f"downloaded {res['downloaded']} ok, {res['failed']} failed → {lay.replays}")
    return 0 if res["failed"] == 0 else 1


def cmd_decide(args) -> int:
    lay = Layout(args.state_root)
    manifest = Path(args.manifest) if args.manifest else (lay.replays.parent / "replays.jsonl")
    pairs = iter_replay_paths(manifest)
    if not pairs:
        print(f"no replay manifest / entries at {manifest} — run `wstats download` first",
              file=sys.stderr)
        return 2
    store = Store(lay.store)
    res = decide_all(pairs, store, workers=args.workers, progress=_log(True))
    print(f"decided {res['games']} games in {res['seconds']}s "
          f"→ {res['by_source']}")
    return 0


def _open_store(args) -> Store:
    lay = Layout(args.state_root)
    try:
        return Store(lay.store)
    except Exception:
        return Store(lay.store)


def cmd_report(args) -> int:
    lay = Layout(args.state_root)
    store = Store(lay.store)
    try:
        store.connect().close()
    except FileNotFoundError:
        print("no decided games in the store — run `wstats decide` first", file=sys.stderr)
        return 2

    # Two corpora, two reports, two HTML files.  `afterlife` writes the Afterlife
    # report instead of the ladder one; `both` writes each.  Building the ladder
    # report never emits an Afterlife section (they are different games).
    want_ladder = not args.afterlife or args.both
    want_afterlife = args.afterlife or args.both

    # `--both` promises two reports.  Check the Afterlife corpus *before* writing
    # anything, so the failure cannot leave a fresh ladder report next to a
    # missing (or stale) Afterlife report — a half-written pair that looks
    # complete is worse than no output at all.
    if want_afterlife and not analytics.has_afterlife(store):
        print("no Afterlife games in the store — run "
              "`wstats download --afterlife` then `wstats decide`",
              file=sys.stderr)
        if args.both:
            print("`--both` needs both corpora; nothing was written.",
                  file=sys.stderr)
        return 2

    counts = _report_counts(lay, store)
    s = store.summary()

    if want_ladder:
        path = report.build_report(store, lay.report, source=args.source,
                                   bootstrap=args.bootstrap, counts=counts,
                                   compare=args.compare)
        print(f"ladder report → {path}")
    if want_afterlife:
        path = report.build_afterlife_report(store, lay.report,
                                             bootstrap=args.bootstrap)
        print(f"afterlife report → {path}")

    print(f"stratum mix: {s['by_source']}")
    return 0


def _report_counts(lay: Layout, store: Store) -> dict:
    counts = {}
    cat = Catalogue(lay.catalogue)
    if cat.count():
        counts["crawled"] = cat.count()
        counts["ladder"] = cat.count_ladder()
    cat.close()
    counts["downloaded"] = len(list(lay.replays.glob("*.bz2")))
    s = store.summary()
    counts["parsed"] = s["games"]
    counts["decided"] = sum(v for k, v in s["by_source"].items() if k != "(undecided)")
    return counts


def cmd_analyse(args) -> int:
    lay = Layout(args.state_root)
    store = Store(lay.store)
    df = analytics.load_decided(store, args.source)
    print(f"decided games ({args.source}): {len(df)}")
    fs = analytics.faction_strength(df)
    if not fs.empty:
        print("\nfaction strength:")
        print(fs.to_string(index=False))
    r = analytics.ratings(df, by="faction", bootstrap=args.bootstrap)
    if not r.empty:
        print("\nfaction ratings:")
        print(r.to_string(index=False))
    mm = analytics.matchup_matrix(df)
    if mm and mm.get("p") is not None and not mm["p"].empty:
        print("\nmatchup matrix (P row beats column):")
        print((mm["p"] * 100).round(0).fillna(-1).astype(int).to_string())
    return 0


def cmd_afterlife(args) -> int:
    """Print the Afterlife Rated analytics tables (no report build)."""
    lay = Layout(args.state_root)
    store = Store(lay.store)
    try:
        store.connect().close()
    except FileNotFoundError:
        print("no decided games in the store — run `wstats decide` first", file=sys.stderr)
        return 2
    sm = analytics.afterlife_summary(store)
    print(f"Afterlife Rated: {sm['rated_games']} decided games "
          f"(all decided Afterlife: {sm['all_decided']})")
    fs = sm["faction_strength"]
    if fs is not None and not fs.empty:
        print("\nfaction strength:")
        print(fs.to_string(index=False))
    tb = sm["team_balance"]
    if tb is not None and not tb.empty:
        print("\nteam balance:")
        print(tb.to_string(index=False))
    r = sm["ratings"]
    if r is not None and not r.empty:
        print("\nplayer ratings:")
        print(r.head(20).to_string(index=False))
    ag = sm["rating_agreement"]
    print(f"\nAfterBot rating agreement: n={ag['games']} "
          f"hit_rate={ag['hit_rate']:.3f} brier={ag['brier']:.3f} "
          f"mean_expected={ag['mean_expected']:.3f}")
    rec = sm["recruits"]
    if rec is not None and not rec.empty:
        print("\nrecruit meta:")
        print(rec.to_string(index=False))
    cov = analytics.afterlife_coverage(store)
    print("\ncoverage by kind/reason:")
    print(cov.to_string(index=False))
    return 0


def cmd_all(args) -> int:
    # Give the composed sub-commands the attributes they read.
    defaults = {
        "filter_all": False, "force": False, "year": None, "month": None,
        "manifest": "", "source": getattr(args, "source", "all"),
        "bootstrap": getattr(args, "bootstrap", 0),
        "compare": getattr(args, "compare", False),
        "afterlife": getattr(args, "afterlife", False),
        "both": getattr(args, "both", False),
    }
    for k, v in defaults.items():
        if not hasattr(args, k):
            setattr(args, k, v)
    for step in (cmd_crawl, cmd_download, cmd_decide, cmd_report):
        if step(args) != 0:
            return 1
    return 0


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="wstats", description="WesnothStats 2.0")
    p.add_argument("--state-root", default="var", help="state directory (default: var)")
    p.add_argument("--release", default=DEFAULT_RELEASE)
    p.add_argument("--ua", default=DEFAULT_UA)
    p.add_argument("--delay", type=float, default=0.0,
                   help="min seconds between requests (0 = unthrottled, the default)")
    p.add_argument("--timeout", type=float, default=45.0)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("crawl", help="index day listings (metadata only)")
    c.add_argument("--year")
    c.add_argument("--month", type=int)
    c.add_argument("--months", type=int, default=1, help="crawl the last N months")
    c.add_argument("--all", dest="filter_all", action="store_true",
                   help="note metadata for all games, not just ladder")
    c.add_argument("--force", action="store_true",
                   help="re-fetch days already marked crawled")
    c.set_defaults(func=cmd_crawl)

    d = sub.add_parser("download", help="download selected replays (ladder by default)")
    d.add_argument("--all", dest="filter_all", action="store_true",
                   help="include non-ladder games (explicit opt-in, large)")
    d.add_argument("--afterlife", action="store_true",
                   help="download the AfterBot 'Afterlife Rated' series instead")
    d.add_argument("--any-players", action="store_true", help="do not restrict to 2p")
    d.add_argument("--date-from", default="")
    d.add_argument("--date-to", default="")
    d.add_argument("--limit", type=int, default=0)
    d.set_defaults(func=cmd_download)

    de = sub.add_parser("decide", help="parse + decide downloaded replays")
    de.add_argument("--manifest", default="")
    de.set_defaults(func=cmd_decide)

    an = sub.add_parser("analyse", help="print analytics tables")
    an.add_argument("--source", choices=["all", "surrender", "leader_death"], default="all")
    an.add_argument("--bootstrap", type=int, default=0)
    an.set_defaults(func=cmd_analyse)

    al = sub.add_parser("afterlife", help="print Afterlife Rated (AfterBot) tables")
    al.set_defaults(func=cmd_afterlife)

    rp = sub.add_parser("report", help="build the self-contained HTML report")
    rp.add_argument("--source", choices=["all", "surrender", "leader_death"], default="all")
    rp.add_argument("--bootstrap", type=int, default=0)
    rp.add_argument("--compare", action="store_true",
                    help="add the side-by-side surrender vs leader_death section (plan §8 #12)")
    rp.add_argument("--afterlife", action="store_true",
                    help="build the Afterlife Rated report (afterlife.html) "
                         "instead of the ladder report")
    rp.add_argument("--both", action="store_true",
                    help="build both the ladder (index.html) and the Afterlife "
                         "(afterlife.html) reports")
    rp.set_defaults(func=cmd_report)

    allp = sub.add_parser("all", help="crawl -> download -> decide -> report")
    allp.add_argument("--months", type=int, default=1)
    allp.add_argument("--limit", type=int, default=0)
    allp.add_argument("--any-players", action="store_true")
    allp.add_argument("--afterlife", action="store_true",
                      help="crawl -> download the Afterlife Rated series -> decide "
                           "-> build only the Afterlife report")
    allp.add_argument("--date-from", default="")
    allp.add_argument("--date-to", default="")
    allp.add_argument("--source", choices=["all", "surrender", "leader_death"], default="all")
    allp.add_argument("--bootstrap", type=int, default=0)
    allp.add_argument("--compare", action="store_true",
                      help="add the side-by-side stratum section (plan §8 #12)")
    allp.set_defaults(func=cmd_all)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
