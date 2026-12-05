#!/usr/bin/env python3
"""Drop out-of-scope games from the local replay set (derived state).

A scope decision (e.g. "Balanced-Era games are not regarded") changes which
catalogue entries are in scope, but the on-disk replay set + manifest were built
under the old scope.  This removes the now-out-of-scope files from
``var/replays`` and their manifest lines, so a following ``wstats decide``
rebuilds a clean store.  Scoped by the catalogue's ``is_ladder`` flag.

Usage:  python dev/rescope_replays.py [--dry-run]
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "var"
REPLAYS = STATE / "replays"
MANIFEST = STATE / "replays.jsonl"
CATALOGUE = STATE / "catalogue.sqlite"


def in_scope_urls() -> set[str]:
    db = sqlite3.connect(CATALOGUE)
    # Ladder scope only; the Afterlife series has its own flag and is untouched.
    rows = db.execute("SELECT url FROM entries WHERE is_ladder = 1").fetchall()
    db.close()
    return {r[0] for r in rows}


def main() -> None:
    dry = "--dry-run" in sys.argv
    scope = in_scope_urls()
    lines = [ln for ln in MANIFEST.read_text().splitlines() if ln.strip()]
    kept, dropped = [], []
    removed_paths = []
    for ln in lines:
        rec = json.loads(ln)
        if rec.get("url") in scope:
            kept.append(ln)
        else:
            dropped.append(rec)
            p = Path(rec.get("path", ""))
            if p.exists():
                removed_paths.append(p)
    print(f"manifest: {len(lines)} lines -> keep {len(kept)}, drop {len(dropped)}")
    for rec in dropped:
        print("  drop:", Path(rec.get("path", "")).name, "|", rec.get("url", ""))
    if dry:
        print("dry-run: no changes")
        return
    MANIFEST.write_text("".join(ln + "\n" for ln in kept))
    for p in removed_paths:
        p.unlink()
    print(f"removed {len(removed_paths)} replay files; manifest rewritten")


if __name__ == "__main__":
    main()
