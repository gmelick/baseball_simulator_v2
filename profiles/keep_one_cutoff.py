"""Steps 1 and 8: refuse a build that leaves a profile table at two cutoffs; stamp the cutoff.

Every engine refuses a profile table whose rows carry two ``asof_date`` stamps. The
build checks every stamped table before it deletes anything, and stamps each table
after its insert.
"""

from __future__ import annotations

import logging
from datetime import date, datetime

import duckdb

from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")


# ------------------------------------------------------------------
# One cutoff per profile table
# ------------------------------------------------------------------

#: The profile tables that carry a point-in-time stamp. ``asof_date`` is
#: the date a row's data runs through. Every engine that reads one of
#: these tables refuses a set of rows stamped at two different dates, so a
#: build that leaves two stamps behind takes that engine down at the next
#: boot. A unit test keeps this list equal to the tables that declare the
#: column in ``02_duckdb_schema.sql``.
STAMPED_TABLES: tuple[str, ...] = (
    "derived.pitcher_season_metrics",
    "derived.batter_season_metrics",
    "derived.baserunner_season_metrics",
    "derived.baserunner_steal_metrics",
    "derived.pitcher_steal_metrics",
    "derived.manager_season_metrics",
    "derived.fielder_season_metrics",
    "derived.catcher_season_metrics",
)


def refuse_a_mixed_cutoff(
    conn: duckdb.DuckDBPyConnection, table: str, seasons: list[int], asof_date: date
) -> None:
    """Raise RuntimeError when a rebuild of ``seasons`` would leave ``table`` at two cutoffs.

    The check runs BEFORE the delete and the insert, so a refusal leaves
    the table unchanged. A table at two stamps takes its engine down at the
    next boot (the one-cutoff rule). A table with no ``asof_date`` column
    also raises: apply the DuckDB migrations first.

    The rule: after the build, every row holds data through the new cutoff
    and none after it. The rows the build rewrites hold that by
    construction. A row the build leaves alone (a "survivor") holds it only
    when its season ended before the cutoff and the row is complete:

    * a survivor already stamped at the cutoff: nothing to check;
    * a survivor of the cutoff's own season: stale, or it leaks the future;
      refuse, and name the season to add to the run;
    * a survivor of an earlier season with no stamp (an old live build), or
      stamped after its season's last game: complete. ``_stamp_one_cutoff``
      re-stamps it at the new cutoff, which is true: as of that date, this
      is the whole season;
    * a survivor stamped inside its own season, before its last game: a
      truncated point-in-time build; refuse;
    * a survivor stamped before its season began: refuse.
    """
    if not seasons:
        return
    season_list = sql_seasons(seasons)
    try:
        survivors = conn.execute(f"""
                SELECT season, asof_date, COUNT(*)
                FROM {table}
                WHERE season NOT IN ({season_list}) AND season <= {asof_date.year}
                GROUP BY 1, 2
                ORDER BY 1, 2
            """).fetchall()
    except duckdb.Error as exc:
        raise RuntimeError(
            f"{table} cannot be checked for a mixed cutoff ({exc}). Apply the DuckDB "
            "migrations (0026-0028 add the asof_date stamp) before rebuilding it."
        ) from exc
    problems: list[str] = []
    for season, stamp, n_rows in survivors:
        season = int(season)
        if isinstance(stamp, datetime):
            stamp = stamp.date()
        if stamp == asof_date:
            continue
        if season == asof_date.year:
            problems.append(
                f"season {season} carries {n_rows} rows as of {stamp}, and this build is "
                f"as of {asof_date} — add {season} to the seasons, or build as of {stamp}"
            )
        elif stamp is None or stamp.year > season:
            continue  # a completed season, whole at any later date
        elif stamp.year == season:
            last_game = _season_last_game_date(conn, season)
            if last_game is not None and stamp >= last_game:
                continue  # stamped in the off-season: the whole season
            problems.append(
                f"season {season} carries {n_rows} rows as of {stamp}, inside its own "
                f"season (last game {last_game or 'unknown'}) — a truncated build; "
                f"add {season} to the seasons to rebuild it whole"
            )
        else:
            problems.append(
                f"season {season} carries {n_rows} rows stamped {stamp}, before the "
                f"season began — add {season} to the seasons to rebuild it"
            )
    if problems:
        raise RuntimeError(
            f"{table}: a rebuild of seasons [{season_list}] as of {asof_date} would leave "
            f"the table at two cutoffs (the engine refuses a mixed set): " + "; ".join(problems)
        )


def _season_last_game_date(conn: duckdb.DuckDBPyConnection, season: int) -> date | None:
    """Return the date of ``season``'s last game in ``raw.pitches``.

    Return None when the source cannot answer (a narrow test fixture with
    no game_date).
    """
    try:
        row = conn.execute(
            f"SELECT MAX(game_date) FROM pg.raw.pitches WHERE season = {int(season)}"
        ).fetchone()
    except Exception:  # noqa: BLE001 — a fixture's schema, not a data fact
        return None
    value = row[0] if row else None
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None


def stamp_one_cutoff(conn: duckdb.DuckDBPyConnection, table: str, asof_sql: str) -> None:
    """Stamp every row of ``table`` at the build's cutoff, not only the rows with no stamp.

    ``_refuse_a_mixed_cutoff`` has already refused any survivor this stamp
    would misdescribe. Every row here was rewritten at the cutoff, or is a
    completed season, which is whole as of any later date. The stamp on a
    survivor says that: as of the cutoff, this is what we know.
    """
    conn.execute(f"""
            UPDATE {table}
            SET asof_date = DATE '{asof_sql}'
            WHERE asof_date IS DISTINCT FROM DATE '{asof_sql}'
        """)
    log.info("  %s stamped as of %s (one cutoff).", table, asof_sql)
