"""Build the stolen-base pool, ``sim.stolen_base_pool``: one row per steal attempt."""

from __future__ import annotations

import logging

from db.statcast_codes import sql_steal_attempt, sql_steal_success
from pools.choose_seasons import _seasons_to_build
from pools.label_game_state import sql_runners_state, sql_score_diff
from pools.record_builds import _record_pool_build
from pools.weight_by_recency import _recency_weight_sql
from profiles.base import ComputorBase
from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")


class StolenBasePoolMixin(ComputorBase):
    """Build the stolen-base pool."""

    def _build_stolen_base_pool(self, seasons: list[int], incremental: bool = False) -> None:
        """Rebuild ``sim.stolen_base_pool``: one row per steal attempt in ``raw.pitches``.

        Each row copies the runner's and the catcher's metrics from the
        ``derived.*`` tables and ``raw.sprint_speed``, so the simulator scores
        similarity with no join at run time. The pitcher's metric is NULL. Each
        row also carries the recency weight. With ``incremental``, only the
        seasons whose source or builder changed rebuild.
        """
        plan = _seasons_to_build(self._conn, "stolen_base_pool", seasons, incremental)
        if plan is None:
            return
        seasons, ref_season = plan
        season_list = sql_seasons(seasons)
        recency_expr = _recency_weight_sql("s.season", ref_season)

        self._conn.execute(f"DELETE FROM sim.stolen_base_pool WHERE season IN ({season_list})")

        self._conn.execute(f"""
            INSERT INTO sim.stolen_base_pool

            WITH sb_pitches AS (
                SELECT
                    -- Use a surrogate pitch_id matching sim.pitch_pool
                    pp.pitch_id,
                    rp.game_pk,
                    rp.at_bat_number,
                    rp.pitch_number,
                    rp.game_date,
                    rp.season,
                    rp.fielder_2                AS catcher_id,
                    rp.pitcher,
                    rp.inning,
                    rp.outs,
                    {sql_runners_state("rp.")}
                                                AS runners_state,
                    {sql_score_diff("rp.")}
                                                AS score_diff,
                    rp.balls                    AS count_balls,
                    rp.strikes                  AS count_strikes,
                    rp.release_speed            AS velo,
                    rp.break_vertical_induced   AS ivb,
                    -- Determine which base was attempted and the runner ID.
                    -- SIM-506: attempt labels = columns OR events (a PA-ending
                    -- caught stealing lives only in `events`).
                    CASE
                        WHEN {sql_steal_attempt("home", "rp.")} AND rp.on_3b IS NOT NULL THEN rp.on_3b
                        WHEN {sql_steal_attempt("3b", "rp.")}   AND rp.on_2b IS NOT NULL THEN rp.on_2b
                        WHEN {sql_steal_attempt("2b", "rp.")}   AND rp.on_1b IS NOT NULL THEN rp.on_1b
                    END                         AS runner_id,
                    CASE
                        WHEN {sql_steal_attempt("home", "rp.")} THEN 'home'
                        WHEN {sql_steal_attempt("3b", "rp.")}   THEN '3B'
                        WHEN {sql_steal_attempt("2b", "rp.")}   THEN '2B'
                    END                         AS base_attempted,
                    CASE
                        WHEN {sql_steal_attempt("home", "rp.")} THEN {sql_steal_success("home", "rp.")}
                        WHEN {sql_steal_attempt("3b", "rp.")}   THEN {sql_steal_success("3b", "rp.")}
                        WHEN {sql_steal_attempt("2b", "rp.")}   THEN {sql_steal_success("2b", "rp.")}
                    END                         AS success
                FROM pg.raw.pitches rp
                JOIN sim.pitch_pool pp
                    ON pp.game_pk = rp.game_pk
                   AND pp.at_bat_number = rp.at_bat_number
                   AND pp.pitch_number  = rp.pitch_number
                WHERE rp.data_quality_flag = FALSE
                  AND rp.season IN ({season_list})
                  AND ({sql_steal_attempt("2b", "rp.")} OR {sql_steal_attempt("3b", "rp.")}
                       OR {sql_steal_attempt("home", "rp.")})
            )
            SELECT
                s.pitch_id,
                s.game_pk,
                s.at_bat_number,
                s.pitch_number,
                s.game_date,
                s.season,
                s.runner_id,
                s.pitcher,
                s.catcher_id,
                s.base_attempted,
                s.inning,
                s.outs,
                s.runners_state,
                s.score_diff,
                s.count_balls,
                s.count_strikes,
                s.velo,
                s.ivb,
                -- Denormalized runner metrics (most recent season available)
                ss.sprint_speed             AS runner_sprint_speed,
                brm.sb_success_rate         AS runner_sb_success_rate,
                -- Denormalized catcher metrics
                csm.pop_time_mean           AS catcher_pop_time_mean,
                csm.arm_strength_mean       AS catcher_arm_strength,
                -- Denormalized pitcher-allowing-SB metric
                -- Proxy: SB allowed rate from catcher_season_metrics on pitcher
                -- (pitcher's own cs_rate as opposition catcher doesn't apply here;
                -- real pitcher-SB-allowed rate requires Phase 2 Step 2.7)
                NULL::FLOAT                 AS pitcher_sb_allowed_rate,
                s.success,
                {recency_expr} AS recency_weight
            FROM sb_pitches s
            LEFT JOIN derived.baserunner_season_metrics brm
                ON brm.player_id = s.runner_id AND brm.season = s.season
            LEFT JOIN derived.catcher_season_metrics csm
                ON csm.player_id = s.catcher_id AND csm.season = s.season
            LEFT JOIN pg.raw.sprint_speed ss
                ON ss.player_id = s.runner_id AND ss.season = s.season
            WHERE s.runner_id IS NOT NULL
              AND s.base_attempted IS NOT NULL
        """)
        log.info("  sim.stolen_base_pool done.")
        _record_pool_build(self._conn, "stolen_base_pool", seasons, ref_season)
