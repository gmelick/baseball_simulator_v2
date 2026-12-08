"""One game's current lines, every book: the live service's odds load.

The fetch, the check and the write are in :mod:`betting.load_odds_to_db`. This file
holds what the live service adds: the players whose props a game needs, the
closing-line stamp at first pitch, the broadcast row and its JSON form.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import (
    UTC,
    date,
    datetime,
)
from functools import partial
from typing import Any

import asyncpg
import redis.asyncio as aioredis

from betting.bettingpros.fetch_odds import BettingProsOddsProvider
from betting.load_odds_to_db import (
    _stamp_param,
    game_offers,
    odds_source,
    promote_closing_game_rows,
    promote_closing_prop_rows,
    prop_offers,
    write_offers,
)
from betting.markets import PROP_ROLE_BATTER, PROP_ROLE_BOTH, PROP_ROLE_PITCHER
from betting.validate_odds import RefusalTally
from db.introspect import pg_column_exists_async
from ingest.games.parse_live_state import GameStateBuilder
from ingest.mlb.client import LeagueFeed
from ingest.mlb.schedule import is_postponed, was_moved
from live.mlb_socket import MLBGameWebSocket
from live.settings import (
    PROP_FETCH_CADENCE_S,
)

log = logging.getLogger(__name__)


#: Boxscore position codes that mark a pitcher (P; some feeds use
#: SP / RP; TWP is a two-way player).
_PITCHER_POSITION_CODES = frozenset({"P", "SP", "RP", "TWP"})


#: The by-book row keys that serve the load guard and the logs only. They are
#: never stored and never sent to a browser: the scheduled start (a datetime),
#: the official date and a made-up game's postponed original start.
_GUARD_ONLY_KEYS = frozenset({"scheduled_start", "game_date", "postponed_start"})


def _jsonable_odds(odds: Mapping[str, Any] | None) -> dict[str, Any]:
    """An odds row made safe for ``json.dumps``.

    The row loses the guard-only keys (``scheduled_start``, ``game_date``,
    ``postponed_start``) and sends a date or a datetime (``book_line_at``) as
    ISO-8601 text. Every other key passes through unchanged. ``None`` gives an
    empty dict.
    """
    out: dict[str, Any] = {}
    for key, value in (odds or {}).items():
        if key in _GUARD_ONLY_KEYS:
            continue
        out[key] = value.isoformat() if isinstance(value, date) else value
    return out


def _odds_facts_may_be_stale(game: Mapping[str, Any]) -> bool:
    """True when the odds provider's cached facts of a schedule entry's game may be old.

    The provider keeps a found game's schedule facts and vendor event for the
    process lifetime. A game looked up before a postponement keeps its
    original start and event. Three kinds of entry say the facts changed:

      * the original date's entry of a postponed or suspended game
        (``rescheduleGameDate`` / ``resumeGameDate``);
      * a postponed entry not yet rescheduled (``detailedState`` starting
        "Postponed", or ``codedGameState`` "D", as the provider reads it);
      * a made-up or resumed game before its first pitch (``rescheduledFrom`` /
        ``resumedFrom`` while ``Preview``). The poll reads yesterday to tomorrow
        in Eastern time, so it can miss the original date's entry of a game
        postponed to a later date; this entry catches that game on its new date.

    The poll drops the cached facts on each such entry. A live game keeps
    them, so the per-pitch refresh reads nothing again.
    """
    if was_moved(game) or is_postponed(game):
        return True
    status = game.get("status") or {}
    made_up = "rescheduledFrom" in game or "resumedFrom" in game
    return made_up and status.get("abstractGameState") == "Preview"


def _scheduled_start(game: Mapping[str, Any]) -> datetime | None:
    """A schedule entry's scheduled start as an aware UTC datetime.

    The entry's ``gameDate`` is ISO 8601 UTC text ("2026-10-09T23:05:00Z").
    A missing or unreadable value gives ``None``.
    """
    return _stamp_param(game.get("gameDate"))


class PipelineBase:
    """The pipeline's state, declared once so each odds mixin sees it."""

    _dsn: str | None
    _redis_url: str | None
    _odds: BettingProsOddsProvider
    _db: asyncpg.Pool | None
    _redis: aioredis.Redis | None
    _broadcaster: Any
    _http: LeagueFeed | None
    _ws_clients: dict[int, MLBGameWebSocket]
    _refresh_locks: dict[int, asyncio.Lock]
    _last_resim_at_bat: dict[int, int]
    _completed_games: set[int]
    _builders: dict[int, GameStateBuilder]
    _last_prop_fetch: dict[int, datetime]
    _last_game_odds_fetch: dict[int, datetime]
    _last_pregame_fetch: dict[int, datetime]
    _odds_refusals: RefusalTally
    _schedule_task: asyncio.Task | None
    _running: bool

    async def _last_seen_available(self) -> bool:
        """Whether ``raw.game_odds.last_seen_at`` exists (Alembic 0029), cached."""
        known = getattr(self, "_last_seen_column", None)
        if known is not None:
            return bool(known)
        try:
            known = await pg_column_exists_async(self._db, "raw", "game_odds", "last_seen_at")
        except Exception:  # noqa: BLE001 -- unknown means the plain insert
            return False
        self._last_seen_column = known
        return known

    async def _off_loop(self, fn: Any, /, *args: Any, **kwargs: Any) -> Any:
        """Run a synchronous vendor read on the pipeline's one worker thread.

        A slow vendor does not stall the live refresh, and one thread keeps
        the provider's per-process caches single-threaded.
        """
        executor = getattr(self, "_vendor_executor", None)
        if executor is None:
            from concurrent.futures import ThreadPoolExecutor

            executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="odds-vendor")
            self._vendor_executor = executor
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(executor, partial(fn, *args, **kwargs))

    def _odds_provider(self) -> BettingProsOddsProvider:
        """The odds provider: the one set in ``__init__``, else a new BettingPros provider.

        A pipeline built with ``__new__`` (some tests) skips ``__init__``, so the
        provider is made on first use.
        """
        provider = getattr(self, "_odds", None)
        if provider is None:
            provider = odds_source()
            self._odds = provider
        return provider

    def _refusal_tally(self) -> RefusalTally:
        """The pipeline's refusal tally, created on first use.

        Tests build the pipeline with ``__new__`` (no ``__init__``), so the
        tally cannot rely on the constructor.
        """
        tally = getattr(self, "_odds_refusals", None)
        if tally is None:
            tally = RefusalTally()
            self._odds_refusals = tally
        return tally


