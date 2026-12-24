# Function index: 1. The game's vocabulary

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-1) says what this stage is.

## `simulation/game_state.py`

[Source](../../../simulation/game_state.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `Half` (class) | Which half of the inning is in play. | `GameState`, `GameState.defense`, `GameState.offense`, `play_game.StateMachine._change_pitcher`, `play_game.StateMachine.advance_half_inning`, `play_game._game_over_after_half`, `play_game._is_walkoff_live`, `play_game.simulate_game`, +8 more; 36 test files | — |
| `Team` (class) | The two sides. | `GameState.add_runs`, `GameState.defense`, `GameState.offense`, `GameState.score_diff`, `PlayResult`, `manager_probe.install`, `manager_probe.run`, `box_score.GameSimResult.winner`, +21 more; 21 test files | — |
| `Bases` (class) | The runners on base, by player id. | `Bases.assert_transition`, `GameState`, `play_game.StateMachine._check_bases`, `play_game.StateMachine._commit_run_delta`, `play_game.StateMachine._resolve_in_play_transition`, `play_game.StateMachine._run_advancement_draws`, `play_game.StateMachine._snapshot_bases`; 28 test files | — |
| `Bases.runners_state` | The 3-bit base-occupancy bitmask (the RE24 encoding of `run_value`). | registered by `@property` | — |
| `Bases.occupancy` | `(on_1B, on_2B, on_3B)`: whether each base holds a runner. | `Bases.count_on_base` | — |
| `Bases.count_on_base` | How many runners are currently on base (0-3). | `Bases.assert_transition` | `Bases.occupancy` |
| `Bases.clear` | Empty all bases (at the end of a half-inning). | not traced (a built-in type has this name) | — |
| `Bases.runner_ids` | The ids of the runners on base, in base order. | `Bases.assert_transition` | — |
| `Bases.assert_runner_set_legal` | Assert that `runner_ids` is a legal set of runners on base. | `Bases.assert_consistent`; 1 test file | — |
| `Bases.assert_consistent` | Assert the base state itself is legal. | `Bases.assert_transition`, `GameState.assert_invariants`, `play_game.StateMachine._check_bases`, `play_game._place_ghost_runner` | `Bases.assert_runner_set_legal` |
| `Bases.assert_transition` | Assert one play conserves the bodies on the field. | `play_game.StateMachine._commit_run_delta` | `Bases`, `Bases.assert_consistent`, `Bases.count_on_base`, `Bases.runner_ids` |
| `ManagerContext` (class) | The manager's context on the state: the leverage, the pens and the walk signal. | `GameState`; 1 test file | — |
| `GameState` (class) | The mutable state of one simulated game; the loop reads it and commits each play. | `PlayResult`, `box_score.GameSimResult`, `play_game.StateMachine._accumulate_pa`, `play_game.StateMachine._advance_batting_order`, `play_game.StateMachine._change_pitcher`, `play_game.StateMachine._clear_base`, `play_game.StateMachine._commit_run_delta`, `play_game.StateMachine._current_batter_id`, +51 more; 65 test files | `Bases`, `Half`, `ManagerContext` |
| `GameState.offense` | The batting team (AWAY in the top, HOME in the bottom). | `GameState.add_runs`, `GameState.score_diff`, `play_game.StateMachine._advance_batting_order`, `play_game.StateMachine._current_batter_id`, `play_game.StateMachine._full_pool_fielding`, `play_game.StateMachine._full_pool_outcome`, `play_game.StateMachine._running_game_keys`, `play_game.StateMachine._set_half_matchup`, +3 more | `Half`, `Team` |
| `GameState.defense` | The fielding team. | `manager_probe.install`, `play_game.StateMachine._full_pool_fielding`, `play_game.StateMachine._issue_intentional_walk`, `play_game.StateMachine._live_fielder_at_drawn_position`, `play_game.StateMachine._pick_reliever`, `play_game.StateMachine._pitching_change_by_draw`, `play_game.StateMachine.step_pitch` | `Half`, `Team` |
| `GameState.score_diff` | Offense score minus defense score. | `play_game.StateMachine._pickoff_before_the_pitch`, `play_game.StateMachine._steal_opportunity_draw`, `play_game.StateMachine.compute_leverage` | `GameState.offense`, `Team` |
| `GameState.runners_state` | The base-occupancy bitmask (the RE24 encoding of `run_value`). | registered by `@property` | — |
| `GameState.sampler_prefilter` | The `(pitcher_id, bat_hand, season)` matchup tuple. | none found | — |
| `GameState.bat_hand_for` | The batter's hand for this plate appearance: the draws' hand filter. | `manager_probe.install`, `play_game.StateMachine._advance_batting_order`, `play_game.StateMachine._set_half_matchup`, `play_game.simulate_game`, `start_from_play.apply_start_state` | — |
| `GameState.reset_count` | Zero the ball/strike count (a new plate appearance). | `play_game.StateMachine._end_of_pa`, `play_game.StateMachine.advance_half_inning` | — |
| `GameState.reset_outs` | Zero outs (a new half-inning). | `play_game.StateMachine.advance_half_inning` | — |
| `GameState.add_ball` | Increment the ball count. | none found | — |
| `GameState.add_strike` | Increment the strike count. | none found | — |
| `GameState.record_out` | Record `n` outs. | `play_game.StateMachine._record_outs` | — |
| `GameState.add_runs` | Credit `runs` to a team (the current offense by default). | `play_game.StateMachine._commit_run_delta` | `GameState.offense`, `Team` |
| `GameState.is_half_inning_over` | True once `outs` reaches 3. | `play_game.StateMachine._end_of_pa`, `play_game.StateMachine.step_pitch` | — |
| `GameState.assert_count_valid` | Lightweight count invariants. | `GameState.assert_invariants`, `play_game.StateMachine.step_pitch` | — |
| `GameState.assert_outs_valid` | Lightweight outs invariant. | `GameState.assert_invariants`, `play_game.StateMachine._record_outs`, `play_game.StateMachine.advance_half_inning` | — |
| `GameState.assert_score_valid` | Assert both scores are non-negative. | `GameState.assert_invariants`, `play_game.StateMachine._commit_run_delta` | — |
| `GameState.assert_invariants` | Run every committed-state invariant together. | `play_game.StateMachine._end_of_pa`, `play_game.StateMachine.advance_half_inning`, `play_game.StateMachine.step_pitch`, `play_game.simulate_game` | `Bases.assert_consistent`, `GameState.assert_count_valid`, `GameState.assert_outs_valid`, `GameState.assert_score_valid` |
| `PlayResult` (class) | The result of one pitch, with the plate-appearance event when the pitch ends one. | `play_game.StateMachine._accumulate_pa`, `play_game.StateMachine._commit_run_delta`, `play_game.StateMachine._dropped_third_strike`, `play_game.StateMachine._end_of_pa`, `play_game.StateMachine._force_on_reach`, `play_game.StateMachine._issue_intentional_walk`, `play_game.StateMachine._pickoff_before_the_pitch`, `play_game.StateMachine._resolve_got_away_advance`, +22 more; 19 test files | `GameState`, `Team` |
| `PlayResult.no_pitch` | True when no pitch was thrown on this result (see NO_PITCH). | `play_game.simulate_game` | — |

## `simulation/game/values.py`

[Source](../../../simulation/game/values.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `spawn_rng_streams` | `n` independent generators from one per-game seed. | `play_game.simulate_game`; 1 test file | — |
| `times_through_order` | How many times through the batting order a pitcher is. | `fatigue_probe.install`, `manager_probe.install`, `play_game.StateMachine._full_pool_outcome`; 1 test file | — |
| `_venue_of` | The live venue id `GameState.park` carries (a digit string), or None. | `play_game.StateMachine._full_pool_fielding`; 1 test file | — |
| `FieldingSignal` (class) | One drawn batted ball: the row of the batted-ball pool that IS the play. | `play_game.StateMachine._full_pool_fielding`, `play_game.StateMachine._resolve_in_play_transition`, `play_game.StateMachine._run_advancement_draws`; 2 test files | — |
| `StealResolution` (class) | One staged steal attempt or pickoff, resolved on the pitch. | `play_game.StateMachine.__init__`, `play_game.StateMachine._pickoff_before_the_pitch`, `play_game.StateMachine._resolve_pickoff`, `play_game.StateMachine._steal_opportunity_draw`, `play_game.StateMachine.stage_steal`; 6 test files | — |
| `RunningGameTally` (class) | What the running game's paths did in one machine's games. | `play_game.StateMachine.__init__` | — |
| `CountAdvance` (class) | The result of advancing the count by one pitch outcome. | `advance_count`; 1 test file | — |
| `advance_count` | Advance a `(balls, strikes)` count by one `pitch_outcome`. | `play_game.StateMachine.step_pitch`; 4 test files | `CountAdvance` |

## `simulation/vocabulary.py`

[Source](../../../simulation/vocabulary.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `resolve_event_to_canonical` | Map any Statcast `events` string (or a canonical key) to its canonical outcome key. | `play_game.StateMachine._accumulate_pa`, `run_value.resolve_runs`; 2 test files | — |

## `simulation/flags.py`

[Source](../../../simulation/flags.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `FlagValueError` (class) | An on/off flag holds a value that is neither on nor off. | `read_bool`; 1 test file | — |
| `Flag` (class) | One environment flag: what it is called, what it holds, and who owns it. | `flags` (module level), `_f`, `_spec` | — |
| `_f` | *(no docstring)* | `flags` (module level) | `Flag` |
| `is_registered` | Whether `name` is a registered flag or an actor power. | `selection._flag_as_set`; 2 test files | — |
| `_spec` | *(no docstring)* | `read_bool`, `read_float`, `read_int`, `read_str` | `Flag` |
| `_raw` | *(no docstring)* | `read_bool`, `read_float`, `read_int`, `read_str` | — |
| `read_bool` | The on/off flag `name`; unset reads as its default. | `bundle_watch.restart_enabled`, `play_game.StateMachine.__init__`, `make_workers._build_full_pool_sampler`, `make_workers._manager_draw_enabled`, `make_workers._manager_enabled`, `make_workers.apply_fielding_env`, `make_workers.apply_result_split_env`, `make_workers.apply_running_game_env`; 1 test file | `FlagValueError`, `_raw`, `_spec` |
| `read_float` | The number flag `name`; unset or unparsable reads as its default. | `state._boot_lock_wait_s`, `make_workers._build_full_pool_sampler`, `make_workers.apply_fielding_env`, `make_workers.apply_manager_env`, `make_workers.apply_result_split_env`, `make_workers.apply_sit_sigma_env`; 1 test file | `_raw`, `_spec` |
| `read_int` | The whole-number flag `name`; unset or unparsable reads as its default. | `sim_jobs.max_concurrent`, `startup.build_sim_runner`, `make_workers._build_full_pool_sampler`, `make_workers.apply_fielding_env`, `make_workers.apply_manager_env`, `run_batch` (module level); 1 test file | `_raw`, `_spec` |
| `read_str` | The text flag `name` as set (not trimmed); unset reads as its default. | `run_batch` (module level), `resolve_lineup.bullpen_source_enabled`, `simulate_matchup.machine_factory_ref`, `replay` (module level); 1 test file | `_raw`, `_spec` |
| `actor_power_overrides` | The actor powers the environment sets, keyed by actor. | `make_workers.apply_actor_matrix_env`; 1 test file | — |
