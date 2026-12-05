#!/usr/bin/env python3
"""Verify the AfterBot protocol: does title '#N' == '/m AfterBot won N'?
Also detect the map (Afterlife vs AfterAlpha) from map_data dimensions.
"""
import bz2
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import collect_commands  # noqa: E402

OUT = ROOT / "afterlife_rated_replays"
ID_RE = re.compile(r"Afterlife Rated #(\d+)!")
WON_RE = re.compile(r"/m AfterBot won (\d+)")


def main():
    files = sorted(OUT.glob("*.bz2"))
    agree = dis = miss = 0
    maps = Counter()
    rating_ok = 0
    for p in files:
        root = wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))
        mp = root.child("multiplayer")
        title = (mp.get("scenario") if mp else "") or ""
        tid = ID_RE.search(title)
        cmds = collect_commands(root)
        wid = None
        for c in cmds:
            sp = c.child("speak")
            if sp and sp.get("id") == "AfterBot" and "/m AfterBot won" in (sp.get("message") or ""):
                m = WON_RE.search(sp.get("message"))
                if m:
                    wid = int(m.group(1))
        if tid and wid is not None:
            if int(tid.group(1)) == wid:
                agree += 1
            else:
                dis += 1
        else:
            miss += 1
        # map dimensions
        scen = root.child("scenario")
        md = scen.get("map_data") if scen else None
        if md:
            rows = [r for r in md.split("\n") if r.strip()]
            maps[(len(rows), len(rows[0]) if rows else 0)] += 1
    print(f"files: {len(files)}")
    print(f"title-id == report-id: agree={agree} disagree={dis} missing={miss}")
    print("map (rows, cols) distribution:", dict(maps.most_common(10)))


if __name__ == "__main__":
    main()
