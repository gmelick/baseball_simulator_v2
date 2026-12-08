"""Find step: which games to load.

The league's schedule names the Final games. The ingest ledger
(``raw.etl_game_ingest``) and ``raw.pitches`` say which of them are loaded,
and which failed on too many days.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import date, timedelta

from ingest.games import fetch_game
from ingest.games.connection import Connections, get_conn
from ingest.games.record_outcome import GIVE_UP_AFTER
from ingest.mlb.schedule import was_moved

log = logging.getLogger(__name__)


# The MLB schedule endpoint cuts any window wider than a year to startDate + 365
# and still answers HTTP 200. The slices stay below that, with a day of headroom
# for a leap year.
_MAX_SCHEDULE_WINDOW_DAYS = 364


def _date_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """Split an inclusive date range into slices that the schedule endpoint answers in full."""
    chunks: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        stop = min(cursor + timedelta(days=_MAX_SCHEDULE_WINDOW_DAYS), end)
        chunks.append((cursor, stop))
        cursor = stop + timedelta(days=1)
    return chunks


def _schedule_game_is_final(game: dict) -> bool:
    """Return True when a schedule entry is a completed ('Final') game.

    Only a played game has pitch-by-pitch data. The current season's schedule
    also lists games not yet played or in progress ('Preview' / 'Live'). Loading
    one wastes a fetch and writes an empty ``raw.games`` row. The filter also lets
    a nightly sweep pick up each game as it finishes.
    """
    return game.get("status", {}).get("abstractGameState") == "Final"


# The game types loaded. 'C' (an obsolete "Championship" type) is left out: the
# raw.games CHECK constraint does not allow it, so such a game raises a
# CheckViolation.
GAME_TYPES = ["R", "F", "D", "L", "W", "P"]


def default_seasons(today: date) -> list[int]:
    """Return the nightly sweep's seasons: last season and this one.

    Last season stays in the sweep so a late game is still loaded after New
    Year's Day.
    """
    return [today.year - 1, today.year]


def season_schedule(season: int) -> list[dict]:
    """Read the schedule of one season; return its date entries."""
    return fetch_game.fetch_schedule({"sportId": 1, "gameTypes": GAME_TYPES, "season": season})


def window_schedules(start_date: date, end_date: date) -> Iterator[list[dict]]:
    """Read the schedule of a date window, slice by slice; yield each slice's date entries.

    The MLB schedule endpoint cuts a window wider than a year and still answers
    HTTP 200. So the window goes out in slices (:func:`_date_chunks`), and the
    function warns when a slice's answer stops short of the slice's end.
    """
    for chunk_start, chunk_end in _date_chunks(start_date, end_date):
        params = {
            "sportId": 1,
            "gameTypes": GAME_TYPES,
            "startDate": chunk_start.strftime("%Y-%m-%d"),
            "endDate": chunk_end.strftime("%Y-%m-%d"),
        }
        schedule = fetch_game.fetch_schedule(params)

        # A cut-short answer looks the same as a stretch with no games, so
        # check how far the answer reaches.
        returned = [d["date"] for d in schedule if d.get("date")]
        if returned:
            last = date.fromisoformat(max(returned))
            if last < chunk_end - timedelta(days=1):
                log.warning(
                    "schedule for %s→%s returned nothing after %s — the endpoint "
                    "may have truncated the window; %d date entries received",
                    chunk_start,
                    chunk_end,
                    last,
                    len(schedule),
                )
        yield schedule


def final_games(
    schedule: list[dict], *, date_log: str, season: int | None = None
) -> Iterator[tuple[int, int]]:
    """Yield ``(game_pk, season)`` for each Final game of the schedule's dates.

    The function skips the entry of a game that the league moved to a later
    entry (``was_moved``). It yields Final games only: only a completed game has
    full pitch-by-pitch data, and a game loaded in progress reads as loaded and
    is never completed. The filter also keeps the current season from fetching
    its unplayed games, so each nightly run picks up the games newly Final.

    ``date_log`` is the caller's log line for each date. ``season`` is the
    season of every game; without it, each game takes its date's year.
    """
    for date_entry in schedule:
        log.info(date_log, date_entry["date"])
        for game in date_entry["games"]:
            if was_moved(game):
                continue
            if not _schedule_game_is_final(game):
                continue
            yield game["gamePk"], season if season is not None else int(date_entry["date"][:4])


def game_already_loaded(db: Connections, game_pk: int) -> bool:
    """Return True when the game is loaded, so a range load skips it.

    A pitch row, or a terminal ``raw.etl_game_ingest`` record, counts as
    loaded. The record covers a game that produced no pitch rows (every row
    failed validation, or the feed has no pitches); without it, the nightly
    run re-fetches that game every night. The reload path never calls this
    function, so a reload still reaches a game after a parser fix.
    """
    with get_conn(db) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM raw.pitches WHERE game_pk = %s LIMIT 1", (game_pk,))
        if cur.fetchone() is not None:
            return True
        cur.execute(
            """
            SELECT 1 FROM raw.etl_game_ingest
             WHERE game_pk = %s AND outcome IN ('loaded', 'empty')
             LIMIT 1
            """,
            (game_pk,),
        )
        return cur.fetchone() is not None


def given_up_games(db: Connections, season: int) -> frozenset[int]:
    """Return the games of ``season`` that failed on ``GIVE_UP_AFTER`` days or more."""
    with get_conn(db) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT game_pk FROM raw.etl_game_ingest
             WHERE outcome = 'failed' AND attempts >= %s AND season = %s
            """,
            (GIVE_UP_AFTER, season),
        )
        rows = cur.fetchall()
    return frozenset(int(row[0]) for row in rows)
