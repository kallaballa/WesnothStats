"""Decode + parse one replay body into a :class:`~wesnothstats.models.Game`.

Pure CPU, no network, no display.  Tolerant by construction: a malformed game
yields a ``Game`` with ``error``/``parse_warnings`` set rather than an
exception, so one bad file never aborts a bulk run.

Only *facts present in the document* are extracted here; the decision itself
lives in :mod:`wesnothstats.decide`.  Key field choices, grounded in the corpus
(dev/probe_faction.py, dev/probe_signals.py):

* sides come from the shallowest ``[side]`` per number (``[scenario]`` normally,
  ``[replay_start]`` when present) — the initial setup;
* ``faction`` is authoritative and era-prefixed (``Ladder Undead``); the
  ``faction_name`` is ``Custom`` for the ladder era, so it is only a fallback,
  and the recruit list (decideByName.sh's trick) is the last resort;
* the command stream is every ``[command]`` in document order (the first
  ``[replay]`` is the upload log, the second carries the commands).
"""

from __future__ import annotations

import bz2
import gzip
import lzma
from pathlib import Path

from . import wml
from .models import Game, Side

# Commands that carry no game state and may trail the real last action.  Chat
# (``speak``/``message``/``choose``) is included because the winning blow is
# routinely followed by "gg"/host chat, and the game's random-choice
# resolution — treating those as terminal hid every such leader death
# (observed: 36795 ends ``attack`` -> ``random_seed`` -> ``choose``).
_IGNORABLE = {"random_seed", "countdown_update", "speak", "message", "choose"}

# Era prefixes attached to the ``faction`` attribute; stripped to a clean name.
# ``Afterlife`` is the AfterBot mod's era prefix (``Afterlife Loyalists`` ->
# ``Loyalists``); the era is built on the default six factions, so the base name
# is the meaningful one.
_ERA_PREFIXES = ("Ladder ", "Ranked ", "Afterlife ")

# Fallback faction mapping from the recruit list (was decideByName.sh).
_RECRUIT_FACTIONS = (
    ("Drake", "Drakes"),
    ("Skeleton", "Undead"),
    ("Ghost", "Undead"),
    ("Dwarvish", "Knalgan Alliance"),
    ("Elvish", "Rebels"),
    ("Merman", "Rebels"),
    ("Fencer", "Loyalists"),
    ("Cavalryman", "Loyalists"),
    ("Spearman", "Loyalists"),
    ("Orcish", "Northerners"),
    ("Naga", "Northerners"),
)


def decompress_bytes(raw: bytes, path: str | None = None) -> bytes:
    """Decompress a replay/savegame body regardless of container."""
    name = (path or "").lower()
    if raw[:2] == b"\x1f\x8b" or name.endswith(".gz"):
        return gzip.decompress(raw)
    if raw[:3] == b"BZh" or name.endswith(".bz2"):
        return bz2.decompress(raw)
    if raw[:6] == b"\xfd7zXZ\x00" or name.endswith((".xz", ".lzma")):
        return lzma.decompress(raw)
    return raw


def load_text(path: str | Path) -> str:
    p = Path(path)
    return decompress_bytes(p.read_bytes(), str(p)).decode("utf-8", "replace")


def _walk(node: wml.Config):
    for tag, child in node.children:
        yield tag, child
        yield from _walk(child)


def collect_commands(root: wml.Config) -> list[wml.Config]:
    """Every ``[command]`` in document order."""
    return [child for tag, child in _walk(root) if tag == "command"]


def terminal_command(commands: list[wml.Config]) -> wml.Config | None:
    """The last command that is not pure bookkeeping (plan §7.1)."""
    keep = [c for c in commands
            if not c.children or any(t not in _IGNORABLE for t, _ in c.children)]
    return keep[-1] if keep else None


def normalize_faction(raw_faction: str, faction_name: str, recruit: str) -> str:
    """Best-effort faction name; ``""`` when unknown."""
    fac = _clean_faction(raw_faction)
    if fac:
        return fac
    fn = _clean_faction(faction_name)
    if fn:
        return fn
    hay = recruit or ""
    for token, name in _RECRUIT_FACTIONS:
        if token in hay:
            return name
    return ""


def _clean_faction(value: str) -> str:
    """Strip era prefixes, a leading gettext marker and quotes from a faction."""
    v = (value or "").strip().strip('"')
    if v.startswith("_"):
        v = v[1:].strip().strip('"')
    for pre in _ERA_PREFIXES:
        v = v.removeprefix(pre)
    if not v or v.lower() == "custom":
        return ""
    return v


