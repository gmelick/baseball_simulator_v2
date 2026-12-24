# Function index: 8. Running many games and reading the results

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-8) says what this stage is.

## `simulation/simulate_matchup.py`

[Source](../../../simulation/simulate_matchup.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `machine_factory_ref` | The machine factory's dotted ref. | `game.resolve_factory_ref`; 1 test file | `flags.read_str` |
| `resolve_matchup_state` | Resolve a game's `GameState` from its stored lineup. | `simulate_matchup`, `game._resolve_state_or_error`; 1 test file | `build_game_inputs.mark_park_factor_unresolved`, `resolve_lineup.resolve_game_state` |
| `build_matchup_inputs` | Look up the park factor and both managers' profiles, then build the sim kwargs. | `simulate_matchup`, `game._resolved_sim_kwargs`; 1 test file | `build_game_inputs.build_sim_kwargs` |
| `apply_roster_override` | Return a copy of `base_kwargs` with the override's set fields applied. | `game.simulate_with_override_endpoint`; 2 test files | — |
| `run_matchup` | Run N games and fold them into a summary (sync; CPU-bound). | `simulate_matchup`, `betting._summary_and_winprob`, `game.simulate_with_override_endpoint`; 1 test file | `run_batch.BatchResult`, `run_batch.BatchRunner`, `run_batch.GameSpec` |
| `run_matchup_props` | Run N games and fold them into every player's prop distributions (sync). | `game.get_game_boxscore`, `game.get_player_prop_edge`; 1 test file | `prop_distributions.PropDistributionSet`, `run_batch.BatchRunner`, `run_batch.BatchRunner.run_prop_set`, `run_batch.GameSpec` |
| `MatchupRun` (class) | One finished batch: the resolved state, the spec it ran and the result. | `simulate_matchup` | `run_batch.BatchResult`, `run_batch.GameSpec` |
| `simulate_matchup` | A game id to a finished batch: set up the matchup, play N games, summarize them. | `game.simulate_game_endpoint`; 1 test file | `MatchupRun`, `build_matchup_inputs`, `resolve_matchup_state`, `run_matchup`, `run_batch.BatchRunner`, `run_batch.GameSpec` |

## `simulation/setup/resolve_lineup.py`

[Source](../../../simulation/setup/resolve_lineup.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `LineupResolutionError` (class) | Raised when a lineup cannot be resolved into a usable GameState. | `LineupIncompleteError`, `LineupNotIngestedError`, `_normalize_side`, `resolve_lineup`, `game._lineup_http_error`, `game._resolve_state_or_error`, `game.simulate_game_endpoint`; 6 test files | — |
| `LineupNotIngestedError` (class) | Raised when the game exists but `raw.game_lineups` has no rows yet. | `resolve_lineup`, `game._lineup_http_error`; 4 test files | `LineupResolutionError` |
| `LineupIncompleteError` (class) | Raised when a KNOWN game has lineup rows that do not make a playable game. | `_require_pitcher`, `build_game_state`, `resolve_lineup_from_rows`, `game._lineup_http_error`; 2 test files | `LineupResolutionError` |
| `LineupSlot` (class) | One resolved occupant of one batting-order slot for one team. | `TeamLineup`, `_pick_team_slots`; 2 test files | — |
| `LineupSlot.is_substitution` | True when this occupant arrived via a substitution (not the starter). | registered by `@property` | — |
| `TeamLineup` (class) | A resolved batting order for one side, plus the current pitcher. | `ResolvedLineup`, `_require_pitcher`, `build_team_defense_map`, `resolve_lineup_from_rows`; 2 test files | `LineupSlot` |
| `TeamLineup.batting_order_ids` | The ordered list of batter ids (slot 1..9) for `GameState.*_lineup`. | `build_game_state` | — |
| `ResolvedLineup` (class) | Both sides' resolved lineups for a game, ready to build a GameState. | `_attach_bullpens`, `_require_pitcher`, `build_defense_map`, `build_defense_map_for_state`, `build_game_state`, `resolve_lineup`, `resolve_lineup_from_rows`; 2 test files | `TeamLineup` |
| `_row_get` | Read `key` from an asyncpg `Record` or a plain dict uniformly. | `_occupant_takes_effect`, `_pick_team_slots`, `fetch_box_starters`, `fetch_player_hands`, `resolve_lineup`, `resolve_lineup_from_rows` | — |
| `_occupant_takes_effect` | Whether a lineup row's occupant has taken effect by `as_of_at_bat`. | `_pick_team_slots` | `_row_get` |
| `_pick_team_slots` | Reduce one team's raw rows to (ordered batting slots, current pitcher id). | `resolve_lineup_from_rows` | `LineupSlot`, `_occupant_takes_effect`, `_row_get` |
| `resolve_lineup_from_rows` | Assemble a :class:`ResolvedLineup` from raw `raw.game_lineups` rows. | `resolve_lineup`; 5 test files | `LineupIncompleteError`, `ResolvedLineup`, `TeamLineup`, `_pick_team_slots`, `_row_get` |
| `_require_pitcher` | Return `team`'s pitcher id, or refuse the game when it has none. | `build_game_state` | `LineupIncompleteError`, `ResolvedLineup`, `TeamLineup` |
| `build_game_state` | Build a fresh, top-of-the-1st :class:`GameState` from a resolved lineup. | `resolve_game_state`; 3 test files | `LineupIncompleteError`, `ResolvedLineup`, `TeamLineup.batting_order_ids`, `_require_pitcher`, `build_team_defense_map`, `game_state.GameState`, `game_state.Half`, `game_state.Team` |
| `build_team_defense_map` | Map ONE team's resolved lineup to `{defensive-slot name: player_id}`. | `build_defense_map`, `build_defense_map_for_state`, `build_game_state`; 2 test files | `TeamLineup` |
| `build_defense_map` | Map the FIELDING team's lineup to `{defensive-slot name: player_id}`. | 1 test file | `ResolvedLineup`, `_normalize_side`, `build_team_defense_map`, `game_state.Team` |
| `fielding_side_for_half` | Which team is in the FIELD for `half` (the defense). | `build_defense_map_for_state`; 1 test file | `game_state.Half`, `game_state.Team` |
| `build_defense_map_for_state` | The fielding side's defense map for `state.half`. | `game._build_replay_artifacts`; 1 test file | `ResolvedLineup`, `build_team_defense_map`, `fielding_side_for_half`, `game_state.GameState`, `game_state.Team` |
| `_normalize_side` | Coerce a side selector (`Team`, `"home"`/`"away"`, 0/1) to a `Team`. | `build_defense_map` | `LineupResolutionError`, `game_state.Team` |
| `fetch_game_sides` | Read the `raw.games` row that maps team ids to the home/away sides. | `resolve_lineup` | — |
| `fetch_lineup_rows` | Read every `raw.game_lineups` row for `game_pk` (all sequences). | `resolve_lineup` | — |
| `fetch_box_starters` | Read each side's starter from the official box. | `resolve_lineup`; 1 test file | `_row_get` |
| `fetch_player_hands` | Read `bats` / `throws` for the given players in one round trip. | `_attach_bullpens`, `resolve_lineup`; 1 test file | `_row_get` |
| `resolve_lineup` | Read Postgres and return the resolved (substitution-applied) lineup. | `resolve_game_state`, `game._resolve_lineup_best_effort`; 3 test files | `LineupNotIngestedError`, `LineupResolutionError`, `ResolvedLineup`, `_attach_bullpens`, `_row_get`, `fetch_box_starters`, `fetch_game_sides`, `fetch_lineup_rows`, +2 more |
| `bullpen_source_enabled` | Whether the resolver reads the REAL pen (`SIM_BULLPEN_SOURCE=box`, the MLB box's per-game listing) or leaves the synthetic pen in place. | `_attach_bullpens`; 1 test file | `flags.read_str` |
| `_attach_bullpens` | Fill `resolved.bullpen` / `pitcher_rest_days` / `pitcher_recent_usage` from the MLB box's per-game listing. | `resolve_lineup`; 1 test file | `ResolvedLineup`, `bullpen_source_enabled`, `fetch_player_hands`, `resolve_pen.fetch_pen_for_game` |
| `resolve_game_state` | One-call convenience: Postgres `game_pk` -&gt; a fresh :class:`GameState`. | `behaviour_fingerprint._real_kwargs`, `trace_game._resolve_state`, `simulate_matchup.resolve_matchup_state`, `sim_stats.resolve_state`; 4 test files | `build_game_state`, `resolve_lineup`, `game_state.GameState`, `game_state.Half` |

## `simulation/setup/resolve_pen.py`

[Source](../../../simulation/setup/resolve_pen.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ArmUsage` (class) | One arm's recent usage as of a game date. | `fetch_pen_for_game`, `fetch_usage_for_candidates`; 1 test file | — |
| `ArmUsage.as_tuple` | *(no docstring)* | by name: `load_bullpen_availability._persist`, `write_box_score._write_async`, `write_box_score._write_sync`, `resolve_lineup._attach_bullpens` | — |
| `_placeholder` | *(no docstring)* | `game_listing_sql`, `game_managers_sql`, `rotation_starters_sql`, `usage_for_appearances_sql`, `usage_for_candidates_sql` | — |
| `usage_for_appearances_sql` | Bulk: every appearance in the given seasons with the arm's rest AS OF that game (strictly earlier appearances). | `fetch_game_context_sync`; 1 test file | `_placeholder` |
| `usage_for_candidates_sql` | Per game: the rest of a list of arms as of a date. | `fetch_usage_for_candidates`; 1 test file | `_placeholder` |
| `rotation_starters_sql` | The team's rotation as of a date: the distinct starters of its last ROTATION_GAMES games before the date whose start ran at least ROTATION_START_MIN_PITCHES pitches (an opener's start does not make him a rotation star... | `fetch_pen_for_game`; 1 test file | `_placeholder` |
| `game_listing_sql` | The arms the box lists for one game and team. | `fetch_pen_for_game`; 1 test file | `_placeholder` |
| `game_managers_sql` | The two managers of every game in the given seasons. | `fetch_game_context_sync`; 1 test file | `_placeholder` |
| `pen_from_listing` | PURE: the pen = the arms listed as available (`bullpen` or `pitched`) minus the rotation starters minus `exclude` (today's starter). | `fetch_pen_for_game`; 1 test file | — |
| `fetch_pen_for_game` | The team's pen for the game and each arm's usage, or None when the box lists nothing for the game (the caller falls back and says so). | `resolve_lineup._attach_bullpens`; 1 test file | `ArmUsage`, `fetch_usage_for_candidates`, `game_listing_sql`, `pen_from_listing`, `rotation_starters_sql` |
| `fetch_usage_for_candidates` | *(no docstring)* | `fetch_pen_for_game`; 1 test file | `ArmUsage`, `usage_for_candidates_sql` |
| `pitcher_throws_sql` | Every pitcher's throwing hand (`raw.players`). | `fetch_game_context_sync` | — |
| `fetch_game_context_sync` | The builder's one Postgres read: `{game_pk: (home_manager_id, away_manager_id)}`, `{(game_pk, pitcher_id): (days_rest, pitched_2d, pitches_3d)}` for every appearance in `seasons`, and `{pitcher_id: throws code}` (1 =... | `export_pitching_change_pool._default_game_context` | `game_managers_sql`, `pitcher_throws_sql`, `usage_for_appearances_sql` |

## `simulation/setup/build_game_inputs.py`

[Source](../../../simulation/setup/build_game_inputs.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `UnresolvedParkFactorError` (class) | A caller asked for sim kwargs from a state whose park factor is unresolved. | `sim_kwargs_from_state`, `accuracy_comparison.run`, `replay._process_one_game`, `replay._run_parallel`; 1 test file | — |
| `_UnresolvedParkFactor` (class) | A park factor that NOBODY resolved. | `build_game_inputs` (module level), `_UnresolvedParkFactor.__new__`, `_UnresolvedParkFactor.__reduce__`, `park_factor_is_resolved`, `park_factor_reason`, `park_factor_unavailable` | — |
| `_UnresolvedParkFactor.__new__` | *(no docstring)* | Python calls it | `_UnresolvedParkFactor` |
| `_UnresolvedParkFactor.__reduce__` | *(no docstring)* | Python calls it | `_UnresolvedParkFactor` |
| `_UnresolvedParkFactor.__repr__` | *(no docstring)* | Python calls it | — |
| `park_factor_unavailable` | Build an UNRESOLVED park factor that records why the source could not answer. | `resolve_park_run_factor` | `_UnresolvedParkFactor` |
| `park_factor_reason` | Why `value` is unresolved, or `None` when it is a resolved factor. | `build_sim_kwargs`, `sim_kwargs_from_state`; 2 test files | `_UnresolvedParkFactor` |
| `mark_park_factor_unresolved` | Stamp the unresolved sentinel on `state`. | `simulate_matchup.resolve_matchup_state`; 1 test file | — |
| `_warn_once` | Log `reason` at WARNING the first time this process sees it. | `resolve_park_run_factor` | — |
| `reset_park_factor_warnings` | Clear the warn-once memo. | 3 test files | — |
| `park_factor_is_resolved` | Report whether somebody resolved `state`'s park factor. | `build_sim_kwargs`, `sim_kwargs_from_state`; 2 test files | `_UnresolvedParkFactor` |
| `sim_kwargs_from_state` | Build the `simulate_game` kwargs from a resolved GameState. | `build_sim_kwargs`, `fatigue_probe.run`, `manager_probe.run`, `replay._replay_game`, `validate_props._collect_game_results`, `running_game_replay.build_sampler`, `sim_stats.main`, `offline_draw_fit.main`; 9 test files | `UnresolvedParkFactorError`, `park_factor_is_resolved`, `park_factor_reason`, `venue_id_of_state` |
| `venue_id_of_state` | The venue id a GameState's `park` field carries, or None. | `resolve_park_factor_onto_state`, `sim_kwargs_from_state`; 1 test file | — |
| `resolve_venue_id` | The game's venue id from `raw.games` (Postgres), or None when the pool is absent, the game is unknown or the query fails. | `resolve_park_factor_onto_state`, `sim_stats.resolve_state`; 1 test file | — |
| `_park_factor_row` | One `(regressed_factor,)` row for the venue and season, or `None`. | `resolve_park_run_factor` | — |
| `resolve_park_run_factor` | Resolve the venue run park factor for a game (~1.0 = neutral). | `resolve_park_factor_onto_state`, `sim_stats.resolve_state`; 4 test files | `_park_factor_row`, `_refresh_park_factor_snapshot_if_changed`, `_warn_once`, `park_factor_unavailable` |
| `resolve_asof_ymd` | The last date whose plays a simulator of `game_pk` may copy. | `build_sim_kwargs`, `replay._score_one_game`; 1 test file | — |
| `ManagerProfileSnapshot` (class) | The manager profiles that :func:`prime_park_factor_source` holds in memory. | `build_game_inputs` (module level), `_read_manager_profile_rows`, `_read_park_factor_snapshot`, `resolve_manager_profiles_onto_state`; 1 test file | — |
| `_parse_league_profile` | One `profile_json` value as `{column: mean}`, with None values dropped. | `_read_manager_profile_rows`, `resolve_manager_profiles_onto_state` | — |
| `_read_manager_profile_rows` | Read every kept manager-season and every manager league row from `con`. | `_read_park_factor_snapshot`; 1 test file | `ManagerProfileSnapshot`, `_first_line`, `_parse_league_profile`, `_warn_manager_profiles_once` |
| `_first_line` | Name `exc` on one line: its type and the first line of its text. | `_read_manager_profile_rows` | — |
| `_warn_manager_profiles_once` | Log `message` at WARNING the first time this process sees it. | `_read_manager_profile_rows` | — |
| `resolve_manager_profiles_onto_state` | Write each side's manager tendency profile and the season's league means onto `state` (`home_manager_profile`, `away_manager_profile`, `manager_league_profile`). | `build_sim_kwargs`, `replay._score_one_game`, `sim_stats.resolve_state`; 3 test files | `ManagerProfileSnapshot`, `_parse_league_profile` |
| `resolve_park_factor_onto_state` | Resolve the venue park factor and WRITE it onto `state`. | `build_sim_kwargs`, `replay._score_one_game`, `validate_props.run`; 2 test files | `resolve_park_run_factor`, `resolve_venue_id`, `venue_id_of_state` |
| `build_sim_kwargs` | Resolve the park factor onto `state`, then build the `simulate_game` kwargs. | `behaviour_fingerprint._real_kwargs`, `simulate_matchup.build_matchup_inputs`; 2 test files | `park_factor_is_resolved`, `park_factor_reason`, `resolve_asof_ymd`, `resolve_manager_profiles_onto_state`, `resolve_park_factor_onto_state`, `sim_kwargs_from_state` |
| `open_sim_duckdb` | Open the sim DuckDB read-only, or return `None`. | `_read_park_factor_snapshot`, `bundle_watch.duckdb_writer_free`, `behaviour_fingerprint._real_kwargs`, `fatigue_probe.run`, `manager_probe.run`, `make_workers._load_ibb_rates`, `make_workers._load_venue_run_factors`, `accuracy_comparison._open_parent_duckdb`, +6 more; 3 test files | — |
| `ParkFactorSource` (class) | What :func:`prime_park_factor_source` found. | `build_game_inputs` (module level), `_read_park_factor_snapshot`, `park_factor_source_status`, `prime_park_factor_source`; 1 test file | — |
| `ParkFactorSource.header_value` | The `X-Park-Factor-Source` response header value. | `middleware.ParkFactorSourceMiddleware.dispatch` | — |
| `_file_mtime` | *(no docstring)* | `prime_park_factor_source`, `refresh_park_factor_snapshot` | — |
| `_read_park_factor_snapshot` | Read the run factors and the manager profiles into memory, then CLOSE the file. | `prime_park_factor_source`, `refresh_park_factor_snapshot` | `ManagerProfileSnapshot`, `ParkFactorSource`, `_read_manager_profile_rows`, `open_sim_duckdb` |
| `prime_park_factor_source` | Read the park factors and the manager profiles for this process into memory. | `main.lifespan`; 4 test files | `ParkFactorSource`, `_file_mtime`, `_read_park_factor_snapshot` |
| `refresh_park_factor_snapshot` | Re-read the file when its mtime moved. | `_refresh_park_factor_snapshot_if_changed`; 3 test files | `_file_mtime`, `_read_park_factor_snapshot` |
| `_refresh_park_factor_snapshot_if_changed` | Check the file's mtime at most every :data:`PARK_FACTOR_REFRESH_SECONDS`. | `resolve_park_run_factor` | `refresh_park_factor_snapshot` |
| `park_factor_source_status` | What the last :func:`prime_park_factor_source` found, or `None`. | `middleware.ParkFactorSourceMiddleware.dispatch`; 4 test files | `ParkFactorSource` |
| `close_park_factor_source` | Drop the park-factor and manager-profile snapshots. | `main.lifespan`; 4 test files | — |

## `simulation/make_workers.py`

[Source](../../../simulation/make_workers.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `apply_sit_sigma_env` | Read `SIM_SIT_SIGMA`, the pitch draw's situation bandwidth. | `_build_full_pool_sampler`; 1 test file | `flags.read_float` |
| `_kwarg` | Read a `sim_kwargs` value (factory-only `_`-prefixed keys included). | `_artifact_dir`, `_default_bullpen_for_spec` | `run_batch.GameSpec` |
| `_artifact_dir` | *(no docstring)* | `_build_full_pool_sampler`; 1 test file | `_kwarg`, `find_version.bundle_link`, `run_batch.GameSpec` |
| `apply_actor_matrix_env` | Read the powers of the actor score matrices. | `_build_full_pool_sampler`; 1 test file | `flags.actor_power_overrides` |
| `apply_result_split_env` | Read the pitch / pitch-result split, its bandwidth and powers, the catcher receiving switch and the born-ball kernel. | `_build_full_pool_sampler`; 3 test files | `flags.read_bool`, `flags.read_float` |
| `apply_running_game_env` | Read `SIM_STEAL_PITCH_CLASS`: the running game on the pitch (SIM-554). | `_build_full_pool_sampler`, `selection.bundle_provenance`; 1 test file | `flags.read_bool` |
| `apply_fielding_env` | Read the fielding draw's class filter, its batter power, the park wall-zone rule, the fence stage and the fence amendments. | `_build_full_pool_sampler`; 3 test files | `flags.read_bool`, `flags.read_float`, `flags.read_int` |
| `_build_full_pool_sampler` | Build (or reuse) the worker's full-pool sampler from the on-disk engine-artifact bundle. | `production_machine_factory`, `warm_worker_cache`; 1 test file | `_artifact_dir`, `_load_venue_run_factors`, `apply_actor_matrix_env`, `apply_fielding_env`, `apply_manager_env`, `apply_result_split_env`, `apply_running_game_env`, `apply_sit_sigma_env`, +6 more |
| `_load_ibb_rates` | Return the measured IBB rate per cell, cached per worker. | `production_machine_factory`; 2 test files | `read_documents.ibb_rates_from_rows`, `build_game_inputs.open_sim_duckdb` |
| `_load_venue_run_factors` | Load the (venue_id, season) -&gt; regressed run park-factor map from DuckDB, read-only. | `_build_full_pool_sampler` | `read_documents.venue_run_factors_from_rows`, `build_game_inputs.open_sim_duckdb` |
| `reset_caches` | Clear THIS process's cached full-pool sampler and IBB rates. | `behaviour_fingerprint.in_memory_bundle`, `behaviour_fingerprint.run_production`; 4 test files | — |
| `_warm_sampler` | Run the sampler's lazy one-time precomputes, so a prewarmed worker is FULLY hot. | `warm_worker_cache`; 1 test file | — |
| `warm_worker_cache` | Fill THIS process's full-pool sampler cache up front. | `run_batch.BatchRunner.prewarm`, `run_batch._prewarm_worker`, `replay._worker_lazy_init`; 1 test file | `_build_full_pool_sampler`, `_warm_sampler`, `run_batch.GameSpec` |
| `_manager_enabled` | Whether `SIM_MANAGER` turns the manager wiring on (default OFF). | `production_machine_factory` | `flags.read_bool` |
| `_manager_draw_enabled` | Whether `SIM_MANAGER_DRAW` makes the pitching change a draw from the change opportunity pool. | `production_machine_factory`; 1 test file | `flags.read_bool` |
| `apply_manager_env` | Read the pitching-change draw's bandwidth (`SIM_CHANGE_SIT_SIGMA`, 1.0), the live pitcher's power (`SIM_CHANGE_PITCHER_POWER`, 1.0; 0 = off), the cell floor (`SIM_CHANGE_MIN_CELL`, 20) and the reliever draw's weights. | `_build_full_pool_sampler`; 1 test file | `flags.read_float`, `flags.read_int` |
| `_default_bullpen_for_spec` | Build a placeholder pen per team, keyed by the `Team` int value. | `make_workers` (module level), `set_bullpen_builder`, `game._placeholder_pens`; 2 test files | `_kwarg`, `run_batch.GameSpec` |
| `placeholder_reliever_number` | The 1-6 number of a placeholder arm, read from its id; None for a real id. | `game._replay_player_names`; 1 test file | — |
| `set_bullpen_builder` | Install `builder` as the active bullpen builder; return the previous one. | 1 test file | `_default_bullpen_for_spec`, `run_batch.GameSpec` |
| `production_machine_factory` | Build the REAL :class:`StateMachine` for a worker. | `fatigue_probe.run`, `manager_probe.run`, `trace_game.main`, `running_game_replay.build_sampler`, `sim_stats.main`, `offline_draw_fit.main`; 4 test files | `_build_full_pool_sampler`, `_load_ibb_rates`, `_manager_draw_enabled`, `_manager_enabled`, `sampler.FullPoolSampler.set_asof`, `play_game.StateMachine`, `run_batch.GameSpec` |

## `simulation/run_batch.py`

[Source](../../../simulation/run_batch.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_pool_mp_context` | Return the multiprocessing context for the worker pool. | `BatchRunner._pool_kwargs`; 1 test file | — |
| `default_max_workers` | The default worker count: `min(os.cpu_count() - 1, 10)`, floored at 1. | `BatchRunner.prewarm`, `BatchRunner.record_game`, `BatchRunner.resolve_max_workers`, `startup.build_sim_runner`; 2 test files | — |
| `derive_seed` | Derive iteration `i`'s per-game seed from a `base_seed`. | `BatchRunner.run`, `BatchRunner.run_job`, `BatchRunner.run_prop_set`, `replay._replay_game`, `validate_props._collect_game_results`; 5 test files | — |
| `GameSpec` (class) | A fully picklable description of ONE matchup to simulate (the worker input). | `BatchRunner._cache_key`, `BatchRunner._execute`, `BatchRunner._map_pool`, `BatchRunner._prop_set_cache_key`, `BatchRunner.record_game`, `BatchRunner.run`, `BatchRunner.run_job`, `BatchRunner.run_prop_set`, +30 more; 19 test files | — |
| `GameSpec.cache_key_fields` | The picklable, hashable identity of this spec for the cache key (`sim_kwargs` sorted so the key is stable across dict order). | `BatchRunner._cache_key`, `BatchRunner._prop_set_cache_key` | `_hashable` |
| `_hashable` | Coerce a sim-kwarg value into a hashable form for the cache key. | `GameSpec.cache_key_fields` | — |
| `_resolve_dotted` | Resolve a `"pkg.module:callable"` dotted reference to the callable. | `_run_one`, `record_plays.record_game`; 1 test file | — |
| `SharedArrayDescriptor` (class) | How to attach and view ONE read-only numpy array in shared memory. | `BatchRunner.__init__`, `BatchRunner._ensure_shared_published`, `BatchRunner.shared_registry`, `_worker_init`, `publish_shared_arrays`; 1 test file | — |
| `publish_shared_arrays` | In the parent: copy each read-only array ONCE into a named `SharedMemory` segment and return `(registry, owned_segments)`. | `BatchRunner._ensure_shared_published`; 2 test files | `SharedArrayDescriptor` |
| `unlink_shared_segments` | The parent's teardown: `close()` then `unlink()` every owned segment exactly once (idempotent; never raises). | `BatchRunner.close`; 2 test files | — |
| `_worker_init` | The pool `initializer` (runs ONCE per worker at startup): the attach. | `BatchRunner._pool_kwargs`; 3 test files | `SharedArrayDescriptor` |
| `get_shared_view` | In a worker: the zero-copy view :func:`_worker_init` attached for `name`, or `None` when no such shared segment was published. | 1 test file | — |
| `_prewarm_worker` | The worker's prewarm task: warm THIS worker's cache, gated by a shared semaphore, so only a few workers run the heavy warm AT ONCE. | `BatchRunner.prewarm` | `broadcast.RedisBridge.release`, `make_workers.warm_worker_cache` |
| `_run_one` | Run ONE :func:`simulate_game` for `spec` at the per-game `seed`. | `BatchRunner._execute`, `BatchRunner._map_pool`; 3 test files | `GameSpec`, `_resolve_dotted`, `box_score.GameSimResult`, `play_game.simulate_game` |
| `SimCache` (class) | The small cache interface the runner depends on (Redis is one backend). | `BatchRunner.__init__`, `InMemoryCache`, `NullCache`, `RedisCache`, `make_cache` | — |
| `SimCache.get` | *(no docstring)* | not traced (a built-in type has this name) | — |
| `SimCache.set` | *(no docstring)* | by name: `BatchRunner.run`, `BatchRunner.run_prop_set`, `RedisCache.set`, `state.RedisSimilarityCache.set_json`, `game_feed._league_game_payload`, `metrics` (module level), `metrics.metrics`, `metrics.record_sim_latency`, +5 more | — |
| `SimCache.clear` | *(no docstring)* | not traced (a built-in type has this name) | — |
| `NullCache` (class) | A no-op cache: every `get` misses, every `set` is dropped. | 6 test files | `SimCache` |
| `NullCache.get` | *(no docstring)* | not traced (a built-in type has this name) | — |
| `NullCache.set` | *(no docstring)* | by name: `BatchRunner.run`, `BatchRunner.run_prop_set`, `RedisCache.set`, `state.RedisSimilarityCache.set_json`, `game_feed._league_game_payload`, `metrics` (module level), `metrics.metrics`, `metrics.record_sim_latency`, +5 more | — |
| `NullCache.clear` | *(no docstring)* | not traced (a built-in type has this name) | — |
| `InMemoryCache` (class) | A process-local TTL cache (the fallback when no Redis server answers). | `make_cache`; 11 test files | `SimCache` |
| `InMemoryCache.__init__` | *(no docstring)* | Python calls it | `fetch_odds.BettingProsOddsProvider._store` |
| `InMemoryCache.get` | *(no docstring)* | not traced (a built-in type has this name) | `fetch_odds.BettingProsOddsProvider._store` |
| `InMemoryCache.set` | *(no docstring)* | by name: `BatchRunner.run`, `BatchRunner.run_prop_set`, `RedisCache.set`, `state.RedisSimilarityCache.set_json`, `game_feed._league_game_payload`, `metrics` (module level), `metrics.metrics`, `metrics.record_sim_latency`, +5 more | `fetch_odds.BettingProsOddsProvider._store` |
| `InMemoryCache.clear` | *(no docstring)* | not traced (a built-in type has this name) | `fetch_odds.BettingProsOddsProvider._store` |
| `RedisCache` (class) | A Redis-backed TTL cache (the production backend). | `make_cache`; 1 test file | `SimCache` |
| `RedisCache.__init__` | *(no docstring)* | Python calls it | — |
| `RedisCache._k` | *(no docstring)* | `RedisCache.get`, `RedisCache.set` | — |
| `RedisCache.get` | *(no docstring)* | not traced (a built-in type has this name) | `RedisCache._k`, `cache_codec.decode` |
| `RedisCache.set` | *(no docstring)* | by name: `BatchRunner.run`, `BatchRunner.run_prop_set`, `state.RedisSimilarityCache.set_json`, `game_feed._league_game_payload`, `metrics` (module level), `metrics.metrics`, `metrics.record_sim_latency`, `slate._slate_schedule_payload`, +4 more | `RedisCache._k`, `cache_codec.encode` |
| `RedisCache.clear` | *(no docstring)* | not traced (a built-in type has this name) | — |
| `make_cache` | Choose a cache backend: Redis if reachable, else in-memory (never raises). | `BatchRunner.__init__`, `main.create_app`, `startup.build_sim_runner`; 4 test files | `InMemoryCache`, `RedisCache`, `SimCache` |
| `BatchResult` (class) | The runner's return: the summary and the run's provenance. | `BatchRunner.run`, `simulate_matchup.MatchupRun`, `simulate_matchup.run_matchup` | `summarize_runs.GameSimSummary` |
| `JobOutcome` (class) | A run job's return: the summary and the prop set of the games played, how many were played, and whether a cancel stopped it early. | `BatchRunner.run_job` | `prop_distributions.PropDistributionSet`, `summarize_runs.GameSimSummary` |
| `BatchRunner` (class) | Run N iterations of :func:`simulate_game` and aggregate them to a summary. | `BatchRunner.__enter__`, `startup.build_sim_runner`, `game._build_runner`, `simulate_matchup.run_matchup`, `simulate_matchup.run_matchup_props`, `simulate_matchup.simulate_matchup`; 15 test files | — |
| `BatchRunner.__init__` | *(no docstring)* | Python calls it; 1 test file | `SharedArrayDescriptor`, `SimCache`, `make_cache` |
| `BatchRunner.resolve_max_workers` | The worker count for this batch: the override, else :func:`default_max_workers`. | `BatchRunner.run`, `BatchRunner.run_job`, `BatchRunner.run_prop_set` | `default_max_workers` |
| `BatchRunner._cache_key` | Key the sim cache on (game spec + base seed + N). | `BatchRunner.run`, `sim_jobs.SimJobRegistry.submit` | `GameSpec`, `GameSpec.cache_key_fields` |
| `BatchRunner._prop_set_cache_key` | Key a prop set on the summary's inputs plus this process's token. | `BatchRunner.run_prop_set` | `GameSpec`, `GameSpec.cache_key_fields` |
| `BatchRunner._ensure_shared_published` | Publish the read-only arrays into shared memory ONCE (idempotent). | `BatchRunner._pool_kwargs`, `BatchRunner.shared_registry` | `SharedArrayDescriptor`, `publish_shared_arrays` |
| `BatchRunner._pool_kwargs` | Kwargs for the `ProcessPoolExecutor`: the shared-memory attach and the start method. | `BatchRunner._execute`, `BatchRunner._get_pool`, `BatchRunner.record_game` | `BatchRunner._ensure_shared_published`, `_pool_mp_context`, `_worker_init` |
| `BatchRunner._get_pool` | Return the warm :class:`ProcessPoolExecutor` for this run. | `BatchRunner._execute`, `BatchRunner.prewarm` | `BatchRunner._pool_kwargs` |
| `BatchRunner.prewarm` | Warm the sim machinery BEFORE the first request, so `/simulate` never pays the cold per-worker warm-up on the request path. | `main._background_prewarm` | `BatchRunner._get_pool`, `_prewarm_worker`, `default_max_workers`, `make_workers.warm_worker_cache` |
| `BatchRunner.shared_registry` | The published `{name: SharedArrayDescriptor}` registry (publishing it if not yet done), so a caller or a test can attach the segments. | registered by `@property` | `BatchRunner._ensure_shared_published`, `SharedArrayDescriptor` |
| `BatchRunner.close` | Shut the warm pool down and release the parent-owned shared segments. | by name: `BatchRunner.__exit__`, `unlink_shared_segments`, `auth.authenticate_websocket`, `bundle_watch.duckdb_writer_free`, `startup.close_resources`, `startup.open_read_only_pool`, `game._replay_call`, `historical_loader._fetch_final_games`, +79 more | `unlink_shared_segments` |
| `BatchRunner.__enter__` | *(no docstring)* | Python calls it | `BatchRunner` |
| `BatchRunner.__exit__` | *(no docstring)* | Python calls it | — |
| `BatchRunner.run` | Run the batch and return a :class:`BatchResult` (summary and provenance). | by name: `simulate_matchup.run_matchup`, `offline_draw_fit.run_settings` | `BatchResult`, `BatchRunner._cache_key`, `BatchRunner.resolve_max_workers`, `GameSpec`, `derive_seed`, `summarize_runs.GameSimSummary.from_results` |
| `BatchRunner.run_prop_set` | Run the batch and return every player's prop distributions. | `simulate_matchup.run_matchup_props` | `BatchRunner._prop_set_cache_key`, `BatchRunner.resolve_max_workers`, `GameSpec`, `derive_seed`, `prop_distributions.PropDistributionSet`, `prop_distributions.PropDistributionSet.from_results` |
| `BatchRunner.run_job` | Play a run job's games in chunks, with progress and cancel. | `sim_jobs.SimJobRegistry._play` | `BatchRunner.resolve_max_workers`, `GameSpec`, `JobOutcome`, `derive_seed`, `box_score.GameSimResult`, `prop_distributions.PropDistributionSet.from_results`, `summarize_runs.GameSimSummary.from_results` |
| `BatchRunner.record_game` | Record ONE game with its plays on the warm pool. | `sim_jobs.SimJobRegistry._play`, `game._persist_replay_artifacts`; 1 test file | `BatchRunner._pool_kwargs`, `GameSpec`, `default_max_workers`, `record_plays.record_spec` |
| `BatchRunner._execute` | Run the N games: in this process when `max_workers <= 1`, else pooled. | by name: `BatchRunner.run`, `BatchRunner.run_job`, `BatchRunner.run_prop_set`, `sim_jobs.SimJobRegistry._play`, `sim_jobs.SimJobRegistry._run`, `sim_jobs.SimJobRegistry.cancel`, `sim_jobs.SimJobRegistry.recover_orphans`; 1 test file | `BatchRunner._get_pool`, `BatchRunner._map_pool`, `BatchRunner._pool_kwargs`, `GameSpec`, `_run_one`, `box_score.GameSimResult` |
| `BatchRunner._map_pool` | Submit one `_run_one` per seed to `pool` and gather IN SEED ORDER. | `BatchRunner._execute` | `GameSpec`, `_run_one`, `box_score.GameSimResult` |
| `_inplay_model_for` | Scale the league in-play mix to a requested hit-on-contact share (`_hit_rate`), keeping the relative shape of hits and outs. | `rng_driven_machine_factory`; 2 test files | — |
| `rng_driven_machine_factory` | Build a no-DB :class:`StateMachine` over the synthetic league bundle. | 4 test files | `GameSpec`, `_inplay_model_for`, `synthetic_bundle.league_artifacts`, `sampler.FullPoolSampler`, `play_game.StateMachine` |

## `simulation/outputs/summarize_runs.py`

[Source](../../../simulation/outputs/summarize_runs.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ConfidenceInterval` (class) | A two-sided confidence interval around a point estimate. | `GameSimSummary`, `_ci_from_json`, `_ci_to_json`, `_mean_ci`, `_proportion_ci`, `prop_distributions.PropDistribution.mean_ci`, `win_probability.WinProbability`, `win_probability._smoothed_proportion_ci`; 7 test files | — |
| `ConfidenceInterval.half_width` | Half the interval width -- the +/- margin around the point estimate. | `summary.ConfidenceIntervalModel.from_dataclass` | — |
| `GameSimSummary` (class) | The aggregate of N per-game :class:`GameSimResult`s for one matchup. | `GameSimSummary.from_json`, `GameSimSummary.from_results`, `pricing._as_margin_array`, `pricing.run_line_bet_cover_prob`, `pricing.run_line_edge_report`, `pricing.spread_cover_prob`, `cache_codec.encode`, `win_probability.win_probability`, +2 more; 13 test files | `ConfidenceInterval` |
| `GameSimSummary.__getattr__` | Read `inning_grids` as None when its slot is unset. | Python calls it | — |
| `GameSimSummary.from_results` | Aggregate a list of per-game results into one :class:`GameSimSummary`. | `win_probability.win_probability`, `run_batch.BatchRunner.run`, `run_batch.BatchRunner.run_job`, `replay._score_one_game`; 7 test files | `GameSimSummary`, `_mean_ci`, `_proportion_ci`, `box_score.GameSimResult`, `linescore.Linescore.away_by_inning`, `linescore.Linescore.home_by_inning` |
| `GameSimSummary.to_json` | A JSON-ready dict of the summary: the form the Redis cache stores. | by name: `sim_jobs.SimJobRegistry._play`, `run_fit.main`, `cache_codec.encode`, `prop_validation.write_reliability_curve_to_calibration_report`, `validate_props.run` | `_ci_to_json` |
| `GameSimSummary.from_json` | The inverse of :meth:`to_json`. | `cache_codec.decode`; 2 test files | `GameSimSummary`, `_ci_from_json`, `_utc_from_iso` |
| `_ci_to_json` | One interval as the dict `to_jsonable` writes (no `half_width`). | `GameSimSummary.to_json` | `ConfidenceInterval`, `docs_function_index.Resolver.method` |
| `_ci_from_json` | The inverse of :func:`_ci_to_json`. | `GameSimSummary.from_json` | `ConfidenceInterval` |
| `_utc_from_iso` | Read ISO-8601 text; the reader takes a time with no zone as UTC. | `GameSimSummary.from_json` | — |
| `_proportion_ci` | The Wald (normal-approximation) interval on a proportion, clamped to [0, 1]. | `GameSimSummary.from_results` | `ConfidenceInterval` |
| `_mean_ci` | The Wald interval on a sample mean: xbar +/- z * (s / sqrt(n)), s = std(ddof=1). | `GameSimSummary.from_results` | `ConfidenceInterval` |

## `simulation/outputs/linescore.py`

[Source](../../../simulation/outputs/linescore.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_is_hit` | True when this play is a base hit (1B/2B/3B/HR). | `linescore_from_plays` | `game_state.PlayResult` |
| `InningLine` (class) | One inning of the linescore: the away (top) and home (bottom) run cells. | `Linescore`, `linescore_from_plays`; 2 test files | — |
| `InningLine.away_played` | Whether the top (away) half of this inning was played. | `game_card.InningLineModel.from_dataclass` | — |
| `InningLine.home_played` | Whether the bottom (home) half of this inning was played. | `game_card.InningLineModel.from_dataclass` | — |
| `Linescore` (class) | The full linescore: per-inning run grid + team R/H/E totals. | `linescore_from_plays`; 1 test file | `InningLine` |
| `Linescore.n_innings` | The innings on the grid: the last inning with a play. | `slate._schedule_card`, `game_card.LinescoreModel.from_dataclass` | — |
| `Linescore.away_by_inning` | The away (top) run cell per inning, in order (None == not played). | `game_card.LinescoreModel.from_dataclass`, `summarize_runs.GameSimSummary.from_results`, `replay._replay_game` | — |
| `Linescore.home_by_inning` | The home (bottom) run cell per inning, in order (None == not played). | `game_card.LinescoreModel.from_dataclass`, `summarize_runs.GameSimSummary.from_results`, `replay._replay_game` | — |
| `linescore_from_plays` | Derive a :class:`Linescore` from one game's ordered `PlayResult` stream. | `game._build_replay_artifacts`, `replay._replay_game`; 5 test files | `InningLine`, `Linescore`, `_is_hit`, `game_state.Half`, `game_state.PlayResult` |

## `simulation/outputs/pitcher_decisions.py`

[Source](../../../simulation/outputs/pitcher_decisions.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `PitcherDecisions` (class) | The win, the loss and the save of one game. | `decisions_from_plays`; 1 test file | — |
| `_defending_team` | The fielding team for `state`: HOME pitches in the TOP, AWAY in BOTTOM. | `_play_side_and_pitcher` | `game_state.GameState`, `game_state.Half`, `game_state.Team` |
| `_play_side_and_pitcher` | The fielding side and the pitcher of one play, and whether the play named them. | `_side_pitcher_outs`, `decisions_from_plays` | `_defending_team`, `game_state.GameState`, `game_state.PlayResult`, `game_state.Team` |
| `_side_pitcher_outs` | Each pitcher's outs for one side, and the order the pitchers first appear. | `decisions_from_plays`; 1 test file | `_play_side_and_pitcher`, `game_state.PlayResult`, `game_state.Team` |
| `decisions_from_plays` | Derive (winning, losing, save) pitchers from an ordered play stream. | `game._build_replay_artifacts`; 4 test files | `PitcherDecisions`, `_play_side_and_pitcher`, `_side_pitcher_outs`, `game_state.GameState`, `game_state.PlayResult`, `game_state.Team` |

## `simulation/outputs/prop_distributions.py`

[Source](../../../simulation/outputs/prop_distributions.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_total_bases` | True total bases from the (h, b2, b3, hr) fields. | `prop_distributions` (module level); 2 test files | `box_score.PlayerStatLine` |
| `_singles` | Singles from the (h, b2, b3, hr) fields. | `prop_distributions` (module level) | `box_score.PlayerStatLine` |
| `_hits_runs_rbi` | Hits + runs + RBI for ONE game. | `prop_distributions` (module level) | `box_score.PlayerStatLine` |
| `PropDistribution` (class) | The full integer-support PMF of one prop for one player over N iterations. | `PropDistribution.from_samples`, `PropDistributionSet`, `PropDistributionSet.from_boxscores`, `PropDistributionSet.from_json`, `PropDistributionSet.get`, `pricing.prop_edge_report`, `prop_validation.build_validation_report`, `prop_validation.pit_values`, +2 more; 4 test files | — |
| `PropDistribution.pmf` | The PMF as a plain `{value: probability}` dict (probabilities sum to 1). | `game.get_player_prop_edge` | — |
| `PropDistribution.prob` | `P(X == value)` -- 0.0 for a value that never occurred (zero-safe). | `PropDistribution.p_push`, `prop_validation.pit_values` | — |
| `PropDistribution.p_at_least` | `P(X >= line)` -- the inclusive over. | none found | — |
| `PropDistribution.p_at_most` | `P(X <= line)` -- the inclusive under. | none found | — |
| `PropDistribution.p_greater` | `P(X > line)` -- the strict over. | `PropDistribution.p_over` | — |
| `PropDistribution.p_less` | `P(X < line)` -- the strict under. | `PropDistribution.p_under`, `prop_validation.pit_values` | — |
| `PropDistribution.p_push` | `P(X == line)` -- the push probability. | `game.get_player_prop_edge` | `PropDistribution.prob` |
| `PropDistribution.p_over` | Betting OVER at `line` (the sportsbook convention). | `game.get_player_prop_edge`, `pricing.prop_edge_report`, `prop_validation.validate_prop_over_under` | `PropDistribution.p_greater` |
| `PropDistribution.p_under` | Betting UNDER at `line` (the sportsbook convention; see :meth:`p_over`). | `game.get_player_prop_edge`, `pricing.prop_edge_report` | `PropDistribution.p_less` |
| `PropDistribution.mean_ci` | The normal-approximation (Wald) confidence interval on the prop's sample mean. | none found | `summarize_runs.ConfidenceInterval` |
| `PropDistribution.from_samples` | Build a PMF from the per-iteration integer `samples` for one prop. | `PropDistributionSet.from_boxscores`; 7 test files | `PropDistribution` |
| `PropDistributionSet` (class) | All prop PMFs for all players over one Monte-Carlo run. | `PropDistributionSet.from_boxscores`, `PropDistributionSet.from_json`, `PropDistributionSet.from_results`, `game_runs._stored_prop_set`, `cache_codec.encode`, `run_batch.BatchRunner.run_prop_set`, `run_batch.JobOutcome`, `simulate_matchup.run_matchup_props`, +1 more; 6 test files | `PropDistribution` |
| `PropDistributionSet.get` | Look up a player's props (or one prop), `None` if absent. | not traced (a built-in type has this name) | `PropDistribution` |
| `PropDistributionSet.player_ids` | All player ids with at least one prop PMF, ascending. | none found | — |
| `PropDistributionSet.__contains__` | *(no docstring)* | Python calls it | — |
| `PropDistributionSet.to_json` | A JSON-ready dict of the whole set (a stored run row's `prop_set`). | by name: `sim_jobs.SimJobRegistry._play`, `run_fit.main`, `cache_codec.encode`, `prop_validation.write_reliability_curve_to_calibration_report`, `validate_props.run` | — |
| `PropDistributionSet.from_json` | The inverse of :meth:`to_json`. | `game_runs._stored_prop_set`, `cache_codec.decode`; 1 test file | `PropDistribution`, `PropDistributionSet` |
| `PropDistributionSet.from_boxscores` | Build the full prop-PMF set from the N per-game :class:`BoxScore`s. | `PropDistributionSet.from_results`; 7 test files | `PropDistribution`, `PropDistribution.from_samples`, `PropDistributionSet`, `box_score.BoxScore`, `box_score.PlayerStatLine` |
| `PropDistributionSet.from_results` | Build the prop-PMF set from N :class:`GameSimResult`s (each `.boxscore`). | `run_batch.BatchRunner.run_job`, `run_batch.BatchRunner.run_prop_set`, `replay._score_one_game`, `validate_props.run`; 2 test files | `PropDistributionSet`, `PropDistributionSet.from_boxscores`, `box_score.BoxScore`, `box_score.GameSimResult` |

## `simulation/outputs/game_market_prices.py`

[Source](../../../simulation/outputs/game_market_prices.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_segment_runs` | Runs in the first `through` innings of one team's cells (`None` = all). | `SegmentRuns.from_inning_grids` | — |
| `_first_to_score` | Which team scored first: the innings are walked in order, top half then bottom half, and the first half-inning with a run decides. | `SegmentRuns.from_inning_grids` | — |
| `SegmentRuns` (class) | Per-iteration run totals for every segment a game market settles on. | `SegmentRuns.from_inning_grids`, `SegmentRuns.from_official_grid`, `cover_probabilities`, `market_outcome`, `market_probability`, `segment_runs_from_summary`, `side_probabilities`, `total_probabilities`, +2 more; 2 test files | — |
| `SegmentRuns.from_inning_grids` | Build from `(home_cells, away_cells)` per iteration — one run count per inning for each team, `None` for an unplayed half. | `SegmentRuns.from_official_grid`, `segment_runs_from_summary`, `replay._score_one_game`; 3 test files | `SegmentRuns`, `_first_to_score`, `_segment_runs` |
| `SegmentRuns.from_official_grid` | Build a one-iteration `SegmentRuns` from the official `raw.games.inning_scores` grid (`{"home": [...], "away": [...]}`) — the REAL outcome the accuracy comparison grades a market against. | `betting._actual_result`, `grading.score_segment_market_accuracy`; 2 test files | `SegmentRuns`, `SegmentRuns.from_inning_grids` |
| `SegmentRuns.team_runs` | The per-iteration runs of `side` (`home` / `away`) over `segment` (`game` / `f1` / `f5`). | `SegmentRuns.market_samples`, `SegmentRuns.segment_margin`, `SegmentRuns.segment_total` | — |
| `SegmentRuns.segment_total` | *(no docstring)* | `SegmentRuns.market_samples` | `SegmentRuns.team_runs` |
| `SegmentRuns.segment_margin` | Home runs minus away runs over `segment`. | `cover_probabilities`, `market_outcome`, `side_probabilities`, `betting._grade`, `betting_pricing._price_segment_market` | `SegmentRuns.team_runs` |
| `SegmentRuns.market_samples` | The per-iteration number a total-kind market settles on: the segment total, or one side's segment runs for a team total. | `market_outcome`, `total_probabilities`, `betting_pricing._price_segment_market` | `SegmentRuns.segment_total`, `SegmentRuns.team_runs` |
| `_market_kind` | *(no docstring)* | `cover_probabilities`, `market_outcome`, `market_probability`, `side_probabilities`, `total_probabilities` | — |
| `total_probabilities` | `(p_over, p_under, p_push)` for a total-kind market at `line`. | `market_probability`; 1 test file | `SegmentRuns`, `SegmentRuns.market_samples`, `_market_kind` |
| `side_probabilities` | `(p_home, p_away, p_draw)` for a moneyline-kind, three-way, or first-to-score market over its segment. | `market_probability`, `betting_pricing._price_segment_market`; 2 test files | `SegmentRuns`, `SegmentRuns.segment_margin`, `_market_kind` |
| `cover_probabilities` | `(p_home_covers, p_away_covers, p_push)` for a run-line-kind market at the HOME spread over its segment. | `market_probability`; 1 test file | `SegmentRuns`, `SegmentRuns.segment_margin`, `_market_kind` |
| `_run_line_side` | *(no docstring)* | `market_outcome`, `market_probability` | — |
| `market_probability` | The simulator's probability of the FIXED reference side of a market — the number the accuracy comparison pairs against the closing line. | `grading.score_segment_market_accuracy`; 1 test file | `SegmentRuns`, `_market_kind`, `_run_line_side`, `cover_probabilities`, `side_probabilities`, `total_probabilities` |
| `market_outcome` | The 0/1 outcome of the FIXED reference side on the REAL result (a one-iteration `SegmentRuns` from the official grid), or `None` on a push — the label the accuracy comparison scores against. | `betting._grade`, `grading.score_segment_market_accuracy`; 1 test file | `SegmentRuns`, `SegmentRuns.market_samples`, `SegmentRuns.segment_margin`, `_market_kind`, `_run_line_side` |
| `segment_runs_from_summary` | The `SegmentRuns` of a `GameSimSummary`, or None when it has no grid. | `betting_pricing._build_edge_reports`; 1 test file | `SegmentRuns`, `SegmentRuns.from_inning_grids` |

## `simulation/outputs/win_probability.py`

[Source](../../../simulation/outputs/win_probability.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `TieHandling` (class) | How a simulated tie (the loop's max-innings guard) is folded into the two-class home/away win probability. | `WinProbability`, `win_probability`; 3 test files | — |
| `CalibrationMap` (class) | A monotone p -&gt; p calibration map (the seam for a fitted reliability curve). | `win_probability` (module level), `CalibrationMap.from_report`, `win_probability`; 2 test files | — |
| `CalibrationMap.apply` | Apply the map to `p` and clamp the result to [0, 1]. | by name: `win_probability`, `manager_probe.run` | — |
| `CalibrationMap.from_report` | Build a :class:`CalibrationMap` from a `CalibrationReport`. | `startup.load_calibration`, `accuracy_comparison.run`, `replay._worker_lazy_init`; 2 test files | `CalibrationMap` |
| `WinProbability` (class) | A calibrated home/away win probability for one simulated matchup. | `win_probability`, `betting._summary_and_winprob`, `betting_pricing._build_edge_reports`, `betting_pricing._priced_edge_reports`, `pricing.moneyline_edge_report`; 3 test files | `TieHandling`, `summarize_runs.ConfidenceInterval` |
| `win_probability` | Turn a sim run into a calibrated home/away win probability. | `betting._summary_and_winprob`, `replay._score_one_game`, `validate_props.run`; 3 test files | `CalibrationMap`, `TieHandling`, `WinProbability`, `_smoothed_proportion_ci`, `box_score.GameSimResult`, `summarize_runs.GameSimSummary`, `summarize_runs.GameSimSummary.from_results` |
| `_smoothed_proportion_ci` | Wald (normal-approximation) CI on the home-win proportion `p`. | `win_probability` | `summarize_runs.ConfidenceInterval` |

## `simulation/what_if.py`

[Source](../../../simulation/what_if.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `IllegalChange` (class) | A managerial change the rules (or the roster) do not allow. | `apply_changes`, `game.start_what_if`; 1 test file | — |
| `_other` | *(no docstring)* | `apply_changes` | — |
| `apply_changes` | A new start state with `changes` applied (see the module docstring). | `game.start_what_if`; 1 test file | `IllegalChange`, `_other` |
| `describe_changes` | One plain line per move ("Pinch-hit: J. | `game.start_what_if`; 1 test file | — |

## `simulation/outputs/record_plays.py`

[Source](../../../simulation/outputs/record_plays.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_snapshot_next_state` | Freeze the play's committed state with a deep copy. | `RecordingMachine.step_pitch`, `RecordingStateMachine.step_pitch` | `game_state.PlayResult` |
| `RecordingMachine` (class) | A non-invasive recording wrapper around any built `StateMachine`. | `RecordingMachine.__setattr__`, `record_game`; 4 test files | — |
| `RecordingMachine.__init__` | *(no docstring)* | Python calls it | `play_game.StateMachine` |
| `RecordingMachine.step_pitch` | Delegate one pitch to the wrapped machine, recording its result. | by name: `RecordingStateMachine.step_pitch`, `trace_game.main`, `play_game.simulate_game` | `_snapshot_next_state`, `game_state.PlayResult`, `field_snapshots.PitchContext.from_state` |
| `RecordingMachine.__getattr__` | *(no docstring)* | Python calls it | — |
| `RecordingMachine.__setattr__` | *(no docstring)* | Python calls it | `RecordingMachine` |
| `RecordingStateMachine` (class) | A `StateMachine` subclass that records every pitch it steps. | `record_game`; 1 test file | `play_game.StateMachine` |
| `RecordingStateMachine.__init__` | *(no docstring)* | Python calls it | `game_state.PlayResult`, `field_snapshots.PitchContext` |
| `RecordingStateMachine.step_pitch` | *(no docstring)* | by name: `RecordingMachine.step_pitch`, `trace_game.main`, `play_game.simulate_game` | `_snapshot_next_state`, `game_state.PlayResult`, `field_snapshots.PitchContext.from_state` |
| `RecordedGame` (class) | One recorded game: the result, its plays, and the state before each play. | `record_game`, `record_spec`, `game._build_replay_artifacts`; 1 test file | `box_score.GameSimResult`, `game_state.PlayResult`, `field_snapshots.PitchContext` |
| `record_game_plays` | Simulate ONE game and return `(GameSimResult, ordered list[PlayResult])`. | `replay._replay_game`, `validate_props._collect_game_results`; 6 test files | `record_game`, `box_score.GameSimResult`, `game_state.PlayResult` |
| `record_game` | Simulate ONE game and return it as a :class:`RecordedGame`. | `record_game_plays`, `record_spec`, `behaviour_fingerprint._run_games`; 2 test files | `RecordedGame`, `RecordingMachine`, `RecordingStateMachine`, `play_game.simulate_game`, `run_batch.GameSpec`, `run_batch._resolve_dotted` |
| `record_spec` | :func:`record_game` for a :class:`GameSpec`: the worker pool's unit of work. | `run_batch.BatchRunner.record_game` | `RecordedGame`, `record_game`, `run_batch.GameSpec` |

## `simulation/outputs/field_snapshots.py`

[Source](../../../simulation/outputs/field_snapshots.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_label_for` | Resolve a display label for a player id (None for an empty slot). | `PlayerRef.of` | — |
| `PlayerRef` (class) | A player reference: the loop's integer id + an optional display label. | `FieldSnapshot`, `FieldSnapshot.from_game_state`, `PlayerRef.of`, `game._player_ref_from_jsonable`; 1 test file | — |
| `PlayerRef.of` | Build a PlayerRef for player_id (or None if the slot is empty). | `FieldSnapshot.from_game_state`; 1 test file | `PlayerRef`, `_label_for` |
| `FieldSnapshot` (class) | The state of the field graphic: the defense, the batter, the runners, and the count, outs, inning, half and score. | `FieldSnapshot.from_game_state`, `StateAtPitch`, `game._state_at_pitch_model_from_snapshot`; 1 test file | `PlayerRef` |
| `FieldSnapshot.occupied_bases` | The occupied base labels, 1B-&gt;3B order. | `FieldSnapshot.runners_on`, `snapshots.FieldSnapshotModel.from_dataclass` | — |
| `FieldSnapshot.runners_on` | How many runners are on base (0-3). | `snapshots.FieldSnapshotModel.from_dataclass` | `FieldSnapshot.occupied_bases` |
| `FieldSnapshot.from_game_state` | Build a FieldSnapshot from a live GameState. | `StateAtPitch.from_game_state`; 3 test files | `FieldSnapshot`, `PlayerRef`, `PlayerRef.of`, `game_state.GameState`, `game_state.Half` |
| `PitchContext` (class) | The game state just before one pitch. | `PitchContext.from_state`, `PlayByPlay.from_play_results`, `PlayByPlayEntry.from_play_result`, `record_plays.RecordedGame`, `record_plays.RecordingStateMachine.__init__`; 3 test files | — |
| `PitchContext.from_state` | Read the context off a live :class:`GameState`. | `record_plays.RecordingMachine.step_pitch`, `record_plays.RecordingStateMachine.step_pitch` | `PitchContext`, `game_state.GameState`, `game_state.Half` |
| `PlayByPlayEntry` (class) | One pitch in the play-by-play scroll (GET .../plays), pitch-level. | `PlayByPlay`, `PlayByPlay.from_play_results`, `PlayByPlay.pitches_for_at_bat`, `PlayByPlay.plate_appearances`, `PlayByPlayEntry.from_play_result`, `game.get_game_plays`; 1 test file | — |
| `PlayByPlayEntry.from_play_result` | Build one entry from a PlayResult and its position indices. | `PlayByPlay.from_play_results` | `PitchContext`, `PlayByPlayEntry`, `game_state.PlayResult` |
| `PlayByPlay` (class) | The GET /api/games/{game_pk}/plays collection: one entry per pitch. | `PlayByPlay.from_play_results`, `game.ReplayArtifacts`, `game.get_game_plays` | `PlayByPlayEntry` |
| `PlayByPlay.n_pitches` | The pitches in the play-by-play (thrown pitches only: a no-pitch result makes no entry). | `snapshots.PlayByPlayModel.from_dataclass`, `fatigue_probe.Rec.__init__`, `fatigue_probe.Rec.to_jsonable`, `fatigue_probe.install`, `fatigue_probe.run`, `manager_probe.Rec.to_jsonable`, `manager_probe.install`, `manager_probe.run`, +2 more | — |
| `PlayByPlay.n_plate_appearances` | The plate appearances: the count of terminal pitches. | `snapshots.PlayByPlayModel.from_dataclass` | — |
| `PlayByPlay.pitches_for_at_bat` | All pitch entries belonging to plate-appearance at_bat (ordered). | none found | `PlayByPlayEntry` |
| `PlayByPlay.plate_appearances` | The entries grouped into PAs (one inner list per at_bat, ordered). | registered by `@property` | `PlayByPlayEntry` |
| `PlayByPlay.from_play_results` | Build a PlayByPlay from a flat, ordered sequence of pitches. | `game._build_replay_artifacts`; 6 test files | `PitchContext`, `PlayByPlay`, `PlayByPlayEntry`, `PlayByPlayEntry.from_play_result`, `game_state.PlayResult` |
| `thrown_pitches` | The results that hold a thrown pitch, in order. | `game._build_replay_artifacts`; 2 test files | `game_state.PlayResult` |
| `StateAtPitch` (class) | The GET /api/games/{game_pk}/state/{at_bat}/{pitch} contract. | `StateAtPitch.from_game_state`, `game._state_at_pitch_model_from_snapshot` | `FieldSnapshot` |
| `StateAtPitch.from_game_state` | Build a StateAtPitch from the GameState as of (at_bat, pitch). | `game._build_replay_artifacts`; 4 test files | `FieldSnapshot.from_game_state`, `StateAtPitch`, `game_state.GameState` |
| `MetricDelta` (class) | One baseline-vs-override metric: the baseline, the override and the delta. | `OverrideDelta`, `OverrideDelta.from_summaries` | — |
| `MetricDelta.delta` | override - baseline (positive == the override raised the metric). | registered by `@property` | — |
| `OverrideDelta` (class) | The POST .../simulate/with_override baseline-vs-override comparison. | `OverrideDelta.from_summaries` | `MetricDelta` |
| `OverrideDelta.delta` | The override - baseline delta for metric (KeyError if absent). | by name: `OverrideDelta.home_win_pct_delta`, `snapshots.MetricDeltaModel.from_dataclass` | — |
| `OverrideDelta.home_win_pct_delta` | The change in P(home win) from the override. | registered by `@property` | — |
| `OverrideDelta.from_summaries` | Build an OverrideDelta from two summaries. | `game.simulate_with_override_endpoint`; 2 test files | `MetricDelta`, `OverrideDelta` |

## `simulation/outputs/cache_codec.py`

[Source](../../../simulation/outputs/cache_codec.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `encode` | Write `value` as the JSON text of a typed envelope. | `run_batch.RedisCache.set`; 1 test file | `prop_distributions.PropDistributionSet`, `summarize_runs.GameSimSummary` |
| `decode` | Read one stored value, or None when the text is not a valid envelope. | `run_batch.RedisCache.get`; 1 test file | `prop_distributions.PropDistributionSet.from_json`, `summarize_runs.GameSimSummary.from_json` |

## `db/sim_store.py`

[Source](../../../db/sim_store.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_normalize_play_row` | Coerce one play-entry mapping into a complete, typed row dict. | `store_play_stream` | `_fill_context`, `convert_values.to_float` |
| `_fill_context` | Copy the pitch-context fields onto `row`, each nullable and cast. | `_normalize_play_row`, `load_play_stream` | `convert_values.int_or_none` |
| `_insert_rows` | Insert `params` with a few multi-row INSERTs. | `store_play_stream`, `store_state_snapshots` | — |
| `store_sim_run` | Persist one Monte-Carlo run's summary; return its new `run_id`. | `game._store_history_run`; 1 test file | — |
| `load_latest_sim_run` | Load the most-recent finished run of the game's own simulation (None if the game has none). | `slate.get_game_status_card`; 1 test file | `_sim_run_row_to_dict` |
| `load_sim_run` | Load a specific run by `run_id` (None if absent). | 1 test file | `_sim_run_row_to_dict` |
| `list_sim_runs` | The last `limit` runs for `game_pk`, newest first (sim history). | 1 test file | `_sim_run_row_to_dict` |
| `load_live_game_state` | Load the live game state for `game_pk` (`None` if not live or absent). | `game_feed.get_live_game_state` | `_live_state_row_to_dict` |
| `_live_state_row_to_dict` | Map a `sim.lineup_state` row to the public dict, parsing the JSONB blob. | `load_live_game_state` | — |
| `_sim_run_row_to_dict` | Map a `sim.sim_runs` row to the public dict, parsing the JSONB summary. | `list_sim_runs`, `load_latest_sim_run`, `load_sim_run` | — |
| `store_play_stream` | Persist an ordered pitch stream for `(game_pk, run_id)`. | `game._store_replay_run`; 2 test files | `_insert_rows`, `_normalize_play_row` |
| `load_play_stream` | Load a pitch stream for `game_pk`, ordered by `sequence` ascending. | `game._read_newest_plays`; 3 test files | `_fill_context`, `convert_values.to_float` |
| `store_state_snapshots` | Persist one per-pitch state-snapshot stream for `(game_pk, run_id)`. | `game._store_replay_run`; 2 test files | `_insert_rows` |
| `_state_row_to_dict` | Map a `sim.state_snapshots` SELECT row to the parsed snapshot dict. | `load_state_at`, `load_state_snapshots` | — |
| `load_state_at` | Load the state snapshot for `(game_pk, at_bat, pitch)` (None if absent). | `game._read_newest_state`; 1 test file | `_state_row_to_dict` |
| `load_state_snapshots` | Load the whole ordered state-snapshot stream for `game_pk`. | 1 test file | `_state_row_to_dict` |
| `store_game_card` | Persist one game's derived loop card (linescore + decisions) for a run. | `game._store_replay_run`; 2 test files | — |
| `_game_card_row_to_dict` | Map a `sim.game_cards` SELECT row to the parsed card dict. | `load_game_card` | — |
| `load_game_card` | Load the game card for `game_pk` (None if none has been persisted). | `game._load_game_card_or_error`, `game._read_newest_plays`; 1 test file | `_game_card_row_to_dict` |
| `_replay_migrations_dir` | *(no docstring)* | `ensure_replay_schema` | — |
| `ensure_replay_schema` | Create the replay tables on `con` (idempotent). | `open_replay_store`; 4 test files | `_replay_migrations_dir` |
| `open_replay_store` | Open the replay file writable at `path` and ensure its schema. | `main.lifespan`; 1 test file | `ensure_replay_schema` |
| `next_replay_run_id` | The next run id in the replay file: one above every stored run, any game. | `game._store_replay_run` | — |
| `latest_replay_run_id` | The newest run stored for `game_pk` whose game card exists, or None. | `game._read_newest_state`; 1 test file | — |
| `prune_replay_runs` | Delete all but the `keep` newest runs of `game_pk`; return how many went. | `game._store_replay_run`; 1 test file | — |
