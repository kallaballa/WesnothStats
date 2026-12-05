# WesnothStats 2.0 — Afterlife Rated (AfterBot) corpus

_Session record — 2026-12-05 14:04_

## Done

- Implemented the Afterlife Rated (AfterBot) 2v2 corpus alongside the 1v1 ladder, without touching existing ladder behaviour (250 real ladder replays still classify as ladder; 80 tests pass; ruff clean).
- New module wesnothstats/afterlife.py: classify() + decide_afterlife() with the two-signal rule (surrender exact, terminal leader-kill high) and a terminality guard.
- models.Game gains kind/game_id/map_name/rated/report_request/mods/ratings/winner_rating/loser_rating/n_kills_by_side/recruited_by_side and REASON_NOT_LADDER.
- crawl flags Afterlife and is_afterlife_rated (with a Catalogue migration + title backfill); download --afterlife; decide routes by kind; store carries the new columns (union_by_name).
- New analytics unique to the corpus: AfterBot's own rating vs the results, team (West/East) balance, recruit meta, an independent BT refit, coverage by kind/reason.
- report --afterlife section + wstats afterlife subcommand; README + plan §1.4 updated.

## Open items

| id | item | source | age (d) |
|---|---|---|---|
| AL1 |  | - | - |
| AL2 |  | - | - |
| AL3 |  | - | - |

## Decisions

| decision | rationale |
|---|---|
| Afterlife Rated is its own corpus (kind=afterlife_rated), never blended with the ladder | It is a 4-side 2v2 with bot sides; the ladder rule (exactly two played sides) would reject it, and its era/factions differ. |
| Terminality guard on leader deaths: a real action (move/attack/end_turn/init_side/recruit) after the last attack declines the kill | Measured: 122/135 candidate kills have no real action after; the 13 that do would be false positives. |
| Afterlife surrender side_number is 0-based over the human sides (0->1, 2->3) | Held on every observed game; the bot's odd slots are never named. |
| Strip the era prefix after Ladder/Ranked, adding Afterlife (faction_name is already the base name) | Afterlife factions are prefixed but track the default six; faction analytics need the base name. |
| Report identity: the decided winner is derived solely from the replay's own signals (surrender/leader-kill); the AfterBot match id is provenance, NOT ground truth | The '/m AfterBot won N' line is a transcription prompt, not the result; nothing in the replay states the winner. |

## Evidence

- **83,073 Afterlife Rated games are selectable from the existing catalogue after migration**
- **On a 600-game spread sample: 438 decided (239 surrender, 199 leader_death), 126 dropped, 32 no_end, 4 ambiguous_surrender**
- **AfterBot's own ratings predict the winner 66.4% (Elo-expected 59.5%, Brier 0.229, mean gap +94) over 438 games — the bot's numbers track outcomes**
- **Team balance East 50.2% / West 49.8% (95% CI includes 0.5) — no spawn-order effect**
- **Faction strength (after prefix strip): Northerners 55.8%, Rebels 55.6%, Knalgan 50.0%, Undead 47.7%, Drakes 46.9%, Loyalists 44.6%**
- **80 tests pass; ruff clean; 250 real ladder replays all classify as ladder**

## Next

Run `wstats download --afterlife` to build the full 83k Afterlife corpus (the sample was 600), then re-run the report for statistically tight CIs; and do the AL1/AL2 coverage work. No display/GPU used — the whole pipeline is files + CPU.
