# Function index: 11. Game day: the live service

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-11) says what this stage is.

## `live/run_live.py`

[Source](../../../live/run_live.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `wait_for_postgres` | Return once Postgres accepts a connection; raise after `timeout_s`. | `main` | — |
| `main` | *(no docstring)* | `run_live` (module level) | `wait_for_postgres`, `app.create_app` |

## `live/follow_games.py`

[Source](../../../live/follow_games.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `pregame_odds_cadence_s` | PURE: the pre-game cycle's cadence in seconds for one schedule entry. | `LiveIngestionPipeline._persist_pregame_odds`; 1 test file | `load_current_odds.scheduled_start_of` |
| `LiveIngestionPipeline` (class) | Orchestrates the full live data ingestion loop. | `startup.start_live_feed`, `app.create_app`; 15 test files | — |
| `LiveIngestionPipeline.__init__` | Parameters ---------- dsn asyncpg-compatible PostgreSQL DSN. | Python calls it; 1 test file | `fetch_odds.BettingProsOddsProvider`, `load_odds_to_db.odds_source`, `validate_odds.RefusalTally`, `parse_live_state.PlayHistory`, `client.LeagueFeed`, `mlb_socket.MLBGameWebSocket` |
| `LiveIngestionPipeline.start` | *(no docstring)* | by name: `LiveIngestionPipeline._start_watching`, `startup.start_live_feed`, `metrics._read_offsite_on_daemon_thread`, `fetch_odds.BettingProsOddsProvider._find_event`, `fetch_odds.BettingProsOddsProvider._guard_fields`, `load_pitch_tracking.main`, `app.create_app`, `backup_drill._run`, +1 more | `LiveIngestionPipeline._hydrate_completed_games`, `LiveIngestionPipeline._schedule_poller`, `client.LeagueFeed` |
| `LiveIngestionPipeline._hydrate_completed_games` | Load today's Final game_pks into _completed_games on boot. | `LiveIngestionPipeline.start` | — |
| `LiveIngestionPipeline.stop` | *(no docstring)* | by name: `LiveIngestionPipeline._sync_live_games`, `startup.close_resources`, `app.create_app` | — |
| `LiveIngestionPipeline._schedule_poller` | Polls the MLB schedule every SCHEDULE_POLL_S seconds. | `LiveIngestionPipeline.start` | `LiveIngestionPipeline._sync_live_games` |
| `LiveIngestionPipeline._sync_live_games` | Poll today's schedule: watch the live games, close the finished ones. | `LiveIngestionPipeline._schedule_poller` | `LiveIngestionPipeline._mark_closing_rows`, `LiveIngestionPipeline._odds_provider`, `LiveIngestionPipeline._persist_pregame_odds`, `LiveIngestionPipeline._refresh_game_state`, `LiveIngestionPipeline._start_watching`, `LiveIngestionPipeline._upsert_game_record`, `LiveIngestionPipeline._write_heartbeat`, `LiveIngestionPipeline._write_live_lineup`, +6 more |
| `LiveIngestionPipeline._broadcast_message` | Send a browser-bound message. | `LiveIngestionPipeline._on_lineup_published`, `LiveIngestionPipeline._refresh_game_state`, `app.create_app` | — |
| `LiveIngestionPipeline._write_heartbeat` | Write `live:heartbeat` and `live:watching` for /ready and the gauge. | `LiveIngestionPipeline._sync_live_games` | `broadcast.write_heartbeat` |
| `LiveIngestionPipeline._mark_closing_rows` | Promote a game's closing rows the first time the poll sees it Live. | `LiveIngestionPipeline._sync_live_games` | `load_current_odds.mark_closing_lines`, `load_current_odds.mark_closing_prop_lines`, `load_current_odds.scheduled_start_of` |
| `LiveIngestionPipeline._start_watching` | *(no docstring)* | `LiveIngestionPipeline._sync_live_games` | `LiveIngestionPipeline._play_history`, `LiveIngestionPipeline._refresh_game_state`, `mlb_socket.MLBGameWebSocket` |
| `LiveIngestionPipeline._play_history` | The play history of one game, made on first use. | `LiveIngestionPipeline._refresh_game_state`, `LiveIngestionPipeline._start_watching`, `app.create_app` | `parse_live_state.PlayHistory` |
| `LiveIngestionPipeline._refresh_game_state` | Core update cycle for a single game: 1. | `LiveIngestionPipeline._start_watching`, `LiveIngestionPipeline._sync_live_games` | `LiveIngestionPipeline._broadcast_message`, `LiveIngestionPipeline._cache_to_redis`, `LiveIngestionPipeline._fetch_feed`, `LiveIngestionPipeline._odds_provider`, `LiveIngestionPipeline._off_loop`, `LiveIngestionPipeline._persist_game_odds_cycle`, `LiveIngestionPipeline._persist_prop_odds_cycle`, `LiveIngestionPipeline._play_history`, +6 more |
| `LiveIngestionPipeline._fetch_feed` | Fetches feed/live from MLB Stats API. | `LiveIngestionPipeline._refresh_game_state`, `app.create_app` | `client.game_feed_url` |
| `LiveIngestionPipeline._persist_pregame_odds` | Store every book's current lines for a game before first pitch. | `LiveIngestionPipeline._sync_live_games` | `LiveIngestionPipeline._persist_game_odds_cycle`, `LiveIngestionPipeline._persist_prop_roles_cycle`, `LiveIngestionPipeline._upsert_game_record`, `pregame_odds_cadence_s`, `load_current_odds.prop_roles_from_schedule` |
| `LiveIngestionPipeline._upsert_game_record` | Write the game's `raw.games` row from its schedule entry (`write_live_game_row`). | `LiveIngestionPipeline._persist_pregame_odds`, `LiveIngestionPipeline._sync_live_games`, `LiveIngestionPipeline._write_preview_lineup` | `write_parent_rows.ScheduleColumns`, `write_parent_rows.write_live_game_row` |
| `LiveIngestionPipeline._persist_game_odds_cycle` | Load every book's row of every game market, at most once a minute per game. | `LiveIngestionPipeline._persist_pregame_odds`, `LiveIngestionPipeline._refresh_game_state` | `LiveIngestionPipeline._last_seen_available`, `LiveIngestionPipeline._odds_provider`, `LiveIngestionPipeline._off_loop`, `LiveIngestionPipeline._refusal_tally`, `load_current_odds.load_game_odds` |
| `LiveIngestionPipeline._persist_prop_odds_cycle` | The prop cycle of a live game: its players from the built game state. | `LiveIngestionPipeline._refresh_game_state` | `LiveIngestionPipeline._persist_prop_roles_cycle`, `load_current_odds.prop_roles_from_game_state` |
| `LiveIngestionPipeline._persist_prop_roles_cycle` | The prop cycle for a given role map (player_id → role). | `LiveIngestionPipeline._persist_pregame_odds`, `LiveIngestionPipeline._persist_prop_odds_cycle` | `LiveIngestionPipeline._last_seen_available`, `LiveIngestionPipeline._odds_provider`, `LiveIngestionPipeline._off_loop`, `LiveIngestionPipeline._refusal_tally`, `load_current_odds.load_prop_odds` |
| `LiveIngestionPipeline._should_resimulate` | Returns (should_resim: bool, at_bat_number: int). | `LiveIngestionPipeline._refresh_game_state` | — |
| `LiveIngestionPipeline._signal_resimulation` | Call the simulation callback with the game state; with no callback set, log the signal. | `LiveIngestionPipeline._refresh_game_state`, `app.create_app` | — |
| `LiveIngestionPipeline._write_preview_lineup` | Make a Preview game simulable. | `LiveIngestionPipeline._sync_live_games` | `LiveIngestionPipeline._league_json`, `LiveIngestionPipeline._lineup_memory`, `LiveIngestionPipeline._on_lineup_published`, `LiveIngestionPipeline._upsert_game_record`, `load_posted_lineups.load_preview_lineup` |
| `LiveIngestionPipeline._write_live_lineup` | Make a game that started with no stored lineup simulable (from its feed's box). | `LiveIngestionPipeline._sync_live_games` | `LiveIngestionPipeline._league_json`, `LiveIngestionPipeline._lineup_memory`, `LiveIngestionPipeline._on_lineup_published`, `load_posted_lineups.load_live_lineup` |
| `LiveIngestionPipeline._lineup_memory` | The lineup load's memory for this run (made on first use). | `LiveIngestionPipeline._write_live_lineup`, `LiveIngestionPipeline._write_preview_lineup` | `load_posted_lineups.LineupMemory` |
| `LiveIngestionPipeline._league_json` | One league read through the follower's reader (the lineup load's `get_json`). | `LiveIngestionPipeline._write_live_lineup`, `LiveIngestionPipeline._write_preview_lineup` | — |
| `LiveIngestionPipeline._on_lineup_published` | Tell the game page a lineup is in (the Redis bridge carries it). | `LiveIngestionPipeline._write_live_lineup`, `LiveIngestionPipeline._write_preview_lineup` | `LiveIngestionPipeline._broadcast_message` |
| `LiveIngestionPipeline._cache_to_redis` | Writes two Redis keys per game refresh: | `LiveIngestionPipeline._refresh_game_state` | — |
| `LiveIngestionPipeline._last_seen_available` | Whether `raw.game_odds.last_seen_at` exists (Alembic 0029), cached. | `LiveIngestionPipeline._persist_game_odds_cycle`, `LiveIngestionPipeline._persist_prop_roles_cycle` | `introspect.pg_column_exists_async` |
| `LiveIngestionPipeline._off_loop` | Run a synchronous vendor read on the follower's one worker thread. | `LiveIngestionPipeline._persist_game_odds_cycle`, `LiveIngestionPipeline._persist_prop_roles_cycle`, `LiveIngestionPipeline._refresh_game_state` | — |
| `LiveIngestionPipeline._odds_provider` | The odds provider: the one set in `__init__`, else a new BettingPros provider. | `LiveIngestionPipeline._persist_game_odds_cycle`, `LiveIngestionPipeline._persist_prop_roles_cycle`, `LiveIngestionPipeline._refresh_game_state`, `LiveIngestionPipeline._sync_live_games` | `fetch_odds.BettingProsOddsProvider`, `load_odds_to_db.odds_source` |
| `LiveIngestionPipeline._refusal_tally` | The follower's refusal tally, created on first use. | `LiveIngestionPipeline._persist_game_odds_cycle`, `LiveIngestionPipeline._persist_prop_roles_cycle` | `validate_odds.RefusalTally` |
| `LiveIngestionPipeline.live_game_pks` | *(no docstring)* | `app.create_app` | — |
| `LiveIngestionPipeline.is_watching` | *(no docstring)* | `app.create_app` | — |

## `live/app.py`

[Source](../../../live/app.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `game_state_ws` | *(no docstring)* | registered by `@ws_router.websocket` | `auth.authenticate_websocket`, `broadcast.RedisBridge.release`, `broadcast.RedisBridge.retain` |
| `create_app` | The live service's app: the pipeline, the WebSocket and odds routes, a rate-limited resimulate endpoint and `/health`. | `run`, `run_live.main`; 1 test file | `parse_live_state.build_live_state`, `broadcast.RedisBroadcaster`, `broadcast._json_default`, `broadcast.heartbeat_age_s`, `follow_games.LiveIngestionPipeline`, `follow_games.LiveIngestionPipeline._broadcast_message`, `follow_games.LiveIngestionPipeline._fetch_feed`, `follow_games.LiveIngestionPipeline._play_history`, +3 more |
| `run` | *(no docstring)* | `app` (module level) | `create_app` |

## `live/mlb_socket.py`

[Source](../../../live/mlb_socket.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `MLBGameWebSocket` (class) | Subscribes to the MLB gameday push feed for a single game_pk. | `follow_games.LiveIngestionPipeline.__init__`, `follow_games.LiveIngestionPipeline._start_watching` | — |
| `MLBGameWebSocket.__init__` | *(no docstring)* | Python calls it | — |
| `MLBGameWebSocket.start` | *(no docstring)* | by name: `startup.start_live_feed`, `metrics._read_offsite_on_daemon_thread`, `fetch_odds.BettingProsOddsProvider._find_event`, `fetch_odds.BettingProsOddsProvider._guard_fields`, `load_pitch_tracking.main`, `app.create_app`, `follow_games.LiveIngestionPipeline._start_watching`, `backup_drill._run`, +1 more | — |
| `MLBGameWebSocket.stop` | *(no docstring)* | by name: `startup.close_resources`, `app.create_app`, `follow_games.LiveIngestionPipeline._sync_live_games`, `follow_games.LiveIngestionPipeline.stop` | — |
| `MLBGameWebSocket._run` | *(no docstring)* | by name: `MLBGameWebSocket.start`, `sim_jobs.SimJobRegistry.submit` | — |

## `live/broadcast.py`

[Source](../../../live/broadcast.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `channel` | *(no docstring)* | `RedisBridge._pump`, `RedisBroadcaster.broadcast` | — |
| `RedisBroadcaster` (class) | Publishes browser-bound messages on the game's Redis channel. | `app.create_app`; 1 test file | — |
| `RedisBroadcaster.__init__` | *(no docstring)* | Python calls it | — |
| `RedisBroadcaster.broadcast` | *(no docstring)* | by name: `follow_games.LiveIngestionPipeline._broadcast_message` | `channel` |
| `write_heartbeat` | The live service's heartbeat and its list of live games (90-second TTL). | `follow_games.LiveIngestionPipeline._write_heartbeat`; 1 test file | — |
| `heartbeat_age_s` | Seconds since the live service's last poll; None when it never wrote one (or it expired). | `heartbeat_status`, `app.create_app`; 1 test file | — |
| `heartbeat_status` | `ok`, `stale` or `absent` for `/ready`. | `main.create_app`; 1 test file | `heartbeat_age_s` |
| `RedisBridge` (class) | The app side: one Redis subscription per watched game, reference-counted. | `startup.start_live_feed`; 1 test file | — |
| `RedisBridge.__init__` | *(no docstring)* | Python calls it | — |
| `RedisBridge.retain` | A browser started watching `game_pk`; the first one subscribes. | `app.game_state_ws` | `RedisBridge._pump` |
| `RedisBridge.release` | A browser left; the last one stops the subscription. | `RedisBridge.close`, `app.game_state_ws`, `run_batch._prewarm_worker` | — |
| `RedisBridge.watching` | *(no docstring)* | none found | — |
| `RedisBridge.close` | *(no docstring)* | by name: `auth.authenticate_websocket`, `bundle_watch.duckdb_writer_free`, `startup.close_resources`, `startup.open_read_only_pool`, `game._replay_call`, `historical_loader._fetch_final_games`, `historical_loader.run`, `build_bundle._build`, +79 more | `RedisBridge.release` |
| `RedisBridge._pump` | *(no docstring)* | `RedisBridge.retain` | `channel` |
| `_json_default` | The `json.dumps` fallback: a date or a datetime as ISO-8601 text. | `ConnectionManager.broadcast`, `app.create_app`; 1 test file | — |
| `ConnectionManager` (class) | Manages frontend WebSocket clients subscribed to individual game channels. | `broadcast` (module level); 3 test files | — |
| `ConnectionManager.__init__` | *(no docstring)* | Python calls it | — |
| `ConnectionManager.connect` | *(no docstring)* | none found | — |
| `ConnectionManager.disconnect` | *(no docstring)* | none found | — |
| `ConnectionManager.broadcast` | Send a JSON payload to all clients watching this game. | by name: `follow_games.LiveIngestionPipeline._broadcast_message` | `_json_default` |
| `ConnectionManager.subscriber_count` | *(no docstring)* | none found | — |
