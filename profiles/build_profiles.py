"""Run the nightly build: the player profiles, the defensive metrics and the simulation pools.

The build reads Postgres ``raw.*`` through DuckDB's postgres extension (attached read-only
as ``pg``). It writes the ``derived.*`` profile tables and the ``sim.*`` pools into the
DuckDB file. Each step is a plain function in ``profiles/`` or ``pools/`` that takes the
connection. :func:`run` opens the connection. :func:`build_all`, the recipe, calls the
steps in this order (the step numbers of ``profiles/__init__.py``):

1. Refuse a build that would leave a profile table at two cutoffs.
2. On a full rebuild, delete the seasons.
3. Build the profiles: the park factors, the pitchers (the arsenal mixture fit is the
   slowest step), the batters, the runners and the two steal tables, the managers.
4. Build the run-expectancy matrix.
5. Score each catcher pitch and each fielding play. The outfield and infield steps
   first fit their play models.
6. Add up each season: the fielders, then the catchers.
7. Fill the uncaught-third-strike slice of the catcher rows.

Then the recipe builds the pools, the outfield arm block of step 7 (it reads the
advancement pool), the intentional-walk rates and the plate-appearance situations.

Each builder of a stamped table stamps it at the cutoff after its insert (step 8). The
builders then check that no source row is dated after the cutoff (step 9). The command
(:func:`main`) then computes the league averages (step 10). Usage::

    python -m profiles.build_profiles --seasons 2026
    python -m profiles.build_profiles --seasons 2017 ... 2026 --full-rebuild

A partial rebuild must include the season in progress: every engine refuses a profile
table stamped at two dates (the one-cutoff rule, SIM-551).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import date

import duckdb

from pools.build_advancement_pool import build_advancement_opportunity_pool
from pools.build_batted_ball_pool import build_outcome_pool
from pools.build_ibb_rates import build_ibb_rates
from pools.build_pitch_pool import build_pitch_pool
from pools.build_steal_opportunity_pool import build_steal_opportunity_pool
from pools.build_stolen_base_pool import build_stolen_base_pool
from profiles.aggregate_catcher_seasons import aggregate_catcher_season_metrics
from profiles.aggregate_fielder_seasons import aggregate_fielder_season_metrics
from profiles.build_at_bat_situations import build_at_bat_situations
from profiles.build_batter_profiles import compute_batter_profiles
from profiles.build_manager_profiles import compute_manager_profiles
from profiles.build_park_factors import compute_park_factors
from profiles.build_pitcher_profiles import compute_pitcher_profiles
from profiles.build_run_expectancy import build_run_expectancy_matrix
from profiles.build_running_game_profiles import (
    build_baserunner_steal_metrics,
    build_pitcher_steal_metrics,
    compute_baserunner_profiles,
)
from profiles.clear_seasons import delete_seasons
from profiles.compute_league_averages import compute_league_averages
from profiles.connection import open_connection
from profiles.fill_late_columns import compute_catcher_uncaught_k3, fill_outfield_arm_block
from profiles.fit_play_models import compute_infield_oaa, compute_outfield_catch_probability
from profiles.keep_one_cutoff import STAMPED_TABLES, refuse_a_mixed_cutoff
from profiles.score_catcher_pitches import (
    compute_catcher_blocking,
    compute_catcher_framing,
    compute_catcher_throwing,
)
from profiles.score_fielder_plays import (
    compute_bunt_defense,
    compute_dp_metrics,
    compute_error_decomposition,
    compute_first_base_scooping,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("player_profile_computor")


def run(
    pg_dsn: str,
    duckdb_path: str,
    seasons: list[int] | None = None,
    full_rebuild: bool = False,
    asof: date | None = None,
) -> None:
    """Run the nightly build for ``seasons`` (default: the current year).

    ``pg_dsn`` is the Postgres address. DuckDB creates the file at ``duckdb_path`` when it
    does not exist. ``full_rebuild`` deletes the seasons' derived rows first and rebuilds
    every pool in full. ``asof`` cuts every source off at that date, for a backtest; None
    means everything known today.
    """
    if seasons is None:
        seasons = [date.today().year]

    conn = open_connection(duckdb_path, pg_dsn)
    try:
        build_all(conn, seasons, full_rebuild=full_rebuild, asof=asof)
    finally:
        conn.close()


def build_all(
    conn: duckdb.DuckDBPyConnection,
    seasons: list[int],
    full_rebuild: bool = False,
    asof: date | None = None,
) -> None:
    """Call every step of the build in order, on an open connection: the recipe."""
    t0 = time.time()
    log.info("=== Player Profile & Defensive Metrics Pre-computation ===")
    log.info("  Seasons: %s | full_rebuild=%s", seasons, full_rebuild)

    # Check every stamped table first: a run that the batter step refuses must not
    # first spend an hour per season on the pitcher fits. Each builder repeats its own
    # check, because a test or a hand run can call one builder alone.
    for table in STAMPED_TABLES:
        refuse_a_mixed_cutoff(conn, table, seasons, asof or date.today())

    if full_rebuild:
        delete_seasons(conn, seasons)

    # ── The profiles ─────────────────────────────────────────────────
    compute_park_factors(conn, seasons)
    compute_pitcher_profiles(conn, seasons, asof=asof)  # the slowest step
    compute_batter_profiles(conn, seasons, asof=asof)
    # The double-play step and the stolen-base pool, below, read the runner rows.
    compute_baserunner_profiles(conn, seasons, asof=asof)
    build_baserunner_steal_metrics(conn, seasons, asof=asof)
    build_pitcher_steal_metrics(conn, seasons, asof=asof)
    # The per-game bullpen workload is not built here: the bullpen-availability load
    # computes it against the live roster (compute_bullpen_workload in
    # ingest/bullpens/compute_workload.py).
    compute_manager_profiles(conn, seasons, asof=asof)

    # ── The defensive metrics ────────────────────────────────────────
    # The run-expectancy matrix comes first: the double-play run value reads it.
    re_matrix = build_run_expectancy_matrix(conn, seasons, asof=asof)

    # The catcher: framing, blocking, throwing (each fills a temp table the season
    # aggregate reads).
    compute_catcher_framing(conn, seasons, asof=asof)
    compute_catcher_blocking(conn, seasons, asof=asof)
    compute_catcher_throwing(conn, seasons, asof=asof)

    # The outfield. The arm block reads the advancement pool, so
    # fill_outfield_arm_block runs after the pools below.
    compute_outfield_catch_probability(conn, seasons, asof=asof)

    # The infield.
    compute_infield_oaa(conn, seasons, asof=asof)
    compute_dp_metrics(conn, seasons, asof=asof, re_matrix=re_matrix)
    compute_bunt_defense(conn, seasons, asof=asof)
    compute_first_base_scooping(conn, seasons, asof=asof)
    compute_error_decomposition(conn, seasons, asof=asof)

    # The season aggregates: the temp tables into derived.fielder_season_metrics and
    # derived.catcher_season_metrics.
    aggregate_fielder_season_metrics(conn, seasons, asof=asof)
    aggregate_catcher_season_metrics(conn, seasons, asof=asof)
    # The uncaught-third-strike slice of the catcher rows (an UPDATE over the rows
    # aggregated above).
    compute_catcher_uncaught_k3(conn, seasons, asof=asof)

    # ── The simulation pools ─────────────────────────────────────────
    # A pool rebuilds only the seasons whose source changed, except on a full rebuild.
    incremental = not full_rebuild
    build_pitch_pool(conn, seasons, incremental=incremental)
    build_outcome_pool(conn, seasons, incremental=incremental)
    build_stolen_base_pool(conn, seasons, incremental=incremental)
    build_steal_opportunity_pool(conn, seasons, incremental=incremental)
    # The advancement pool reads sim.outcome_pool, so it comes after it.
    build_advancement_opportunity_pool(conn, seasons, incremental=incremental)
    # The outfield arm block: an UPDATE over the fielder rows aggregated above, from
    # the advancement pool.
    fill_outfield_arm_block(conn, seasons, asof=asof)
    # The intentional-walk rates: a full recompute over the pool window, whatever
    # seasons this run builds.
    build_ibb_rates(conn)

    # The plate-appearance situations the situation engine reads (INSERT OR REPLACE,
    # so no incremental gating).
    build_at_bat_situations(conn, seasons)

    elapsed = time.time() - t0
    log.info("=== Completed in %.1f seconds ===", elapsed)


def main(argv: list[str] | None = None) -> None:
    """Parse the arguments, run the build, then compute the league averages.

    ``--skip-league-averages`` skips the league averages.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Compute player profile + defensive metrics from Postgres and "
            "write them into the DuckDB analytical store that the similarity "
            "engines read from."
        ),
    )
    parser.add_argument(
        "--seasons",
        type=int,
        nargs="+",
        default=None,
        help="One or more seasons to (re)compute. Defaults to current year.",
    )
    parser.add_argument(
        "--full-rebuild",
        action="store_true",
        help="Delete and rewrite all derived metrics for the requested seasons.",
    )
    parser.add_argument(
        "--dsn",
        default=os.environ.get("BASEBALL_DB_DSN"),
        help="Postgres DSN. Defaults to BASEBALL_DB_DSN env var.",
    )
    parser.add_argument(
        "--duckdb-path",
        default=os.environ.get("BASEBALL_DUCKDB_PATH", "/data/baseball_sim.duckdb"),
        help="Path to the DuckDB output file.",
    )
    parser.add_argument(
        "--skip-league-averages",
        action="store_true",
        help="Skip the league-average pass (compute_league_averages).",
    )
    parser.add_argument(
        "--asof",
        type=date.fromisoformat,
        help=(
            "Build the profiles as of this date. Every source is cut off there, "
            "so a backtest cannot use data recorded after the day it simulates. "
            "Unset means everything known today."
        ),
    )
    args = parser.parse_args(argv)
    seasons = args.seasons or [date.today().year]

    if not args.dsn:
        sys.stderr.write("ERROR: no Postgres DSN. Set BASEBALL_DB_DSN or pass --dsn.\n")
        sys.exit(2)

    log.info(
        "Starting player profile compute - dsn=%s duckdb=%s seasons=%s full_rebuild=%s",
        args.dsn.split("@", 1)[-1] if "@" in args.dsn else args.dsn,
        args.duckdb_path,
        seasons,
        args.full_rebuild,
    )

    run(args.dsn, args.duckdb_path, seasons=seasons, full_rebuild=args.full_rebuild, asof=args.asof)
    log.info("Player profile compute complete.")

    if not args.skip_league_averages:
        log.info("Computing league averages ...")
        conn = duckdb.connect(args.duckdb_path)
        try:
            compute_league_averages(conn, seasons)
        finally:
            conn.close()
        log.info("League averages complete.")


if __name__ == "__main__":
    main()
