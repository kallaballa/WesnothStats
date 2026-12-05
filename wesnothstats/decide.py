"""Decide a game from its command stream — the two-stratum rule (plan §7).

A game is *decidable* when exactly one of two independent signals fires:

* **surrender** — the server emitted ``"<player> has surrendered."`` (the
  ranking signal we trust) and/or a ``[surrender]`` command exists.  The two
  are cross-checked; if they disagree the game is quarantined, never guessed.
  Stratum ``surrender``, confidence ``exact``.
* **leader death** — the terminal command is an ``[attack]`` naming exactly one
  side's leader in its ``attacker_type``/``defender_type`` (the scenario's
  ``defeat_condition=no_leader_left`` ends the game at that blow).  Stratum
  ``leader_death``, confidence ``high``.

Everything else keeps a machine-readable ``reason`` (dropped, no_end, …) so
coverage is measurable and nothing is silently lost.  A leader death is a
decisive result only when **both** played sides were human-controlled for the
whole decisive sequence; if either side is ``ai``/``idle``/``droid``/unset — or
its player *left* before the killing blow (the rest was the AI's) — the game is
discarded with ``reason=non_human_loss`` rather than folded into the
human-vs-human picture.  A ``"has left the game"`` line *after* the kill is the
ordinary post-game message and does not disqualify an otherwise clean result.

The reconstruction is deliberately shape-based, not special-based: it reads
*both* combat fields and asks which side a leader is, so it needs no
first-strike flag — whether the death was a normal kill (leader defended) or a
first-strike retaliation (leader attacked), the terminal command names the
dying leader in exactly one of the two fields.  A leader-vs-leader terminal
combat is genuinely ambiguous (first-strike + HP + luck) and is quarantined.
"""

from __future__ import annotations

import re

from .models import (
    CONF_EXACT,
    CONF_HIGH,
    KIND_AFTERLIFE,
    KIND_AFTERLIFE_RATED,
    KIND_OTHER,
    REASON_AMBIGUOUS_SURRENDER,
    REASON_DROPPED,
    REASON_LEADER_DEATH,
    REASON_MULTI_SIDE,
    REASON_NO_END,
    REASON_NO_PLAY,
    REASON_NON_HUMAN_LOSS,
    REASON_NOT_LADDER,
    REASON_PARSE_ERROR,
    REASON_SURRENDER,
    SOURCE_LEADER_DEATH,
    SOURCE_SURRENDER,
    Game,
)
from .parse import parse_game, terminal_command

# Controllers that mean a person was playing the side.  The leader-death rule
# requires *both* played sides to be in this set: AI / idle / droid / unset on
# either side means the game is not a human-vs-human result.
HUMAN_CONTROLLERS = {"human", "network", "human_network"}

_SURRENDER_RE = re.compile(r"^(?P<player>.+?)\s+has\s+surrendered\.?\s*$", re.IGNORECASE)
_LEFT_RE = re.compile(r"has\s+left\s+the\s+game", re.IGNORECASE)
_LEFT_NAME_RE = re.compile(r"^(?P<player>.+?)\s+has\s+left\s+the\s+game\.?\s*$", re.IGNORECASE)
_OBSERVER_RE = re.compile(r"^(?P<player>.+?)\s+becomes\s+an?\s+observer\.?\s*$", re.IGNORECASE)


def played_sides(game: Game) -> list:
    """The sides a person actually played: those with a named player.

    A 1v1 ladder scenario routinely carries a third, playerless *scenery* side
    (``controller=null``, ``team_name=statues``/``Team 3``).  It is not a
    participant and must not make a legitimate two-player game look
    multi-sided.  Measured on the 1.18 corpus: every side without a player has
    ``controller=null``, and sides with a player are exactly the human/ai ones.
    """
    return [s for s in game.sides if s.player]


def controller_timeline(commands, sides) -> dict[int, str]:
    """Final controller per side: the last ``[command]/[side]`` seen, else the
    side's initial controller."""
    timeline: dict[int, str] = {s.number: s.controller for s in sides}
    for cmd in commands:
        for tag, child in cmd.children:
            if tag == "side":
                num = child.get_int("side", 0)
                ctrl = child.get("controller", "")
                if num and ctrl:
                    timeline[num] = ctrl
    return timeline


def _loser_from_messages(game: Game) -> int | None:
    """The side whose player the server text names as surrendering."""
    by_player = {s.player: s.number for s in game.sides if s.player}
    for msg in game.server_messages:
        m = _SURRENDER_RE.match(msg.strip())
        if not m:
            continue
        name = m.group("player").strip()
        if name in by_player:
            return by_player[name]
    return None


