"""Build the steal-opportunity pool, ``sim.steal_opportunity_pool``.

One row per pitch with a runner who can steal, the pickoff rows included. The steal
draw and the pickoff draw sample it.
"""

from __future__ import annotations

import logging

import duckdb

from db.introspect import duck_columns, duck_relation_readable
from db.statcast_codes import sql_steal_attempt, sql_steal_success
from pools.choose_seasons import seasons_to_build
from pools.label_game_state import sql_score_diff
from pools.record_builds import record_pool_build
from pools.replace_pool_rows import replace_pool_rows
from pools.weight_by_recency import recency_weight_sql
from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")


#: The two columns migration 0031 appends to sim.steal_opportunity_pool.
STEAL_POOL_0031_COLUMNS: tuple[str, ...] = ("pitch_class", "is_pickoff_row")


#: The migration file that adds them.
MIGRATION_0031 = "db/migrations/duckdb/0031_sim554_steal_pool_pitch_class.sql"


def _require_steal_pool_0031(conn) -> None:
    """Raise ``RuntimeError`` when sim.steal_opportunity_pool lacks the migration-0031 columns.

    The nightly job applies no DuckDB migration. On an un-migrated table the
    builder's positional INSERT fails. The pools' transaction (SIM-661) then
    rolls the DELETE back, so the rows stay. With ``own_transaction=False``
    the caller's rollback keeps them (the steal pool rebuild script rolls
    back on any error). The builder still calls this probe before the DELETE:
    the probe refuses the build and names the migration to apply.

    A database with no such table has no rows to lose: the probe passes, and
    the DELETE then fails on the missing table by itself.
    """
    have = duck_columns(conn, "sim", "steal_opportunity_pool", this_file_only=True)
    if not have:
        return
    missing = [c for c in STEAL_POOL_0031_COLUMNS if c not in have]
    if missing:
        raise RuntimeError(
            f"sim.steal_opportunity_pool has no {', '.join(missing)} column: apply "
            f"{MIGRATION_0031} before the pool build (SIM-554). No row was deleted."
        )


