"""The game loader: it loads finished MLB games into the Postgres ``raw.*`` tables.

This module holds the recipe for one game, the two loops over a schedule and the
command. Each step of the recipe sits in its own module of ``ingest/games/``.

The steps of one game, in the order the recipe calls them
----------------------------------------------------------
  find    find_missing_games   the Final games of the schedule; the games already
                               loaded; the games given up
  fetch   fetch_game           the feed, each team's coaches, each batter's hand
  parse   parse_pitches        one row per pitch; parse_play_events gives the
                               pickoffs, the balks and the intentional walks
  write   write_parent_rows    every row a pitch points at, in the order of the
                               foreign keys: the venue, the teams, the players,
                               the managers, the game; then the starting lineups
                               and the box score
  check   check_pitch_rows     ``_build_row_dict`` converts the types;
                               ``_validate_row`` flags a row or refuses it
  write   write_game_rows      one transaction per game, 500-row batches: the
                               pitches, the play events, the refused rows, the
                               game's outcome
  record  record_outcome       the freshness record; the failed-load record; the
                               run's counts

The parent rows go in before the pitch rows are checked, because a refused row
does not stop the game.

The command
-----------
  python -m ingest.games.load_games                      # last season and this one
  python -m ingest.games.load_games --seasons 2023 2024  # other seasons
  python -m ingest.games.load_games --retry-failed       # also the given-up games

The command loads every Final game that is not loaded yet; the 07:00 UTC
scheduler job runs it. A failed load writes a ``failed`` record in
``raw.etl_game_ingest``; its ``attempts`` counts the UTC days with a failure.
After ``GIVE_UP_AFTER`` days the sweep skips the game and names it in the log.
Five failures in a row stop the run and count against no game. The command
exits 1 when a game failed in this run.

From Python
-----------
  db = open_connections()           # the DSN comes from BASEBALL_DB_DSN
  refresh_seasons(db, start_year=2022, end_year=2024)                      # a backfill
  load_date_range(db, start_date=date(2025, 3, 18), end_date=date.today())  # a window
  load_game(db, game_pk=745528, season=2024)                               # one game
  close_connections(db)

A corrective re-ingest
----------------------
``load_game`` CANNOT repair loaded data: the pitch insert carries
``ON CONFLICT (game_pk, at_bat_number, pitch_number) DO NOTHING``, so a rerun
after a parser fix discards every row and reports success. Use the reload path:
it deletes the game's rows and inserts the new ones in one transaction.

  reload_game(db, game_pk=745528, season=2024)   # one game
  refresh_seasons(db, 2017, 2025, reload=True)   # every Final game
  load_date_range(db, d1, d2, reload=True)       # a date window

A range load counts each game's failure in its summary and carries on, so one
malformed feed cannot stop a reload of every season.
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import UTC, date, datetime
from typing import Any

from ingest.games import fetch_game
from ingest.games.connection import Connections, close_connections, open_connections
from ingest.games.find_missing_games import (
    default_seasons,
    final_games,
    game_already_loaded,
    given_up_games,
    season_schedule,
    window_schedules,
)
from ingest.games.parse_pitches import parse_pitches
from ingest.games.record_outcome import (
    CONSECUTIVE_FAILURE_LIMIT,
    GIVE_UP_AFTER,
    FailureStreak,
    empty_summary,
    log_summary,
    record_pending_failures,
)
from ingest.games.write_game_rows import process_and_insert
from ingest.games.write_parent_rows import ensure_prerequisites

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# One game
# ---------------------------------------------------------------------------


def fetch_and_parse_game(
    game_pk: int, batter_hand_cache: dict[int, str]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read one game and parse it; return ``(pitch_rows, game_dict)``.

    ``batter_hand_cache`` is shared across games, so each batter's hand is read
    once. ``game_dict`` is the feed, with the managers and the play events that
    the parser adds.
    """
    fetched = fetch_game.fetch_game(game_pk, batter_hand_cache)
    return parse_pitches(
        game_pk, fetched.feed, fetched.home_coaches, fetched.away_coaches, batter_hand_cache
    )


def load_game(
    db: Connections, game_pk: int, season: int, batter_hand_cache: dict | None = None
) -> dict:
    """Fetch and load one game; return the counts of rows inserted, skipped and flagged."""
    return _load_game(db, game_pk, season, batter_hand_cache, replace=False)


