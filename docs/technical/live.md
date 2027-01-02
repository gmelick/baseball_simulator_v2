# Live service

The `live` service follows the day's games. It is a trigger: it decides when, and the
steps of [`ingest/`](ingest.md) and [`betting/`](betting.md) do the work. Its code lives in
`live/`. Every 30 seconds it reads the league's schedule and acts on each game's status.
It watches each live game's push socket, and after each signal it re-reads the game's
feed. It publishes every browser-bound message on Redis; the app's bridge forwards them
to the browsers. The table layouts are on the [database page](database.md).

| File | What it holds |
|---|---|
| [`live/run_live.py`](../../live/run_live.py) | The entry point of the compose `live` service |
| [`live/follow_games.py`](../../live/follow_games.py) | The game follower: the 30-second poll, the action for each status, the refresh after each socket signal, the odds clock |
| [`live/app.py`](../../live/app.py) | The service's own web app, and the browser socket route the API mounts |
| [`live/settings.py`](../../live/settings.py) | The cadences, the cache lifetimes, the socket address |
| [`live/mlb_socket.py`](../../live/mlb_socket.py) | The league's change signal: one game's push socket |
| [`live/broadcast.py`](../../live/broadcast.py) | The Redis channel to the browsers, the heartbeat, the browser sockets |

## What each status calls

The poll reads the schedule from yesterday to tomorrow, in Eastern time, the league's day.
For each entry it first makes the odds provider forget a postponed, suspended or made-up
game, once per change of the entry (`_forget_moved_game`). Then it skips a moved
entry (`was_moved`) and acts on the entry's `abstractGameState`.

