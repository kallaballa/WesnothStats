"""Afterlife Rated — the AfterBot-hosted 2-human Afterlife scenario.

Ground truth is the vendored add-on source in ``dev/addons/`` (upstream WML +
Lua, not a blog): ``Afterlife_random/_main.cfg`` and
``Afterlife_random/lua/main_laterlife.lua``.  The game is **not** a 2v2 between
a human and a bot.  It is:

* **Two human players**, each on her own team — side 1 (West) and side 3
  (East), both ``controller=human``.  Each starts with one village.
* **Two AI sides, 2 and 4, that are the *opponent's army brought to you*.** The
  scenario's own table (``main_laterlife.lua``) is explicit::

      [1] = { enemy_human = 3, enemy_clone = 2, ... }   -- human West
      [2] = { half_owner  = 1, ... }                    -- copies of side 3
      [3] = { enemy_human = 1, enemy_clone = 4, ... }   -- human East
      [4] = { half_owner  = 2, ... }                    -- copies of side 1

  ``copy_units(human_side2, ai_side1)`` sends copies of the *East* human's units
  to side 2, and copies of the *West* human's units to side 4.  So side 2 fights
  side 1 using side 3's army, and side 4 fights side 3 using side 1's army.
  "You don't face your opponent directly, instead you fight weakened copies of
  the opponent's units" (the scenario's own objective note).
* **Waves, not a normal turn structure.** A wave of copies appears every 2 turns
  (every 3 turns after turn 13), and each new copy is stronger: the copy is
  ``32 % + 2 % × turn`` of the original.  The AI sides recruit nothing of their
  own; their starting leader is deleted at scenario start
  (``kill {canrecruit=true, side=ai_side1,ai_side2}``), so a side 2/4 "faction"
  is a random default-era assignment with no bearing on play.
* **Win condition: the enemy human's leader dies** ("Death of enemy Leader" /
  "Death of your Leader").  Unlike the ladder, the scenario *emits* its own
  signal: the ``last breath`` event in ``_main.cfg`` records a
  ``[command] > [input] > [leaderkill] leader_side=<dead side>``, so in this
  corpus the dead side is **read from the replay**, not inferred.  The rule
  honours that signal first; only a replay that does not carry it (an older or
  truncated save) falls back to matching the terminal ``[attack]``'s unit types
  against the human leaders — and that fallback declines when its only reading
  is the attacker-first-strike guess, because the copy-sides share the opponent's
  unit types and the guess is wrong about two times in three.

Consequences for the analytics (these are why the corpus needs its own rule and
its own report, not a tweak to :mod:`wesnothstats.decide`):

* Sides 2/4 have **no faction of their own** and no independent skill; a metric
  over "the AI's faction" measures a relabelled team result, not play.  No such
  metric is reported.
* The decidable unit is still the losing *human*, and the surrender
  ``side_number`` is 0-based over the human sides (0->1, 2->3), which held on
  every observed game.
* **AfterBot's own rating.** AfterBot is the *host*: it announces ``Ratings:``
  with both players' numbers pre-match, giving a third-party rating label
  independent of our own Bradley–Terry refit.

Only human-vs-human games with exactly two played human sides contribute a
result; Afterlife games that are not rated (``Afterlife UnRated``) or not this
format are recorded with a reason and excluded, so the rated stats are never
quietly contaminated (§coverage).
"""

from __future__ import annotations

import re

from .models import (
    CONF_EXACT,
    CONF_HIGH,
    KIND_AFTERLIFE,
    KIND_AFTERLIFE_RATED,
    KIND_LADDER,
    KIND_OTHER,
    REASON_AMBIGUOUS_SURRENDER,
    REASON_DROPPED,
    REASON_LEADER_DEATH,
    REASON_MULTI_SIDE,
    REASON_NO_END,
    REASON_NO_PLAY,
    REASON_NON_HUMAN_LOSS,
    REASON_SURRENDER,
    SOURCE_LEADER_DEATH,
    SOURCE_SURRENDER,
    Game,
    Side,
)

