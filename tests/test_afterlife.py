"""Afterlife Rated (AfterBot) — classification, the 2v2 decision rule, analytics.

The corpus is a 2v2 with the host bot holding the two computer sides, so the
ladder rule (exactly two played sides) cannot decide it.  These tests pin the
route, the rule, the AfterBot protocol fields and the store/report plumbing.
"""

from wesnothstats import analytics
from wesnothstats.decide import decide_text
from wesnothstats.models import (
    CONF_EXACT,
    CONF_HIGH,
    KIND_AFTERLIFE,
    KIND_AFTERLIFE_RATED,
    KIND_LADDER,
    KIND_OTHER,
    REASON_AMBIGUOUS_SURRENDER,
    REASON_DROPPED,
    REASON_NO_END,
    REASON_NOT_LADDER,
    SOURCE_LEADER_DEATH,
    SOURCE_SURRENDER,
)
from wesnothstats.store import Store

# Two human sides (West 1 / East 3) and the host bot holding sides 2/4.
SIDES = """
[side] side=1 current_player=Alice controller=human faction="Afterlife Loyalists" type="Afterlife Swordsman" team_name=West [/side]
[side] side=2 current_player=AfterBot controller=ai faction="Afterlife Rebels" type="Afterlife Red Mage" team_name=East [/side]
[side] side=3 current_player=Bob controller=human faction="Afterlife Undead" type="Afterlife Deathblade" team_name=East [/side]
[side] side=4 current_player=AfterBot controller=ai faction="Afterlife Drakes" type="Afterlife Fire Drake" team_name=West [/side]
"""


def replay(body="", *, title="Afterlife Rated #123!", sides=SIDES,
           ratings=None, report=True):
    mp = f'[multiplayer] mp_era="Afterlife_era_default" mp_scenario="afterlife_random" ' \
         f'scenario="{title}" [/multiplayer]'
    speaks = ""
    if ratings is not None:
        lines = "\n".join(f"{k}: {v}" for k, v in ratings.items())
        speaks += ('[command] from_side=server '
                   f'[speak] id="AfterBot" message="Ratings:\n{lines}" [/speak] [/command]\n')
    if report:
        speaks += ('[command] from_side=server '
                   '[speak] id="AfterBot" message="Winners: don\'t forget to report '
                   "typing '/m AfterBot won 123' in the chat.\" [/speak] [/command]\n")
    return (f'{mp}\n[scenario]\n{sides}\n[/scenario]\n'
            f'[replay]\n{speaks}{body}\n[/replay]\n')


def test_rated_game_is_classified_and_report_line_parsed():
    g = decide_text(replay(body="[command] from_side=1 [move] x=1 y=1 turn=5 [/move] [/command]"))
    assert g.kind == KIND_AFTERLIFE_RATED
    assert g.rated and g.game_id == "123"
    assert "/m AfterBot won 123" in g.report_request


def test_unrated_afterlife_is_recoded_not_rated():
    g = decide_text(replay(title="Afterlife UnRated. Half time limit."))
    assert g.kind == KIND_AFTERLIFE
    assert not g.rated


def test_surrender_message_is_exact_and_wins_the_other_human():
    body = ('[command] from_side=server '
            '[speak] id="server" message="Bob has surrendered." [/speak] [/command]\n'
            '[command] from_side=3 [surrender] side_number=2 [/surrender] [/command]')
    g = decide_text(replay(body=body))
    assert g.decided and g.decision_source == SOURCE_SURRENDER
    assert g.decision_confidence == CONF_EXACT
    assert g.loser_side == 3 and g.winner_side == 1
    assert g.winner_player == "Alice" and g.loser_player == "Bob"


def test_surrender_command_only_maps_0based_human_slot():
    body = '[command] from_side=3 [surrender] side_number=2 [/surrender] [/command]'
    g = decide_text(replay(body=body))
    assert g.decided and g.loser_side == 3
    assert g.end["side_number_mapping"] == "0-based"


