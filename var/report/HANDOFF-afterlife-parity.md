# Afterlife report: parity with the ladder report's headline analytics

_Session record — 2026-12-05 21:02_

## Done

- Diagnosed the "trash" report: both reports rendered and were fully populated (0 placeholders), so the fault was parity, not emptiness. The afterlife report carried 9 charts against the ladder report's 7+; the gap was the ladder report's headline analytics rendered for a 1v1 corpus.
- Added the four missing ladder-grade analytics to the Afterlife report: faction Bradley–Terry ratings, the faction matchup matrix (P(row beats column), per-cell n + Wilson CI) plus a long table companion, the win-rate-over-time trend, and the turns-played distribution.
- Gave heatmap_png/trend_png/ratings_png/hazard_png/funnel_png optional cmap/title/color overrides whose defaults leave the ladder report byte-identical; the Afterlife report passes its own warm/purple palette (new _AL_COLOR_MATCHUP=PuOr_r, _AL_FACTION_COLORS).
- Extended analytics.afterlife_summary with faction_ratings, matchup_matrix and tempo (all shared with the ladder analytics, scoped to the rated Afterlife frame).
- Regenerated var/report/afterlife.html from the full corpus (13 charts, was 9); restored var/report/index.html from git so the ladder report is untouched.
- Added 3 tests (headline-analytics presence, summary carries the parity analytics, the matchup heatmap uses its own palette) — 108 tests pass, ruff clean.
- Updated README and plan §1.4 to state the parity analytics.

## Open items

| id | item | source | age (d) |
|---|---|---|---|
| AL-LADDER-PARITY-REVIEW |  | - | - |
| T10 |  | - | - |

## Decisions

| decision | rationale |
|---|---|
| The Afterlife report carries the ladder report's headline analytics, redrawn in the Afterlife palette/captions | Afterlife Rated is a 1v1 between two humans, so faction ratings, the matchup matrix and the win-rate trend are meaningful on it; the report previously read as an unfinished page beside the ladder report. Reusing the ladder analytics functions keeps one definition of each statistic. |
| Ladder chart functions take optional cmap/title/color overrides with ladder defaults | Preserves the ladder report byte-for-byte (its historical tables key on its own colours) while letting the Afterlife report be visually distinct — the split's original requirement. |
| Matchup matrix is shown as both a heatmap and a long table | The grid is the headline; the table is the accessible, sortable companion and carries the per-cell CI the colour only implies. |

## Evidence

- **Afterlife report now carries all ladder headline analytics, 13 charts total**
- **108 tests pass; ruff clean**
- **ladder index.html byte-identical to the committed report (only the pre-existing --bootstrap CI columns differ when regenerated without --bootstrap)**

## Next

Review the rendered var/report/afterlife.html; if the lollipop player-ratings chart should also become the ladder strip (or vice versa), that is a one-function change now that the shared functions take overrides. Otherwise push master (already ahead of origin).
