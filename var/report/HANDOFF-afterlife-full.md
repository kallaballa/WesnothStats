# Afterlife Rated — full corpus downloaded and decided (60 454 games), classifier bug fixed

_Session record — 2026-12-05 16:56_

## Done

- Downloaded the full Afterlife Rated corpus: 83 069 / 83 069 games, 0 failed, 2.4 GB, ~42 min at 16 workers.
- Decided the whole manifest: 93 599 unique games (10 530 ladder + 83 069 afterlife) in ~8 min, 193 games/s over 32 cores.
- Found and fixed a corpus-misclassification bug: 29 of 10 577 'ladder' games were Ageless/Default/dunefolk era. Proved the archive serves mismatched metadata for one file (index says Afterlife Rated #54056!, body is Ageless Era; sha256 identical on fresh fetch).
- classify() now has a positive ladder test matching crawl._is_ladder; decide() short-circuits kind=other to reason=not_ladder. Ladder corpus 10 548 rows, 100% legit era, 3 495 decided.
- Regenerated both reports from the full corpus: afterlife.html 60 454 decided games, index.html 3 495 decided.
- Corrected the plan's sample-era claims: team balance East 51.9% (CI 51.5-52.3, excludes 0.5) and calibration over-confidence (95% confident -> 69% right) replace the 'no spawn-order effect' and sample-sized statements.
- 99 tests pass (2 new: out-of-scope era diverts to other, ladder era still classifies as ladder); ruff clean.

## Open items

| id | item | source | age (d) |
|---|---|---|---|
| AL-DROPPED |  | coverage | - |
| AL-RECON |  | plan T10 | - |
| AL-SEAT |  | analytics | - |

## Decisions

| decision | rationale |
|---|---|
| Ladder is decided positively by era (ladder*/ranked*, not balanced); anything else is kind=other | The old catch-all 'not Afterlife -> ladder' admitted 29 non-ladder-era replays into the ladder corpus. The archive's day index sometimes pairs Afterlife-rated metadata with a body that is an Ageless Era game (verified by fresh fetch, identical sha256), so trusting 'not Afterlife' was not enough. |
| An empty/absent era stays ladder | An empty era is not evidence of anything (fragment or unknown document); only a present, recognised out-of-scope era diverts to `other`. Without this, synthetic fragments and the test fixtures lost their ladder routing. |
| Regenerate both reports from the full corpus and let the sample-era conclusions be falsified | The 438-game sample produced 'team balance ~50/50, no spawn-order effect' and an understated calibration story; at n=60 454 East is 51.9% (CI excludes 0.5) and the bot is badly over-confident at the top. The docs are corrected rather than left with the sample's numbers. |

## Evidence

- ****
- ****
- ****
- ****
- ****

## Next

The corpus is complete; the remaining substantive lever is engine-simulation validation of the leader_death reconstructions (plan T10), since 26 726 of 60 454 results are reconstructed rather than exact surrender. Also worth a look now that n is large: the 382 ambiguous_surrender and 17 515 dropped games are the coverage frontier.