def test_surrender_signals_disagreeing_is_quarantined():
    # message names Bob (side 3) but the command maps to side 1.
    body = ('[command] from_side=1 [surrender] side_number=0 [/surrender] [/command]\n'
            '[command] from_side=server '
            '[speak] id="server" message="Bob has surrendered." [/speak] [/command]')
    g = decide_text(replay(body=body))
    assert not g.decided and g.decision_reason == REASON_AMBIGUOUS_SURRENDER


def test_leader_death_defender_decides():
    body = '[command] from_side=1 [attack] attacker_type="Afterlife Dark Adept" ' \
           'defender_type="Afterlife Deathblade" [/attack] [/command]'
    g = decide_text(replay(body=body))
    assert g.decided and g.decision_source == SOURCE_LEADER_DEATH
    assert g.decision_confidence == CONF_HIGH
    assert g.loser_side == 3 and g.winner_side == 1
    assert g.end["victim_role"] == "defender"


def test_attacker_firststrike_without_event_declines():
    # A human leader was the *attacker* in the terminal combat.  That alone does
    # not say the human died: the copy-sides share the opponent's unit types, so
    # a copy of the same type could be the one that fell.  Measured against the
    # scenario's own [leaderkill], this inference is wrong ~62 % of the time, so
    # without the event the rule declines rather than guesses.
    body = '[command] from_side=1 [attack] attacker_type="Afterlife Swordsman" ' \
           'defender_type="Afterlife Revenant" [/attack] [/command]'
    g = decide_text(replay(body=body))
    assert not g.decided
    assert g.end.get("declined") == "attacker_first_strike_unconfirmed"


def test_leaderkill_event_names_the_dead_side():
    # The scenario's own signal: [command] > [input] > [leaderkill] leader_side.
    # Here the *attacker's* leader type was the Swordsman, but the event says
    # side 3 (whose leader is the Deathblade) died -- the copy-side case the
    # shape-based rule gets wrong.
    body = ('[command] from_side=1 [attack] attacker_type="Afterlife Swordsman" '
            'defender_type="Afterlife Deathblade" [/attack] [/command]\n'
            '[command] from_side=2 [input] [leaderkill] leader_side=3 [/leaderkill] [/input] [/command]')
    g = decide_text(replay(body=body))
    assert g.decided and g.decision_source == SOURCE_LEADER_DEATH
    assert g.decision_confidence == CONF_HIGH
    assert g.loser_side == 3 and g.winner_side == 1
    assert g.end["terminal_kind"] == "event" and g.end["leaderkill"] is True


def test_leaderkill_event_overrides_the_firststrike_guess():
    # Decision says the human leader (attacker) died; the event says the
    # opponent's copy-drake died.  The event wins -- that is the whole point.
    body = ('[command] from_side=1 [attack] attacker_type="Afterlife Swordsman" '
            'defender_type="Afterlife Revenant" [/attack] [/command]\n'
            '[command] from_side=4 [input] [leaderkill] leader_side=3 [/leaderkill] [/input] [/command]')
    g = decide_text(replay(body=body))
    assert g.decided and g.loser_side == 3


def test_leaderkill_before_a_human_departure_is_discarded():
    # A human left before the killing blow; the rest was not the same
    # human-vs-human sequence, so the kill is discarded (non_human_loss).
    body = ('[command] from_side=server '
            '[speak] id="server" message="Bob has left the game." [/speak] [/command]\n'
            '[command] from_side=2 [input] [leaderkill] leader_side=3 [/leaderkill] [/input] [/command]')
    g = decide_text(replay(body=body))
    assert not g.decided and g.decision_reason == "non_human_loss"


def test_activity_after_the_hit_declines():
    # A real action after the last attack means the game continued, so the hit
    # was not the killing blow and the rule must not guess.
    body = ('[command] from_side=1 [attack] attacker_type="Afterlife Dark Adept" '
            'defender_type="Afterlife Deathblade" [/attack] [/command]\n'
            '[command] from_side=3 [move] x=2 y=2 turn=6 [/move] [/command]')
    g = decide_text(replay(body=body))
    assert not g.decided
    assert g.end.get("declined") == "activity_after_hit"


