"""Build the advancement pool, the rows the runner-advancement draws sample.

The table is ``sim.advancement_opportunity_pool``. It reads ``sim.outcome_pool``. The
outfield arm block (``profiles/fill_late_columns.py``) reads it too.
"""

from __future__ import annotations

import logging

import duckdb

from pools.choose_seasons import seasons_to_build
from pools.record_builds import record_pool_build
from pools.replace_pool_rows import replace_pool_rows
from pools.weight_by_recency import recency_weight_sql
from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")


def build_advancement_opportunity_pool(
    conn: duckdb.DuckDBPyConnection,
    seasons: list[int],
    incremental: bool = False,
    *,
    own_transaction: bool = True,
) -> None:
    """Rebuild ``sim.advancement_opportunity_pool``: one row per advancement decision.

    A decision is a runner's choice to try for an extra base, attempted or
    not. The five scenarios are: (1) first to third on a single, (2) second
    to home on a single, (3) first to home on a double, (4) a tag-up on a
    caught ball, and (5) the batter stretching a single or a double.

    The loop clamps exactly these five movements in the drawn fielding row
    to station-to-station (each runner moves only as many bases as the
    hit; ``_normalized_dests`` in ``simulation/loop/in_play.py``), so no
    extra base counts twice; this pool makes them data. The rows with no
    attempt are the point: one draw answers "does he go" and "safe or out"
    together, as the steal-opportunity pool does.

    The build reads the transition columns of ``sim.outcome_pool``, so it
    must run AFTER ``build_outcome_pool`` in the same build. It drops the
    rows whose transition fails the outs check (``dest_outs_consistent``).
    With ``incremental``, only the seasons whose source or builder changed
    rebuild. The delete and the insert run in one transaction
    (:func:`replace_pool_rows`); a caller that keeps its own undo passes
    ``own_transaction=False``.

    ⚠ The INSERT is positional (no column list): the SELECT order MUST
    match the DDL column order in db/schemas/02_duckdb_schema.sql.
    """
    plan = seasons_to_build(conn, "advancement_opportunity_pool", seasons, incremental)
    if plan is None:
        return
    seasons, ref_season = plan
    season_list = sql_seasons(seasons)
    recency_expr = recency_weight_sql("op.season", ref_season)

    # A tag-up decision exists in exactly one shape: a caught ball, the
    # batter out, and the catch not the inning's third out.
    s4 = (
        "op.batter_dest = 0 AND op.result_hits = 0 "
        "AND op.bb_type IN ('fly_ball', 'popup', 'line_drive') AND op.outs <= 1"
    )
    # A runner put out RETURNING to his base (dest 0 without the advancing
    # flag: a doubled-off runner) never had a tag decision. The fielding
    # row plays that out, so those rows leave the tag-up denominators.
    no_double_off = "NOT (op.runner_{b}_dest = 0 AND NOT op.runner_{b}_out_advancing)"

    # (scenario, from_base, target_base, runner, where, attempted, safe, error_extra)
    decisions: list[tuple[int, int, int, str, str, str, str, str]] = [
        (
            1,
            1,
            3,
            "op.on_1b",
            "op.events = 'single' AND op.on_1b IS NOT NULL "
            "AND (op.post_on_3b IS NULL OR op.post_on_3b = op.on_1b)",
            "op.runner_1b_dest IN (3, 4) OR (op.runner_1b_dest = 0 AND op.runner_1b_out_advancing)",
            "op.runner_1b_dest IN (3, 4)",
            "op.runner_1b_dest = 4",
        ),
        (
            2,
            2,
            4,
            "op.on_2b",
            "op.events = 'single' AND op.on_2b IS NOT NULL "
            "AND (op.on_3b IS NULL OR op.runner_3b_dest IN (0, 4))",
            "op.runner_2b_dest = 4 OR (op.runner_2b_dest = 0 AND op.runner_2b_out_advancing)",
            "op.runner_2b_dest = 4",
            "FALSE",
        ),
        (
            3,
            1,
            4,
            "op.on_1b",
            "op.events = 'double' AND op.on_1b IS NOT NULL "
            "AND (op.post_on_3b IS NULL OR op.post_on_3b = op.on_1b)",
            "op.runner_1b_dest = 4 OR (op.runner_1b_dest = 0 AND op.runner_1b_out_advancing)",
            "op.runner_1b_dest = 4",
            "FALSE",
        ),
        (
            4,
            3,
            4,
            "op.on_3b",
            f"{s4} AND op.on_3b IS NOT NULL AND {no_double_off.format(b='3b')}",
            "op.runner_3b_dest = 4 OR (op.runner_3b_dest = 0 AND op.runner_3b_out_advancing)",
            "op.runner_3b_dest = 4",
            "FALSE",
        ),
        (
            4,
            2,
            3,
            "op.on_2b",
            f"{s4} AND op.on_2b IS NOT NULL "
            "AND (op.post_on_3b IS NULL OR op.post_on_3b = op.on_2b) "
            f"AND {no_double_off.format(b='2b')}",
            "op.runner_2b_dest IN (3, 4) OR (op.runner_2b_dest = 0 AND op.runner_2b_out_advancing)",
            "op.runner_2b_dest IN (3, 4)",
            "op.runner_2b_dest = 4",
        ),
        (
            4,
            1,
            2,
            "op.on_1b",
            f"{s4} AND op.on_1b IS NOT NULL "
            "AND (op.post_on_2b IS NULL OR op.post_on_2b = op.on_1b) "
            f"AND {no_double_off.format(b='1b')}",
            "op.runner_1b_dest IN (2, 3, 4) "
            "OR (op.runner_1b_dest = 0 AND op.runner_1b_out_advancing)",
            "op.runner_1b_dest IN (2, 3, 4)",
            "op.runner_1b_dest IN (3, 4)",
        ),
        (
            5,
            0,
            2,
            "op.batter_id",
            "op.events = 'single' AND (op.post_on_2b IS NULL OR op.post_on_2b = op.batter_id)",
            "op.batter_dest >= 2 OR op.batter_dest = 0",
            "op.batter_dest >= 2",
            "op.batter_dest >= 3",
        ),
        (
            5,
            0,
            3,
            "op.batter_id",
            "op.events = 'double' AND (op.post_on_3b IS NULL OR op.post_on_3b = op.batter_id)",
            "op.batter_dest >= 3 OR op.batter_dest = 0",
            "op.batter_dest >= 3",
            "op.batter_dest = 4",
        ),
    ]

    selects = []
    for scen, frm, tgt, runner, where, att, safe, extra in decisions:
        selects.append(f"""
            SELECT
                op.pitch_id, op.game_pk, op.at_bat_number, op.pitch_number,
                op.game_date, op.season,
                {scen}::SMALLINT                    AS scenario,
                {frm}::SMALLINT                     AS from_base,
                {tgt}::SMALLINT                     AS target_base,
                {runner}::INTEGER                   AS runner_id,
                op.fielder_player_id::INTEGER       AS fielder_id,
                op.fielded_by_position::SMALLINT    AS fielder_pos,
                op.outs::SMALLINT                   AS outs,
                op.exit_velo, op.launch_angle, op.spray_angle, op.hit_distance,
                COALESCE({att}, FALSE)              AS attempted,
                COALESCE({safe}, FALSE)             AS safe,
                COALESCE({extra}, FALSE)            AS error_extra,
                {recency_expr}                      AS recency_weight
            FROM sim.outcome_pool op
            WHERE op.season IN ({season_list})
              AND op.batter_dest IS NOT NULL
              AND COALESCE(op.dest_outs_consistent, FALSE)
              AND {where}""")

    replace_pool_rows(
        conn,
        "advancement_opportunity_pool",
        "INSERT INTO sim.advancement_opportunity_pool\n" + "\nUNION ALL\n".join(selects),
        seasons,
        own_transaction=own_transaction,
    )
    log.info("  sim.advancement_opportunity_pool done.")
    record_pool_build(conn, "advancement_opportunity_pool", seasons, ref_season)
