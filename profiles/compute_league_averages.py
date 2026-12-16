"""Step 10: compute the league-average profile rows, one row per entity type and season.

The command of ``profiles/build_profiles.py`` runs this step after the recipe. The
similarity engines read these rows from ``derived.league_averages`` as the shrinkage
target: they pull a thin profile toward the league average, and fall back to it for a
player with ``below_minimum_sample = TRUE``. Each row averages the profiles of one table
(and, for a fielder, one position) over the players with a full sample.
"""

from __future__ import annotations

import logging

import duckdb

from db.introspect import duck_columns
from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")

LEAGUE_AVG_DDL = """
        CREATE TABLE IF NOT EXISTS derived.league_averages (
            entity_type  VARCHAR(20)  NOT NULL,  -- 'pitcher', 'batter', 'fielder_IF', etc.
            season       SMALLINT     NOT NULL,
            profile_json JSON         NOT NULL,
            updated_at   TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (entity_type, season)
        );
        COMMENT ON TABLE derived.league_averages IS
            'League-average profiles per entity type per season. '
            'Similarity engines fall back to these when below_minimum_sample=TRUE.';
    """

#: The pitcher average (the fallback of a pitcher with no arsenal fit).
PITCHER_KEYS = (
    "bb_rate",
    "k_rate",
    "csw_rate",
    "zone_rate",
    "chase_rate",
    "era",
    "fip",
    "ground_ball_rate",
    "fly_ball_rate",
)
BATTER_KEYS = (
    "first_pitch_take_rate",
    "o_swing_rate",
    "z_swing_rate",
    "whiff_rate",
    "contact_rate",
    "walk_rate",
    "k_rate",
    "avg_exit_velo",
    "hard_hit_rate",
)
FIELDER_KEYS = ("outs_above_average", "error_rate", "arm_hold_rate", "dp_run_value")
#: The three arm keys the fielder model shrinks toward. Without them a thin arm is pulled
#: toward 0.0, and a 0 thrown-out rate is the weakest arm in the league. AVG skips NULL:
#: an outfielder without a block (he fielded no chance) or without a velocity does not
#: pull his position's mean. An infield row's two pool-derived keys come out null (the
#: block is never filled there); its ``arm_strength`` is the infield velocity, which the
#: aggregator fills for every position.
FIELDER_ARM_KEYS = ("arm_advancement_prevention", "arm_thrown_out_rate", "arm_strength")
#: The Savant keys the fielder model shrinks toward, per position. Every fielding position
#: except the catcher gets Savant's outs above average per 100 chances; the three outfield
#: positions also get the three jump parts. AVG skips NULL: an outfielder without a jump
#: row does not pull the mean.
FIELDER_SAVANT_KEYS: dict[str, tuple[str, ...]] = {
    "C": (),
    "1B": ("savant_oaa_per_100",),
    "2B": ("savant_oaa_per_100",),
    "3B": ("savant_oaa_per_100",),
    "SS": ("savant_oaa_per_100",),
    "LF": ("savant_oaa_per_100", "jump_reaction_ft", "jump_burst_ft", "jump_route_ft"),
    "CF": ("savant_oaa_per_100", "jump_reaction_ft", "jump_burst_ft", "jump_route_ft"),
    "RF": ("savant_oaa_per_100", "jump_reaction_ft", "jump_burst_ft", "jump_route_ft"),
}
FIELDER_POSITIONS = ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF")
BASERUNNER_KEYS = (
    "sprint_speed",
    "extra_base_attempt_rate",
    "extra_base_success_rate",
    "sb_success_rate",
)
STEAL_RUNNER_KEYS = (
    "steal_attempt_rate",
    "steal_attempt_rate_2b",
    "steal_success_rate",
    "steal_success_rate_2b",
)
PITCHER_HOLD_KEYS = ("sb_against_per_9", "cs_rate_forced", "steal_attempt_rate_allowed")
CATCHER_KEYS = ("framing_runs", "blocking_runs", "cs_rate")
#: The manager average weights each manager-season by its games. It is the manager
#: engine's shrinkage target and the steal weight's measured denominator
#: (``steal_order_rate_per_1b_opp``). A column that is NULL on every row (hit-and-run,
#: the double switch) averages to NULL, which the engine reads as 0.0, the same value the
#: profiles carry for it.
MANAGER_KEYS = (
    "starter_avg_pitch_count",
    "starter_pull_pct_before_100",
    "closer_entry_leverage_index",
    "high_leverage_reliever_rate",
    "opener_usage_rate",
    "bulk_innings_rate",
    "available_reliever_usage_rate",
    "steal_order_rate_per_1b_opp",
    "hit_and_run_rate_per_opportunity",
    "sac_bunt_rate_high_leverage",
    "sac_bunt_rate_low_leverage",
    "squeeze_play_rate_per_3b_opp",
    "pinch_hit_rate_vs_same_hand",
    "pinch_hit_rate_high_leverage",
    "defensive_sub_rate_late_innings",
    "double_switch_rate_per_reliever_change",
    "platoon_advantage_exploitation_rate",
)


