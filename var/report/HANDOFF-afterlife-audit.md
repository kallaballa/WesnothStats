# Afterlife Rated — audit + split into its own report, with new corpus-specific analytics

_Session record — 2026-12-05 15:16_

## Done

- Audited the Afterlife analytics/report source end-to-end against the real stores (var/store ladder 10530; dev/afterlife_run 600; dev/afterlife_store 239).
- Root cause of the user's two anomalies: (1) Afterlife was a *section inside* the ladder report, so its charts sat under the ladder charts and read as copies; (2) its player-ratings chart literally reused the ladder ratings_png unchanged.
- Split the reports: build_report is ladder-only (index.html, byte-identical to the pre-change baseline, proven with a git worktree diff); new build_afterlife_report writes afterlife.html with its own palette and chart shapes.
- Fixed 5 real bugs: afterlife_coverage was NOT kind-scoped (returned ladder rows); Afterlife ratings had no games gate (min_games=1 no-op, 45% of rows were 1-game players); BT refit keyed on case-sensitive handles (5 winner + 2 loser collisions); has_afterlife counted undecided games; recruits pooled rated+unrated.
- Added 7 corpus-specific analytics: seat (side-number) balance; AfterBot AI-team faction strength; calibration/reliability curve; refit-vs-bot Spearman; tempo by stratum; ending mix over time; per-faction recruit staples; plus an explicit unknown-faction count that explains an empty table.
- CLI: report (ladder), report --afterlife (afterlife.html), report --both; --afterlife on 'all' builds only the Afterlife report.
- 92 -> 96 tests pass; ruff clean; verified the full 1.18 ladder corpus still classifies as ladder and has_afterlife(main store) is False.

## Open items

| id | item | source | age (d) |
|---|---|---|---|
| AL-SEAT |  | audit A/seat | - |
| AL-CASE |  | audit A5 | - |
| AL-MIGRATE |  | audit A9 | - |
| AL-FULL |  | HANDOFF-afterlife | - |

## Decisions

| decision | rationale |
|---|---|
| Two corpora -> two files (index.html ladder, afterlife.html Afterlife), never one page | The user asked for two separate reports. The ladder and the 4-side 2v2 are different games decided by different rules; a section under the ladder charts made them read as one dataset and made the Afterlife charts look like copies of the ladder ones. |
| Afterlife gets its own chart palette and shapes (lollipop ratings, calibration curve, panel balance) | Visual style is provenance: a reader must not be able to mistake an Afterlife figure for a ladder figure. The Afterlife ratings chart is a different visual grammar (ranked lollipop), not the ladder strip re-tinted. |
| Ratings gate >= 3 games; handles case-folded for the Afterlife refit | 45% of competitors in the sample had exactly one game, and 7 case-variant collisions split one person into two competitors; both detach the leaderboard from the data. |
| afterlife_coverage scoped to the Afterlife kinds; has_afterlife counts decided only | A table captioned 'the Afterlife funnel' that also lists the ladder is misleading; a report section is only worth rendering when there are decided results to show. |
| Bot faction metric scores the bot's TEAM, not the bot side | A bot side is never winner_side by construction (the decision rule makes the winning human the winner), so scoring the bot side gave a constant 0 (first version was wrong; caught by the audit and fixed before landing). |

## Evidence

- ****
- ****
- ****
- ****
- ****
- ****

## Next

Download+decide the full Afterlife corpus to tighten CIs, then decide whether seat balance is ever a distinct signal from team balance. Optionally extend case-folding to the ladder player table (a behaviour change for the published ladder report, so deliberate). No display/GPU used — files + CPU only.
