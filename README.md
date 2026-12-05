# WesnothStats

Download, filter and **decide** [Battle for Wesnoth](https://www.wesnoth.org/) replays
from the official archive (`https://replays.wesnoth.org/1.18/`), store them columnar,
and render a self-contained HTML report of faction matchup statistics.

One Python package, one CLI (`wstats`), no server and no display: every artefact is a
file (Parquet, DuckDB, PNG-in-HTML). Parsing and decisions are pure CPU.

## Two corpora, two reports

The tool handles two **separate** game corpora. They are different games decided by
different rules and are never blended into one dataset or one page.

| Corpus | `kind` | What it is | Report |
|---|---|---|---|
| **1v1 ladder** | `ladder` | Ranked games of the 1.18 ladder/ranked era, decided by surrender or leader death | `var/report/index.html` |
| **Afterlife Rated** | `afterlife_rated` | The AfterBot-hosted **Afterlife** scenario: two humans (side 1 West, side 3 East), each fighting AI-driven *copy waves* of the **other** player's army (sides 2 & 4) — a **1v1**, not a 2v2 | `var/report/afterlife.html` |

The Afterlife scenario emits its own `[leaderkill]` event, so its rule reads the dead
side straight from the replay rather than reconstructing it. Its analytics are its own:
team/seat balance, the host's own ratings with a calibration curve, the recruit meta,
tempo and ending mix. Both reports additionally carry the same headline analytics
(faction win-rate bars, Bradley–Terry faction ratings, the matchup matrix, the
win-rate-over-time trend), drawn in a distinct palette so no figure can be mistaken for
a ladder figure.

## Install

Requires Python ≥ 3.11.

```sh
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'      # runtime + pytest
```

Runtime dependencies: `duckdb`, `pyarrow`, `pandas`, `numpy`, `matplotlib`.

## Quick start

Options are split: **global** options (`--state-root`, `--release`, `--workers`, …)
come **before** the sub-command; sub-command options come after it.

```sh
wstats --release 1.18 crawl --months 3      # index day listings (metadata only)
wstats download                             # 1v1 ladder games (default scope)
wstats decide                               # parse + decide -> Parquet/DuckDB
wstats report                               # var/report/index.html

wstats all --months 1                        # crawl -> download -> decide -> report
```

Afterlife Rated corpus:

```sh
wstats download --afterlife                  # the AfterBot-rated series
wstats decide
wstats afterlife                             # print the tables to the terminal
wstats report --afterlife                    # var/report/afterlife.html
wstats report --both                         # both reports at once
```

## Commands

| Command | Does |
|---|---|
| `crawl` | Walk `{rel}/{YYYY}/{MM}/{DD}/` index pages and record per-file metadata (title, era, mods, players, size) in the SQLite catalogue. `--months N` / `--year`/`--month`, `--all`, `--force`. |
| `download` | Select from the catalogue **before** fetching, then download in a worker pool. `--all`, `--afterlife`, `--any-players`, `--date-from/--date-to`, `--limit`. |
| `decide` | Parse + decide every manifest entry, writing Parquet shards. `--manifest PATH`. |
| `analyse` | Print the ladder analytics tables (faction strength, ratings, matchup matrix). |
| `afterlife` | Print the Afterlife Rated tables (no report build). |
| `report` | Build the HTML report(s). `--source all\|surrender\|leader_death`, `--bootstrap N`, `--compare`, `--afterlife`, `--both`. |
| `all` | `crawl → download → decide → report`, stopping at the first failure. |

Global: `--state-root` (default `var`), `--release` (default `1.18`), `--ua`, `--delay`
(min seconds between requests; `0` = unthrottled), `--timeout`, `--workers` (default 8),
`-v/--verbose`.

## Pipeline

```
crawl → download → decide → store → analyse → report
(net)    (net)      (cpu)    (duckdb) (pandas)  (matplotlib/html)
```

- **crawl** — metadata only. The day index embeds `title / modifications / era /
  players` per file, so out-of-scope games are filtered before any `.bz2` is fetched.
  The catalogue is an idempotent SQLite table; re-crawling a day updates rows in place.
- **download** — filter against catalogue metadata, then a bounded worker pool. HTTP
  conditional GET (`ETag`/`Last-Modified`), on-disk cache keyed by URL hash, bounded
  retries with backoff honouring `Retry-After`, per-body size cap. Successes are
  recorded in `var/replays.jsonl` with path + sha256, so a resumed run re-fetches
  nothing.
- **decide** — `multiprocessing` over CPU count (bz2 + WML is pure CPU). Games are
  written in shards, so a long run is resumable and its progress observable.
- **store** — one Parquet row per game, sides denormalised into a second table, plus a
  raw JSONL sidecar. Every *read* is idempotent by `file` (most recent shard wins), so
  a repeated or resumed `decide` never double-counts.
- **analyse / report** — SQL over the columnar store via DuckDB, returning DataFrames;
  charts are PNGs embedded base64 in one HTML file.

## How a game is decided

A game is **decidable** when exactly one of two independent signals fires. Everything
else is recorded **undecided with a machine-readable reason**, so coverage is
measurable and nothing is silently lost.

| Stratum | Signal | Confidence |
|---|---|---|
| `surrender` | Server text `"<player> has surrendered."` and/or a `[surrender]` command. The two are cross-checked; if they disagree the game is **quarantined** (`ambiguous_surrender`), never guessed. | `exact` |
| `leader_death` | The terminal command is an `[attack]` naming exactly one side's leader in its `attacker_type`/`defender_type`. Shape-based, so it needs no first-strike flag: whether the leader was the defender or the first-strike attacker, the terminal command names the dying leader in exactly one field. | `high` |

Refinements that matter:

- **Leader type** comes from `[carryover_sides_start]`, not `[scenario]/[side].type`. A
  replay is a start-of-scenario save; the scenario `type` is a stale lobby placeholder
  that matches the side's real leader in only ~21 % of sides where the carryover block
  exists. The inferred victim is additionally cross-checked against the terminal
  attack's own `from_side`, and a conflict **declines** rather than recording a wrong
  loser.
- **Human-vs-human gate** — a leader death decides a game only when *both* played sides
  were human-controlled for the decisive sequence. `ai`/`idle`/`droid`/unset on either
  side, or a player who **left before** the killing blow, yields `non_human_loss`. A
  departure *after* the blow is the ordinary post-game line and does not disqualify.
- **Scenery sides** (`controller=null`, no player) are not participants, so a 1v1 with a
  playerless third side is not discarded as multi-sided.
- **Ignorable trailing commands** (`random_seed`, `countdown_update`, `speak`,
  `message`, `choose`) are skipped: the winning blow is routinely followed by chat.

Undecided reasons: `dropped`, `no_play`, `no_end`, `multi_side`, `non_human_loss`,
`ambiguous_surrender`, `parse_error`, `not_ladder`.

### Afterlife Rated rule

Surrender is exact and uses the same 0-based-over-human-sides `side_number` mapping. The
leader death is read from the scenario's own **`[leaderkill]` event** — the *designed*
ending, authoritative. Only a replay without that event falls back to matching the
terminal `[attack]`'s unit types against the two **human** leaders, and that fallback
declines the attacker-first-strike reading outright: the AI copy-sides share the
opponent's unit types, so "a human leader was the attacker" is wrong about two times in
three.

## Scope and date model

Scope is the ladder/ranked **era** of one release. `Ladder_Era_Balanced` is a modded
balance variant and is excluded. The Afterlife series is identified by the **precise**
scheme — era `Afterlife_era_default` **and** a title matching `Afterlife Rated #<n>!` —
which keeps hand-hosted look-alikes out; AfterBot's presence in `players` is deliberately
not used (630 official rows have an empty players field, and other hosts run AfterBot too).

The calendar date is recovered from the archive URL path (`…/YYYY/MM/DD/…`) or the
date-prefixed local filename, because neither the replay body nor the bare filename
carries it.

## Data model

`Game` — one per replay; JSON-serialisable throughout.

```
provenance   file, url, release, date, title, scenario, era, active_mods, version, mods[]
afterlife    kind, game_id, map_name, rated, report_request, ratings{}, winner_rating, loser_rating
sides[]      side, player, faction, leader_type, team_name, controller, is_host, defeat_condition
decision     decided, decision_source, decision_confidence, decision_reason,
             winner_side, loser_side, winner_player, loser_player, end{}
analytics    turns_played, n_attacks, n_recruits, n_attacks_by_side{}, n_recruits_by_side{},
             n_kills_by_side{}, recruited_by_side{}
audit        server_messages[], parse_warnings[], error
```

## State layout

| Path | Contents |
|---|---|
| `var/catalogue.sqlite` | Crawled archive metadata (idempotent, migrates in place). |
| `var/replays/` | Downloaded `.bz2` replays, date-prefixed. |
| `var/replays.jsonl` | Download manifest: url, path, size, sha256, ok/error. |
| `var/cache/` | HTTP body cache keyed by URL hash. |
| `var/store/games/`, `var/store/sides/` | Parquet shards (zstd) + DuckDB views `games`, `sides`. |
| `var/store/games.jsonl` | Raw per-game JSONL sidecar. |
| `var/report/index.html`, `var/report/afterlife.html` | The two generated reports. |

`var/report/*.html` and the session/audit `*.md` records are tracked in git — the reports
are the deliverable. Everything else under `var/` is regenerable.

## Measured coverage

From the shipped `var/store` on release 1.18 (reproduce with `wstats analyse`,
`wstats afterlife`, `analytics.coverage`):

| Corpus | Games | Decided | Surrender | Leader death |
|---|---|---|---|---|
| Ladder | 10,548 | 4,295 (40.7 %) | 3,178 | 1,117 |
| Afterlife Rated | 83,022 | 71,106 (85.6 %) | 33,728 | 37,378 |

Those are **downloaded-and-decided** counts. The catalogue indexes slightly more of the
archive than was fetched — 535,489 entries, of which 11,105 are ladder-era and 83,069 are
Afterlife Rated — which is the intended state: crawl breadth is cheap, download is not.
The gap between the two is the download filter doing its job, not a defect.

Ladder residual undecided is dominated by `no_play` (4,797 — the "Turn_1" narration
saves, which never really started), then `dropped` (1,082), `no_end` (287) and
`non_human_loss` (87).

Headline findings, each with a confidence interval rather than a point estimate:

- **Ladder factions are close to balanced.** All six ladder factions sit within
  47–52 % win rate on the decided corpus.
- **Afterlife East wins 52.2 %** (95 % CI 51.85–52.58, n = 71,106) — a real first-move/
  seat effect, not noise.
- **AfterBot is over-confident at the top.** Across 71,106 games it hits 64.9 %
  (Brier 0.237), and in the 0.90–1.00 stated-confidence bin the favourite won only
  **69.7 %** where the bot implied 95 %.
- **Our independent refit agrees with the bot** at Spearman ρ = 0.58 over 870
  competitors with enough games.

## Statistics

Proportions use **Wilson score intervals**. Ratings use a **penalised (ridge/MAP)
Bradley–Terry** fit solved by **Newton–Raphson** on the SPD Hessian `X'WX + λI`, scaled
to an Elo-like number, with `BT_PRIOR_GAMES = 2.0` pseudo-games of shrinkage toward the
field mean. Both details are load-bearing: with a perfect record the unpenalised MLE does
not exist (the likelihood is monotone and the strength diverges), which previously
ranked a 3–0 player #1 above a 1,207-game veteran. Every published rating carries its own
95 % interval from the inverse Hessian; `--bootstrap` adds an independent cross-check.

Results are always reported **per stratum**, and a stratum-mix badge accompanies every
ladder figure, so a reconstructed `leader_death` result is never silently presented as an
exact one. `--compare` adds the side-by-side section.

## Repository layout

| Path | Contents |
|---|---|
| `wesnothstats/` | The package: `cli`, `net`, `crawl`, `download`, `wml`, `parse`, `decide`, `afterlife`, `models`, `store`, `analytics`, `report`, `pipeline`. |
| `tests/` | 111 pytest cases across WML, decide, afterlife, analytics, crawl, CLI. |
| `dev/` | Investigation probes and audits (69 tracked Python scripts, plus their `.jsonl` evidence and `.sh` harnesses) — corpora surveys, rule validation, leader-type falsification, end-to-end checks. Not part of the package. |
| `external/wesnoth/` | Upstream Wesnoth source, cloned read-only for reference. Never tracked, never built. |

## Development

```sh
pytest -q                      # 111 tests
ruff check wesnothstats tests  # clean
```

`dev/` holds the probes used to ground the rules in evidence rather than assumption —
for example `t1b_audit.py` (leader-death rule validation), `bucket_audit.py` (are the
undecided buckets exhausted?), `ladder_leader_source.py` (which field holds the real
leader?) and `afterlife_e2e.py`. `tests/conftest.py` does not exist; fixtures are local to
each test module.

## License

GPL-3.0 (see `LICENSE`).
