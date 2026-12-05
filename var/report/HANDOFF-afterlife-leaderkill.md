# Afterlife leader-death decided from the scenario's own [leaderkill] event; coverage +17.6%; search.web repaired

_Session record — 2026-12-05 18:37_

## Done

- Read the vendored add-on and confirmed the scenario emits its own leader-death signal: the `last breath` event in dev/addons/Afterlife_random/_main.cfg fires `[command] > [input] > [leaderkill] leader_side=<dead side>` on a side-1/3 leader death. It is nested under [input], which is why the earlier probe (direct children only) found none.
- Quantified over all 83 022 rated replays: the event is present in 50 107 games (one per game, never two) and names the dead human side directly.
- Diagnosed the reconstruction's error: the AI copy-sides share the opponent's unit types, so `_decide_leader_death`'s first-strike branch (victim_role=attacker) misattributes the victim. Measured against the event: the defender branch agrees 99.9% (24 040/24 063); the attacker branch is wrong 62% (1 242/2 001).
- Implemented the event path in wesnothstats/afterlife.py (_decide_event_kill/_event_kill) as the primary leader-death signal, with the human-vs-human gate and a 'human left before the blow' gate the reconstruction lacked.
- Stopped the first-strike branch from guessing when no event is present: it declines (declined=attacker_first_strike_unconfirmed) instead of picking the attacker.
- Re-decided the whole corpus (93 599 games) and regenerated both reports. Decided Afterlife games rose 60 454 -> 71 106 (+10 652, +17.6%); undecided fell 22 568 -> 11 916.
- Updated tests/test_afterlife.py (the old first-strike test asserted the disproven behaviour; replaced it and added the event/gate cases). 102 tests pass; ruff clean.
- Fixed search.web (v4): added a ddg-api engine (api.duckduckgo.com Instant Answer) that works on this host, and labelled HTTP 202/403/429 as status=challenge so a bot-blocked engine is no longer reported as empty. Verified the previously-broken queries now answer or report honestly.
- Corrected the plan section that falsely claimed 'no runtime [leaderkill] command', and refreshed its Afterlife numbers.
- Confirmed the AL-LK-GATE decision: the 2 323 'human left before the blow' games stay discarded — no code change.

## Open items

| id | item | source | age (d) |
|---|---|---|---|
| AL-LK-COPY | The ladder (1v1) leader-death reconstruction in wesnothstats/decide.py resolves the victim by matching the terminal [attack]'s attacker_type/defender_type against the side leader types. A non-leader unit that shares a leader's type — a promoted unit, or a second recruitable leader — would produce the same kind of false match the Afterlife copy-sides did (where the attacker branch was wrong 62% of the time). Not investigated here; a defect check on the ladder reconstruction (and whether 1v1 replays carry any analogous explicit signal) is worthwhile. | this session | - |
| SEARCH-BING | Bing still serves off-topic results for long-tail queries on this host (a forced market does not fix it). A proper fix needs a real search-API key or another working engine; the tool now at least labels this honestly ('no result matches the query well'). | this session | - |
| T10 | Engine-simulation validation of reconstructions: now largely moot for Afterlife (85.6% decided from a read signal), but still the only lever for the 11 916 undecided Afterlife games and for the ladder reconstructions. | plan §10 | - |

## Decisions

| decision | rationale |
|---|---|
| The scenario's own [leaderkill] event is the authoritative leader-death signal; the shape-based attack reconstruction is only a fallback | The event records the dead side directly (deterministic, one per game). The reconstruction must infer from attacker_type/defender_type, and the copy-sides share the opponent's unit types, so the inference is wrong whenever the real victim is a copy of the survivor's leader type. |
| The first-strike branch (human leader as attacker) declines without the event instead of guessing | Measured against the event it is wrong 62% of the time (the defender branch is right 99.9%). Guessing a coin-flip is worse than an honest no_end, and the game still keeps a machine-readable reason. |
| The event path applies the departure gate (human left before the blow -> non_human_loss) | The opponent frequently takes over after a leaver and finishes; the decisive sequence after that is not the same human-vs-human game. This also repairs an inconsistency: the ladder rule applies this gate, the Afterlife rule never did. |
| The 2 323 games where a human left before the killing blow stay discarded (non_human_loss) — they are NOT counted as the leaver's loss | User decision (explicit): an abandoned/AI-finished game is not a human-vs-human result, so it must not enter the human win-rate or rating tables. No code change — this is already the shipped behaviour of the event path's departure gate. |
| search.web adds ddg-api and reports anti-bot 202/403/429 as status=challenge | ddg-html/ddg-lite answer headless clients with 202 on this host and Bing serves off-topic pages for long-tail queries; the Instant Answer API is the one endpoint that works and returns a clean entity abstract. Labelling the challenge distinguishes 'blocked' from 'no matches' so a block is never misread as a real zero. |

## Evidence

- **Afterlife coverage 71 106/83 022 decided (85.6%)**
  - reproduce: `wstats afterlife`
- **Event in 50 107 games -> 36 992 leader_death, 10 769 surrender, 2 323 non_human_loss, 23 ambiguous**
  - reproduce: `dev/venv/bin/python dev/afterlife_lk_breakdown.py`
- **Defender branch agrees with event 24 040/24 063; attacker branch wrong 1 242/2 001**
  - reproduce: `dev/venv/bin/python dev/afterlife_lk_role.py`
- **102 tests pass, ruff clean, doc.audit clean for first-party docs**
  - reproduce: `dev/venv/bin/python -m pytest tests/ -q ; dev/venv/bin/python -m ruff check wesnothstats tests`
- **search.web ddg-api returns the correct entity abstract; DDG challenge labelled status=challenge, not empty**
  - reproduce: `aos_call search.web query='Battle for Wesnoth'`

## Next

The Afterlife leader-death result now rests on a signal read from the replay (the scenario's own [leaderkill]) rather than inferred, so the deferred engine-simulation validation (T10) is much less load-bearing for that corpus. AL-LK-GATE is settled (those 2 323 games stay discarded). The remaining substantive follow-up is AL-LK-COPY — check the ladder (1v1) reconstruction for the same leader-type / unit-type collision the copy-sides exposed. Also: push the commits (master is ahead of origin).
