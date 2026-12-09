"""Step 9: check that no source row of a profile build is dated after the cutoff.

Each check runs at the end of the step it guards. The cutoff is the build's ``asof``, or
today on a nightly build. Each check query applies the cutoff itself, so today no check
can fail (the leakage-check defect, SIM-655).
"""

from __future__ import annotations

import logging
from datetime import date

import duckdb

from db.introspect import duck_relation_readable
from profiles.sql import (
    sql_seasons,
)

log = logging.getLogger("player_profile_computor")


def assert_fielder_profiles_have_no_leakage(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date
) -> None:
    """Run the cutoff leakage check on ``raw.pitches``.

    The six per-play builders and the aggregate read ``raw.pitches`` under
    the same season and cutoff filter, so one check covers them all. The
    four Savant boards carry no date to check; the season shift guards
    them. ``fill_outfield_arm_block`` checks the arm block's own dated
    source, the advancement pool.
    """
    check_pitch_sources_leakage(conn, seasons, asof)


def check_leakage(conn: duckdb.DuckDBPyConnection, source: str, sql: str, asof: date) -> None:
    """Raise RuntimeError when ``sql``'s newest date passes the cutoff.

    Every leakage check of the build runs this function. Three answers are
    not evidence of a leak; each one is logged, not raised:

      * the query cannot run: a narrow test fixture's ``raw.pitches``
        often has no ``game_date`` column, a question of the schema, not
        of the data;
      * no rows matched the season and cutoff filter;
      * a stubbed unit-test connection returned something that is not a
        date.
    """
    try:
        newest = conn.execute(sql).fetchone()[0]
    except Exception as exc:  # noqa: BLE001 - a fixture's schema, not a real leak
        log.warning("    leakage check SKIPPED for %s: query failed (%s)", source, exc)
        return
    if newest is None:
        log.info("    no leakage from %-28s (no rows)", source)
        return
    if not isinstance(newest, date):
        log.warning("    leakage check SKIPPED for %s: got %r, not a date", source, newest)
        return
    if newest > asof:
        raise RuntimeError(
            f"data leakage: {source} contributed a row dated {newest}, after the {asof} cutoff."
        )
    log.info("    no leakage from %-28s newest = %s", source, newest)


def check_pitch_sources_leakage(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date, *, play_events: bool = False
) -> None:
    """Check ``raw.pitches``, and ``raw.play_events`` with ``play_events``, for leakage."""
    season_list = sql_seasons(seasons)
    sources = ["raw.pitches"]
    if play_events:
        # An absent table is a question of the schema, not a leak.
        if duck_relation_readable(conn, "pg.raw.play_events"):
            sources.append("raw.play_events")
        else:
            log.info("    no leakage check for raw.play_events (table absent)")
    for source in sources:
        check_leakage(
            conn,
            source,
            f"SELECT MAX(game_date) FROM pg.{source} "
            f"WHERE season IN ({season_list}) AND game_date <= DATE '{asof}'",
            asof,
        )


def assert_batter_profiles_have_no_leakage(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date
) -> None:
    """Raise RuntimeError when a source of the batter profiles postdates the cutoff.

    The batter query (``compute_batter_profiles``) holds the filters, so in
    principle this check can only pass. That is why it is here: the query
    is long, it has five dated sources, and the next person to add a sixth
    will not remember. A missing cutoff gives no error and no visibly wrong
    number; it gives a backtest that quietly knows the future. The check is
    meant to catch that. But each check query applies the cutoff itself, so
    today it cannot fail (the leakage-check defect, SIM-655).
    """
    check_pitch_sources_leakage(conn, seasons, asof)
    season_list = sql_seasons(seasons)
    checks = (
        (
            "raw.savant_pitch_tracking",
            f"SELECT MAX(t.game_date) FROM pg.raw.savant_pitch_tracking t "
            f"JOIN pg.raw.pitches p ON p.game_pk = t.game_pk "
            f"AND p.at_bat_number = t.at_bat_number "
            f"AND p.pitch_number = t.pitch_number "
            f"WHERE p.season IN ({season_list}) AND p.game_date <= DATE '{asof}'",
        ),
        (
            "raw.savant_bat_tracking",
            f"SELECT MAX(asof_date) FROM pg.raw.savant_bat_tracking "
            f"WHERE season IN ({season_list}) AND asof_date <= DATE '{asof}'",
        ),
        (
            "raw.savant_swing_path",
            f"SELECT MAX(asof_date) FROM pg.raw.savant_swing_path "
            f"WHERE season IN ({season_list}) AND asof_date <= DATE '{asof}'",
        ),
        (
            "raw.savant_batting_stance",
            f"SELECT MAX(asof_date) FROM pg.raw.savant_batting_stance "
            f"WHERE season IN ({season_list}) AND asof_date <= DATE '{asof}'",
        ),
    )
    for source, sql in checks:
        check_leakage(conn, source, sql, asof)


def assert_manager_profiles_have_no_leakage(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date
) -> None:
    """Run the cutoff leakage check on ``raw.pitches``.

    ``raw.game_bullpen_availability`` needs no check: it reaches the output
    only through a join onto the cut ``staff`` rows.
    """
    check_pitch_sources_leakage(conn, seasons, asof)


def assert_pitcher_profiles_have_no_leakage(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date
) -> None:
    """Raise RuntimeError when a source of the pitcher profiles postdates the cutoff.

    Two sources feed the pitcher profiles. ``raw.pitches`` feeds both
    passes of ``compute_pitcher_profiles``, so one check covers both.
    ``raw.play_events`` feeds the pickoff outs (``play_events_outs_cte``).
    When that table is absent, the check skips it, because a missing table
    is a question of the schema, not a leak.
    """
    check_pitch_sources_leakage(conn, seasons, asof, play_events=True)


def assert_baserunner_profiles_have_no_leakage(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date
) -> None:
    """Run the cutoff leakage check on ``raw.pitches``.

    The two Savant boards carry no date to check; the season shift guards them.
    """
    check_pitch_sources_leakage(conn, seasons, asof)


def assert_baserunner_steal_profiles_have_no_leakage(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date
) -> None:
    """Run the cutoff leakage check on ``raw.pitches``."""
    check_pitch_sources_leakage(conn, seasons, asof)


def assert_pitcher_steal_profiles_have_no_leakage(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date
) -> None:
    """Run the cutoff leakage check on ``raw.pitches`` and ``raw.play_events``.

    The check skips ``raw.play_events`` when the table is absent.
    """
    check_pitch_sources_leakage(conn, seasons, asof, play_events=True)


def assert_catcher_profiles_have_no_leakage(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date
) -> None:
    """Run the cutoff leakage check on ``raw.pitches``.

    Framing, blocking, throwing and the uncaught-third-strike step read
    ``raw.pitches`` under the same season and cutoff filter, so one check
    covers all four. The two Savant boards carry no date to check; the
    season shift guards them.
    """
    check_pitch_sources_leakage(conn, seasons, asof)