def test_two_human_leaders_in_terminal_combat_is_ambiguous():
    body = '[command] from_side=1 [attack] attacker_type="Afterlife Swordsman" ' \
           'defender_type="Afterlife Deathblade" [/attack] [/command]\n' \
           '[command] from_side=3 [end_turn] next_player_number=4 [/end_turn] [/command]'
    # Both leaders fought and a real action followed -> no decisive kill.
    g = decide_text(replay(body=body))
    assert not g.decided


def test_ladder_game_is_not_routed_to_afterlife():
    # A 1v1 ladder replay must keep the ladder kind and the ladder rule.
    ladder = ('[multiplayer] mp_era="ladder_era" [/multiplayer]\n'
              '[scenario]\n'
              '[side] side=1 current_player=Alice controller=human faction="Ladder Loyalists" '
              'type=L_Swordsman [/side]\n'
              '[side] side=2 current_player=Bob controller=human faction="Ladder Undead" '
              'type=L_Deathblade [/side]\n[/scenario]\n'
              '[replay]\n[command] from_side=server '
              '[speak] id="server" message="Bob has surrendered." [/speak] [/command]\n[/replay]\n')
    g = decide_text(ladder)
    assert g.kind == KIND_LADDER
    assert g.decided and g.decision_source == SOURCE_SURRENDER


def test_ratings_and_rating_join_are_case_insensitive():
    body = '[command] from_side=server ' \
           '[speak] id="server" message="Bob has surrendered." [/speak] [/command]\n' \
           '[command] from_side=3 [surrender] side_number=2 [/surrender] [/command]'
    g = decide_text(replay(body=body, ratings={"alice": 1510, "bob": 1470}))
    assert g.ratings == {"alice": 1510, "bob": 1470}
    assert g.winner_rating == 1510 and g.loser_rating == 1470


def test_drop_keeps_a_reason():
    body = '[command] from_side=server ' \
           '[speak] id="server" message="Bob has left the game." [/speak] [/command]'
    g = decide_text(replay(body=body))
    assert not g.decided and g.decision_reason == REASON_DROPPED


def test_no_end_when_nothing_terminal_happens():
    body = '[command] from_side=1 [move] x=1 y=1 turn=4 [/move] [/command]'
    g = decide_text(replay(body=body))
    assert not g.decided and g.decision_reason == REASON_NO_END


# --------------------------------------------------------------------------
# Analytics
# --------------------------------------------------------------------------

def _store_game(file, *, winner="1", loser="3", wrating=None, lrating=None,
                wt="West", lt="East", kind=KIND_AFTERLIFE_RATED, source="surrender"):
    from wesnothstats.models import Game, Side
    g = Game(file=file, kind=kind, decided=True, decision_source=source,
             decision_confidence="exact", decision_reason=source,
             winner_side=1 if winner == "1" else 3,
             loser_side=3 if loser == "3" else 1,
             winner_player="W", loser_player="L",
             winner_rating=wrating, loser_rating=lrating, date="2025-01-01")
    g.sides = [
        Side(number=1, player="W", faction="Loyalists", team_name=wt, controller="human"),
        Side(number=2, player="AfterBot", faction="Drakes", team_name="East", controller="ai"),
        Side(number=3, player="L", faction="Undead", team_name=lt, controller="human"),
        Side(number=4, player="AfterBot", faction="Rebels", team_name="West", controller="ai"),
    ]
    return g


def test_store_round_trip_carries_afterlife_fields(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_store_game("a", wrating=1600, lrating=1400)], "s0")
    df = analytics.load_afterlife(store, "rated")
    assert len(df) == 1
    assert int(df.iloc[0]["winner_rating"]) == 1600
    # The ladder view must not see an Afterlife game.
    assert analytics.load_decided(store, "all").empty


