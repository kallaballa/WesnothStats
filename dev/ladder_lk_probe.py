#!/usr/bin/env python3
"""Deep probe of the 42 ladder games where the reconstruction contradicts the
terminal command's own from_side.  For each: sides, terminal attack, every
'left the game' / 'takes control of side N' message, and any text that names a
winner/loser.  This is the AL-LK-COPY evidence."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats import wml  # noqa: E402
from wesnothstats.parse import collect_commands, load_text, terminal_command  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"
SPEAK_RE = re.compile(
    r"(left the game|takes control of side|lost|wins|won the|victory|"
    r"defeat|has been defeated|no leader|surrenders)", re.I)


def inconsistent(r):
    if r.get("shape") not in ("defender_unique", "attacker_unique"):
        return False
    fs, v = str(r.get("from_side")), str(r.get("victim"))
    if r["shape"] == "defender_unique":
        return fs == v
    return fs != v


def main():
    recs = [json.loads(l) for l in (ROOT / "ladder_lk_scan.jsonl").open()]
    bad = [r for r in recs if inconsistent(r)]
    for r in bad:
        p = REPLAYS / r["file"]
        root = wml.parse(load_text(p))
        scen = root.child("scenario")
        print("=" * 74)
        print(r["file"])
        if scen:
            for s in scen.children_named("side"):
                n = s.get_int("side", 0)
                if n:
                    print("   side %s type=%r ctrl=%r player=%r defeat=%r" % (
                        n, s.get("type"), s.get("controller"),
                        s.get("current_player"), s.get("defeat_condition")))
        cmds = collect_commands(root)
        term = terminal_command(cmds)
        a = term.child("attack") if term else None
        print("   term from_side=%r att=%r def=%r  victim(shape)=%s" % (
            term.get("from_side") if term else None,
            a.get("attacker_type") if a else None,
            a.get("defender_type") if a else None, r.get("victim")))
        # every server speak that names a side/player event
        for cmd in cmds:
            for tag, ch in cmd.children:
                if tag == "speak":
                    m = ch.get("message", "") or ""
                    if SPEAK_RE.search(m):
                        who = ch.get("id", "")
                        print("     speak[%s] %r" % (who, m[:110]))


if __name__ == "__main__":
    main()
