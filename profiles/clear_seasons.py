"""Step 2: delete the seasons a build rewrites, and keep the secondary indexes.

``delete_seasons`` clears every season-keyed derived table on a full rebuild.
``delete_season_rows`` clears one table; a profile builder runs it before its insert.
"""

from __future__ import annotations

import logging
from datetime import date

import duckdb

from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")


def ensure_index_if_not_exists(create_index_sql: str) -> str:
    """Return a ``CREATE [UNIQUE] INDEX`` statement with ``IF NOT EXISTS`` added.

    The clause lets a rerun, or a half-applied earlier run, recreate an index
    that is already there. A statement that already has the clause, or is not
    a CREATE INDEX form this function knows, comes back unchanged; the caller
    drops the index IF EXISTS first anyway.
    """
    stmt = create_index_sql.strip()
    low = stmt.lower()
    if "if not exists" in low:
        return stmt
    for prefix in ("create unique index ", "create index "):
        if low.startswith(prefix):
            return stmt[: len(prefix)] + "IF NOT EXISTS " + stmt[len(prefix) :]
    return stmt


def delete_season_rows(
    conn: duckdb.DuckDBPyConnection, table: str, seasons: list[int], asof: date | None
) -> None:
    """Delete ``seasons`` from ``table``, and every later season on a cutoff build."""
    later = f" OR season > {asof.year}" if asof is not None else ""
    conn.execute(f"DELETE FROM {table} WHERE season IN ({sql_seasons(seasons)}){later}")


def delete_seasons(conn: duckdb.DuckDBPyConnection, seasons: list[int]) -> None:
    """Remove the rows of ``seasons`` from every season-keyed derived table, on a full rebuild.

    Every table is listed by name. A new ``derived.*`` table with a
    ``season`` column goes on this list, or on
    ``_EXCLUDED_FROM_DELETE_SEASONS`` in
    ``tests/unit/profiles/test_delete_seasons_coverage.py`` with its
    reason; that test fails otherwise.

    Left out on purpose:
      - derived.run_expectancy_matrix, keyed by season range, not season.
      - the sim.* pools: each pool's build deletes its own seasons.
    """
    season_list = sql_seasons(seasons)
    tables = [
        # Children before parents (the foreign keys).
        "derived.pitcher_gmm_components",
        "derived.pitcher_season_metrics",
        "derived.batter_season_metrics",
        "derived.fielder_season_metrics",
        "derived.baserunner_season_metrics",
        "derived.baserunner_steal_metrics",
        "derived.pitcher_steal_metrics",
        "derived.catcher_season_metrics",
        "derived.manager_season_metrics",
        "derived.park_factors",
        # Its build is INSERT OR REPLACE, but the table is season-keyed, so
        # a full rebuild clears it.
        "derived.at_bat_situations",
        # The per-play detail tables.
        "derived.outfield_play_detail",
        "derived.infield_play_detail",
        "derived.dp_play_detail",
    ]
    # Drop the secondary indexes before the bulk DELETE, because a large
    # DELETE on indexed tables is slow, and recreate them after. Three
    # things keep the indexes from going missing:
    #   * the recreate runs in ``finally``, so a DELETE error still reaches it;
    #   * the recreate is DROP IF EXISTS, then CREATE ... IF NOT EXISTS, so
    #     a half-applied earlier run cannot fail it;
    #   * each recreate is checked against duckdb_indexes(), and a missing
    #     index is logged as an ERROR.
    saved_indexes: list[tuple[str, str]] = []
    for tbl in tables:
        schema_name, table_name = tbl.split(".")
        try:
            rows = conn.execute(f"""
                    SELECT index_name, sql
                    FROM duckdb_indexes()
                    WHERE schema_name = '{schema_name}'
                      AND table_name  = '{table_name}'
                      AND is_primary  = false
                """).fetchall()
        except Exception:
            rows = []
        for idx_name, idx_sql in rows:
            saved_indexes.append((f"{schema_name}.{idx_name}", idx_sql))
            conn.execute(f"DROP INDEX IF EXISTS {schema_name}.{idx_name}")

    if saved_indexes:
        log.info("  Dropped %d secondary indexes before DELETE.", len(saved_indexes))

    try:
        for tbl in tables:
            conn.execute(f"DELETE FROM {tbl} WHERE season IN ({season_list})")
    finally:
        failed = _recreate_indexes(conn, saved_indexes)
        if saved_indexes:
            log.info(
                "  Recreated %d/%d secondary indexes after DELETE.",
                len(saved_indexes) - len(failed),
                len(saved_indexes),
            )
        if failed:
            log.error(
                "  %d secondary index(es) FAILED to recreate and are now MISSING: %s. "
                "Queries still work but lose this index's speedup — investigate and "
                "rebuild before relying on profile-read latency.",
                len(failed),
                ", ".join(failed),
            )

    log.info("Cleared existing rows for seasons %s.", seasons)


def _recreate_indexes(
    conn: duckdb.DuckDBPyConnection, saved_indexes: list[tuple[str, str]]
) -> list[str]:
    """Recreate the dropped secondary indexes; return the names that failed.

    Each recreate is ``DROP INDEX IF EXISTS``, then ``CREATE INDEX IF NOT
    EXISTS`` (:func:`ensure_index_if_not_exists`), so a half-applied
    earlier run cannot fail it. A check against ``duckdb_indexes()`` then
    reports an index that failed silently.
    """
    failed: list[str] = []
    for idx_qualified_name, idx_sql in saved_indexes:
        schema_name, _, idx_name = idx_qualified_name.partition(".")
        stmt = ensure_index_if_not_exists(idx_sql)
        try:
            conn.execute(f"DROP INDEX IF EXISTS {idx_qualified_name}")
            conn.execute(stmt)
        except Exception as exc:  # noqa: BLE001 — recorded + escalated by caller
            log.warning("  Could not recreate index %s: %s", idx_qualified_name, exc)
            failed.append(idx_qualified_name)
            continue
        # Check the index is present (a recreate can succeed without creating it).
        try:
            present = conn.execute(
                "SELECT 1 FROM duckdb_indexes() WHERE schema_name = ? AND index_name = ?",
                [schema_name, idx_name],
            ).fetchone()
        except Exception:  # noqa: BLE001 — can't verify → don't false-alarm
            present = (True,)
        if not present:
            failed.append(idx_qualified_name)
    return failed
