"""Crawl the official replays.wesnoth.org index (metadata only).

The Apache "fancy index" pages embed per-file metadata in the description cell:

    <a href="NAME.bz2">NAME.bz2</a> ... <i>title</i>: <b>…</b>
        <i>modifications</i>: <b>…</b> <i>era</i>: <b>…</b> <i>players</i>: <b>…</b>

so games can be classified **before** any ``.bz2`` body is fetched — the single
biggest performance lever (plan §9.1).  ``robots.txt`` disallows the tree, but
the user has explicit admin permission to crawl the authorised release, so this
stays polite: metadata pages only, one request per directory, cached.

The catalogue is an idempotent SQLite table; re-crawling a day updates rows in
place rather than duplicating them.
"""

from __future__ import annotations

import re
import sqlite3
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from .net import HttpClient

BASE = "https://replays.wesnoth.org"

# One directory entry begins at the .bz2 anchor.
_ENTRY_SPLIT = re.compile(r'(?=<a href="[^"]+\.bz2")')
_HREF = re.compile(r'<a href="([^"]+\.bz2)"')
_MTIME = re.compile(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2})')
_SIZE = re.compile(r'>\s*([0-9.]+)\s*([KMG])?\s*<')
_SHORTDATE = re.compile(r'href="(\d\d)/"')
_YEAR = re.compile(r'href="(\d{4})/"')
_SCALE = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}

# An entry is a *ladder* game when the era says so.  The filename/title also
# often contain "ladder" (e.g. "2p__Den_of_Onis_+__(ladder)"), which is a
# *map* name — matching it pulled non-ladder eras (Ageless, The Great Steppe,
# era_magic, …) into the ladder scope and leaked their factions ("barbarians")
# into the stats.  Scope is the ladder/ranked era, per plan §1.
#
# "Ladder_Era_Balanced" also starts with "ladder" but is a *modded* balance
# variant, not the competitive ladder/ruleset; per the user's scope decision the
# Balanced-Era games are not regarded, so any era carrying "balanced" is out.
_LADDER_ERA_PREFIXES = ("ladder", "ranked")
_LADDER_ERA_EXCLUDE = "balanced"


def _is_ladder(era: str, title: str, name: str) -> bool:
    e = (era or "").strip().lower()
    if not e.startswith(_LADDER_ERA_PREFIXES):
        return False
    return _LADDER_ERA_EXCLUDE not in e


# "Afterlife Rated" is the official, AfterBot-hosted Afterlife series.  Its day
# -index metadata identifies it with a *precise* scheme: the era is
# ``Afterlife_era_default`` and the title is ``Afterlife Rated #<n>!``.  Both
# are required.  This keeps look-alikes out — a hand-hosted "AfterLife Rated
# unofficial" / "AfterLife Rated: we do it ourselves" lobby on ``era_default``
# is *not* the series.  AfterBot's presence in ``players`` is deliberately NOT
# used: many official games have an empty players field in the index, and
# non-Afterlife hosts (e.g. "Mini Maps League") also run AfterBot.
_AFTERLIFE_ERA = "afterlife_era_default"
_AFTERLIFE_RATED_RE = re.compile(r"afterlife\s+rated\s*#\d+", re.IGNORECASE)


def _is_afterlife_rated(era: str, title: str) -> bool:
    if (era or "").strip().lower() != _AFTERLIFE_ERA:
        return False
    return bool(_AFTERLIFE_RATED_RE.search(title or ""))


@dataclass
class Entry:
    url: str
    release: str
    date: str            # YYYY-MM-DD
    name: str
    mtime: str
    size_bytes: int
    title: str
    era: str
    mods: str
    players: str
    n_players: int
    is_ladder: bool
    is_afterlife_rated: bool = False

    def as_row(self) -> tuple:
        return (
            self.url, self.release, self.date, self.name, self.mtime, self.size_bytes,
            self.title, self.era, self.mods, self.players, self.n_players,
            int(self.is_ladder), int(self.is_afterlife_rated),
        )


