# Player ratings were broken: unpenalised Bradley–Terry + a non-converging solver

_Session record — 2026-12-05 21:30_

## Done

- Diagnosed the reported bug: `analytics.ratings` ranked Mintyy (3-0) #1 at 2521 above Cremember (1207 games, 87%) at 1983. Reproduced on the full 71 106-game Afterlife corpus.
- Found the mechanism — two defects, both measured: (1) the Bradley–Terry MLE does not exist for an undefeated record (likelihood monotone, strength diverges) and the old code fitted it unpenalised with only a prior=1.0 pseudo-count; (2) `_bt_fit`'s Hunter MM loop never converged — max|step| was still 1.7e-5 after 3000 iterations against a 1e-9 tolerance. Also: `_ratings_from_pairs` re-centred to mean-1500 after the fact (that 1500 is presentation only, not a model anchor), clipped at 0..3200, and published no interval unless --bootstrap was passed, so nothing on the page disclosed that a 3-game rating was meaningless.
- Replaced `_bt_fit` with `_bt_fit_map`: a penalised (ridge/MAP) Bradley–Terry fit by Newton–Raphson on X'WX + lam*I (SPD, converges in ~7 passes). BT_PRIOR_GAMES=2.0 pseudo-games at the field mean.
- `_ratings_from_pairs` now returns (ratings, standard_errors); `ratings()` publishes `se` and the analytic 95 % interval (`ci_lo`/`ci_hi`) on every row, always — the bootstrap is retained as an independent cross-check in `boot_lo`/`boot_hi`.
- Removed the dead `_bt_fit` (no callers).
- Report: the afterlife prose now explains why a thin record cannot lead, and both player-ratings tables (ladder + afterlife) show rating, 95 % interval and games via a new `_ratings_table` helper.
- Regenerated both reports from the full corpus. Afterlife board is now Cremember 2037 [2006,2069] 1207g, Tez 2009, snuff 1973, …; Mintyy is 1598 ±209. Ladder board is Cremember 1944 [1826,2061] 64g, Caritas 1941, …
- 4 new regression tests (undefeated short record cannot top the board; Newton fit converges where MM did not; SE falls with evidence; every row carries an interval). 111 tests pass, ruff clean.

## Open items

| id | item | source | age (d) |
|---|---|---|---|
| BT-PRIOR-SENSITIVITY |  | - | - |
| LADDER-CASE-FOLD |  | - | - |
| T10 |  | - | - |

## Decisions

| decision | rationale |
|---|---|
| Replace the Hunter MM Bradley–Terry loop with a penalised (MAP/ridge) Newton fit | With a perfect record the Bradley-Terry MLE does not exist: the likelihood is monotone in the strength and it diverges. The old loop also never converged (max|step| 1.7e-5 after 3000 iterations against a 1e-9 tolerance), so it returned arbitrary positions on a non-converged likelihood surface. The ridge term is the standard, principled treatment and the Newton Hessian X'WX + lam*I is SPD, so it converges in ~7 passes. |
| Shrink with BT_PRIOR_GAMES = 2.0 pseudo-games at the field mean | Shrinks a thin record toward 1500 in proportion to how little evidence it carries, while barely moving a player with hundreds of games. Measured: a 3-0 player drops from 2521 (#1) to 1598 (#197) with a +-209 interval; the veterans' ordering (Cremember/Tez/snuff) is unchanged in the fit and now appears on the board. |
| Publish the fit's own 95% standard error as the rating interval, not only under --bootstrap | A rating without an interval is what let a 3-game player sit at #1 unquestioned. The analytic SE is always available (inverse Hessian) and costs nothing; the bootstrap remains available as a cross-check in boot_lo/boot_hi. |
| Leave the >=3-games gate in place but no longer rely on it | The gate alone was never sufficient — 10 undefeated players had >=3 games, and the defect was structural (unpenalised fit) not the gate. Shown by the fact the game-count gate had to be raised to 25 before the board stopped being topped by a thin undefeated record. |

## Evidence

- **The old fit never converged: max|step| 1.7e-5 after 3000 iterations against tol 1e-9**
- **A 3-0 player was ranked #1 (2521) above a 1207-game veteran (1983); with the ridge fit that player is 1598 and the veteran leads at 2037**
- **111 tests pass; ruff clean**

## Next

User has seen the fix rationale. Remaining: push master (now 7 ahead of origin). If the prior (BT_PRIOR_GAMES) should be retuned, re-run the report and compare top-10 ordering; the map/ridge formulation makes that a one-constant change. The deferred engine-simulation validation (T10) is still the only lever for the 11 916 undecided Afterlife games.
