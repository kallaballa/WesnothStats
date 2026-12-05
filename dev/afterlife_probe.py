#!/usr/bin/env python3
"""Probe: download a sample of 'Afterlife Rated' replays and dump their structure.

Answers: what makes an Afterlife game special vs a ladder game, and what extra
analytics are unique to the *Rated* (AfterBot) series?
"""
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.net import HttpClient  # noqa: E402
from wesnothstats.parse import decompress_bytes  # noqa: E402

CAT = ROOT.parent / "var" / "catalogue.sqlite"
OUT = ROOT / "afterlife_rated_replays"
OUT.mkdir(exist_ok=True)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 40


def sample_urls(n):
    con = sqlite3.connect(CAT)
    # spread across time: take every k-th rated game
    rows = con.execute(
        "SELECT url, name, title, date, players FROM entries "
        "WHERE title LIKE 'Afterlife Rated%' ORDER BY date").fetchall()
    step = max(1, len(rows) // n)
    return rows[::step][:n]


def commands(root):
    out = []
    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                out.append(child)
            walk(child)
    walk(root)
    return out


def analyse(root, rec):
    top = [t for t, _ in root.children]
    scen = root.child("scenario")
    sides = []
    if scen:
        for s in scen.children_named("side"):
            sides.append({k: s.get(k) for k in
                          ("side", "current_player", "controller", "faction",
                           "type", "team_name", "is_host", "defeat_condition",
                           "faction_name")})
    mp = root.child("multiplayer")
    cmds = commands(root)
    kinds = Counter(t for c in cmds for t, _ in c.children)
    msgs = [c.child("speak").get("message", "") for c in cmds
            if c.child("speak") and c.child("speak").get("id") == "server"]
    # top-level attrs
    attrs = dict(root.attrs)
    return {
        "file": rec[1], "title": rec[2], "date": rec[3], "players": rec[4],
        "top": top, "n_sides": len(sides), "sides": sides,
        "mp": dict(mp.attrs) if mp else {},
        "commands": dict(kinds), "msgs": msgs,
        "root_attrs": {k: attrs[k] for k in attrs if k in
                       ("version", "scenario", "label", "mp_game_title",
                        "era_id", "active_mods", "campaign", "random_seed")},
    }


def main():
    client = HttpClient(ROOT.parent / "var" / "cache")
    rows = sample_urls(N)
    print(f"sampling {len(rows)} rated games")
    docs = []
    for url, name, title, date, players in rows:
        local = OUT / f"{date}_{name}"
        try:
            if local.exists():
                raw = local.read_bytes()
            else:
                raw = client.get(url).body
                local.write_bytes(raw)
            text = decompress_bytes(raw, str(local)).decode("utf-8", "replace")
            root = wml.parse(text)
            docs.append(analyse(root, (url, name, title, date, players)))
        except Exception as e:  # noqa: BLE001
            print("ERR", name, type(e).__name__, e)

    print(f"\nparsed {len(docs)} docs")
    print("\n=== top-level tag sets ===")
    for k, v in Counter(tuple(d["top"]) for d in docs).most_common():
        print(f"  {v:4d}  {k}")
    print("\n=== n_sides ===", dict(Counter(d["n_sides"] for d in docs)))
    print("\n=== root attrs seen ===")
    keys = Counter()
    for d in docs:
        keys.update(d["root_attrs"].keys())
    print(" ", dict(keys))
    print("\n=== sample side block (first doc) ===")
    for s in docs[0]["sides"]:
        print("  ", s)
    print("\n=== multiplayer attrs (first doc) ===", docs[0]["mp"])
    print("\n=== command kinds across corpus ===")
    agg = Counter()
    for d in docs:
        agg.update(d["commands"])
    for k, v in agg.most_common(30):
        print(f"  {v:6d}  {k}")
    print("\n=== server messages (all distinct) ===")
    msgs = Counter()
    for d in docs:
        msgs.update(d["msgs"])
    for k, v in msgs.most_common(40):
        print(f"  {v:4d}  {k!r}")
    print("\n=== which sides look like AfterBot ===")
    bots = Counter()
    for d in docs:
        for s in d["sides"]:
            p = (s.get("current_player") or "")
            if "bot" in p.lower() or "after" in p.lower():
                bots[p] += 1
    print(" ", dict(bots))
    print("\n=== controllers ===")
    ctrl = Counter()
    for d in docs:
        for s in d["sides"]:
            ctrl[(s.get("controller"), s.get("current_player"))] += 1
    for k, v in ctrl.most_common(30):
        print(f"  {v:4d}  {k}")
    print("\n=== faction/type sample ===")
    ft = Counter()
    for d in docs:
        for s in d["sides"]:
            ft[(s.get("faction"), s.get("faction_name"), s.get("type"))] += 1
    for k, v in ft.most_common(30):
        print(f"  {v:4d}  {k}")


if __name__ == "__main__":
    main()
