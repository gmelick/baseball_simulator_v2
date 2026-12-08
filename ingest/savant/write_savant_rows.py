"""Write step: the upsert statement of a Savant table."""

from __future__ import annotations

from collections.abc import Sequence

from ingest.savant.board_registry import (
    SavantBoard,
)

# ---------------------------------------------------------------------------
# Write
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
