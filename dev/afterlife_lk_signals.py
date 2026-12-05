#!/usr/bin/env python3
"""One pass over the rated corpus recording every candidate end-signal, so the
decision rules can be compared offline.

For each rated replay emit a compact record:
  file, current decision_source/reason/loser (from the store),
  the [leaderkill] inputs (side + position relative to last attack / last real action),
  the surrender side, whether a 'left the game' message is present.
"""
import json
import os
import sys
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import decompress_bytes  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"
OUT = ROOT / "lk_signals.jsonl"
REAL = {"move", "attack", "end_turn", "init_side", "recruit"}


def analyze(job):
    file, source, reason, loser = job
    try:
        text = decompress_bytes((REPLAYS / file).read_bytes(), file).decode("utf-8", "replace")
        root = wml.parse(text)
    except Exception as e:  # noqa: BLE001
        return {"file": file, "err": str(e)[:80]}

    cmds = []

    def walk(node):
        for tag, child in node.children:
            if tag == "command":
                cmds.append(child)
            walk(child)
    walk(root)

    # indices of notable commands
    last_attack = last_real = -1
    kills = []
    surrender = None
    left = False
    for i, c in enumerate(cmds):
        tags = [t for t, _ in c.children]
        if "attack" in tags:
            last_attack = i
        if any(t in REAL for t in tags):
            last_real = i
        if "surrender" in tags:
            surrender = c.child("surrender").get("side_number")
        for tag, ch in c.children:
            if tag == "speak" and "has left the game" in (ch.get("message", "") or ""):
                left = True
            if tag == "input":
                for t2, ch2 in ch.children:
                    if t2 == "leaderkill":
                        k = ch2.get("leader_side", "") or ""
                        if k:
                            kills.append(k.strip())
    return {
        "file": file, "source": source or "", "reason": reason or "",
        "loser": loser, "kills": kills, "n_cmds": len(cmds),
        "last_attack": last_attack, "last_real": last_real,
        "surrender": surrender, "left": left,
    }


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT file, decision_source, decision_reason, loser_side FROM games "
        "WHERE kind='afterlife_rated'").fetchall()
    con.close()
    with Pool(os.cpu_count()) as pool:
        res = pool.map(analyze, rows, chunksize=200)
    with OUT.open("w") as fh:
        for r in res:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {len(res)} records to {OUT}")


if __name__ == "__main__":
    main()