def faction_map_from_era(root: wml.Config) -> tuple[dict[str, str], dict[str, str]]:
    """Maps from the replay's embedded ``[era]`` block.

    Returns ``(by_id, by_leader_type)``: a faction id (``Ladder Undead``) and a
    leader unit type (``L_Deathblade``) both resolve to a clean faction name
    (``Undead``).  This rescues sides whose ``faction`` attribute is ``Custom``
    because the era's definitions could not be loaded when the replay was saved.
    """
    by_id: dict[str, str] = {}
    by_leader: dict[str, str] = {}
    for era in root.children_named("era"):
        for ms in era.children_named("multiplayer_side"):
            name = _clean_faction(ms.get("name", "") or "")
            fid = (ms.get("id", "") or "").strip()
            if not name:
                # Derive from the id (``Ladder Knalgan Alliance`` -> ...).
                name = _clean_faction(fid)
            if fid and name:
                by_id[fid] = name
            for lt in (ms.get("leader", "") or "").split(","):
                lt = lt.strip()
                if lt and name:
                    by_leader[lt] = name
    return by_id, by_leader


def _side_from_block(block: wml.Config, by_id=None, by_leader=None) -> Side:
    raw_faction = block.get("faction", "") or ""
    fac = _clean_faction(raw_faction)
    if not fac and by_id is not None:
        fid = raw_faction.strip().strip('"')
        fac = by_id.get(fid, "")
    if not fac:
        fac = normalize_faction(raw_faction, block.get("faction_name", "") or "",
                                (block.get("recruit") or block.get("previous_recruits") or ""))
    leader = block.get("type") or block.get("leader") or ""
    if leader == "null":
        leader = ""
    if not fac and by_leader is not None and leader:
        fac = by_leader.get(leader, "")
    return Side(
        number=block.get_int("side", 0),
        name=block.get("name", "") or "",
        player=block.get("current_player", "") or block.get("player_id", "") or "",
        faction=fac,
        leader_type=leader,
        team_name=block.get("team_name", "") or "",
        controller=block.get("controller", "") or "",
        is_host=block.get_bool("is_host", False),
        defeat_condition=block.get("defeat_condition", "") or "",
    )


def carryover_leaders(root: wml.Config) -> dict[int, str]:
    """The real starting leader per side number, from ``[carryover_sides_start]``.

    A start-of-scenario save (which is what a Wesnoth replay is) stores its live
    side state in ``[carryover_sides_start]``; ``[scenario]/[side].type`` is the
    *stale* type from when the scenario was loaded for the lobby, kept only so the
    scenario can be reloaded (see upstream ``src/saved_game.cpp``/``savegame.cpp``
    and its save-format note: "Start of scenario savefiles ... only contain
    general information, statistics, and [carryover_sides_start]").  Measured over
    the 1.18 ladder corpus the two disagree in the large majority of games that
    carry the block, so the carryover leader — not the scenario ``type`` — is the
    side's actual leader and the only trustworthy key for a leader-type match.

    The carryover sides carry no ``side`` attribute; each is tied to the scenario
    side by ``current_player``.  Only the *starting* leader is taken (``add="no"``
    sides whose [unit] is the scenario leader, ``canrecruit="yes"``); later
    ``[side]`` blocks in the same tag are the side's whole army and are ignored.
    """
    cs = root.child("carryover_sides_start")
    if cs is None:
        return {}
    scen = root.child("scenario")
    player_to_side: dict[str, int] = {}
    if scen:
        for s in scen.children_named("side"):
            num = s.get_int("side", 0)
            pl = s.get("current_player", "") or s.get("player_id", "") or ""
            if num and pl:
                player_to_side.setdefault(pl, num)
    out: dict[int, str] = {}
    for s in cs.children_named("side"):
        # A starting side is recorded with add="no" (or no add at all); the
        # follow-up sides that hold the army have add="yes".
        if s.get_bool("add", False):
            continue
        pl = s.get("current_player", "") or ""
        num = player_to_side.get(pl)
        if not num:
            continue
        for t, u in s.children:
            if t == "unit" and u.get("type"):
                out[num] = u.get("type")
                break
    return out