def reload_game(
    db: Connections,
    game_pk: int,
    season: int,
    batter_hand_cache: dict | None = None,
    *,
    allow_shrink: bool = False,
) -> dict:
    """Re-fetch a game and REPLACE its stored ``raw.pitches`` rows; return the counts.

    This is the corrective path. ``load_game`` cannot repair loaded data: its
    insert carries ``ON CONFLICT … DO NOTHING``, so a rerun after a parser fix
    writes nothing. ``reload_game`` deletes the game's rows and inserts the new
    ones in one transaction, so a failed insert never leaves the game
    half-deleted. Use it after any parser change that alters a column's value.
    The returned ``inserted`` count is measured from the table, so a no-op shows.

    It also re-runs ``ensure_prerequisites``. That writes the players, the
    ``raw.games`` row, the starting lineups and the box score again; it adds a
    venue, a team or a manager only when one is missing.

    It refuses to shrink a game: when the new parse has fewer rows than are
    stored, it rolls back and raises ``ReloadShrinkError``. Pass
    ``allow_shrink=True`` only when the game truly has fewer pitches.
    """
    return _load_game(
        db, game_pk, season, batter_hand_cache, replace=True, allow_shrink=allow_shrink
    )


def _load_game(
    db: Connections,
    game_pk: int,
    season: int,
    batter_hand_cache: dict | None,
    *,
    replace: bool,
    allow_shrink: bool = False,
) -> dict:
    """The shared body of :func:`load_game` and :func:`reload_game`."""
    if batter_hand_cache is None:
        batter_hand_cache = {}
    log.info("%s game %s …", "Reloading" if replace else "Loading", game_pk)
    raw_rows, game_dict = fetch_and_parse_game(game_pk, batter_hand_cache)
    play_event_rows = game_dict.get("_play_events") or []
    ensure_prerequisites(db, game_pk, game_dict)
    result = process_and_insert(
        db,
        game_pk,
        season,
        raw_rows,
        replace=replace,
        allow_shrink=allow_shrink,
        play_event_rows=play_event_rows,
    )
    log.info(
        "  game %s: %d inserted, %d skipped (hard errors), %d flagged",
        game_pk,
        result["inserted"],
        result["skipped"],
        result["flagged"],
    )
    return result


# ---------------------------------------------------------------------------
# Every game of a schedule
# ---------------------------------------------------------------------------


def load_date_range(
    db: Connections,
    start_date: date,
    end_date: date,
    *,
    reload: bool = False,
    streak: FailureStreak | None = None,
) -> dict[str, int]:
    """Load every Final game between two dates, inclusive; return the summary counts.

    The default skips a game already loaded. ``reload=True`` sends every game
    through :func:`reload_game`, which replaces its stored rows: the way to
    re-ingest a window after a parser fix. ``streak`` carries the count of
    failures in a row from an earlier call of the same run.

    Raises ValueError when ``end_date`` precedes ``start_date``.
    """
    if end_date < start_date:
        raise ValueError(f"end_date {end_date} precedes start_date {start_date}")
    if streak is None:
        streak = FailureStreak()

    batter_hand_cache: dict[int, str] = {}
    summary = empty_summary()

    for schedule in window_schedules(start_date, end_date):
        _load_schedule_dates(
            db,
            streak,
            schedule,
            batter_hand_cache,
            reload=reload,
            summary=summary,
            date_log="Processing date %s",
        )

    log_summary(f"load_date_range {start_date}→{end_date}", summary)
    return summary


def refresh_seasons(
    db: Connections,
    start_year: int = 2017,
    end_year: int | None = None,
    *,
    reload: bool = False,
    retry_failed: bool = False,
    streak: FailureStreak | None = None,
) -> dict[str, int]:
    """Load every Final game of the seasons from ``start_year`` to ``end_year``.

    Returns the summary counts. ``end_year`` defaults to last season. The
    default skips a game already loaded, and a game that failed on
    ``GIVE_UP_AFTER`` days (``retry_failed=True`` tries it again).
    ``reload=True`` sends every Final game through :func:`reload_game`,
    which replaces its stored rows: the way to re-ingest seasons after a
    parser fix. ``streak`` carries the count of failures in a row from an
    earlier call of the same run.
    """
    if end_year is None:
        end_year = datetime.today().year - 1  # the current season is left out
    if streak is None:
        streak = FailureStreak()

    summary = empty_summary()

    for season in range(start_year, end_year + 1):
        log.info("=== Season %d ===", season)
        schedule = season_schedule(season)
        batter_hand_cache: dict[int, str] = {}
        given_up = frozenset() if reload or retry_failed else given_up_games(db, season)
        if given_up:
            log.warning(
                "%d game(s) of %d failed on %d days and are not retried (--retry-failed "
                "retries them): %s",
                len(given_up),
                season,
                GIVE_UP_AFTER,
                sorted(given_up),
            )
        _load_schedule_dates(
            db,
            streak,
            schedule,
            batter_hand_cache,
            reload=reload,
            summary=summary,
            date_log="  %s",
            season=season,
            given_up=given_up,
        )

    log_summary(f"refresh_seasons {start_year}–{end_year}", summary)
    return summary