def _surrender_command_side(game: Game, commands) -> int | None:
    """Map ``[surrender] side_number`` to a side using the 0-based reading.

    The observed values are 0/1/2 and the server text is self-consistent under
    ``side = side_number + 1`` (T1); the raw value is kept for audit and this
    mapping is validated by the corpus cross-check.
    """
    valid = {s.number for s in game.sides}
    for cmd in commands:
        sur = cmd.child("surrender")
        if sur is None:
            continue
        raw = sur.get_int("side_number", -1)
        game.end["side_number_raw"] = raw
        # The observed values are 0/1/2; the self-consistent reading is
        # ``side = side_number + 1`` (0-based).  Fall back to the raw value and
        # record which reading was used, so the corpus cross-check can audit it.
        if raw + 1 in valid:
            game.end.setdefault("side_number_mapping", "0-based")
            return raw + 1
        if raw in valid:
            game.end.setdefault("side_number_mapping", "1-based")
            return raw
    return None


def _decide_surrender(game: Game, commands) -> bool:
    loser_msg = _loser_from_messages(game)
    loser_cmd = _surrender_command_side(game, commands)
    if loser_msg is None and loser_cmd is None:
        return False
    if loser_msg is not None and loser_cmd is not None and loser_msg != loser_cmd:
        # Two independent signals disagree: quarantine rather than guess.
        game.decision_reason = REASON_AMBIGUOUS_SURRENDER
        game.end["via"] = "surrender"
        game.end["loser_msg"] = loser_msg
        game.end["loser_cmd"] = loser_cmd
        return True
    loser = loser_msg if loser_msg is not None else loser_cmd
    game.decided = True
    game.decision_source = SOURCE_SURRENDER
    game.decision_confidence = CONF_EXACT
    game.decision_reason = REASON_SURRENDER
    game.loser_side = loser
    game.end["via"] = "surrender"
    game.end["agreeing_signals"] = (
        "both" if loser_msg is not None and loser_cmd is not None else
        "message" if loser_msg is not None else "command")
    return True


def _terminal_attack(commands):
    term = terminal_command(commands)
    if term is None:
        return None, None
    return term, term.child("attack")


def _departed_before(commands, index: int, game: Game) -> list[str]:
    """Players the server announced as leaving *before* command ``index``.

    A side whose player has left the game is no longer human-controlled: any
    later play is the AI's, so a leader death after such a departure is not a
    human-vs-human result and must be discarded (the message may be a genuine
    leak-to-AI death or merely atmospheric chat).  A departure *after* the
    decisive blow is the post-game "X has left the game." line and is ignored.
    """
    by_player = {s.player.lower(): s.number for s in game.sides if s.player}
    out: dict[int, str] = {}
    for cmd in commands[:index]:
        for tag, child in cmd.children:
            if tag != "speak":
                continue
            if (child.get("id", "") or "") != "server":
                continue
            m = _LEFT_NAME_RE.match((child.get("message", "") or "").strip())
            if m:
                name = m.group("player").strip()
                num = by_player.get(name.lower())
                if num is not None:
                    out.setdefault(num, name)
    return out