def test_afterlife_rating_agreement_scores_the_bot(tmp_path):
    store = Store(tmp_path / "store")
    # Winner is higher-rated in 3 of 4 games.
    games = [_store_game("a", wrating=1600, lrating=1400),
             _store_game("b", wrating=1550, lrating=1450),
             _store_game("c", wrating=1500, lrating=1500),
             _store_game("d", wrating=1400, lrating=1600)]
    store.append(games, "s0")
    df = analytics.load_afterlife(store, "rated")
    ag = analytics.afterlife_rating_agreement(df)
    assert ag["games"] == 4
    assert 0.0 <= ag["hit_rate"] <= 1.0
    assert 0.0 <= ag["brier"] <= 1.0


def test_afterlife_team_balance(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_store_game("a", wt="West", lt="East"),
                  _store_game("b", wt="West", lt="East")], "s0")
    df = analytics.load_afterlife(store, "rated")
    tb = analytics.afterlife_team_balance(df).set_index("team")
    assert tb.loc["West", "win_rate"] == 1.0
    assert tb.loc["East", "win_rate"] == 0.0


def test_unrated_games_excluded_from_rated_view(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_store_game("a", kind=KIND_AFTERLIFE_RATED),
                  _store_game("b", kind=KIND_AFTERLIFE)], "s0")
    assert len(analytics.load_afterlife(store, "rated")) == 1
    assert len(analytics.load_afterlife(store, "all")) == 2


def test_ladder_report_never_contains_afterlife(tmp_path):
    # The two corpora are different games with different rules: the ladder
    # report must be exactly the ladder report, even when the store also holds
    # Afterlife games.  Afterlife is its own file.
    from wesnothstats import report
    store = Store(tmp_path / "store")
    store.append([_store_game("a", kind=KIND_LADDER, winner="1", loser="3"),
                  _store_game("b", wrating=1600, lrating=1400)], "s0")
    ladder = report.build_report(store, tmp_path / "r1").read_text()
    assert "Afterlife Rated" not in ladder
    assert "AfterBot" not in ladder


def test_afterlife_report_is_a_separate_file(tmp_path):
    # `wstats report --afterlife` writes afterlife.html with the AfterLife
    # analytics; the ladder index.html is not the vehicle for them.
    from wesnothstats import report
    store = Store(tmp_path / "store")
    store.append([_store_game("a", wrating=1600, lrating=1400)], "s0")
    path = report.build_afterlife_report(store, tmp_path / "out")
    assert path.name == "afterlife.html"
    html = path.read_text()
    assert "Afterlife Rated" in html
    assert "AfterBot" in html
    assert "Team &amp; seat balance" in html
    assert "calibration" in html.lower()
    # The ladder index.html is not written by the Afterlife builder.
    assert not (tmp_path / "out" / "index.html").exists()


def test_afterlife_report_has_the_ladder_headline_analytics(tmp_path):
    # The Afterlife corpus is a 1v1 between two humans, so the ladder report's
    # headline analytics are meaningful on it too.  This pins that the Afterlife
    # report carries all of them — previously it had only win-rate bars, the
    # lollipop ratings and a two-bar tempo, and read as an unfinished page next
    # to the ladder report.
    from wesnothstats import report
    store = Store(tmp_path / "store")
    store.append([_store_game("a", wrating=1600, lrating=1400),
                  _store_game("b", wrating=1500, lrating=1500)], "s0")
    body = report.build_afterlife_report(store, tmp_path / "out").read_text()
    for heading in ("Faction ratings (Bradley–Terry refit)",
                    "Matchup matrix",
                    "Faction win rate over time",
                    "Turns played"):
        assert heading in body, heading


