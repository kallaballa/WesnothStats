"""Typed records shared across the pipeline.

One :class:`Game` per replay.  Fields mirror plan §5: identity/provenance, the
two independent decision signals, the decision *result plus its stratum and
confidence*, and an audit trail (raw server speaks, end payload, parse
warnings).  Everything is JSON-serialisable so a run can spill a raw JSONL
sidecar next to the columnar Parquet store.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# Decision strata (plan §1.1 / §7).
SOURCE_SURRENDER = "surrender"
SOURCE_LEADER_DEATH = "leader_death"

# Game kinds.  The original corpus is the 1v1 ladder; "Afterlife Rated" is the
# separate 1v1 Afterlife scenario between two humans (AfterBot-hosted),
# decided by its own rule (plan §Afterlife).
KIND_LADDER = "ladder"
KIND_AFTERLIFE_RATED = "afterlife_rated"
KIND_AFTERLIFE = "afterlife"          # non-rated Afterlife (recorded, excluded)
KIND_OTHER = "other"

# Confidence tiers.
CONF_EXACT = "exact"
CONF_HIGH = "high"

# Why a game is undecided, or how it ended.  Stable, queryable strings.
REASON_SURRENDER = "surrender"
REASON_LEADER_DEATH = "leader_death"
REASON_AMBIGUOUS_SURRENDER = "ambiguous_surrender"
REASON_SURRENDER_SIDE_UNKNOWN = "surrender_side_unknown"
REASON_MULTI_SIDE = "multi_side"
REASON_DROPPED = "dropped"
REASON_NO_END = "no_end"
# A game that never really started (0-1 turns played): the ladder "Turn_1"
# narration saves are mostly rules/era text, not a played game.  Kept distinct
# from ``no_end`` so the coverage report does not imply a parseable game was
# lost to a decision-rule gap.
REASON_NO_PLAY = "no_play"
REASON_PARSE_ERROR = "parse_error"
# A leader death only counts when *both* played sides were human-controlled; if
# either side was AI / idle / droid / unset the game is discarded rather than
# folded into the human-vs-human picture.
REASON_NON_HUMAN_LOSS = "non_human_loss"
# Afterlife Rated: the game is not a 2-team leader-elimination duel the ladder
# rule can decide (4 sides: two humans plus AI copy-waves), so it is kept in
# its own corpus.
REASON_NOT_LADDER = "not_ladder"


@dataclass
class Side:
    number: int = 0
    name: str = ""
    player: str = ""
    faction: str = ""
    leader_type: str = ""
    team_name: str = ""
    controller: str = ""
    is_host: bool = False
    defeat_condition: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Game:
    # -- provenance --------------------------------------------------------
    file: str = ""
    url: str = ""
    release: str = ""
    date: str = ""            # YYYY-MM-DD from the day directory
    title: str = ""
    scenario: str = ""
    era: str = ""
    active_mods: str = ""
    version: str = ""
    # -- Afterlife Rated (AfterBot) ---------------------------------------
    # ``kind`` separates the "Afterlife Rated" corpus from the ladder one;
    # ladder corpus; the rest are fields unique to the AfterBot series.
    kind: str = KIND_LADDER
    game_id: str = ""              # AfterBot match number ("#82734!" -> "82734")
    map_name: str = ""             # "Afterlife" | "AfterAlpha" | ...
    rated: bool = False            # AfterBot produced a match id / report line
    report_request: str = ""       # "/m AfterBot won <id>" transcription prompt
    mods: list[str] = field(default_factory=list)   # active_mods, split
    # -- sides -------------------------------------------------------------
    sides: list[Side] = field(default_factory=list)
    # -- decision ----------------------------------------------------------
    decided: bool = False
    decision_source: str = ""       # surrender | leader_death | ""
    decision_confidence: str = ""   # exact | high | ""
    decision_reason: str = ""       # see REASON_* constants
    winner_side: int | None = None
    loser_side: int | None = None
    winner_player: str = ""
    loser_player: str = ""
    end: dict[str, Any] = field(default_factory=dict)
    # -- analytics ---------------------------------------------------------
    turns_played: int = 0
    n_attacks: int = 0
    n_recruits: int = 0
    n_attacks_by_side: dict[str, int] = field(default_factory=dict)
    n_recruits_by_side: dict[str, int] = field(default_factory=dict)
    # -- Afterlife Rated: AfterBot's own ratings + per-side tallies ---------
    # AfterBot announces the two players' pre-match ratings before the game; we
    # keep them so an *independent* Bradley–Terry refit can be compared with the
    # host's own numbers, and so an unrated lobby can be told apart from a rated
    # one even when the title omits the "#N" match number.
    ratings: dict[str, int] = field(default_factory=dict)   # player -> rating
    winner_rating: int | None = None
    loser_rating: int | None = None
    n_kills_by_side: dict[str, int] = field(default_factory=dict)  # leader deaths
    recruited_by_side: dict[str, int] = field(default_factory=dict)  # unit types
    # -- audit / quality ---------------------------------------------------
    server_messages: list[str] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)
    error: str = ""

    def side(self, number: int) -> Side | None:
        for s in self.sides:
            if s.number == number:
                return s
        return None

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["sides"] = [s.as_dict() for s in self.sides]
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Game:
        d = dict(d)
        sides = [Side(**s) for s in d.pop("sides", [])]
        known = set(cls.__dataclass_fields__)  # type: ignore[attr-defined]
        d = {k: v for k, v in d.items() if k in known}
        return cls(sides=sides, **d)