def parse_day(html: str, release: str, day: str) -> list[Entry]:
    """Parse one day-index page into :class:`Entry` records."""
    base = f"{BASE}/{day}"
    parts = day.split("/")
    iso_date = "-".join(parts[-3:]) if len(parts) >= 3 else day
    out: list[Entry] = []
    for chunk in _ENTRY_SPLIT.split(html):
        m = _HREF.match(chunk)
        if not m:
            continue
        href = m.group(1)
        name = urllib.parse.unquote(href)
        mt = _MTIME.search(chunk)
        sz = _SIZE.search(chunk)
        size = 0
        if sz:
            size = int(float(sz.group(1)) * _SCALE.get(sz.group(2) or "", 1))

        def field(key: str, chunk: str = chunk) -> str:
            fm = re.search(rf'<i>{re.escape(key)}</i>\s*:?\s*<b>(.*?)</b>', chunk, re.DOTALL)
            if fm:
                return fm.group(1).strip()
            pm = re.search(rf'<i>{re.escape(key)}</i>\s*:\s*([^<\n]*)', chunk)
            return pm.group(1).strip() if pm else ""

        title, era, mods, players = (field("title"), field("era"),
                                     field("modifications"), field("players"))
        nmatch = [p.strip() for p in players.split(",") if p.strip()]
        is_ladder = _is_ladder(era, title, name)
        is_afterlife = _is_afterlife_rated(era, title)
        out.append(Entry(
            url=f"{base}/{href}", release=release, date=iso_date,
            name=name, mtime=mt.group(1) if mt else "", size_bytes=size,
            title=title, era=era, mods=mods, players=players,
            n_players=len(nmatch), is_ladder=is_ladder,
            is_afterlife_rated=is_afterlife,
        ))
    return out


def list_days(client: HttpClient, release: str, year: str, month: str) -> list[str]:
    url = f"{BASE}/{release}/{year}/{month}/"
    html = client.get_text(url)
    return sorted({urllib.parse.unquote(m) for m in _SHORTDATE.findall(html)})


def list_months(client: HttpClient, release: str, year: str) -> list[str]:
    url = f"{BASE}/{release}/{year}/"
    html = client.get_text(url)
    return sorted({urllib.parse.unquote(m) for m in _SHORTDATE.findall(html)})


def list_years(client: HttpClient, release: str) -> list[str]:
    url = f"{BASE}/{release}/"
    html = client.get_text(url)
    return sorted({urllib.parse.unquote(m) for m in _YEAR.findall(html)})