def test_afterlife_summary_carries_the_parity_analytics(tmp_path):
    from wesnothstats.models import Game, Side
    store = Store(tmp_path / "store")

    def g(file, wf, lf):
        gg = Game(file=file, kind=KIND_AFTERLIFE_RATED, decided=True,
                  decision_source="surrender", decision_confidence="exact",
                  decision_reason="surrender", winner_side=1, loser_side=3,
                  winner_player="W", loser_player="L", date="2025-03-03",
                  turns_played=18)
        gg.sides = [Side(number=1, player="W", faction=wf, team_name="West"),
                    Side(number=3, player="L", faction=lf, team_name="East")]
        return gg

    store.append([g("1", "Drakes", "Undead"), g("2", "Undead", "Drakes")], "s0")
    sm = analytics.afterlife_summary(store)
    assert not sm["faction_ratings"].empty
    assert sm["matchup_matrix"]["p"].loc["Drakes", "Undead"] == 0.5
    assert sm["tempo"]["hist"]


def test_afterlife_matchup_heatmap_uses_its_own_palette(tmp_path):
    # Visual style is provenance: the Afterlife matchup figure must not be the
    # ladder's RdBu_r grid, or a reader cannot tell the two corpora apart.
    import base64
    import io

    import numpy as np
    import pandas as pd
    from PIL import Image

    from wesnothstats import report
    facs = ["Drakes", "Undead", "Rebels"]
    p = pd.DataFrame(np.full((3, 3), 0.5), index=facs, columns=facs)
    n = pd.DataFrame(np.full((3, 3), 100), index=facs, columns=facs)
    mm = {"p": p, "n": n, "lo": p, "hi": p}
    ladder = np.asarray(Image.open(io.BytesIO(base64.b64decode(
        report.heatmap_png(mm)))).convert("RGB"))
    after = np.asarray(Image.open(io.BytesIO(base64.b64decode(
        report.heatmap_png(mm, cmap=report._AL_COLOR_MATCHUP)))).convert("RGB"))
    # A 0.5 cell is the neutral midpoint of RdBu_r (near-white) but a strong
    # colour on the warm/purple map, so the two canvases must differ.
    assert ladder.shape == after.shape
    assert not np.array_equal(ladder, after)


def test_afterlife_coverage_is_scoped_to_afterlife(tmp_path):
    # The Afterlife funnel must not carry ladder rows.
    store = Store(tmp_path / "store")
    store.append([_store_game("a", kind=KIND_LADDER),
                  _store_game("b", kind=KIND_AFTERLIFE_RATED)], "s0")
    cov = analytics.afterlife_coverage(store)
    assert list(cov["kind"].unique()) == [KIND_AFTERLIFE_RATED]


def test_afterlife_ratings_exclude_one_game_competitors(tmp_path):
    # min_games was 1 (a no-op): 45 % of the sample topped the board on one game.
    from wesnothstats.models import Game, Side
    store = Store(tmp_path / "store")

    def g(file, winner, loser):
        gg = Game(file=file, kind=KIND_AFTERLIFE_RATED, decided=True,
                  decision_source="surrender", decision_confidence="exact",
                  decision_reason="surrender", winner_side=1, loser_side=3,
                  winner_player=winner, loser_player=loser, date="2025-01-01")
        gg.sides = [Side(number=1, player=winner, faction="Loyalists", team_name="West"),
                    Side(number=3, player=loser, faction="Undead", team_name="East")]
        return gg

    # Four disjoint 1-game competitors: none reaches the games gate.
    store.append([g("1", "a", "b"), g("2", "c", "d")], "s0")
    sm = analytics.afterlife_summary(store)
    assert sm["ratings"].empty                # gated table is empty ...
    assert len(sm["all_ratings"]) == 4        # ... the diagnostic view is not


def test_copy_source_table_states_the_scenario_pairing():
    # The AI sides are the *opponent's* army brought to you. The add-on Lua
    # fixes this (main_laterlife.lua): side 2 copies human side 3 (East) and
    # attacks side 1 (West); side 4 the reverse. It is not a 2v2 team-mate.
    table = analytics.afterlife_copy_source(Store.__new__(Store))
    got = table.set_index("ai_side")
    assert got.loc[2, "copies_from_human_side"] == 3
    assert got.loc[2, "attacks_human_side"] == 1
    assert got.loc[2, "attacks_team"] == "West"
    assert got.loc[4, "copies_from_human_side"] == 1
    assert got.loc[4, "attacks_human_side"] == 3
    assert got.loc[4, "attacks_team"] == "East"