def _decide_leader_death(game: Game, commands, controllers: dict[int, str]) -> bool:
    term, attack = _terminal_attack(commands)
    if attack is None:
        return False
    att = attack.get("attacker_type", "") or ""
    dfn = attack.get("defender_type", "") or ""
    participants = played_sides(game)
    att_hit = [s.number for s in participants if s.leader_type and s.leader_type == att]
    def_hit = [s.number for s in participants if s.leader_type and s.leader_type == dfn]

    game.end = {
        "via": "leader_death",
        "terminal_kind": "attack",
        "attacker_type": att,
        "defender_type": dfn,
    }

    if len(def_hit) == 1 and not att_hit:
        loser = def_hit[0]
        game.end["victim_role"] = "defender"
    elif len(att_hit) == 1 and not def_hit:
        loser = att_hit[0]      # first-strike retaliation death
        game.end["victim_role"] = "attacker"
    elif att_hit and def_hit:
        game.end["victim_role"] = "both_leaders"
        game.decision_reason = REASON_NO_END
        return True
    else:
        return False

    # Cross-check the shape inference against the command's own ``from_side``.
    # The attack's attacker unambiguously belongs to the side that issued the
    # command, so a defender-victim must be the *other* played side and an
    # attacker-victim (first-strike retaliation) must be the attacking side.  A
    # mismatch means the victim was resolved by a false type match (a non-leader
    # unit sharing a leader's type, or the crossed [scenario].side.type field) —
    # the game is then undecided rather than confidently wrong.
    from_side = (term.get("from_side", "") if term is not None else "") or ""
    if from_side.isdigit() and len(participants) == 2:
        fs = int(from_side)
        role = game.end["victim_role"]
        conflict = ((role == "defender" and loser == fs)
                    or (role == "attacker" and loser != fs))
        if conflict:
            game.end["from_side"] = from_side
            game.end["victim_role_conflict"] = role
            game.decision_reason = REASON_NO_END
            return True

    # A leader death is a decisive *human* result only when **both** played
    # sides were controlled by a person.  If either side is AI / idle / droid /
    # unset, the kill is not a result two humans produced, so the game is
    # discarded (never guessed) rather than folded into the human-vs-human
    # matchup/balance picture.  The final controller per side is used, so a side
    # taken over mid-game counts as whatever it was at the end.
    by_side = {s.number: controllers.get(s.number, s.controller) for s in participants}
    game.end["controllers"] = by_side
    non_human = [n for n, c in by_side.items() if c not in HUMAN_CONTROLLERS]

    # A side whose player *left* before the decisive blow is no longer human-
    # controlled either: the rest of the game was the AI's.  The departure has
    # to precede the terminal attack — a "has left the game" message after it is
    # the ordinary post-game line and does not disqualify the result.
    term_index = next((i for i, c in enumerate(commands)
                       if c.child("attack") is attack), len(commands))
    departed = _departed_before(commands, term_index, game)
    for num in departed:
        if num not in non_human:
            non_human.append(num)

    if non_human:
        game.decision_reason = REASON_NON_HUMAN_LOSS
        game.end["victim_side"] = loser
        game.end["victim_controller"] = by_side.get(loser, "")
        game.end["non_human_sides"] = sorted(non_human)
        if departed:
            game.end["departed_before_end"] = sorted(departed)
        return True

    game.decided = True
    game.decision_source = SOURCE_LEADER_DEATH
    game.decision_confidence = CONF_HIGH
    game.decision_reason = REASON_LEADER_DEATH
    game.loser_side = loser
    game.end["victim_side"] = loser
    game.end["victim_leader_type"] = game.side(loser).leader_type if game.side(loser) else ""
    return True


def decide(game: Game, commands: list, root=None) -> Game:
    """Apply the decision rules to a parsed game with its command stream.

    ``root`` is the parsed WML tree, used to classify Afterlife games (their
    kind lives in the era/title/players).  When omitted the ladder rule runs
    directly, which keeps every existing caller working unchanged.
    """
    if game.error:
        game.decision_reason = REASON_PARSE_ERROR
        return game

    # Classify the corpus first, then route.  An Afterlife game is a 4-side setup
    # with bot sides, which the ladder rule would (correctly, for ladder) reject
    # as ``multi_side``; it gets its own rule and its own kind so the two
    # corpora never blend in the store or the report.
    if root is not None:
        from . import afterlife as _al
        _al.classify(game, root, commands)
    if game.kind in (KIND_AFTERLIFE_RATED, KIND_AFTERLIFE):
        from . import afterlife as _al
        return _al.decide_afterlife(game, commands)
    if game.kind == KIND_OTHER:
        # Out-of-scope era (neither the ladder's nor Afterlife's).  It is kept
        # for coverage but must never be decided as a ladder result.
        game.decision_reason = REASON_NOT_LADDER
        return game

    controllers = controller_timeline(commands, game.sides)

    # Scenery sides (controller=null, no player) are not participants; a
    # legitimate 1v1 with one must not be discarded as multi-sided.
    if len(played_sides(game)) != 2:
        game.decision_reason = REASON_MULTI_SIDE
        _assign_winner(game)
        return game
    if not commands:
        game.decision_reason = REASON_NO_END
        return game

    if _decide_surrender(game, commands):
        _assign_winner(game)
        return game
    if _decide_leader_death(game, commands, controllers):
        _assign_winner(game)
        return game

    if any(_LEFT_RE.search(m) for m in game.server_messages):
        game.decision_reason = REASON_DROPPED
    elif game.turns_played <= 1:
        # 0-1 turns: the "Turn_1" narration saves, not a played game.
        game.decision_reason = REASON_NO_PLAY
    else:
        game.decision_reason = REASON_NO_END
    _assign_winner(game)
    return game


def decide_text(text: str, *, file: str = "", url: str = "") -> Game:
    """Parse + decide one replay body (never raises)."""
    commands: list = []
    root_box: list = []
    game = parse_game(text, file=file, commands=commands, root_out=root_box)
    game.url = url
    return decide(game, commands, root_box[0] if root_box else None)


def _assign_winner(game: Game) -> None:
    if game.loser_side is None:
        return
    other = [s.number for s in played_sides(game) if s.number != game.loser_side]
    if len(other) == 1:
        game.winner_side = other[0]
    ws = game.side(game.winner_side) if game.winner_side is not None else None
    ls = game.side(game.loser_side)
    game.winner_player = ws.player if ws else ""
    game.loser_player = ls.player if ls else ""
