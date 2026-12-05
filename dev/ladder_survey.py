#!/usr/bin/env python3
"""Survey day-listings for LADDER games (era contains 'ladder'); metadata only."""
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pathlib import Path

UA = "WesnothStats/2.0 (authorized crawler)"
BASE = "https://replays.wesnoth.org"
OUT = Path(__file__).resolve().parent / "ladder_survey.txt"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode("utf-8", "replace")


def days(month):
    html = fetch(f"{BASE}/{month}/")
    return sorted({urllib.parse.unquote(m) for m in
                   re.findall(r'href="(\d\d)/"', html)})


def parse_day(day):
    try:
        html = fetch(f"{BASE}/{day}/")
    except Exception:
        return []
    rows = []
    for m in re.finditer(
        r'href="([^"]+\.bz2)".*?indexcollastmod">([^<]*)<.*?indexcolsize">\s*([^<]*)</td>'
        r'(?:.*?indexcoldesc">(.*?)</td>)?', html, re.S):
        href, mtime, size, desc = m.group(1), m.group(2).strip(), m.group(3).strip(), m.group(4) or ""
        def field(name):
            mm = re.search(r'<i>%s</i>:\s*<b>(.*?)</b>' % name, desc)
            return mm.group(1).strip() if mm else ""
        era = field("era")
        title = field("title")
        if "ladder" not in (era + " " + title).lower():
            continue
        rows.append({"day": day, "name": urllib.parse.unquote(href), "era": era,
                     "title": title, "players": field("players"),
                     "mods": field("modifications"), "size": size})
    return rows


def main():
    months = ["1.18/2026/09", "1.18/2026/10", "1.18/2026/11", "1.18/2026/12"]
    alldays = []
    for mo in months:
        ds = days(mo)
        alldays += [f"{mo}/{d}" for d in ds]
    print(f"days to survey: {len(alldays)}")

    found = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for rows in ex.map(parse_day, alldays):
            found += rows

    print(f"\nLADDER replays found: {len(found)}")
    print("by era:", Counter(f["era"] for f in found).most_common())
    print("by month:", Counter("/".join(f["day"].split("/")[:3]) for f in found).most_common())
    print("by scenario:", Counter(re.split(r'_Turn_', f["name"])[0] for f in found).most_common(12))
    turns = Counter(int(m.group(1)) for f in found if (m := re.search(r'_Turn_(\d+)_', f["name"])))
    print("turn distribution:", dict(sorted(turns.items())))

    OUT.write_text("\n".join(f"{f['day']}\t{f['name']}\t{f['era']}\t{f['title']}\t{f['players']}"
                             for f in found))
    print(f"\nwrote {OUT}")
    for f in found[:15]:
        print("  ", f["day"], f["name"][:60])


if __name__ == "__main__":
    main()
