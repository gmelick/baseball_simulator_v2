"""Choose the seasons: the pool window, the recency reference and the seasons a pool build writes.

The pool window is the last three completed seasons and the current one. The bundle
exports it, and the intentional-walk rates cover it. The incremental-rebuild gate skips
a season whose source rows and builder version have not changed since its last build
(``sim.pool_build_metadata``).
"""

from __future__ import annotations

import logging

import duckdb

from pools.record_builds import POOL_BUILDER_VERSION, source_state
from pools.weight_by_recency import reweight_to_reference

log = logging.getLogger("player_profile_computor")


#: The pool window: the last three COMPLETED seasons plus the current one, so the 4
#: newest seasons in the pool. The fourth season thickens the thinnest cells of the
#: fielding draw's base-out filter, with little drift in the frequencies, at a higher
#: scoring cost per plate appearance (``validation/pool_window_census.py`` measures both).
#: ``tests/acceptance/bands.py`` ``POOL_WINDOW`` must name as many seasons.
RECENCY_FLOOR_SEASONS = 4


def last_n_seasons(con: duckdb.DuckDBPyConnection, n: int = RECENCY_FLOOR_SEASONS) -> list[int]:
    """The ``n`` newest seasons in ``sim.pitch_pool``, oldest first.

    With the default ``n`` these are the pool window: the bundle build exports them, and
    :func:`pools.build_ibb_rates.build_ibb_rates` covers them.
    """
    seasons = [
        int(r[0])
        for r in con.execute(
            "SELECT DISTINCT season FROM sim.pitch_pool ORDER BY season DESC"
        ).fetchall()
    ]
    return sorted(seasons[:n])


def canonical_ref_season(conn, seasons: list[int]) -> int:
    """The recency reference season of a pool build.

    It is the newest of the seasons this run asks for and of every
    ``recency_ref_season`` already recorded in ``sim.pool_build_metadata``, so
    the pools that one run builds share one reference. The first nightly of a
    new year moves it to the new year; :func:`reweight_to_reference` then
    moves the rows of the older seasons. With no metadata table, the reference
    is the newest season asked for.
    """
    ref = max(seasons)
    try:
        prev = conn.execute(
            "SELECT MAX(recency_ref_season) FROM sim.pool_build_metadata"
        ).fetchone()[0]
    except Exception:
        prev = None
    if prev is not None:
        ref = max(ref, int(prev))
    return ref


def seasons_to_build(
    conn, pool_name: str, seasons: list[int], incremental: bool, season_expr: str = "season"
) -> tuple[list[int], int] | None:
    """Return ``(seasons, ref_season)`` for a build of ``sim.<pool_name>``, or None.

    ``seasons`` are the ones the build writes. None means the incremental gate
    found every season fresh, so the build skips. Either way, every row of the
    other seasons first takes the weight of ``ref_season``
    (:func:`reweight_to_reference`). ``season_expr`` is the SQL season the
    build's recency weight reads.
    """
    # The reference reads the FULL season list, before the incremental gate narrows it.
    ref_season = canonical_ref_season(conn, seasons)
    if incremental:
        seasons = seasons_needing_rebuild(conn, pool_name, seasons)
    reweight_to_reference(conn, pool_name, ref_season, seasons, season_expr)
    if incremental and not seasons:
        log.info("Building sim.%s … all seasons fresh; skipped.", pool_name)
        return None
    log.info("Building sim.%s … (seasons=%s)", pool_name, seasons)
    return seasons, ref_season


def seasons_needing_rebuild(conn, pool_name: str, seasons: list[int]) -> list[int]:
    """The seasons whose source or builder changed since their last build.

    A season is fresh (skipped) only when all three hold:
      * the recorded ``source_max_game_date`` is ``>=`` the current
        ``MAX(game_date)`` in ``pg.raw.pitches`` (the date has not advanced);
      * the recorded ``source_row_count`` equals the current source row count
        (which catches a late or double-header row on a date already seen);
      * the season was built by the running ``POOL_BUILDER_VERSION`` (the
        watermark sees only the source data, so a FORMULA change needs this
        guard to land on the incremental path).

    A season with no metadata row (or no metadata table, or a row with no
    ``source_row_count``) is built.
    """
    try:
        meta = {
            row[0]: (row[1], row[2], row[3])
            for row in conn.execute(
                "SELECT season, source_max_game_date, source_row_count, builder_version "
                "FROM sim.pool_build_metadata WHERE pool_name = ?",
                [pool_name],
            ).fetchall()
        }
    except Exception:
        return list(seasons)
    stale: list[int] = []
    for s in seasons:
        src_max, src_cnt = source_state(conn, s)
        prev = meta.get(s)
        if prev is None:
            stale.append(s)
            continue
        prev_max, prev_cnt, prev_builder = prev
        if src_max is None or prev_max is None:
            stale.append(s)
            continue
        date_advanced = src_max > prev_max
        count_changed = prev_cnt is None or src_cnt != prev_cnt
        builder_changed = prev_builder != POOL_BUILDER_VERSION
        if date_advanced or count_changed or builder_changed:
            stale.append(s)
    return stale
