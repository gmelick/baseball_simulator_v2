"""The game follower: every 30 seconds, act on each game's status.

``LiveIngestionPipeline`` polls the MLB schedule, watches each live game's
socket and calls the steps of ``ingest/`` and ``betting/`` for each game's status.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Callable, Coroutine, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import aiohttp
import asyncpg
import redis.asyncio as aioredis

from betting.bettingpros.fetch_odds import BettingProsOddsProvider
from betting.load_current_odds import (
    GameOddsMixin,
    PipelineBase,
    PropOddsMixin,
    _jsonable_odds,
    _odds_facts_may_be_stale,
    _scheduled_start,
)
from betting.load_odds_to_db import odds_source
from betting.validate_odds import RefusalTally
from ingest.games.parse_live_state import GameStateBuilder
from ingest.games.write_live_state import LiveStateRowMixin
from ingest.games.write_parent_rows import LiveGameRowMixin
from ingest.mlb import client as mlb_client
from ingest.mlb.client import LeagueFeed
from ingest.mlb.schedule import schedule_params, was_moved
from live.broadcast import connection_manager
from live.mlb_socket import MLBGameWebSocket
from live.settings import (
    _EASTERN,
    HTTP_TIMEOUT_S,
    PREGAME_NEAR_START_CADENCE_S,
    PREGAME_NEAR_START_WINDOW_S,
    PREGAME_ODDS_CADENCE_S,
    REDIS_TTL_DONE_S,
    REDIS_TTL_LIVE_S,
    SCHEDULE_HYDRATE,
    SCHEDULE_POLL_S,
)

# The type of the simulation callback. It MUST be an async function: a sync
# function would raise TypeError when the pipeline awaits it, or never run if
# its result is not awaited. LiveIngestionPipeline.__init__ checks it, so a
# misuse fails at construction, not at the first re-simulation signal.
SimulationCallback = Callable[[int, dict], Coroutine[Any, Any, None]]


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


log = logging.getLogger(__name__)


def pregame_odds_cadence_s(game: Mapping[str, Any], now: datetime) -> int:
    """PURE: the pre-game cycle's cadence in seconds for one schedule entry.

    Inside PREGAME_NEAR_START_WINDOW_S of the scheduled start, or past the
    start while the game still waits in ``Preview`` (a delay), the cadence is
    PREGAME_NEAR_START_CADENCE_S (60 s). Further out, or with no readable
    start, it is PREGAME_ODDS_CADENCE_S (600 s). ``now`` is an aware datetime.
    """
    start = _scheduled_start(game)
    if start is None:
        return PREGAME_ODDS_CADENCE_S
    if (start - now).total_seconds() <= PREGAME_NEAR_START_WINDOW_S:
        return PREGAME_NEAR_START_CADENCE_S
    return PREGAME_ODDS_CADENCE_S


class LiveIngestionPipeline(
    GameOddsMixin, PropOddsMixin, LiveStateRowMixin, LiveGameRowMixin, PipelineBase
):
    """
    Orchestrates the full live data ingestion loop.

    Lifecycle:
      start() → schedule poller discovers live games
               → MLBGameWebSocket spawned per game
               → each WS message triggers _refresh_game_state()
               → state written to DB + Redis + broadcast to frontend WS
      stop()  → cancel all tasks, close connections
    """

    def __init__(
        self,
        dsn: str | None = None,
        redis_url: str | None = None,
        simulation_callback: SimulationCallback | None = None,
        odds_provider: BettingProsOddsProvider | None = None,
    ) -> None:
        """
        Parameters
        ----------
        dsn
            asyncpg-compatible PostgreSQL DSN.
        redis_url
            Redis connection URL (e.g. "redis://localhost:6379").
        simulation_callback
            Optional ``async def callback(game_pk: int, game_state: dict) -> None``
            called when a re-simulation is due. If None, the signal is logged.

        ``simulation_callback`` MUST be an async function.  Passing a
        plain sync function would either raise ``TypeError`` when the pipeline
        awaits it (best case) or silently never run if the returned value
        isn't awaited.  Both modes are hard to diagnose, so we check at
        __init__ time and raise immediately with a clear message.
        """
        # Fail fast on a sync callback.
        if simulation_callback is not None and not asyncio.iscoroutinefunction(simulation_callback):
            raise TypeError(
                "LiveIngestionPipeline.simulation_callback must be an async "
                "function (defined with `async def`).  Got "
                f"{type(simulation_callback).__name__}={simulation_callback!r}.  "
                "Phase 5 wiring tip: wrap a sync runner as `async def runner(game_pk, "
                "state): result = await asyncio.to_thread(sync_runner, game_pk, state); ...`"
            )

        # dsn and redis_url default to their environment variables.
        # Tests pass explicit values; production uses .env / docker-compose env.
        self._dsn = dsn or os.environ.get("BASEBALL_DB_DSN")
        self._redis_url = redis_url or os.environ.get("REDIS_URL")
        if not self._dsn:
            raise RuntimeError(
                "LiveIngestionPipeline: no DSN provided and BASEBALL_DB_DSN env "
                "var is not set.  Pass dsn=… or copy .env.example to .env."
            )
        if not self._redis_url:
            raise RuntimeError(
                "LiveIngestionPipeline: no Redis URL provided and REDIS_URL env "
                "var is not set.  Pass redis_url=… or copy .env.example to .env."
            )
        self._sim_cb: SimulationCallback | None = simulation_callback

        # The odds source: BettingPros; tests inject a fake here.
        self._odds: BettingProsOddsProvider = odds_provider or odds_source()

        self._db: asyncpg.Pool | None = None
        self._redis: aioredis.Redis | None = None
        # The browser-message publisher; None = the in-process
        # connection_manager (see _broadcast_message).
        self._broadcaster: Any = None
        self._http: LeagueFeed | None = None

        # game_pk -> MLBGameWebSocket
        self._ws_clients: dict[int, MLBGameWebSocket] = {}
        # game_pk -> asyncio.Lock (prevents concurrent refreshes for same game)
        self._refresh_locks: dict[int, asyncio.Lock] = {}
        # game_pk -> at_bat_number of the last PA that triggered a re-simulation.
        # Prevents re-simulating the same completed PA twice if multiple WS
        # messages arrive before the lock clears (e.g. a substitution event
        # immediately after the final pitch of a PA).
        self._last_resim_at_bat: dict[int, int] = {}
        # The game_pks of the games that have reached Final.
        # _sync_live_games() consults this set to short-circuit redundant
        # _upsert_game_record() calls for the rest of the day's polling.
        # Pre-populated on pipeline start from raw.games to survive restarts
        # without an upsert storm.
        self._completed_games: set[int] = set()
        # Per-game cached GameStateBuilder.  Built lazily on first
        # refresh; preserves last-processed at-bat index across refreshes so
        # _parse_play_history() only walks new plays.
        self._builders: dict[int, GameStateBuilder] = {}
        # Per-game timestamp of the last prop-odds fetch cycle.  The
        # WS feed signals on every pitch; prop lines move far more slowly, so
        # _persist_prop_odds_cycle() consults this map and skips the fetch
        # unless PROP_FETCH_CADENCE_S seconds have elapsed for this game.
        self._last_prop_fetch: dict[int, datetime] = {}
        # The same cadence clock for every game market.
        self._last_game_odds_fetch: dict[int, datetime] = {}
        # The pre-game cycle's own clock per game (PREGAME_ODDS_CADENCE_S).
        self._last_pregame_fetch: dict[int, datetime] = {}
        # The load guard's refusals, counted by rule, market and book.
        self._odds_refusals: RefusalTally = RefusalTally()

        self._schedule_task: asyncio.Task | None = None
        self._running = False

    async def start(self) -> None:
        log.info("Starting live ingestion pipeline …")
        self._db = await asyncpg.create_pool(self._dsn, min_size=2, max_size=10)
        self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
        self._http = LeagueFeed(timeout_s=HTTP_TIMEOUT_S)
        # Pre-populate _completed_games from today's already-Final
        # games so a pipeline restart mid-afternoon doesn't trigger an
        # upsert storm for every game finished earlier in the day.
        await self._hydrate_completed_games()
        self._running = True
        self._schedule_task = asyncio.create_task(self._schedule_poller(), name="schedule-poller")
        log.info("Pipeline started.")

    async def _hydrate_completed_games(self) -> None:
        """Load today's Final game_pks into _completed_games on boot."""
        if self._db is None:
            return
        try:
            rows = await self._db.fetch(
                """
                SELECT game_pk
                FROM   raw.games
                WHERE  game_date = CURRENT_DATE
                  AND  status    = 'Final'
                """,
            )
            for r in rows:
                self._completed_games.add(int(r["game_pk"]))
            if self._completed_games:
                log.info(
                    "SIM-105: hydrated %d already-final game_pks; will skip "
                    "their _upsert_game_record() polls.",
                    len(self._completed_games),
                )
        except Exception as exc:  # noqa: BLE001
            log.warning(
                "SIM-105: could not hydrate _completed_games on boot: %s "
                "(restart will trigger one-time upsert storm)",
                exc,
            )

    async def stop(self) -> None:
        log.info("Stopping live ingestion pipeline …")
        self._running = False
        if self._schedule_task:
            self._schedule_task.cancel()
        for ws in self._ws_clients.values():
            ws.stop()
        self._ws_clients.clear()
        if self._http:
            await self._http.close()
        if self._redis:
            await self._redis.aclose()  # type: ignore[attr-defined]
        if self._db:
            await self._db.close()
        executor = getattr(self, "_vendor_executor", None)
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)
        log.info("Pipeline stopped.")

    async def _schedule_poller(self) -> None:
        """
        Polls the MLB schedule every SCHEDULE_POLL_S seconds.
        Spins up a WS subscription for any game that transitions to Live
        and tears it down when a game reaches Final.
        """
        while self._running:
            try:
                await self._sync_live_games()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                log.error("Schedule poll error: %s", exc)
            await asyncio.sleep(SCHEDULE_POLL_S)

    async def _sync_live_games(self) -> None:
        """Poll today's schedule: watch the live games, close the finished ones.

        A game that has not started (``Preview``) gets the pre-game
        odds cycle (:meth:`_persist_pregame_odds`), so every book's current
        line is stored before first pitch, not only once the game is live. An
        entry of a postponed, suspended or made-up game first drops the odds
        provider's cached facts of that game (:func:`_odds_facts_may_be_stale`).
        """
        # Yesterday through tomorrow in Eastern time, the league's day. The
        # container's clock is UTC, so date.today() would read tomorrow's
        # schedule from 8 pm Eastern while tonight's games are live.
        # Each entry is acted on by its own state; tomorrow's Preview games get
        # their lineups and pregame odds early.
        today = datetime.now(_EASTERN).date()
        params = schedule_params(
            today - timedelta(days=1), today + timedelta(days=1), SCHEDULE_HYDRATE
        )

        data = await self._http.get_json(mlb_client.SCHEDULE_URL, params)

        current_live: set[int] = set()

        for date_entry in data.get("dates", []):
            for game in date_entry.get("games", []):
                if _odds_facts_may_be_stale(game):
                    self._forget_odds_game(game.get("gamePk"))
                if was_moved(game):
                    continue

                game_pk = game["gamePk"]
                status = game.get("status", {}).get("abstractGameState", "")

                if status == "Live":
                    current_live.add(game_pk)
                    if game_pk not in self._ws_clients:
                        log.info("New live game detected: %s", game_pk)
                        # The last pre-pitch row per market and book
                        # becomes the closing row BEFORE the watcher starts,
                        # so the live cycle's first in-play row comes after.
                        await self._mark_closing_rows(game_pk, game)
                        await self.on_game_live(game_pk, datetime.now(UTC))
                        await self._start_watching(game_pk)
                        # Immediately fetch initial state (don't wait for first WS msg)
                        asyncio.create_task(self._refresh_game_state(game_pk))
                    # A game that started with no stored lineup gets its
                    # starting rows from the feed (once; later polls are free).
                    asyncio.create_task(self._write_live_lineup(game))

                elif status == "Final":
                    if game_pk in self._ws_clients:
                        log.info("Game %s finished — closing WS", game_pk)
                        self._ws_clients[game_pk].stop()
                        del self._ws_clients[game_pk]
                        # Tear down the cached builder when its game
                        # ends — keeps _builders bounded by today's live slate.
                        self._builders.pop(game_pk, None)
                        # Do one final state refresh to capture the finished state
                        asyncio.create_task(self._refresh_game_state(game_pk))
                        # Mark the game completed AFTER the final
                        # upsert fires.  All future polls will skip this game.
                        self._completed_games.add(game_pk)

                elif status == "Preview":
                    # Store every book's current line before first
                    # pitch. The pre-game cycle keeps its own ten-minute clock
                    # per game (PREGAME_ODDS_CADENCE_S), so most polls read
                    # nothing from the vendor. The task upserts the game row
                    # itself before its first odds INSERT (the foreign key).
                    asyncio.create_task(self._persist_pregame_odds(game_pk, game))
                    # The published lineup and the probable
                    # pitchers, so the game can be simulated before it starts.
                    asyncio.create_task(self._write_preview_lineup(game))

                # Skip _upsert_game_record() for games that have
                # already transitioned to Final.  For a 15-game slate with
                # 12 finished games this avoids ~1,080 wasted DB writes per
                # 3-hour afternoon.  Status==Final transitions still fall
                # through (the membership check kicks in next poll).
                if game_pk in self._completed_games and status == "Final":
                    continue

                # Upsert every game (Preview/Live/Final) into raw.games
                asyncio.create_task(self._upsert_game_record(game))
                # A game already Final when first seen (yesterday's,
                # in the three-day window) is upserted once, then skipped.
                if status == "Final":
                    self._completed_games.add(game_pk)

        await self._write_heartbeat(sorted(current_live))

    async def _broadcast_message(self, game_pk: int, payload: dict) -> None:
        """Send a browser-bound message.

        In the app's process (``LIVE_PIPELINE_ENABLED``) the publisher is the
        in-process ``connection_manager``; in the ``live`` container it is a
        :class:`live.broadcast.RedisBroadcaster`, and the app's bridge
        forwards the message to the browsers.
        """
        publisher = getattr(self, "_broadcaster", None) or connection_manager
        await publisher.broadcast(game_pk, payload)

    async def _write_heartbeat(self, live_game_pks: list[int]) -> None:
        """Write ``live:heartbeat`` and ``live:watching`` for /ready and the gauge."""
        redis = getattr(self, "_redis", None)
        if redis is None:
            return
        try:
            from live.broadcast import write_heartbeat

            await write_heartbeat(redis, live_game_pks)
        except Exception as exc:  # noqa: BLE001
            log.debug("heartbeat not written: %s", exc)

    async def _mark_closing_rows(self, game_pk: int, game: Mapping[str, Any]) -> tuple[int, int]:
        """Promote a game's closing rows the first time the poll sees it Live.

        The first-pitch instant is the poll's own time (UTC now): the poll runs
        every 30 seconds, so the instant is at most 30 seconds after MLB
        flipped the status. The scheduled start is the entry's ``gameDate``.
        The method calls :meth:`mark_closing_lines` and
        :meth:`mark_closing_prop_lines`, logs the two counts and never raises:
        a failed promotion is logged, and the nightly closing pass repairs it.
        A restart mid-game calls it again, with a later instant. A key that
        already holds a closing row is done, so the call leaves it alone. One
        limit: a key with no closing row yet (a book first posted in play, or a
        failed first promotion) can then take an in-play row with no stamp or
        a stamp inside the grace.
        Returns (game rows promoted, prop rows promoted).
        """
        first_pitch_at = datetime.now(UTC)
        scheduled_start = _scheduled_start(game)
        if getattr(self, "_db", None) is None:
            log.warning("closing rows not promoted for game %s: no database pool", game_pk)
            return 0, 0
        n_game = n_prop = 0
        try:
            n_game = await self.mark_closing_lines(
                game_pk, first_pitch_at, scheduled_start=scheduled_start
            )
        except Exception as exc:  # noqa: BLE001 — the poll must not stop on a failed promotion
            log.warning("closing game rows not promoted for game %s: %s", game_pk, exc)
        try:
            n_prop = await self.mark_closing_prop_lines(
                game_pk, first_pitch_at, scheduled_start=scheduled_start
            )
        except Exception as exc:  # noqa: BLE001 — the poll must not stop on a failed promotion
            log.warning("closing prop rows not promoted for game %s: %s", game_pk, exc)
        log.info(
            "closing rows promoted: game %s, %d game rows, %d prop rows",
            game_pk,
            n_game,
            n_prop,
        )
        return n_game, n_prop

    async def _start_watching(self, game_pk: int) -> None:
        self._refresh_locks[game_pk] = asyncio.Lock()
        # Pre-create the cached builder so the first refresh doesn't
        # take a (small) hit constructing one on the hot path.
        self._get_or_create_builder(game_pk)
        ws = MLBGameWebSocket(game_pk, on_update=self._refresh_game_state)
        self._ws_clients[game_pk] = ws
        ws.start()

    def _get_or_create_builder(self, game_pk: int) -> GameStateBuilder:
        """Cache one GameStateBuilder per game.  Disposed when the
        game transitions to Final (see _sync_live_games)."""
        builder = self._builders.get(game_pk)
        if builder is None:
            builder = GameStateBuilder(self._db)
            self._builders[game_pk] = builder
        return builder

    async def _refresh_game_state(self, game_pk: int) -> None:
        """
        Core update cycle for a single game:
          1. Fetch latest feed/live from MLB API  (Redis as fallback)
          2. Build game_state JSONB
          3. Upsert sim.lineup_state
          4. Cache to Redis
          5. Fetch odds
          6. Broadcast to frontend WS clients
          7. Signal re-simulation if warranted

        The one odds row fetched here goes to the broadcast only. The
        stored odds come from :meth:`_persist_game_odds_cycle` (every book's
        row of every game market, on the cadence) and
        :meth:`_persist_prop_odds_cycle`. Before first pitch the same two
        cycles run from the schedule poll (:meth:`_persist_pregame_odds`).
        """
        lock = self._refresh_locks.setdefault(game_pk, asyncio.Lock())
        if lock.locked():
            # A refresh is already in flight for this game; skip this signal
            return

        async with lock:
            try:
                feed = await self._fetch_feed(game_pk)
                if feed is None:
                    return

                # Reuse the per-game builder so play history accumulates
                # incrementally instead of being rebuilt from scratch every WS msg.
                builder = self._get_or_create_builder(game_pk)
                game_state = await builder.build(feed)
                odds = await self._fetch_odds(game_pk)

                await self._upsert_lineup_state(game_pk, game_state)
                # Pass both feed (for _fetch_feed fallback) and
                # game_state (for resimulate endpoint) — see _cache_to_redis.
                await self._cache_to_redis(
                    game_pk,
                    feed,
                    game_state,
                    feed["gameData"]["status"]["abstractGameState"],
                )
                # Every market the book posts goes into the odds table (owner
                # ruling 2026-09-12): every book's row of all fifteen game
                # markets, on the prop cadence gate (60 s), never the per-pitch
                # signal. The ``odds`` row above is not stored.
                await self._persist_game_odds_cycle(game_pk)
                # The player-prop odds, on the same refresh cycle.
                # _persist_prop_odds_cycle() throttles itself to
                # PROP_FETCH_CADENCE_S per game, so it does not fire on every
                # pitch signal of the socket.
                await self._persist_prop_odds_cycle(game_pk, game_state)

                # Determine whether this update marks the end of a plate
                # appearance before broadcasting, so the frontend knows whether
                # to expect incoming simulation results.
                pa_ended, completed_at_bat = self._should_resimulate(game_pk, feed)

                # Broadcast full payload to all frontend subscribers.
                # resim_triggered=True tells the frontend to show a loading
                # indicator while it waits for new simulation results.
                # The odds row goes out JSON-safe (no guard-only keys;
                # the stamp as ISO-8601 text).
                broadcast_payload = {
                    "type": "game_state_update",
                    "game_pk": game_pk,
                    "game_state": game_state,
                    "odds": _jsonable_odds(odds),
                    "resim_triggered": pa_ended,
                }
                await self._broadcast_message(game_pk, broadcast_payload)

                if pa_ended:
                    self._last_resim_at_bat[game_pk] = completed_at_bat
                    await self._signal_resimulation(game_pk, game_state)

            except Exception as exc:
                log.error("Error refreshing game %s: %s", game_pk, exc, exc_info=True)

    async def _fetch_feed(self, game_pk: int) -> dict | None:
        """
        Fetches feed/live from MLB Stats API.
        Falls back to cached Redis state if the API call fails, per the
        rate-limiting mitigation in the risk register.
        """
        try:
            return await self._http.get_json(mlb_client.GAME_FEED_URL.format(game_pk=game_pk))
        except aiohttp.ClientError as exc:
            log.warning("feed/live fetch failed game %s: %s — trying cache", game_pk, exc)

        # Redis fallback
        cached = await self._redis.get(f"game_feed:{game_pk}")
        if cached:
            log.info("Using cached state for game %s", game_pk)
            return json.loads(cached)

        log.error("No state available for game %s", game_pk)
        return None

    async def _persist_pregame_odds(self, game_pk: int, game: Mapping[str, Any]) -> int:
        """Store every book's current lines for a game before first pitch.

        ``_sync_live_games`` calls this on every schedule poll (every 30
        seconds) for each game in the ``Preview`` state; ``game`` is the
        game's hydrated schedule entry. The method has its own clock per game
        (``_last_pregame_fetch``): inside PREGAME_ODDS_CADENCE_S (ten minutes)
        of the last pass it returns 0 and calls neither cycle, so a game reads
        the vendor at most once every ten minutes before first pitch. Inside
        15 minutes of the entry's scheduled start the cadence is one
        minute (:func:`pregame_odds_cadence_s`), so the row the live marker
        promotes to closing at first pitch is fresh. The
        clock is set before the cycles run, so a failed pass also waits the
        full cadence, and a second poll that arrives while a pass is still
        running reads nothing.

        When the gate opens, the method runs the two cycles the live refresh
        runs: :meth:`_persist_game_odds_cycle` (every book's row of every game
        market) and the prop cycle, whose players come from
        :meth:`_pregame_prop_player_roles` (the probable pitchers, then the
        posted lineups). The rows are ``line_type='current'``, exactly as the
        live cycle writes them.

        The method runs as a detached task, so it logs a failure instead of
        raising it. Returns the rows sent (0 while the gate is closed).

        Review fix (2026-09-28): once the gate opens, the method first upserts
        the game's ``raw.games`` row and waits for it. ``raw.game_odds.game_pk``
        references ``raw.games``, and the schedule poll starts this task
        before its own upsert task, so on a game's first poll of the day the
        odds INSERT reached Postgres before the game row and failed the
        foreign key, and the ten-minute clock kept the moneyline from a retry.
        A failed upsert is logged and the cycles still run (the game row may
        exist already).
        """
        now = datetime.now(UTC)
        # Created lazily: the tests build the pipeline with __new__.
        clock = getattr(self, "_last_pregame_fetch", None)
        if clock is None:
            clock = {}
            self._last_pregame_fetch = clock
        last = clock.get(game_pk)
        # One minute apart inside 15 minutes of the scheduled start.
        cadence = pregame_odds_cadence_s(game, now)
        if last is not None and (now - last).total_seconds() < cadence:
            return 0
        clock[game_pk] = now
        if game.get("gamePk") is not None:
            try:
                await self._upsert_game_record(dict(game))
            except Exception as exc:  # noqa: BLE001 — a detached task must not raise
                log.warning("pre-game game-row upsert failed for game %s: %s", game_pk, exc)
        written = 0
        try:
            written += await self._persist_game_odds_cycle(game_pk)
            written += await self._persist_prop_roles_cycle(
                game_pk, self._pregame_prop_player_roles(game)
            )
        except Exception as exc:  # noqa: BLE001 — a detached task must not raise
            log.warning("pre-game odds cycle failed for game %s: %s", game_pk, exc)
        return written

    def _should_resimulate(self, game_pk: int, feed: dict) -> tuple[bool, int]:
        """
        Returns (should_resim: bool, at_bat_number: int).

        Re-simulation fires at the end of every plate appearance — detected by
        checking whether the current play's `about.isComplete` flag is True in
        the feed/live response.  We also guard against double-triggering: if
        the same at_bat_number already fired a resim this game (tracked in
        self._last_resim_at_bat), we skip it even if isComplete is still True
        (which it will be until the next PA starts).

        This means:
          - Every walk, strikeout, hit, HBP, fielder's choice, sac fly, etc.
            triggers a resim the moment the play completes.
          - Multiple WS messages during the same PA (mid-count updates, mound
            visits, pickoff attempts) do NOT trigger a resim.
          - The first message after a new PA begins will not trigger a resim
            until that PA itself completes.
        """
        game_status = feed.get("gameData", {}).get("status", {}).get("abstractGameState", "")
        if game_status not in ("Live",):
            return False, -1

        live_data = feed.get("liveData", {})
        current_play = live_data.get("plays", {}).get("currentPlay", {})
        about = current_play.get("about", {})

        is_complete = about.get("isComplete", False)
        at_bat_number = about.get("atBatIndex", -1) + 1  # 0-indexed in API, 1-indexed here

        if not is_complete:
            return False, at_bat_number

        # Guard: don't re-trigger for the same completed PA
        if self._last_resim_at_bat.get(game_pk) == at_bat_number:
            return False, at_bat_number

        return True, at_bat_number

    async def _signal_resimulation(self, game_pk: int, game_state: dict) -> None:
        """Call the simulation callback with the game state; with no callback
        set, log the signal."""
        if self._sim_cb:
            try:
                await self._sim_cb(game_pk, game_state)
            except Exception as exc:
                log.error("Simulation callback failed game %s: %s", game_pk, exc)
        else:
            log.info(
                "Re-sim signal (PA complete): game %s | at_bat %s | inning %s | score %s-%s",
                game_pk,
                game_state.get("play_history", [{}])[-1].get("at_bat_number", "?")
                if game_state.get("play_history")
                else "?",
                game_state.get("inning"),
                game_state.get("home_score"),
                game_state.get("away_score"),
            )

    async def _write_preview_lineup(self, game: dict) -> None:
        """Make a Preview game simulable.

        The game row first and awaited (``raw.game_lineups.game_pk`` is a
        foreign key), then the published-lineup writer
        (:class:`ingest.lineups.load_posted_lineups.PublishedLineupWriter`), which reads
        the game's feed only when the schedule's lineups or probables changed.
        """
        try:
            await self._upsert_game_record(game)
        except Exception as exc:  # noqa: BLE001
            log.warning("lineup: game row not upserted for %s: %s", game.get("gamePk"), exc)
            return
        source = await self._get_lineup_writer().on_preview(game)
        if source is not None:
            await self._on_lineup_published(int(game["gamePk"]), source)

    async def _write_live_lineup(self, game: dict) -> None:
        """Make a game that started with no stored lineup simulable (from its feed's box)."""
        source = await self._get_lineup_writer().on_live(game)
        if source is not None:
            await self._on_lineup_published(int(game["gamePk"]), source)

    def _get_lineup_writer(self) -> Any:
        """The one published-lineup writer of this pipeline (built on first use)."""
        writer = getattr(self, "_lineup_writer", None)
        if writer is None:
            from ingest.lineups.load_posted_lineups import PublishedLineupWriter

            async def get_json(url: str) -> Any:
                return await self._http.get_json(url)

            writer = PublishedLineupWriter(self._db, get_json)
            self._lineup_writer = writer
        return writer

    async def _on_lineup_published(self, game_pk: int, source: str) -> None:
        """Tell the game page a lineup is in (the Redis bridge carries it)."""
        broadcast = getattr(self, "_broadcast_message", None)
        if broadcast is None:
            return
        try:
            await broadcast(
                game_pk, {"type": "lineup_published", "game_pk": game_pk, "source": source}
            )
        except Exception as exc:  # noqa: BLE001
            log.debug("lineup_published not broadcast for %s: %s", game_pk, exc)

    async def _cache_to_redis(
        self, game_pk: int, feed: dict, game_state: dict, status: str
    ) -> None:
        """
        Writes two Redis keys per game refresh:

        1. ``game_feed:{game_pk}``   — raw MLB Stats API feed/live dict.
           Used by ``_fetch_feed()`` as a rate-limit fallback: when a
           subsequent HTTP call returns 429/error, the pipeline returns the
           last known feed rather than dropping the refresh cycle entirely.

        2. ``game_state:{game_pk}``  — built game_state JSONB.
           Used by the manual resimulate endpoint
           (POST /api/games/{game_pk}/resimulate) to serve the last known
           state without hitting the DB.

        ``_fetch_feed()`` reads ``game_feed:{game_pk}`` as its rate-limit
        fallback, so both keys must be written.
        """
        if self._redis is None:
            return
        ttl_secs = REDIS_TTL_DONE_S if status == "Final" else REDIS_TTL_LIVE_S
        try:
            await self._redis.setex("game_feed:" + str(game_pk), ttl_secs, json.dumps(feed))
            await self._redis.setex("game_state:" + str(game_pk), ttl_secs, json.dumps(game_state))
        except Exception as exc:
            log.warning("Redis cache write failed for game %s: %s", game_pk, exc)

    @property
    def live_game_pks(self) -> list:
        return list(self._ws_clients.keys())

    def is_watching(self, game_pk: int) -> bool:
        return game_pk in self._ws_clients
