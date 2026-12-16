"""Aggregate the catcher season profiles: framing, blocking and throwing by base.

Framing is the called strikes a catcher gains beyond what the pitch location
predicts. Blocking is the wild pitches and passed balls he prevents. Three
functions in ``profiles/score_catcher_pitches.py`` read ``raw.pitches`` and write
``_tmp_framing``, ``_tmp_blocking`` and ``_tmp_catcher_throwing``. The aggregate
joins them with two Savant boards into ``derived.catcher_season_metrics``.
``compute_catcher_uncaught_k3`` (``profiles/fill_late_columns.py``) then updates
those rows with the uncaught third strike.
"""

from __future__ import annotations

import logging
from datetime import date

import duckdb

from profiles.clear_seasons import delete_season_rows
from profiles.constants import MIN_CATCHER_SB_ATTEMPTS
from profiles.keep_one_cutoff import refuse_a_mixed_cutoff, stamp_one_cutoff
from profiles.read_sources import savant_season_sql
from profiles.write_temp_tables import ensure_placeholder_tables

log = logging.getLogger("player_profile_computor")


#: The three temp tables the catcher aggregate joins (FULL OUTER JOIN), each as
#: a CREATE TABLE IF NOT EXISTS placeholder:
#:   _tmp_framing            <- built by compute_catcher_framing
#:   _tmp_blocking           <- built by compute_catcher_blocking
#:   _tmp_catcher_throwing   <- built by compute_catcher_throwing
#: The framing and blocking functions return early, with no table, when the
#: sample is too small or the fit fails. The empty placeholder keeps the join
#: working and adds no fake row.
_CATCHER_PLACEHOLDER_DDL = {
    "_tmp_framing": """
        CREATE TABLE IF NOT EXISTS _tmp_framing (
            catcher_id INTEGER, season SMALLINT,
            called_pitches INTEGER, called_strikes INTEGER,
            expected_called_strikes FLOAT, strikes_above_average FLOAT,
            framing_runs FLOAT,
            framing_low FLOAT, framing_high FLOAT,
            framing_inside FLOAT, framing_outside FLOAT,
            shadow_zone_strike_rate FLOAT, heart_zone_strike_rate FLOAT
        )
    """,
    "_tmp_blocking": """
        CREATE TABLE IF NOT EXISTS _tmp_blocking (
            catcher_id INTEGER, season SMALLINT,
            expected_pbwp FLOAT, actual_pbwp INTEGER,
            blocks_above_average FLOAT, blocking_runs FLOAT,
            blocks_aa_bounced FLOAT, blocks_aa_high FLOAT,
            blocks_aa_lateral FLOAT
        )
    """,
    "_tmp_catcher_throwing": """
        CREATE TABLE IF NOT EXISTS _tmp_catcher_throwing (
            catcher_id INTEGER, season SMALLINT,
            sb_attempts_faced INTEGER, cs_total INTEGER,
            sb_attempts_2b INTEGER, cs_rate_2b FLOAT,
            sb_attempts_3b INTEGER, cs_rate_3b FLOAT,
            cs_rate FLOAT, sb_allowed_rate FLOAT,
            sb_opportunities_pa INTEGER,
            steal_attempt_rate_against FLOAT
        )
    """,
}


