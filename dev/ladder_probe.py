#!/usr/bin/env python3
"""Download OLD ladder replays (known completed = leader-death era) and census
them for any end-of-scenario record the user hypothesised."""
import csv
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from wesnothstats import wml  # noqa: E402
from wesnothstats.decide import load_text, decompress_bytes  # noqa: E402

UA = "WesnothStats/2.0 (authorized crawler)"
OUT = ROOT / "dev" / "ladder_replays"
OUT.mkdir(parents=True, exist_ok=True)

# pick rows spread across years
rows = list(csv.reader(open(ROOT / "data" / "ladder.csv"), delimiter=";"))
picks = []
want = {"2008", "2010", "2012", "2013", "2016"}
seen = Counter()
for r in rows:
    if len(r) < 24:
        continue
    fn = r[23].strip()
    if not fn:
        continue
    y = r[2][0:4]
    if y in want and seen[y] < 3 and fn.lower().endswith((".gz", ".bz2")):
        picks.append((y, r[2].strip('"'), fn.strip('"')))
        seen[y] += 1

for y, when, fn in picks:
    dest = OUT / fn
    if dest.exists():
        continue
    q = urllib.parse.quote(when.replace(" ", "+"), safe="+")
    url = f"https://wesnoth.gamingladder.info/download-replay.php?reported_on={q}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read()
        dest.write_bytes(raw)
        print(f"{y} {fn:26s} {len(raw):8d}B  {when}")
    except Exception as e:  # noqa: BLE001
        print(f"{y} {fn:26s} FAIL {e}")

print("\n=== CENSUS of downloaded ladder replays ===")
for p in sorted(OUT.glob("*.gz")) + sorted(OUT.glob("*.bz2")):
    try:
        text = load_text(p)
    except Exception as e:
        print(f"{p.name}: load fail {e}")
        continue
    # top-level markers
    comp = [ln for ln in text.splitlines() if ln.startswith("completion=")]
    has_endlevel = "[endlevel]" in text
    has_gameover = "game_over" in text
    has_surr = "[surrender]" in text
    has_replay = "[replay]" in text
    ver = [ln for ln in text.splitlines() if ln.startswith("version=")][:1]
    label = [ln for ln in text.splitlines() if ln.startswith("label=")][:1]
    parent = [ln for ln in text.splitlines() if ln.startswith("parent=")][:1]
    root = wml.parse(text)
    print(f"\n{p.name}")
    print(f"  version={ver} label={label}")
    print(f"  completion={comp} parent={parent}")
    print(f"  endlevel={has_endlevel} game_over={has_gameover} surrender={has_surr} replay={has_replay}")
    print(f"  top tags={[t for t,_ in root.children]}")
