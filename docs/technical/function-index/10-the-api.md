# Function index: 10. The API

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-10) says what this stage is.

## `api/app/main.py`

[Source](../../../api/app/main.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_background_prewarm` | Warm the sim runner's workers, off the startup path. | `lifespan` | `run_batch.BatchRunner.prewarm` |
| `lifespan` | Open the app's resources at startup and close them at shutdown. | `create_app`; 1 test file | `_background_prewarm`, `env_check.validate_environment`, `sim_jobs.SimJobRegistry`, `sim_jobs.SimJobRegistry.recover_orphans`, `startup.build_engines`, `startup.build_sim_runner`, `startup.close_resources`, `startup.load_calibration`, +11 more |
| `create_app` | Build the app: the middleware, every router and the health, readiness and SPA routes. | `main` (module level); 4 test files | `lifespan`, `auth.LatencyMiddleware`, `auth.RateLimitMiddleware`, `auth._auth_disabled`, `auth.resolve_cors_origins`, `errors.install_exception_handlers`, `middleware.ParkFactorSourceMiddleware`, `broadcast.heartbeat_status`, +1 more |

## `api/app/startup.py`

[Source](../../../api/app/startup.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_engines` | Build the pitcher engine and all eleven similarity engines. | `main.lifespan` | `state.build_all_engines`, `state.build_pitcher_engine` |
| `load_calibration` | Load the calibration report and apply it. | `main.lifespan` | `state.apply_calibration_to_engines`, `state.load_calibration_report`, `win_probability.CalibrationMap.from_report` |
| `open_assistant_client` | Create the Data Lab assistant's client when `ANTHROPIC_API_KEY` is set. | `main.lifespan` | — |
| `open_read_only_pool` | Open the read-only pool, check its role, and keep it only when the role is safe. | `main.lifespan` | `state.redact_dsn`, `sql_safety.ReadOnlyRoleCheck`, `sql_safety.ReadOnlyRoleCheck.acceptable`, `sql_safety.ReadOnlyRoleCheck.flags`, `sql_safety.check_read_only_role` |
| `start_live_feed` | Start the live pipeline in this process, or bridge the live service's messages. | `main.lifespan` | `broadcast.RedisBridge`, `follow_games.LiveIngestionPipeline` |
| `build_sim_runner` | Build the one long-lived BatchRunner, `app.state.sim_runner`. | `main.lifespan` | `bundle_watch.pin_bundle_version`, `find_version.bundle_link`, `load_bundle.EngineArtifacts.extract_shared_arrays`, `load_bundle.EngineArtifacts.load`, `flags.read_int`, `run_batch.BatchRunner`, `run_batch.default_max_workers`, `run_batch.make_cache` |
| `start_bundle_watch` | Restart the app when the nightly rebuild publishes a new bundle version. | `main.lifespan` | `bundle_watch.restart_enabled`, `bundle_watch.watch_for_new_bundle`, `sim_jobs.SimJobRegistry.active_count`, `find_version.bundle_link` |
| `close_resources` | Close what the startup steps opened, in reverse order of acquisition. | `main.lifespan` | `find_version.unmark_in_use` |

## `api/app/env_check.py`

[Source](../../../api/app/env_check.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `validate_environment` | Check that every required environment variable is set; raise RuntimeError if not. | `main.lifespan`; 2 test files | `auth._auth_disabled` |

## `api/app/middleware.py`

[Source](../../../api/app/middleware.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ParkFactorSourceMiddleware` (class) | Stamp `X-Park-Factor-Source` on every response (the park-factor source, SIM-453). | `main.create_app` | — |
| `ParkFactorSourceMiddleware.dispatch` | *(no docstring)* | none found | `build_game_inputs.ParkFactorSource.header_value`, `build_game_inputs.park_factor_source_status` |

## `api/app/state.py`

[Source](../../../api/app/state.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_is_duckdb_lock_error` | True for the IOException DuckDB raises while another process holds the file. | `retry_on_duckdb_lock` | — |
| `_boot_lock_wait_s` | `SIM_BOOT_LOCK_WAIT_S`, read through the flag registry. | `retry_on_duckdb_lock` | `flags.read_float` |
| `retry_on_duckdb_lock` | Run `fn`; while a DuckDB writer holds the file, wait and try again. | `build_all_engines`, `build_pitcher_engine`; 1 test file | `_boot_lock_wait_s`, `_is_duckdb_lock_error` |
| `build_pitcher_engine` | Construct and build the PitcherSimilarityEngine. | `startup.build_engines`; 1 test file | `retry_on_duckdb_lock`, `pitcher.PitcherSimilarityEngine` |
| `_default_engine_loader` | Import `class_name` from `module_path`. | `build_all_engines` | — |
| `build_all_engines` | Build all eleven similarity engines, keyed by their registry name. | `startup.build_engines`; 1 test file | `_default_engine_loader`, `retry_on_duckdb_lock` |
| `load_calibration_report` | Load a `CalibrationReport` from a JSON file, or None. | `startup.load_calibration`, `accuracy_comparison.run`, `replay._worker_lazy_init`; 1 test file | `write_report.CalibrationReport.from_json` |
| `apply_calibration_to_engines` | Apply a fitted `CalibrationReport` to every engine that supports it. | `startup.load_calibration`; 1 test file | — |
| `NameResolver` (class) | An async callable: an iterable of player ids to `{player_id: full_name}`. | `make_pg_name_resolver`, `similarity.get_name_resolver`, `similarity.get_pitcher_similarity_distribution` | — |
| `NameResolver.__call__` | *(no docstring)* | Python calls it | — |
| `make_pg_name_resolver` | Build a NameResolver over `raw.players`. | `main.lifespan`; 1 test file | `NameResolver` |
| `make_cache_key` | The Redis key of a similarity-distribution payload. | `similarity.get_pitcher_similarity_distribution`; 2 test files | — |
| `SimilarityCache` (class) | The async cache interface of the similarity route: `get_json` and `set_json`. | `similarity.get_pitcher_similarity_distribution`, `similarity.get_similarity_cache` | — |
| `SimilarityCache.get_json` | *(no docstring)* | by name: `similarity.get_pitcher_similarity_distribution`, `client.LeagueFeed.game_feed_payload`, `client.LeagueFeed.schedule_payload`, `fill_missing_venues._fetch_venue_id`, `follow_games.LiveIngestionPipeline._fetch_feed`, `follow_games.LiveIngestionPipeline._league_json`, `follow_games.LiveIngestionPipeline._sync_live_games` | — |
| `SimilarityCache.set_json` | *(no docstring)* | by name: `similarity.get_pitcher_similarity_distribution` | — |
| `RedisSimilarityCache` (class) | The Redis implementation: JSON strings under :func:`make_cache_key` keys. | `open_redis_cache`; 1 test file | — |
| `RedisSimilarityCache.__init__` | *(no docstring)* | Python calls it | — |
| `RedisSimilarityCache.get_json` | *(no docstring)* | by name: `similarity.get_pitcher_similarity_distribution`, `client.LeagueFeed.game_feed_payload`, `client.LeagueFeed.schedule_payload`, `fill_missing_venues._fetch_venue_id`, `follow_games.LiveIngestionPipeline._fetch_feed`, `follow_games.LiveIngestionPipeline._league_json`, `follow_games.LiveIngestionPipeline._sync_live_games` | — |
| `RedisSimilarityCache.set_json` | *(no docstring)* | by name: `similarity.get_pitcher_similarity_distribution` | — |
| `open_redis_cache` | Open a Redis client and wrap it in a SimilarityCache. | `main.lifespan` | `RedisSimilarityCache` |
| `open_pg_pool` | Open an asyncpg pool on a PostgreSQL DSN. | `main.lifespan` | — |
| `redact_dsn` | Return `dsn` with its password masked, for a log line. | `startup.open_read_only_pool`; 1 test file | — |

## `api/app/auth.py`

[Source](../../../api/app/auth.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_is_development` | True when ENVIRONMENT is development. | `cookie_kwargs`, `resolve_cors_origins` | — |
| `_env_flag` | Parse an on/off environment variable. | `RateLimitMiddleware.__init__`, `_auth_disabled` | — |
| `_auth_disabled` | True when `AUTH_DISABLED` is set to a value that is not off. | `authenticate_websocket`, `require_auth`, `env_check.validate_environment`, `main.create_app`, `auth.me` | `_env_flag` |
| `_configured_api_keys` | Parse `API_KEYS` (comma-separated) into a set of non-empty keys. | `RateLimitMiddleware._client_key`, `_authenticate` | — |
| `_session_ttl_seconds` | Session lifetime in seconds. | `_mint_session_token`, `cookie_kwargs`, `auth.login`, `auth.me` | — |
| `_get_secret_key` | HMAC signing key from the SECRET_KEY env var. | `_mint_session_token`, `_verify_session_token`, `auth.login`; 1 test file | — |
| `_get_auth_password` | Shared browser login password from the AUTH_PASSWORD env var. | `auth.login` | — |
| `_b64url_encode` | URL-safe base64 with the `=` padding removed. | `_mint_session_token`, `_verify_session_token`; 1 test file | — |
| `_b64url_decode` | Decode :func:`_b64url_encode` text, restoring its padding. | `_verify_session_token` | — |
| `_mint_session_token` | Create a signed session token for `subject`. | `auth.login`; 2 test files | `_b64url_encode`, `_get_secret_key`, `_session_ttl_seconds` |
| `_verify_session_token` | Verify a session token string. | `_authenticate`; 1 test file | `_b64url_decode`, `_b64url_encode`, `_get_secret_key` |
| `cookie_kwargs` | Build the kwargs to pass to `response.set_cookie` / `response.delete_cookie`. | `auth.login`, `auth.logout` | `_is_development`, `_session_ttl_seconds` |
| `Principal` (class) | The caller that a credential proves. | `_authenticate` | — |
| `_presented_api_key` | Return the API key that a request presents, or None. | `RateLimitMiddleware._client_key`, `_authenticate` | — |
| `_key_matches` | True when `presented` equals one configured key. | `RateLimitMiddleware._client_key`, `_authenticate` | — |
| `_authenticate` | Check the session cookie, then the API key. | `authenticate_websocket`, `require_auth`, `auth.me` | `Principal`, `_configured_api_keys`, `_key_matches`, `_presented_api_key`, `_verify_session_token` |
| `require_auth` | FastAPI dependency: the caller must present a valid credential. | `betting` (module level), `betting.get_game_edges`, `betting.get_game_signals`, `betting_card.get_card_odds`, `ai_assistant` (module level), `ai_assistant.ask`, `analytics` (module level), `data_health` (module level), +15 more; 8 test files | `_auth_disabled`, `_authenticate` |
| `authenticate_websocket` | Check the credential of a WebSocket handshake. | `app.game_state_ws` | `_auth_disabled`, `_authenticate` |
| `_resolve_proxy_host` | Return every address `name` resolves to, or an empty set. | `_trusted_proxy_addresses`; 1 test file | — |
| `_trusted_proxy_addresses` | Return the addresses of the proxies that `TRUSTED_PROXY_HOSTS` names. | `_client_address`; 1 test file | `_resolve_proxy_host` |
| `_reset_trusted_proxy_cache` | Forget the cached resolution (the tests call this). | 1 test file | — |
| `_client_address` | Return the address a request comes from. | `RateLimitMiddleware._client_key`; 1 test file | `_trusted_proxy_addresses` |
| `RateLimitMiddleware` (class) | In-memory sliding-window rate limiter (standard library only). | `main.create_app`; 2 test files | — |
| `RateLimitMiddleware.__init__` | *(no docstring)* | Python calls it | `_env_flag` |
| `RateLimitMiddleware._client_key` | Return the bucket name of a request. | `RateLimitMiddleware.dispatch` | `_client_address`, `_configured_api_keys`, `_key_matches`, `_presented_api_key` |
| `RateLimitMiddleware.dispatch` | *(no docstring)* | none found | `RateLimitMiddleware._client_key` |
| `LatencyMiddleware` (class) | ASGI timing middleware that keeps a rolling p95 of the API latency. | `main.create_app`; 1 test file | — |
| `LatencyMiddleware.__init__` | *(no docstring)* | Python calls it | — |
| `LatencyMiddleware.dispatch` | *(no docstring)* | none found | `metrics.record_request` |
| `resolve_cors_origins` | Resolve the CORS allowlist from the environment. | `main.create_app`; 2 test files | `_is_development` |

## `api/app/errors.py`

[Source](../../../api/app/errors.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `install_exception_handlers` | Register the catch-all unhandled-exception handler on `app`. | `main.create_app`; 1 test file | `docs_function_index.Resolver.method` |

## `api/app/serialization.py`

[Source](../../../api/app/serialization.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `to_jsonable` | Recursively convert `obj` to a structure of JSON-native Python types. | `sim_jobs._json`, `sql_safety.run_read_only_sql`, `game._build_replay_artifacts`, `game._store_history_run`; 6 test files | `_jsonable_key` |
| `_jsonable_key` | Coerce a mapping key to a JSON-object-key-safe value. | `to_jsonable` | — |

## `api/app/sim_jobs.py`

[Source](../../../api/app/sim_jobs.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `max_concurrent` | `SIM_JOB_MAX_CONCURRENT` (default 1, decision D5). | `SimJobRegistry.__init__` | `flags.read_int` |
| `spec_key` | The run's dedup key: the SHA-256 of the runner's cache key. | `SimJobRegistry.submit` | — |
| `row_dict` | A `sim.sim_runs` row as a plain dict, the JSON summary decoded. | `SimJobRegistry.get`, `SimJobRegistry.latest`, `SimJobRegistry.submit` | — |
| `_json` | *(no docstring)* | `SimJobRegistry._play` | `serialization.to_jsonable` |
| `_Job` (class) | *(no docstring)* | `SimJobRegistry._play`, `SimJobRegistry._run`, `SimJobRegistry.submit` | — |
| `SimJobRegistry` (class) | The app's run jobs (`app.state.sim_jobs`). | `main.lifespan`; 2 test files | — |
| `SimJobRegistry.__init__` | *(no docstring)* | Python calls it | `max_concurrent` |
| `SimJobRegistry._fetchrow` | *(no docstring)* | `SimJobRegistry._read`, `SimJobRegistry.submit` | — |
| `SimJobRegistry._execute` | *(no docstring)* | by name: `SimJobRegistry._play`, `SimJobRegistry._run`, `SimJobRegistry.cancel`, `SimJobRegistry.recover_orphans`, `run_batch.BatchRunner.run`, `run_batch.BatchRunner.run_job`, `run_batch.BatchRunner.run_prop_set` | — |
| `SimJobRegistry._read` | A read that answers None before Alembic 0029 (no job columns yet). | `SimJobRegistry.get`, `SimJobRegistry.latest`, `SimJobRegistry.prop_set_row` | `SimJobRegistry._fetchrow` |
| `SimJobRegistry.get` | *(no docstring)* | not traced (a built-in type has this name) | `SimJobRegistry._read`, `SimJobRegistry._with_position`, `row_dict` |
| `SimJobRegistry.latest` | *(no docstring)* | `game_runs.get_latest_simulation_run` | `SimJobRegistry._read`, `SimJobRegistry._with_position`, `row_dict` |
| `SimJobRegistry.prop_set_row` | The prop set of a run (`run_id`) or of the game's newest done run. | `game_runs._stored_prop_set` | `SimJobRegistry._read` |
| `SimJobRegistry.active_count` | The run jobs queued or running in this process; the bundle restart waits for 0. | `startup.start_bundle_watch` | — |
| `SimJobRegistry.position` | 1 = next to run; None when the run is not waiting. | `SimJobRegistry._with_position`, `load_posted_lineups._rows_from_schedule`, `fielder.FielderSimilarityEngine._apply_shrinkage`, `fielder.FielderSimilarityEngine._score_pair`, `fielder.FielderSimilarityEngine.build`, `fielder.FielderSimilarityEngine.query_pair`, `fielder.PositionPartition.__post_init__`, `fielder.build_partition`, +1 more | — |
| `SimJobRegistry._with_position` | *(no docstring)* | `SimJobRegistry.get`, `SimJobRegistry.latest`, `SimJobRegistry.submit` | `SimJobRegistry.position` |
| `SimJobRegistry.recover_orphans` | Mark the queued and running rows of a previous process `failed('restart')`. | `main.lifespan` | — |
| `SimJobRegistry.submit` | Queue a run, or return the active run with the same key. | by name: `game.start_simulation_run`, `game.start_what_if`, `build_pitcher_profiles.compute_pitcher_profiles`, `arsenal_cache.ArsenalCache.precompute`, `run_batch.BatchRunner._map_pool`, `run_batch.BatchRunner.prewarm`, `run_batch.BatchRunner.record_game`, `replay._run_parallel` | `SimJobRegistry._fetchrow`, `SimJobRegistry._with_position`, `_Job`, `row_dict`, `spec_key`, `run_batch.BatchRunner._cache_key` |
| `SimJobRegistry.cancel` | Ask a run to stop. | by name: `SimJobRegistry.close`, `startup.close_resources`, `game_runs.cancel_simulation_run`, `broadcast.RedisBridge.release`, `follow_games.LiveIngestionPipeline.stop`, `mlb_socket.MLBGameWebSocket.stop` | — |
| `SimJobRegistry.close` | *(no docstring)* | by name: `auth.authenticate_websocket`, `bundle_watch.duckdb_writer_free`, `startup.close_resources`, `startup.open_read_only_pool`, `game._replay_call`, `historical_loader._fetch_final_games`, `historical_loader.run`, `build_bundle._build`, +79 more | — |
| `SimJobRegistry._run` | *(no docstring)* | by name: `SimJobRegistry.submit`, `mlb_socket.MLBGameWebSocket.start` | `SimJobRegistry._play`, `_Job` |
| `SimJobRegistry._play` | *(no docstring)* | `SimJobRegistry._run` | `_Job`, `_json`, `run_batch.BatchRunner.record_game`, `run_batch.BatchRunner.run_job` |

## `api/app/bundle_watch.py`

[Source](../../../api/app/bundle_watch.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `restart_enabled` | *(no docstring)* | `startup.start_bundle_watch`; 1 test file | `flags.read_bool` |
| `pin_bundle_version` | Resolve the link, pin it for the workers and mark it in use. | `startup.build_sim_runner`; 2 test files | `find_version.bundle_link`, `find_version.mark_in_use`, `find_version.resolve_bundle_dir`, `publish_version.convert_legacy_bundle` |
| `duckdb_writer_free` | True when a read-only open of the statistics DuckDB succeeds (or it is absent). | `watch_for_new_bundle`; 1 test file | `build_game_inputs.open_sim_duckdb` |
| `restart_container` | Ask PID 1 to stop. | `watch_for_new_bundle` | — |
| `watch_for_new_bundle` | Wait for a new published version, then restart the app. | `startup.start_bundle_watch`; 1 test file | `duckdb_writer_free`, `restart_container`, `find_version.resolve_bundle_dir` |

## `api/routes/_common.py`

[Source](../../../api/routes/_common.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_get_pool` | The asyncpg pool, or 503 if the lifespan has not attached one. | `betting._summary_and_winprob`, `game.get_game_boxscore`, `game.get_player_prop_edge`, `game.simulate_game_endpoint`, `game.simulate_sample_game`, `game.simulate_with_override_endpoint`, `game.start_simulation_run`, `game.start_what_if`, +3 more | — |
| `_get_ro_pool` | Return the read-only pool, or raise 503 when the lifespan has none. | `analytics.batter_leaderboard`, `analytics.by_season`, `analytics.count_state`, `analytics.get_kpis`, `analytics.pa_outcomes`, `analytics.pitch_type_mix`, `analytics.pitcher_leaderboard`, `analytics.velo_distribution`, +6 more; 1 test file | — |
| `_get_sim_cache` | The optional sim cache attached to app.state, or None. | `game._build_runner`, `game_feed._league_game_payload`, `slate._slate_schedule_payload`, `slate.get_games_on_date` | — |
| `_row_get` | Read `key` from an asyncpg Record or a plain dict. | `_opt_str`, `data_health.get_data_freshness`, `players.get_player`, `players.search_players`, `schema_introspect.get_schema`, `game._query_player_names`, `slate._game_card`, `slate._schedule_card`, +3 more | — |
| `_opt_str` | `str(row[key])`, or `None` when the column is absent or NULL. | `slate._game_card`, `slate._schedule_card`, `slate.get_game_status_card` | `_row_get` |
| `_iso` | A date or datetime as ISO-8601 text; any other value as `str`; None stays None. | `data_health.get_data_freshness`, `game_runs._run_model`, `slate._schedule_card`, `slate.get_game_status_card` | — |

## `api/routes/game.py`

[Source](../../../api/routes/game.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `resolve_factory_ref` | The machine factory's dotted ref for this request. | `get_game_boxscore`, `get_player_prop_edge`, `simulate_game_endpoint`, `simulate_sample_game`, `simulate_with_override_endpoint`, `start_simulation_run`, `start_what_if`, `betting._summary_and_winprob`; 1 test file | `simulate_matchup.machine_factory_ref` |
| `_get_sim_duckdb` | The analytics DuckDB connection on `app.state.sim_duckdb`, or None. | `_resolved_sim_kwargs`, `simulate_game_endpoint` | — |
| `_get_replay_store` | The replay file's DuckDB connection on app.state, or None. | `_load_game_card_or_error`, `_persist_replay_artifacts`, `get_game_plays`, `get_game_state_at_pitch`, `simulate_sample_game` | — |
| `_replay_call` | Run `fn(cursor, **kwargs)` on a cursor of its own, then close it. | `_load_game_card_or_error`, `_persist_replay_artifacts`, `get_game_plays`, `get_game_state_at_pitch`; 1 test file | — |
| `_build_runner` | The BatchRunner for this request: the app's shared runner when attached. | `_persist_replay_artifacts`, `get_game_boxscore`, `get_player_prop_edge`, `simulate_game_endpoint`, `simulate_with_override_endpoint`, `start_simulation_run`, `start_what_if`, `betting._summary_and_winprob`; 1 test file | `_common._get_sim_cache`, `run_batch.BatchRunner` |
| `_resolved_sim_kwargs` | Resolve the venue's park factor and both managers' profiles onto `state`, then build the sim kwargs. | `get_game_boxscore`, `get_player_prop_edge`, `simulate_sample_game`, `simulate_with_override_endpoint`, `start_simulation_run`, `start_what_if`, `betting._summary_and_winprob`; 1 test file | `_get_sim_duckdb`, `simulate_matchup.build_matchup_inputs` |
| `_lineup_http_error` | The answer to a lineup the resolver refused. | `_resolve_state_or_error`, `simulate_game_endpoint` | `resolve_lineup.LineupIncompleteError`, `resolve_lineup.LineupNotIngestedError`, `resolve_lineup.LineupResolutionError` |
| `_resolve_state_or_error` | Resolve a game's GameState from its lineup; map a failure to an HTTP error. | `get_game_boxscore`, `get_player_prop_edge`, `simulate_sample_game`, `simulate_with_override_endpoint`, `start_simulation_run`, `start_what_if`, `betting._summary_and_winprob`, `replay._score_one_game`, +1 more; 1 test file | `_lineup_http_error`, `resolve_lineup.LineupResolutionError`, `simulate_matchup.resolve_matchup_state` |
| `_player_ref_from_jsonable` | Rebuild an Optional[PlayerRef] from its jsonable dict (None == empty). | `_state_at_pitch_model_from_snapshot` | `field_snapshots.PlayerRef` |
| `_state_at_pitch_model_from_snapshot` | Rebuild a :class:`StateAtPitchModel` from a stored StateAtPitch. | `get_game_state_at_pitch` | `_player_ref_from_jsonable`, `snapshots.StateAtPitchModel`, `snapshots.StateAtPitchModel.from_dataclass`, `field_snapshots.FieldSnapshot`, `field_snapshots.StateAtPitch` |
| `ReplayArtifacts` (class) | One recorded game, built for the replay store. | `_build_replay_artifacts`, `_store_replay_run` | `field_snapshots.PlayByPlay` |
| `_build_replay_artifacts` | Build the replay artifacts of one recorded game (pure and sync). | `_persist_replay_artifacts`; 2 test files | `ReplayArtifacts`, `serialization.to_jsonable`, `field_snapshots.PlayByPlay.from_play_results`, `field_snapshots.StateAtPitch.from_game_state`, `field_snapshots.thrown_pitches`, `linescore.linescore_from_plays`, `pitcher_decisions.decisions_from_plays`, `record_plays.RecordedGame`, +1 more |
| `_persist_replay_artifacts` | Record one game and store it in the replay file; return its run id. | `get_game_boxscore`, `simulate_game_endpoint`, `simulate_sample_game`, `start_simulation_run` | `_build_replay_artifacts`, `_build_runner`, `_get_replay_store`, `_replay_call`, `_resolve_lineup_best_effort`, `_store_history_run`, `_store_replay_run`, `run_batch.BatchRunner.record_game`, +1 more |
| `_store_history_run` | Keep a /simulate batch's summary in the Postgres sim-run history. | `_persist_replay_artifacts` | `serialization.to_jsonable`, `sim_store.store_sim_run` |
| `_store_replay_run` | Write one recorded game to the replay file on `cur`; return its run id (sync). | `_persist_replay_artifacts`; 1 test file | `ReplayArtifacts`, `sim_store.next_replay_run_id`, `sim_store.prune_replay_runs`, `sim_store.store_game_card`, `sim_store.store_play_stream`, `sim_store.store_state_snapshots` |
| `_resolve_lineup_best_effort` | Resolve a game's :class:`ResolvedLineup`, or None on any failure. | `_persist_replay_artifacts` | `resolve_lineup.resolve_lineup` |
| `simulate_game_endpoint` | *(no docstring)* | registered by `@router.get` | `_build_runner`, `_get_sim_duckdb`, `_lineup_http_error`, `_persist_replay_artifacts`, `resolve_factory_ref`, `auth.require_auth`, `_common._get_pool`, `game_models.SimulateResponse`, +4 more |
| `_lineup_source` | The source of the game's lineup (:data:`_SQL_LINEUP_SOURCE`), or None. | `start_simulation_run` | — |
| `start_simulation_run` | *(no docstring)* | registered by `@router.post` | `_build_runner`, `_lineup_source`, `_persist_replay_artifacts`, `_resolve_state_or_error`, `_resolved_sim_kwargs`, `resolve_factory_ref`, `auth.require_auth`, `_common._get_pool`, +5 more |
| `start_what_if` | *(no docstring)* | registered by `@router.post` | `_build_runner`, `_resolve_state_or_error`, `_resolved_sim_kwargs`, `resolve_factory_ref`, `auth.require_auth`, `_common._get_pool`, `game_feed._feed_lineup_rows`, `game_feed._league_game_payload`, +8 more |
| `simulate_sample_game` | *(no docstring)* | registered by `@router.post` | `_get_replay_store`, `_persist_replay_artifacts`, `_resolve_state_or_error`, `_resolved_sim_kwargs`, `resolve_factory_ref`, `auth.require_auth`, `_common._get_pool`, `game_models.SampleGameResponse` |
| `simulate_with_override_endpoint` | *(no docstring)* | registered by `@router.post` | `_build_runner`, `_resolve_state_or_error`, `_resolved_sim_kwargs`, `resolve_factory_ref`, `auth.require_auth`, `_common._get_pool`, `game_models.RosterOverride`, `game_models.WithOverrideResponse`, +6 more |
| `_read_newest_plays` | A complete run's id, seed and play stream (sync). | `get_game_plays` | `sim_store.load_game_card`, `sim_store.load_play_stream` |
| `_read_newest_state` | One pitch's stored state in the newest complete run (sync). | `get_game_state_at_pitch` | `sim_store.latest_replay_run_id`, `sim_store.load_state_at` |
| `_play_player_ids` | Every batter and pitcher id in a stored play stream, sorted. | `get_game_plays` | — |
| `_replay_player_names` | Names for the ids in a replay: `raw.players` and the placeholder arms. | `get_game_plays` | `_player_names`, `make_workers.placeholder_reliever_number` |
| `get_game_plays` | *(no docstring)* | registered by `@router.get` | `_get_replay_store`, `_play_player_ids`, `_read_newest_plays`, `_replay_call`, `_replay_player_names`, `snapshots.PlayByPlayModel`, `snapshots.PlayByPlayModel.from_dataclass`, `field_snapshots.PlayByPlay`, +1 more |
| `get_game_state_at_pitch` | *(no docstring)* | registered by `@router.get` | `_get_replay_store`, `_read_newest_state`, `_replay_call`, `_state_at_pitch_model_from_snapshot`, `snapshots.StateAtPitchModel` |
| `_load_game_card_or_error` | Load the newest stored game card; 503 with no store, 404 with no card. | `get_game_card`, `get_game_decisions`, `get_game_linescore` | `_get_replay_store`, `_replay_call`, `sim_store.load_game_card` |
| `get_game_linescore` | *(no docstring)* | registered by `@router.get` | `_load_game_card_or_error`, `game_card.LinescoreModel`, `game_card.LinescoreModel.from_jsonable` |
| `get_game_decisions` | *(no docstring)* | registered by `@router.get` | `_load_game_card_or_error`, `game_card.PitcherDecisionsModel`, `game_card.PitcherDecisionsModel.from_jsonable` |
| `get_game_card` | *(no docstring)* | registered by `@router.get` | `_load_game_card_or_error`, `game_models.GameCardResponse`, `game_card.LinescoreModel.from_jsonable`, `game_card.PitcherDecisionsModel.from_jsonable` |
| `_PlayerTag` (class) | Where one player sits in the simulated game. | `_player_tags` | — |
| `_placeholder_pens` | The factory's placeholder pen for this game, keyed 0 = away and 1 = home. | `_placeholder_names`, `_player_tags` | `make_workers._default_bullpen_for_spec`, `run_batch.GameSpec` |
| `_placeholder_names` | A label for each placeholder arm: 'Generic reliever 1' to '6' per side. | `get_game_boxscore`; 1 test file | `_placeholder_pens` |
| `_player_tags` | Tag every player the sim can use with a side, a slot and a role. | `get_game_boxscore`; 2 test files | `_PlayerTag`, `_placeholder_pens` |
| `_query_player_names` | Read each player's full name from `raw.players`. | `_player_names` | `_common._row_get` |
| `_player_names` | The players' names, or an empty map when the lookup fails. | `_replay_player_names`, `get_game_boxscore`, `get_player_prop_edge` | `_query_player_names` |
| `get_game_boxscore` | *(no docstring)* | registered by `@router.get` | `_build_runner`, `_persist_replay_artifacts`, `_placeholder_names`, `_player_names`, `_player_tags`, `_resolve_state_or_error`, `_resolved_sim_kwargs`, `resolve_factory_ref`, +6 more |
| `get_player_prop_edge` | *(no docstring)* | registered by `@router.get` | `_build_runner`, `_player_names`, `_resolve_state_or_error`, `_resolved_sim_kwargs`, `resolve_factory_ref`, `_common._get_pool`, `game_runs._stored_prop_set`, `markets.EdgeReportModel`, +11 more |

## `api/routes/slate.py`

[Source](../../../api/routes/slate.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `GameStatus` (class) | The four states of a game on the status card. | `slate` (module level), `get_game_status_card` | — |
| `_team_records_cte` | The `team_records` CTE: each team's season record before a cutoff date. | `slate` (module level) | — |
| `_parse_date` | Parse a `YYYY-MM-DD` path parameter; 422 on a malformed value. | `_schedule_game_for`, `get_games_on_date` | — |
| `_game_card` | Map one row of the stored listing (a Record or a dict) to a GameCard. | `_slate_from_db` | `_common._opt_str`, `_common._row_get`, `game_models.GameCard`, `convert_values.int_or_none` |
| `_slate_today` | Today's date in the league's time zone (:data:`SLATE_TZ`). | `_slate_schedule_payload` | — |
| `_slate_ttl` | The schedule cache's TTL for a date: past 24 h, today 20 s, future 10 min. | `_slate_schedule_payload`; 1 test file | — |
| `_stored_summary` | A stored run row's summary as the lite model; None for no run or a bad summary. | `_schedule_card` | `_common._row_get`, `game_models._sim_summary_lite_from_stored`, `summary.GameSimSummaryLite` |
| `_schedule_card` | One schedule game and our stored data as a GameCard. | `get_games_on_date` | `_stored_summary`, `_common._iso`, `_common._opt_str`, `_common._row_get`, `game_models.GameCard`, `schedule.card_state`, `linescore.Linescore.n_innings`, `running_game_replay.Pass.score` |
| `_slate_schedule_payload` | The schedule response for `day`, with its source and any feed error. | `_schedule_game_for`, `get_games_on_date` | `_slate_today`, `_slate_ttl`, `_common._get_sim_cache`, `client.LeagueFeed.schedule_payload` |
| `_slate_merge_rows` | The stored enrichment and the newest run per game: two queries. | `get_games_on_date` | `_common._row_get` |
| `_slate_from_db` | The stored listing, each row mapped through the one status mapper. | `get_games_on_date` | `_game_card`, `game_models.GameCard`, `schedule.card_state_from_raw` |
| `get_games_on_date` | *(no docstring)* | registered by `@router.get` | `_parse_date`, `_schedule_card`, `_slate_from_db`, `_slate_merge_rows`, `_slate_schedule_payload`, `_common._get_pool`, `_common._get_sim_cache`, `game_models.GamesOnDateResponse`, +1 more |
| `_schedule_game_for` | The schedule entry of one game (the slate's cached read), or None. | `get_game_status_card` | `_parse_date`, `_slate_schedule_payload`, `schedule.parse_schedule` |
| `get_game_status_card` | *(no docstring)* | registered by `@router.get` | `GameStatus`, `_schedule_game_for`, `_common._get_pool`, `_common._iso`, `_common._opt_str`, `_common._row_get`, `game_models.GameCardAggregateResponse`, `game_models._sim_summary_lite_from_stored`, +5 more |

## `api/routes/game_feed.py`

[Source](../../../api/routes/game_feed.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_league_game_payload` | The league's raw feed of one game, cached; `(payload, source, error)`. | `_start_state`, `get_game_feed`, `get_real_plays`, `betting._actual_result`, `game.start_what_if`, `game_runs.get_what_if` | `_common._get_sim_cache`, `client.LeagueFeed.game_feed_payload`, `game_feed.feed_state` |
| `_feed_unavailable` | The 503 a feed route answers when no copy of the league feed is at hand. | `get_game_feed`, `get_real_plays` | — |
| `get_game_feed` | *(no docstring)* | registered by `@router.get` | `_feed_unavailable`, `_league_game_payload`, `game_models.GameFeedCardModel`, `game_feed.parse_game_feed` |
| `get_real_plays` | *(no docstring)* | registered by `@router.get` | `_feed_unavailable`, `_league_game_payload`, `game_models.RealPlay`, `game_models.RealPlaysModel`, `game_feed.feed_state`, `game_feed.parse_plays` |
| `_option` | One player of a start state as a PlayerOption (name, hands, position). | `_pa_state_model` | `game_models.PlayerOption` |
| `_pa_state_model` | A start state (`ingest.mlb.game_feed.state_at_pa`) as the /feed/state model. | `get_pa_state` | `_option`, `game_models.FeedLive`, `game_models.FeedPerson`, `game_models.FeedPitcher`, `game_models.FeedRunners`, `game_models.LineupSpot`, `game_models.PaStateModel`, `game_models.SideState` |
| `_feed_lineup_rows` | Both starting lineups from a league feed, as `raw.game_lineups` rows. | `game.start_what_if`; 1 test file | `parse_game_details.build_starting_lineup_rows` |
| `_start_state` | The start state at a plate appearance, or an HTTP error. | `get_pa_state`, `game.start_what_if` | `_league_game_payload`, `game_feed.PlateAppearanceNotFound`, `game_feed.state_at_pa` |
| `get_pa_state` | *(no docstring)* | registered by `@router.get` | `_pa_state_model`, `_start_state`, `game_models.PaStateModel` |
| `get_live_game_state` | *(no docstring)* | registered by `@router.get` | `_common._get_pool`, `live.LiveGameStateResponse`, `sim_store.load_live_game_state`, `convert_values.int_or_none` |

## `api/routes/game_runs.py`

[Source](../../../api/routes/game_runs.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_get_sim_jobs` | The run registry (`app.state.sim_jobs`), or 503 when the lifespan has none. | `_stored_prop_set`, `cancel_simulation_run`, `get_latest_simulation_run`, `get_simulation_run`, `get_what_if`, `game.start_simulation_run`, `game.start_what_if` | — |
| `_run_model` | One `sim.sim_runs` row as the API model; `existing` marks a reused run. | `cancel_simulation_run`, `get_latest_simulation_run`, `get_simulation_run`, `get_what_if`, `game.start_simulation_run` | `_common._iso`, `game_models.SimRunModel`, `game_models._sim_summary_lite_from_stored` |
| `get_latest_simulation_run` | *(no docstring)* | registered by `@router.get` | `_get_sim_jobs`, `_run_model`, `sim_jobs.SimJobRegistry.latest`, `game_models.SimRunModel` |
| `get_simulation_run` | *(no docstring)* | registered by `@router.get` | `_get_sim_jobs`, `_run_model`, `game_models.SimRunModel` |
| `cancel_simulation_run` | *(no docstring)* | registered by `@router.delete` | `_get_sim_jobs`, `_run_model`, `auth.require_auth`, `game_models.SimRunModel` |
| `_stored_prop_set` | A run's prop set (`run_id`, else the newest done run); 404 with a hint when none. | `game.get_game_boxscore`, `game.get_player_prop_edge` | `_get_sim_jobs`, `sim_jobs.SimJobRegistry.prop_set_row`, `prop_distributions.PropDistributionSet`, `prop_distributions.PropDistributionSet.from_json` |
| `get_what_if` | *(no docstring)* | registered by `@router.get` | `_get_sim_jobs`, `_run_model`, `game_feed._league_game_payload`, `game_models.WhatIfResult`, `game_feed.PlateAppearanceNotFound`, `game_feed.parse_game_feed`, `game_feed.state_at_pa` |

## `api/routes/game_models.py`

[Source](../../../api/routes/game_models.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `GameCard` (class) | One row of `GET /api/games/{date}` -- a scheduled game's identity. | `GamesOnDateResponse`, `slate._game_card`, `slate._schedule_card`, `slate._slate_from_db` | `summary.GameSimSummaryLite` |
| `GamesOnDateResponse` (class) | The `GET /api/games/{date}` envelope: the date echo + its game cards. | `slate.get_games_on_date`; 1 test file | `GameCard` |
| `GameCardAggregateResponse` (class) | Response for `GET /api/games/{game_pk}/card` (SIM-384). | `slate.get_game_status_card` | `summary.GameSimSummaryLite` |
| `FeedPerson` (class) | *(no docstring)* | `FeedLineups`, `FeedLive`, `FeedPitcher`, `FeedRunners`, `game_feed._pa_state_model` | — |
| `FeedPitcher` (class) | *(no docstring)* | `FeedLive`, `game_feed._pa_state_model` | `FeedPerson` |
| `FeedInning` (class) | *(no docstring)* | `FeedLinescore` | — |
| `FeedTotals` (class) | *(no docstring)* | `FeedLinescore` | — |
| `FeedLinescore` (class) | *(no docstring)* | `GameFeedCardModel` | `FeedInning`, `FeedTotals` |
| `FeedLineupSlot` (class) | *(no docstring)* | `FeedLineups` | — |
| `FeedLineups` (class) | *(no docstring)* | `GameFeedCardModel` | `FeedLineupSlot`, `FeedPerson` |
| `FeedBatterLine` (class) | *(no docstring)* | `FeedBoxSide` | — |
| `FeedPitcherLine` (class) | *(no docstring)* | `FeedBoxSide` | — |
| `FeedBoxSide` (class) | *(no docstring)* | `FeedBox` | `FeedBatterLine`, `FeedPitcherLine` |
| `FeedBox` (class) | *(no docstring)* | `GameFeedCardModel` | `FeedBoxSide` |
| `FeedRunners` (class) | *(no docstring)* | `FeedLive`, `game_feed._pa_state_model` | `FeedPerson` |
| `FeedLive` (class) | *(no docstring)* | `GameFeedCardModel`, `PaStateModel`, `game_feed._pa_state_model` | `FeedPerson`, `FeedPitcher`, `FeedRunners` |
| `GameFeedCardModel` (class) | `GET /api/games/{game_pk}/feed`: the real game behind a slate card. | `game_feed.get_game_feed`; 1 test file | `FeedBox`, `FeedLinescore`, `FeedLineups`, `FeedLive` |
| `RealPlayRunners` (class) | *(no docstring)* | `RealPlay` | — |
| `RealPitch` (class) | *(no docstring)* | `RealPlay` | — |
| `RealPlay` (class) | *(no docstring)* | `RealPlaysModel`, `game_feed.get_real_plays` | `RealPitch`, `RealPlayRunners` |
| `RealPlaysModel` (class) | `GET /api/games/{game_pk}/feed/plays`: the real game's plate appearances. | `game_feed.get_real_plays` | `RealPlay` |
| `PlayerOption` (class) | *(no docstring)* | `SideState`, `game_feed._option` | — |
| `LineupSpot` (class) | *(no docstring)* | `SideState`, `game_feed._pa_state_model` | — |
| `SideState` (class) | *(no docstring)* | `PaStateModel`, `game_feed._pa_state_model` | `LineupSpot`, `PlayerOption` |
| `PaStateModel` (class) | `GET /api/games/{game_pk}/feed/state`: the game at the start of a plate appearance (`at_bat` omitted = first pitch), for the what-if panel. | `game_feed._pa_state_model`, `game_feed.get_pa_state` | `FeedLive`, `SideState` |
| `SimulateResponse` (class) | The `GET /api/games/{game_pk}/simulate` envelope. | `game.simulate_game_endpoint` | `summary.GameSimSummaryModel` |
| `SampleGameResponse` (class) | The `POST /api/games/{game_pk}/sample-game` envelope (SIM-561). | `game.simulate_sample_game` | — |
| `SubstitutionSlot` (class) | A single targeted player substitution (SIM-388). | `RosterOverride`; 1 test file | — |
| `RosterOverride` (class) | The `POST .../simulate/with_override` request body (SIM-358 + SIM-388). | `game.simulate_with_override_endpoint`; 1 test file | `SubstitutionSlot` |
| `WithOverrideResponse` (class) | The `POST .../simulate/with_override` envelope (SIM-358). | `game.simulate_with_override_endpoint` | `snapshots.OverrideDeltaModel`, `summary.GameSimSummaryModel` |
| `GameCardResponse` (class) | The combined `GET /api/games/{game_pk}/card` envelope (SIM-362/364). | `game.get_game_card` | `game_card.LinescoreModel`, `game_card.PitcherDecisionsModel` |
| `SimRunRequest` (class) | `POST /api/games/{game_pk}/simulate` body. | `game.start_simulation_run` | — |
| `SimRunModel` (class) | One run job (a `sim.sim_runs` row). | `WhatIfResult`, `game.start_simulation_run`, `game_runs._run_model`, `game_runs.cancel_simulation_run`, `game_runs.get_latest_simulation_run`, `game_runs.get_simulation_run` | `summary.GameSimSummaryLite` |
| `WhatIfChanges` (class) | *(no docstring)* | `WhatIfRequest` | — |
| `WhatIfRequest` (class) | *(no docstring)* | `game.start_what_if` | `WhatIfChanges` |
| `WhatIfStarted` (class) | *(no docstring)* | `game.start_what_if` | — |
| `WhatIfResult` (class) | *(no docstring)* | `game_runs.get_what_if` | `SimRunModel` |
| `_with_half_width` | A stored interval dict with `half_width` filled from its bounds. | `_sim_summary_lite_from_stored`; 1 test file | — |
| `_sim_summary_lite_from_stored` | Build a `GameSimSummaryLite` from a stored (JSONB) summary dict. | `game_runs._run_model`, `slate._stored_summary`, `slate.get_game_status_card`; 1 test file | `_with_half_width`, `summary.GameSimSummaryLite` |

## `api/routes/betting.py`

[Source](../../../api/routes/betting.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_summary_and_winprob` | Resolve the lineup, run (or reuse) a sim, and return (summary, win_prob). | `get_game_edges`, `get_game_signals` | `_common._get_pool`, `game._build_runner`, `game._resolve_state_or_error`, `game._resolved_sim_kwargs`, `game.resolve_factory_ref`, `win_probability.WinProbability`, `win_probability.win_probability`, `run_batch.GameSpec`, +1 more |
| `RunLinePricingModel` (class) | SIM-549: how the run line was priced. | `EdgesResponse`, `SignalsResponse`, `_pricing_models`, `get_game_edges`, `get_game_signals` | — |
| `EdgesResponse` (class) | The `GET /api/betting/games/{game_pk}/edges` envelope. | `get_game_edges` | `RunLinePricingModel`, `markets.EdgeReportModel` |
| `SignalsResponse` (class) | The `GET /api/betting/games/{game_pk}/signals` envelope. | `get_game_signals` | `RunLinePricingModel`, `markets.BetSignalModel` |
| `_named_prices` | The named injected query params of the three full-game markets, by name. | `get_game_edges`, `get_game_signals` | — |
| `_pricing_models` | SIM-546: every priced run line's pricing as the API model, by report label. | `get_game_edges`, `get_game_signals` | `RunLinePricingModel`, `betting_pricing._EdgeBuild` |
| `_actual_result` | The real final as a one-game `SegmentRuns` and its score, or None. | `get_game_edges` | `game_feed._league_game_payload`, `game_feed.parse_game_feed`, `game_market_prices.SegmentRuns.from_official_grid` |
| `_grade` | (pure) "won" / "lost" / "push" for one side of one market on the real final. | `get_game_edges`; 1 test file | `game_market_prices.SegmentRuns.segment_margin`, `game_market_prices.market_outcome` |
| `get_game_edges` | *(no docstring)* | registered by `@router.get` | `EdgesResponse`, `RunLinePricingModel`, `_actual_result`, `_grade`, `_named_prices`, `_pricing_models`, `_summary_and_winprob`, `auth.require_auth`, +9 more |
| `get_game_signals` | *(no docstring)* | registered by `@router.get` | `RunLinePricingModel`, `SignalsResponse`, `_named_prices`, `_pricing_models`, `_summary_and_winprob`, `auth.require_auth`, `betting_pricing._books_by_market`, `betting_pricing._market_names`, +8 more |

## `api/routes/betting_pricing.py`

[Source](../../../api/routes/betting_pricing.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_report_label` | The label a market's reports carry (`runline` -&gt; `run_line`). | `_market_names`, `betting` (module level); 1 test file | — |
| `_injected` | True when the caller injected every named param of a full-game market. | `_build_edge_reports` | — |
| `_safe_report` | Build one EdgeReport and append it; skip a degenerate sim probability. | `_build_edge_reports`, `_price_run_line`, `_price_segment_market` | `pricing.EdgeReport` |
| `_at_offered_price` | The report read at the offered price. | `_build_edge_reports`, `_price_run_line`, `_price_segment_market`; 1 test file | `pricing.EdgeReport`, `pricing.expected_value` |
| `_any_given` | True when the caller injected any of a market's query params. | `_priced_edge_reports` | — |
| `_EdgeBuild` (class) | What :func:`_build_edge_reports` returns. | `_build_edge_reports`, `_priced_edge_reports`, `_priced_markets`, `betting._pricing_models` | `pricing.EdgeReport` |
| `_price_run_line` | Price both sides of one run line and return how it was priced. | `_build_edge_reports`, `_price_segment_market` | `_at_offered_price`, `_safe_report`, `pricing.EdgeReport`, `pricing.MarketSide`, `pricing.OddsQuote`, `pricing.devig_one_sided`, `pricing.edge_report`, `pricing.run_line_bet_cover_prob`, +2 more |
| `_unstored_reference_margin` | The two-way margin of a run line NOT priced from the stored rows. | `_build_edge_reports` | `betting_stored_odds._reference_order`, `pricing.reference_margin_from_prices` |
| `_segment_quote` | The prices of one segment or team market and where they came from. | `_build_edge_reports` | `betting_stored_odds._StoredMarket`, `betting_stored_odds._stored_market` |
| `_price_segment_market` | Price every side of one segment or team market. | `_build_edge_reports` | `_at_offered_price`, `_price_run_line`, `_safe_report`, `betting_stored_odds._StoredMarket`, `pricing.EdgeReport`, `pricing.MarketSide`, `pricing.OddsQuote`, `pricing.devig`, +8 more |
| `_build_edge_reports` | Build the EdgeReports for the requested markets off the sim + odds. | `_priced_edge_reports` | `_EdgeBuild`, `_at_offered_price`, `_injected`, `_price_run_line`, `_price_segment_market`, `_safe_report`, `_segment_quote`, `_unstored_reference_margin`, +10 more |
| `_parse_prices` | The `prices` document, validated, as market -&gt; row-shaped prices (pure). | `betting.get_game_edges`, `betting.get_game_signals` | `_finite_number`, `_prices_error` |
| `_finite_number` | `value` as a finite float, or None (pure). | `_parse_prices` | — |
| `_prices_error` | The 422 a bad `prices` document raises. | `_parse_prices` | — |
| `_split_prices` | Fold the `prices` document into the request's prices (pure). | `_priced_edge_reports` | — |
| `_priced_edge_reports` | Read the stored lines when a requested market needs them, then build the reports. | `betting.get_game_edges`, `betting.get_game_signals` | `_EdgeBuild`, `_any_given`, `_build_edge_reports`, `_split_prices`, `betting_stored_odds._read_stored_rows`, `betting_stored_odds._stored_read_markets`, `win_probability.WinProbability` |
| `_priced_markets` | The requested markets that were priced, in the vocabulary's order (pure). | `betting.get_game_edges`, `betting.get_game_signals` | `_EdgeBuild` |
| `_market_names` | Report label -&gt; the market's plain name, such as "First five total" (pure). | `betting.get_game_edges`, `betting.get_game_signals` | `_report_label` |
| `_side_value` | A MarketSide's string value ("home"); a plain string passes through. | `betting.get_game_edges`, `betting.get_game_signals` | — |
| `_books_by_market` | Each market's graded book as a display name, such as "DraftKings". | `betting.get_game_edges`, `betting.get_game_signals` | `markets.book_display_name` |
| `_parse_markets` | Parse the `markets` query param (comma-separated) into a validated tuple. | `betting.get_game_edges`, `betting.get_game_signals` | — |

## `api/routes/betting_stored_odds.py`

[Source](../../../api/routes/betting_stored_odds.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_StoredMarket` (class) | One market's stored prices, ready for the edge math. | `_stored_market`, `betting_pricing._price_segment_market`, `betting_pricing._segment_quote` | `pricing.MarketSide` |
| `_graded_order` | The sort key of a book: its place on `GRADED_BOOK_PREFERENCE`, then its name. | `_stored_rows_by_market` | — |
| `_usable_line_types` | The stored line types a game in `status` may be priced from (pure). | `_fetch_stored_rows`; 1 test file | — |
| `_latest_pregame_rows` | Each book's latest usable row of each market (pure). | `_stored_rows_by_market`; 2 test files | `_drop_withdrawn`, `_pregame_order` |
| `_pregame_order` | The sort key of one book's rows: a closing row first, then the newest sighting (`last_seen_at` when stored, else `fetched_at`). | `_latest_pregame_rows` | `_fetched_order` |
| `_drop_withdrawn` | Drop each current row not seen within :data:`CURRENT_ROW_MAX_AGE_S` of the game's newest sighting (pure). | `_latest_pregame_rows` | — |
| `_fetched_order` | The sort key of a row's `fetched_at`: a missing stamp sorts first. | `_pregame_order` | — |
| `_stored_rows_by_market` | The stored rows the edge math may use, by market (pure). | `_read_stored_rows`; 2 test files | `_graded_order`, `_latest_pregame_rows`, `validate_odds.check_row` |
| `_stored_market` | The graded row and each side's best offered price (pure). | `betting_pricing._build_edge_reports`, `betting_pricing._segment_quote`; 1 test file | `_StoredMarket`, `pricing.MarketSide`, `pricing.american_to_decimal` |
| `_reference_order` | The two-way markets that a run line listed as two separate bets reads its margin from, in order, as (market, price column, price column) (pure). | `_stored_reference_margin`, `betting_pricing._unstored_reference_margin` | — |
| `_stored_reference_margin` | One book's two-way margin on the game (pure): its total, then its moneyline, then the flat 1.05 (`reference_margin_from_prices`). | `betting_pricing._build_edge_reports`; 1 test file | `_reference_order`, `pricing.reference_margin_from_prices` |
| `_stored_read_markets` | The market types the stored read asks for, in the vocabulary's order (pure). | `betting_pricing._priced_edge_reports`; 1 test file | — |
| `_read_stored_rows` | The game's usable stored rows by market (:func:`_stored_rows_by_market`). | `betting_card.get_card_odds`, `betting_pricing._priced_edge_reports` | `_fetch_stored_rows`, `_stored_rows_by_market` |
| `_fetch_stored_rows` | (The usable line types, the stored rows) of one game, from `conn`. | `_read_stored_rows`; 1 test file | `_status_of`, `_usable_line_types` |
| `_status_of` | The `status` of the first row, or None for no row or no status (pure). | `_fetch_stored_rows`; 1 test file | — |

## `api/routes/betting_card.py`

[Source](../../../api/routes/betting_card.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `CardMoneyline` (class) | *(no docstring)* | `CardOddsResponse`, `_card_odds_from_rows` | — |
| `CardRunLineSide` (class) | *(no docstring)* | `CardRunLine`, `_card_odds_from_rows` | — |
| `CardRunLine` (class) | *(no docstring)* | `CardOddsResponse`, `_card_odds_from_rows` | `CardRunLineSide` |
| `CardTotal` (class) | *(no docstring)* | `CardOddsResponse`, `_card_odds_from_rows`; 1 test file | — |
| `CardSettlement` (class) | How each pregame line settled on the final score. | `CardOddsResponse`, `_card_settlement` | — |
| `CardOddsResponse` (class) | The book's pregame lines for one slate card (SIM-519 Part I). | `_card_odds_from_rows`, `_card_settlement`, `get_card_odds`; 1 test file | `CardMoneyline`, `CardRunLine`, `CardSettlement`, `CardTotal` |
| `_card_settlement` | (pure) The winner side of each priced market on the final score. | `get_card_odds`; 1 test file | `CardOddsResponse`, `CardSettlement`, `box_score.BoxScore.line` |
| `_card_odds_from_rows` | (pure) The graded row of each card market → the card's lines. | `get_card_odds` | `CardMoneyline`, `CardOddsResponse`, `CardRunLine`, `CardRunLineSide`, `CardTotal`, `markets.book_display_name` |
| `get_card_odds` | *(no docstring)* | registered by `@router.get` | `CardOddsResponse`, `_card_odds_from_rows`, `_card_settlement`, `auth.require_auth`, `betting_stored_odds._read_stored_rows` |

## `api/routes/auth.py`

[Source](../../../api/routes/auth.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `LoginRequest` (class) | *(no docstring)* | `login` | — |
| `AuthStatusResponse` (class) | Response for GET /auth/me — always 200, never 401. | `me` | — |
| `login` | Validate the shared password and set the session cookie. | registered by `@router.post` | `LoginRequest`, `auth._get_auth_password`, `auth._get_secret_key`, `auth._mint_session_token`, `auth._session_ttl_seconds`, `auth.cookie_kwargs` |
| `me` | Return the caller's auth status without enforcing authentication. | registered by `@router.get` | `AuthStatusResponse`, `auth._auth_disabled`, `auth._authenticate`, `auth._session_ttl_seconds` |
| `logout` | Clear the session cookie by setting max_age=0. | registered by `@router.post` | `auth.cookie_kwargs` |

## `api/routes/metrics.py`

[Source](../../../api/routes/metrics.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `record_sim_latency` | Record the wall-clock latency of the most recent simulation run. | `game.simulate_game_endpoint`; 1 test file | — |
| `record_request` | Increment the served-request counter on `app.state`. | `auth.LatencyMiddleware.dispatch`; 1 test file | — |
| `_pipeline_freshness_seconds` | Seconds since the live service's heartbeat, else since the last re-sim signal. | `_collect` | — |
| `_refresh_newest_final` | Read the newest final game's date into `app.state` (best effort). | `_schedule_finals_refresh` | — |
| `_refresh_live_heartbeat` | Read the live service's heartbeat stamp into `app.state` (best effort). | `_schedule_finals_refresh` | — |
| `_schedule_finals_refresh` | Start each background refresh whose reading is stale. | `metrics`; 1 test file | `_offsite_read_in_flight`, `_refresh_live_heartbeat`, `_refresh_newest_final`, `_refresh_offsite_ages` |
| `_finals_age_hours` | Hours from the start (UTC) of the newest final game's date to now; -1 if unknown. | `_collect`; 1 test file | — |
| `_no_backup_ages` | Return -1 (no complete set) for every backup store. | `_offsite_ages`, `_read_ages` | — |
| `_read_ages` | Read the age in hours of the newest complete set of each backup store. | `_read_backup_ages`, `_read_offsite_ages` | `_no_backup_ages`, `report_status.age_hours`, `report_status.newest_complete_sets` |
| `_read_backup_ages` | Read the local backup ages from `BACKUPS_ROOT` (default `/backups`). | `_backup_ages`; 1 test file | `_read_ages` |
| `_read_offsite_ages` | Read the off-site copy's ages from `OFFSITE_ROOT` (default `/offsite`). | `_read_offsite_ages_now`; 1 test file | `_read_ages` |
| `_read_offsite_ages_now` | Read the off-site ages, then take the time of the read. | `_read_offsite_on_daemon_thread` | `_read_offsite_ages` |
| `_offsite_read_in_flight` | Return True while the last off-site read has not finished. | `_schedule_finals_refresh` | — |
| `_read_offsite_on_daemon_thread` | Run the off-site read on a daemon thread of its own. | `_refresh_offsite_ages` | `_read_offsite_ages_now` |
| `_refresh_offsite_ages` | Read the off-site ages on a daemon thread into `app.state`. | `_schedule_finals_refresh`; 1 test file | `_read_offsite_on_daemon_thread` |
| `_offsite_ages` | Return the stored off-site ages, aged to now; -1 for every store before the first read. | `_render_fallback`, `metrics`; 1 test file | `_no_backup_ages` |
| `_backup_ages` | Return the backup ages, read again only when the cached reading is stale. | `_render_fallback`, `metrics`; 1 test file | `_read_backup_ages` |
| `_collect` | Snapshot the current scalar readings used by both render paths. | `_render_fallback`, `metrics` | `_finals_age_hours`, `_pipeline_freshness_seconds` |
| `_metric_block` | One metric's `# HELP` and `# TYPE` lines and its sample lines. | `_render_fallback` | — |
| `_render_fallback` | Render the metrics in Prometheus text exposition format by hand. | `metrics`; 1 test file | `_backup_ages`, `_collect`, `_metric_block`, `_offsite_ages` |
| `metrics` | Expose application metrics in Prometheus text exposition format. | registered by `@router.get` | `_backup_ages`, `_collect`, `_offsite_ages`, `_render_fallback`, `_schedule_finals_refresh`, `auth.require_auth` |

## `api/schemas/_base.py`

[Source](../../../api/schemas/_base.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_ApiModel` (class) | Shared base for every SIM-350 response model. | `game_card.InningLineModel`, `game_card.LinescoreModel`, `game_card.PitcherDecisionsModel`, `live.LiveGameStateResponse`, `markets.BetSignalModel`, `markets.EdgeReportModel`, `props.BoxscoreCardModel`, `props.BoxscoreCardRowModel`, +11 more | — |

## `api/schemas/game_card.py`

[Source](../../../api/schemas/game_card.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `InningLineModel` (class) | Response model for :class:`simulation.linescore.InningLine` (SIM-362). | `InningLineModel.from_dataclass`, `LinescoreModel`, `LinescoreModel.from_jsonable` | `_base._ApiModel` |
| `InningLineModel.from_dataclass` | Build from a :class:`simulation.linescore.InningLine`. | `LinescoreModel.from_dataclass` | `InningLineModel`, `linescore.InningLine.away_played`, `linescore.InningLine.home_played` |
| `LinescoreModel` (class) | Response model for :class:`simulation.linescore.Linescore` (SIM-362). | `LinescoreModel.from_dataclass`, `LinescoreModel.from_jsonable`, `game.get_game_linescore`, `game_models.GameCardResponse` | `InningLineModel`, `_base._ApiModel` |
| `LinescoreModel.from_dataclass` | Build from a :class:`simulation.linescore.Linescore`. | registered by `@classmethod`; 1 test file | `InningLineModel.from_dataclass`, `LinescoreModel`, `linescore.Linescore.away_by_inning`, `linescore.Linescore.home_by_inning`, `linescore.Linescore.n_innings` |
| `LinescoreModel.from_jsonable` | Build directly from a persisted `to_jsonable(Linescore)` dict. | `game.get_game_card`, `game.get_game_linescore`; 1 test file | `InningLineModel`, `LinescoreModel` |
| `PitcherDecisionsModel` (class) | Response model for :class:`simulation.pitcher_decisions.PitcherDecisions` (SIM-364). | `PitcherDecisionsModel.from_dataclass`, `PitcherDecisionsModel.from_jsonable`, `game.get_game_decisions`, `game_models.GameCardResponse` | `_base._ApiModel` |
| `PitcherDecisionsModel.from_dataclass` | Build from a :class:`simulation.pitcher_decisions.PitcherDecisions`. | registered by `@classmethod`; 1 test file | `PitcherDecisionsModel` |
| `PitcherDecisionsModel.from_jsonable` | Build directly from a persisted `to_jsonable(PitcherDecisions)` dict. | `game.get_game_card`, `game.get_game_decisions`; 1 test file | `PitcherDecisionsModel` |

## `api/schemas/live.py`

[Source](../../../api/schemas/live.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `LiveGameStateResponse` (class) | SIM-386 response: live in-progress game state from `sim.lineup_state`. | `game_feed.get_live_game_state` | `_base._ApiModel` |

## `api/schemas/markets.py`

[Source](../../../api/schemas/markets.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `EdgeReportModel` (class) | Response model for :class:`betting.pricing.EdgeReport` (SIM-339). | `BetSignalModel`, `EdgeReportModel.from_dataclass`, `betting.EdgesResponse`, `game.get_player_prop_edge`, `props.PropEdgeResponse` | `_base._ApiModel` |
| `EdgeReportModel.from_dataclass` | Build from a :class:`betting.pricing.EdgeReport`. | `BetSignalModel.from_dataclass`, `betting.get_game_edges`, `game.get_player_prop_edge`; 1 test file | `EdgeReportModel`, `markets.book_display_name`, `pricing.EdgeReport.positive_edge`, `box_score.BoxScore.line` |
| `BetSignalModel` (class) | Response model for :class:`betting.pricing.BetSignal` (SIM-369). | `BetSignalModel.from_dataclass`, `betting.SignalsResponse` | `EdgeReportModel`, `_base._ApiModel` |
| `BetSignalModel.from_dataclass` | Build from a :class:`betting.pricing.BetSignal`. | `betting.get_game_signals` | `BetSignalModel`, `EdgeReportModel.from_dataclass`, `markets.book_display_name`, `box_score.BoxScore.line` |

## `api/schemas/props.py`

[Source](../../../api/schemas/props.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `BoxscoreCardRowModel` (class) | One player's row in the SIM-366 boxscore card. | `BoxscoreCardModel`, `BoxscoreCardModel.from_prop_set`, `BoxscoreCardRowModel.from_prop_map` | `_base._ApiModel` |
| `BoxscoreCardRowModel.from_prop_map` | Build one row from a `{prop_name -> PropDistribution}` map. | `BoxscoreCardModel.from_prop_set` | `BoxscoreCardRowModel` |
| `BoxscoreCardModel` (class) | Response model for the SIM-366 per-player boxscore-average card. | `BoxscoreCardModel.from_prop_set`, `game.get_game_boxscore` | `BoxscoreCardRowModel`, `_base._ApiModel` |
| `BoxscoreCardModel.from_prop_set` | Build from a :class:`simulation.prop_distributions.PropDistributionSet`. | `game.get_game_boxscore`; 2 test files | `BoxscoreCardModel`, `BoxscoreCardRowModel`, `BoxscoreCardRowModel.from_prop_map` |
| `PropEdgeResponse` (class) | SIM-390 response for GET /{game_pk}/props/{player_id}/{prop}. | `game.get_player_prop_edge` | `_base._ApiModel`, `markets.EdgeReportModel` |

## `api/schemas/snapshots.py`

[Source](../../../api/schemas/snapshots.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `PlayerRefModel` (class) | Response model for :class:`simulation.snapshots.PlayerRef`. | `FieldSnapshotModel`, `PlayerRefModel.from_dataclass`, `_optional_player_ref` | `_base._ApiModel` |
| `PlayerRefModel.from_dataclass` | Build from a :class:`simulation.snapshots.PlayerRef`. | `_optional_player_ref`; 1 test file | `PlayerRefModel` |
| `_optional_player_ref` | Convert an `Optional[PlayerRef]` (None == empty slot) to its model. | `FieldSnapshotModel.from_dataclass` | `PlayerRefModel`, `PlayerRefModel.from_dataclass` |
| `FieldSnapshotModel` (class) | Response model for :class:`simulation.snapshots.FieldSnapshot` (SIM-331). | `FieldSnapshotModel.from_dataclass`, `StateAtPitchModel` | `PlayerRefModel`, `_base._ApiModel` |
| `FieldSnapshotModel.from_dataclass` | Build from a :class:`simulation.snapshots.FieldSnapshot`. | `StateAtPitchModel.from_dataclass`; 1 test file | `FieldSnapshotModel`, `_optional_player_ref`, `field_snapshots.FieldSnapshot.occupied_bases`, `field_snapshots.FieldSnapshot.runners_on` |
| `PlayByPlayEntryModel` (class) | Response model for :class:`simulation.snapshots.PlayByPlayEntry` (SIM-331). | `PlayByPlayEntryModel.from_dataclass`, `PlayByPlayModel` | `_base._ApiModel` |
| `PlayByPlayEntryModel.from_dataclass` | Build from a :class:`simulation.snapshots.PlayByPlayEntry`. | `PlayByPlayModel.from_dataclass`; 2 test files | `PlayByPlayEntryModel`, `_opt_str`, `convert_values.int_or_none` |
| `_opt_str` | *(no docstring)* | `PlayByPlayEntryModel.from_dataclass` | — |
| `PlayByPlayModel` (class) | Response model for :class:`simulation.snapshots.PlayByPlay` (SIM-331). | `PlayByPlayModel.from_dataclass`, `game.get_game_plays` | `PlayByPlayEntryModel`, `_base._ApiModel` |
| `PlayByPlayModel.from_dataclass` | Build from a :class:`simulation.snapshots.PlayByPlay`. | `game.get_game_plays`; 1 test file | `PlayByPlayEntryModel.from_dataclass`, `PlayByPlayModel`, `field_snapshots.PlayByPlay.n_pitches`, `field_snapshots.PlayByPlay.n_plate_appearances` |
| `StateAtPitchModel` (class) | Response model for :class:`simulation.snapshots.StateAtPitch` (SIM-331). | `StateAtPitchModel.from_dataclass`, `game._state_at_pitch_model_from_snapshot`, `game.get_game_state_at_pitch` | `FieldSnapshotModel`, `_base._ApiModel` |
| `StateAtPitchModel.from_dataclass` | Build from a :class:`simulation.snapshots.StateAtPitch`. | `game._state_at_pitch_model_from_snapshot`; 1 test file | `FieldSnapshotModel.from_dataclass`, `StateAtPitchModel` |
| `MetricDeltaModel` (class) | Response model for :class:`simulation.snapshots.MetricDelta` (SIM-331). | `MetricDeltaModel.from_dataclass`, `OverrideDeltaModel` | `_base._ApiModel` |
| `MetricDeltaModel.from_dataclass` | Build from a :class:`simulation.snapshots.MetricDelta`. | `OverrideDeltaModel.from_dataclass`; 1 test file | `MetricDeltaModel` |
| `OverrideDeltaModel` (class) | Response model for :class:`simulation.snapshots.OverrideDelta` (SIM-331). | `OverrideDeltaModel.from_dataclass`, `game_models.WithOverrideResponse` | `MetricDeltaModel`, `_base._ApiModel` |
| `OverrideDeltaModel.from_dataclass` | Build from a :class:`simulation.snapshots.OverrideDelta`. | `game.simulate_with_override_endpoint`; 1 test file | `MetricDeltaModel.from_dataclass`, `OverrideDeltaModel` |

## `api/schemas/summary.py`

[Source](../../../api/schemas/summary.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ConfidenceIntervalModel` (class) | Response model for :class:`simulation.results.ConfidenceInterval`. | `ConfidenceIntervalModel.from_dataclass`, `GameSimSummaryLite`, `GameSimSummaryModel` | `_base._ApiModel` |
| `ConfidenceIntervalModel.from_dataclass` | Build from a :class:`simulation.results.ConfidenceInterval`. | `GameSimSummaryModel.from_dataclass`; 1 test file | `ConfidenceIntervalModel`, `docs_function_index.Resolver.method`, `summarize_runs.ConfidenceInterval.half_width` |
| `GameSimSummaryModel` (class) | Response model for :class:`simulation.results.GameSimSummary` (SIM-327). | `GameSimSummaryModel.from_dataclass`, `game_models.SimulateResponse`, `game_models.WithOverrideResponse` | `ConfidenceIntervalModel`, `_base._ApiModel` |
| `GameSimSummaryModel.from_dataclass` | Build from a :class:`simulation.results.GameSimSummary`. | `GameSimSummaryLite.from_dataclass`, `game.simulate_game_endpoint`, `game.simulate_with_override_endpoint`; 1 test file | `ConfidenceIntervalModel.from_dataclass`, `GameSimSummaryModel` |
| `GameSimSummaryLite` (class) | A raw-array-FREE projection of :class:`simulation.results.GameSimSummary`. | `GameSimSummaryLite.from_dataclass`, `game_models.GameCard`, `game_models.GameCardAggregateResponse`, `game_models.SimRunModel`, `game_models._sim_summary_lite_from_stored`, `slate._stored_summary`, `slate.get_game_status_card`; 1 test file | `ConfidenceIntervalModel`, `_base._ApiModel` |
| `GameSimSummaryLite.from_dataclass` | Build the array-free projection from a :class:`GameSimSummary`. | registered by `@classmethod`; 1 test file | `GameSimSummaryLite`, `GameSimSummaryModel.from_dataclass` |

## `api/routes/similarity/similarity.py`

[Source](../../../api/routes/similarity/similarity.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_Member` (class) | One pitcher's appearance in a bin / preview / top-N list. | `SimilarityDistributionResponse`, `_Bin` | — |
| `_Bin` (class) | *(no docstring)* | `SimilarityDistributionResponse` | `_Member` |
| `_ScoreSummary` (class) | *(no docstring)* | `SimilarityDistributionResponse` | — |
| `_Diagnostic` (class) | *(no docstring)* | `SimilarityDistributionResponse` | — |
| `_Query` (class) | *(no docstring)* | `SimilarityDistributionResponse` | — |
| `SimilarityDistributionResponse` (class) | Top-level response for the histogram endpoint. | `get_pitcher_similarity_distribution` | `_Bin`, `_Diagnostic`, `_Member`, `_Query`, `_ScoreSummary` |
| `get_pitcher_engine` | FastAPI dependency — returns the singleton PitcherSimilarityEngine from app state. | `get_pitcher_similarity_distribution` | — |
| `get_name_resolver` | FastAPI dependency — returns an async callable that resolves pitcher_ids to full_names. | `get_pitcher_similarity_distribution`, `similarity_explorer._resolve_names` | `state.NameResolver` |
| `get_similarity_cache` | FastAPI dependency — returns the Redis-backed SimilarityCache if the lifespan attached one, else None. | `get_pitcher_similarity_distribution` | `state.SimilarityCache` |
| `_BinSpec` (class) | Bin edges; rightmost bin is inclusive of 1.0. | `_BinSpec.linear` | — |
| `_BinSpec.linear` | *(no docstring)* | `build_bins`, `classify_diagnostic`, `similarity_explorer._build_bins`; 1 test file | `_BinSpec` |
| `_BinSpec.index_for` | *(no docstring)* | `build_bins`, `classify_diagnostic`, `similarity_explorer._build_bins` | — |
| `_BinSpec.edges` | *(no docstring)* | `build_bins`, `similarity_explorer._build_bins` | — |
| `compute_score_summary` | Min/p25/median/p75/max/mean/std over the full population. | `classify_diagnostic`, `get_pitcher_similarity_distribution`, `similarity_explorer.engine_query`; 1 test file | — |
| `classify_diagnostic` | Classify the engine's output health for this query: - COLLAPSED if any single bin contains ≥80% of mass - NO_SPREAD if population std &lt; 0.05 - HEALTHY otherwise | `get_pitcher_similarity_distribution`, `similarity_explorer.engine_query`; 1 test file | `_BinSpec.index_for`, `_BinSpec.linear`, `compute_score_summary` |
| `_result_to_member` | *(no docstring)* | `build_bins`, `build_top_n` | `running_game_replay.Pass.score` |
| `build_bins` | Construct the histogram bin payload from the engine's full scored list. | `get_pitcher_similarity_distribution`; 1 test file | `_BinSpec.edges`, `_BinSpec.index_for`, `_BinSpec.linear`, `_result_to_member`, `running_game_replay.Pass.score` |
| `build_top_n` | *(no docstring)* | `get_pitcher_similarity_distribution`; 1 test file | `_result_to_member` |
| `get_pitcher_similarity_distribution` | Per the design spec §3: 404 — pitcher not in engine 503 — engine warming (raised in get_pitcher_engine dependency) | registered by `@router.get` | `SimilarityDistributionResponse`, `build_bins`, `build_top_n`, `classify_diagnostic`, `compute_score_summary`, `get_name_resolver`, `get_pitcher_engine`, `get_similarity_cache`, +4 more |

## `api/routes/similarity/similarity_explorer.py`

[Source](../../../api/routes/similarity/similarity_explorer.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `EngineAdapter` (class) | *(no docstring)* | `similarity_explorer` (module level), `_call_get_profile`, `_call_pair`, `_call_query`, `_member`, `_require_score_engine`, `_subscores_meta`; 1 test file | — |
| `SubScoreMeta` (class) | *(no docstring)* | `EngineMetaResponse`, `SimPairResponse`, `SimQueryResponse`, `_subscores_meta` | — |
| `EngineCatalogEntry` (class) | *(no docstring)* | `list_engines` | — |
| `EngineMetaResponse` (class) | *(no docstring)* | `engine_meta` | `SubScoreMeta` |
| `SimMember` (class) | *(no docstring)* | `SimBin`, `SimPairResponse`, `SimQueryResponse`, `engine_pair`, `engine_query` | — |
| `SimBin` (class) | *(no docstring)* | `SimQueryResponse`, `engine_query` | `SimMember` |
| `SimQueryResponse` (class) | *(no docstring)* | `engine_query` | `SimBin`, `SimMember`, `SubScoreMeta` |
| `SimPairResponse` (class) | *(no docstring)* | `engine_pair` | `SimMember`, `SubScoreMeta` |
| `NearestSituationModel` (class) | *(no docstring)* | `SituationQueryResponse`, `situation_query` | — |
| `SituationQueryRequest` (class) | *(no docstring)* | `situation_query` | — |
| `SituationQueryResponse` (class) | *(no docstring)* | `situation_query` | `NearestSituationModel` |
| `_engines` | *(no docstring)* | `_require_score_engine`, `list_engines`, `situation_query` | — |
| `_require_score_engine` | *(no docstring)* | `engine_meta`, `engine_pair`, `engine_query` | `EngineAdapter`, `_engines` |
| `_subscores_meta` | *(no docstring)* | `engine_meta`, `engine_pair`, `engine_query`; 1 test file | `EngineAdapter`, `SubScoreMeta` |
| `_call_query` | *(no docstring)* | `engine_query` | `EngineAdapter` |
| `_call_get_profile` | *(no docstring)* | `engine_query` | `EngineAdapter` |
| `_call_pair` | *(no docstring)* | `engine_pair` | `EngineAdapter` |
| `_member` | *(no docstring)* | `_build_bins`, `engine_pair`, `engine_query` | `EngineAdapter`, `running_game_replay.Pass.score` |
| `_build_bins` | *(no docstring)* | `engine_query` | `_member`, `similarity._BinSpec.edges`, `similarity._BinSpec.index_for`, `similarity._BinSpec.linear`, `running_game_replay.Pass.score` |
| `_resolve_names` | *(no docstring)* | `engine_pair`, `engine_query` | `similarity.get_name_resolver` |
| `list_engines` | *(no docstring)* | registered by `@router.get` | `EngineCatalogEntry`, `_engines`, `docs_function_index.Resolver.method` |
| `engine_meta` | *(no docstring)* | registered by `@router.get` | `EngineMetaResponse`, `_require_score_engine`, `_subscores_meta`, `docs_function_index.Resolver.method` |
| `engine_query` | *(no docstring)* | registered by `@router.get` | `SimBin`, `SimMember`, `SimQueryResponse`, `_build_bins`, `_call_get_profile`, `_call_query`, `_member`, `_require_score_engine`, +6 more |
| `engine_pair` | *(no docstring)* | registered by `@router.get` | `SimMember`, `SimPairResponse`, `_call_pair`, `_member`, `_require_score_engine`, `_resolve_names`, `_subscores_meta` |
| `situation_query` | *(no docstring)* | registered by `@router.post` | `NearestSituationModel`, `SituationQueryRequest`, `SituationQueryResponse`, `_engines`, `situation.SituationVector` |

## `api/routes/data_lab/ai_assistant.py`

[Source](../../../api/routes/data_lab/ai_assistant.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ChatTurn` (class) | *(no docstring)* | `AskRequest` | — |
| `AskRequest` (class) | *(no docstring)* | `_run_conversation`, `ask` | `ChatTurn` |
| `AssistantStatus` (class) | *(no docstring)* | `status_probe` | — |
| `_client` | *(no docstring)* | `_run_conversation`, `ask`, `status_probe` | — |
| `_pool` | Return the read-only pool, or None; there is no fallback to the main pool. | `_run_conversation`, `ask` | — |
| `status_probe` | *(no docstring)* | registered by `@router.get` | `AssistantStatus`, `_client` |
| `_sse` | *(no docstring)* | `_run_conversation` | — |
| `_block_to_dict` | *(no docstring)* | `_run_conversation` | — |
| `_run_conversation` | *(no docstring)* | `ask` | `AskRequest`, `_block_to_dict`, `_client`, `_pool`, `_sse`, `sql_safety.SqlValidationError`, `sql_safety.run_read_only_sql` |
| `ask` | *(no docstring)* | registered by `@router.post` | `AskRequest`, `_client`, `_pool`, `_run_conversation`, `auth.require_auth` |

## `api/routes/data_lab/analytics.py`

[Source](../../../api/routes/data_lab/analytics.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_filter_game_type` | Keep only the pitches whose game has `game_type`; `all` keeps every game. | `batter_leaderboard`, `count_state`, `pa_outcomes`, `pitch_type_mix`, `pitcher_leaderboard`, `velo_distribution`, `zone`; 1 test file | — |
| `_fetch` | *(no docstring)* | `batter_leaderboard`, `by_season`, `count_state`, `get_kpis`, `pa_outcomes`, `pitch_type_mix`, `pitcher_leaderboard`, `velo_distribution`, +1 more | — |
| `_dicts` | *(no docstring)* | `batter_leaderboard`, `by_season`, `count_state`, `pa_outcomes`, `pitch_type_mix`, `pitcher_leaderboard`, `velo_distribution`, `zone` | — |
| `_quality_clause` | *(no docstring)* | `count_state`, `pa_outcomes`, `pitch_type_mix`, `velo_distribution`, `zone` | — |
| `KpisResponse` (class) | *(no docstring)* | `get_kpis` | — |
| `get_kpis` | *(no docstring)* | registered by `@router.get` | `KpisResponse`, `_fetch`, `_common._get_ro_pool` |
| `by_season` | *(no docstring)* | registered by `@router.get` | `_dicts`, `_fetch`, `_common._get_ro_pool` |
| `pitch_type_mix` | *(no docstring)* | registered by `@router.get` | `_dicts`, `_fetch`, `_filter_game_type`, `_quality_clause`, `_common._get_ro_pool` |
| `pa_outcomes` | *(no docstring)* | registered by `@router.get` | `_dicts`, `_fetch`, `_filter_game_type`, `_quality_clause`, `_common._get_ro_pool` |
| `count_state` | *(no docstring)* | registered by `@router.get` | `_dicts`, `_fetch`, `_filter_game_type`, `_quality_clause`, `_common._get_ro_pool` |
| `velo_distribution` | *(no docstring)* | registered by `@router.get` | `_dicts`, `_fetch`, `_filter_game_type`, `_quality_clause`, `_common._get_ro_pool` |
| `zone` | *(no docstring)* | registered by `@router.get` | `_dicts`, `_fetch`, `_filter_game_type`, `_quality_clause`, `_common._get_ro_pool` |
| `pitcher_leaderboard` | *(no docstring)* | registered by `@router.get` | `_dicts`, `_fetch`, `_filter_game_type`, `_common._get_ro_pool` |
| `batter_leaderboard` | *(no docstring)* | registered by `@router.get` | `_dicts`, `_fetch`, `_filter_game_type`, `_common._get_ro_pool` |

## `api/routes/data_lab/data_health.py`

[Source](../../../api/routes/data_lab/data_health.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `SeasonCoverage` (class) | Per-season ingest coverage. | `DataFreshnessResponse`, `get_data_freshness` | — |
| `DataFreshnessResponse` (class) | Aggregate ingest freshness + coverage for the UI. | `get_data_freshness` | `SeasonCoverage` |
| `get_data_freshness` | *(no docstring)* | registered by `@router.get` | `DataFreshnessResponse`, `SeasonCoverage`, `_common._get_ro_pool`, `_common._iso`, `_common._row_get` |

## `api/routes/data_lab/players.py`

[Source](../../../api/routes/data_lab/players.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `PlayerHit` (class) | *(no docstring)* | `search_players` | — |
| `PlayerDetail` (class) | *(no docstring)* | `get_player` | — |
| `_fetch` | Dual-pool fetch (real asyncpg pool with .acquire, or a test stub). | `get_player`, `search_players` | — |
| `search_players` | *(no docstring)* | registered by `@router.get` | `PlayerHit`, `_fetch`, `_common._get_ro_pool`, `_common._row_get` |
| `get_player` | *(no docstring)* | registered by `@router.get` | `PlayerDetail`, `_fetch`, `_common._get_ro_pool`, `_common._row_get` |

## `api/routes/data_lab/schema_introspect.py`

[Source](../../../api/routes/data_lab/schema_introspect.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ColumnInfo` (class) | *(no docstring)* | `TableInfo`, `get_schema` | — |
| `TableInfo` (class) | *(no docstring)* | `SchemaInfo`, `get_schema` | `ColumnInfo` |
| `SchemaInfo` (class) | *(no docstring)* | `SchemaResponse`, `get_schema` | `TableInfo` |
| `SchemaResponse` (class) | *(no docstring)* | `get_schema` | `SchemaInfo` |
| `_fetch` | *(no docstring)* | `get_schema` | — |
| `get_schema` | *(no docstring)* | registered by `@router.get` | `ColumnInfo`, `SchemaInfo`, `SchemaResponse`, `TableInfo`, `_fetch`, `_common._get_ro_pool`, `_common._row_get` |

## `api/routes/data_lab/sql_runner.py`

[Source](../../../api/routes/data_lab/sql_runner.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `SqlRunRequest` (class) | *(no docstring)* | `run_sql` | — |
| `SqlRunResponse` (class) | *(no docstring)* | `run_sql` | — |
| `run_sql` | *(no docstring)* | registered by `@router.post` | `SqlRunRequest`, `SqlRunResponse`, `auth.require_auth`, `_common._get_ro_pool`, `sql_safety.SqlValidationError`, `sql_safety.run_read_only_sql` |

## `api/routes/data_lab/sql_safety.py`

[Source](../../../api/routes/data_lab/sql_safety.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `SqlValidationError` (class) | Raised when a query is not a safe single read-only statement. | `_check_function_relation`, `validate_read_only_sql`, `validate_relation_allowlist`, `ai_assistant._run_conversation`, `sql_runner.run_sql`; 1 test file | — |
| `_strip_sql_noise` | Blank out comments and string literals, preserving offsets. | `validate_read_only_sql`, `validate_relation_allowlist` | — |
| `validate_read_only_sql` | Validate that `sql` is a single read-only statement; return it cleaned. | `run_read_only_sql`; 1 test file | `SqlValidationError`, `_strip_sql_noise`, `validate_relation_allowlist` |
| `_fold` | Return an identifier's name as Postgres resolves it. | `_cte_name`, `_dotted`, `validate_relation_allowlist` | — |
| `_cte_name` | *(no docstring)* | `_ctes_in_scope` | `_fold` |
| `_ctes_in_scope` | Return the CTE names a table reference at `node` can see. | `validate_relation_allowlist` | `_cte_name` |
| `_function_name` | Return the lower-case name of a function node from sqlglot. | `_check_function_relation` | — |
| `_check_function_relation` | *(no docstring)* | `validate_relation_allowlist` | `SqlValidationError`, `_function_name` |
| `_dotted` | *(no docstring)* | `validate_relation_allowlist` | `_fold` |
| `validate_relation_allowlist` | Reject a query that reads any table outside `raw.*`. | `validate_read_only_sql`; 1 test file | `SqlValidationError`, `_check_function_relation`, `_ctes_in_scope`, `_dotted`, `_fold`, `_strip_sql_noise` |
| `ReadOnlyRoleCheck` (class) | What the SQL console's database role can do. | `check_read_only_role`, `startup.open_read_only_pool`; 1 test file | — |
| `ReadOnlyRoleCheck.acceptable` | *(no docstring)* | `startup.open_read_only_pool` | — |
| `ReadOnlyRoleCheck.flags` | *(no docstring)* | `startup.open_read_only_pool`, `situation.ColumnarSituationMeta.__post_init__` | — |
| `check_read_only_role` | Read the role of `pool` and what it may do, in one query. | `startup.open_read_only_pool`; 1 test file | `ReadOnlyRoleCheck` |
| `_clamp` | *(no docstring)* | `run_read_only_sql` | — |
| `_execute` | Prepare + fetch inside a read-only transaction; return (columns, records). | `run_read_only_sql` | — |
| `run_read_only_sql` | Validate then execute `sql` read-only and return a JSON-safe payload. | `ai_assistant._run_conversation`, `sql_runner.run_sql`; 1 test file | `_clamp`, `_execute`, `validate_read_only_sql`, `serialization.to_jsonable` |