def build_steal_opportunity_pool(
    conn: duckdb.DuckDBPyConnection,
    seasons: list[int],
    incremental: bool = False,
    *,
    own_transaction: bool = True,
) -> None:
    """Rebuild ``sim.steal_opportunity_pool``: one row per pitch where a steal was POSSIBLE.

    ``sim.stolen_base_pool`` holds only ATTEMPTS, so a draw over it attempts
    a steal every time: it has no denominator. This pool keeps the
    ``attempted`` flag beside ``success``, so ONE draw answers both "does
    the runner go" and "safe or caught". The catcher then affects the
    DECISION, not only the outcome.

    An opportunity is a pair: the LEAD runner and the open base ahead of
    him, as in the live decision.
      * A runner on 1B with 2B open -> target_base 2 (the runner on 1B).
      * A runner on 2B with 3B open -> target_base 3 (the runner on 2B).
        This includes 1B+2B, where the lead runner drives a double steal.
    Steals of home are out of scope.

    Each pitch row carries its pitch class (``pitch_class``, the pitch
    pool's ``outcome_type``); the steal draw after the pitch filters on it.

    A pickoff outcome (an out or an error) whose plate appearance holds no
    pitch of its pair becomes a PICKOFF ROW of its own: the throw came
    before the first pitch. A pickoff row has ``is_pickoff_row`` TRUE,
    ``pitch_id`` the negative of the play record's id, ``pitch_number`` 0
    and the count 0-0, because the count at the throw is not stored. It
    holds the outs and the score before the throw, is never attempted, and
    has a NULL ``pitch_class``. An outcome with a pitch of its pair tags
    that pitch and makes no row, so no outcome counts twice. A pickoff
    row's catcher is the one on the nearest pitch of the same half-inning,
    the earlier plate appearance on a tie. With no such pitch, the catcher
    is NULL.

    With ``incremental``, only the seasons whose source or builder changed
    rebuild. The delete and the insert run in one transaction
    (:func:`replace_pool_rows`); a caller that keeps its own undo passes
    ``own_transaction=False``.

    ⚠ The INSERT is positional (no column list): the SELECT order MUST match
    the DDL column order in db/schemas/02_duckdb_schema.sql. The builder
    refuses a table without the migration-0031 columns BEFORE it deletes
    anything (:func:`_require_steal_pool_0031`). If the INSERT fails anyway,
    the transaction keeps the rows.
    """
    plan = seasons_to_build(conn, "steal_opportunity_pool", seasons, incremental)
    if plan is None:
        return
    seasons, ref_season = plan
    season_list = sql_seasons(seasons)
    recency_expr = recency_weight_sql("f.season", ref_season)
    pickoff_recency_expr = recency_weight_sql("e.season", ref_season)
    pickoff_cte = _pickoff_outcomes_cte(conn, season_list)

    # Probe before the DELETE: the refusal names the missing migration. The
    # transaction also keeps the rows when the positional INSERT fails.
    _require_steal_pool_0031(conn)

    replace_pool_rows(
        conn,
        "steal_opportunity_pool",
        f"""
            INSERT INTO sim.steal_opportunity_pool

            -- SIM-554: MATERIALIZED, so the Postgres pitch rows are read once.
            -- Two CTEs read this one (f and the pickoff rows' anti-join); an
            -- inlined CTE would read the season's pitches once for each.
            WITH opportunities AS MATERIALIZED (
                SELECT
                    pp.pitch_id,
                    rp.game_pk,
                    rp.at_bat_number,
                    rp.pitch_number,
                    rp.game_date,
                    rp.season,
                    -- The lead stealable runner: 1B when 2B is open, else the
                    -- runner on 2B (3B is open by the WHERE below).
                    CASE
                        WHEN rp.on_1b IS NOT NULL AND rp.on_2b IS NULL THEN rp.on_1b
                        ELSE rp.on_2b
                    END::INTEGER                    AS runner_id,
                    rp.pitcher::INTEGER             AS pitcher_id,
                    rp.fielder_2::INTEGER           AS catcher_id,
                    CASE
                        WHEN rp.on_1b IS NOT NULL AND rp.on_2b IS NULL THEN 2
                        ELSE 3
                    END::SMALLINT                   AS target_base,
                    rp.inning::SMALLINT             AS inning,
                    rp.outs::SMALLINT               AS outs,
                    rp.balls::SMALLINT              AS count_balls,
                    rp.strikes::SMALLINT            AS count_strikes,
                    {sql_score_diff("rp.")}
                                                    AS score_diff,
                    -- The flags for THIS pair's target base only: an attempt of
                    -- another base on the same pitch is a different decision.
                    -- SIM-506: the labels OR the `events` column in — a PA-ending
                    -- caught stealing lives ONLY there (measured disjoint from the
                    -- sb_* columns; 43% of 2B caught stealings). Columns alone
                    -- read the pool 87.6% safe against a real ~82.7%.
                    -- SIM-507: a strikeout_double_play is a K + a caught runner —
                    -- measured 2023: 100 of 100 rows sit in an opportunity shape
                    -- (97 target-2, 3 target-3), so the pair's target is the
                    -- caught runner's target. Attempted, never successful.
                    CASE
                        WHEN rp.on_1b IS NOT NULL AND rp.on_2b IS NULL
                            THEN {sql_steal_attempt("2b", "rp.")}
                              OR COALESCE(rp.events = 'strikeout_double_play', FALSE)
                        ELSE {sql_steal_attempt("3b", "rp.")}
                              OR COALESCE(rp.events = 'strikeout_double_play', FALSE)
                    END                             AS attempted,
                    CASE
                        WHEN rp.on_1b IS NOT NULL AND rp.on_2b IS NULL
                            THEN {sql_steal_success("2b", "rp.")}
                        ELSE {sql_steal_success("3b", "rp.")}
                    END                             AS success,
                    -- SIM-554: the class of the pitch the row rode.
                    pp.outcome_type                 AS pitch_class
                FROM pg.raw.pitches rp
                JOIN sim.pitch_pool pp
                    ON pp.game_pk       = rp.game_pk
                   AND pp.at_bat_number = rp.at_bat_number
                   AND pp.pitch_number  = rp.pitch_number
                WHERE rp.data_quality_flag = FALSE
                  AND rp.season IN ({season_list})
                  AND rp.outs BETWEEN 0 AND 2
                  AND (
                        (rp.on_1b IS NOT NULL AND rp.on_2b IS NULL)
                     OR (rp.on_2b IS NOT NULL AND rp.on_3b IS NULL)
                  )
            ),
            -- SIM-507: pickoff outcomes per (plate appearance, target), from
            -- raw.play_events. Precedence: an out beats an error in the same
            -- plate appearance (both in one PA is a couple of rows a season).
            pickoffs AS (
                {pickoff_cte}
            ),
            po AS (
                SELECT game_pk, at_bat_number, target_base,
                       MAX(is_out_i) AS po_out,
                       MAX(is_adv_i) AS po_adv,
                       MAX(is_err_i) AS po_err
                FROM pickoffs
                WHERE target_base IS NOT NULL
                GROUP BY game_pk, at_bat_number, target_base
            ),
            -- SIM-507: attribute each PA's pickoff outcome to ONE opportunity
            -- pitch (the first non-attempted pitch of the pair). Which pitch
            -- carries the label does not matter to the draw — only the count
            -- of labeled rows over opportunity rows does — but keeping it off
            -- attempted rows avoids a steal/pickoff collision on one row.
            f AS (
                SELECT
                    o.*,
                    po.po_out, po.po_adv, po.po_err,
                    ROW_NUMBER() OVER (
                        PARTITION BY o.game_pk, o.at_bat_number, o.target_base
                        ORDER BY o.attempted ASC, o.pitch_number ASC
                    ) AS rn
                FROM opportunities o
                LEFT JOIN po
                    ON po.game_pk       = o.game_pk
                   AND po.at_bat_number = o.at_bat_number
                   AND po.target_base   = o.target_base
                WHERE o.runner_id IS NOT NULL
                  AND o.pitcher_id IS NOT NULL
            ),
            -- SIM-554: the pickoff OUTCOMES (an out or an error; most throws
            -- have neither) with a pair, a runner and a thrower, whose plate
            -- appearance holds no pitch of that pair among the rows f keeps.
            -- Each becomes one pickoff row. An outcome with such a pitch is
            -- tagged on it above and makes no row: never both.
            pickoff_events AS (
                SELECT e.*
                FROM pickoffs e
                WHERE (e.is_out_i = 1 OR e.is_err_i = 1)
                  AND e.target_base IS NOT NULL
                  AND e.runner_id IS NOT NULL
                  AND e.pitcher_id IS NOT NULL
                  AND NOT EXISTS (
                        SELECT 1 FROM opportunities o
                        WHERE o.game_pk       = e.game_pk
                          AND o.at_bat_number = e.at_bat_number
                          AND o.target_base   = e.target_base
                          AND o.runner_id  IS NOT NULL
                          AND o.pitcher_id IS NOT NULL
                  )
            ),
            -- SIM-554: the play record names no catcher. Take the catcher of
            -- the nearest pitch of the same half-inning: the fewest plate
            -- appearances away, the earlier one on a tie, its first pitch.
            -- Only the pickoff rows' games are read. A half-inning with no
            -- pitch leaves the catcher NULL; the sampler's catcher weight is
            -- then neutral.
            half_pitches AS (
                SELECT rp.game_pk, rp.inning, rp.inning_topbot,
                       rp.at_bat_number, rp.pitch_number,
                       rp.fielder_2::INTEGER AS catcher_id
                FROM pg.raw.pitches rp
                WHERE rp.season IN ({season_list})
                  AND rp.game_pk IN (SELECT game_pk FROM pickoff_events)
                  AND rp.fielder_2 IS NOT NULL
            ),
            pickoff_catcher AS (
                SELECT e.id AS event_id, h.catcher_id,
                       ROW_NUMBER() OVER (
                           PARTITION BY e.id
                           ORDER BY ABS(h.at_bat_number - e.at_bat_number),
                                    h.at_bat_number, h.pitch_number
                       ) AS rn
                FROM pickoff_events e
                JOIN half_pitches h
                    ON h.game_pk       = e.game_pk
                   AND h.inning        = e.inning
                   AND h.inning_topbot = e.inning_topbot
            )
            SELECT
                f.pitch_id, f.game_pk, f.at_bat_number, f.pitch_number,
                f.game_date, f.season,
                f.runner_id, f.pitcher_id, f.catcher_id,
                f.target_base, f.inning, f.outs,
                f.count_balls, f.count_strikes, f.score_diff,
                f.attempted, f.success,
                {recency_expr} AS recency_weight,
                (f.rn = 1 AND COALESCE(f.po_out, 0) = 1)  AS pickoff_out,
                (f.rn = 1 AND COALESCE(f.po_adv, 0) = 1)  AS pickoff_advancing,
                (f.rn = 1 AND COALESCE(f.po_err, 0) = 1
                    AND COALESCE(f.po_out, 0) = 0)        AS pickoff_error,
                -- SIM-554 (migration 0031): appended last, in the DDL's order.
                f.pitch_class,
                FALSE AS is_pickoff_row
            FROM f
            UNION ALL
            -- SIM-554: the pickoff rows, the same 23 columns in the same order.
            SELECT
                (-e.id)::BIGINT                           AS pitch_id,
                e.game_pk::INTEGER                        AS game_pk,
                e.at_bat_number::INTEGER                  AS at_bat_number,
                0                                         AS pitch_number,
                e.game_date                               AS game_date,
                e.season::SMALLINT                        AS season,
                e.runner_id::INTEGER                      AS runner_id,
                e.pitcher_id::INTEGER                     AS pitcher_id,
                pc.catcher_id                             AS catcher_id,
                e.target_base                             AS target_base,
                e.inning::SMALLINT                        AS inning,
                e.outs_before::SMALLINT                   AS outs,
                0::SMALLINT                               AS count_balls,
                0::SMALLINT                               AS count_strikes,
                {sql_score_diff("e.")}
                                                          AS score_diff,
                FALSE                                     AS attempted,
                FALSE                                     AS success,
                {pickoff_recency_expr}                    AS recency_weight,
                (e.is_out_i = 1)                          AS pickoff_out,
                (e.is_adv_i = 1)                          AS pickoff_advancing,
                (e.is_err_i = 1 AND e.is_out_i = 0)       AS pickoff_error,
                NULL::VARCHAR                             AS pitch_class,
                TRUE                                      AS is_pickoff_row
            FROM pickoff_events e
            LEFT JOIN pickoff_catcher pc
                ON pc.event_id = e.id
               AND pc.rn       = 1
        """,
        seasons,
        own_transaction=own_transaction,
    )
    log.info("  sim.steal_opportunity_pool done.")
    record_pool_build(conn, "steal_opportunity_pool", seasons, ref_season)


