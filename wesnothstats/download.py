"""Download replays, filtered to ladder games by default (plan §9.1-9.2).

The filter runs against the *catalogue metadata*, so out-of-scope games are
never fetched.  Downloads are cached on disk by URL hash (via
:class:`~wesnothstats.net.HttpClient`), fetched with a bounded worker pool, and
recorded in a ``replays.jsonl`` manifest carrying the local path + sha256 so a
resumed run re-fetches nothing.
"""

from __future__ import annotations

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from .crawl import Catalogue
from .net import HttpClient


@dataclass
class DownloadResult:
    url: str
    name: str
    path: str
    size: int
    sha256: str
    ok: bool
    error: str = ""


def select_from_catalogue(
    catalogue: Catalogue,
    *,
    release: str,
    filter_mode: str = "ladder",
    only_2p: bool = True,
    date_from: str = "",
    date_to: str = "",
    limit: int = 0,
) -> list[dict]:
    """Choose catalogue entries to download.

    ``filter_mode``:
      * ``"ladder"`` (default) — ladder games only;
      * ``"afterlife"`` — AfterBot's "Afterlife Rated" series only;
      * ``"all"`` — every game (explicit opt-in, large).
    ``only_2p`` additionally restricts to two-player games (the v1 scope).
    """
    where = ["release = ?"]
    params: list = [release]
    if filter_mode == "ladder":
        where.append("is_ladder = 1")
    elif filter_mode == "afterlife":
        where.append("is_afterlife_rated = 1")
    if only_2p and filter_mode != "afterlife":
        # The rated Afterlife series has four sides, not the ladder's 1v1.
        where.append("n_players = 2")
    if date_from:
        where.append("date >= ?")
        params.append(date_from)
    if date_to:
        where.append("date <= ?")
        params.append(date_to)
    sql = ("SELECT url, name, date, size_bytes, title, era, players, n_players "
           "FROM entries WHERE " + " AND ".join(where) + " ORDER BY date, name")
    if limit:
        sql += f" LIMIT {int(limit)}"
    cur = catalogue.db.execute(sql, params)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, row, strict=False)) for row in cur.fetchall()]


class Downloader:
    def __init__(self, replays_dir: str | Path, client: HttpClient) -> None:
        self.dir = Path(replays_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.client = client
        self.manifest = self.dir.parent / "replays.jsonl"
        self._lock = threading.Lock()
        self._done: dict[str, dict] = {}
        if self.manifest.exists():
            for line in self.manifest.read_text().splitlines():
                if line.strip():
                    rec = json.loads(line)
                    self._done[rec["url"]] = rec

    def have(self, url: str) -> dict | None:
        rec = self._done.get(url)
        if rec and rec.get("ok") and Path(rec["path"]).exists():
            return rec
        return None

    def download(self, entry: dict) -> DownloadResult:
        url = entry["url"]
        cached = self.have(url)
        if cached is not None:
            return DownloadResult(url, entry["name"], cached["path"], cached["size"],
                                  cached["sha256"], True)
        name = entry["name"]
        # Names are unique-ish but collide across days; prefix with the date.
        dest = self.dir / f"{entry['date']}_{name}"
        try:
            resp = self.client.get(url)
            data = resp.body
            sha = hashlib.sha256(data).hexdigest()
            dest.write_bytes(data)
            res = DownloadResult(url, name, str(dest), len(data), sha, True)
        except Exception as exc:
            res = DownloadResult(url, name, str(dest), 0, "", False, f"{type(exc).__name__}: {exc}")
        with self._lock:
            self._done[url] = {"url": url, "name": name, "path": res.path,
                               "size": res.size, "sha256": res.sha256, "ok": res.ok,
                               "error": res.error}
            with self.manifest.open("a") as fh:
                fh.write(json.dumps(self._done[url]) + "\n")
        return res

    def run(self, entries: list[dict], *, workers: int = 8, progress=lambda *a: None) -> dict:
        ok = failed = skipped = 0
        results: list[DownloadResult] = []
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = {ex.submit(self.download, e): e for e in entries}
            for i, fut in enumerate(as_completed(futs), 1):
                r = fut.result()
                results.append(r)
                if r.ok:
                    ok += 1
                else:
                    failed += 1
                if i % 25 == 0 or i == len(entries):
                    progress(f"  {i}/{len(entries)} downloaded ({failed} failed)")
        return {"downloaded": ok, "failed": failed, "skipped": skipped,
                "results": results}
