#!/usr/bin/env python3
"""Survey a bigger sample of Afterlife Rated replays.

Extracts: ratings message, game id, map (Afterlife/AfterAlpha), mods, endings,
controllers, teams, and whether a winner is derivable from the command stream.
"""
import bz2
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.net import HttpClient  # noqa: E402

CAT = ROOT.parent / "var" / "catalogue.sqlite"
OUT = ROOT / "afterlife_rated_replays"
OUT.mkdir(exist_ok=True)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 200


def commands(root):
    out = []
    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                out.append(child)
            walk(child)
    walk(root)
    return out


def parse(p):
    return wml.parse(bz2.decompress(p.read_bytes()).decode("utf-8", "replace"))


def main():
    con = sqlite3.connect(CAT)
    rows = con.execute(
        "SELECT url, name, title, date FROM entries "
        "WHERE title LIKE 'Afterlife Rated%' ORDER BY date").fetchall()
    step = max(1, len(rows) // N)
    rows = rows[::step][:N]
    client = HttpClient(ROOT.parent / "var" / "cache")

    ratings_msg = 0
    won_msg = 0
    id_re = re.compile(r"Afterlife Rated #(\d+)!")
    won_re = re.compile(r"/m AfterBot won (\d+)")
    rating_re = re.compile(r"Ratings:\s*\n((?:\w[^\n]*: \d+\n?)+)")
    maps = Counter()
    mods = Counter()
    endings = Counter()
    ctrl_by_team = Counter()
    sides_shape = Counter()
    ids = []
    n_docs = 0
    rating_pairs = []

    for url, name, title, date in rows:
        local = OUT / f"{date}_{name}"
        try:
            if local.exists():
                root = parse(local)
            else:
                raw = client.get(url).body
                local.write_bytes(raw)
                root = wml.parse(bz2.decompress(raw).decode("utf-8", "replace"))
            n_docs += 1
        except Exception as e:  # noqa: BLE001
            print("ERR", name, type(e).__name__, e)
            continue
        mp = root.child("multiplayer")
        if mp:
            mods[mp.get("active_mods", "")] += 1
        m = id_re.search(title)
        if m:
            ids.append(int(m.group(1)))
        cmds = commands(root)
        # sides
        scen = root.child("scenario")
        teams = {}
        if scen:
            ss = scen.children_named("side")
            sides_shape[len(ss)] += 1
            for s in ss:
                teams[s.get_int("side", 0)] = s.get("team_name")
                ctrl_by_team[(s.get("controller"), s.get("team_name"))] += 1
        # speaks
        all_msgs = []
        for c in cmds:
            sp = c.child("speak")
            if sp:
                all_msgs.append((sp.get("id"), sp.get("message", "")))
        for who, msg in all_msgs:
            if who == "AfterBot" and msg.startswith("Ratings:"):
                ratings_msg += 1
                names = re.findall(r"(\w[^\n:]*): (\d+)", msg)
                rating_pairs.append((len(names), names))
                break
        for who, msg in all_msgs:
            if "/m AfterBot won" in msg:
                won_msg += 1
                break
        # map: scenario name in mp
        if mp:
            maps[mp.get("mp_scenario_name", mp.get("mp_scenario", ""))] += 1
        # ending: last meaningful command
        keep = [c for c in cmds if not all(t in ("random_seed", "countdown_update")
                                           for t, _ in c.children)]
        last = keep[-1] if keep else None
        if last is not None:
            kinds = [t for t, _ in last.children]
            endings[kinds[0] if kinds else "<empty>"] += 1
        # leaderkill?
        if any(c.child("leaderkill") for c in cmds):
            endings["HAS_leaderkill_command"] += 1

    print(f"\nsampled docs: {n_docs}")
    print("sides shape:", dict(sides_shape))
    print("ratings msg present:", ratings_msg)
    print("won-report msg present:", won_msg)
    print("rating pair sizes:", Counter(n for n, _ in rating_pairs))
    print("sample rating pairs:", rating_pairs[:8])
    print("game id range:", (min(ids), max(ids), len(ids)) if ids else None)
    print("\nmaps:", dict(maps))
    print("\nmods:")
    for k, v in mods.most_common():
        print(f"  {v:5d}  {k!r}")
    print("\nendings (last meaningful cmd):")
    for k, v in endings.most_common(20):
        print(f"  {v:5d}  {k}")
    print("\ncontroller x team:")
    for k, v in ctrl_by_team.most_common(20):
        print(f"  {v:5d}  {k}")


if __name__ == "__main__":
    main()
