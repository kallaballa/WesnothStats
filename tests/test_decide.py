"""The decision rules (plan §7), exercised on synthetic replay fragments."""

from wesnothstats.decide import decide_text
from wesnothstats.models import (
    CONF_EXACT,
    CONF_HIGH,
    REASON_AMBIGUOUS_SURRENDER,
    REASON_DROPPED,
    REASON_MULTI_SIDE,
    REASON_NO_END,
    REASON_NO_PLAY,
    REASON_NON_HUMAN_LOSS,
    SOURCE_LEADER_DEATH,
    SOURCE_SURRENDER,
)

TWO_SIDES = """
[side] side=1 current_player=Alice controller=human faction="Ladder Loyalists" type=L_Swordsman [/side]
[side] side=2 current_player=Bob   controller=human faction="Ladder Undead"    type=L_Deathblade [/side]
"""


def replay(sides=TWO_SIDES, body="", *, era=""):
    return f'[scenario]\n{sides}\n[/scenario]\n{era}\n[replay]\n{body}\n[/replay]\n'


LEADER_ERA = """
[era]
 [multiplayer_side] id="Ladder Loyalists" name=Loyalists leader="L_Swordsman,L_Lieutenant" [/multiplayer_side]
 [multiplayer_side] id="Ladder Undead"    name=Undead    leader="L_Deathblade,L_Revenant" [/multiplayer_side]
[/era]
"""


# A start-of-scenario replay stores its live side state in
# [carryover_sides_start]; [scenario]/[side].type is the stale lobby type.  In
# this fragment the two disagree (side 1 declares L_Swordsman but *is*
# L_Deathblade), so a leader-type match must use the carryover leader or the
# victim is wrong.  See wesnothstats.parse.carryover_leaders.
def replay_carryover(declared, carry, body):
    sides = "\n".join(
        f"[side] side={n} current_player={pl} controller=human type={typ} [/side]"
        for n, pl, typ in declared)
    carry_sides = "\n".join(
        f'[side] add="no" current_player={pl} [unit] type={typ} canrecruit="yes" [/unit] [/side]'
        for pl, typ in carry)
    return (f'[scenario]\n{sides}\n[/scenario]\n'
            f'[carryover_sides_start]\n{carry_sides}\n[/carryover_sides_start]\n'
            f'[replay]\n{body}\n[/replay]\n')


def test_surrender_by_server_message_is_exact():
    body = '[command] from_side=server [speak] id="server" message="Bob has surrendered." [/speak] [/command]'
    g = decide_text(replay(body=body))
    assert g.decided and g.decision_source == SOURCE_SURRENDER
    assert g.decision_confidence == CONF_EXACT
    assert g.loser_side == 2 and g.winner_side == 1


def test_surrender_by_command_only_is_exact():
    body = '[command] from_side=2 [surrender] side_number=1 [/surrender] [/command]'
    g = decide_text(replay(body=body))
    assert g.decided and g.decision_source == SOURCE_SURRENDER
    assert g.loser_side == 2


def test_surrender_signals_agreeing_both_is_exact():
    body = ('[command] from_side=2 [surrender] side_number=1 [/surrender] [/command]\n'
            '[command] from_side=server [speak] id="server" message="Bob has surrendered." [/speak] [/command]')
    g = decide_text(replay(body=body))
    assert g.decided and g.loser_side == 2
    assert g.end["agreeing_signals"] == "both"


def test_surrender_signals_disagreeing_is_quarantined():
    # message names Bob (side 2) but the command maps to side 1.
    body = ('[command] from_side=1 [surrender] side_number=0 [/surrender] [/command]\n'
            '[command] from_side=server [speak] id="server" message="Bob has surrendered." [/speak] [/command]')
    g = decide_text(replay(body=body))
    assert not g.decided
    assert g.decision_reason == REASON_AMBIGUOUS_SURRENDER


def test_leader_death_terminal_attack_defender():
    body = '[command] from_side=1 [attack] attacker_type=L_Fencer defender_type=L_Deathblade [/attack] [/command]'
    g = decide_text(replay(body=body))
    assert g.decided and g.decision_source == SOURCE_LEADER_DEATH
    assert g.decision_confidence == CONF_HIGH
    assert g.loser_side == 2 and g.winner_side == 1


def test_leader_death_via_era_leader_map_when_faction_custom():
    sides = """
    [side] side=1 current_player=Alice controller=human faction="Custom" type=L_Swordsman [/side]
    [side] side=2 current_player=Bob   controller=human faction="Custom" type=L_Revenant [/side]
    """
    body = '[command] from_side=1 [attack] attacker_type=L_Fencer defender_type=L_Revenant [/attack] [/command]'
    g = decide_text(replay(sides=sides, era=LEADER_ERA, body=body))
    assert g.decided and g.loser_side == 2
    assert g.side(1).faction == "Loyalists" and g.side(2).faction == "Undead"


