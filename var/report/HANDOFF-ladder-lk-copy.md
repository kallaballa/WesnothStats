# AL-LK-COPY resolved: the ladder leader-type field was stale (crossed); leader_death 317 -> 1117

_Session record — 2026-12-05 19:32_

## Done

- Read upstream Wesnoth (cloned to external/wesnoth, untracked) and confirmed the save format: a start-of-scenario save keeps live side state in [carryover_sides_start]; [scenario]/[side].type is a stale lobby placeholder (src/saved_game.cpp, src/savegame.cpp).
- Measured the defect over the 10548-game ladder corpus: when a [carryover_sides_start] block is present the declared type matches the side's own recruit-list race only ~21% of sides (vs ~99% without it); 161 games have both sides' declared types crossed.
- Diagnosed the consequence: on the 317 old ladder leader_death verdicts, 42 contradicted the terminal attack's own from_side (a side 'killed' its own leader); 277 more candidate kills matched no side and were lost as no_end.
- Implemented parse.carryover_leaders (resolve each side's real starting leader unit by current_player, add=no) and used it in extract_sides.
- Added a from_side cross-check to decide._decide_leader_death: a defender-victim must be the non-attacking side, an attacker-victim the attacking side; a conflict declines (no_end) instead of recording a wrong loser.
- Re-decided the full 93599-game corpus: ladder leader_death 317 -> 1117, no_end 299 -> 287, dropped 1926 -> 1082 (the matched kills are now terminal-decisive).
- Validated: all 1117 decided ladder leader_death games satisfy the from_side invariant (dev/ladder_lk_invariant.py); role split 1045 defender / 72 attacker.
- Re-decided the 42 previously-wrong games: 38 fixed to the correct victim, 2 honestly declined, 2 were genuine attacker-role kills.
- Added tests (test_leader_type_comes_from_carryover_not_scenario_type, test_victim_role_conflict_with_from_side_declines, test_consistent_defender_victim_still_decides); 105 tests pass, ruff clean.
- Regenerated both reports from the full corpus.

## Open items

| id | item | source | age (d) |
|---|---|---|---|
| SEARCH-BING |  | - | - |
| T10 |  | - | - |

## Decisions

| decision | rationale |
|---|---|
| The side's leader type comes from [carryover_sides_start], not [scenario]/[side].type | Upstream save-format semantics: a start-of-scenario save's live state is the carryover block; the scenario type is a stale placeholder kept only to reload the scenario. Measured: 21% vs 99% agreement with the side's own recruits. |
| The leader-death rule declines when the inferred victim contradicts the terminal attack's from_side | The attacker unambiguously belongs to the side that issued the command; a defender-death on the attacking side is impossible. Declining is better than a confidently wrong loser, and the game keeps a machine-readable reason. |
| Ladder keeps trusting the shape inference (fixed by the carryover leader + from_side check), rather than porting Afterlife's [leaderkill] event path | The ladder scenarios do not emit a [leaderkill] event (no analogous read signal found); the fix is the correct data source plus a consistency guard, which validated 1117/1117. |

## Evidence

- **ladder leader_death 317 -> 1117, all from_side-consistent; no_end 299 -> 287, dropped 1926 -> 1082**
- **declared [scenario].side.type matches the side's recruits ~21% with a carryover block vs ~99% without**
- **42 old verdicts contradicted from_side; 38 fixed, 2 declined, 2 genuine attacker-role**
- **105 tests pass, ruff clean**

## Next

Push master (now further ahead of origin). The ladder and Afterlife corpora both rest on read/fixed data sources; the remaining substantive lever is T10 (engine-simulation validation) or a live ladder result source. If more leader-death coverage is wanted, the ~250 could-be-kill games the strict decline still drops are the place to look — but only with a corroborating signal, not more shape guessing.