def extract_sides(root: wml.Config) -> list[Side]:
    """The initial side definitions: shallowest ``[side]`` per side number.

    The leader type is overridden with the side's real leader from
    ``[carryover_sides_start]`` when the block is present (see
    :func:`carryover_leaders`); without it the scenario ``type`` is all a replay
    offers.
    """
    by_id, by_leader = faction_map_from_era(root)
    real_leaders = carryover_leaders(root)
    seen: dict[int, tuple[int, Side]] = {}

    def walk(node: wml.Config, depth: int) -> None:
        for tag, child in node.children:
            if tag == "side":
                num = child.get_int("side", 0)
                if num and (num not in seen or depth < seen[num][0]):
                    seen[num] = (depth, _side_from_block(child, by_id, by_leader))
            walk(child, depth + 1)

    walk(root, 0)
    sides = [seen[k][1] for k in sorted(seen)]
    for s in sides:
        if s.number in real_leaders:
            s.leader_type = real_leaders[s.number]
    return sides


def _first(*values: str) -> str:
    for v in values:
        if v:
            return v
    return ""


def parse_game(text: str, *, file: str = "", commands: list | None = None,
               root_out: list | None = None) -> Game:
    """Parse one replay body.  Never raises.

    ``commands`` (an out-parameter list) receives the command stream so a
    caller that also wants to decide the game does not have to parse twice.
    ``root_out`` receives the parsed ``wml.Config`` tree for callers that need
    the raw document (e.g. Afterlife classification), again to avoid re-parsing.
    """
    game = Game(file=file)
    try:
        root = wml.parse(text)
        if root_out is not None:
            root_out.append(root)
        _fill(game, root, commands)
    except Exception as exc:
        game.error = f"{type(exc).__name__}: {exc}"
    return game


def _fill(game: Game, root: wml.Config, commands_out: list | None = None) -> None:
    scen = root.child("scenario")
    mp = root.child("multiplayer")
    era = root.child("era")

    game.title = _first(root.get("mp_game_title", "") or "",
                        (scen.get("name", "") if scen else "") or "",
                        root.get("label", "") or "")
    game.scenario = _first((scen.get("id", "") if scen else "") or "",
                           root.get("scenario", "") or "",
                           root.get("label", "") or "")
    game.era = _first((mp.get("mp_era", "") if mp else "") or "",
                      (era.get("id", "") if era else "") or "",
                      root.get("era_id", "") or "")
    game.active_mods = _first((mp.get("active_mods", "") if mp else "") or "",
                              root.get("active_mods", "") or "")
    game.version = _first(root.get("version", "") or "",
                          (mp.get("version", "") if mp else "") or "",
                          (scen.get("version", "") if scen else "") or "")

    game.sides = extract_sides(root)
    commands = collect_commands(root)
    if not commands:
        game.parse_warnings.append("no command stream")
    if commands_out is not None:
        commands_out.extend(commands)
    game.mods = [m.strip() for m in (game.active_mods or "").split(",") if m.strip()]

    # --- server chat (surrender text, drops) ------------------------------
    for cmd in commands:
        speak = cmd.child("speak")
        if speak is not None and speak.get("id") == "server":
            msg = speak.get("message", "") or ""
            if msg:
                game.server_messages.append(msg)

    # --- tempo + per-side action tallies ----------------------------------
    turn_max = 0
    attacks_by_side: dict[str, int] = {}
    recruits_by_side: dict[str, int] = {}
    kills_by_side: dict[str, int] = {}
    recruited_by_side: dict[str, int] = {}
    n_attacks = n_recruits = 0
    for cmd in commands:
        from_side = cmd.get("from_side", "") or ""
        for tag, child in cmd.children:
            if tag in ("attack", "move", "init_side"):
                turn_max = max(turn_max, child.get_int("turn", 0))
            if tag == "attack":
                n_attacks += 1
                if from_side:
                    attacks_by_side[from_side] = attacks_by_side.get(from_side, 0) + 1
                # An attack naming a human leader is (about to be) a leader kill;
                # recorded per attacker side.  The authoritative verdict is still
                # decide()'s, which checks the kill was the terminal action.
                if child.get("defender_type", ""):
                    kills_by_side[from_side] = kills_by_side.get(from_side, 0) + 1
            elif tag == "recruit":
                n_recruits += 1
                if from_side:
                    recruits_by_side[from_side] = recruits_by_side.get(from_side, 0) + 1
                unit = child.get("type", "") or ""
                if unit and from_side:
                    recruited_by_side[unit] = recruited_by_side.get(unit, 0) + 1
    game.turns_played = turn_max
    game.n_attacks = n_attacks
    game.n_recruits = n_recruits
    game.n_attacks_by_side = attacks_by_side
    game.n_recruits_by_side = recruits_by_side
    game.n_kills_by_side = kills_by_side
    game.recruited_by_side = recruited_by_side
