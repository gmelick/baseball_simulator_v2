"""Build the intentional-walk rates, ``sim.ibb_rates``, over the pool window."""

from __future__ import annotations

import logging

import duckdb

from pools.choose_seasons import last_n_seasons
from pools.label_game_state import sql_runners_state
from pools.replace_pool_rows import replace_pool_rows
from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")


def build_ibb_rates(conn: duckdb.DuckDBPyConnection, *, own_transaction: bool = True) -> None:
    """Rebuild ``sim.ibb_rates`` over the pool window: the intentional-walk rate of each cell.

    A cell is the state a plate appearance enters: the base state, the outs,
    a late inning (the 7th or later) and a close score (a margin of 1 run or
    less). The loop draws once per plate appearance, at ``issued /
    opportunities`` for the cell it enters.

    The numerator counts the ``intent_walk`` rows of ``raw.play_events``,
    which carry the cell before the play. The denominator counts every plate
    appearance that entered the cell: the pitched ones (the state at the
    first pitch) and the intentional walks with no pitch, which have no
    ``raw.pitches`` row. A steal during the plate appearance can put a walk
    and its opportunity in different cells, so ``GREATEST`` keeps each rate
    at 1 or less.

    The rates cover the pool window: the four newest seasons of
    ``sim.pitch_pool``, the ones the bundle exports (``last_n_seasons``),
    whatever seasons the run builds. A new year with no game keeps the
    window of the year before. The table has no season column and at most
    96 cells, so each run deletes it whole and rebuilds it, with no
    incremental gate and no build record. The delete and the insert run in
    one transaction (:func:`replace_pool_rows`); a caller that keeps its own
    undo passes ``own_transaction=False``. With no season in the pitch pool,
    the table keeps its rows.
    """
    window = last_n_seasons(conn)
    if not window:
        log.warning("sim.ibb_rates keeps its rows: sim.pitch_pool holds no season.")
        return
    season_list = sql_seasons(window)
    log.info("Building sim.ibb_rates … (the pool window %s)", window)
    replace_pool_rows(
        conn,
        "ibb_rates",
        f"""
            INSERT INTO sim.ibb_rates
            WITH first_pitch AS (
                SELECT game_pk, at_bat_number,
                       {sql_runners_state()}
                                                            AS runners_state,
                       LEAST(outs, 2)::SMALLINT             AS outs,
                       inning >= 7                          AS is_late,
                       ABS(bat_score - fld_score) <= 1      AS is_close,
                       ROW_NUMBER() OVER (
                           PARTITION BY game_pk, at_bat_number
                           ORDER BY pitch_number
                       ) AS rn
                FROM pg.raw.pitches
                WHERE data_quality_flag = FALSE AND season IN ({season_list})
            ),
            pitched AS (SELECT * FROM first_pitch WHERE rn = 1),
            ibb AS (
                SELECT game_pk, at_bat_number,
                       (runners_state & 7)::SMALLINT        AS runners_state,
                       LEAST(outs_before, 2)::SMALLINT      AS outs,
                       inning >= 7                          AS is_late,
                       ABS(bat_score - fld_score) <= 1      AS is_close
                FROM pg.raw.play_events
                WHERE event_type = 'intent_walk' AND season IN ({season_list})
            ),
            no_pitch_ibb AS (
                SELECT i.* FROM ibb i
                WHERE NOT EXISTS (
                    SELECT 1 FROM pitched p
                    WHERE p.game_pk = i.game_pk AND p.at_bat_number = i.at_bat_number
                )
            ),
            opp_agg AS (
                SELECT runners_state, outs, is_late, is_close, COUNT(*) AS opportunities
                FROM (
                    SELECT runners_state, outs, is_late, is_close FROM pitched
                    UNION ALL
                    SELECT runners_state, outs, is_late, is_close FROM no_pitch_ibb
                )
                GROUP BY 1, 2, 3, 4
            ),
            ibb_agg AS (
                SELECT runners_state, outs, is_late, is_close, COUNT(*) AS issued
                FROM ibb GROUP BY 1, 2, 3, 4
            )
            SELECT COALESCE(o.runners_state, i.runners_state),
                   COALESCE(o.outs, i.outs),
                   COALESCE(o.is_late, i.is_late),
                   COALESCE(o.is_close, i.is_close),
                   GREATEST(COALESCE(o.opportunities, 0), COALESCE(i.issued, 0)),
                   COALESCE(i.issued, 0)
            FROM opp_agg o
            FULL OUTER JOIN ibb_agg i
              USING (runners_state, outs, is_late, is_close)
        """,
        None,
        own_transaction=own_transaction,
    )
    row = conn.execute("SELECT COUNT(*), SUM(issued) FROM sim.ibb_rates").fetchone()
    n, issued = (row[0], row[1]) if row and len(row) >= 2 else (0, 0)
    log.info("  sim.ibb_rates done: %s cells, %s IBB events.", n, issued)