class GameOddsMixin(PipelineBase):
    """Loads the game markets of every watched game, and stamps their closing rows."""

    def _forget_odds_game(self, game_pk: Any) -> None:
        """Make the provider read one game's schedule and event again.

        The provider keeps a found game for the process lifetime (``forget_game``).
        A provider without that method keeps nothing, so the call is skipped.
        """
        forget = getattr(self._odds_provider(), "forget_game", None)
        if game_pk is not None and callable(forget):
            forget(int(game_pk))

    async def _fetch_odds(self, game_pk: int) -> dict:
        """The one row the refresh loop sends to the browser: the graded book's moneyline.

        It is not stored; :meth:`_persist_game_odds_cycle` stores every book's row.
        """
        return await self._off_loop(self._odds_provider().get_odds, game_pk)

    async def _persist_game_odds_cycle(self, game_pk: int) -> int:
        """Load every book's row of every game market, at most once a minute per game.

        The fetch runs on the vendor thread; the check and the writes run here
        (:func:`betting.load_odds_to_db.write_offers`). Returns the rows sent (0 while the
        cadence gate is closed).
        """
        now = datetime.now(UTC)
        clock = getattr(self, "_last_game_odds_fetch", None)
        if clock is None:
            clock = {}
            self._last_game_odds_fetch = clock
        last = clock.get(game_pk)
        if last is not None and (now - last).total_seconds() < PROP_FETCH_CADENCE_S:
            return 0
        clock[game_pk] = now
        offers = await self._off_loop(game_offers, self._odds_provider(), game_pk)
        written = await write_offers(
            self._db,
            game_pk,
            offers,
            tally=self._refusal_tally(),
            restamp=await self._last_seen_available(),
        )
        if written:
            log.info("persisted %d game-market rows for game %s", written, game_pk)
        return written

    async def mark_closing_lines(
        self,
        game_pk: int,
        first_pitch_at: datetime,
        *,
        scheduled_start: datetime | None = None,
    ) -> int:
        """Designate a game's closing rows in raw.game_odds.

        One closing row per (market, book). Per key, the latest row fetched at
        or before
        ``first_pitch_at`` among the 'current' and 'closing' rows is promoted
        when it is 'current' and the load guard keeps its stamp against
        ``scheduled_start`` (``None`` = no stamp check). The promoted row's
        ``odds_hash`` is rewritten to its closing hash, so the nightly loader's
        identical row deduplicates against it. A second call promotes nothing.
        See :func:`promote_closing_game_rows`.

        The schedule poll calls this the first time it sees a game Live
        (:meth:`_mark_closing_rows`). Returns the rows promoted.
        """
        updated = await promote_closing_game_rows(
            self._db, game_pk, first_pitch_at, scheduled_start=scheduled_start
        )
        if updated:
            log.info(
                "Closing lines designated: game %s at %s (%d rows promoted)",
                game_pk,
                first_pitch_at.isoformat(),
                updated,
            )
        return updated


