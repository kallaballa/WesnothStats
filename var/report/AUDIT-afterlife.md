# Afterlife Rated — audit & repair plan

## Reproduced defects

| id | defect | evidence | severity |
|---|---|---|---|
| A1 | Afterlife is a **section inside the ladder report**, not a separate report | `report.build_report` L506 `body += _afterlife_section(...)`; one `index.html` | **structural — user's ask** |
| A2 | "Player ratings" of the Afterlife section re-uses `ratings_png()` unchanged (same 8in, `#2f6f3f`, same y/x labels) so it reads as a copy of the ladder chart right above it | `_afterlife_section` L400 → `ratings_png` L155 | **visual — user's observation** |
| A3 | `analytics.afterlife_coverage` has **no kind filter** — it returns ladder + Afterlife rows while its docstring says "the Afterlife funnel" | L374 `FROM games GROUP BY`; measured 11 ladder rows in an "afterlife" table | **bug** |
| A4 | Afterlife player ratings have **no games gate** (`min_games=1` is a no-op) — 145/321 rows (45%) are 1-game players, topping the chart | `afterlife_summary` L483; measured head = all `games=1` | **bug** |
| A5 | BT refit keys on **raw case-sensitive names** — 5 winner + 2 loser case-variant collisions split one person into two competitors | measured Cremember/cremember etc. | **bug (both corpora)** |
| A6 | `has_afterlife` counts **undecided** games too → a section with 0 results can be emitted | L315 COUNT without `decided` | minor |
| A7 | Chart palette/size is ad-hoc per function; the two Afterlife charts (6in purple, 7in teal) match neither each other nor the ladder set | figsize/colour inventory | visual |
| A8 | `afterlife_recruit_choices` pools **rated + unrated** games into a *rated* report | L454 kind IN both | correctness of scope |
| A9 | A stale store (raw `Afterlife …` factions) silently renders `(no data)` with no explanation | 239-store has prefixed factions; `faction_strength` drops them | data/migration |

## Missing analytics (data already stored)
- Bot's ratings **calibration curve** (predicted vs observed per bin) — the companion to hit-rate/Brier.
- **Our refit vs the bot's ratings** (rank correlation) — plan §1.4 item 4 says "comparable to (1)", never implemented.
- **AI-side (AfterBot) faction strength** — `controller=ai` sides are stored; never analysed.
- **Tempo by stratum** for Afterlife (surrender vs leader_death turns).
- **Ending mix over time** (surrender vs leader_death share).
- **Recruit meta per faction** (flat pooling hides the per-faction staples).
- Explicit **unknown-faction count** so a stale store cannot hide.

## Plan
1. `analytics.py`: scope `afterlife_coverage`; gate ratings; canonical-case names (opt-in, Afterlife on); rated-scope recruits; add the six analytics; unknown-faction count.
2. `report.py`: remove the section from `build_report` (ladder restored byte-for-byte); add an Afterlife **style set** and `build_afterlife_report` → `afterlife.html`.
3. `cli.py`: `report` = ladder only; `--afterlife` = afterlife report; `--both` = both.
4. Tests: rewrite the two section tests; add coverage/gate/calibration tests.
5. Docs: README, plan §1.4, HANDOFF.