def _load_schedule_dates(
    db: Connections,
    streak: FailureStreak,
    schedule: list[dict],
    batter_hand_cache: dict,
    *,
    reload: bool,
    summary: dict[str, int],
    date_log: str,
    season: int | None = None,
    given_up: frozenset[int] = frozenset(),
) -> None:
    """Send every Final game of the schedule's dates to :func:`_dispatch_game`.

    ``date_log`` is the caller's log line for each date. ``season`` is the
    season of every game; without it, each game takes its date's year.
    ``given_up`` holds the games the sweep skips. At the end the function
    records the failed loads that its last streak held.
    """
    for game_pk, game_season in final_games(schedule, date_log=date_log, season=season):
        _dispatch_game(
            db,
            streak,
            game_pk,
            game_season,
            batter_hand_cache,
            reload=reload,
            summary=summary,
            given_up=given_up,
        )
    record_pending_failures(db, streak)


def _dispatch_game(
    db: Connections,
    streak: FailureStreak,
    game_pk: int,
    season: int,
    batter_hand_cache: dict,
    *,
    reload: bool,
    summary: dict[str, int],
    given_up: frozenset[int] = frozenset(),
) -> None:
    """Load or reload one scheduled game, and add its outcome to ``summary``.

    A game's failure is counted, logged and contained. The parser subscripts
    third-party JSON directly (``pd_data["strikeZoneTop"]``,
    ``hd["trajectory"]``), so one malformed feed would otherwise stop the run,
    and the nightly chain (``set -eu``) would stop on the same game every night.

    The containment has a limit: ``CONSECUTIVE_FAILURE_LIMIT`` failures in a
    row raise RuntimeError. One bad game must be survivable. An API outage, or
    a database that rejects every row, must fail loudly, not finish a run that
    loaded almost nothing.

    A failed load (not a reload) writes a ``failed`` record
    (``record_failed_load``) once its streak ends: at the next game that
    loads or is skipped as loaded, or at the end of the schedule. A streak
    that stops the run records nothing, so an outage never counts against
    the games it hit. The season sweep skips a game that failed on
    ``GIVE_UP_AFTER`` days (``given_up``) and counts it in ``given_up``.
    """
    if not reload and game_pk in given_up:
        summary["given_up"] += 1
        return
    summary["attempted"] += 1
    try:
        if reload:
            result = reload_game(db, game_pk, season, batter_hand_cache)
        else:
            if game_already_loaded(db, game_pk):
                summary["attempted"] -= 1
                summary["skipped"] += 1
                streak.count = 0
                record_pending_failures(db, streak)
                return
            result = load_game(db, game_pk, season, batter_hand_cache)
    except Exception as exc:  # noqa: BLE001 — one bad feed must not kill the run
        summary["failed"] += 1
        streak.count += 1
        log.error(
            "  %s failed for game %s (%d consecutive): %s",
            "reload" if reload else "load",
            game_pk,
            streak.count,
            exc,
        )
        if not reload:
            streak.pending = (*streak.pending, (game_pk, season, exc))
        if streak.count >= CONSECUTIVE_FAILURE_LIMIT:
            if streak.pending:
                log.warning(
                    "  the run stops on %d failures in a row; they are not counted "
                    "against the games: %s",
                    len(streak.pending),
                    [pk for pk, _season, _exc in streak.pending],
                )
            streak.pending = ()
            raise RuntimeError(
                f"aborting: {streak.count} consecutive game failures "
                f"(last was game {game_pk}: {exc}). This is a systemic failure — an "
                f"API outage, a credential problem or a schema mismatch — not one bad "
                f"feed. Fix the cause and re-run; already-loaded games are skipped."
            ) from exc
        return

    streak.count = 0
    record_pending_failures(db, streak)
    summary["loaded"] += 1
    # Carry the measured row count up: the game counts alone cannot tell a
    # full rewrite from a write of nothing.
    summary["rows_written"] += int(result.get("inserted", 0))


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None, *, today: date | None = None) -> int:
    """Load every missing Final game of the seasons; return 1 when a game failed.

    With no ``--seasons``, the sweep covers last season and this season (UTC).
    Each season costs one schedule read and a quick check per Final game; only
    a game that is not loaded is fetched. ``today`` is the tests' seam.
    """
    parser = argparse.ArgumentParser(
        prog="python -m ingest.games.load_games",
        description=(
            "Load every Final game that is not loaded yet. The default seasons are "
            "last season and this season."
        ),
    )
    parser.add_argument(
        "--seasons",
        type=int,
        nargs="+",
        metavar="YEAR",
        help="sweep these seasons instead of last season and this season",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help=f"also try the games that failed on {GIVE_UP_AFTER} days",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    seasons = (
        sorted(set(args.seasons))
        if args.seasons
        else default_seasons(today or datetime.now(UTC).date())
    )
    # open_connections reads BASEBALL_DB_DSN and raises a clear error when it is
    # unset, before any read.
    db = open_connections()
    streak = FailureStreak()
    total = empty_summary()
    try:
        for season in seasons:
            summary = refresh_seasons(
                db, season, season, retry_failed=args.retry_failed, streak=streak
            )
            for key in total:
                total[key] += summary[key]
    finally:
        close_connections(db)
    log_summary(f"the sweep of {', '.join(map(str, seasons))}", total)
    return 1 if total["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