class PropOddsMixin(PipelineBase):
    """Loads the player props of every watched game, and stamps their closing rows."""

    @staticmethod
    def _collect_prop_player_roles(game_state: dict) -> dict[int, str]:
        """
        player_id → role for every player eligible for prop-line
        capture in a built game_state.

        Props are offered on the pitcher on the mound and on the batters in
        both lineups.  We pull:
          * current_pitcher_id → PROP_ROLE_PITCHER
          * every player_id in home_lineup / away_lineup → PROP_ROLE_BATTER,
            read from the entry's boxscore ``position``

        The safe default is PROP_ROLE_BOTH (every market is requested):
          * a lineup entry with no ``position`` (the role is unknown);
          * a lineup entry whose position is a pitcher code — a two-way
            player bats AND pitches;
          * a player seen in two roles (the current pitcher who also bats).

        The dict keeps insertion order, is None-filtered and de-duplicated, so
        a fixed game_state always yields the same ids in the same order (keeps
        the dedup hash and tests stable).
        """
        roles: dict[int, str] = {}
        cp = game_state.get("current_pitcher_id")
        if cp:
            roles[int(cp)] = PROP_ROLE_PITCHER
        for side in ("home_lineup", "away_lineup"):
            for entry in game_state.get(side, []) or []:
                pid = entry.get("player_id")
                if not pid:
                    continue
                pid = int(pid)
                position = str(entry.get("position") or "").upper()
                if not position or position in _PITCHER_POSITION_CODES:
                    role = PROP_ROLE_BOTH
                else:
                    role = PROP_ROLE_BATTER
                if pid in roles and roles[pid] != role:
                    role = PROP_ROLE_BOTH
                roles[pid] = role
        return roles

    @staticmethod
    def _pregame_prop_player_roles(game: Mapping[str, Any]) -> dict[int, str]:
        """
        player_id → role for a game that has not started, read from
        the hydrated schedule entry (see ``SCHEDULE_HYDRATE``).

        A game before first pitch has no live feed, so the roles come from the
        schedule:
          * each side's probable pitcher (``teams.<side>.probablePitcher``)
            → PROP_ROLE_PITCHER;
          * each posted lineup player (``lineups.homePlayers`` /
            ``lineups.awayPlayers``) → PROP_ROLE_BATTER, or PROP_ROLE_BOTH when
            the player's primary position is a pitcher code or is missing.

        A player seen in two roles is PROP_ROLE_BOTH, as in
        :meth:`_collect_prop_player_roles`. Before the lineups are posted the
        map holds the probable pitchers only; it is empty when neither is
        known. The order is fixed (home pitcher, away pitcher, home lineup,
        away lineup), so a fixed entry always gives the same ids.
        """
        roles: dict[int, str] = {}

        def _add(pid: Any, role: str) -> None:
            if not pid:
                return
            pid = int(pid)
            if pid in roles and roles[pid] != role:
                role = PROP_ROLE_BOTH
            roles[pid] = role

        teams = game.get("teams") or {}
        for side in ("home", "away"):
            pitcher = (teams.get(side) or {}).get("probablePitcher") or {}
            _add(pitcher.get("id"), PROP_ROLE_PITCHER)
        lineups = game.get("lineups") or {}
        for key in ("homePlayers", "awayPlayers"):
            for player in lineups.get(key) or []:
                position = str(
                    ((player or {}).get("primaryPosition") or {}).get("abbreviation") or ""
                ).upper()
                role = (
                    PROP_ROLE_BOTH
                    if not position or position in _PITCHER_POSITION_CODES
                    else PROP_ROLE_BATTER
                )
                _add((player or {}).get("id"), role)
        return roles

    async def _persist_prop_odds_cycle(self, game_pk: int, game_state: dict) -> int:
        """
        Live prop-odds persistence cycle.

        Called from _refresh_game_state() on every WS signal, but self-throttled
        to at most once per PROP_FETCH_CADENCE_S seconds per game (prop lines move
        far more slowly than the per-pitch WS feed).  When the cadence gate opens,
        it:
          1. Collects prop-eligible players + their roles from the game_state
             (pitcher, batter or both).
          2. Fetches every book's rows of each offer on the vendor thread
             (:func:`betting.load_odds_to_db.prop_offers`): the pitcher markets for
             pitchers and the batter markets for hitters.
          3. Runs the load guard on each row and writes each offer's kept
             rows in one batch (:func:`betting.load_odds_to_db.write_offers`).

        Returns the number of prop rows sent this cycle (0 when the cadence
        gate is closed or no eligible players were found).
        """
        return await self._persist_prop_roles_cycle(
            game_pk, self._collect_prop_player_roles(game_state)
        )

    async def _persist_prop_roles_cycle(self, game_pk: int, roles: Mapping[int, str]) -> int:
        """The prop cycle for a given role map (player_id → PROP_ROLE_*).

        The body of :meth:`_persist_prop_odds_cycle`, shared with the pre-game
        cycle (:meth:`_persist_pregame_odds`), whose roles come from the
        schedule. The same per-game cadence clock (``_last_prop_fetch``) gates
        both, so a game never pays the prop reads twice in one minute.
        """
        now = datetime.now(UTC)
        clock = getattr(self, "_last_prop_fetch", None)
        if clock is None:
            clock = {}
            self._last_prop_fetch = clock
        last = clock.get(game_pk)
        if last is not None and (now - last).total_seconds() < PROP_FETCH_CADENCE_S:
            # Cadence gate closed — too soon since the last prop fetch.
            return 0

        roles = dict(roles)
        player_ids = list(roles)
        if not player_ids:
            # Nothing to price yet (e.g. lineups not posted) — don't stamp the
            # cadence clock so the next signal retries promptly.
            return 0

        clock[game_pk] = now
        offers = await self._off_loop(prop_offers, self._odds_provider(), game_pk, roles)
        written = await write_offers(
            self._db,
            game_pk,
            offers,
            tally=self._refusal_tally(),
            restamp=await self._last_seen_available(),
        )
        if written:
            log.info(
                "persisted %d prop rows from %d offers for game %s (%d players)",
                written,
                len(offers),
                game_pk,
                len(player_ids),
            )
        return written

    async def mark_closing_prop_lines(
        self,
        game_pk: int,
        first_pitch_at: datetime,
        *,
        scheduled_start: datetime | None = None,
    ) -> int:
        """The prop analogue of :meth:`mark_closing_lines`.

        One closing row per (player, prop stat, book), by the same rule, with
        the prop hash rewritten. See :func:`promote_closing_prop_rows`.
        Returns the prop rows promoted.
        """
        updated = await promote_closing_prop_rows(
            self._db, game_pk, first_pitch_at, scheduled_start=scheduled_start
        )
        if updated:
            log.info(
                "Closing prop lines designated: game %s at %s (%d rows promoted)",
                game_pk,
                first_pitch_at.isoformat(),
                updated,
            )
        return updated