| Status | When | The step it calls | Where the step lives |
|---|---|---|---|
| Preview | Each poll; the odds at most every ten minutes, every minute inside 15 minutes of the start | The game row first (the foreign key), then every book's current lines and the props of the probable pitchers and the posted lineups | `write_live_game_row`, `write_schedule_fields` in [`ingest/games/write_parent_rows.py`](ingest.md#ingestgameswrite_parent_rowspy); `load_current_odds` in [`betting/load_current_odds.py`](betting.md#bettingload_current_oddspy), for the players of `players_from_schedule` |
| Preview | Each poll; a feed read only when the lineups or the probables change | The game row, then the posted lineup | `load_preview_lineup` in [`ingest/lineups/load_posted_lineups.py`](ingest.md#ingestlineupsload_posted_lineupspy) |
| Live, first time seen | Once per game | Each book's last pre-pitch row becomes `closing`; then `raw.games.first_pitch_at`; then the socket watcher starts and the first refresh runs | `promote_closing_rows` (betting); `record_first_pitch` (ingest) |
| Live | Each poll | A started game with no stored lineup gets its starting rows from the feed's box (once) | `load_live_lineup` (ingest) |
| Live, socket signal | Each message on the game's push socket | The refresh below | |
| Final, watched | Once | The watcher stops, the play history is dropped, one last refresh runs, the game joins the completed set | |
| Every status | Each poll, except a game already completed | The game row from the schedule entry | `write_live_game_row` (ingest) |

At the end of each poll the follower writes the heartbeat (`write_heartbeat`).

**The refresh after a socket signal** (`_refresh_game_state`). A lock skips a signal
while a refresh of the same game runs.

1. Read the game's feed through `LeagueFeed`. On a network error, take the Redis copy
   (`game_feed:{game_pk}`).
2. Build the game state from the feed: `build_live_state` with the game's
   `PlayHistory`, so only the new plays are parsed ([ingest](ingest.md#ingestgamesparse_live_statepy)).
3. Write the state into `sim.lineup_state` (`write_live_state`).
4. Cache the feed and the state in Redis: 60 seconds while live, an hour once Final.
5. Start the odds load as its own task (`_load_odds`): every book's game markets and the
   props of the players in the state (`players_from_game_state`), at most once a minute per
   game. The refresh does not wait for it, so a slow vendor delays neither the next step
   nor the next signal.
6. Publish `game_state_update` on the game's Redis channel. It carries no odds. At the end
   of a plate appearance (`about.isComplete`, once per at-bat) set `resim_triggered` and
   call the simulation callback; with no callback, log the signal.

**The odds clock.** The follower keeps one clock per game for its odds load. A live game
loads at most every 60 seconds; a game before its start at most every 600 seconds, or 60
inside 900 seconds of the start (`pregame_odds_cadence_s`). The clock is set before the
load runs, so a failed load also waits. A game whose load still runs starts no second one:
the vendor reads of every game share one worker thread (`_off_loop`), so a load can take
longer than the cadence. The check and the write run on the event loop.

**One publisher.** The app mounts this folder's browser socket route (`ws_router`)
whatever else runs. `LIVE_PIPELINE_ENABLED` (default off) starts the follower inside the
app instead of the bridge (`api/app/startup.py`, `start_live_feed`). Never set it while the
`live` service runs: two publishers would double-write every table.

**Docker.** The compose `live` service runs `python -m live.run_live`, with a 1 GB memory
cap. Its health check reads `/health`. [docker-compose.yml](../../docker-compose.yml)
mounts `./live`, `./pipeline`, `./ingest`, `./betting`, `./db`, `./api`, `./simulation`
and `./operations` into it, so an edit there needs no image rebuild.

### What the service writes

| Store | What | The step that writes it |
|---|---|---|
| `raw.games` | Each game of the three-day window, with its status and the schedule's fields; `first_pitch_at` once a game turns Live. | `write_live_game_row`, `write_schedule_fields`, `record_first_pitch` |
| `raw.game_lineups` | The published or projected starting rows of a game the final box has not reached. | `load_preview_lineup`, `load_live_lineup` |
| `raw.players` | A player the database does not know yet, before his lineup row (the foreign key). | the lineup load's `_ensure_players` |
| `raw.game_odds`, `raw.prop_odds` | Every book's current rows, and the closing stamp at first pitch. | `load_current_odds`, `promote_closing_rows` |
| `sim.lineup_state` | Each live game's state, kept for 24 hours. | `write_live_state` |
| Redis | `game_feed:{game_pk}` and `game_state:{game_pk}`; `live:heartbeat` and `live:watching`; `resim_cooldown:{game_pk}`; the channel `live:game:{game_pk}`. | the follower, `live/broadcast.py`, the app's resimulate route |

---

## The modules

### `live/run_live.py`

[Source](../../live/run_live.py) · 71 lines · Tests: none

The `live` service's entry point.

| Function | What it does | Called from |
|---|---|---|
| `wait_for_postgres` | Returns once Postgres accepts a connection. It raises after `DB_WAIT_S` (600 seconds). | `main` |
| `main` | Reads `BASEBALL_DB_DSN` and `REDIS_URL`, waits for Postgres, builds `create_app(publish_to_redis=True)` and serves it with uvicorn on `LIVE_PORT` (default 8001). | the compose `live` service |

The service passes no simulation callback, so the end of a plate appearance is logged, not
simulated.

**Watch out:** `main` imports `live.app` before it sets up the logging. The import sets
up the logging of `live/follow_games.py` first, so `LOG_LEVEL` and `main`'s log format
have no effect.

### `live/follow_games.py`

[Source](../../live/follow_games.py) · 800 lines · Tests: [test_live_pipeline.py](../../tests/unit/live/test_live_pipeline.py), [test_live_pipeline_bugs.py](../../tests/unit/ingest/test_live_pipeline_bugs.py), [test_live_pipeline_setup.py](../../tests/unit/live/test_live_pipeline_setup.py), [test_live_bridge.py](../../tests/unit/live/test_live_bridge.py), [test_odds_closing_rows.py](../../tests/unit/betting/test_odds_closing_rows.py), [test_odds_writers.py](../../tests/unit/betting/test_odds_writers.py), [test_odds_game_markets.py](../../tests/unit/betting/test_odds_game_markets.py), [test_odds_provider_ingestion.py](../../tests/unit/betting/test_odds_provider_ingestion.py), [test_odds_provider_pin.py](../../tests/unit/betting/test_odds_provider_pin.py), [test_odds_vocabulary.py](../../tests/unit/betting/test_odds_vocabulary.py), [test_published_lineup_writer.py](../../tests/unit/live/test_published_lineup_writer.py), [test_venue_id_fallback.py](../../tests/unit/ingest/test_venue_id_fallback.py), [test_live_game_upsert.py](../../tests/integration/test_live_game_upsert.py)

`LiveIngestionPipeline`, the game follower. It is a class because it holds what lives
between polls: the Postgres pool, the Redis client, the league reader, the socket
watchers, the locks, the clocks, the play histories, the lineup memory and the vendor
thread.

| Method | What it does | Called from |
|---|---|---|
| `start` / `stop` | `start` opens the pool, Redis and the `LeagueFeed` reader, loads today's Final games into the completed set (`_hydrate_completed_games`) and starts the poller. `stop` closes them all and the vendor thread. | `create_app`'s lifespan; `api/app/startup.py` (with `LIVE_PIPELINE_ENABLED`) |
| `_sync_live_games` | The 30-second poll: the table "What each status calls". | `_schedule_poller` |
| `_refresh_game_state` | One update of one game (the refresh above). | `MLBGameWebSocket`, `_sync_live_games` |
| `_fetch_feed` | The game's feed through `LeagueFeed`; on an `aiohttp.ClientError`, the Redis copy. | `_refresh_game_state`, the resimulate route |
| `_mark_closing_rows` | The first time the poll sees a game Live: the two closing stamps with the poll's time as first pitch and the entry's `gameDate` as the scheduled start. It logs the counts and never raises. | `_sync_live_games` |
| `_persist_pregame_odds` | Before first pitch: the players and the cadence from the schedule entry, then `_load_odds`. | `_sync_live_games` |
| `_load_odds` | One game's odds load: its clock, the one-load-at-a-time rule, the game row of a game that has not started (awaited: the foreign key), then `load_current_odds`. It logs a failure and never raises. | `_refresh_game_state`, `_persist_pregame_odds` |
| `_forget_moved_game` | Makes the odds provider forget a postponed, suspended or made-up game (`game_facts_may_be_stale`), once per status, date and start of the entry. | `_sync_live_games` |
| `_upsert_game_record` | The game row from a schedule entry (`write_live_game_row`), with the follower's `ScheduleColumns` record. | `_sync_live_games`, `_load_odds`, `_write_preview_lineup` |
| `_write_preview_lineup`, `_write_live_lineup` | Call the lineup load, then publish `lineup_published`. The preview path writes the game row first. | `_sync_live_games` |
| `_should_resimulate`, `_signal_resimulation` | True once per completed plate appearance; the callback, or a log line. | `_refresh_game_state`, the resimulate route |
| `_cache_to_redis` | `game_feed:{game_pk}` and `game_state:{game_pk}`. | `_refresh_game_state` |
| `_broadcast_message` | Sends a message through the Redis publisher, else through the in-process browser sockets (`connection_manager`). | the refresh, the lineup methods, the resimulate route |
| `_play_history`, `_lineup_memory`, `_league_json` | The game's `PlayHistory`; the run's `LineupMemory`; one league read for the lineup load. | the refresh; the lineup methods |
| `_off_loop`, `_odds_provider`, `_refusal_tally` | The vendor thread; the odds provider (made on first use); the load guard's refusal tally. | `_load_odds`; `_forget_moved_game` |
| `pregame_odds_cadence_s` (a function) | The pre-game cadence of one entry: 60 seconds inside 900 seconds of the start (or past it), else 600. | `_persist_pregame_odds` |

**Flags:** `BASEBALL_DB_DSN` and `REDIS_URL` (both required). `ODDS_API_KEY` (read by the
BettingPros provider). `LIVE_PROJECTED_LINEUPS` (read by the lineup load).

**Watch out:** the closing rows depend on the poll's own clock. Some keys have no closing
row at first pitch, such as a book that first posts in play. Such a key can take an
in-play row on a later promotion. The module sets up the root logger when it is
imported (`logging.basicConfig`), in the app's process too.

### `live/app.py`

[Source](../../live/app.py) · 178 lines · Tests: [test_live_pipeline.py](../../tests/unit/live/test_live_pipeline.py), [test_live_resimulate_cooldown.py](../../tests/unit/live/test_live_resimulate_cooldown.py), [test_live_bridge.py](../../tests/unit/live/test_live_bridge.py), [test_route_auth_coverage.py](../../tests/unit/api/test_route_auth_coverage.py), [test_api_main_wiring.py](../../tests/unit/api/test_api_main_wiring.py), [test_api_end_to_end.py](../../tests/integration/test_api_end_to_end.py)

| Function | What it does | Called from |
|---|---|---|
| `game_state_ws` | The browser socket `/ws/games/{game_pk}` on `ws_router`. It checks the login first, joins the game's browser sockets and holds a bridge subscription while open. It pings after 30 seconds of silence. | `api/app/main.py` and `create_app` mount `ws_router` |
| `create_app` | The live app: the follower's lifespan (with `publish_to_redis`, a `RedisBroadcaster`), `ws_router`, `/health` (503 when the heartbeat is absent or older than 90 seconds), `/api/pipeline/status`, and `POST /api/games/{game_pk}/resimulate` with a 10-second cooldown per game. The resimulate route builds the state from the feed, or takes the Redis copy for a game it does not watch. | `run_live.main` |
| `run` | `create_app` served with uvicorn, for a run by hand. | `python -m live.app` |

### `live/settings.py`

[Source](../../live/settings.py) · 68 lines

The MLB socket address and its reconnect backoff (2 to 60 seconds); the schedule hydrate
(`probablePitcher,lineups`); the 30-second poll; the 10-second read time-out; the Redis
lifetimes (60 seconds live, an hour once Final); the 10-second resimulate cooldown; the
60-second odds cadence; the pre-game cadences (600 seconds, and 60 inside 900 seconds of
the start). `_EASTERN` is the league's time zone.

### `live/mlb_socket.py`

[Source](../../live/mlb_socket.py) · 86 lines · Tests: [test_live_pipeline.py](../../tests/unit/live/test_live_pipeline.py)

`MLBGameWebSocket`: one game's MLB push socket. Any message is a change signal; the
socket calls the follower's refresh and never reads the message. It reconnects with a
doubling backoff and stops on a normal close.

### `live/broadcast.py`

[Source](../../live/broadcast.py) · 252 lines · Tests: [test_live_bridge.py](../../tests/unit/live/test_live_bridge.py), [test_live_connection_manager.py](../../tests/unit/live/test_live_connection_manager.py), [test_live_pipeline.py](../../tests/unit/live/test_live_pipeline.py)

The road from the live service to the browsers. The channel stores nothing. A browser
that connects late gets the next message; the game page reads `/live` for the current
state.

| Function / class | What it does | Called from |
|---|---|---|
| `RedisBroadcaster` | Publishes each message on `live:game:{game_pk}`. A failed publish logs a warning; the next poll sends a new message. | `create_app`'s lifespan |
| `RedisBridge` | The app side: one subscription per watched game, counted by reference. The last browser to leave ends it. | `api/app/startup.py` (`start_live_feed`), `game_state_ws` |
| `ConnectionManager`, `connection_manager` | The browser sockets of each game in this process. A broadcast sends to a copy of the set and drops a dead socket. | `game_state_ws`; the bridge's forward; the in-app follower |
| `write_heartbeat` / `heartbeat_age_s` / `heartbeat_status` | `live:heartbeat` (the poll time) and `live:watching` (the live games), each with a 90-second lifetime; the heartbeat's age; `ok`, `stale` or `absent`. | the follower; the live `/health`; `api/app/main.py` (`/ready`) |
| `_json_default` | The JSON fallback of both publishers: a date or a datetime as ISO-8601 text. | the two publishers |

`api/routes/metrics.py` reads `HEARTBEAT_KEY` for its freshness gauge.
