"""Columnar store: Parquet shards + a DuckDB query surface (plan §4/§5).

One row per game in ``games/`` (Parquet shards, written per run so a bulk crawl
can be resumed and appended).  The sides are denormalised into ``sides/`` so
faction-level queries are a join rather than a Python loop — the thing that
killed the old ``stats.sh`` associative-array approach.

Exact/near-lossless triples are kept as JSON strings for list/dict fields; for
analytics we mostly query scalar columns and the flattened ``sides`` table.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from .models import Game

# Scalar columns in the games table.
_GAME_COLS = [
    "file", "url", "release", "date", "title", "scenario", "era", "version",
    "decided", "decision_source", "decision_confidence", "decision_reason",
    "winner_side", "loser_side", "winner_player", "loser_player",
    "turns_played", "n_attacks", "n_recruits", "error",
    # Afterlife Rated (AfterBot) provenance + the bot's own rating numbers.
    "kind", "game_id", "map_name", "rated", "report_request",
    "winner_rating", "loser_rating",
]
# JSON-encoded columns.
_GAME_JSON_COLS = [
    "active_mods", "end", "n_attacks_by_side", "n_recruits_by_side",
    "server_messages", "parse_warnings",
    # Afterlife Rated extras.
    "mods", "ratings", "n_kills_by_side", "recruited_by_side",
]
# JSON columns whose default is a list rather than a dict.
_JSON_LIST_COLS = {"active_mods", "server_messages", "parse_warnings", "mods"}
_SIDE_COLS = ["game_file", "side", "player", "faction", "leader_type",
              "team_name", "controller", "is_host", "defeat_condition"]


def _games_schema() -> pa.Schema:
    fields = [pa.field(c, pa.string()) for c in _GAME_COLS]
    fields += [pa.field(c, pa.string()) for c in _GAME_JSON_COLS]
    return pa.schema(fields)


def _sides_schema() -> pa.Schema:
    return pa.schema([
        pa.field("game_file", pa.string()),
        pa.field("side", pa.int64()),
        pa.field("player", pa.string()),
        pa.field("faction", pa.string()),
        pa.field("leader_type", pa.string()),
        pa.field("team_name", pa.string()),
        pa.field("controller", pa.string()),
        pa.field("is_host", pa.bool_()),
        pa.field("defeat_condition", pa.string()),
    ])


class Store:
    """Read/write access to the Parquet shards and DuckDB views."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.games_dir = self.root / "games"
        self.sides_dir = self.root / "sides"
        self.games_dir.mkdir(parents=True, exist_ok=True)
        self.sides_dir.mkdir(parents=True, exist_ok=True)
        self.jsonl = self.root / "games.jsonl"

    # -- writing ------------------------------------------------------------

    def append(self, games: list[Game], shard: str) -> dict:
        """Append ``games`` as one Parquet shard (+ raw JSONL sidecar)."""
        if not games:
            return {"games": 0, "sides": 0}
        game_rows = []
        side_rows = []
        for g in games:
            d = g.as_dict()
            row = {}
            for c in _GAME_COLS:
                v = d.get(c)
                row[c] = None if v is None else str(v)
            for c in _GAME_JSON_COLS:
                dflt = [] if c in _JSON_LIST_COLS else {}
                row[c] = json.dumps(d.get(c, dflt))
            game_rows.append(row)
            for s in g.sides:
                side_rows.append({
                    "game_file": g.file, "side": s.number, "player": s.player,
                    "faction": s.faction, "leader_type": s.leader_type,
                    "team_name": s.team_name, "controller": s.controller,
                    "is_host": s.is_host, "defeat_condition": s.defeat_condition,
                })

        gp = self.games_dir / f"{shard}.parquet"
        sp = self.sides_dir / f"{shard}.parquet"
        _write(gp, _games_schema(), game_rows)
        _write(sp, _sides_schema(), side_rows)
        with self.jsonl.open("a") as fh:
            for g in games:
                fh.write(json.dumps(g.as_dict()) + "\n")
        return {"games": len(game_rows), "sides": len(side_rows)}

    # -- reading ------------------------------------------------------------

    def connect(self) -> duckdb.DuckDBPyConnection:
        con = duckdb.connect()
        g = (self.games_dir / "*.parquet").as_posix()
        s = (self.sides_dir / "*.parquet").as_posix()
        if not list(self.games_dir.glob("*.parquet")):
            raise FileNotFoundError(f"no game shards under {self.games_dir}")
        # ``raw_*`` are the physical shards; ``games``/``sides`` collapse a
        # replay that was decided more than once.  The store is append-only but
        # every *read* is idempotent by ``file`` (the most recent shard wins),
        # so a resumed or repeated `decide` never double-counts a game.
        con.execute(
            f"CREATE VIEW raw_games AS SELECT *, filename AS _shard "
            f"FROM read_parquet('{g}', filename=true, union_by_name=true)")
        con.execute(
            "CREATE VIEW games AS SELECT * EXCLUDE _shard FROM raw_games "
            "QUALIFY row_number() OVER "
            "(PARTITION BY file ORDER BY _shard DESC) = 1")
        if list(self.sides_dir.glob("*.parquet")):
            con.execute(
                f"CREATE VIEW raw_sides AS SELECT *, filename AS _shard "
                f"FROM read_parquet('{s}', filename=true, union_by_name=true)")
            con.execute(
                "CREATE VIEW sides AS SELECT * EXCLUDE _shard FROM raw_sides "
                "QUALIFY row_number() OVER "
                "(PARTITION BY game_file, side ORDER BY _shard DESC) = 1")
        return con

    def summary(self) -> dict:
        con = self.connect()
        total = con.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        by_source = dict(con.execute(
            "SELECT COALESCE(NULLIF(decision_source,''),'(undecided)') s, COUNT(*) "
            "FROM games GROUP BY 1 ORDER BY 2 DESC").fetchall())
        by_reason = dict(con.execute(
            "SELECT decision_reason, COUNT(*) FROM games GROUP BY 1 ORDER BY 2 DESC").fetchall())
        con.close()
        return {"games": total, "by_source": by_source, "by_reason": by_reason}


def _write(path: Path, schema: pa.Schema, rows: list[dict]) -> None:
    # A different run may add columns later; keep the shard self-describing.
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(table, path, compression="zstd")


def games_dir_is_empty(root: str | Path) -> bool:
    return not any((Path(root) / "games").glob("*.parquet"))
