"""Record each pool build in ``sim.pool_build_metadata``, and read the records back.

A record holds the source watermark, the source row count, the recency reference and
the builder version. The incremental-rebuild gate reads them.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from profiles.sql import sql_seasons

# ---------------------------------------------------------------------------
# The recency weights and the incremental-rebuild gate of the sim pools
# ---------------------------------------------------------------------------

# Bump on any formula change to a pool SELECT. The source watermark cannot see a
# formula change, so the incremental-rebuild gate (_seasons_needing_rebuild)
# treats a season built by another version as stale. CHANGES.md records what each
# version changed.
POOL_BUILDER_VERSION = "sim554.1"


def _source_state(conn, season: int):
    """``(MAX(game_date), COUNT(*))`` of usable source rows for ``season``.

    One scan over ``pg.raw.pitches`` (the quality rows only). The count
    catches a late or double-header row on a ``game_date`` already seen, which
    does NOT advance ``MAX(game_date)``. Returns ``(None, 0)`` when the source
    has no usable rows.
    """
    row = conn.execute(
        "SELECT MAX(game_date), COUNT(*) FROM pg.raw.pitches "
        "WHERE season = ? AND data_quality_flag = FALSE",
        [season],
    ).fetchone()
    if not row or len(row) < 2:
        return None, 0
    return row[0], row[1]


def _record_pool_build(conn, pool_name: str, seasons: list[int], ref_season: int) -> None:
    """Insert or replace the build record of each (pool, season) in ``sim.pool_build_metadata``.

    The record holds the source watermark (``source_max_game_date``), the source
    row count, the recency reference and the builder version. The next
    incremental run compares them to find the stale seasons; the row count
    catches a late row on a date already seen. ``row_count`` is the pool's own
    row count, for the logs.
    """
    for s in seasons:
        src_max, src_cnt = _source_state(conn, s)
        cnt = conn.execute(
            f"SELECT COUNT(*) FROM sim.{pool_name} WHERE season = ?", [s]
        ).fetchone()[0]
        conn.execute(
            "INSERT OR REPLACE INTO sim.pool_build_metadata "
            "(pool_name, season, row_count, source_max_game_date, "
            " source_row_count, recency_ref_season, builder_version) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [pool_name, s, cnt, src_max, src_cnt, ref_season, POOL_BUILDER_VERSION],
        )


# ---------------------------------------------------------------------------
# The build records
# ---------------------------------------------------------------------------


def read_pool_builds(
    conn: Any, pool_name: str, seasons: Iterable[int], columns: str = "builder_version"
) -> dict[int, tuple]:
    """Return ``season -> (columns...)`` of one pool's build records, in season order.

    ``columns`` is a SQL column list of ``sim.pool_build_metadata``.
    """
    rows = conn.execute(
        f"SELECT season, {columns} FROM sim.pool_build_metadata "
        f"WHERE pool_name = '{pool_name}' AND season IN ({sql_seasons(seasons)})"
    ).fetchall()
    return {int(row[0]): tuple(row[1:]) for row in sorted(rows, key=lambda row: row[0])}


def pool_builder_versions(conn: Any, pool_name: str, seasons: Iterable[int]) -> dict[int, Any]:
    """``season -> builder_version`` of one pool's ``seasons`` (:func:`read_pool_builds`)."""
    return {season: row[0] for season, row in read_pool_builds(conn, pool_name, seasons).items()}
