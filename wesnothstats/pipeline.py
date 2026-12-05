"""Orchestration: decide a directory of downloaded replays into the store.

Parsing is pure CPU (bz2 + WML), so it is spread across processes with
``multiprocessing`` — no GPU, no display (H1/H4).  Games are written to the
store in shards so a long run is resumable and its progress is observable.
"""

from __future__ import annotations

import multiprocessing as mp
import time
from pathlib import Path

from .decide import decide_text
from .models import Game
from .parse import load_text
from .store import Store


def date_from_path(path: str) -> str:
    """The YYYY-MM-DD day a replay was uploaded, from the archive URL/name.

    Archive URLs are ``…/replays/<release>/<YYYY>/<MM>/<DD>/<name>.bz2`` and the
    downloader prefixes the local file with the same ``YYYY-MM-DD``.  Neither a
    replay body nor the filename otherwise carries the calendar date, so it must
    be recovered here or every game's ``date`` is empty (which collapsed the
    trend chart to a single point).
    """
    import re
    m = re.search(r"/(\d{4})/(\d{2})/(\d{2})/", path.replace("\\", "/"))
    if m:
        return "-".join(m.groups())
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})[_-]", Path(path).name)
    return "-".join(m.groups()) if m else ""


def _decide_one(args: tuple[str, str]) -> dict:
    """Worker: load + decide one replay, return the game as a dict."""
    path, url = args
    date = date_from_path(url) or date_from_path(path)
    try:
        text = load_text(path)
    except Exception as exc:
        g = Game(file=Path(path).name, url=url, date=date,
                 error=f"{type(exc).__name__}: {exc}")
        g.decision_reason = "parse_error"
        return g.as_dict()
    game = decide_text(text, file=Path(path).name, url=url)
    game.date = date
    return game.as_dict()


def iter_replay_paths(manifest: Path) -> list[tuple[str, str]]:
    """(path, url) pairs from a download manifest, in manifest order."""
    import json
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    if not manifest.exists():
        return out
    for line in manifest.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if not rec.get("ok") or not rec.get("path"):
            continue
        if rec["path"] in seen:
            continue
        seen.add(rec["path"])
        out.append((rec["path"], rec["url"]))
    return out


def decide_all(
    replays: list[tuple[str, str]],
    store: Store,
    *,
    workers: int = 0,
    shard: str | None = None,
    shard_size: int = 500,
    progress=lambda *a: None,
) -> dict:
    """Decide every replay, writing Parquet shards to ``store``."""
    if not workers:
        workers = max(1, (mp.cpu_count() or 2))
    shard = shard or time.strftime("run-%Y%m%d-%H%M%S")
    total = len(replays)
    t0 = time.time()
    buffer: list[Game] = []
    written = 0
    sources: dict[str, int] = {}
    idx = 0
    with mp.Pool(processes=workers) as pool:
        for d in pool.imap_unordered(_decide_one, replays, chunksize=16):
            g = Game.from_dict(d)
            buffer.append(g)
            sources[g.decision_source or "(undecided)"] = \
                sources.get(g.decision_source or "(undecided)", 0) + 1
            if len(buffer) >= shard_size:
                write_shard(store, buffer, f"{shard}-{written // shard_size:04d}")
                written += len(buffer)
                buffer = []
            idx += 1
            if idx % 500 == 0 or idx == total:
                rate = idx / max(1e-6, time.time() - t0)
                progress(f"  decided {idx}/{total} ({rate:.0f}/s)")
    if buffer:
        write_shard(store, buffer, f"{shard}-{written // shard_size:04d}")
        written += len(buffer)
    return {"games": total, "written": written, "by_source": sources,
            "seconds": round(time.time() - t0, 2)}


def write_shard(store: Store, games: list[Game], shard: str) -> None:
    store.append(games, shard)


def decide_files(
    store: Store,
    paths: list[str],
    *,
    workers: int = 0,
    progress=lambda *a: None,
) -> dict:
    """Convenience: decide an explicit list of local replay files."""
    return decide_all([(p, "") for p in paths], store, workers=workers, progress=progress)
