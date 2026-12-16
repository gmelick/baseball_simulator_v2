"""Run every night: load the Savant numbers the database lacks.

The ``nightly-savant`` scheduler job runs this command at 07:30 UTC, all year
(``deploy/ofelia/config.ini``). The find step (``find_missing_savant.py``) names
the work for last season and this one. The three hand-run loaders do it, in this
order:

1. the pitch tracking, one part per day (``load_pitch_tracking.load_day``);
2. the leaderboards, one part per board (``load_leaderboards.load_board_season``),
   each after its season-parameter probe;
3. the sprint speeds, one part per season (``load_sprint_speed.load_season``).

Each part is one transaction. A failed part writes nothing, and the run goes on
with the next one. ``MAX_OUTAGES_IN_A_ROW`` parts in a row that get no answer
stop the run: Savant is down, and the 08:00 rebuild waits for this job. The run
keeps no record of a failure, because the find step names the same work the next
night. The command exits 1 when a part failed.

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
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from functools import partial

import psycopg2

from db.dsn import require_dsn
from ingest.command_log import set_up_command_log
from ingest.games.find_missing_games import default_seasons
from ingest.mlb.client import is_transient
from ingest.savant.board_registry import BOARDS, SavantBoard
from ingest.savant.fetch_savant import PAUSE_BETWEEN_FETCHES_S, probe_season_param
from ingest.savant.find_missing_savant import (
    last_game_days,
    reload_window_start,
    seasons_to_pull,
    tracking_days_to_load,
)
from ingest.savant.load_leaderboards import load_board_season
from ingest.savant.load_pitch_tracking import load_day
from ingest.savant.load_sprint_speed import load_season

log = logging.getLogger(__name__)

#: One read takes at most about nine minutes to fail: three tries of three minutes.
#: Three in a row therefore stop a run within half an hour. A part that Savant
#: answered, and whose rows a check refused, does not count.
MAX_OUTAGES_IN_A_ROW = 3

#: One part of the run: its name for the log, and the call that loads it.
Part = tuple[str, Callable[[], object]]


def load_tracking_day(conn, day: date, window_start: date) -> None:
    """Load one day of pitch tracking.

    Every day asked for has a Final game. A recent day with no pitches waits for
    the next run. An older one raises, so a gap never stays silent.
    """
    rows = load_day(conn, day)
    log.info("pitch tracking %s: %d pitches.", day, rows)
    if rows == 0 and day < window_start:
        raise RuntimeError("Savant returned no pitch for a day with regular-season games")


def load_board(conn, board: SavantBoard, seasons: Iterable[int]) -> None:
    """Probe one board's season parameter, then load each season."""
    probe_season_param(board)
    for season in seasons:
        time.sleep(PAUSE_BETWEEN_FETCHES_S)
        load_board_season(conn, board, season)


def find_parts(conn, seasons: list[int], today: date) -> list[Part]:
    """Return the parts of this run, in load order."""
    window_start = reload_window_start(today)
    parts: list[Part] = [
        (f"pitch tracking {day}", partial(load_tracking_day, conn, day, window_start))
        for day in tracking_days_to_load(conn, seasons, today)
    ]
    last_games = last_game_days(conn, seasons)
    for board in BOARDS.values():
        due = seasons_to_pull(conn, board.table, last_games)
        if due:
            parts.append((f"board {board.name}", partial(load_board, conn, board, due)))
    for season in seasons_to_pull(conn, "raw.sprint_speed", last_games):
        parts.append((f"sprint speed {season}", partial(load_season, conn, season)))
    return parts


def load_parts(conn, parts: list[Part]) -> list[str]:
    """Load each part in its own transaction; return the names of the failed ones."""
    failed: list[str] = []
    outages_in_a_row = 0
    for number, (name, load) in enumerate(parts, 1):
        try:
            load()
            conn.commit()
            outages_in_a_row = 0
        except Exception as exc:  # noqa: BLE001 - one part must not stop the others
            conn.rollback()
            log.error("%s failed: %s", name, exc)
            failed.append(name)
            outages_in_a_row = outages_in_a_row + 1 if is_transient(exc) else 0
            if outages_in_a_row == MAX_OUTAGES_IN_A_ROW:
                log.error(
                    "Savant gave no answer %d times in a row: the run stops with %d part(s) "
                    "not tried. The next run finds them again.",
                    outages_in_a_row,
                    len(parts) - number,
                )
                break
        time.sleep(PAUSE_BETWEEN_FETCHES_S)
    return failed


def main(argv: list[str] | None = None) -> int:
    """Find and load what is missing. Return 1 when a part failed."""
    set_up_command_log()
    ap = argparse.ArgumentParser(description="Load the Savant numbers the database lacks.")
    ap.add_argument("--seasons", nargs="+", type=int, help="default: last season and this one")
    args = ap.parse_args(argv)
    today = datetime.now(UTC).date()

    conn = psycopg2.connect(require_dsn())
    try:
        parts = find_parts(conn, args.seasons or default_seasons(today), today)
        conn.commit()  # end the find step's read before the slow web reads
        log.info("%d part(s) to load.", len(parts))
        failed = load_parts(conn, parts)
    finally:
        conn.close()

    if failed:
        log.error("%d part(s) failed: %s", len(failed), ", ".join(failed))
        return 1
    log.info("Savant nightly load complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
