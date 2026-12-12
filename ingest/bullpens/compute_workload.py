"""Parse step: each reliever's recent workload, from the pitches already loaded.

The pitches thrown in the last days and the days of rest before a game.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import duckdb
    import pandas as pd

log = logging.getLogger(__name__)


def _as_date(value: Any) -> date | None:
    """A workload or schedule date as a plain :class:`datetime.date`, or None.

    It takes a 'YYYY-MM-DD' string, a datetime, a pandas Timestamp or a date.
    """
    if value is None:
        return None
    # Before the date check: a datetime (and a pandas Timestamp) is also a date.
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _rest_as_of(
    appearances: Iterable[tuple[date, int]], game_date: date | None
) -> tuple[int | None, int, bool]:
    """An arm's ``(days_rest, pitches_last_3d, back_to_back)`` as of ``game_date``.

    The values come from his appearance timeline and match what
    :func:`compute_bullpen_workload` gives an arm who pitched: the days since the
    last appearance, and the pitches in the 3 calendar days before the game
    (the game excluded). An arm with no earlier appearance (a call-up, say)
    returns ``(None, 0, False)``: fully rested.
    """
    if game_date is None:
        return None, 0, False
    prior = sorted((d, int(p)) for (d, p) in appearances if d is not None and d < game_date)
    if not prior:
        return None, 0, False
    last_date = prior[-1][0]
    days_rest = (game_date - last_date).days
    back_to_back = days_rest == 1
    pitches_last_3d = sum(p for (d, p) in prior if 1 <= (game_date - d).days <= 3)
    return days_rest, int(pitches_last_3d), back_to_back


def compute_bullpen_workload(conn: duckdb.DuckDBPyConnection, seasons: list[int]) -> pd.DataFrame:
    """
    Derive the per-game rest and recent workload the availability table
    (``raw.game_bullpen_availability``) needs, straight from ``raw.pitches``
    (no network).

    ``raw.game_lineups`` records who *played*; the manager profile's USAGE
    sub-score also needs the available-but-unused signal, which
    starts with workload: an arm that threw 45 pitches yesterday is
    rest-unavailable today regardless of whether the manager "chose" not to
    use it. The function builds, per (game_pk, team_id, pitcher_id) where the
    pitcher actually appeared:

      * ``last_game_date``   — this pitcher's appearance date (the game's date)
      * ``days_rest``        — days since the pitcher's PREVIOUS appearance
                               (NULL for the first appearance in the window)
      * ``pitches_last_3d``  — pitches thrown in the 3 calendar days BEFORE
                               this game's date (excludes this game)
      * ``back_to_back``     — pitched on the immediately preceding calendar
                               day

    ``team_id`` is the FIELDING team for the pitcher in each appearance: the
    home team when the half-inning is the top (``inning_topbot='Top'``), else
    the away team. (A pitcher only ever fields for one team in a game, so the
    per-(game, pitcher) MIN over the half-inning derivation is unambiguous.)

    This is the raw.pitches half of the bullpen availability. It does NOT
    persist: ``conn`` attaches PostgreSQL READ_ONLY (as ``pg``), so it returns
    the workload rows as a DataFrame for the run
    (``load_bullpen_availability.py``) to merge with the MLB-API
    active-roster / IL fetch and persist to
    ``raw.game_bullpen_availability``. Returns an EMPTY DataFrame (with the
    documented columns) when there are no qualifying rows.
    """
    log.info("Deriving bullpen workload (SIM-433) …")
    season_list = ", ".join(str(s) for s in seasons)

    # One row per (game_pk, pitcher) appearance with that game's date, the
    # pitcher's fielding team, and pitches thrown; then a self-referential
    # window over the pitcher's appearance timeline derives rest/workload.
    df = conn.execute(f"""
        WITH appearances AS (
            SELECT
                game_pk,
                pitcher                                                  AS pitcher_id,
                season,
                MIN(game_date)                                           AS game_date,
                -- Fielding team: home fields the top half, away the bottom.
                MIN(CASE WHEN inning_topbot = 'Top' THEN home_id ELSE away_id END)
                                                                         AS team_id,
                COUNT(*)                                                 AS pitches_in_game
            FROM pg.raw.pitches
            WHERE data_quality_flag = FALSE
              AND season IN ({season_list})
            GROUP BY game_pk, pitcher, season
        ),
        with_prev AS (
            SELECT
                a.*,
                LAG(a.game_date) OVER (
                    PARTITION BY a.pitcher_id ORDER BY a.game_date, a.game_pk
                )                                                        AS prev_game_date
            FROM appearances a
        )
        SELECT
            w.game_pk,
            w.team_id,
            w.pitcher_id,
            w.season,
            w.game_date,
            w.pitches_in_game,
            CASE WHEN w.prev_game_date IS NOT NULL
                 THEN DATE_DIFF('day', w.prev_game_date, w.game_date)
            END                                                          AS days_rest,
            CASE WHEN w.prev_game_date IS NOT NULL
                   AND DATE_DIFF('day', w.prev_game_date, w.game_date) = 1
                 THEN TRUE ELSE FALSE END                                AS back_to_back,
            -- Pitches thrown by this arm in the 3 calendar days BEFORE this
            -- game (a correlated sum over the same appearances set).
            COALESCE((
                SELECT SUM(p.pitches_in_game)
                FROM appearances p
                WHERE p.pitcher_id = w.pitcher_id
                  AND p.game_date < w.game_date
                  AND p.game_date >= w.game_date - INTERVAL 3 DAY
            ), 0)                                                        AS pitches_last_3d
        FROM with_prev w
        ORDER BY w.pitcher_id, w.game_date, w.game_pk
    """).fetchdf()

    if df.empty:
        log.info("  bullpen workload: no qualifying appearances.")
        return df
    log.info(
        "  bullpen workload: %d appearance rows (%d pitchers).",
        len(df),
        df["pitcher_id"].nunique(),
    )
    return df


def _load_workload_records(
    duckdb_path: str, pg_dsn: str, seasons: list[int]
) -> list[dict[str, Any]]:
    """The bullpen workload rows of ``seasons``, as records.

    The function opens a ``PlayerProfileComputor`` for its DuckDB connection
    (which attaches Postgres read-only) and runs :func:`compute_bullpen_workload`
    on it.
    """
    from profiles.build_profiles import PlayerProfileComputor

    computor = PlayerProfileComputor(pg_dsn=pg_dsn, duckdb_path=duckdb_path)
    computor._connect()
    try:
        df = compute_bullpen_workload(computor._conn, seasons)
    finally:
        computor._close()
    return df.to_dict("records") if df is not None and not df.empty else []
