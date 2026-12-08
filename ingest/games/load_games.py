"""The historical loader: it loads MLB Stats API games into the Postgres ``raw.*`` tables.

``HistoricalDataLoader`` fetches each game's live feed and writes the reference
rows the game needs. Then it writes the pitch rows into ``raw.pitches`` and the
non-pitch events into ``raw.play_events``. This module holds the recipe for one
game and the command. Each step sits in its own module of ``ingest/games/``:
``find_missing_games``, ``fetch_game``, ``parse_pitches`` (with
``parse_play_events``, ``parse_game_details`` and ``parse_box_score``),
``check_pitch_rows``, ``write_parent_rows`` (with ``write_box_score`` and
``write_game_rows``) and ``record_outcome``. The tests patch the two reads in
``fetch_game`` (``_connect``, ``_http_get``).

The flow
--------
  MLB Stats API
       │
       ▼
  _fetch_game_pitches()    ← fetches feed/live + coaches; returns (pitch_rows, game_dict)
       │
       ▼
  _ensure_prerequisites()  ← every foreign-key parent exists before raw.pitches
       │   One query per table finds the missing ids; only those are fetched.
       │   The order follows the foreign keys:
       │     1. raw.venues    (no parents)
       │     2. raw.teams     (→ venues)
       │     3. raw.players   (no parents; every player in the game's box score)
       │     4. raw.managers  (→ teams)
       │     5. raw.games     (→ venues, teams)
       │   Then the starting lineups and the box score.
       │
       ▼
  _build_row_dict()        ← renames the fields, converts the types, '' → None
       │
       ▼
  _validate_row()          ← checks each row before the insert
       │
       ├─ WARNING    → the row is inserted with data_quality_flag = TRUE
       └─ HARD ERROR → the row is skipped and logged to raw.etl_errors
       │
       ▼
  _batch_insert()          ← one transaction per game, 500-row batches
       │
       ▼
  raw.pitches              ← the trigger raw.flag_pitch_quality() fires on insert
       │
       ▼
  _log_freshness()         ← upserts raw.etl_data_freshness after each game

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

Usage
-----
  loader = HistoricalDataLoader()   # the DSN comes from BASEBALL_DB_DSN
  loader.refresh_seasons(start_year=2022, end_year=2024)                      # a backfill
  loader.load_date_range(start_date=date(2025, 3, 18), end_date=date.today())  # a window
  loader.load_game(game_pk=745528, season=2024)                               # one game

A corrective re-ingest
----------------------
``load_game`` CANNOT repair loaded data: the pitch insert carries
``ON CONFLICT (game_pk, at_bat_number, pitch_number) DO NOTHING``, so a rerun
after a parser fix discards every row and reports success. Use the reload path:
it deletes the game's rows and inserts the new ones in one transaction.

  loader.reload_game(game_pk=745528, season=2024)   # one game
  loader.refresh_seasons(2017, 2025, reload=True)   # every Final game
  loader.load_date_range(d1, d2, reload=True)       # a date window

A range load counts each game's failure in its summary and carries on, so one
malformed feed cannot stop a reload of every season.
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
from datetime import UTC, date, datetime

import psycopg2
import psycopg2.extras
import psycopg2.pool

from db.dsn import require_dsn
from ingest.games.connection import LoaderBase
from ingest.games.find_missing_games import (
    _CONSECUTIVE_FAILURE_LIMIT,
    FindGamesMixin,
    _default_seasons,
)
from ingest.games.parse_pitches import _fetch_game_pitches
from ingest.games.record_outcome import (
    GIVE_UP_AFTER,
    RecordOutcomeMixin,
    _empty_summary,
    _log_summary,
)
from ingest.games.write_game_rows import WritesMixin
from ingest.games.write_parent_rows import ReferenceRowsMixin

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The loader
# ---------------------------------------------------------------------------


class HistoricalDataLoader(
    FindGamesMixin, ReferenceRowsMixin, WritesMixin, RecordOutcomeMixin, LoaderBase
):
    """Load MLB Stats API games, pitch by pitch, into the Postgres ``raw.*`` tables.

    ``dsn`` is a psycopg2 connection string; it defaults to ``BASEBALL_DB_DSN``.
    """

    #: The games the running season sweep skips (see ``refresh_seasons``); empty
    #: outside a sweep.
    _given_up: frozenset[int] = frozenset()

    #: The failed loads of the current failure streak, not yet recorded (see
    #: ``_dispatch_game``): ``(game_pk, season, error)``.
    _pending_failures: tuple[tuple[int, int, BaseException], ...] = ()

    def __init__(self, dsn: str | None = None) -> None:
        # An explicit DSN overrides BASEBALL_DB_DSN (test fixtures, ad-hoc
        # backfills). require_dsn raises a clear error when neither is set,
        # instead of a confusing "could not connect" in the middle of a run.
        self.dsn = dsn or require_dsn()

        # Created on the first database use (_ensure_pool) and shared by every
        # game of a run.
        self._pool: psycopg2.pool.ThreadedConnectionPool | None = None
        self._pool_lock = threading.Lock()
        # The games that failed in a row (see _dispatch_game).
        self._consecutive_failures = 0

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def load_game(self, game_pk: int, season: int, batter_hand_cache: dict | None = None) -> dict:
        """Fetch and load one game; return the counts of rows inserted, skipped and flagged."""
        return self._load_game(game_pk, season, batter_hand_cache, replace=False)

    def reload_game(
        self,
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

        It also re-runs ``_ensure_prerequisites``. That writes the players, the
        ``raw.games`` row, the starting lineups and the box score again; it adds a
        venue, a team or a manager only when one is missing.

        It refuses to shrink a game: when the new parse has fewer rows than are
        stored, it rolls back and raises :class:`ReloadShrinkError`. Pass
        ``allow_shrink=True`` only when the game truly has fewer pitches.
        """
        return self._load_game(
            game_pk, season, batter_hand_cache, replace=True, allow_shrink=allow_shrink
        )

    def _load_game(
        self,
        game_pk: int,
        season: int,
        batter_hand_cache: dict | None,
        *,
        replace: bool,
        allow_shrink: bool = False,
    ) -> dict:
        """The shared body of :meth:`load_game` and :meth:`reload_game`."""
        if batter_hand_cache is None:
            batter_hand_cache = {}
        log.info("%s game %s …", "Reloading" if replace else "Loading", game_pk)
        raw_rows, game_dict = _fetch_game_pitches(game_pk, batter_hand_cache)
        play_event_rows = game_dict.get("_play_events") or []
        self._ensure_prerequisites(game_pk, game_dict)
        result = self._process_and_insert(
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

    def _dispatch_game(
        self,
        game_pk: int,
        season: int,
        batter_hand_cache: dict,
        *,
        reload: bool,
        summary: dict[str, int],
    ) -> None:
        """Load or reload one scheduled game, and add its outcome to ``summary``.

        A game's failure is counted, logged and contained. The parser subscripts
        third-party JSON directly (``pd_data["strikeZoneTop"]``,
        ``hd["trajectory"]``), so one malformed feed would otherwise stop the run,
        and the nightly chain (``set -eu``) would stop on the same game every night.

        The containment has a limit: ``_CONSECUTIVE_FAILURE_LIMIT`` failures in a
        row raise RuntimeError. One bad game must be survivable. An API outage, or
        a database that rejects every row, must fail loudly, not finish a run that
        loaded almost nothing.

        A failed load (not a reload) writes a ``failed`` record
        (``_record_failed_load``) once its streak ends: at the next game that
        loads or is skipped as loaded, or at the end of the schedule. A streak
        that stops the run records nothing, so an outage never counts against
        the games it hit. The season sweep skips a game that failed on
        ``GIVE_UP_AFTER`` days and counts it in ``given_up``.
        """
        if not reload and game_pk in self._given_up:
            summary["given_up"] += 1
            return
        summary["attempted"] += 1
        try:
            if reload:
                result = self.reload_game(game_pk, season, batter_hand_cache)
            else:
                if self._game_already_loaded(game_pk):
                    summary["attempted"] -= 1
                    summary["skipped"] += 1
                    self._consecutive_failures = 0
                    self._record_pending_failures()
                    return
                result = self.load_game(game_pk, season, batter_hand_cache)
        except Exception as exc:  # noqa: BLE001 — one bad feed must not kill the run
            summary["failed"] += 1
            self._consecutive_failures += 1
            log.error(
                "  %s failed for game %s (%d consecutive): %s",
                "reload" if reload else "load",
                game_pk,
                self._consecutive_failures,
                exc,
            )
            if not reload:
                self._pending_failures = (*self._pending_failures, (game_pk, season, exc))
            if self._consecutive_failures >= _CONSECUTIVE_FAILURE_LIMIT:
                if self._pending_failures:
                    log.warning(
                        "  the run stops on %d failures in a row; they are not counted "
                        "against the games: %s",
                        len(self._pending_failures),
                        [pk for pk, _season, _exc in self._pending_failures],
                    )
                self._pending_failures = ()
                raise RuntimeError(
                    f"aborting: {self._consecutive_failures} consecutive game failures "
                    f"(last was game {game_pk}: {exc}). This is a systemic failure — an "
                    f"API outage, a credential problem or a schema mismatch — not one bad "
                    f"feed. Fix the cause and re-run; already-loaded games are skipped."
                ) from exc
            return

        self._consecutive_failures = 0
        self._record_pending_failures()
        summary["loaded"] += 1
        # Carry the measured row count up: the game counts alone cannot tell a
        # full rewrite from a write of nothing.
        summary["rows_written"] += int(result.get("inserted", 0))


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
        else _default_seasons(today or datetime.now(UTC).date())
    )
    # The loader reads BASEBALL_DB_DSN and raises a clear error when it is unset,
    # before any read.
    loader = HistoricalDataLoader()
    total = _empty_summary()
    try:
        for season in seasons:
            summary = loader.refresh_seasons(season, season, retry_failed=args.retry_failed)
            for key in total:
                total[key] += summary[key]
    finally:
        loader.close()
    _log_summary(f"the sweep of {', '.join(map(str, seasons))}", total)
    return 1 if total["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
