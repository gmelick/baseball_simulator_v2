"""Run every night: load the Savant numbers the database lacks.

The ``nightly-savant`` scheduler job runs this command at 07:30 UTC, all year
(``deploy/ofelia/config.ini``). The find step (``find_missing_savant.py``) names
the work for last season and this one. The three hand-run loaders do it, in this
order:

1. the pitch tracking, one part per day (``load_pitch_tracking.load_day``);
2. the leaderboards, one part per board (``load_leaderboards.load_board_season``),
   each after its season-parameter probe;
3. the sprint speeds, one part per season (``load_sprint_speed.load_season``).

Each day and each season is one transaction. A failed part logs an error, and the
run goes on with the next one. The run keeps no record of a failure, because the
find step names the same work the next night.

**An outage.** The parts read two services: the pitch search and the leaderboards.
``MAX_OUTAGES_IN_A_ROW`` parts in a row that get no answer from one service stop
the parts of that service. The other service's parts still run. The limit exists
because the 08:00 rebuild waits for this job.

**The exit code.** The command exits 1 when a part failed, or when a game older
than the reload window still has fewer tracking rows than pitches.

USAGE
-----
    python -m ingest.savant.load_nightly                  # last season and this one
    python -m ingest.savant.load_nightly --seasons 2026   # one season
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable, Set
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import NamedTuple

import psycopg2

from db.dsn import require_dsn
from ingest.command_log import set_up_command_log
from ingest.games.find_missing_games import default_seasons
from ingest.mlb.client import is_transient
from ingest.savant.board_registry import BOARDS, SavantBoard
from ingest.savant.fetch_savant import PAUSE_BETWEEN_FETCHES_S, probe_season_param
from ingest.savant.find_missing_savant import (
    days_with_a_short_game,
    reload_window_start,
    season_spans,
    seasons_to_pull,
    tracking_days_to_load,
)
from ingest.savant.load_leaderboards import load_board_season
from ingest.savant.load_pitch_tracking import load_day
from ingest.savant.load_sprint_speed import load_season

log = logging.getLogger(__name__)

#: One read takes at most about nine minutes to fail: three tries of three minutes.
#: Three in a row therefore stop one service's parts within half an hour. A part
#: that Savant answered, and whose rows a check refused, does not count.
MAX_OUTAGES_IN_A_ROW = 3

#: A board can be empty in the first days of a season: arm strength starts at 50
#: throws. After this many days an empty board is a failure.
EMPTY_BOARD_DAYS = 30

PITCH_SEARCH = "the pitch search"
LEADERBOARDS = "the leaderboards"


class Part(NamedTuple):
    """One part of the run: its name for the log, the service it reads, the call that loads it."""

    name: str
    service: str
    load: Callable[[], object]


def load_tracking_day(conn, day: date) -> None:
    """Load one day of pitch tracking."""
    log.info("pitch tracking %s: %d pitches.", day, load_day(conn, day))


def refuse_an_empty_board(rows: int, season: int, new_seasons: Set[int]) -> None:
    """Raise when a board stored no row of a season that is not new."""
    if rows == 0 and season not in new_seasons:
        raise RuntimeError(f"no usable row for {season}")


def load_board(conn, board: SavantBoard, seasons: Iterable[int], new_seasons: Set[int]) -> None:
    """Probe one board's season parameter, then load and commit each season."""
    probe_season_param(board)
    for season in seasons:
        time.sleep(PAUSE_BETWEEN_FETCHES_S)
        refuse_an_empty_board(load_board_season(conn, board, season), season, new_seasons)
        conn.commit()


def load_sprint_speeds(conn, season: int, new_seasons: Set[int]) -> None:
    """Load one season of sprint speeds."""
    refuse_an_empty_board(load_season(conn, season), season, new_seasons)


def find_parts(conn, seasons: list[int], today: date) -> list[Part]:
    """Return the parts of this run, in load order."""
    parts = [
        Part(f"pitch tracking {day}", PITCH_SEARCH, partial(load_tracking_day, conn, day))
        for day in tracking_days_to_load(conn, seasons, today)
    ]
    spans = season_spans(conn, seasons)
    new_seasons = {
        season
        for season, (first_game, _) in spans.items()
        if today - first_game < timedelta(days=EMPTY_BOARD_DAYS)
    }
    for board in BOARDS.values():
        due = seasons_to_pull(conn, board.table, spans)
        if due:
            load = partial(load_board, conn, board, due, new_seasons)
            parts.append(Part(f"board {board.name}", LEADERBOARDS, load))
    for season in seasons_to_pull(conn, "raw.sprint_speed", spans):
        load = partial(load_sprint_speeds, conn, season, new_seasons)
        parts.append(Part(f"sprint speed {season}", LEADERBOARDS, load))
    return parts


def load_parts(conn, parts: list[Part]) -> list[str]:
    """Load each part in its own transaction; return the names of the parts not loaded."""
    not_loaded: list[str] = []
    outages_in_a_row: Counter[str] = Counter()
    for part in parts:
        if outages_in_a_row[part.service] == MAX_OUTAGES_IN_A_ROW:
            not_loaded.append(part.name)
            continue
        try:
            part.load()
            conn.commit()
            outages_in_a_row[part.service] = 0
        except Exception as exc:  # noqa: BLE001 - one part must not stop the others
            conn.rollback()
            log.error("%s failed: %s", part.name, exc)
            not_loaded.append(part.name)
            outages_in_a_row[part.service] = (
                outages_in_a_row[part.service] + 1 if is_transient(exc) else 0
            )
            if outages_in_a_row[part.service] == MAX_OUTAGES_IN_A_ROW:
                log.error(
                    "%s gave no answer %d times in a row: the run skips its other parts. "
                    "The next run finds them again.",
                    part.service,
                    MAX_OUTAGES_IN_A_ROW,
                )
        time.sleep(PAUSE_BETWEEN_FETCHES_S)
    return not_loaded


def old_short_days(conn, seasons: list[int], today: date) -> list[date]:
    """Return the days before the reload window that still have a short game."""
    window_start = reload_window_start(today)
    return sorted(day for day in days_with_a_short_game(conn, seasons) if day < window_start)


def main(argv: list[str] | None = None) -> int:
    """Find and load what is missing. Return 1 when something is still missing."""
    set_up_command_log()
    ap = argparse.ArgumentParser(description="Load the Savant numbers the database lacks.")
    ap.add_argument("--seasons", nargs="+", type=int, help="default: last season and this one")
    args = ap.parse_args(argv)
    today = datetime.now(UTC).date()
    seasons = args.seasons or default_seasons(today)

    conn = psycopg2.connect(require_dsn())
    try:
        parts = find_parts(conn, seasons, today)
        conn.commit()  # end the find step's read before the slow web reads
        log.info("%d part(s) to load.", len(parts))
        not_loaded = load_parts(conn, parts)
        short_days = old_short_days(conn, seasons, today)
    finally:
        conn.close()

    if not_loaded:
        log.error("%d part(s) not loaded: %s", len(not_loaded), ", ".join(not_loaded))
    if short_days:
        log.error(
            "%d day(s) still have a game with fewer tracking rows than pitches: %s",
            len(short_days),
            ", ".join(map(str, short_days[:20])),
        )
    if not_loaded or short_days:
        return 1
    log.info("Savant nightly load complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