def test_two_leaders_in_terminal_combat_is_ambiguous():
    body = '[command] from_side=1 [attack] attacker_type=L_Swordsman defender_type=L_Deathblade [/attack] [/command]'
    g = decide_text(replay(body=body))
    assert not g.decided
    assert g.decision_reason == REASON_NO_END
    assert g.end.get("victim_role") == "both_leaders"


def test_ignorable_trailing_commands_are_skipped():
    body = ('[command] from_side=1 [attack] attacker_type=L_Fencer defender_type=L_Deathblade [/attack] [/command]\n'
            '[command] from_side=server [random_seed] new_seed=abc [/random_seed] [/command]\n'
            '[command] from_side=server [countdown_update] time=1 [/countdown_update] [/command]')
    g = decide_text(replay(body=body))
    assert g.decided and g.loser_side == 2


def test_leader_death_survives_trailing_chat_and_choice():
    # The winning blow is routinely followed by "gg"/host chat and by
    # [choose]'s random resolution (observed in 2026-10-04 36795); treating
    # those as the terminal command hid the leader death.
    body = ('[command] from_side=1 [attack] attacker_type=L_Fencer defender_type=L_Deathblade [/attack] [/command]\n'
            '[command] from_side=server [random_seed] new_seed=abc [/random_seed] [/command]\n'
            '[command] from_side=2 [choose] [/choose] [/command]\n'
            '[command] from_side=1 [speak] message="gg" [/speak] [/command]')
    g = decide_text(replay(body=body))
    assert g.decided and g.decision_source == SOURCE_LEADER_DEATH
    assert g.loser_side == 2 and g.winner_side == 1


def test_drop_is_undecided_with_reason():
    body = '[command] from_side=server [speak] id="server" message="Bob has left the game." [/speak] [/command]'
    g = decide_text(replay(body=body))
    assert not g.decided and g.decision_reason == REASON_DROPPED


def test_multi_side_is_undecided():
    sides = TWO_SIDES + '[side] side=3 current_player=Carol controller=human type=L_Elvish Druid [/side]'
    g = decide_text(replay(sides=sides, body="[command] from_side=1 [move] x=1 y=1 [/move] [/command]"))
    assert not g.decided and g.decision_reason == REASON_MULTI_SIDE


def test_three_real_sides_is_still_multi_side():
    sides = (TWO_SIDES
             + '[side] side=3 current_player=Carol controller=human faction=Custom type=L_Elvish Druid [/side]'
             + '[side] side=4 controller=null team_name=statues faction=Custom [/side]')
    g = decide_text(replay(sides=sides, body="[command] from_side=1 [move] x=1 y=1 [/move] [/command]"))
    assert not g.decided and g.decision_reason == REASON_MULTI_SIDE


def test_scenery_side_does_not_make_a_1v1_multi_side():
    # A 1v1 ladder scenario routinely carries a playerless scenery side
    # (controller=null, team_name=statues); it must not discard the game.
    sides = (TWO_SIDES
             + '[side] side=3 controller=null team_name=statues faction=Custom [/side]')
    body = '[command] from_side=1 [attack] attacker_type=L_Fencer defender_type=L_Deathblade [/attack] [/command]'
    g = decide_text(replay(sides=sides, body=body))
    assert g.decided and g.decision_source == SOURCE_LEADER_DEATH
    assert g.loser_side == 2 and g.winner_side == 1


def test_zero_turn_game_is_no_play_not_no_end():
    body = '[command] from_side=server [speak] id="server" message="Ladder era rules" [/speak] [/command]'
    g = decide_text(replay(body=body))
    assert not g.decided and g.decision_reason == REASON_NO_PLAY


def test_no_end_is_undecided():
    body = "[command] from_side=1 [move] x=1 y=1 turn=5 [/move] [/command]"
    g = decide_text(replay(body=body))
    assert not g.decided and g.decision_reason == REASON_NO_END


def test_leader_death_requires_both_sides_human():
    # A leader death is a decisive result only when *both* sides were played by
    # a person.  An AI-controlled side's leader dying is not a human-vs-human
    # result, so the game is discarded (reason=non_human_loss), never decided.
    sides_ai = """
    [side] side=1 current_player=Alice controller=human faction=Custom type=L_Swordsman [/side]
    [side] side=2 current_player="AI 2" controller=ai faction=Custom type=L_Deathblade [/side]
    """
    body = '[command] from_side=1 [attack] attacker_type=L_Fencer defender_type=L_Deathblade [/attack] [/command]'
    g = decide_text(replay(sides=sides_ai, body=body))
    assert not g.decided
    assert g.decision_reason == REASON_NON_HUMAN_LOSS
    assert g.decision_source == ""

    # Same for an abandoned (idle) side.
    sides_idle = sides_ai.replace("controller=ai", "controller=idle")
    g = decide_text(replay(sides=sides_idle, body=body))
    assert not g.decided
    assert g.decision_reason == REASON_NON_HUMAN_LOSS