def _pickoff_outcomes_cte(conn: duckdb.DuckDBPyConnection, season_list: str) -> str:
    """Return the SQL of each pickoff throw, mapped to the pair of its held runner.

    The base state entering the play picks the pair:

      * A runner on 1B with 2B open -> the target-2 pair. An out at base 1
        is a plain pickoff. An out at base 2 is a picked-off caught
        stealing: the runner broke for the next base, and MLB scores a
        caught stealing.
      * A runner on 2B with 3B open -> the target-3 pair. An out at 2 is
        plain; an out at 3 is advancing.

    The query drops the throws that fit no pair: a runner held at 3B or
    thrown out at home, and a 1B pickoff with 1B and 2B both taken (the
    pool's row for that pitch belongs to the 2B runner). They are rare
    (about 0.006 a team-game), a residual like the steals of home. The
    relation is empty when ``pg.raw.play_events`` is absent (an old
    database, or a unit-test fixture).

    Each row also carries the throw's own facts: its id, the runner, the
    pitcher, the half-inning, and the outs and the score before the throw.
    The pool builder tags an outcome to one pitch of its pair in the plate
    appearance. An outcome with no such pitch (the throw came before the
    first pitch) becomes a pickoff row built from these columns. Every row
    is a throw; most throws have no outcome (``is_out_i`` and ``is_err_i``
    both 0).
    """
    if not duck_relation_readable(conn, "pg.raw.play_events"):
        return (
            "SELECT NULL::BIGINT AS id, NULL::INTEGER AS game_pk, "
            "NULL::INTEGER AS at_bat_number, NULL::DATE AS game_date, "
            "NULL::SMALLINT AS season, NULL::INTEGER AS runner_id, "
            "NULL::INTEGER AS pitcher_id, NULL::SMALLINT AS inning, "
            "NULL::VARCHAR AS inning_topbot, NULL::SMALLINT AS outs_before, "
            "NULL::SMALLINT AS bat_score, NULL::SMALLINT AS fld_score, "
            "NULL::SMALLINT AS target_base, 0 AS is_out_i, 0 AS is_adv_i, "
            "0 AS is_err_i WHERE FALSE"
        )
    return f"""
                SELECT
                    id, game_pk, at_bat_number, game_date, season,
                    runner_id, pitcher_id, inning, inning_topbot,
                    outs_before, bat_score, fld_score,
                    CASE
                        WHEN base = 1 AND (runners_state & 1) = 1
                             AND (runners_state & 2) = 0 THEN 2
                        WHEN base = 2 AND (runners_state & 1) = 1
                             AND (runners_state & 2) = 0 THEN 2
                        WHEN base = 2 AND (runners_state & 2) = 2
                             AND (runners_state & 4) = 0 THEN 3
                        WHEN base = 3 AND (runners_state & 2) = 2
                             AND (runners_state & 4) = 0 THEN 3
                    END::SMALLINT AS target_base,
                    CASE WHEN event_type = 'pickoff' AND is_out
                         THEN 1 ELSE 0 END AS is_out_i,
                    CASE WHEN event_type = 'pickoff' AND is_out AND (
                              (base = 2 AND (runners_state & 1) = 1
                                        AND (runners_state & 2) = 0)
                           OR (base = 3 AND (runners_state & 2) = 2
                                        AND (runners_state & 4) = 0))
                         THEN 1 ELSE 0 END AS is_adv_i,
                    CASE WHEN event_type = 'pickoff_error'
                         THEN 1 ELSE 0 END AS is_err_i
                FROM pg.raw.play_events
                WHERE event_type IN ('pickoff', 'pickoff_error')
                  AND season IN ({season_list})
        """
