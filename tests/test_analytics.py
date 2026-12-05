"""Analytics: Wilson CI, matchup aggregation, ratings, store round-trip."""

import math

from wesnothstats import analytics
from wesnothstats.models import Game, Side
from wesnothstats.pipeline import date_from_path
from wesnothstats.store import Store


def test_date_from_path_reads_the_archive_day():
    url = "https://replays.wesnoth.org/1.18/2025/03/17/2p__X_Turn_6_(5594).bz2"
    assert date_from_path(url) == "2025-03-17"
    assert date_from_path("var/replays/2025-03-17_2p__X_Turn_6_(5594).bz2") == "2025-03-17"
    assert date_from_path("var/replays/nodate.bz2") == ""


def test_player_rating_chart_is_capped_and_bounded():
    # Hundreds of rows used to produce an 8000+ px image; top_n caps the height.
    import base64
    import io

    import pandas as pd
    from PIL import Image

    from wesnothstats import report
    rows = pd.DataFrame({"name": [f"p{i}" for i in range(300)],
                         "rating": [1500.0] * 300, "games": [5] * 300})
    capped = Image.open(io.BytesIO(base64.b64decode(
        report.ratings_png(rows, "t", top_n=40)))).size[1]
    uncapped = Image.open(io.BytesIO(base64.b64decode(
        report.ratings_png(rows, "t")))).size[1]
    assert capped < uncapped / 4      # the cap really shrinks the image
    assert capped < 1400              # and it is readable, not a giant strip


