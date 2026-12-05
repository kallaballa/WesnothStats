"""Analytics over the decided-game store (plan §8).

Everything is SQL over the columnar store via DuckDB, returning DataFrames —
no Python loops over games.  Results are always reported *per stratum*
(``surrender`` = exact, ``leader_death`` = high) so a reconstructed result is
never silently blended into an exact one:

* default view = all decided games, annotated with the mix;
* ``surrender_only`` = the exact stratum alone;
* comparisons group by ``decision_source``.

Statistics: Wilson score intervals for proportions and a Bradley–Terry fit
(Hunter's MM iteration) turned into an Elo-like scale, with a bootstrap CI.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .store import Store

Z95 = 1.959963984540054

# The factions the ladder/ranked era defines (wiki "Competitive Gaming": ranked
# matches use Ladder/Ranked/Default Era; those share the default faction set).
# Anything else — custom-era factions ("Balanced *", Ageless "barbarians") or
# scenario scenery — is *recorded* but excluded from faction statistics and
# counted as unknown (plan §11.5), so it can never masquerade as a real faction.
LADDER_FACTIONS = frozenset({
    "Drakes", "Knalgan Alliance", "Loyalists",
    "Northerners", "Rebels", "Undead",
})


def is_ladder_faction(name: str) -> bool:
    return name in LADDER_FACTIONS


def wilson(kings: int, n: int, z: float = Z95) -> tuple[float, float]:
    """Wilson score interval for ``kings`` successes in ``n`` trials."""
    if n <= 0:
        return (float("nan"), float("nan"))
    p = kings / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def _where(source: str) -> str:
    if source == "surrender":
        return "AND g.decision_source = 'surrender'"
    if source == "leader_death":
        return "AND g.decision_source = 'leader_death'"
    return ""


# Kinds that belong to the 1v1 ladder report.  ``''`` keeps shards written before
# ``kind`` existed; Afterlife (and any future corpus) is excluded so the ladder
# statistics are never silently blended with a different game format.
_LADDER_KINDS_SQL = "COALESCE(NULLIF(g.kind,''), 'ladder') IN ('ladder')"


def load_decided(store: Store, source: str = "all") -> pd.DataFrame:
    """Decided ladder games joined to their winner/loser side rows."""
    con = store.connect()
    sql = f"""
    SELECT g.file, g.date, g.decision_source, g.decision_confidence,
           g.turns_played,
           TRY_CAST(g.winner_side AS INTEGER) AS winner_side,
           TRY_CAST(g.loser_side AS INTEGER)  AS loser_side,
           g.winner_player, g.loser_player
    FROM games g
    WHERE g.decided AND TRY_CAST(g.decided AS BOOLEAN)
          AND {_LADDER_KINDS_SQL} {_where(source)}
    ORDER BY g.file
    """
    df = con.execute(sql).df()
    if df.empty:
        con.close()
        return df
    sides = con.execute(
        "SELECT game_file, side, player, faction, leader_type, controller "
        "FROM sides ORDER BY game_file, side").df()
    con.close()

    w = sides.rename(columns={
        "game_file": "file", "side": "winner_side", "player": "winner_player2",
        "faction": "winner_faction", "leader_type": "winner_leader",
        "controller": "winner_controller"})[
        ["file", "winner_side", "winner_faction", "winner_leader", "winner_controller"]]
    lose = sides.rename(columns={
        "game_file": "file", "side": "loser_side", "faction": "loser_faction",
        "leader_type": "loser_leader", "controller": "loser_controller"})[
        ["file", "loser_side", "loser_faction", "loser_leader", "loser_controller"]]
    df = df.merge(w, on=["file", "winner_side"], how="left") \
           .merge(lose, on=["file", "loser_side"], how="left")
    return df


def matchup_matrix(df: pd.DataFrame, min_n: int = 0) -> pd.DataFrame:
    """P(row faction beats column faction), aggregated over both seat orders."""
    if df.empty:
        return pd.DataFrame()
    rows = []
    for _, r in df.iterrows():
        a, b = r["winner_faction"], r["loser_faction"]
        if not a or not b or a == "nan" or b == "nan":
            continue
        if not (is_ladder_faction(a) and is_ladder_faction(b)):
            continue
        rows.append((a, b, 1))
        rows.append((b, a, 0))
    long = pd.DataFrame(rows, columns=["faction", "opponent", "won"])
    facs = sorted(set(long["faction"]) | set(long["opponent"]))
    mat = pd.DataFrame(index=facs, columns=facs, dtype=float)
    nmat = pd.DataFrame(index=facs, columns=facs, dtype=int)
    lo = pd.DataFrame(index=facs, columns=facs, dtype=float)
    hi = pd.DataFrame(index=facs, columns=facs, dtype=float)
    for a in facs:
        for b in facs:
            if a == b:
                continue
            sel = long[(long["faction"] == a) & (long["opponent"] == b)]
            n = len(sel)
            if n == 0 or n < min_n:
                continue
            k = int(sel["won"].sum())
            p = k / n
            cil, cih = wilson(k, n)
            mat.loc[a, b], nmat.loc[a, b] = p, n
            lo.loc[a, b], hi.loc[a, b] = cil, cih
    return {"p": mat, "n": nmat, "lo": lo, "hi": hi}


def faction_strength(df: pd.DataFrame) -> pd.DataFrame:
    """Pooled win rate per faction with Wilson CI and sample count."""
    rows = []
    for _, r in df.iterrows():
        for fac, won in ((r["winner_faction"], 1), (r["loser_faction"], 0)):
            if fac and fac != "nan" and is_ladder_faction(fac):
                rows.append((fac, won))
    if not rows:
        return pd.DataFrame()
    long = pd.DataFrame(rows, columns=["faction", "won"])
    out = []
    for fac, g in long.groupby("faction"):
        n, k = len(g), int(g["won"].sum())
        lo, hi = wilson(k, n)
        out.append({"faction": fac, "games": n, "win_rate": k / n,
                    "ci_lo": lo, "ci_hi": hi})
    return pd.DataFrame(out).sort_values("win_rate", ascending=False).reset_index(drop=True)


# A competitor's record is shrunk toward the field by this many pseudo-games.
# This is a MAP (ridge / N(0, 1/lam) prior on log-strength) Bradley–Terry fit:
# it is the standard treatment for sparse comparison data, because with a
# perfect record the MLE does not exist (the likelihood is monotone and the
# strength runs to infinity).  ``lam=2`` means a player must beat ~2 pseudo-
# games of evidence at the mean before their rating moves away from it.
BT_PRIOR_GAMES = 2.0


def _bt_fit_map(pairs, lam: float = BT_PRIOR_GAMES, n_iter: int = 200,
                tol: float = 1e-12):
    """Penalised Bradley–Terry fit by Newton–Raphson (converges unconditionally).

    Maximises ``sum log P(winner beats loser) - lam/2 * ||theta||^2`` where
    ``theta_i`` is competitor *i*'s log-strength.  The ridge term is exactly a
    weak "both players were average" pseudo-observation: it keeps every rating
    finite (so an undefeated 3-game player cannot top the board) while barely
    moving a player with hundreds of games.  Because the Hessian is
    ``X'WX + lam*I`` (strictly positive definite) the iteration is a proper
    Newton step and converges in a handful of passes — unlike the old MM loop,
    which was still drifting after 3000.

    Returns ``(competitors, theta, covariance)`` where ``covariance`` is the
    inverse Hessian at the optimum (for standard errors).
    """
    comps = sorted({c for p in pairs for c in p})
    k = len(comps)
    if k == 0:
        return comps, np.zeros(0), np.zeros((0, 0))
    idx = {c: i for i, c in enumerate(comps)}
    win_i = np.fromiter((idx[a] for a, b in pairs), dtype=np.int64, count=len(pairs))
    lose_j = np.fromiter((idx[b] for a, b in pairs), dtype=np.int64, count=len(pairs))
    theta = np.zeros(k)
    H = np.eye(k)
    for _ in range(n_iter):
        d = theta[win_i] - theta[lose_j]
        pr = 1.0 / (1.0 + np.exp(-d))            # P(i beats j)
        g = np.zeros(k)
        np.add.at(g, win_i, 1.0 - pr)
        np.add.at(g, lose_j, -(1.0 - pr))
        g -= lam * theta
        w = pr * (1.0 - pr)
        H = np.zeros((k, k))
        np.add.at(H, (win_i, win_i), w)
        np.add.at(H, (lose_j, lose_j), w)
        np.add.at(H, (win_i, lose_j), -w)
        np.add.at(H, (lose_j, win_i), -w)
        H += lam * np.eye(k)                    # + the ridge curvature
        step = np.linalg.solve(H, g)
        theta = theta + step
        if np.max(np.abs(step)) < tol:
            break
    return comps, theta, np.linalg.inv(H)


def _elo_from_theta(theta: np.ndarray) -> np.ndarray:
    """Map log-strengths to a familiar Elo-like scale (field mean 1500)."""
    elo = theta * (400.0 / math.log(10.0))
    return elo - elo.mean() + 1500.0


def _ratings_from_pairs(pairs: list[tuple[str, str]], lam: float = BT_PRIOR_GAMES):
    """Fit the penalised BT model; return (ratings dict, standard errors dict).

    The old signature returned only ratings; standard errors are now carried
    alongside because a rating without an interval is what let a 3-game player
    sit at #1 unquestioned.
    """
    comps, theta, cov = _bt_fit_map(pairs, lam=lam)
    if not comps:
        return {}, {}
    elo = _elo_from_theta(theta)
    var = np.clip(np.diag(cov), 0.0, None) * (400.0 / math.log(10.0)) ** 2
    se = np.sqrt(var)
    return ({c: float(e) for c, e in zip(comps, elo, strict=True)},
            {c: float(s) for c, s in zip(comps, se, strict=True)})


def canonical_competitor(name: str) -> str:
    """One spelling per competitor for a rating fit.

    A player handle is typed afresh on every login, so the corpus holds the
    *same* person as ``Cremember`` and ``cremember`` (measured: 5 winner-side
    and 2 loser-side case-variant collisions in one 438-game sample).  Keyed on
    the raw string the BT fit treats them as two competitors, halving both
    records.  Case-folding makes the fit identity-consistent; the reported name
    is then the most frequent spelling seen, so the table stays readable.
    """
    return (name or "").strip().casefold()


def _display_names(raw_names) -> dict[str, str]:
    """canonical -> the most common original spelling (ties: alphabetical)."""
    counts: dict[str, dict[str, int]] = {}
    for raw in raw_names:
        if not raw:
            continue
        counts.setdefault(canonical_competitor(raw), {}).setdefault(raw, 0)
        counts[canonical_competitor(raw)][raw] += 1
    return {key: min(spellings.items(), key=lambda kv: (-kv[1], kv[0]))[0]
            for key, spellings in counts.items()}


def ratings(df: pd.DataFrame, by: str = "player", bootstrap: int = 0,
            min_games: int = 0, canonical_case: bool = False) -> pd.DataFrame:
    """Bradley–Terry ratings for players or factions, optional bootstrap CI.

    ``by='faction'`` uses the factions; ``by='player'`` uses the player names.
    The fit uses every game; ``min_games`` only filters the *reported* rows so a
    rating built on one game is not shown as if it were established.

    ``canonical_case`` folds player handles to one competitor per spelling
    variant (see :func:`canonical_competitor`) and reports the most common
    original spelling.  It is opt-in so the existing ladder report, whose
    historical tables key on the raw handle, is unchanged.
    """
    wcol = "winner_faction" if by == "faction" else "winner_player"
    lcol = "loser_faction" if by == "faction" else "loser_player"
    pairs = [(str(r[wcol]), str(r[lcol])) for _, r in df.iterrows()
             if r[wcol] and r[lcol] and "nan" not in (str(r[wcol]), str(r[lcol]))]
    if by == "faction":
        pairs = [(a, b) for a, b in pairs
                 if is_ladder_faction(a) and is_ladder_faction(b)]
    display: dict[str, str] = {}
    if canonical_case and by == "player":
        display = _display_names([n for pair in pairs for n in pair])
        pairs = [(canonical_competitor(a), canonical_competitor(b)) for a, b in pairs]
    if not pairs:
        return pd.DataFrame()
    base, se = _ratings_from_pairs(pairs)
    games = {}
    for winner, loser in pairs:
        games[winner] = games.get(winner, 0) + 1
        games[loser] = games.get(loser, 0) + 1
    out = pd.DataFrame([{"name": display.get(k, k), "rating": v,
                         "games": games.get(k, 0), "se": se.get(k, float("nan"))}
                        for k, v in base.items()])
    # Analytic 95% interval from the fit's own standard error.  A rating whose
    # interval spans the whole board is not a ranking, and the old code showed
    # no interval at all unless --bootstrap was passed.
    out["ci_lo"] = out["rating"] - Z95 * out["se"]
    out["ci_hi"] = out["rating"] + Z95 * out["se"]
    if bootstrap:
        # Keep the resampling estimator available, but it must agree with the
        # analytic one; the point estimate is unchanged either way.
        rng = np.random.default_rng(1234)
        arr = np.array(pairs, dtype=object)
        keys = list(base)
        samples = {k: [] for k in keys}
        for _ in range(bootstrap):
            pick = arr[rng.integers(0, len(arr), len(arr))]
            r, _ = _ratings_from_pairs([(a, b) for a, b in pick])
            for k in keys:
                samples[k].append(r.get(k, 1500.0))
        out["boot_lo"] = [np.percentile(samples[k], 2.5) if samples[k] else np.nan
                          for k in keys]
        out["boot_hi"] = [np.percentile(samples[k], 97.5) if samples[k] else np.nan
                          for k in keys]
    out = out.sort_values("rating", ascending=False).reset_index(drop=True)
    if min_games:
        out = out[out["games"] >= min_games].reset_index(drop=True)
    return out


def tempo(df: pd.DataFrame) -> dict:
    """Turn distribution + surrender hazard by turn."""
    turns = df["turns_played"].astype(float).replace(0, np.nan).dropna()
    hist = {}
    if len(turns):
        counts, edges = np.histogram(turns, bins=range(1, int(turns.max()) + 3))
        hist = {int(edges[i]): int(counts[i]) for i in range(len(counts))}
    return {"mean_turns": float(turns.mean()) if len(turns) else float("nan"),
            "median_turns": float(turns.median()) if len(turns) else float("nan"),
            "hist": hist}


def coverage(store: Store) -> pd.DataFrame:
    """Per-reason counts for the *ladder* corpus (plan §8.9).

    Grouping by reason (not reason *within* stratum) guarantees every distinct
    reason survives two games sharing one stratum.  Afterlife games are excluded
    so the ladder funnel is not diluted; :func:`afterlife_coverage` reports them.
    """
    con = store.connect()
    df = con.execute(
        "SELECT decision_reason, "
        "       CASE WHEN decision_source = '' THEN 'undecided' ELSE decision_source END "
        "         AS stratum, "
        "       COUNT(*) AS n, AVG(TRY_CAST(turns_played AS DOUBLE)) AS avg_turns "
        f"FROM games WHERE {_LADDER_KINDS_SQL.replace('g.', '')} GROUP BY 1,2 ORDER BY n DESC").df()
    con.close()
    return df


def stratum_compare(store: Store) -> dict:
    """Side-by-side comparison of the surrender vs leader_death strata (§8 #12)."""
    out = {}
    for src in ("surrender", "leader_death"):
        df = load_decided(store, src)
        out[src] = {
            "games": len(df),
            "faction_strength": faction_strength(df),
            "tempo": tempo(df),
        }
    return out


# ---------------------------------------------------------------------------
# Afterlife Rated (AfterBot) analytics — unique to that corpus.
# ---------------------------------------------------------------------------

_AFTERLIFE_KINDS = "('afterlife_rated','afterlife')"


def has_afterlife(store: Store, decided_only: bool = True) -> bool:
    """True when the store holds any *decided* Afterlife game.

    ``decided_only`` defaults True: an Afterlife report built from a store whose
    Afterlife games all failed to decide would be a page of empty tables, so
    presence means "there are results to show", not merely "rows exist".
    """
    con = store.connect()
    try:
        where = "DECIDED AND TRY_CAST(decided AS BOOLEAN) AND " if decided_only else ""
        n = con.execute(
            "SELECT COUNT(*) FROM games WHERE " + where +
            "COALESCE(NULLIF(kind,''),'') IN " + _AFTERLIFE_KINDS).fetchone()[0]
    finally:
        con.close()
    return bool(n)


def load_afterlife(store: Store, source: str = "all") -> pd.DataFrame:
    """Decided Afterlife games joined to winner/loser human sides.

    ``source='rated'`` keeps only the AfterBot-hosted rated series (the corpus
    this feature is about); ``'all'`` includes non-rated Afterlife for a
    coverage view.  The frame carries ``winner_faction``/``loser_faction`` and
    ``winner_player``/``loser_player`` so the shared faction/rating/matchup
    analytics apply unchanged.
    """
    con = store.connect()
    kind_filter = ("AND g.kind = 'afterlife_rated'" if source == "rated"
                   else f"AND COALESCE(NULLIF(g.kind,''),'') IN {_AFTERLIFE_KINDS}")
    sql = f"""
    SELECT g.file, g.date, g.decision_source, g.decision_confidence,
           g.turns_played, g.game_id, g.map_name, g.kind, g.mods,
           TRY_CAST(g.winner_side AS INTEGER) AS winner_side,
           TRY_CAST(g.loser_side AS INTEGER)  AS loser_side,
           g.winner_player, g.loser_player,
           TRY_CAST(g.winner_rating AS INTEGER) AS winner_rating,
           TRY_CAST(g.loser_rating AS INTEGER)  AS loser_rating
    FROM games g
    WHERE g.decided AND TRY_CAST(g.decided AS BOOLEAN) {kind_filter}
    ORDER BY g.file
    """
    df = con.execute(sql).df()
    if df.empty:
        con.close()
        return df
    sides = con.execute(
        "SELECT game_file, side, player, faction, leader_type, controller, team_name "
        "FROM sides ORDER BY game_file, side").df()
    con.close()
    w = sides.rename(columns={
        "game_file": "file", "side": "winner_side", "faction": "winner_faction",
        "leader_type": "winner_leader", "controller": "winner_controller",
        "team_name": "winner_team"})[
        ["file", "winner_side", "winner_faction", "winner_leader",
         "winner_controller", "winner_team"]]
    lose = sides.rename(columns={
        "game_file": "file", "side": "loser_side", "faction": "loser_faction",
        "leader_type": "loser_leader", "controller": "loser_controller",
        "team_name": "loser_team"})[
        ["file", "loser_side", "loser_faction", "loser_leader",
         "loser_controller", "loser_team"]]
    return df.merge(w, on=["file", "winner_side"], how="left") \
             .merge(lose, on=["file", "loser_side"], how="left")


def afterlife_coverage(store: Store, source: str = "all") -> pd.DataFrame:
    """Game counts by ``kind`` and decision reason — the Afterlife funnel.

    Scoped to the Afterlife kinds: the table is captioned as the Afterlife
    funnel, so pooling the ladder corpus into it (as an unfiltered ``GROUP BY
    kind`` did) both misleads and dilutes the very funnel it exists to show.
    ``source='rated'`` restricts to the AfterBot series, ``'all'`` includes the
    non-rated Afterlife lobbies.
    """
    con = store.connect()
    kind_filter = ("AND kind = 'afterlife_rated'" if source == "rated"
                   else f"AND COALESCE(NULLIF(kind,''),'') IN {_AFTERLIFE_KINDS}")
    df = con.execute(
        "SELECT COALESCE(NULLIF(kind,''),'(none)') AS kind, "
        "       CASE WHEN decision_source = '' THEN 'undecided' ELSE decision_source END "
        "         AS stratum, decision_reason, COUNT(*) AS n, "
        "       AVG(TRY_CAST(turns_played AS DOUBLE)) AS avg_turns "
        f"FROM games WHERE 1=1 {kind_filter} GROUP BY 1,2,3 ORDER BY 1, n DESC").df()
    con.close()
    return df


def afterlife_unknown_factions(store: Store, source: str = "all") -> int:
    """Distinct human-side faction strings that are *not* a known base faction.

    An empty faction table is ambiguous: it can mean "no games" or "the stored
    sides carry a name the analytics do not recognise".  A store decided by an
    older build can hold the era-prefixed ``Afterlife Undead`` while the current
    parser strips it, which silently empties every faction table.  Counting the
    unknown sides lets the report say *why* the table is empty instead of
    printing a bare ``(no data)``.
    """
    con = store.connect()
    kind_filter = ("AND g.kind = 'afterlife_rated'" if source == "rated"
                   else f"AND COALESCE(NULLIF(g.kind,''),'') IN {_AFTERLIFE_KINDS}")
    rows = con.execute(
        "SELECT s.faction, COUNT(*) AS n FROM games g JOIN sides s "
        "ON s.game_file = g.file "
        "WHERE g.decided AND TRY_CAST(g.decided AS BOOLEAN) "
        "      AND s.controller IN ('human','network','human_network') "
        f"      {kind_filter} GROUP BY 1").df()
    con.close()
    if rows.empty:
        return 0
    unknown = rows[~rows["faction"].map(lambda f: is_ladder_faction(f or ""))]
    return int(unknown["n"].sum())


def afterlife_team_balance(df: pd.DataFrame) -> pd.DataFrame:
    """Win rate by team (West/East) with a Wilson CI.

    Each human holds her own team (side 1 West, side 3 East) and faces the
    other's army as copies, so a persistent West/East imbalance is a
    spawn/ordering effect, not a player-skill one.
    """
    rows = []
    for _, r in df.iterrows():
        for team, won in ((r.get("winner_team"), 1), (r.get("loser_team"), 0)):
            if team and team != "nan":
                rows.append((team, won))
    if not rows:
        return pd.DataFrame()
    long = pd.DataFrame(rows, columns=["team", "won"])
    out = []
    for team, g in long.groupby("team"):
        n, k = len(g), int(g["won"].sum())
        lo, hi = wilson(k, n)
        out.append({"team": team, "games": n, "win_rate": k / n,
                    "ci_lo": lo, "ci_hi": hi})
    return pd.DataFrame(out).sort_values("win_rate", ascending=False).reset_index(drop=True)


def afterlife_seat_balance(df: pd.DataFrame) -> pd.DataFrame:
    """Win rate by seat / side number with a Wilson CI.

    Team and seat are not the same question.  Sides 1 (West) and 3 (East) are
    the two human seats; if the side-1 player wins more often than the side-3
    player *regardless of team*, that is a first-move/spawn-order advantage,
    which a team-level split would average away.
    """
    rows = []
    for _, r in df.iterrows():
        for seat, won in ((r.get("winner_side"), 1), (r.get("loser_side"), 0)):
            if seat is not None and str(seat) != "nan":
                rows.append((int(seat), won))
    if not rows:
        return pd.DataFrame()
    long = pd.DataFrame(rows, columns=["seat", "won"])
    out = []
    for seat, g in long.groupby("seat"):
        n, k = len(g), int(g["won"].sum())
        lo, hi = wilson(k, n)
        out.append({"seat": int(seat), "games": n, "win_rate": k / n,
                    "ci_lo": lo, "ci_hi": hi})
    return pd.DataFrame(out).sort_values("seat").reset_index(drop=True)


def _rating_pairs(df: pd.DataFrame) -> list[tuple[int, int, float]]:
    """(winner_rating, loser_rating, Elo-expectation-for-winner) per game."""
    pairs = []
    for _, r in df.iterrows():
        try:
            wr = int(r["winner_rating"]) if str(r["winner_rating"]) != "nan" else None
            lr = int(r["loser_rating"]) if str(r["loser_rating"]) != "nan" else None
        except (TypeError, ValueError):
            wr = lr = None
        if wr is None or lr is None:
            continue
        # Elo expectation the winner's rating implies over the loser's.
        expected = 1.0 / (1.0 + 10.0 ** ((lr - wr) / 400.0))
        pairs.append((wr, lr, expected))
    return pairs


def afterlife_rating_agreement(df: pd.DataFrame) -> dict:
    """Does AfterBot's own rating predict the winner? (analytic unique to Rated)

    AfterBot announces the two players' ratings before the match, giving a
    third-party label we can score *without* fitting anything: the higher-rated
    player should win more than half the time, and the observed rate can be
    compared with the Elo-implied expectation.  Returning both the naive hit
    rate and Brier score makes the bot's calibration measurable.
    """
    pairs = _rating_pairs(df)
    if not pairs:
        return {"games": 0, "hit_rate": float("nan"), "brier": float("nan"),
                "mean_expected": float("nan"), "mean_rating_diff": float("nan")}
    diffs = [w - lo for w, lo, _ in pairs]
    exp = [e for _, _, e in pairs]
    hit = sum(1 for e in exp if e > 0.5) / len(exp)
    brier = sum((1.0 - e) ** 2 for e in exp) / len(exp)
    return {
        "games": len(pairs),
        "hit_rate": hit,                       # share where the higher rating won
        "brier": brier,                        # lower is better (0 = perfect)
        "mean_expected": sum(exp) / len(exp),  # Elo-predicted win prob of winners
        "mean_rating_diff": sum(diffs) / len(diffs),
    }


def afterlife_calibration(df: pd.DataFrame, bins: int = 5) -> pd.DataFrame:
    """Reliability curve for AfterBot's rating: predicted vs observed per bin.

    A single Brier score says *how wrong* the bot is; it cannot say whether the
    error is systematic.  Binning the Elo expectation and averaging the actual
    outcome shows where the miscalibration lives — e.g. the bot being over-
    confident at large rating gaps.  A well-calibrated predictor lies on the
    diagonal.
    """
    pairs = _rating_pairs(df)
    if not pairs:
        return pd.DataFrame()
    d = pd.DataFrame(pairs, columns=["winner_rating", "loser_rating", "expected"])
    # The winner's outcome is 1 by construction, so "observed" is the mean
    # expectation... no: the observed *outcome* is 1 in every row.  What is
    # measurable is whether the higher-rated player won, so bin by the
    # expectation of the higher-rated side.
    d["favourite"] = np.where(d["expected"] >= 0.5, d["winner_rating"],
                              d["loser_rating"])
    d["favourite_won"] = (d["expected"] >= 0.5).astype(int)
    d["confidence"] = np.maximum(d["expected"], 1.0 - d["expected"])
    edges = np.linspace(0.5, 1.0, bins + 1)
    out = []
    for i in range(bins):
        lo, hi = edges[i], edges[i + 1]
        band = d[(d["confidence"] >= lo) & (d["confidence"] < hi if i < bins - 1
                                            else d["confidence"] <= hi)]
        if band.empty:
            continue
        out.append({"confidence_lo": lo, "confidence_hi": hi,
                    "games": len(band),
                    "expected": float(band["confidence"].mean()),
                    "observed": float(band["favourite_won"].mean())})
    return pd.DataFrame(out)


def _spearman(a, b) -> float:
    """Rank correlation (no scipy): Pearson on average ranks."""
    a = pd.Series(list(a), dtype=float)
    b = pd.Series(list(b), dtype=float)
    if len(a) < 2:
        return float("nan")
    ra = a.rank().to_numpy(dtype=float, copy=True)
    rb = b.rank().to_numpy(dtype=float, copy=True)
    ra -= ra.mean()
    rb -= rb.mean()
    denom = np.sqrt((ra ** 2).sum() * (rb ** 2).sum())
    return float((ra * rb).sum() / denom) if denom else float("nan")


def afterlife_refit_vs_bot(df: pd.DataFrame, min_games: int = 5) -> dict:
    """Agreement between our Bradley–Terry refit and AfterBot's own numbers.

    Plan §1.4 item 4 calls the refit "comparable to (1)", but nothing ever
    compared them.  Each player's mean AfterBot rating (over the games they
    played) is correlated with their Elo-like refit rating on a common set of
    players, which is a genuine independent validation: two different rating
    systems on the same games.
    """
    if df.empty:
        return {"games": 0, "players": 0, "spearman": float("nan"),
                "refit": pd.DataFrame()}
    refit = ratings(df, by="player", min_games=min_games, canonical_case=True)
    if refit.empty:
        return {"games": 0, "players": 0, "spearman": float("nan"), "refit": refit}
    bot: dict[str, list[int]] = {}
    for _, r in df.iterrows():
        for rating, name in ((r.get("winner_rating"), r.get("winner_player")),
                             (r.get("loser_rating"), r.get("loser_player"))):
            try:
                val = int(rating) if str(rating) != "nan" else None
            except (TypeError, ValueError):
                val = None
            if val is None or not name:
                continue
            bot.setdefault(canonical_competitor(str(name)), []).append(val)
    bot_mean = {k: float(np.mean(v)) for k, v in bot.items()}
    # The refit reports the *display* spelling; map it back to the canonical key.
    pairs = [(bot_mean[canonical_competitor(str(r["name"]))], r["rating"])
             for _, r in refit.iterrows()
             if canonical_competitor(str(r["name"])) in bot_mean]
    if len(pairs) < 3:
        return {"games": int(refit["games"].sum()), "players": len(pairs),
                "spearman": float("nan"), "refit": refit}
    return {
        "games": int(refit["games"].sum()),
        "players": len(pairs),
        "spearman": _spearman([p[0] for p in pairs], [p[1] for p in pairs]),
        "refit": refit,
    }


def afterlife_copy_source(store: Store) -> pd.DataFrame:
    """Which human's army each AI copy-side fights — the scenario's own table.

    The add-on Lua fixes the pairing (``main_laterlife.lua``):
    ``[2] = {half_owner = 1}`` and ``[4] = {half_owner = 2}`` — side 2 applies
    copies of human side 3 (East) against human side 1 (West), and side 4 the
    reverse.  This reports the rule as a table so the report states the mechanic
    explicitly instead of asserting it in prose.

    Note the AI sides' stored ``faction`` is a random default-era assignment
    made when the side is created, *not* the faction it fights with (measured:
    it does not equal the mirrored human's faction in any of 83 022 games), so
    no per-"AI faction" statistic is meaningful and none is computed.
    """
    return pd.DataFrame([
        {"ai_side": 2, "team": "East", "copies_from_human_side": 3,
         "attacks_human_side": 1, "attacks_team": "West"},
        {"ai_side": 4, "team": "West", "copies_from_human_side": 1,
         "attacks_human_side": 3, "attacks_team": "East"},
    ])


def afterlife_tempo_by_stratum(df: pd.DataFrame) -> pd.DataFrame:
    """Turns played and ending turn, per decision stratum.

    Do Afterlife games end earlier by surrender than by a leader kill?  A large
    gap would mean the surrender stratum is a different population (players who
    quit early), which is exactly the kind of systematic difference the report
    must not hide in a pooled average.
    """
    if df.empty:
        return pd.DataFrame()
    rows = []
    for src in ("surrender", "leader_death"):
        sel = df[df["decision_source"] == src]
        turns = pd.to_numeric(sel["turns_played"], errors="coerce").replace(0, np.nan)
        turns = turns.dropna()
        if turns.empty:
            continue
        rows.append({"stratum": src, "games": len(turns),
                     "mean_turns": float(turns.mean()),
                     "median_turns": float(turns.median()),
                     "p10_turns": float(turns.quantile(0.10)),
                     "p90_turns": float(turns.quantile(0.90))})
    return pd.DataFrame(rows)


def afterlife_ending_trend(df: pd.DataFrame) -> pd.DataFrame:
    """Share of each ending per half-year (does the surrender/leader mix drift?).

    The two strata are decided by different rules; if the *share* of leader-kill
    endings rises over time, the corpus's reconstructed fraction is growing and
    a trend line over the whole corpus would silently mix two regimes.
    """
    if df.empty or "date" not in df.columns:
        return pd.DataFrame()
    d = df.copy()
    d["date"] = d["date"].astype(str)
    m = d["date"].str.slice(0, 7)
    d = d[m.str.fullmatch(r"\d{4}-\d{2}")]
    if d.empty:
        return pd.DataFrame()
    half = ((d["date"].str.slice(5, 7).astype(int) - 1) // 6 + 1).astype(str)
    d["bucket"] = d["date"].str.slice(0, 4) + "-H" + half
    out = []
    for bucket, g in d.groupby("bucket"):
        n = len(g)
        sur = int((g["decision_source"] == "surrender").sum())
        ld = int((g["decision_source"] == "leader_death").sum())
        lo, hi = wilson(ld, n) if n else (float("nan"), float("nan"))
        out.append({"bucket": bucket, "games": n,
                    "surrender": sur, "leader_death": ld,
                    "leader_death_share": ld / n if n else float("nan"),
                    "ci_lo": lo, "ci_hi": hi})
    return pd.DataFrame(out).sort_values("bucket").reset_index(drop=True)


def afterlife_recruit_choices(store: Store, top: int = 15,
                              source: str = "rated") -> pd.DataFrame:
    """Most-recruited unit types across the Afterlife series.

    The recruit command records the unit ``type``; pooling it distinguishes the
    Afterlife unit pool (which is what makes the mod distinct) and surfaces the
    meta's staple units.  Defaults to the *rated* series so a recruit table in
    the rated report is not diluted by casual unrated lobbies.
    """
    con = store.connect()
    kind_filter = ("AND kind = 'afterlife_rated'" if source == "rated"
                   else f"AND COALESCE(NULLIF(kind,''),'') IN {_AFTERLIFE_KINDS}")
    df = con.execute(
        "SELECT recruited_by_side, winner_side, loser_side FROM games "
        f"WHERE decided AND TRY_CAST(decided AS BOOLEAN) {kind_filter}").df()
    con.close()
    import json as _json
    counts: dict[str, int] = {}
    for _, row in df.iterrows():
        raw = row.get("recruited_by_side")
        if not raw:
            continue
        try:
            rec = _json.loads(raw)
        except (ValueError, TypeError):
            continue
        for unit, n in (rec or {}).items():
            short = (unit or "").removeprefix("Afterlife ").strip() or unit
            counts[short] = counts.get(short, 0) + int(n)
    if not counts:
        return pd.DataFrame()
    out = pd.DataFrame([{"unit": u, "recruited": n} for u, n in counts.items()])
    return out.sort_values("recruited", ascending=False).head(top).reset_index(drop=True)


def afterlife_recruit_by_faction(store: Store, per_faction: int = 4,
                                 source: str = "rated") -> pd.DataFrame:
    """Each human faction's staple units (recruits per faction, not pooled).

    Pooling every recruit hides that a faction's signature unit exists: the
    top-15 flat list is dominated by whatever is common to all factions.  Grouping
    by the recruiting human side's faction restores the per-faction picture the
    mod is actually about.
    """
    con = store.connect()
    kind_filter = ("AND g.kind = 'afterlife_rated'" if source == "rated"
                   else f"AND COALESCE(NULLIF(g.kind,''),'') IN {_AFTERLIFE_KINDS}")
    df = con.execute(
        "SELECT g.recruited_by_side, s.faction "
        "FROM games g JOIN sides s ON s.game_file = g.file "
        "WHERE g.decided AND TRY_CAST(g.decided AS BOOLEAN) "
        f"      AND COALESCE(NULLIF(g.kind,''),'') IN {_AFTERLIFE_KINDS} "
        "      AND lower(s.controller) IN ('human','network','human_network') "
        f"      {kind_filter}").df()
    con.close()
    import json as _json
    per: dict[str, dict[str, int]] = {}
    for _, row in df.iterrows():
        fac = row.get("faction")
        if not is_ladder_faction(fac or ""):
            continue
        raw = row.get("recruited_by_side")
        if not raw:
            continue
        try:
            rec = _json.loads(raw)
        except (ValueError, TypeError):
            continue
        bucket = per.setdefault(fac, {})
        for unit, n in (rec or {}).items():
            short = unit.removeprefix("Afterlife ").strip()
            bucket[short] = bucket.get(short, 0) + int(n)
    rows = []
    for fac, bucket in per.items():
        top = sorted(bucket.items(), key=lambda kv: (-kv[1], kv[0]))[:per_faction]
        for rank, (unit, n) in enumerate(top, 1):
            rows.append({"faction": fac, "rank": rank, "unit": unit, "recruited": n})
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values(["faction", "rank"]).reset_index(drop=True)


# The refit leaderboard needs a games gate: a two-game record is noise, and on
# the sample 45 % of competitors had exactly one game.
RATING_MIN_GAMES = 3


def afterlife_summary(store: Store) -> dict:
    """Headline numbers for the Afterlife Rated report."""
    rated = load_afterlife(store, "rated")
    allk = load_afterlife(store, "all")
    empty = pd.DataFrame()
    agree = afterlife_rating_agreement(rated) if not rated.empty \
        else afterlife_rating_agreement(empty)
    return {
        "rated_games": len(rated),
        "all_decided": len(allk),
        "team_balance": afterlife_team_balance(rated) if not rated.empty else empty,
        "seat_balance": afterlife_seat_balance(rated) if not rated.empty else empty,
        "faction_strength": faction_strength(rated) if not rated.empty else empty,
        "faction_ratings": ratings(rated, by="faction") if not rated.empty else empty,
        "matchup_matrix": matchup_matrix(rated) if not rated.empty else {},
        "tempo": tempo(rated) if not rated.empty else {},
        "copy_source": afterlife_copy_source(store),
        "ratings": ratings(rated, by="player", min_games=RATING_MIN_GAMES,
                           canonical_case=True) if not rated.empty else empty,
        "all_ratings": ratings(rated, by="player", min_games=1,
                               canonical_case=True) if not rated.empty else empty,
        "rating_agreement": agree,
        "calibration": afterlife_calibration(rated) if not rated.empty else empty,
        "refit_vs_bot": afterlife_refit_vs_bot(rated) if not rated.empty
        else afterlife_refit_vs_bot(empty),
        "tempo_by_stratum": afterlife_tempo_by_stratum(rated) if not rated.empty
        else empty,
        "ending_trend": afterlife_ending_trend(rated) if not rated.empty else empty,
        "recruits": afterlife_recruit_choices(store, source="rated"),
        "recruits_by_faction": afterlife_recruit_by_faction(store, source="rated"),
        "coverage": afterlife_coverage(store, source="rated"),
        "unknown_factions": afterlife_unknown_factions(store, source="rated"),
    }
