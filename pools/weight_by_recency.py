"""Weight each pool row by the age of its season; re-weight the kept rows to a new reference."""

from __future__ import annotations

import logging

from profiles.sql import sql_seasons

log = logging.getLogger("player_profile_computor")


RECENCY_RECENT_SEASONS = 2  # seasons that get the peak weight, the reference included


RECENCY_DECAY = 0.75  # the weight's factor per season beyond the recent seasons


RECENCY_FLOOR = 0.25  # the smallest weight of an old season


RECENCY_PEAK = 2.0  # the weight of the recent seasons


def recency_weight(season: int, ref_season: int) -> float:
    """The sampling recency weight of a row from ``season`` against ``ref_season``.

    The weight is 2.0 for the reference season and the season before it, then
    x0.75 for each older season, with a floor of 0.25. :func:`recency_weight_sql`
    writes the same formula into the pool builds' SQL.
    """
    age = ref_season - season
    if age <= RECENCY_RECENT_SEASONS - 1:
        return RECENCY_PEAK
    return max(
        RECENCY_FLOOR, RECENCY_PEAK * (RECENCY_DECAY ** (age - (RECENCY_RECENT_SEASONS - 1)))
    )


def recency_weight_sql(season_expr: str, ref_season: int) -> str:
    """The SQL ``CASE`` form of :func:`recency_weight` for the season column ``season_expr``."""
    age = f"({ref_season} - {season_expr})"
    return (
        f"CASE WHEN {age} <= {RECENCY_RECENT_SEASONS - 1} THEN {RECENCY_PEAK} "
        f"ELSE GREATEST({RECENCY_FLOOR}, {RECENCY_PEAK} * "
        f"POWER({RECENCY_DECAY}, {age} - {RECENCY_RECENT_SEASONS - 1})) END"
    )


def reweight_to_reference(
    conn, pool_name: str, ref_season: int, rebuilt: list[int], season_expr: str = "season"
) -> int:
    """Give every row of ``sim.<pool_name>`` outside ``rebuilt`` the weight of ``ref_season``.

    A row stores the weight of the reference season it was built under. The
    first nightly of a new year moves the reference but rebuilds only the new
    season, so the older rows still hold the old weights. The first UPDATE
    rewrites them; the second gives their build records the new reference.
    Each writes only the rows that differ, so a night with no move writes
    nothing. The builder replaces the ``rebuilt`` seasons itself. Returns the
    number of pool rows rewritten.
    """
    expr = recency_weight_sql(season_expr, ref_season)
    others = f" AND season NOT IN ({sql_seasons(rebuilt)})" if rebuilt else ""
    row = conn.execute(
        f"UPDATE sim.{pool_name} SET recency_weight = {expr} "
        f"WHERE recency_weight IS DISTINCT FROM CAST({expr} AS FLOAT){others}"
    ).fetchone()
    try:
        conn.execute(
            "UPDATE sim.pool_build_metadata SET recency_ref_season = ? "
            f"WHERE pool_name = ? AND recency_ref_season IS DISTINCT FROM ?{others}",
            [ref_season, pool_name, ref_season],
        )
    except Exception:  # no build-record table: nothing to record
        pass
    changed = int(row[0]) if row else 0
    if changed:
        log.info(
            "  sim.%s: %d rows re-weighted to the %d reference season.",
            pool_name,
            changed,
            ref_season,
        )
    return changed