def test_every_chart_keeps_a_margin():
    # bbox_inches="tight" with the 0.1" default pad left only ~11px (and 8px on
    # the tight side); charts must keep clear white space so nothing looks clipped.
    import base64
    import io

    import numpy as np
    from PIL import Image

    from wesnothstats import report
    figs = [report.hazard_png({"hist": {5: 3, 6: 4, 7: 2}}, "turns")]
    for b64 in figs:
        a = np.asarray(Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB"))
        nz = (a < 250).any(axis=2)
        rows = np.where(nz.any(axis=1))[0]
        cols = np.where(nz.any(axis=0))[0]
        assert min(cols[0], rows[0], a.shape[1] - 1 - cols[-1], a.shape[0] - 1 - rows[-1]) >= 20


def test_trend_returns_none_when_no_dates(tmp_path):
    # Empty dates used to draw one centred dot per faction; the chart must
    # decline rather than render a degenerate line.
    from wesnothstats import report
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead")], "s0")  # date stays ""
    df = analytics.load_decided(store, "all")
    assert report.trend_png(df) is None


def test_wilson_interval_brackets_the_point_estimate():
    lo, hi = analytics.wilson(5, 10)
    assert lo < 0.5 < hi
    assert lo >= 0 and hi <= 1
    # Degenerate cases do not raise.
    assert all(math.isnan(v) for v in analytics.wilson(0, 0))


def _game(file, wf, lf, source="surrender"):
    g = Game(file=file, decided=True, decision_source=source,
             decision_confidence="exact", decision_reason=source,
             winner_side=1, loser_side=2)
    g.sides = [Side(number=1, faction=wf, player="W"), Side(number=2, faction=lf, player="L")]
    return g


def test_store_round_trip(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead"), _game("b", "Undead", "Drakes")], "s0")
    df = analytics.load_decided(store, "all")
    assert len(df) == 2
    assert set(df["winner_faction"]) == {"Drakes", "Undead"}


def test_redecide_is_idempotent_by_file(tmp_path):
    # The store is append-only, but a resumed/repeated `decide` must not
    # double-count games: every read collapses duplicate `file` rows.
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead")], "run-1")
    store.append([_game("a", "Drakes", "Undead"), _game("b", "Undead", "Drakes")], "run-2")
    # The second run's shard is newer, so "a" is taken from run-2 and "b" added.
    assert len(analytics.load_decided(store, "all")) == 2
    assert store.summary()["games"] == 2
    con = store.connect()
    assert con.execute("SELECT COUNT(*) FROM sides").fetchone()[0] == 4
    con.close()


def test_matchup_matrix_aggregates_both_seat_orders(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead"), _game("b", "Undead", "Drakes")], "s0")
    df = analytics.load_decided(store, "all")
    mm = analytics.matchup_matrix(df)
    # One win per faction per direction: P(Drakes beats Undead) == 0.5.
    assert mm["p"].loc["Drakes", "Undead"] == 0.5
    assert mm["n"].loc["Drakes", "Undead"] == 2


def test_faction_strength_counts_both_sides(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead")], "s0")
    df = analytics.load_decided(store, "all")
    fs = analytics.faction_strength(df).set_index("faction")
    assert fs.loc["Drakes", "win_rate"] == 1.0
    assert fs.loc["Undead", "win_rate"] == 0.0


def test_ratings_are_ordered_by_wins(tmp_path):
    store = Store(tmp_path / "store")
    games = [_game(f"g{i}", "Drakes", "Undead") for i in range(5)]
    games += [_game(f"h{i}", "Undead", "Drakes") for i in range(1)]
    store.append(games, "s0")
    df = analytics.load_decided(store, "all")
    r = analytics.ratings(df, by="faction").set_index("name")
    assert r.loc["Drakes", "rating"] > r.loc["Undead", "rating"]
    assert all(v >= 0 for v in r["rating"])


def test_an_undefeated_short_record_does_not_top_the_board():
    # The reported bug: an undefeated 3-game player was ranked #1 (2521) above a
    # 1207-game veteran (1983).  With a perfect record the Bradley-Terry MLE does
    # not exist — the likelihood is monotone and the strength runs to infinity —
    # so an unpenalised fit is meaningless.  The MAP/ridge fit must shrink a
    # thin 3-0 record toward the field and let the well-sampled veteran lead.
    pairs = [("veteran", f"b{i}") for i in range(60)]
    pairs += [("b0", "veteran"), ("b1", "veteran")]        # 60-2 over many foes
    pairs += [("newcomer", "b2"), ("newcomer", "b3"), ("newcomer", "b4")]  # 3-0
    ratings, se = analytics._ratings_from_pairs(pairs)
    assert ratings["veteran"] > ratings["newcomer"], ratings
    # And the thin record must carry a visibly wider interval than the veteran.
    assert se["newcomer"] > se["veteran"], se


def test_bt_fit_converges_where_the_old_mm_loop_did_not():
    # The old MM loop was still drifting after 3000 iterations (max|step| 1.7e-5
    # against a 1e-9 tolerance).  The Newton fit must actually converge, and the
    # standard error must fall as evidence grows.
    pairs = [(f"a{i}", f"b{i}") for i in range(30)] + [("a0", "b1"), ("b0", "a1")]
    _, se_small = analytics._ratings_from_pairs(pairs)
    pairs_big = pairs * 10
    _, se_big = analytics._ratings_from_pairs(pairs_big)
    assert se_big["a0"] < se_small["a0"]


def test_ratings_carry_a_standard_error_and_interval(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_game(f"g{i}", "Drakes", "Undead") for i in range(4)], "s0")
    df = analytics.load_decided(store, "all")
    r = analytics.ratings(df, by="faction")
    assert "se" in r.columns and "ci_lo" in r.columns and "ci_hi" in r.columns
    assert (r["ci_lo"] <= r["rating"]).all()
    assert (r["ci_hi"] >= r["rating"]).all()
    assert (r["se"] > 0).all()


def test_stratum_filter_isolates_reconstructions(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead", "surrender"),
                  _game("b", "Drakes", "Undead", "leader_death")], "s0")
    assert len(analytics.load_decided(store, "surrender")) == 1
    assert len(analytics.load_decided(store, "leader_death")) == 1
    assert len(analytics.load_decided(store, "all")) == 2


def test_ratings_bootstrap_ci_brackets_the_point_estimate(tmp_path):
    # The percentile CI must bracket the rating; a percentile on the wrong side
    # makes a plotting xerr negative (and crashed the report's errorbar).
    store = Store(tmp_path / "store")
    games = [_game(f"g{i}", "Drakes", "Undead") for i in range(3)]
    games += [_game(f"h{i}", "Undead", "Drakes") for i in range(2)]
    store.append(games, "s0")
    df = analytics.load_decided(store, "all")
    r = analytics.ratings(df, by="faction", bootstrap=50)
    assert (r["ci_lo"] <= r["rating"]).all()
    assert (r["ci_hi"] >= r["rating"]).all()


def test_load_decided_is_deterministic(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead"), _game("b", "Undead", "Drakes")], "s0")
    a = analytics.load_decided(store, "all")["file"].tolist()
    b = analytics.load_decided(store, "all")["file"].tolist()
    assert a == b


def test_non_ladder_factions_are_excluded_from_faction_stats(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead"),
                  _game("b", "barbarians", "Balanced Rebels")], "s0")
    df = analytics.load_decided(store, "all")
    assert set(analytics.faction_strength(df)["faction"]) == {"Drakes", "Undead"}
    assert set(analytics.ratings(df, by="faction")["name"]) == {"Drakes", "Undead"}
    mm = analytics.matchup_matrix(df)
    assert "barbarians" not in mm["p"].index and "Balanced Rebels" not in mm["p"].index


def test_coverage_lists_reasons(tmp_path):
    store = Store(tmp_path / "store")
    g = _game("a", "Drakes", "Undead")
    g2 = Game(file="b", decided=False, decision_reason="dropped")
    g2.sides = [Side(number=1), Side(number=2)]
    store.append([g, g2], "s0")
    cov = analytics.coverage(store).set_index("decision_reason")
    assert cov.loc["dropped", "n"] == 1
    assert cov.loc["surrender", "n"] == 1


def test_stratum_compare_reports_both_strata(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead", "surrender"),
                  _game("b", "Undead", "Drakes", "leader_death")], "s0")
    comp = analytics.stratum_compare(store)
    assert comp["surrender"]["games"] == 1
    assert comp["leader_death"]["games"] == 1


def test_report_compare_section_is_opt_in(tmp_path):
    from wesnothstats import report
    store = Store(tmp_path / "store")
    store.append([_game("a", "Drakes", "Undead", "surrender"),
                  _game("b", "Undead", "Drakes", "leader_death")], "s0")
    plain = report.build_report(store, tmp_path / "r1").read_text()
    assert "Stratum comparison" not in plain
    with_cmp = report.build_report(store, tmp_path / "r2", compare=True).read_text()
    assert "Stratum comparison" in with_cmp
    assert "surrender</code> n = <b>1</b>" in with_cmp
    assert "leader_death</code> n = <b>1</b>" in with_cmp


def test_cjk_handle_detection():
    import pandas as pd
    from wesnothstats import report
    latin = pd.DataFrame({"winner_player": ["Alice", "Bob"]})
    assert not report._has_cjk(latin)
    cjk = pd.DataFrame({"loser_player": ["默认AI（RCA） 1"]})
    assert report._has_cjk(cjk)
    hangul = pd.DataFrame({"winner_player": ["플레이어"]})
    assert report._has_cjk(hangul)
    assert not report._has_cjk(pd.DataFrame())


def test_report_warns_when_cjk_names_have_no_cjk_font(tmp_path, monkeypatch):
    # The renderer used to fall back to tofu silently on a machine without a CJK
    # font; the report must now say so (and stay silent when a font exists).
    from wesnothstats import report
    store = Store(tmp_path / "store")
    g = _game("a", "Drakes", "Undead")
    g.winner_player, g.loser_player = "默认AI（RCA） 1", "Bob"
    store.append([g], "s0")

    monkeypatch.setattr(report, "_configure_fonts", lambda: None)
    warned = report.build_report(store, tmp_path / "r1").read_text()
    assert "No CJK-capable font found" in warned

    monkeypatch.setattr(report, "_configure_fonts", lambda: "Noto Sans SC")
    clean = report.build_report(store, tmp_path / "r2").read_text()
    assert "No CJK-capable font found" not in clean