def test_human_vs_human_leader_death_is_decided():
    body = '[command] from_side=1 [attack] attacker_type=L_Fencer defender_type=L_Deathblade [/attack] [/command]'
    g = decide_text(replay(body=body))
    assert g.decided and g.decision_source == SOURCE_LEADER_DEATH
    assert g.loser_side == 2 and g.winner_side == 1


def test_departure_before_the_kill_discards_the_game():
    # Bob (side 2) left mid-game; the rest was played by the AI, so the later
    # leader death is not a human-vs-human result.
    body = ('[command] from_side=server [speak] id="server" '
            'message="Bob has left the game." [/speak] [/command]\n'
            '[command] from_side=1 [move] x=1 y=1 turn=6 [/move] [/command]\n'
            '[command] from_side=1 [attack] attacker_type=L_Fencer '
            'defender_type=L_Deathblade [/attack] [/command]')
    g = decide_text(replay(body=body))
    assert not g.decided
    assert g.decision_reason == REASON_NON_HUMAN_LOSS
    assert g.end.get("departed_before_end") == [2]


def test_departure_after_the_kill_keeps_the_result():
    # The ordinary post-game "X has left the game." line must not disqualify an
    # otherwise clean human-vs-human leader death.
    body = ('[command] from_side=1 [attack] attacker_type=L_Fencer '
            'defender_type=L_Deathblade [/attack] [/command]\n'
            '[command] from_side=server [speak] id="server" '
            'message="Bob has left the game." [/speak] [/command]')
    g = decide_text(replay(body=body))
    assert g.decided and g.decision_source == SOURCE_LEADER_DEATH
    assert g.loser_side == 2


def test_empty_document_is_a_parse_error_not_a_crash():
    g = decide_text("")
    assert not g.decided
    assert g.decision_reason in (REASON_NO_END, REASON_MULTI_SIDE)


# --- AL-LK-COPY: the [scenario].side.type is not the side's leader ----------
#
# A start-of-scenario replay (all Wesnoth replays) has a [carryover_sides_start]
# block whose [unit] is the side's real leader; the [scenario]/[side].type is a
# stale lobby placeholder that disagrees with it in most games.  The decider
# used the latter, so the victim was resolved by a false type match.  These pin
# the corrected behaviour: trust the carryover leader, and cross-check the
# inferred victim against the terminal attack's own from_side.

def test_leader_type_comes_from_carryover_not_scenario_type():
    # Side 1 declares L_Swordsman (stale) but is really L_Deathblade; side 2
    # declares L_Deathblade (stale) but is really L_Swordsman.  The declared
    # types are crossed, so the old rule picked the attacker as the victim.
    body = ('[command] from_side=1 [attack] attacker_type=L_Fencer '
            'defender_type=L_Swordsman [/attack] [/command]')
    g = decide_text(replay_carryover(
        declared=[(1, "Alice", "L_Swordsman"), (2, "Bob", "L_Deathblade")],
        carry=[("Alice", "L_Deathblade"), ("Bob", "L_Swordsman")],
        body=body))
    # Defender is L_Swordsman -> real leader of side 2 -> side 2 loses.
    assert g.side(1).leader_type == "L_Deathblade"
    assert g.side(2).leader_type == "L_Swordsman"
    assert g.decided and g.decision_source == SOURCE_LEADER_DEATH
    assert g.loser_side == 2 and g.winner_side == 1


def test_victim_role_conflict_with_from_side_declines():
    # No carryover block to correct a crossed match: side 1's declared type is
    # the *defender*'s (L_Swordsman) even though side 1 issued the attack.  The
    # victim would be side 1, but the attacking side cannot lose its defender to
    # its own attack -> decline rather than record a wrong loser.
    sides = """
    [side] side=1 current_player=Alice controller=human type=L_Swordsman [/side]
    [side] side=2 current_player=Bob   controller=human type=L_Lieutenant [/side]
    """
    body = ('[command] from_side=1 [attack] attacker_type=L_Fencer '
            'defender_type=L_Swordsman [/attack] [/command]')
    g = decide_text(replay(sides=sides, body=body))
    assert not g.decided
    assert g.decision_reason == REASON_NO_END
    assert g.end.get("victim_role_conflict") == "defender"


def test_consistent_defender_victim_still_decides():
    # The ordinary case: the defender's type is *not* the attacking side's, so
    # the cross-check agrees and the game is decided as before.
    sides = """
    [side] side=1 current_player=Alice controller=human type=L_Lieutenant [/side]
    [side] side=2 current_player=Bob   controller=human type=L_Deathblade [/side]
    """
    body = ('[command] from_side=1 [attack] attacker_type=L_Fencer '
            'defender_type=L_Deathblade [/attack] [/command]')
    g = decide_text(replay(sides=sides, body=body))
    assert g.decided and g.loser_side == 2
