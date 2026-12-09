"""Steps 5 and 6: write a per-play temp table, and the placeholders the season aggregates join."""

from __future__ import annotations

import logging

import duckdb

log = logging.getLogger("player_profile_computor")


def write_temp_table(conn: duckdb.DuckDBPyConnection, table: str, frame_name: str, frame) -> None:
    """Replace the temp table ``table`` with the rows of the data frame ``frame``.

    The frame is registered as ``frame_name`` for the one statement that copies it.
    """
    conn.register(frame_name, frame)
    conn.execute(f"""
            DROP TABLE IF EXISTS {table};
            CREATE TABLE {table} AS SELECT * FROM {frame_name};
        """)
    conn.unregister(frame_name)


def ensure_placeholder_tables(
    conn: duckdb.DuckDBPyConnection, placeholders: dict[str, str]
) -> None:
    """Run each placeholder ``CREATE TABLE IF NOT EXISTS``; log a failure and go on.

    ``placeholders`` maps a temp table to its DDL. A season aggregate runs this first, so
    its join finds an empty table, not a missing one, when a scoring step wrote none.
    """
    for table, ddl in placeholders.items():
        try:
            conn.execute(ddl)
        except Exception as exc:  # noqa: BLE001  - defensive log + continue
            log.warning("  Could not ensure placeholder %s exists: %s", table, exc)