# AfterBot hosts the rated series (and announces the ratings).
BOT_NAMES = frozenset({"afterbot"})
# Sides controlled by a person (as opposed to the scenario's ``ai`` copy-sides).
HUMAN_CONTROLLERS = {"human", "network", "human_network"}
# Two humans, each on her own team (West/East); sides 2 and 4 are the AI
# copy-waves of the opposing human's army (see the module docstring).
EXPECTED_HUMANS = 2
# Commands that are real game actions.  A decisive leader-kill is the *terminal*
# action: if any of these follows the killing blow the game did not end there,
# so the rule must decline (validated: 122/135 candidate kills have none).
REAL_ACTIONS = frozenset({"move", "attack", "end_turn", "init_side", "recruit"})

_ID_RE = re.compile(r"Afterlife\s+Rated\s*#(\d+)", re.IGNORECASE)
_UNRATED_RE = re.compile(r"\bunrated\b", re.IGNORECASE)
_REPORT_RE = re.compile(r"/m\s+AfterBot\s+won\s+(\d+)", re.IGNORECASE)
_RATINGS_HDR_RE = re.compile(r"^\s*Ratings\s*:", re.IGNORECASE | re.MULTILINE)
_RATING_LINE_RE = re.compile(r"^\s*(?P<name>.+?):\s*(?P<rating>\d+)\s*$")
_SURRENDER_RE = re.compile(r"^(?P<player>.+?)\s+has\s+surrendered\.?\s*$", re.IGNORECASE)
_LEFT_RE = re.compile(r"has\s+left\s+the\s+game", re.IGNORECASE)
_LEFT_NAME_RE = re.compile(
    r"^(?P<player>.+?)\s+has\s+left\s+the\s+game\.?\s*$", re.IGNORECASE)
_OBSERVER_RE = re.compile(r"^(?P<player>.+?)\s+becomes\s+an?\s+observer\.?\s*$", re.IGNORECASE)


def collect_commands(root) -> list:
    """Every ``[command]`` in document order (kept local to avoid a cycle)."""
    out: list = []

    def walk(node) -> None:
        for tag, child in node.children:
            if tag == "command":
                out.append(child)
            walk(child)

    walk(root)
    return out


def _speaks(commands) -> list[tuple[str, str]]:
    out = []
    for cmd in commands:
        sp = cmd.child("speak")
        if sp is not None:
            out.append((sp.get("id", "") or "", sp.get("message", "") or ""))
    return out


def _server_messages(commands) -> list[str]:
    return [m for who, m in _speaks(commands) if who == "server" and m]


def _title_blob(root, game: Game) -> str:
    """Every title-bearing string, joined — the AfterBot number can live in any.

    The archive day index records ``title`` (``Afterlife Rated #N!``) and the
    replay's ``[multiplayer]`` carries the same as ``scenario``; the scenario
    also rewrites the title with the map name.  Collecting all of them means
    classification does not depend on which field happens to hold the text.
    """
    mp = root.child("multiplayer") if root is not None else None
    parts = [
        root.get("mp_game_title", "") if root is not None else "",
        (mp.get("scenario", "") if mp else "") or "",
        (mp.get("mp_scenario_name", "") if mp else "") or "",
        game.title,
        game.scenario,
    ]
    return " ".join(p for p in parts if p)


def classify(game: Game, root, commands) -> None:
    """Set ``game.kind``, ``rated``, ``game_id``, ``report_request`` on ``game``.

    Called once the sides and command stream are known.  A game is *Afterlife*
    when its era, title or players say so; it is *Rated* when AfterBot announced
    a match number / report line and the lobby is not the explicit "UnRated"
    variant.
    """
    era = (game.era or "").lower()
    title = _title_blob(root, game)
    low_title = title.lower()
    player_blob = " ".join((s.player or "").lower() for s in game.sides)
    if not ("afterlife" in era or "afterlife" in low_title or "afterbot" in player_blob):
        # Not Afterlife.  Decide *positively* whether it is ladder, using the
        # same era rule the catalogue uses (`crawl._is_ladder`): a ladder/ranked
        # era, not a balanced variant.  A catch-all "not Afterlife -> ladder"
        # put genuinely out-of-scope replays into the ladder statistics: the day
        # index occasionally mislabels a file (metadata says "Afterlife Rated
        # #54056!" while the served body is an "Ageless Era" 2p game), and such
        # a body would otherwise be counted as a ladder game.
        #
        # An *empty* era is not evidence of anything (a fragment/unknown
        # document), so it stays ladder; only a present, recognised
        # out-of-scope era diverts to `other`, which is kept for coverage and
        # never folded into either corpus's statistics.
        out_of_scope = bool(era) and not (
            era.startswith(("ladder", "ranked")) and "balanced" not in era)
        game.kind = KIND_OTHER if out_of_scope else KIND_LADDER
        return

    # ---- Afterlife: rated or not ----------------------------------------
    game.map_name = _map_name(root, game, title)
    id_m = _ID_RE.search(title)
    if id_m:
        game.game_id = id_m.group(1)
    report = ""
    ratings: dict[str, int] = {}
    for who, msg in _speaks(commands):
        if who == "AfterBot" and _REPORT_RE.search(msg):
            report = msg
        if who == "AfterBot" and _RATINGS_HDR_RE.search(msg):
            ratings.update(_parse_ratings(msg))
    game.report_request = report
    game.ratings = ratings
    game.mods = [m.strip() for m in (game.active_mods or "").split(",") if m.strip()]
    unrated = bool(_UNRATED_RE.search(low_title))
    game.rated = bool((game.game_id or report) and not unrated)
    game.kind = KIND_AFTERLIFE_RATED if game.rated else KIND_AFTERLIFE
    if report and not game.game_id:
        m = _REPORT_RE.search(report)
        if m:
            game.game_id = m.group(1)


