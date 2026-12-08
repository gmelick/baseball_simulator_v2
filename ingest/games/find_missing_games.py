"""Find step: which games to load.

The league's schedule names the Final games. The ingest ledger
(``raw.etl_game_ingest``) and ``raw.pitches`` say which of them are loaded,
and which failed on too many days.
"""

from __future__ import annotations

import logging
import os
from datetime import (
    date,
    datetime,
    timedelta,
)
from typing import TYPE_CHECKING

from ingest.games import fetch_game
from ingest.games.connection import LoaderBase
from ingest.games.record_outcome import GIVE_UP_AFTER, _empty_summary, _log_summary
from ingest.mlb import client as mlb_client

log = logging.getLogger(__name__)


# The MLB schedule endpoint cuts any window wider than a year to startDate + 365
# and still answers HTTP 200. The slices stay below that, with a day of headroom
# for a leap year.
_MAX_SCHEDULE_WINDOW_DAYS = 364


# How many games may fail in a row before a run stops. A run must survive one bad
# feed. It must not survive an API outage or a schema mismatch: such a run would
# otherwise "succeed" with almost nothing loaded.
_CONSECUTIVE_FAILURE_LIMIT = int(os.environ.get("ETL_CONSECUTIVE_FAILURE_LIMIT", "5"))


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
    a nightly ``refresh_seasons`` pick up each game as it finishes.
    """
    return game.get("status", {}).get("abstractGameState") == "Final"


# The game types loaded. 'C' (an obsolete "Championship" type) is left out: the
# raw.games CHECK constraint does not allow it, so such a game raises a
# CheckViolation.
GAME_TYPES = ["R", "F", "D", "L", "W", "P"]


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _default_seasons(today: date) -> list[int]:
    """Return the nightly sweep's seasons: last season and this one.

    Last season stays in the sweep so a late game is still loaded after New
    Year's Day.
    """
    return [today.year - 1, today.year]


class FindGamesMixin(LoaderBase):
    """Finds the Final games of a season or a date window, and the games to skip."""

    if TYPE_CHECKING:
        # Defined on HistoricalDataLoader and on RecordOutcomeMixin.
        def _dispatch_game(
            self,
            game_pk: int,
            season: int,
            batter_hand_cache: dict,
            *,
            reload: bool,
            summary: dict[str, int],
        ) -> None: ...

        def _record_pending_failures(self) -> None: ...

    def load_date_range(
        self, start_date: date, end_date: date, *, reload: bool = False
    ) -> dict[str, int]:
        """Load every Final game between two dates, inclusive; return the summary counts.

        The default skips a game already loaded. ``reload=True`` sends every game
        through :meth:`reload_game`, which replaces its stored rows: the way to
        re-ingest a window after a parser fix.

        The MLB schedule endpoint cuts a window wider than a year and still answers
        HTTP 200. So the range goes out in slices (:func:`_date_chunks`), and the
        loader warns when a slice's answer stops short of the slice's end.

        Raises ValueError when ``end_date`` precedes ``start_date``.
        """
        if end_date < start_date:
            raise ValueError(f"end_date {end_date} precedes start_date {start_date}")

        batter_hand_cache: dict[int, str] = {}
        summary = _empty_summary()

        for chunk_start, chunk_end in _date_chunks(start_date, end_date):
            params = {
                "sportId": 1,
                "gameTypes": GAME_TYPES,
                "startDate": chunk_start.strftime("%Y-%m-%d"),
                "endDate": chunk_end.strftime("%Y-%m-%d"),
            }
            schedule = fetch_game._connect(mlb_client.SCHEDULE_URL, params)["dates"]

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

            self._load_schedule_dates(
                schedule,
                batter_hand_cache,
                reload=reload,
                summary=summary,
                date_log="Processing date %s",
            )

        _log_summary(f"load_date_range {start_date}→{end_date}", summary)
        return summary

    def refresh_seasons(
        self,
        start_year: int = 2017,
        end_year: int | None = None,
        *,
        reload: bool = False,
        retry_failed: bool = False,
    ) -> dict[str, int]:
        """Load every Final game of the seasons from ``start_year`` to ``end_year``.

        Returns the summary counts. ``end_year`` defaults to last season. The
        default skips a game already loaded, and a game that failed on
        ``GIVE_UP_AFTER`` days (``retry_failed=True`` tries it again).
        ``reload=True`` sends every Final game through :meth:`reload_game`,
        which replaces its stored rows: the way to re-ingest seasons after a
        parser fix.
        """
        if end_year is None:
            end_year = datetime.today().year - 1  # the current season is left out

        summary = _empty_summary()

        for season in range(start_year, end_year + 1):
            log.info("=== Season %d ===", season)
            params = {
                "sportId": 1,
                "gameTypes": GAME_TYPES,
                "season": season,
            }
            schedule = fetch_game._connect(mlb_client.SCHEDULE_URL, params)["dates"]
            batter_hand_cache: dict[int, str] = {}
            given_up = frozenset() if reload or retry_failed else self._given_up_games(season)
            if given_up:
                log.warning(
                    "%d game(s) of %d failed on %d days and are not retried (--retry-failed "
                    "retries them): %s",
                    len(given_up),
                    season,
                    GIVE_UP_AFTER,
                    sorted(given_up),
                )
            self._given_up = given_up
            try:
                self._load_schedule_dates(
                    schedule,
                    batter_hand_cache,
                    reload=reload,
                    summary=summary,
                    date_log="  %s",
                    season=season,
                )
            finally:
                self._given_up = frozenset()

        _log_summary(f"refresh_seasons {start_year}–{end_year}", summary)
        return summary

    def _load_schedule_dates(
        self,
        schedule: list[dict],
        batter_hand_cache: dict,
        *,
        reload: bool,
        summary: dict[str, int],
        date_log: str,
        season: int | None = None,
    ) -> None:
        """Send every Final game of the schedule's dates to :meth:`_dispatch_game`.

        The loop skips the entry of a rescheduled or resumed game. It loads Final
        games only: only a completed game has full pitch-by-pitch data, and a game
        loaded in progress reads as loaded and is never completed. The filter also
        keeps the current season from fetching its unplayed games, so each nightly
        run picks up the games newly Final.

        ``date_log`` is the caller's log line for each date. ``season`` is the
        season of every game; without it, each game takes its date's year. At
        the end it records the failed loads that its last streak held.
        """
        for date_entry in schedule:
            log.info(date_log, date_entry["date"])
            for game in date_entry["games"]:
                if "rescheduleGameDate" in game or "resumeGameDate" in game:
                    continue
                if not _schedule_game_is_final(game):
                    continue
                self._dispatch_game(
                    game["gamePk"],
                    season if season is not None else int(date_entry["date"][:4]),
                    batter_hand_cache,
                    reload=reload,
                    summary=summary,
                )
        self._record_pending_failures()

    def _game_already_loaded(self, game_pk: int) -> bool:
        """Return True when the game is loaded, so a range load skips it.

        A pitch row, or a terminal ``raw.etl_game_ingest`` record, counts as
        loaded. The record covers a game that produced no pitch rows (every row
        failed validation, or the feed has no pitches); without it, the nightly
        run re-fetches that game every night. The reload path never calls this
        method, so a reload still reaches a game after a parser fix.
        """
        with self._get_conn() as conn, conn.cursor() as cur:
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

    def _given_up_games(self, season: int) -> frozenset[int]:
        """Return the games of ``season`` that failed ``GIVE_UP_AFTER`` times or more."""
        with self._get_conn() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT game_pk FROM raw.etl_game_ingest
                 WHERE outcome = 'failed' AND attempts >= %s AND season = %s
                """,
                (GIVE_UP_AFTER, season),
            )
            rows = cur.fetchall()
        return frozenset(int(row[0]) for row in rows)
