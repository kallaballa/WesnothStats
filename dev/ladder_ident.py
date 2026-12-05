#!/usr/bin/env python3
"""How are LADDER games identified in the 1.18 archive? Parse day-listing metadata.

The day index embeds, per file:  title : … modifications : … era : … players : …
"""
import re
import sys
import urllib.request
from collections import Counter

UA = "WesnothStats/2.0 (authorized crawler)"
BASE = "https://replays.wesnoth.org"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8", "replace")


def parse_day(html):
    """Yield dicts: filename, title, era, players, mods, size."""
    # Split on anchors; each anchor is <a href="NAME.bz2">NAME.bz2</a> <date> <size> meta...
    entries = []
    # Normalise: each entry begins at href="....bz2"
    parts = re.split(r'(?=<a href="[^"]+\.bz2")', html)
    for chunk in parts:
        m = re.match(r'<a href="([^"]+\.bz2)"', chunk)
        if not m:
            continue
        name = urllib.parse.unquote(m.group(1)) if False else m.group(1)
        title = re.search(r'title\s*:\s*(.*?)(?:modifications\s*:|era\s*:|players\s*:|$)', chunk)
        era = re.search(r'era\s*:\s*([^<]*)', chunk)
        players = re.search(r'players\s*:\s*([^<]*)', chunk)
        mods = re.search(r'modifications\s*:\s*(.*?)(?:era\s*:|players\s*:|$)', chunk)
        size = re.search(r'>\s*([0-9.]+[KMG]?)\s*<', chunk)
        entries.append({
            "name": name,
            "title": title.group(1).strip() if title else "",
            "era": era.group(1).strip() if era else "",
            "players": players.group(1).strip() if players else "",
            "mods": mods.group(1).strip() if mods else "",
        })
    return entries


import urllib.parse  # noqa: E402

if __name__ == "__main__":
    day = sys.argv[1] if len(sys.argv) > 1 else "1.18/2026/12/04"
    html = fetch(f"{BASE}/{day}/")
    entries = parse_day(html)
    print(f"{day}: {len(entries)} entries")
    ladder = [e for e in entries if "ladder" in (e["era"] + " " + e["title"]).lower()]
    print(f"  ladder-ish: {len(ladder)}")
    print("\n  all eras:")
    for k, v in Counter(e["era"] for e in entries).most_common(15):
        print(f"    {v:5d}  {k!r}")
    print("\n  ladder samples:")
    for e in ladder[:15]:
        print(f"    {e['name'][:55]:55s} era={e['era']!r} title={e['title'][:40]!r}")
    # filename conventions
    print("\n  filename prefixes (before first '_Turn' or 'Turn'):")
    pref = Counter(re.split(r'_Turn_|Turn_', e["name"])[0] for e in entries)
    for k, v in pref.most_common(15):
        print(f"    {v:5d}  {k}")
