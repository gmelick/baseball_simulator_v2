"""Write step: the upsert statement of each Savant table, and the one batch write.

One copy for the three Savant loaders. ``upsert_sql_for`` builds every
statement, and ``upsert_rows`` sends every batch.
"""

from __future__ import annotations

from collections.abc import Sequence

from psycopg2.extras import execute_batch

from ingest.savant.board_registry import (
    SavantBoard,
)
from ingest.savant.check_savant_rows import PITCH_TRACKING_COLUMNS

# ---------------------------------------------------------------------------
# The statements
# ---------------------------------------------------------------------------


def upsert_sql_for(table: str, columns: Sequence[str], key: Sequence[str]) -> str:
    """Return the upsert of ``columns`` into ``table``, keyed on ``key``.

    Each row takes ``NOW()`` as its ``scraped_at``. On a key conflict the
    statement overwrites every column outside the key, and ``scraped_at``.
    The Savant boards, the per-pitch tracking and the sprint speeds use it.
    """
    updates = [c for c in columns if c not in key]
    placeholders = ", ".join(f"%({c})s" for c in columns)
    set_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in [*updates, "scraped_at"])
    return (
        f"INSERT INTO {table} ({', '.join(columns)}, scraped_at) "
        f"VALUES ({placeholders}, NOW()) "
        f"ON CONFLICT ({', '.join(key)}) DO UPDATE SET {set_clause};"
    )


def upsert_sql(board: SavantBoard) -> str:
    """Return one board's upsert, keyed on the player, the season, the split and the cutoff."""
    key = ["player_id", "season"]
    if board.split_column:
        key.append(board.split_column)
    if board.asof_column:
        key.append(board.asof_column)
    return upsert_sql_for(board.table, board.target_columns, key)


_PITCH_KEY_COLUMNS = ("game_pk", "at_bat_number", "pitch_number")
_PITCH_META_COLUMNS = ("game_date", "season", "batter", "pitcher")

#: The upsert of one tracked pitch, keyed on the game, the plate appearance and the pitch.
PITCH_TRACKING_UPSERT_SQL = upsert_sql_for(
    "raw.savant_pitch_tracking",
    (*_PITCH_KEY_COLUMNS, *_PITCH_META_COLUMNS, *(t for _, t in PITCH_TRACKING_COLUMNS)),
    _PITCH_KEY_COLUMNS,
)

#: The columns of one ``raw.sprint_speed`` row, the key first.
_SPRINT_SPEED_COLUMNS = (
    "player_id",
    "season",
    "sprint_speed",
    "competitive_runs",
    "bolts",
    "hp_to_1b",
)

#: The upsert of one sprint speed, keyed on the player and the season.
SPRINT_SPEED_UPSERT_SQL = upsert_sql_for(
    "raw.sprint_speed", _SPRINT_SPEED_COLUMNS, ("player_id", "season")
)


# ---------------------------------------------------------------------------
# The batch write
# ---------------------------------------------------------------------------


def upsert_rows(conn, sql: str, rows: Sequence[dict], *, page_size: int) -> None:
    """Send ``sql`` once per row, ``page_size`` rows per round trip. The caller commits."""
    with conn.cursor() as cur:
        execute_batch(cur, sql, rows, page_size=page_size)
