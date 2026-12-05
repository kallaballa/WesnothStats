#!/usr/bin/env python3
"""Correct parser for replays.wesnoth.org day listings + ladder survey."""
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter

UA = "WesnothStats/2.0 (authorized crawler)"
BASE = "https://replays.wesnoth.org"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8", "replace")


def parse_day(html, day):
    out = []
    for m in re.finditer(
        r'href="([^"]+\.bz2)".*?indexcollastmod">([^<]*)<.*?indexcolsize">\s*([^<]*)</td>'
        r'(?:.*?indexcoldesc">(.*?)</td>)?', html, re.S):
        href, mtime, size, desc = m.group(1), m.group(2).strip(), m.group(3).strip(), m.group(4) or ""
        def field(name):
            mm = re.search(r'<i>%s</i>:\s*<b>(.*?)</b>' % name, desc)
            return mm.group(1).strip() if mm else ""
        out.append({
            "day": day,
            "name": urllib.parse.unquote(href),
            "href": href,
            "mtime": mtime,
            "size": size,
            "title": field("title"),
            "mods": field("modifications"),
            "era": field("era"),
            "players": field("players"),
        })
    return out


def main():
    days = sys.argv[1:] or ["1.18/2026/12/04", "1.18/2026/12/03", "1.18/2026/12/02",
                            "1.18/2026/11/19", "1.18/2026/01/20"]
    all_e = []
    for d in days:
        try:
            e = parse_day(fetch(f"{BASE}/{d}/"), d)
        except Exception as ex:  # noqa: BLE001
            print(f"{d}: FAIL {ex}")
            continue
        print(f"{d}: {len(e)} entries")
        all_e += e

    print(f"\ntotal entries: {len(all_e)}")
    ladder = [e for e in all_e if e["name"].lower().startswith("ladder")]
    print(f"ladder games: {len(ladder)}  ({100*len(ladder)/max(1,len(all_e)):.1f}%)")

    print("\n=== ladder scenarios (filename prefix) ===")
    for k, v in Counter(re.split(r'_Turn_|Turn_', e["name"])[0] for e in ladder).most_common():
        print(f"  {v:5d}  {k}")

    print("\n=== ladder eras ===")
    for k, v in Counter(e["era"] for e in ladder).most_common():
        print(f"  {v:5d}  {k!r}")

    print("\n=== ladder mods ===")
    for k, v in Counter(e["mods"] for e in ladder).most_common(10):
        print(f"  {v:5d}  {k!r}")

    print("\n=== ladder player counts (comma count +1) ===")
    for k, v in Counter(e["players"].count(",") + (1 if e["players"].strip() else 0)
                        for e in ladder).most_common():
        print(f"  {v:5d}  {k} players")

    print("\n=== ladder turn numbers in filename ===")
    turns = Counter()
    for e in ladder:
        mm = re.search(r'_Turn_(\d+)_', e["name"])
        if mm:
            turns[int(mm.group(1))] += 1
    print("  ", dict(sorted(turns.items())))

    print("\n=== ladder samples ===")
    for e in ladder[:20]:
        print(f"  {e['name'][:60]:60s} | era={e['era'][:18]:18s} | players={e['players'][:40]}")


if __name__ == "__main__":
    main()
