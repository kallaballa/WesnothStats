#!/usr/bin/env python3
"""Re-decide the previously-wrong ladder leader-death games with the fixed
parse/decide and report the new verdict (should be decided with the correct
victim, i.e. the non-attacking side)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from wesnothstats.decide import decide_text  # noqa: E402
from wesnothstats.parse import load_text  # noqa: E402

REPLAYS = ROOT.parent / "var" / "replays"


def main():
    recs = [json.loads(l) for l in (ROOT / "ladder_lk_verdict.jsonl").open()]
    recs = [r for r in recs if r.get("decl_ok") is False]
    print("re-checking", len(recs), "previously wrong games")
    fixed = still = other = 0
    for r in recs:
        txt = load_text(REPLAYS / r["file"])
        g = decide_text(txt, file=r["file"])
        ok = (g.decided and str(g.loser_side) != r["from_side"])
        tag = "FIXED" if ok else ("OTHER" if g.decided else "DECLINED")
        if ok:
            fixed += 1
        elif g.decided:
            other += 1
        else:
            still += 1
        print("  %-6s %-56s loser=%s reason=%s" % (
            tag, r["file"][:56], g.loser_side, g.decision_reason))
    print("\nfixed=%d declined=%d other=%d" % (fixed, still, other))


if __name__ == "__main__":
    main()