def aggregate_catcher_season_metrics(
    conn: duckdb.DuckDBPyConnection, seasons: list[int], asof: date | None = None
) -> None:
    """Join the framing, blocking and throwing temp tables and two Savant
    boards into ``derived.catcher_season_metrics``.

    The temp tables carry no date; their builders already cut them at
    ``asof``. The Savant pop-time and catcher-throwing boards carry only a
    season number, so each join takes the Savant season shift
    (``savant_season_sql``): a season that ended before the cutoff joins
    its own row, and the season that contains the cutoff joins the prior
    season's row, because its own row is still growing. Arm strength and
    pop time repeat from year to year, so the substitute costs little.
    """
    log.info("Aggregating catcher season metrics …")
    asof_date = asof or date.today()
    asof_sql = asof_date.isoformat()
    savant_season = savant_season_sql("COALESCE(f.season, b.season, t.season)", asof)

    # The framing or blocking function skips its table on a small sample;
    # the FULL OUTER JOIN needs all three.
    ensure_placeholder_tables(conn, _CATCHER_PLACEHOLDER_DDL)

    refuse_a_mixed_cutoff(conn, "derived.catcher_season_metrics", seasons, asof_date)

    delete_season_rows(conn, "derived.catcher_season_metrics", seasons, asof)

    conn.execute(f"""
            INSERT INTO derived.catcher_season_metrics (
                player_id, season,
                pitches_received_total, called_pitches, called_strikes,
                expected_called_strikes, strikes_above_average, framing_runs,
                framing_low, framing_high, framing_inside, framing_outside,
                shadow_zone_strike_rate, heart_zone_strike_rate,
                expected_pbwp, actual_pbwp, blocks_above_average, blocking_runs,
                blocks_aa_bounced, blocks_aa_high, blocks_aa_lateral,
                pop_time_mean, pop_time_std, arm_strength_mean,
                sb_attempts_faced, cs_total, cs_rate, sb_allowed_rate,
                sb_attempts_2b, cs_rate_2b, sb_attempts_3b, cs_rate_3b,
                steal_attempt_rate_against,
                pickoff_attempts, pickoff_successes, pickoff_rate,
                below_minimum_sample, updated_at, asof_date
            )

            SELECT
                COALESCE(f.catcher_id, b.catcher_id, t.catcher_id) AS player_id,
                COALESCE(f.season, b.season, t.season) AS season,

                -- Framing
                f.called_pitches            AS pitches_received_total,
                f.called_pitches,
                f.called_strikes,
                f.expected_called_strikes,
                f.strikes_above_average,
                f.framing_runs,
                f.framing_low,
                f.framing_high,
                f.framing_inside,
                f.framing_outside,
                -- SIM-408: zone-framing strike rates (catcher engine)
                f.shadow_zone_strike_rate,
                f.heart_zone_strike_rate,

                -- Blocking
                b.expected_pbwp,
                CAST(b.actual_pbwp AS INTEGER) AS actual_pbwp,
                b.blocks_above_average,
                b.blocking_runs,
                b.blocks_aa_bounced,
                b.blocks_aa_high,
                b.blocks_aa_lateral,

                -- Throwing
                -- SIM-530: pop time is now MEASURED, not inferred.
                --
                -- What stood here was a proxy: 2.0 + (0.25 - cs_rate) * 2.0.
                -- That is a deterministic function of the caught-stealing rate,
                -- and the catcher engine weights BOTH pop time (0.900) and
                -- cs_rate (0.600) inside the same throwing sub-score. So the
                -- heaviest feature in that sub-score carried no information the
                -- second one did not already carry — it was cs_rate wearing a
                -- different name and a seconds unit. Savant measures the real
                -- thing. The proxy survives only as the last fallback, so a
                -- catcher Savant has no row for still gets a value rather than
                -- dropping out of the sub-score.
                COALESCE(
                    spt.pop_time_2b,
                    sct.pop_time,
                    CASE WHEN t.cs_rate IS NOT NULL
                         THEN 2.0 + (0.25 - t.cs_rate) * 2.0 END
                )                               AS pop_time_mean,
                0.08                            AS pop_time_std,
                -- SIM-530: NULL on all 420 catcher-seasons in the pool window,
                -- while the engine weights it at 0.800 inside the throwing
                -- sub-score. Pop time is the primary source (it covers 99 of
                -- our 100 catchers for 2024 at no minimum); the catcher-throwing
                -- board is the fallback for the rest.
                COALESCE(spt.arm_strength, sct.arm_strength)
                                                AS arm_strength_mean,
                CAST(t.sb_attempts_faced AS INTEGER),
                CAST(t.cs_total AS INTEGER),
                t.cs_rate,
                t.sb_allowed_rate,
                CAST(t.sb_attempts_2b AS INTEGER),
                t.cs_rate_2b,
                CAST(t.sb_attempts_3b AS INTEGER),
                t.cs_rate_3b,

                -- SIM-073 deterrence rate (PA-level steal-attempt rate).
                -- Min-sample guard already enforced inside _tmp_catcher_throwing
                -- (NULL when sb_opportunities_pa < 100).
                t.steal_attempt_rate_against,

                -- Pickoffs (not yet computed — placeholder)
                NULL::INTEGER AS pickoff_attempts,
                NULL::INTEGER AS pickoff_successes,
                NULL::FLOAT   AS pickoff_rate,

                -- Meta
                (COALESCE(CAST(t.sb_attempts_faced AS INTEGER), 0) < {MIN_CATCHER_SB_ATTEMPTS})
                    AS below_minimum_sample,
                CURRENT_TIMESTAMP AS updated_at,
                DATE '{asof_sql}' AS asof_date

            FROM _tmp_framing f
            FULL OUTER JOIN _tmp_blocking b
                ON f.catcher_id = b.catcher_id AND f.season = b.season
            FULL OUTER JOIN _tmp_catcher_throwing t
                ON COALESCE(f.catcher_id, b.catcher_id) = t.catcher_id
                AND COALESCE(f.season, b.season) = t.season
            -- SIM-530/537: the measured arm. The key is a FULL OUTER JOIN
            -- coalesce, and a join condition cannot reference a SELECT
            -- alias, so the coalesce is repeated here on purpose. The
            -- season on the right of `=` is the season-shift substitution
            -- described above — unshifted when asof is None.
            LEFT JOIN pg.raw.savant_poptime spt
                ON spt.player_id = COALESCE(f.catcher_id, b.catcher_id, t.catcher_id)
               AND spt.season    = {savant_season}
            LEFT JOIN pg.raw.savant_catcher_throwing sct
                ON sct.player_id = COALESCE(f.catcher_id, b.catcher_id, t.catcher_id)
               AND sct.season    = {savant_season}
        """)
    stamp_one_cutoff(conn, "derived.catcher_season_metrics", asof_sql)

    # The aggregate is the temp tables' only reader.
    for t in _CATCHER_PLACEHOLDER_DDL:
        conn.execute(f"DROP TABLE IF EXISTS {t}")

    log.info("  Catcher season metrics aggregated.")