def test_rating_names_are_case_folded_when_asked(tmp_path):
    # "Cremember" and "cremember" are one person; a case-sensitive fit splits them.
    from wesnothstats.models import Game, Side
    store = Store(tmp_path / "store")

    def g(file, w, loser_name):
        gg = Game(file=file, kind=KIND_AFTERLIFE_RATED, decided=True,
                  decision_source="surrender", decision_confidence="exact",
                  decision_reason="surrender", winner_side=1, loser_side=3,
                  winner_player=w, loser_player=loser_name, date="2025-01-01")
        gg.sides = [Side(number=1, player=w, faction="Loyalists", team_name="West"),
                    Side(number=3, player=loser_name, faction="Undead", team_name="East")]
        return gg

    store.append([g("1", "Cremember", "Other"), g("2", "cremember", "Other2")], "s0")
    df = analytics.load_afterlife(store, "rated")
    folded = analytics.ratings(df, by="player", canonical_case=True)
    assert len(folded[folded["name"].str.casefold() == "cremember"]) == 1
    raw = analytics.ratings(df, by="player", canonical_case=False)
    assert len(raw[raw["name"].str.casefold() == "cremember"]) == 2


def test_out_of_scope_era_is_not_counted_as_ladder():
    # The archive's day index occasionally mislabels a file: metadata says
    # "Afterlife Rated #<n>!" but the served body is some other era.  Such a
    # body must not be decided as a ladder result — "not Afterlife" is not the
    # same claim as "is ladder".  A present, out-of-scope era diverts to `other`.
    body = ('[multiplayer] mp_era="Ageless Era" [/multiplayer]\n'
            '[scenario]\n'
            '[side] side=1 current_player=Alice controller=human faction="Loyalists" '
            'type=Swordsman [/side]\n'
            '[side] side=2 current_player=Bob controller=human faction="Undead" '
            'type=Deathblade [/side]\n[/scenario]\n'
            '[replay]\n[command] from_side=server '
            '[speak] id="server" message="Bob has surrendered." [/speak] [/command]\n[/replay]\n')
    g = decide_text(body)
    assert g.kind == KIND_OTHER
    assert not g.decided and g.decision_reason == REASON_NOT_LADDER


def test_ladder_era_still_classifies_as_ladder():
    body = ('[multiplayer] mp_era="ladder_era" [/multiplayer]\n'
            '[scenario]\n'
            '[side] side=1 current_player=Alice controller=human faction="Ladder Loyalists" '
            'type=L_Swordsman [/side]\n'
            '[side] side=2 current_player=Bob controller=human faction="Ladder Undead" '
            'type=L_Deathblade [/side]\n[/scenario]\n'
            '[replay]\n[command] from_side=server '
            '[speak] id="server" message="Bob has surrendered." [/speak] [/command]\n[/replay]\n')
    g = decide_text(body)
    assert g.kind == KIND_LADDER
    assert g.decided and g.decision_source == SOURCE_SURRENDER


def test_afterlife_faction_prefix_is_stripped():
    # The mod prefixes the faction with the era name; the base faction is what
    # the faction analytics understand ("Afterlife Undead" -> "Undead").
    g = decide_text(replay(body="[command] from_side=1 [move] x=1 y=1 [/move] [/command]"))
    assert g.side(1).faction == "Loyalists"
    assert g.side(3).faction == "Undead"


def test_afterlife_faction_strength_is_populated(tmp_path):
    store = Store(tmp_path / "store")
    store.append([_store_game("a")], "s0")
    df = analytics.load_afterlife(store, "rated")
    fs = analytics.faction_strength(df)
    assert not fs.empty
    assert set(fs["faction"]) <= analytics.LADDER_FACTIONS
