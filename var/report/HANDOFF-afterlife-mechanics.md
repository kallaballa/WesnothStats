# Afterlife mechanics corrected from the add-on source: two humans + AI copy-waves (not a 2v2 with bot sides)

_Session record — 2026-12-05 17:19_

## Done

- Read the vendored add-on source and established the true mechanic: 1v1 between two humans (side 1 West, side 3 East); sides 2/4 are AI copy-waves of the OPPONENT's army, not team-mates and not the host.
- Confirmed the pairing from main_laterlife.lua: [2].half_owner=1 and [4].half_owner=2, plus copy_units(human_side2, ai_side1) / copy_units(human_side1, ai_side2); waves every 2 turns (3 after turn 13); copy strength 32% + 2%*turn; the scenario emits a [leaderkill] event on a side-1/3 leader death.
- Verified empirically on 83 022 games that the AI sides' stored faction matches neither the human they mirror nor the opposing human (0 matches).
- Removed analytics.afterlife_bot_faction_strength (a mislabelled team result) and replaced it with analytics.afterlife_copy_source, a table stating the Lua pairing; updated the report section accordingly.
- Corrected the wrong mechanic in the module docstrings, models/crawl/download/decide/report comments, the report intro, the report faction section prose, and plan §1.4 + the analytics list.
- Diagnosed the web-search tool: ddg-html/ddg-lite return HTTP 202 (bot challenge), Bing returns off-topic pages, and _relevance then mislabels them; Mojeek gives a captcha and Wikipedia API 429s this host. DDG Instant Answer API (api.duckduckgo.com) DOES work and is a viable fallback. Not yet changed - reported for a decision.
- Regenerated both reports; 99 tests pass; ruff clean; doc.audit (links+claims+inventory) clean.

## Open items

| id | item | source | age (d) |
|---|---|---|---|
| SEARCH |  | user question | - |
| AL-LEADERKILL |  | addon source | - |
| AL-REDECIDE |  | this session | - |

## Decisions

| decision | rationale |
|---|---|
| Ground truth is the vendored add-on source in dev/addons/, not web search | dev/addons/Afterlife_random/{_main.cfg,wml/,lua/main_laterlife.lua} is the upstream WML+Lua that defines the scenario. It is authoritative and offline, and it contradicted the code's '2v2 with bot sides' assumption. |
| The AI sides have no faction of their own; drop the per-AI-faction metric | The Lua kills the AI sides' leaders and recruits nothing; their stored faction is a random default-era assignment. Measured against 83 022 games it matches neither the human it mirrors nor the opponent, so any per-AI-faction table is noise. The wrong metric was promoted then removed, not shipped. |
| Report the copy-source pairing as a table instead | The scenario fixes side 2 -> copies side 3 vs side 1 and side 4 -> copies side 1 vs side 3. Stating it as data is honest about where it comes from (the add-on Lua) rather than asserting the mechanic in prose. |

## Evidence

- ****
- ****
- ****
- ****
- ****

## Next

Decide whether to fix search.web: add api.duckduckgo.com as a fallback engine and drop/normalise Bing's mislabelled results (the current _relevance can rank an off-topic page as relevant). Also worth checking whether the by-design [leaderkill] event lets the Afterlife leader-death reconstructions be validated against an in-replay signal rather than inferred (plan T10 is closely related).
