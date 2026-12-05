#!/usr/bin/env python3
"""Download the surveyed ladder replays and census for end-of-scenario records."""
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "ladder_replays18"
OUT.mkdir(exist_ok=True)
UA = "WesnothStats/2.0 (authorized crawler)"
BASE = "https://replays.wesnoth.org"

rows = []
for line in (ROOT / "ladder_survey.txt").read_text().splitlines():
    if not line.strip():
        continue
    day, name, era, title, players = (line.split("\t") + ["", "", "", "", ""])[:5]
    rows.append({"day": day, "name": name, "era": era, "title": title, "players": players})

# dedupe by name
seen = set()
uniq = []
for r in rows:
    if r["name"] in seen:
        continue
    seen.add(r["name"])
    uniq.append(r)
rows = uniq
print(f"unique ladder replays: {len(rows)}")


def dl(r):
    dest = OUT / r["name"]
    if dest.exists() and dest.stat().st_size > 0:
        return r
    url = f"{BASE}/{r['day']}/{urllib.parse.quote(r['name'])}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=45) as resp:
            dest.write_bytes(resp.read())
    except Exception as e:  # noqa: BLE001
        r["error"] = str(e)
    return r


with ThreadPoolExecutor(max_workers=8) as ex:
    list(ex.map(dl, rows))

print("downloaded to", OUT)


# ---- census ----
import sys
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text  # noqa: E402

comp = Counter()
tags = Counter()
endlevel = 0
n = 0
comp_examples = {}
for p in sorted(OUT.glob("*.bz2")):
    try:
        text = load_text(p)
    except Exception:
        continue
    n += 1
    cvals = [l.split("=", 1)[1].strip().strip('"') for l in text.splitlines() if l.startswith("completion=")]
    cv = cvals[0] if cvals else "<none>"
    comp[cv] += 1
    if cv not in comp_examples:
        comp_examples[cv] = p.name
    root = wml.parse(text)
    for t, _ in root.children:
        tags[t] += 1
    if "[endlevel]" in text:
        endlevel += 1

print(f"\nfiles parsed: {n}")
print("completion= distribution:", dict(comp))
print("with [endlevel]:", endlevel)
print("top tags:", dict(tags))
print("\nexamples:", comp_examples)
