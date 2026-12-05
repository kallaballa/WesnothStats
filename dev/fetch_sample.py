#!/usr/bin/env python3
"""Dev helper: fetch a small sample of replays from replays.wesnoth.org for study.

Authorized by the Wesnoth admins. Bounded + polite: small counts, sequential.
"""
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

UA = "WesnothStats/2.0 (contact: elchaschab; authorized crawler)"
BASE = "https://replays.wesnoth.org"


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def list_day(day_url: str):
    html = get(day_url).decode("utf-8", "replace")
    # hrefs look like: <a href="NAME.bz2">NAME.bz2</a>  ... title : ... players : ...
    out = []
    for m in re.finditer(r'href="([^"]+\.bz2)"', html):
        out.append(urllib.parse.unquote(m.group(1)))
    return out


def main():
    day = sys.argv[1] if len(sys.argv) > 1 else "1.18/2026/01/19"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    dest = Path(__file__).resolve().parent / "replays"
    dest.mkdir(parents=True, exist_ok=True)
    names = list_day(f"{BASE}/{day}/")
    # prefer small 2-player default-era games
    names = [x for x in names if x.startswith("2p__")] or names
    got = 0
    for name in names:
        if got >= n:
            break
        out = dest / name
        if out.exists():
            got += 1
            continue
        url = f"{BASE}/{day}/{urllib.parse.quote(name)}"
        try:
            data = get(url)
        except Exception as e:  # noqa: BLE001
            print("skip", name, e)
            continue
        out.write_bytes(data)
        got += 1
        print(f"{got:3d} {len(data):8d}  {name}")
        time.sleep(0.2)
    print(f"done: {got} files in {dest}")


if __name__ == "__main__":
    main()