def _mean(col: str) -> tuple[str, str]:
    """Return the JSON key ``col`` and the SQL of its plain mean over the full-sample rows."""
    return col, f"AVG({col})"


def _game_weighted_mean(col: str) -> tuple[str, str]:
    """Return the JSON key ``col`` and the SQL of its mean weighted by each row's games."""
    return col, (
        f"SUM({col} * sample_games) / NULLIF(SUM(CASE WHEN {col} IS NOT NULL "
        f"THEN sample_games END), 0)"
    )


def league_average_rows(conn: duckdb.DuckDBPyConnection) -> list[tuple[str, str, str, list]]:
    """Return the rows to write: (entity type, source table, extra filter, keys and their SQL).

    The table's columns decide the optional keys, so a database without migrations 0029
    and 0030, or a fixture that builds only some tables, still gets its league averages.
    A steal row is written only when its table exists.
    """
    brm_cols = duck_columns(conn, "derived", "baserunner_season_metrics")
    bss_cols = duck_columns(conn, "derived", "baserunner_steal_metrics")
    psm_cols = duck_columns(conn, "derived", "pitcher_steal_metrics")
    fsm_cols = duck_columns(conn, "derived", "fielder_season_metrics")

    rows: list[tuple[str, str, str, list]] = [
        ("pitcher", "derived.pitcher_season_metrics", "", [_mean(c) for c in PITCHER_KEYS]),
        ("batter", "derived.batter_season_metrics", "", [_mean(c) for c in BATTER_KEYS]),
    ]
    # One fielder row per position, so the shrinkage target is the position's own: a first
    # baseman is not pulled toward the outfield's average. A key is written only when the
    # fielder table carries its column.
    for position in FIELDER_POSITIONS:
        keys = list(FIELDER_KEYS)
        keys += [c for c in FIELDER_ARM_KEYS if c in fsm_cols]
        keys += [c for c in FIELDER_SAVANT_KEYS[position] if c in fsm_cols]
        rows.append(
            (
                f"fielder_{position}",
                "derived.fielder_season_metrics",
                f"position = '{position}'",
                [_mean(c) for c in keys],
            )
        )
    # The runner's extra-base attempt rate above expectation (migration 0029), so the
    # advancement model can shrink a thin runner's figure toward the league's.
    keys = list(BASERUNNER_KEYS)
    if "xb_attempt_rate_above_expected" in brm_cols:
        keys.append("xb_attempt_rate_above_expected")
    rows.append(("baserunner", "derived.baserunner_season_metrics", "", [_mean(c) for c in keys]))
    # The steal-runner and pitcher-hold rows: the shrinkage target the two steal engines
    # read. Savant's lead boards load at a minimum of one initiation, so a 20-initiation
    # lead must not be read at face value; the lead keys join when the migration 0029
    # columns exist.
    if bss_cols:
        keys = list(STEAL_RUNNER_KEYS)
        if {"lead_primary_ft", "lead_jump_ft"} <= bss_cols:
            keys += ["lead_primary_ft", "lead_jump_ft"]
        rows.append(
            ("baserunner_steal", "derived.baserunner_steal_metrics", "", [_mean(c) for c in keys])
        )
    if psm_cols:
        keys = list(PITCHER_HOLD_KEYS)
        if {"lead_allowed_primary_ft", "lead_allowed_jump_ft"} <= psm_cols:
            keys += ["lead_allowed_primary_ft", "lead_allowed_jump_ft"]
        rows.append(
            ("pitcher_steal", "derived.pitcher_steal_metrics", "", [_mean(c) for c in keys])
        )
    rows.append(("catcher", "derived.catcher_season_metrics", "", [_mean(c) for c in CATCHER_KEYS]))
    rows.append(
        (
            "manager",
            "derived.manager_season_metrics",
            "",
            [_game_weighted_mean(c) for c in MANAGER_KEYS],
        )
    )
    return rows


def league_average_sql(
    entity_type: str, table: str, where: str, keys: list, season_list: str
) -> str:
    """Return the ``INSERT OR REPLACE`` of one entity type's league-average row per season."""
    pairs = ",\n                        ".join(f"'{key}', {expr}" for key, expr in keys)
    position = f"{where}\n                  AND " if where else ""
    return f"""
                INSERT OR REPLACE INTO derived.league_averages
                SELECT
                    '{entity_type}' AS entity_type, season,
                    JSON_OBJECT(
                        {pairs}
                    ) AS profile_json,
                    CURRENT_TIMESTAMP AS updated_at
                FROM {table}
                WHERE {position}season IN ({season_list})
                  AND below_minimum_sample = FALSE
                GROUP BY season
            """


def compute_league_averages(conn: duckdb.DuckDBPyConnection, seasons: list[int]) -> None:
    """Write the league-average rows of ``seasons`` into ``derived.league_averages``.

    The function creates the table when it is absent.
    """
    conn.execute(LEAGUE_AVG_DDL)
    season_list = sql_seasons(seasons)
    for entity_type, table, where, keys in league_average_rows(conn):
        conn.execute(league_average_sql(entity_type, table, where, keys, season_list))
    log.info("League averages computed for seasons: %s", seasons)
