#!/usr/bin/env python3
"""Validate every decided ladder leader_death against the from_side invariant:
a defender-victim must be the non-attacking side, an attacker-victim the
attacking side.  Reads the store's loser_side and the replay's terminal attack."""
import os
import sys
from collections import Counter
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import collect_commands, load_text, terminal_command  # noqa: E402
from wesnothstats.store import Store  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"


def check(job):
    f, loser, end_json = job
    import json
    end = json.loads(end_json)
    try:
        root = wml.parse(load_text(REPLAYS / f))
    except Exception:  # noqa: BLE001
        return (f, "parse_error", None, None)
    term = terminal_command(collect_commands(root))
    fs = term.get("from_side", "") if term else ""
    role = end.get("victim_role")
    if not fs.isdigit() or role not in ("defender", "attacker"):
        return (f, "skip", role, fs)
    ok = (str(loser) != fs) if role == "defender" else (str(loser) == fs)
    return (f, "ok" if ok else "VIOLATION", role, fs)


def main():
    con = Store(ROOT.parent / "var" / "store").connect()
    rows = con.execute(
        "SELECT file, loser_side, \"end\" FROM games WHERE kind='ladder' "
        "AND decision_source='leader_death'").fetchall()
    con.close()
    print("decided ladder leader_death:", len(rows))
    with Pool(min(os.cpu_count(), 16)) as pool:
        res = pool.map(check, rows, chunksize=50)
    c = Counter(r[1] for r in res)
    print("verdicts:", dict(c))
    for f, verdict, role, fs in res:
        if verdict == "VIOLATION":
            print("  VIOLATION", f, role, "from_side", fs)


if __name__ == "__main__":
    main()