def _parse_ratings(msg: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in msg.splitlines():
        m = _RATING_LINE_RE.match(line)
        if m:
            out[m.group("name").strip()] = int(m.group("rating"))
    return out


def _map_name(root, game: Game, title: str) -> str:
    """The Afterlife scenario variant (``Afterlife`` vs ``AfterAlpha``).

    The scenario rewrites the title with a trailing map name (``map_name``), and
    the day index records which one was played; both end in the map token.  Fall
    back to the mp scenario id (``afterlife_random``) when nothing names a map.
    """
    for token in ("AfterAlpha", "Afterlife"):
        if token.lower() in (title or "").lower():
            return token
    mp = root.child("multiplayer") if root is not None else None
    sid = (mp.get("mp_scenario", "") if mp else "") or ""
    return "Afterlife" if "afterlife" in sid.lower() else ""


def humans_of(sides: list[Side]) -> list[Side]:
    """The sides a person was playing (the scenario's sides 2/4 are ``ai``)."""
    return [s for s in sides if (s.controller or "").lower() in HUMAN_CONTROLLERS]


def team_of(side: Side) -> str:
    return (side.team_name or "").strip()


def _human_leaders(sides: list[Side]) -> dict[int, str]:
    return {s.number: s.leader_type for s in humans_of(sides) if s.leader_type}


def _last_attack(commands):
    last = None
    for cmd in commands:
        a = cmd.child("attack")
        if a is not None:
            last = a
    return last


def _real_action_after(commands, attack_cmd) -> bool:
    try:
        idx = commands.index(attack_cmd)
    except ValueError:
        return False
    return any(any(tag in REAL_ACTIONS for tag, _ in cmd.children)
               for cmd in commands[idx + 1:])


def _surrender_loser(game: Game, commands) -> tuple[int | None, bool, bool]:
    """(loser_side, by_message, by_command) for a surrender, if any."""
    by_player = {s.player: s.number for s in game.sides if s.player}
    loser_msg = None
    for msg in _server_messages(commands):
        m = _SURRENDER_RE.match(msg.strip())
        if m and m.group("player").strip() in by_player:
            loser_msg = by_player[m.group("player").strip()]
    loser_cmd = None
    for cmd in commands:
        sur = cmd.child("surrender")
        if sur is None:
            continue
        raw = sur.get_int("side_number", -1)
        game.end["side_number_raw"] = raw
        loser_cmd = _map_surrender_side(game, raw)
        break
    return (loser_msg if loser_msg is not None else loser_cmd,
            loser_msg is not None, loser_cmd is not None)


def _map_surrender_side(game: Game, raw: int) -> int | None:
    """Map ``[surrender] side_number`` to a side.

    Afterlife's surrender names the *human* slot 0-based (0->side 1, 2->side 3);
    the host bot's sides are never named.  ``raw + 1`` is preferred and the
    reading used is recorded for the audit, matching the ladder rule.
    """
    humans = {s.number for s in humans_of(game.sides)}
    if raw + 1 in humans:
        game.end.setdefault("side_number_mapping", "0-based")
        return raw + 1
    if raw in humans:
        game.end.setdefault("side_number_mapping", "1-based")
        return raw
    return None


def decide_afterlife(game: Game, commands: list) -> Game:
    """Apply the Afterlife Rated decision rule (see module docstring)."""
    if game.error:
        return game

    humans = humans_of(game.sides)
    if len(humans) != EXPECTED_HUMANS:
        game.decision_reason = REASON_MULTI_SIDE
        return game
    if not commands:
        game.decision_reason = REASON_NO_END
        return game

    # --- surrender (exact) -------------------------------------------------
    loser, by_msg, by_cmd = _surrender_loser(game, commands)
    if loser is not None:
        if by_msg and by_cmd and game.end.get("side_number_raw") is not None:
            cmd_side = _map_surrender_side(game, game.end["side_number_raw"])
            if cmd_side is not None and cmd_side != loser:
                game.decision_reason = REASON_AMBIGUOUS_SURRENDER
                game.end["via"] = "surrender"
                game.end["loser_msg"], game.end["loser_cmd"] = loser, cmd_side
                return game
        game.decided = True
        game.decision_source = SOURCE_SURRENDER
        game.decision_confidence = CONF_EXACT
        game.decision_reason = REASON_SURRENDER
        game.loser_side = loser
        game.end["via"] = "surrender"
        game.end["agreeing_signals"] = ("both" if by_msg and by_cmd
                                        else "message" if by_msg else "command")
        _assign_afterlife_winner(game)
        return game

    # --- terminal leader death --------------------------------------------
    # The scenario's own ``[leaderkill]`` names the dead side exactly; prefer it
    # over the shape-based reconstruction, which is only a fallback for replays
    # that do not carry the event.
    if _decide_event_kill(game, commands):
        _assign_afterlife_winner(game)
        return game
    if _decide_leader_death(game, commands):
        _assign_afterlife_winner(game)
        return game

    if any(_LEFT_RE.search(m) for m in _server_messages(commands)):
        game.decision_reason = REASON_DROPPED
    elif game.turns_played <= 1:
        game.decision_reason = REASON_NO_PLAY
    else:
        game.decision_reason = REASON_NO_END
    return game


def _event_kill(commands) -> tuple[int | None, int | None]:
    """``(command_index, dead_side)`` of the scenario's ``[leaderkill]``, if any.

    The add-on emits ``[command] > [input] > [leaderkill] leader_side=<dead
    side>`` when a side-1/3 leader dies (``_main.cfg``, the ``last breath``
    event).  It fires exactly once per game (measured: 0 of 83 022 rated games
    carry more than one), and it is the scenario's authoritative record of the
    dead side — not an inference from combat arithmetic.
    """
    idx = victim = None
    for i, cmd in enumerate(commands):
        inp = cmd.child("input")
        if inp is None:
            continue
        lk = inp.child("leaderkill")
        if lk is None:
            continue
        raw = (lk.get("leader_side", "") or "").strip()
        if raw.lstrip("-").isdigit():
            idx, victim = i, int(raw)
    return idx, victim


def _departed_before(game: Game, commands, index: int) -> set[int]:
    """Sides whose named player the server announced as leaving before ``index``.

    A side whose player left before the decisive blow is no longer
    human-controlled (any later play, including a takeover, is not the same
    human-vs-human sequence), so a leader death after such a departure is
    discarded — the same gate the reconstruction applies.
    """
    by_player = {s.player.lower(): s.number for s in game.sides if s.player}
    out: set[int] = set()
    for cmd in commands[:index]:
        sp = cmd.child("speak")
        if sp is None:
            continue
        m = _LEFT_NAME_RE.match((sp.get("message", "") or "").strip())
        if m:
            name = m.group("player").strip()
            if name.lower() in BOT_NAMES:
                continue
            num = by_player.get(name.lower())
            if num is not None:
                out.add(num)
    return out


def _decide_event_kill(game: Game, commands) -> bool:
    """Decide from the scenario's own ``[leaderkill]`` signal.

    This is the designed ending, not a reconstruction: the scenario emits the
    dead side directly, which is far more reliable than matching unit types (the
    copy-sides share the opponent's unit types, which is exactly what made the
    shape-based fallback misattribute deaths).  The human-vs-human gate still
    applies: the victim must be one of the two human sides, and no human may
    have left before the killing blow.  Returns ``True`` when it has decided or
    explicitly declined, ``False`` to let the fallback run.
    """
    idx, victim = _event_kill(commands)
    if victim is None:
        return False
    humans = {s.number for s in humans_of(game.sides)}
    game.end = {"via": "leader_death", "terminal_kind": "event",
                "victim_side": victim, "leaderkill": True}
    if victim not in humans or len(humans) != EXPECTED_HUMANS:
        game.decision_reason = REASON_NON_HUMAN_LOSS
        game.end["non_human_sides"] = sorted({s.number for s in game.sides} - humans)
        return True
    departed = _departed_before(game, commands, idx)
    if departed:
        game.decision_reason = REASON_NON_HUMAN_LOSS
        game.end["departed_before_end"] = sorted(departed)
        return True
    game.decided = True
    game.decision_source = SOURCE_LEADER_DEATH
    game.decision_confidence = CONF_HIGH
    game.decision_reason = REASON_LEADER_DEATH
    game.loser_side = victim
    side = game.side(victim)
    game.end["victim_leader_type"] = side.leader_type if side else ""
    return True


def _decide_leader_death(game: Game, commands) -> bool:
    last_cmd = None
    for cmd in commands:
        if cmd.child("attack") is not None:
            last_cmd = cmd
    if last_cmd is None:
        return False
    attack = last_cmd.child("attack")
    att = attack.get("attacker_type", "") or ""
    dfn = attack.get("defender_type", "") or ""
    leaders = _human_leaders(game.sides)
    att_hit = [n for n, t in leaders.items() if t and t == att]
    def_hit = [n for n, t in leaders.items() if t and t == dfn]

    game.end = {
        "via": "leader_death",
        "terminal_kind": "attack",
        "attacker_type": att,
        "defender_type": dfn,
    }

    if len(def_hit) == 1 and not att_hit:
        loser, role = def_hit[0], "defender"
    elif len(att_hit) == 1 and not def_hit:
        # A human leader was the *attacker* in the terminal combat.  That alone
        # does not say the human died: the Afterlife copy-sides share the
        # opponent's unit types, so a copy of the same type could equally be the
        # one that fell (measured: where the scenario's own [leaderkill] is
        # present, this "attacker" inference is wrong 62 % of the time, while the
        # "defender" inference is right 99.9 %).  With no [leaderkill] event to
        # corroborate it, decline rather than guess.
        game.end["victim_role"] = "attacker"
        game.end["declined"] = "attacker_first_strike_unconfirmed"
        game.decision_reason = REASON_NO_END
        return True
    elif att_hit and def_hit:
        # Two human leaders in the terminal combat: which one dies needs
        # first-strike + HP + luck, none of which is logged -> quarantine.
        game.end["victim_role"] = "both_leaders"
        game.decision_reason = REASON_NO_END
        return True
    else:
        return False

    # A decisive blow is the *terminal* action: if a real action follows, the
    # game continued and this was not a kill -> decline rather than guess.
    if _real_action_after(commands, last_cmd):
        game.end["victim_role"] = role
        game.end["declined"] = "activity_after_hit"
        return False

    game.end["victim_role"] = role
    game.decided = True
    game.decision_source = SOURCE_LEADER_DEATH
    game.decision_confidence = CONF_HIGH
    game.decision_reason = REASON_LEADER_DEATH
    game.loser_side = loser
    game.end["victim_side"] = loser
    game.end["victim_leader_type"] = game.side(loser).leader_type if game.side(loser) else ""
    return True


def _assign_afterlife_winner(game: Game) -> None:
    """Winner is the surviving human; record players, teams and bot ratings."""
    humans = humans_of(game.sides)
    if game.loser_side is None or len(humans) != EXPECTED_HUMANS:
        return
    others = [s for s in humans if s.number != game.loser_side]
    if len(others) != 1:
        return
    winner = others[0]
    loser = game.side(game.loser_side)
    game.winner_side = winner.number
    game.winner_player = winner.player
    game.loser_player = loser.player if loser else ""
    # AfterBot's own rating numbers, joined by player name — the independent
    # third-party label that the report can cross-check against our refit.  The
    # bot prints names lower-cased while the side block preserves case, so the
    # lookup is case-insensitive.
    by_name = {k.lower(): v for k, v in game.ratings.items()}
    game.winner_rating = by_name.get((winner.player or "").lower())
    game.loser_rating = by_name.get((loser.player or "").lower()) if loser else None