class Catalogue:
    """Resumable, idempotent SQLite index of archive metadata."""

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS entries (
        url         TEXT PRIMARY KEY,
        release     TEXT,
        date        TEXT,
        name        TEXT,
        mtime       TEXT,
        size_bytes  INTEGER,
        title       TEXT,
        era         TEXT,
        mods        TEXT,
        players     TEXT,
        n_players   INTEGER,
        is_ladder   INTEGER,
        is_afterlife_rated INTEGER,
        crawled_at  REAL
    );
    CREATE INDEX IF NOT EXISTS idx_entries_ladder ON entries(is_ladder);
    CREATE INDEX IF NOT EXISTS idx_entries_date   ON entries(release, date);
    CREATE INDEX IF NOT EXISTS idx_entries_name   ON entries(name);
    CREATE TABLE IF NOT EXISTS crawled_dirs (
        dir TEXT PRIMARY KEY,
        crawled_at REAL
    );
    CREATE TABLE IF NOT EXISTS meta (
        key TEXT PRIMARY KEY,
        value TEXT
    );
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path))
        self.db.executescript(self.SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Add columns introduced after a catalogue was first created, and
        re-apply classification fixes that change what an existing column means.

        Two migrations matter here:

        * ``is_afterlife_rated`` first appeared without the column; it is
          backfilled from the stored metadata (the *precise* scheme: the era is
          ``Afterlife_era_default`` and the title carries ``Rated #<n>``).
        * the first version of that flag was loose (title ``LIKE '%afterlife
          rated%'``), which admitted hand-hosted look-alikes
          (``AfterLife Rated unofficial`` …).  The ``classify_v2`` stamp
          recomputes the flag once so those impostors are dropped from an
          already-crawled catalogue.
        """
        cols = {row[1] for row in self.db.execute("PRAGMA table_info(entries)")}
        if "is_afterlife_rated" not in cols:
            self.db.execute("ALTER TABLE entries ADD COLUMN is_afterlife_rated INTEGER DEFAULT 0")
        self._set_flag("classify_v2", self._reclassify_v2)
        self.db.execute(
            "CREATE INDEX IF NOT EXISTS idx_entries_afterlife ON entries(is_afterlife_rated)")
        self.db.commit()

    def _get_flag(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def _set_flag(self, key: str, fn) -> None:
        if self._get_flag(key) == "1":
            return
        fn()
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, "1"))

    def _reclassify_v2(self) -> None:
        """Recompute ``is_afterlife_rated`` and ``is_ladder`` with the precise rules."""
        self.db.execute(
            "UPDATE entries SET is_afterlife_rated = CASE WHEN ("
            "  lower(trim(era))='afterlife_era_default' "
            "  AND lower(title) LIKE '%afterlife rated #%'"
            ") THEN 1 ELSE 0 END")
        self.db.execute(
            "UPDATE entries SET is_ladder = CASE WHEN ("
            "  (lower(trim(era)) LIKE 'ladder%' OR lower(trim(era)) LIKE 'ranked%') "
            "  AND lower(trim(era)) NOT LIKE '%balanced%'"
            ") THEN 1 ELSE 0 END")

    def upsert(self, entries: list[Entry]) -> int:
        now = time.time()
        rows = [(*e.as_row(), now) for e in entries]
        self.db.executemany(
            """INSERT INTO entries
               (url,release,date,name,mtime,size_bytes,title,era,mods,players,
                n_players,is_ladder,is_afterlife_rated,crawled_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(url) DO UPDATE SET
                 mtime=excluded.mtime, size_bytes=excluded.size_bytes,
                 title=excluded.title, era=excluded.era, mods=excluded.mods,
                 players=excluded.players, n_players=excluded.n_players,
                 is_ladder=excluded.is_ladder,
                 is_afterlife_rated=excluded.is_afterlife_rated,
                 crawled_at=excluded.crawled_at""",
            rows,
        )
        self.db.commit()
        return len(rows)

    def mark_crawled(self, dir_: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO crawled_dirs VALUES (?,?)", (dir_, time.time()))
        self.db.commit()

    def is_crawled(self, dir_: str) -> bool:
        cur = self.db.execute("SELECT 1 FROM crawled_dirs WHERE dir=?", (dir_,))
        return cur.fetchone() is not None

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]

    def count_ladder(self) -> int:
        return self.db.execute(
            "SELECT COUNT(*) FROM entries WHERE is_ladder=1").fetchone()[0]

    def count_afterlife_rated(self) -> int:
        return self.db.execute(
            "SELECT COUNT(*) FROM entries WHERE is_afterlife_rated=1").fetchone()[0]

    def close(self) -> None:
        self.db.close()


def crawl(
    client: HttpClient,
    catalogue: Catalogue,
    release: str,
    *,
    year: str,
    month: str,
    only_ladder: bool = True,
    max_days: int = 0,
    force: bool = False,
    verbose=lambda *a: None,
) -> dict:
    """Crawl every day directory of one month, appending to the catalogue.

    ``only_ladder`` does not skip the crawl (metadata is cheap) but controls
    what is counted; the *download* step applies the real gate.  Kept here so a
    later `--filter all` can reuse the same catalogue.  ``force`` re-fetches
    days already marked crawled (e.g. after a metadata-parsing fix).
    """
    days = list_days(client, release, year, month)
    if max_days:
        days = days[-max_days:]
    total = ladder = 0
    for d in days:
        day = f"{release}/{year}/{month}/{d}"
        if not force and catalogue.is_crawled(day):
            verbose(f"  skip (cached) {day}")
            continue
        html = client.get_text(f"{BASE}/{day}/")
        entries = parse_day(html, release, day)
        catalogue.upsert(entries)
        catalogue.mark_crawled(day)
        total += len(entries)
        ladder += sum(1 for e in entries if e.is_ladder)
        verbose(f"  {day}: {len(entries)} files ({sum(1 for e in entries if e.is_ladder)} ladder)")
    return {"days": len(days), "entries": total, "ladder": ladder}
