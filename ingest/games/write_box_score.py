"""Write step: upsert the box-score rows and the pen listing.

:func:`persist` and :func:`persist_bullpen` write through asyncpg.
:func:`persist_sync` and :func:`persist_bullpen_sync` write on the game
loader's psycopg2 cursor. A rerun refreshes a row.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from ingest.games.parse_box_score import BULLPEN_COLUMNS, COLUMNS, BullpenListing, PlayerGameStats


def _upsert_sql(
    table: str, columns: Sequence[str], key: Sequence[str], placeholders: Sequence[str]
) -> str:
    """The upsert of ``columns`` into ``table``.

    A conflict on ``key`` refreshes every other column and ``fetched_at``.
    """
    sets = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c not in key)
    return (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(placeholders)}) "
        f"ON CONFLICT ({', '.join(key)}) DO UPDATE SET {sets}, fetched_at = now()"
    )


def _asyncpg_marks(n: int) -> list[str]:
    """asyncpg's placeholders: ``$1 … $n``."""
    return [f"${i}" for i in range(1, n + 1)]


_PLAYER_KEY = ("game_pk", "player_id")


#: The player-row upsert for asyncpg (``$n``) and for psycopg2 (``%s``, the game loader's driver).
UPSERT_SQL_ASYNCPG: str = _upsert_sql(
    "raw.game_player_stats", COLUMNS, _PLAYER_KEY, _asyncpg_marks(len(COLUMNS))
)


UPSERT_SQL_PSYCOPG2: str = _upsert_sql(
    "raw.game_player_stats", COLUMNS, _PLAYER_KEY, ["%s"] * len(COLUMNS)
)


# ---------------------------------------------------------------------------
# Persistence (two drivers, one SQL)
# ---------------------------------------------------------------------------


async def _write_async(conn: Any, sql: str, rows: Iterable[Any]) -> int:
    """Run ``sql`` once per row through asyncpg. Returns the row count."""
    batch = [r.as_tuple() for r in rows]
    if batch:
        await conn.executemany(sql, batch)
    return len(batch)


def _write_sync(cur: Any, sql: str, rows: Iterable[Any]) -> int:
    """Run ``sql`` once per row on a psycopg2 cursor, in the caller's transaction.

    Returns the row count.
    """
    batch = [r.as_tuple() for r in rows]
    if batch:
        from psycopg2.extras import execute_batch

        execute_batch(cur, sql, batch)
    return len(batch)


async def persist(conn: Any, rows: Iterable[PlayerGameStats]) -> int:
    """Upsert player rows through asyncpg. Returns the rows written."""
    return await _write_async(conn, UPSERT_SQL_ASYNCPG, rows)


def persist_sync(cur: Any, rows: Iterable[PlayerGameStats]) -> int:
    """Upsert player rows on a psycopg2 cursor (the game loader's). The caller commits."""
    return _write_sync(cur, UPSERT_SQL_PSYCOPG2, rows)


_BULLPEN_KEY = ("game_pk", "pitcher_id")


BULLPEN_UPSERT_SQL_ASYNCPG: str = _upsert_sql(
    "raw.game_bullpen", BULLPEN_COLUMNS, _BULLPEN_KEY, _asyncpg_marks(len(BULLPEN_COLUMNS))
)


BULLPEN_UPSERT_SQL_PSYCOPG2: str = _upsert_sql(
    "raw.game_bullpen", BULLPEN_COLUMNS, _BULLPEN_KEY, ["%s"] * len(BULLPEN_COLUMNS)
)


async def persist_bullpen(conn: Any, rows: Iterable[BullpenListing]) -> int:
    """Upsert bullpen listings through asyncpg. Returns the rows written."""
    return await _write_async(conn, BULLPEN_UPSERT_SQL_ASYNCPG, rows)


def persist_bullpen_sync(cur: Any, rows: Iterable[BullpenListing]) -> int:
    """Upsert bullpen listings on a psycopg2 cursor (the game loader's). The caller commits."""
    return _write_sync(cur, BULLPEN_UPSERT_SQL_PSYCOPG2, rows)
