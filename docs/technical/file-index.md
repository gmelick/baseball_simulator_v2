<!-- file-index-key: cf9016906744493b -->
# File index

Every source and config file in the repository, in the order of the [code review path](code-review-path.md). Data files (test fixtures, script inputs, logos, fonts) and the documents are not listed.

- `scripts/docs_file_index.py` writes this page from `git ls-files`. Do not edit it by hand. Regenerate it with `python scripts/docs_file_index.py`.
- **What it is** is the first sentence of the file's own docstring or header comment. A poor description needs a better docstring, not an edit here.
- **Tested by** counts the test files that import the file, and names the most specific three.
- A component's CSS module rides on the component's row (marked *+ css*).
- `tests/unit/test_docs_file_index.py` fails when a file is added, removed or moved to another stage, or its first sentence changes. The line counts and the test lists refresh whenever the page is written.

| Stage | Files | Lines |
|---|--:|--:|
| [1. The game's vocabulary](#stage-1) | 5 | 1,785 |
| [2. One pitch: the loop](#stage-2) | 5 | 3,416 |
| [3. The draws: the sampler](#stage-3) | 5 | 4,330 |
| [4. The sampler's data: the bundle](#stage-4) | 27 | 4,659 |
| [5. The similarity scores](#stage-5) | 27 | 13,326 |
| [6. Profiles and pools: the DuckDB layer](#stage-6) | 73 | 11,743 |
| [7. Getting data in: the raw tables](#stage-7) | 85 | 17,008 |
| [8. Running many games and reading the results](#stage-8) | 19 | 8,824 |
| [9. Odds and betting](#stage-9) | 9 | 3,885 |
| [10. The API](#stage-10) | 44 | 13,565 |
| [11. Game day: the live service](#stage-11) | 6 | 1,531 |
| [12. The frontend](#stage-12) | 82 | 26,173 |
| [13. Operations: the stack, the nightly jobs, the backups](#stage-13) | 49 | 7,975 |
| [14. Measurement and maintenance tools](#stage-14) | 61 | 27,062 |
| [15. Tests and CI](#stage-15) | 326 | 124,167 |
| **All** | **823** | **269,449** |

<a id="stage-1"></a>

## 1. The game's vocabulary

The state of a game, the count machine, the constants and the flags every other file uses. The [review path](code-review-path.md#stage-1) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`simulation/game_state.py`](../../simulation/game_state.py) | 776 | The game state and the play result: the data the simulation loop reads and writes. | 73: `test_game_state_contract.py`, `test_sim_jobs.py`, `test_api_games.py` +70 |
| [`simulation/game/values.py`](../../simulation/game/values.py) | 288 | The loop's constants, value objects and count machine. | 21: `test_pool_chain.py`, `test_run_ledger.py`, `test_fence_stage.py` +18 |
| [`simulation/vocabulary.py`](../../simulation/vocabulary.py) | 158 | The simulator's shared vocabularies and defensive run values. | 3: `test_run_resolution.py`, `test_validate_props.py`, `test_simulation_constants.py` |
| [`simulation/flags.py`](../../simulation/flags.py) | 544 | The registry of the `SIM_*` environment flags. | 2: `test_flag_registry.py`, `test_script_flag_names.py` |
| [`simulation/__init__.py`](../../simulation/__init__.py) | 19 | simulation: set up a matchup, play its games, summarize the runs. | 3: `test_flag_registry.py`, `test_script_flag_names.py`, `test_bundle_worker_and_boot.py` |

<a id="stage-2"></a>

## 2. One pitch: the loop

The state machine that plays one pitch, one plate appearance and one game. The [review path](code-review-path.md#stage-2) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`simulation/game/play_game.py`](../../simulation/game/play_game.py) | 2,891 | The pitch-by-pitch game loop: the state machine and the full-game driver. | 41: `test_steal_draw.py`, `test_run_ledger.py`, `bench_simulation.py` +38 |
| [`simulation/game/box_score.py`](../../simulation/game/box_score.py) | 179 | The per-game box score and the result of one simulated game. | 20: `test_api_schemas.py`, `test_cache_codec.py`, `test_inning_grid.py` +17 |
| [`simulation/game/run_value.py`](../../simulation/game/run_value.py) | 209 | The run value of one play, from the base-out states before and after it. | 4: `test_run_ledger.py`, `test_baseball_sniff.py`, `test_run_resolution.py` +1 |
| [`simulation/game/__init__.py`](../../simulation/game/__init__.py) | 9 | Step 10, play the games: one game, pitch by pitch. | 1: `test_pitcher_outs_credit.py` |
| [`simulation/setup/start_from_play.py`](../../simulation/setup/start_from_play.py) | 128 | Start a simulated game at a plate appearance of the real game (the "what if"). | — |

<a id="stage-3"></a>

## 3. The draws: the sampler

Every decision is a similarity-weighted draw from a filtered pool of real plays. The draws happen here. The [review path](code-review-path.md#stage-3) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`simulation/draws/sampler.py`](../../simulation/draws/sampler.py) | 3,409 | The full-pool similarity sampler: every draw of the simulator. | 28: `test_sampler_hot_path_cache.py`, `test_steal_draw.py`, `test_fence_stage.py` +25 |
| [`simulation/draws/kernels.py`](../../simulation/draws/kernels.py) | 73 | The sampler's module-level helpers. | 1: `test_pitch_result_split.py` |
| [`simulation/draws/filter_cells.py`](../../simulation/draws/filter_cells.py) | 194 | The hard-filter cells of the pitch draw: the cell algebra and the widening ladder. | 3: `test_flag_registry.py`, `test_pitch_cell_index.py`, `test_fatigue_kernel_scan.py` |
| [`simulation/draws/__init__.py`](../../simulation/draws/__init__.py) | 9 | Step 10, play the games: every draw of the game loop. | 1: `test_pitch_cell_index.py` |
| [`bundle/synthetic_bundle.py`](../../bundle/synthetic_bundle.py) | 645 | The in-memory engine-artifact bundle that every no-database path draws from. | 27: `test_synthetic_bundle.py`, `test_run_ledger.py`, `bench_simulation.py` +24 |

<a id="stage-4"></a>

## 4. The sampler's data: the bundle

The nightly build that exports the pools and the score matrices the sampler reads. The [review path](code-review-path.md#stage-4) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`bundle/build_bundle.py`](../../bundle/build_bundle.py) | 161 | Run the bundle build, steps 1 to 4: the nightly entry point. | — |
| [`bundle/find_version.py`](../../bundle/find_version.py) | 75 | Find the bundle: the version link, the version folders and the in-use marks. | 2: `test_api_main_wiring.py`, `test_bundle_versions.py` |
| [`bundle/stage_version.py`](../../bundle/stage_version.py) | 62 | Build step 1: copy the current version into a new folder to build into, or discard it. | 1: `test_bundle_versions.py` |
| [`bundle/select_columns.py`](../../bundle/select_columns.py) | 84 | Build step 2: the column readers the exports share. | 1: `test_pitch_result_split.py` |
| [`bundle/write_files.py`](../../bundle/write_files.py) | 32 | Build step 2: the writers of the bundle files, the npz arrays and the JSON documents. | 3: `test_bundle_no_pickle.py`, `test_pitcher_sim_matrix.py`, `test_engine_artifacts_shared_memory.py` |
| [`bundle/export_pitch_pool.py`](../../bundle/export_pitch_pool.py) | 96 | Build step 2: export the pitch pool, one file set per batter hand. | 5: `test_fielding_draw.py`, `test_draw_conditioning.py`, `test_pitch_result_split.py` +2 |
| [`bundle/export_batted_ball_pool.py`](../../bundle/export_batted_ball_pool.py) | 215 | Build step 2: export the batted-ball pool the fielding draw reads, one file set per hand. | 9: `test_fence_stage.py`, `test_fielding_draw.py`, `test_transition_pool.py` +6 |
| [`bundle/export_steal_pool.py`](../../bundle/export_steal_pool.py) | 141 | Build step 2: export the steal opportunity pools, one per target base. | 3: `test_steal_draw.py`, `test_steal_pool_data.py`, `test_steal_pool_rebuild.py` |
| [`bundle/export_advancement_pool.py`](../../bundle/export_advancement_pool.py) | 77 | Build step 2: export the advancement opportunity pools, one per runner decision. | 1: `test_transition_pool.py` |
| [`bundle/export_pitching_change_pool.py`](../../bundle/export_pitching_change_pool.py) | 250 | Build step 2: export the pitching-change opportunity pool that the manager draw reads. | 1: `test_manager_draw.py` |
| [`similarity/build_pitcher_scores.py`](../../similarity/build_pitcher_scores.py) | 67 | Bundle build step 2: score each pitcher against every same-hand pitcher; write the matrix. | — |
| [`similarity/build_actor_scores.py`](../../similarity/build_actor_scores.py) | 224 | Build the actor score matrices that the draws look up. | 3: `test_actor_powers.py`, `test_actor_matrices.py`, `test_bundle_no_pickle.py` |
| [`similarity/check_concentration.py`](../../similarity/check_concentration.py) | 182 | Check that no actor score matrix favours the live player's own team. | 2: `test_actor_powers.py`, `test_actor_matrices.py` |
| [`bundle/export_actor_embeddings.py`](../../bundle/export_actor_embeddings.py) | 105 | Build step 2: export the actor embeddings, each player-season's metrics vector. | 2: `test_profile_data_additions.py`, `test_engine_artifacts_realism.py` |
| [`bundle/export_park_geometry.py`](../../bundle/export_park_geometry.py) | 708 | Build step 2: export park_geometry.json, each park's fence by spray sector and the carry model. | 2: `test_fence_stage.py`, `test_park_geometry_builder.py` |
| [`bundle/export_catcher_receiving.py`](../../bundle/export_catcher_receiving.py) | 165 | Build step 2: export the catcher receiving document, each catcher-season's framing and blocking. | 1: `test_receiving_ratio.py` |
| [`bundle/export_reference_tables.py`](../../bundle/export_reference_tables.py) | 56 | Build step 2: export the intentional-walk rates and the venue run factors into the bundle. | 1: `test_bundle_worker_and_boot.py` |
| [`bundle/publish_version.py`](../../bundle/publish_version.py) | 42 | Build step 3: point the bundle link at a finished version in one step. | 1: `test_bundle_versions.py` |
| [`bundle/prune_versions.py`](../../bundle/prune_versions.py) | 73 | Build step 4: delete the old versions; keep the newest three and any version in use. | 1: `test_bundle_versions.py` |
| [`bundle/load_bundle.py`](../../bundle/load_bundle.py) | 210 | Run the bundle load, steps 1 to 3: `EngineArtifacts.load` in the parent and every worker. | 32: `test_steal_draw.py`, `test_fence_stage.py`, `test_relief_draw.py` +29 |
| [`bundle/take_shared_views.py`](../../bundle/take_shared_views.py) | 75 | Load step 1: take each array from the shared view the parent published, else from the file. | 1: `test_take_shared_views.py` |
| [`bundle/read_pools.py`](../../bundle/read_pools.py) | 416 | Load step 2: read the five pools of the bundle into the worker's pool objects. | — |
| [`bundle/read_scores.py`](../../bundle/read_scores.py) | 102 | Load step 2: read the score matrices and the actor embeddings of the bundle. | — |
| [`bundle/read_documents.py`](../../bundle/read_documents.py) | 165 | Load step 2: read the bundle's documents, and the lookups the draws apply to them. | 5: `test_fence_check.py`, `test_fence_stage.py`, `test_receiving_ratio.py` +2 |
| [`bundle/worker_pools.py`](../../bundle/worker_pools.py) | 360 | Load step 3: the pool classes a worker draws from, and the arrays the workers share. | 30: `test_steal_draw.py`, `test_fence_stage.py`, `test_relief_draw.py` +27 |
| [`bundle/__init__.py`](../../bundle/__init__.py) | 35 | Package the pools and the score tables into the versioned bundle, and load it in each worker. | — |
| [`pools/check_pool_labels.py`](../../pools/check_pool_labels.py) | 481 | Check the pitch pool's labels: solve its count chain and compare it with real plate appearances. | 3: `test_pool_chain.py`, `test_pool_label_check.py`, `test_prop_ground_truth.py` |

<a id="stage-5"></a>

## 5. The similarity scores

The eleven engines that score how alike two players or two situations are, and their calibration. The [review path](code-review-path.md#stage-5) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`similarity/engines/kernel.py`](../../similarity/engines/kernel.py) | 203 | The weighted kernel every profile engine scores a sub-score with, and the z-score it reads. | 17: `test_similarity_kernel.py`, `test_weighted_rbf_kernel.py`, `bench_simulation.py` +14 |
| [`similarity/engines/pitcher.py`](../../similarity/engines/pitcher.py) | 1,317 | The pitcher similarity engine: how alike two pitcher-seasons are. | 10: `test_pitcher_similarity.py`, `test_pitcher_engine_calibration.py`, `test_pitcher_similarity_contract.py` +7 |
| [`similarity/engines/arsenal_cache.py`](../../similarity/engines/arsenal_cache.py) | 432 | The cache of pairwise arsenal distances for the pitcher engine. | 3: `test_arsenal_cache_vectorized.py`, `test_pitcher_similarity.py`, `test_pitcher_engine_calibration.py` |
| [`similarity/engines/batter.py`](../../similarity/engines/batter.py) | 1,306 | Batter-to-batter similarity: one score in [0, 1] between two batter-seasons. | 4: `test_batter_similarity.py`, `test_batter_physical_features.py`, `test_engine_build_smoke.py` +1 |
| [`similarity/engines/fielder.py`](../../similarity/engines/fielder.py) | 1,532 | The fielder engine: how alike two fielders are at one position. | 5: `test_fielder_similarity.py`, `test_fielder_oaa_jump_model.py`, `test_engine_build_smoke.py` +2 |
| [`similarity/engines/catcher.py`](../../similarity/engines/catcher.py) | 720 | The catcher engine: how alike two catcher-seasons are behind the plate. | 5: `test_catcher_engine_throwing.py`, `test_catcher_similarity_scores.py`, `test_engine_build_smoke.py` +2 |
| [`similarity/engines/baserunner_steal.py`](../../similarity/engines/baserunner_steal.py) | 774 | The steal-runner engine: how alike two runner-seasons are as base stealers. | 6: `test_baserunner_steal_engine.py`, `test_baserunner_steal_scores.py`, `test_lead_distance.py` +3 |
| [`similarity/engines/pitcher_steal.py`](../../similarity/engines/pitcher_steal.py) | 587 | The pitcher-hold engine: how alike two pitcher-seasons are at holding runners. | 4: `test_pitcher_steal_similarity.py`, `test_lead_distance.py`, `test_engine_build_smoke.py` +1 |
| [`similarity/engines/baserunner.py`](../../similarity/engines/baserunner.py) | 792 | The extra-base runner engine: how alike two runner-seasons are on the bases. | 5: `test_baserunner_extra_base_similarity.py`, `test_lead_distance.py`, `test_engine_build_smoke.py` +2 |
| [`similarity/engines/manager.py`](../../similarity/engines/manager.py) | 654 | Manager-to-manager similarity: one score in [0, 1] between two manager-seasons. | 5: `test_manager_similarity.py`, `test_manager_usage_score.py`, `test_engine_regression.py` +2 |
| [`similarity/engines/pitch_pitch.py`](../../similarity/engines/pitch_pitch.py) | 515 | The pitch-to-pitch similarity engine: the nearest real pitches to a pitch. | 3: `test_pitch_pitch_engine.py`, `test_engine_build_smoke.py`, `test_engine_calibration_regression.py` |
| [`similarity/engines/situation.py`](../../similarity/engines/situation.py) | 741 | The situation engine: the historical plate appearances nearest a game state. | 4: `test_situation_similarity.py`, `test_situation_engine_queries.py`, `test_situation_metadata_store.py` +1 |
| [`similarity/engines/batted_ball.py`](../../similarity/engines/batted_ball.py) | 520 | Batted-ball-to-batted-ball similarity: a nearest-neighbor search over FAISS. | 3: `test_batted_ball_engine.py`, `test_engine_build_smoke.py`, `test_engine_calibration_regression.py` |
| [`similarity/engines/arsenal_distance.py`](../../similarity/engines/arsenal_distance.py) | 151 | The W₂ distance between two pitchers' pitch mixtures. | 6: `test_similarity_kernel.py`, `test_engine_build_smoke.py`, `test_pitcher_similarity.py` +3 |
| [`similarity/fit_constants/run_fit.py`](../../similarity/fit_constants/run_fit.py) | 315 | Step 7, run by hand: fit every similarity engine's constants and write the calibration file. | 1: `test_fit_all_engines.py` |
| [`similarity/fit_constants/fit_shared.py`](../../similarity/fit_constants/fit_shared.py) | 420 | The fits every engine's calibration shares. | 7: `test_lead_distance.py`, `test_outfield_arm_model.py`, `test_fielder_oaa_jump_model.py` +4 |
| [`similarity/fit_constants/write_report.py`](../../similarity/fit_constants/write_report.py) | 344 | The calibration report: every fitted engine constant, its text summary and its lossless JSON form. | 10: `test_lead_distance.py`, `test_validate_props.py`, `test_fit_all_engines.py` +7 |
| [`similarity/fit_constants/__init__.py`](../../similarity/fit_constants/__init__.py) | 11 | Step 7: fit the similarity engines' constants (`make calibrate`). | 1: `test_fit_all_engines.py` |
| [`similarity/fit_constants/baserunner.py`](../../similarity/fit_constants/baserunner.py) | 150 | The baserunner engine's calibration (extra bases on a ball in play): its three sigmas, its prior and its reliability weights. | 2: `test_lead_distance.py`, `test_calibration_reconciliation.py` |
| [`similarity/fit_constants/baserunner_steal.py`](../../similarity/fit_constants/baserunner_steal.py) | 69 | The stolen-base engine's calibration: the tendency, success and lead sigmas. | 1: `test_lead_distance.py` |
| [`similarity/fit_constants/batter.py`](../../similarity/fit_constants/batter.py) | 195 | The batter engine's calibration: its five sigmas, its prior and its reliability weights. | — |
| [`similarity/fit_constants/catcher.py`](../../similarity/fit_constants/catcher.py) | 76 | The catcher engine's calibration: its four defensive sigmas. | — |
| [`similarity/fit_constants/fielder.py`](../../similarity/fit_constants/fielder.py) | 360 | The fielder engine's calibration: the infield and outfield sigmas and reliability weights. | 2: `test_fielder_oaa_jump_model.py`, `test_outfield_arm_model.py` |
| [`similarity/fit_constants/manager.py`](../../similarity/fit_constants/manager.py) | 69 | The manager engine's calibration: the usage, aggression and platoon sigmas. | 1: `test_manager_usage_score.py` |
| [`similarity/fit_constants/pitcher.py`](../../similarity/fit_constants/pitcher.py) | 114 | The pitcher engine's calibration: the command sigma, the prior and the arsenal anchor. | 1: `test_calibration_reconciliation.py` |
| [`similarity/fit_constants/pitcher_steal.py`](../../similarity/fit_constants/pitcher_steal.py) | 68 | The pitcher steal-prevention engine's calibration: the outcome and hold sigmas. | 1: `test_lead_distance.py` |
| [`similarity/check_scores.py`](../../similarity/check_scores.py) | 891 | The sanity checks on a built similarity engine's scores. | 2: `test_check_scores_command.py`, `test_baserunner_steal_scores.py` |

<a id="stage-6"></a>

## 6. Profiles and pools: the DuckDB layer

The nightly computor that turns raw pitches into player profiles and pools of real plays. The [review path](code-review-path.md#stage-6) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`profiles/build_profiles.py`](../../profiles/build_profiles.py) | 276 | Run the nightly build: the player profiles, the defensive metrics and the simulation pools. | 6: `test_ibb_rates.py`, `test_outfield_arm_block.py`, `test_one_cutoff_per_table.py` +3 |
| [`profiles/connection.py`](../../profiles/connection.py) | 53 | Open the build's connection: the DuckDB file, with Postgres attached read-only as `pg`. | 1: `test_player_profile_computor.py` |
| [`profiles/keep_one_cutoff.py`](../../profiles/keep_one_cutoff.py) | 147 | Steps 1 and 8: refuse a build that leaves a profile table at two cutoffs; stamp the cutoff. | 1: `test_one_cutoff_per_table.py` |
| [`profiles/clear_seasons.py`](../../profiles/clear_seasons.py) | 161 | Step 2: delete the seasons a build rewrites, and keep the secondary indexes. | 2: `test_profile_index_recreate.py`, `test_player_profile_computor.py` |
| [`profiles/read_sources.py`](../../profiles/read_sources.py) | 84 | Step 3: the source readers that several profile builders share. | 2: `test_point_in_time_pitcher_manager.py`, `test_point_in_time_runner_catcher_fielder.py` |
| [`profiles/sql.py`](../../profiles/sql.py) | 366 | The SQL fragments that the profile and pool builds share. | 12: `test_hit_by_pitch.py`, `test_draw_conditioning.py`, `test_barrel_definition.py` +9 |
| [`profiles/constants.py`](../../profiles/constants.py) | 69 | The profile build's sample floors, its shrinkage priors and the column orders of its inserts. | 7: `test_lead_distance.py`, `test_outfield_arm_block.py`, `test_outfield_arm_model.py` +4 |
| [`profiles/shrink_to_league.py`](../../profiles/shrink_to_league.py) | 92 | Pull a thin sample toward the league average: the one copy of the rule. | 8: `test_shrink_to_league.py`, `test_lead_distance.py`, `test_batter_similarity.py` +5 |
| [`profiles/build_park_factors.py`](../../profiles/build_park_factors.py) | 244 | Build the park factors: each venue's event rates over the league's, shrunk toward 1.0. | 1: `test_park_factors.py` |
| [`profiles/build_pitcher_profiles.py`](../../profiles/build_pitcher_profiles.py) | 335 | Build the pitcher season profiles and fit each pitcher's arsenal mixture. | 3: `test_one_cutoff_per_table.py`, `test_arsenal_fit_reproducible.py`, `test_point_in_time_pitcher_manager.py` |
| [`profiles/build_batter_profiles.py`](../../profiles/build_batter_profiles.py) | 446 | Build the batter season profiles, with the physical swing and stance block. | 3: `test_profile_code_sets.py`, `test_one_cutoff_per_table.py`, `test_point_in_time_batter.py` |
| [`profiles/build_running_game_profiles.py`](../../profiles/build_running_game_profiles.py) | 605 | Build the baserunner season profiles and the two steal tables: the runner's and the pitcher's. | 5: `test_steal_labels.py`, `test_lead_distance.py`, `test_one_cutoff_per_table.py` +2 |
| [`profiles/build_manager_profiles.py`](../../profiles/build_manager_profiles.py) | 380 | Build the manager season profiles: each manager's usage, aggression and platoon tendencies. | 4: `test_manager_usage_score.py`, `test_one_cutoff_per_table.py`, `test_manager_defensive_subs.py` +1 |
| [`profiles/build_at_bat_situations.py`](../../profiles/build_at_bat_situations.py) | 88 | Build `derived.at_bat_situations`, the game state before each plate appearance. | — |
| [`profiles/fit_arsenals.py`](../../profiles/fit_arsenals.py) | 348 | Step 4: fit one Gaussian mixture per pitcher-season to describe the arsenal; write the results. | 3: `test_gmm_batch_pipeline.py`, `test_player_profile_computor.py`, `test_arsenal_fit_reproducible.py` |
| [`profiles/build_run_expectancy.py`](../../profiles/build_run_expectancy.py) | 171 | Step 4: build the run-expectancy matrix, the runs expected from each state of outs and bases. | 2: `test_player_profile_computor.py`, `test_point_in_time_runner_catcher_fielder.py` |
| [`profiles/fit_play_models.py`](../../profiles/fit_play_models.py) | 388 | Fit the outfield catch model and the infield out model, and score each play with them. | 2: `test_player_profile_computor.py`, `test_point_in_time_runner_catcher_fielder.py` |
| [`profiles/field_geometry.py`](../../profiles/field_geometry.py) | 290 | Steps 5 and 6: the defensive constants and the field geometry of the fielder and catcher steps. | 2: `test_simulation_constants.py`, `test_player_profile_computor.py` |
| [`profiles/score_catcher_pitches.py`](../../profiles/score_catcher_pitches.py) | 483 | Score the catchers' pitches for framing, blocking and throwing, per catcher-season. | 2: `test_player_profile_computor.py`, `test_point_in_time_runner_catcher_fielder.py` |
| [`profiles/score_fielder_plays.py`](../../profiles/score_fielder_plays.py) | 489 | Score the fielding plays: double plays, bunt defense, first-base scooping and errors. | 2: `test_player_profile_computor.py`, `test_point_in_time_runner_catcher_fielder.py` |
| [`profiles/aggregate_catcher_seasons.py`](../../profiles/aggregate_catcher_seasons.py) | 219 | Aggregate the catcher season profiles: framing, blocking and throwing by base. | 2: `test_one_cutoff_per_table.py`, `test_point_in_time_runner_catcher_fielder.py` |
| [`profiles/aggregate_fielder_seasons.py`](../../profiles/aggregate_fielder_seasons.py) | 458 | Aggregate the fielder season profiles from the per-play temp tables and four Savant boards. | 6: `test_outfield_arm_block.py`, `test_one_cutoff_per_table.py`, `test_batter_physical_features.py` +3 |
| [`profiles/fill_late_columns.py`](../../profiles/fill_late_columns.py) | 210 | Fill the columns a season aggregate cannot fill itself. | 4: `test_outfield_arm_block.py`, `test_uncaught_strike_three.py`, `test_batter_physical_features.py` +1 |
| [`profiles/write_temp_tables.py`](../../profiles/write_temp_tables.py) | 37 | Steps 5 and 6: write a per-play temp table, and the placeholders the season aggregates join. | 1: `test_write_temp_tables.py` |
| [`profiles/check_leakage.py`](../../profiles/check_leakage.py) | 196 | Step 9: check that no source row of a profile build is dated after the cutoff. | 3: `test_point_in_time_batter.py`, `test_point_in_time_pitcher_manager.py`, `test_point_in_time_runner_catcher_fielder.py` |
| [`profiles/compute_league_averages.py`](../../profiles/compute_league_averages.py) | 230 | Step 10: compute the league-average profile rows, one row per entity type and season. | 5: `test_lead_distance.py`, `test_outfield_arm_block.py`, `test_league_average_profiles.py` +2 |
| [`pools/choose_seasons.py`](../../pools/choose_seasons.py) | 131 | Choose the seasons: the pool window, the recency reference and the seasons a pool build writes. | 5: `test_park_factors.py`, `test_filter_cells.py`, `test_pool_label_check.py` +2 |
| [`pools/weight_by_recency.py`](../../pools/weight_by_recency.py) | 84 | Weight each pool row by the age of its season; re-weight the kept rows to a new reference. | 3: `test_steal_pool_data.py`, `test_recency_walk_forward.py`, `test_pool_recency_and_incremental_rebuild.py` |
| [`pools/label_game_state.py`](../../pools/label_game_state.py) | 20 | Label the game state of each pool row: the SQL of the runners on base and the score margin. | — |
| [`pools/build_pitch_pool.py`](../../pools/build_pitch_pool.py) | 186 | Build the pitch pool, `sim.pitch_pool`, the rows the pitch draw samples. | 7: `test_park_factors.py`, `test_hit_by_pitch.py`, `test_draw_conditioning.py` +4 |
| [`pools/build_batted_ball_pool.py`](../../pools/build_batted_ball_pool.py) | 253 | Build the batted-ball pool, `sim.outcome_pool`: the in-play rows of the pitch pool. | 3: `test_transition_pool.py`, `test_etl_reload_game.py`, `test_pool_pull_relative_spray.py` |
| [`pools/build_stolen_base_pool.py`](../../pools/build_stolen_base_pool.py) | 149 | Build the stolen-base pool, `sim.stolen_base_pool`: one row per steal attempt. | — |
| [`pools/build_steal_opportunity_pool.py`](../../pools/build_steal_opportunity_pool.py) | 396 | Build the steal-opportunity pool, `sim.steal_opportunity_pool`. | 3: `test_steal_draw.py`, `test_steal_pool_data.py`, `test_steal_pool_rebuild.py` |
| [`pools/build_advancement_pool.py`](../../pools/build_advancement_pool.py) | 196 | Build the advancement pool, the rows the runner-advancement draws sample. | 1: `test_transition_pool.py` |
| [`pools/build_ibb_rates.py`](../../pools/build_ibb_rates.py) | 113 | Build the intentional-walk rates, `sim.ibb_rates`, over the pool window. | 2: `test_ibb_rates.py`, `test_replace_pool_rows.py` |
| [`pools/replace_pool_rows.py`](../../pools/replace_pool_rows.py) | 51 | Replace a pool's rows: delete its seasons and insert them again, in one transaction. | 1: `test_replace_pool_rows.py` |
| [`pools/record_builds.py`](../../pools/record_builds.py) | 80 | Record each pool build in `sim.pool_build_metadata`, and read the records back. | 7: `test_park_factors.py`, `test_hit_by_pitch.py`, `test_draw_conditioning.py` +4 |
| [`profiles/__init__.py`](../../profiles/__init__.py) | 38 | Build each player's season profile in DuckDB `derived.*`: the second step of the program. | 3: `test_pitch_result_vocabulary.py`, `test_player_profile_computor.py`, `test_arsenal_fit_reproducible.py` |
| [`pools/__init__.py`](../../pools/__init__.py) | 28 | Build the play pools in DuckDB `sim.*`, the real plays the draws sample. | 3: `test_pool_chain.py`, `test_pool_label_check.py`, `test_prop_ground_truth.py` |
| [`db/schemas/02_duckdb_schema.sql`](../../db/schemas/02_duckdb_schema.sql) | 1,482 | BASEBALL SIMULATION SYSTEM — DuckDB Schema | — |
| [`db/schemas/duckdb_schema_version.txt`](../../db/schemas/duckdb_schema_version.txt) | 1 | The DuckDB schema version: the number of the newest file under db/migrations/duckdb/. | — |
| [`db/migrations/duckdb/0001_initial_schema.sql`](../../db/migrations/duckdb/0001_initial_schema.sql) | 23 | DuckDB Migration 0001: initial_schema | — |
| [`db/migrations/duckdb/0002_catcher_attempt_rate_against.sql`](../../db/migrations/duckdb/0002_catcher_attempt_rate_against.sql) | 32 | DuckDB Migration 0002: catcher_attempt_rate_against | — |
| [`db/migrations/duckdb/0003_sim051_pull_relative_spray_angle.sql`](../../db/migrations/duckdb/0003_sim051_pull_relative_spray_angle.sql) | 49 | SUPERSEDED IN PART BY DuckDB MIGRATION 0014 (SIM-440), 2026-07-27. | — |
| [`db/migrations/duckdb/0004_sim076_recency_weight.sql`](../../db/migrations/duckdb/0004_sim076_recency_weight.sql) | 40 | DuckDB Migration 0004: recency_weight + pool_build_metadata | — |
| [`db/migrations/duckdb/0005_sim115_prune_pool_indexes.sql`](../../db/migrations/duckdb/0005_sim115_prune_pool_indexes.sql) | 42 | DuckDB Migration 0005: prune sim-pool indexes (SIM-115) | — |
| [`db/migrations/duckdb/0006_sim337_reconcile_pool_indexes.sql`](../../db/migrations/duckdb/0006_sim337_reconcile_pool_indexes.sql) | 94 | SUPERSEDED IN PART BY DuckDB MIGRATION 0014 (SIM-440), 2026-07-27. | — |
| [`db/migrations/duckdb/0007_sim336_sim345_park_factors_data_layer.sql`](../../db/migrations/duckdb/0007_sim336_sim345_park_factors_data_layer.sql) | 74 | SUPERSEDED IN PART BY DuckDB MIGRATION 0014 (SIM-440), 2026-07-27. | — |
| [`db/migrations/duckdb/0008_sim356_play_stream.sql`](../../db/migrations/duckdb/0008_sim356_play_stream.sql) | 79 | DuckDB Migration 0008: pitch-level play-stream / snapshot store (SIM-356) | — |
| [`db/migrations/duckdb/0009_sim357_state_snapshots.sql`](../../db/migrations/duckdb/0009_sim357_state_snapshots.sql) | 62 | DuckDB Migration 0009: pitch-level field/state snapshot store (SIM-357) | — |
| [`db/migrations/duckdb/0010_sim362_364_game_card.sql`](../../db/migrations/duckdb/0010_sim362_364_game_card.sql) | 63 | DuckDB Migration 0010: per-game card store (linescore + decisions) (SIM-362/364) | — |
| [`db/migrations/duckdb/0011_sim408_engine_schema_reconciliation.sql`](../../db/migrations/duckdb/0011_sim408_engine_schema_reconciliation.sql) | 135 | DuckDB Migration 0011: SIM-408 engine ↔ DuckDB schema reconciliation | — |
| [`db/migrations/duckdb/0012_sim411_413_425b_battedball_realism_cols.sql`](../../db/migrations/duckdb/0012_sim411_413_425b_battedball_realism_cols.sql) | 51 | DuckDB Migration 0012: SIM-411/413/425b batted-ball realism columns | — |
| [`db/migrations/duckdb/0013_sim427_manager_available_reliever_usage.sql`](../../db/migrations/duckdb/0013_sim427_manager_available_reliever_usage.sql) | 29 | DuckDB Migration 0013: SIM-427 manager USAGE capstone — available_reliever_usage_rate | — |
| [`db/migrations/duckdb/0014_sim440_bat_side_semantics.sql`](../../db/migrations/duckdb/0014_sim440_bat_side_semantics.sql) | 60 | DuckDB Migration 0014: correct the pull_relative_spray_angle column comment | — |
| [`db/migrations/duckdb/0015_sim468_steal_opportunity_pool.sql`](../../db/migrations/duckdb/0015_sim468_steal_opportunity_pool.sql) | 68 | DuckDB Migration 0015: SIM-468 — sim.steal_opportunity_pool | — |
| [`db/migrations/duckdb/0016_sim504_pitcher_disengagement_rates.sql`](../../db/migrations/duckdb/0016_sim504_pitcher_disengagement_rates.sql) | 22 | 0016 — SIM-504 item 3: pitcher disengagement rates (schema v15 -&gt; v16) | — |
| [`db/migrations/duckdb/0017_sim507_pickoff_channel.sql`](../../db/migrations/duckdb/0017_sim507_pickoff_channel.sql) | 33 | 0017 — SIM-507: the pickoff channel (schema v16 -&gt; v17) | — |
| [`db/migrations/duckdb/0018_sim510_transition_columns.sql`](../../db/migrations/duckdb/0018_sim510_transition_columns.sql) | 109 | 0018 — SIM-510: transition columns on sim.outcome_pool + the advancement opportunity pool (schema v17 -&gt; v18) | — |
| [`db/migrations/duckdb/0019_sim491_bat_home.sql`](../../db/migrations/duckdb/0019_sim491_bat_home.sql) | 28 | 0019 — SIM-491 (the SIM-412 rebuild): the batting side on sim.outcome_pool (schema v18 -&gt; v19) | — |
| [`db/migrations/duckdb/0020_sim515_ibb_rates.sql`](../../db/migrations/duckdb/0020_sim515_ibb_rates.sql) | 43 | 0020 — SIM-515: the measured IBB rate table (schema v19 -&gt; v20) | — |
| [`db/migrations/duckdb/0021_sim517_uncaught_k3.sql`](../../db/migrations/duckdb/0021_sim517_uncaught_k3.sql) | 29 | 0021 — SIM-517 part A: the uncaught-strike-3 receiving columns (schema v20 -&gt; v21) | — |
| [`db/migrations/duckdb/0022_sim517_pitch_pool_catcher.sql`](../../db/migrations/duckdb/0022_sim517_pitch_pool_catcher.sql) | 28 | 0022 — SIM-517 part B: the catcher + got-away columns on the pitch pool (schema v21 -&gt; v22) | — |
| [`db/migrations/duckdb/0023_sim518_pitch_pool_conditioning.sql`](../../db/migrations/duckdb/0023_sim518_pitch_pool_conditioning.sql) | 38 | 0023 — SIM-518: the draw-conditioning columns on the pitch pool (schema v22 -&gt; v23) | — |
| [`db/migrations/duckdb/0024_sim523_part_g_data_adds.sql`](../../db/migrations/duckdb/0024_sim523_part_g_data_adds.sql) | 43 | 0024 — SIM-523 part G: the data additions the play-picker redesign asked for (schema v23 -&gt; v24) | — |
| [`db/migrations/duckdb/0025_sim529_batter_physical_features.sql`](../../db/migrations/duckdb/0025_sim529_batter_physical_features.sql) | 80 | 0025 — SIM-529: the physical swing and stance columns on the batter profile (schema v24 -&gt; v25) | — |
| [`db/migrations/duckdb/0026_sim534_profile_asof.sql`](../../db/migrations/duckdb/0026_sim534_profile_asof.sql) | 27 | 0026 — SIM-534: the cutoff stamp on the batter profile (schema v25 -&gt; v26) | — |
| [`db/migrations/duckdb/0027_sim537_pitcher_manager_asof.sql`](../../db/migrations/duckdb/0027_sim537_pitcher_manager_asof.sql) | 21 | 0027 — SIM-537: the cutoff stamp on pitcher and manager profiles (schema v26 -&gt; v27) | — |
| [`db/migrations/duckdb/0028_sim537_baserunner_catcher_fielder_asof.sql`](../../db/migrations/duckdb/0028_sim537_baserunner_catcher_fielder_asof.sql) | 47 | 0028 — SIM-537: the cutoff stamp on the last five profile tables (schema v27 -&gt; v28) | — |
| [`db/migrations/duckdb/0029_sim531_lead_distance.sql`](../../db/migrations/duckdb/0029_sim531_lead_distance.sql) | 67 | 0029 — SIM-531: lead distance in the steal and baserunning profiles (schema v28 -&gt; v29) | — |
| [`db/migrations/duckdb/0030_sim532_fielder_oaa_jump.sql`](../../db/migrations/duckdb/0030_sim532_fielder_oaa_jump.sql) | 52 | 0030 — SIM-532: Savant's outs above average and the outfield jump on the fielder profile (schema v29 -&gt; v30) | — |
| [`db/migrations/duckdb/0031_sim554_steal_pool_pitch_class.sql`](../../db/migrations/duckdb/0031_sim554_steal_pool_pitch_class.sql) | 44 | 0031 — SIM-554: the pitch class and the pickoff rows on the steal opportunity pool (schema v30 -&gt; v31) | — |
| [`db/migrations/duckdb/0032_sim561_play_stream_context.sql`](../../db/migrations/duckdb/0032_sim561_play_stream_context.sql) | 58 | 0032 — SIM-561: who, when and the score on each replayed pitch (schema v31 -&gt; v32) | — |

<a id="stage-7"></a>

## 7. Getting data in: the raw tables

The loaders that pull MLB, Statcast and Savant data into the Postgres raw tables. The [review path](code-review-path.md#stage-7) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`db/schemas/01_postgres_schema.sql`](../../db/schemas/01_postgres_schema.sql) | 1,352 | BASEBALL SIMULATION SYSTEM — PostgreSQL Schema | — |
| [`db/statcast_codes.py`](../../db/statcast_codes.py) | 474 | The Statcast code sets and their SQL: the outs, the pitch results, the runners and the steals. | 6: `test_out_label.py`, `test_steal_labels.py`, `test_transition_pool.py` +3 |
| [`ingest/mlb/client.py`](../../ingest/mlb/client.py) | 272 | The one MLB Stats API client: the endpoint addresses, one GET with a retry, one async reader. | 5: `test_mlb_client.py`, `test_live_twins.py`, `test_savant_loader.py` +2 |
| [`ingest/mlb/schedule.py`](../../ingest/mlb/schedule.py) | 341 | Parse the MLB schedule: which games exist on a date, when they start and their card state. | 3: `test_schedule_client.py`, `test_odds_matcher.py`, `test_game_loader_steps.py` |
| [`ingest/mlb/game_feed.py`](../../ingest/mlb/game_feed.py) | 689 | Parse the MLB per-game live feed into the slate card's detail and the what-if's start state. | 3: `test_game_feed.py`, `test_game_page_whatif.py`, `test_starting_position.py` |
| [`ingest/games/load_games.py`](../../ingest/games/load_games.py) | 463 | The game loader: it loads finished MLB games into the Postgres `raw.*` tables. | 6: `test_load_games_sweep.py`, `test_play_events.py`, `test_etl_hardening.py` +3 |
| [`ingest/games/connection.py`](../../ingest/games/connection.py) | 127 | The Postgres connections of one load run, and what the run learned about the schema. | 10: `test_etl_connection_pool.py`, `test_etl_flow.py`, `test_etl_hardening.py` +7 |
| [`ingest/games/find_missing_games.py`](../../ingest/games/find_missing_games.py) | 162 | Find step: which games to load. | 7: `test_etl_hardening.py`, `test_etl_reload_game.py`, `test_load_games_sweep.py` +4 |
| [`ingest/games/fetch_game.py`](../../ingest/games/fetch_game.py) | 149 | Fetch step: every read of the game loader. | 3: `test_mlb_client.py`, `test_etl_hardening.py`, `test_game_loader_steps.py` |
| [`ingest/games/parse_pitches.py`](../../ingest/games/parse_pitches.py) | 560 | Parse step: one game's feed into one row per pitch. | 1: `test_etl_hardening.py` |
| [`ingest/games/parse_play_events.py`](../../ingest/games/parse_play_events.py) | 365 | Parse step: the non-pitch play events that `raw.pitches` cannot hold. | 1: `test_play_events.py` |
| [`ingest/games/parse_game_details.py`](../../ingest/games/parse_game_details.py) | 240 | Parse step: the small values of a game's feed. | 6: `test_live_twins.py`, `test_etl_hardening.py`, `test_venue_resolution.py` +3 |
| [`ingest/games/parse_box_score.py`](../../ingest/games/parse_box_score.py) | 291 | Parse step: the official box score into one row per player, and the pen listing. | 4: `test_boxscore_ingest.py`, `test_boxscore_reader.py`, `test_game_bullpen_listing.py` +1 |
| [`ingest/games/parse_live_state.py`](../../ingest/games/parse_live_state.py) | 469 | Parse step: one live game's feed into the state the simulator starts from. | 3: `test_live_pipeline.py`, `test_live_pipeline_bugs.py`, `test_live_game_state_builder.py` |
| [`ingest/convert_values.py`](../../ingest/convert_values.py) | 88 | Check step: turn a feed value into a typed value, with a missing value as `None`. | 4: `test_odds_writers.py`, `test_game_loader_steps.py`, `test_bullpen_availability.py` +1 |
| [`ingest/games/check_pitch_rows.py`](../../ingest/games/check_pitch_rows.py) | 451 | Check step: build and validate each `raw.pitches` row. | 5: `test_etl_hardening.py`, `test_etl_reload_game.py`, `test_game_loader_steps.py` +2 |
| [`ingest/games/write_parent_rows.py`](../../ingest/games/write_parent_rows.py) | 922 | Write step: the rows a game's pitches point at. | 7: `test_live_twins.py`, `test_etl_hardening.py`, `test_boxscore_ingest.py` +4 |
| [`ingest/games/write_box_score.py`](../../ingest/games/write_box_score.py) | 105 | Write step: upsert the box-score rows and the pen listing. | 2: `test_boxscore_ingest.py`, `test_game_bullpen_listing.py` |
| [`ingest/games/write_game_rows.py`](../../ingest/games/write_game_rows.py) | 392 | Write step: a game's pitch rows, its play events and the error ledger. | 4: `test_etl_hardening.py`, `test_etl_reload_game.py`, `test_etl_error_ledger.py` +1 |
| [`ingest/games/write_live_state.py`](../../ingest/games/write_live_state.py) | 30 | Write step: a live game's state into `sim.lineup_state`. | 1: `test_live_pipeline_upsert.py` |
| [`ingest/games/record_outcome.py`](../../ingest/games/record_outcome.py) | 209 | Record step: what happened to each game and to the run. | 6: `test_etl_flow.py`, `test_etl_hardening.py`, `test_etl_reload_game.py` +3 |
| [`ingest/command_log.py`](../../ingest/command_log.py) | 14 | Record step: the log format that the load commands share. | 1: `test_game_loader_steps.py` |
| [`ingest/games/backfill_box_scores.py`](../../ingest/games/backfill_box_scores.py) | 355 | Run by hand: load the official box score of games already in `raw.games`. | 3: `test_mlb_client.py`, `test_boxscore_ingest.py`, `test_game_bullpen_listing.py` |
| [`ingest/games/repair_games.py`](../../ingest/games/repair_games.py) | 381 | Reload specific games, or every gap the script finds in the loaded games. | 1: `test_load_games_sweep.py` |
| [`ingest/games/reload_seasons.py`](../../ingest/games/reload_seasons.py) | 256 | Run the corrective reload sweep to its end, and restart it after an interpreter crash. | 1: `test_sweep_streaming.py` |
| [`ingest/lineups/load_posted_lineups.py`](../../ingest/lineups/load_posted_lineups.py) | 365 | Parse and write the posted lineups of a game that has not ended (the live slate, SIM-519). | 2: `test_live_twins.py`, `test_published_lineup_writer.py` |
| [`ingest/savant/board_registry.py`](../../ingest/savant/board_registry.py) | 525 | Find step: the registry of the Baseball Savant leaderboards to load, with each board's traps. | 7: `test_savant_loader.py`, `test_lead_distance.py`, `test_savant_nightly.py` +4 |
| [`ingest/savant/fetch_savant.py`](../../ingest/savant/fetch_savant.py) | 254 | Fetch step: read a Baseball Savant CSV, or the JSON a Savant page embeds. | 6: `test_etl_hardening.py`, `test_savant_loader.py`, `test_lead_distance.py` +3 |
| [`ingest/savant/check_savant_rows.py`](../../ingest/savant/check_savant_rows.py) | 258 | Check step: a Savant row has typed values, the season or day asked for, and a known player. | 4: `test_savant_loader.py`, `test_lead_distance.py`, `test_point_in_time_batter.py` +1 |
| [`ingest/savant/write_savant_rows.py`](../../ingest/savant/write_savant_rows.py) | 84 | Write step: the upsert statement of each Savant table, and the one batch write. | 5: `test_savant_loader.py`, `test_savant_nightly.py`, `test_schema_migrations.py` +2 |
| [`ingest/savant/load_nightly.py`](../../ingest/savant/load_nightly.py) | 203 | Run every night: load the Savant numbers the database lacks. | 1: `test_savant_nightly.py` |
| [`ingest/savant/find_missing_savant.py`](../../ingest/savant/find_missing_savant.py) | 128 | Find step: the Savant numbers the database lacks. | 1: `test_savant_nightly.py` |
| [`ingest/savant/load_leaderboards.py`](../../ingest/savant/load_leaderboards.py) | 205 | Run by hand: load the Baseball Savant leaderboards of the registry into their raw tables. | 3: `test_savant_loader.py`, `test_lead_distance.py`, `test_savant_oaa_jump_boards.py` |
| [`ingest/savant/load_pitch_tracking.py`](../../ingest/savant/load_pitch_tracking.py) | 171 | Run by hand: load Savant's per-pitch tracking measurements, one day per request. | 2: `test_savant_loader.py`, `test_savant_nightly.py` |
| [`ingest/savant/load_sprint_speed.py`](../../ingest/savant/load_sprint_speed.py) | 120 | Run by hand: load Savant's sprint speed leaderboard into `raw.sprint_speed`. | 1: `test_savant_loader.py` |
| [`ingest/parks/load_fence_distances.py`](../../ingest/parks/load_fence_distances.py) | 152 | Run: read each park's published fence distances from the MLB Stats API, for the fence prior. | 2: `test_fence_stage.py`, `test_park_geometry_builder.py` |
| [`ingest/parks/fill_missing_venues.py`](../../ingest/parks/fill_missing_venues.py) | 280 | Run: fill the NULL `venue_id` of `raw.games` rows from the MLB schedule. | 2: `test_etl_flow.py`, `test_venue_id_fallback.py` |
| [`ingest/bullpens/load_bullpen_availability.py`](../../ingest/bullpens/load_bullpen_availability.py) | 305 | Run: record which pitchers each team can use in each game, in `raw.game_bullpen_availability`. | 1: `test_bullpen_availability.py` |
| [`ingest/bullpens/fetch_rosters.py`](../../ingest/bullpens/fetch_rosters.py) | 173 | Fetch step: a game's date and teams, and each team's pitchers, from the MLB Stats API. | 2: `test_mlb_client.py`, `test_bullpen_availability.py` |
| [`ingest/bullpens/compute_workload.py`](../../ingest/bullpens/compute_workload.py) | 178 | Parse step: each reliever's recent workload, from the pitches already loaded. | 1: `test_bullpen_availability.py` |
| [`ingest/bullpens/decide_availability.py`](../../ingest/bullpens/decide_availability.py) | 181 | Check step: decide which pitchers a team can use in a game. | 1: `test_bullpen_availability.py` |
| [`ingest/__init__.py`](../../ingest/__init__.py) | 16 | Get the real data into the Postgres `raw.*` tables: the first step of the program. | — |
| [`ingest/bullpens/__init__.py`](../../ingest/bullpens/__init__.py) | 13 | Record which pitchers each team can use in each game. | 2: `test_mlb_client.py`, `test_bullpen_availability.py` |
| [`ingest/games/__init__.py`](../../ingest/games/__init__.py) | 23 | Load each finished game into the Postgres `raw.*` tables. | 10: `test_live_twins.py`, `test_mlb_client.py`, `test_etl_hardening.py` +7 |
| [`ingest/lineups/__init__.py`](../../ingest/lineups/__init__.py) | 6 | Load the posted starting lineups of the games that have not ended. | 1: `test_live_twins.py` |
| [`ingest/mlb/__init__.py`](../../ingest/mlb/__init__.py) | 10 | The MLB Stats API: the one client, the schedule and one game's feed. | 5: `test_mlb_client.py`, `test_savant_loader.py`, `test_schedule_client.py` +2 |
| [`ingest/parks/__init__.py`](../../ingest/parks/__init__.py) | 7 | The parks. | 1: `test_park_geometry_builder.py` |
| [`ingest/savant/__init__.py`](../../ingest/savant/__init__.py) | 15 | Load the Baseball Savant numbers that no pitch row holds. | 4: `test_savant_loader.py`, `test_savant_nightly.py`, `test_point_in_time_batter.py` +1 |
| [`db/dsn.py`](../../db/dsn.py) | 94 | db/dsn.py — the one reader of the Postgres connection string for scripts and jobs. | 2: `test_db_dsn.py`, `test_pool_label_check.py` |
| [`db/introspect.py`](../../db/introspect.py) | 119 | Ask a database whether a table or a column exists. | 2: `test_db_introspect.py`, `test_outfield_arm_block.py` |
| [`alembic.ini`](../../alembic.ini) | 150 | A generic, single database configuration. | — |
| [`db/migrations/env.py`](../../db/migrations/env.py) | 114 | Alembic environment configuration. | — |
| [`db/migrations/script.py.mako`](../../db/migrations/script.py.mako) | 28 | The template Alembic copies for a new migration file. | — |
| [`db/migrations/versions/0001_initial_schema.py`](../../db/migrations/versions/0001_initial_schema.py) | 552 | initial_schema | — |
| [`db/migrations/versions/0002_sim082_lineup_state_live_game_unique_index.py`](../../db/migrations/versions/0002_sim082_lineup_state_live_game_unique_index.py) | 41 | sim082_lineup_state_live_game_unique_index | — |
| [`db/migrations/versions/0003_sim083_etl_freshness_and_game_odds_to_schema.py`](../../db/migrations/versions/0003_sim083_etl_freshness_and_game_odds_to_schema.py) | 147 | sim083_etl_freshness_and_game_odds_to_schema | — |
| [`db/migrations/versions/0004_sim134_prop_odds_prop_stat_column_and_index.py`](../../db/migrations/versions/0004_sim134_prop_odds_prop_stat_column_and_index.py) | 118 | prop_odds: rename prop_type-&gt;prop_stat, add CHECK constraint, compound index | — |
| [`db/migrations/versions/0005_sim085_pitches_situation_index.py`](../../db/migrations/versions/0005_sim085_pitches_situation_index.py) | 47 | sim085_pitches_situation_index | — |
| [`db/migrations/versions/0006_sim086_games_venue_id_nullable.py`](../../db/migrations/versions/0006_sim086_games_venue_id_nullable.py) | 49 | sim086_games_venue_id_nullable | — |
| [`db/migrations/versions/0007_sim087_release_speed_threshold.py`](../../db/migrations/versions/0007_sim087_release_speed_threshold.py) | 81 | sim087_release_speed_threshold | — |
| [`db/migrations/versions/0008_sim088_drop_pitches_pitch_type_index.py`](../../db/migrations/versions/0008_sim088_drop_pitches_pitch_type_index.py) | 41 | sim088_drop_pitches_pitch_type_index | — |
| [`db/migrations/versions/0009_sim089_pitches_pitcher_season_clean_index.py`](../../db/migrations/versions/0009_sim089_pitches_pitcher_season_clean_index.py) | 52 | sim089_pitches_pitcher_season_clean_index | — |
| [`db/migrations/versions/0010_sim092_game_odds_dedup.py`](../../db/migrations/versions/0010_sim092_game_odds_dedup.py) | 66 | sim092_game_odds_dedup | — |
| [`db/migrations/versions/0011_sim093_etl_errors_table.py`](../../db/migrations/versions/0011_sim093_etl_errors_table.py) | 82 | sim093_etl_errors_table | — |
| [`db/migrations/versions/0012_sim157_game_odds_full_unique.py`](../../db/migrations/versions/0012_sim157_game_odds_full_unique.py) | 83 | sim157_game_odds_full_unique | — |
| [`db/migrations/versions/0013_sim340_prop_odds_dedup.py`](../../db/migrations/versions/0013_sim340_prop_odds_dedup.py) | 74 | sim340_prop_odds_dedup | — |
| [`db/migrations/versions/0014_sim356_sim_run_history.py`](../../db/migrations/versions/0014_sim356_sim_run_history.py) | 86 | sim356_sim_run_history | — |
| [`db/migrations/versions/0015_sim433_game_bullpen_availability.py`](../../db/migrations/versions/0015_sim433_game_bullpen_availability.py) | 120 | sim433_game_bullpen_availability | — |
| [`db/migrations/versions/0016_sim440_pitch_quality_velocity_band.py`](../../db/migrations/versions/0016_sim440_pitch_quality_velocity_band.py) | 110 | sim440_pitch_quality_velocity_band | — |
| [`db/migrations/versions/0017_sim441_etl_hardening.py`](../../db/migrations/versions/0017_sim441_etl_hardening.py) | 174 | sim441_etl_hardening | — |
| [`db/migrations/versions/0018_sim502_play_events.py`](../../db/migrations/versions/0018_sim502_play_events.py) | 169 | sim502_play_events | — |
| [`db/migrations/versions/0019_sim528_savant_raw_tables.py`](../../db/migrations/versions/0019_sim528_savant_raw_tables.py) | 218 | sim528_savant_raw_tables | — |
| [`db/migrations/versions/0020_sim534_pitch_tracking_and_asof.py`](../../db/migrations/versions/0020_sim534_pitch_tracking_and_asof.py) | 120 | sim534_pitch_tracking_and_asof | — |
| [`db/migrations/versions/0021_sim534_swing_board_asof.py`](../../db/migrations/versions/0021_sim534_swing_board_asof.py) | 60 | sim534_swing_board_asof | — |
| [`db/migrations/versions/0022_sim421_prop_odds_market_vocabulary.py`](../../db/migrations/versions/0022_sim421_prop_odds_market_vocabulary.py) | 104 | sim421_prop_odds_market_vocabulary | — |
| [`db/migrations/versions/0023_sim545_game_player_stats.py`](../../db/migrations/versions/0023_sim545_game_player_stats.py) | 127 | sim545_game_player_stats | — |
| [`db/migrations/versions/0024_sim421_game_odds_all_markets.py`](../../db/migrations/versions/0024_sim421_game_odds_all_markets.py) | 114 | sim421_game_odds_all_markets | — |
| [`db/migrations/versions/0025_sim427_game_bullpen.py`](../../db/migrations/versions/0025_sim427_game_bullpen.py) | 61 | sim427_game_bullpen | — |
| [`db/migrations/versions/0026_sim531_savant_running_game.py`](../../db/migrations/versions/0026_sim531_savant_running_game.py) | 114 | sim531_savant_running_game | — |
| [`db/migrations/versions/0027_sim532_savant_oaa_and_jump.py`](../../db/migrations/versions/0027_sim532_savant_oaa_and_jump.py) | 112 | sim532_savant_oaa_and_jump | — |
| [`db/migrations/versions/0028_sim555_odds_book_line_stamp.py`](../../db/migrations/versions/0028_sim555_odds_book_line_stamp.py) | 84 | sim555_odds_book_line_stamp | — |
| [`db/migrations/versions/0029_sim519_live_slate.py`](../../db/migrations/versions/0029_sim519_live_slate.py) | 160 | sim519_live_slate | — |
| [`db/migrations/versions/0030_whatif_runs.py`](../../db/migrations/versions/0030_whatif_runs.py) | 66 | whatif_runs | — |
| [`db/migrations/versions/0031_sim582_odds_archive_last_seen.py`](../../db/migrations/versions/0031_sim582_odds_archive_last_seen.py) | 57 | sim582_odds_archive_last_seen | — |
| [`db/migrations/versions/0032_sim708_book_names.py`](../../db/migrations/versions/0032_sim708_book_names.py) | 185 | sim708_book_names | — |

<a id="stage-8"></a>

## 8. Running many games and reading the results

The worker pool and the code that turns 100 games into win odds, prop distributions and market prices. The [review path](code-review-path.md#stage-8) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`simulation/simulate_matchup.py`](../../simulation/simulate_matchup.py) | 267 | The one way in: a game id to a finished batch of simulated games. | 17: `test_simulate_matchup.py`, `test_sim_jobs.py`, `test_api_games.py` +14 |
| [`simulation/setup/resolve_lineup.py`](../../simulation/setup/resolve_lineup.py) | 998 | Resolve a game's lineups and substitutions into the GameState the loop starts from. | 10: `test_api_games.py`, `test_api_betting.py`, `test_fielder_map.py` +7 |
| [`simulation/setup/resolve_pen.py`](../../simulation/setup/resolve_pen.py) | 301 | The pen's facts from the official box score and the MLB API's per-game bullpen listing. | 1: `test_bullpen_usage.py` |
| [`simulation/setup/build_game_inputs.py`](../../simulation/setup/build_game_inputs.py) | 1,158 | Build one game's inputs: the `simulate_game` kwargs, the park factor and the managers. | 16: `test_sim_jobs.py`, `test_sim_kwargs.py`, `test_fence_stage.py` +13 |
| [`simulation/setup/__init__.py`](../../simulation/setup/__init__.py) | 10 | Step 9, set up the matchup: everything a game needs before its first pitch. | 2: `test_bullpen_usage.py`, `test_bundle_worker_and_boot.py` |
| [`simulation/make_workers.py`](../../simulation/make_workers.py) | 629 | The production machine factory for the batch runner. | 18: `test_ibb_rates.py`, `test_fence_stage.py`, `test_pool_cutoff.py` +15 |
| [`simulation/run_batch.py`](../../simulation/run_batch.py) | 1,253 | The parallel Monte-Carlo batch runner. | 32: `test_sim_jobs.py`, `test_game_feed.py`, `test_api_games.py` +29 |
| [`simulation/outputs/summarize_runs.py`](../../simulation/outputs/summarize_runs.py) | 368 | The aggregate of N simulated games of one matchup. | 15: `test_api_schemas.py`, `test_cache_codec.py`, `test_inning_grid.py` +12 |
| [`simulation/outputs/linescore.py`](../../simulation/outputs/linescore.py) | 255 | The per-inning linescore and each team's runs, hits and errors (R/H/E). | 5: `test_linescore.py`, `test_inning_grid.py`, `test_api_game_card.py` +2 |
| [`simulation/outputs/pitcher_decisions.py`](../../simulation/outputs/pitcher_decisions.py) | 326 | The winning, losing and save pitchers of one game. | 4: `test_pitcher_decisions.py`, `test_play_pitcher_decisions.py`, `test_api_game_card.py` +1 |
| [`simulation/outputs/prop_distributions.py`](../../simulation/outputs/prop_distributions.py) | 511 | One probability distribution per player and prop over the N games of a run. | 19: `test_prop_distributions.py`, `test_sim_jobs.py`, `test_api_games.py` +16 |
| [`simulation/outputs/game_market_prices.py`](../../simulation/outputs/game_market_prices.py) | 394 | The simulator's price of every game market the book posts. | 5: `test_inning_grid.py`, `test_odds_readers.py`, `test_segment_edges.py` +2 |
| [`simulation/outputs/win_probability.py`](../../simulation/outputs/win_probability.py) | 389 | The calibrated game win probability. | 10: `test_win_probability.py`, `test_api_betting.py`, `test_api_schemas.py` +7 |
| [`simulation/what_if.py`](../../simulation/what_if.py) | 179 | Managerial changes on a start state (the game page's "what if"). | 1: `test_game_page_whatif.py` |
| [`simulation/outputs/record_plays.py`](../../simulation/outputs/record_plays.py) | 260 | Capture the ordered PlayResult stream of ONE game. | 10: `test_cache_codec.py`, `test_inning_grid.py`, `test_replay_store.py` +7 |
| [`simulation/outputs/field_snapshots.py`](../../simulation/outputs/field_snapshots.py) | 523 | The data shapes of the field graphic, the play-by-play and the override. | 8: `test_sim_store.py`, `test_api_schemas.py`, `test_fielder_map.py` +5 |
| [`simulation/outputs/cache_codec.py`](../../simulation/outputs/cache_codec.py) | 72 | The JSON codec of the Redis sim cache. | 1: `test_cache_codec.py` |
| [`simulation/outputs/__init__.py`](../../simulation/outputs/__init__.py) | 14 | Step 11, summarize the runs: what a batch of games becomes. | 3: `test_cache_codec.py`, `test_replay_store.py`, `test_projections_on_pool.py` |
| [`db/sim_store.py`](../../db/sim_store.py) | 917 | The durable store of the sim results and the pitch snapshots (SIM-356). | 5: `test_sim_store.py`, `test_replay_store.py`, `test_api_game_card.py` +2 |

<a id="stage-9"></a>

## 9. Odds and betting

Where the bookmakers' prices come from, and how the model's numbers become edges. The [review path](code-review-path.md#stage-9) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`betting/markets.py`](../../betting/markets.py) | 350 | Our market names and our book names: the vocabulary every odds reader and writer shares. | 16: `test_segment_markets.py`, `test_odds_game_markets.py`, `test_odds_matcher.py` +13 |
| [`betting/bettingpros/fetch_odds.py`](../../betting/bettingpros/fetch_odds.py) | 1,489 | Get BettingPros' odds for an MLB game and build one row per book. | 11: `test_odds_matcher.py`, `test_odds_writers.py`, `test_odds_vocabulary.py` +8 |
| [`betting/validate_odds.py`](../../betting/validate_odds.py) | 361 | The load guard: it refuses an odds row that cannot be one bet. | 10: `test_betting_load.py`, `test_odds_matcher.py`, `test_odds_writers.py` +7 |
| [`betting/load_odds_to_db.py`](../../betting/load_odds_to_db.py) | 416 | Load the odds into the database: fetch, check, write, and stamp the closing lines. | 11: `test_odds_hash.py`, `test_betting_load.py`, `test_odds_writers.py` +8 |
| [`betting/find_prop_roles.py`](../../betting/find_prop_roles.py) | 83 | Find the players whose props a game needs, and whether each one pitches or bats. | 5: `test_betting_load.py`, `test_odds_writers.py`, `test_live_pipeline.py` +2 |
| [`betting/load_current_odds.py`](../../betting/load_current_odds.py) | 163 | One game's current lines, every book: the live service's odds load. | 1: `test_odds_writers.py` |
| [`betting/historical_loader.py`](../../betting/historical_loader.py) | 400 | Load the closing odds of finished games: the nightly pass, the backfills and the repairs. | 4: `test_odds_writers.py`, `test_odds_vocabulary.py`, `test_odds_closing_rows.py` +1 |
| [`betting/pricing.py`](../../betting/pricing.py) | 611 | The betting layer: compare the simulator's probabilities with the market's prices. | 11: `test_bet_signal_pricing.py`, `test_bet_signal.py`, `test_api_schemas.py` +8 |
| [`betting/__init__.py`](../../betting/__init__.py) | 12 | The betting layer: the odds from BettingPros, their checks and load, and the pricing. | 1: `test_odds_vocabulary.py` |

<a id="stage-10"></a>

## 10. The API

The FastAPI app: its boot, the login, the routes the frontend calls and the run jobs. The [review path](code-review-path.md#stage-10) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`api/app/main.py`](../../api/app/main.py) | 485 | The FastAPI app of the MLB Baseball Simulation Platform: the app factory and its lifespan. | 6: `test_api_main_wiring.py`, `test_sim_kwargs.py`, `test_api_auth_session.py` +3 |
| [`api/app/startup.py`](../../api/app/startup.py) | 458 | The startup and shutdown steps of the app's lifespan (`api/app/main.py`) that no test patches. | — |
| [`api/app/env_check.py`](../../api/app/env_check.py) | 68 | The environment check the app runs first at startup. | 1: `test_route_auth_coverage.py` |
| [`api/app/middleware.py`](../../api/app/middleware.py) | 49 | The app's own response middleware. | — |
| [`api/app/state.py`](../../api/app/state.py) | 471 | The builders of the resources the lifespan (`api/app/main.py`) attaches to `app.state`: | 6: `test_api_state.py`, `test_sql_console_pool.py`, `test_similarity_endpoint.py` +3 |
| [`api/app/auth.py`](../../api/app/auth.py) | 655 | The API's security primitives: the login check, the rate limit, the latency window and the CORS allowlist. | 12: `test_api_auth.py`, `test_api_auth_session.py`, `test_route_auth_coverage.py` +9 |
| [`api/app/errors.py`](../../api/app/errors.py) | 59 | The app's exception handling: a structured error envelope for a 500. | 1: `test_api_error_envelope.py` |
| [`api/app/serialization.py`](../../api/app/serialization.py) | 140 | The array-safe JSON helper of the API's response models. | 6: `test_api_schemas.py`, `test_cache_codec.py`, `test_inning_grid.py` +3 |
| [`api/app/sim_jobs.py`](../../api/app/sim_jobs.py) | 365 | One simulation run per game: the job registry. | 2: `test_sim_jobs.py`, `test_game_page_whatif.py` |
| [`api/app/bundle_watch.py`](../../api/app/bundle_watch.py) | 143 | The app picks up a nightly rebuild by restarting itself. | 2: `test_bundle_versions.py`, `test_bundle_worker_and_boot.py` |
| [`api/routes/__init__.py`](../../api/routes/__init__.py) | 12 | The API's routers. | 6: `test_segment_edges.py`, `test_metrics_endpoint.py`, `test_read_only_routes.py` +3 |
| [`api/routes/_common.py`](../../api/routes/_common.py) | 106 | The small helpers that several route modules share. | 2: `test_api_data_health.py`, `test_read_only_routes.py` |
| [`api/routes/game.py`](../../api/routes/game.py) | 1,556 | The game routes (prefix `/api/games`) and the simulation seam they share. | 18: `test_game_feed.py`, `test_api_games.py`, `test_api_game_card.py` +15 |
| [`api/routes/slate.py`](../../api/routes/slate.py) | 651 | The day slate and the status card of one game. | 2: `test_slate_endpoint.py`, `test_api_games.py` |
| [`api/routes/game_feed.py`](../../api/routes/game_feed.py) | 394 | The real game: the league's per-game feed and the live service's stored state. | 2: `test_game_feed.py`, `test_api_games.py` |
| [`api/routes/game_runs.py`](../../api/routes/game_runs.py) | 172 | The reads of a game's simulation runs (the durable `sim.sim_runs` rows). | — |
| [`api/routes/game_models.py`](../../api/routes/game_models.py) | 592 | The request and response models of the game routes (`/api/games`). | 4: `test_game_feed.py`, `test_api_games.py`, `test_inning_grid.py` +1 |
| [`api/routes/betting.py`](../../api/routes/betting.py) | 606 | The betting routes (prefix `/api/betting`). | 8: `test_api_betting.py`, `test_segment_edges.py`, `test_api_end_to_end.py` +5 |
| [`api/routes/betting_pricing.py`](../../api/routes/betting_pricing.py) | 875 | The edge math of /edges and /signals: the prices of each market and the edge report of each side. | 2: `test_segment_edges.py`, `test_odds_live_pages.py` |
| [`api/routes/betting_stored_odds.py`](../../api/routes/betting_stored_odds.py) | 411 | The stored price source of the betting routes: every book's stored line for a game. | 3: `test_segment_edges.py`, `test_odds_last_seen.py`, `test_odds_live_pages.py` |
| [`api/routes/betting_card.py`](../../api/routes/betting_card.py) | 177 | The book's pregame lines for a slate card. | 1: `test_slate_card_odds.py` |
| [`api/routes/auth.py`](../../api/routes/auth.py) | 181 | The browser session's login, status and logout. | 1: `test_route_auth_coverage.py` |
| [`api/routes/metrics.py`](../../api/routes/metrics.py) | 633 | The Prometheus metrics endpoint. | 3: `test_metrics_endpoint.py`, `test_backup_age_gauge.py`, `test_route_auth_coverage.py` |
| [`api/schemas/__init__.py`](../../api/schemas/__init__.py) | 87 | The API's response models: the wire contract of the simulation and betting outputs. | 5: `test_sim_jobs.py`, `test_api_schemas.py`, `test_inning_grid.py` +2 |
| [`api/schemas/_base.py`](../../api/schemas/_base.py) | 20 | The base of every response model. | — |
| [`api/schemas/game_card.py`](../../api/schemas/game_card.py) | 181 | The game card of a stored game: the linescore (`simulation.linescore`) and the pitcher decisions (`simulation.pitcher_decisions`). | — |
| [`api/schemas/live.py`](../../api/schemas/live.py) | 57 | The live service's stored game state (`GET /api/games/{game_pk}/live`). | — |
| [`api/schemas/markets.py`](../../api/schemas/markets.py) | 133 | The models of `betting`: the edge report and the bet signal. | — |
| [`api/schemas/props.py`](../../api/schemas/props.py) | 180 | The per-player prop models: the boxscore card (each player's prop means over a run) and the prop-edge response (one player's prop distribution and edge). | — |
| [`api/schemas/snapshots.py`](../../api/schemas/snapshots.py) | 264 | The models of `simulation.snapshots`: a player reference, the field at a pitch, the play-by-play and the baseline-versus-override delta. | — |
| [`api/schemas/summary.py`](../../api/schemas/summary.py) | 171 | The models of `simulation.results`: the confidence interval and the game summary. | — |
| [`api/routes/similarity/similarity.py`](../../api/routes/similarity/similarity.py) | 482 | The pitcher similarity explorer. | 2: `test_similarity_endpoint.py`, `test_route_auth_coverage.py` |
| [`api/routes/similarity/similarity_explorer.py`](../../api/routes/similarity/similarity_explorer.py) | 726 | The similarity explorer across all eleven engines. | 2: `test_similarity_explorer_adapters.py`, `test_route_auth_coverage.py` |
| [`api/routes/data_lab/__init__.py`](../../api/routes/data_lab/__init__.py) | 1 | The Data Lab routes: the statistics, the SQL console and its one read-only path, and the assistant. | 4: `test_game_type_filter.py`, `test_read_only_routes.py`, `test_route_auth_coverage.py` +1 |
| [`api/routes/data_lab/ai_assistant.py`](../../api/routes/data_lab/ai_assistant.py) | 367 | The Data Lab's AI assistant (optional; on only with ANTHROPIC_API_KEY). | 3: `test_sql_console_pool.py`, `test_route_auth_coverage.py`, `test_pitch_result_vocabulary.py` |
| [`api/routes/data_lab/analytics.py`](../../api/routes/data_lab/analytics.py) | 463 | The Data Lab's summary analytics over raw.pitches. | 4: `test_game_type_filter.py`, `test_read_only_routes.py`, `test_route_auth_coverage.py` +1 |
| [`api/routes/data_lab/data_health.py`](../../api/routes/data_lab/data_health.py) | 118 | The data-freshness route of the UI. | 3: `test_api_data_health.py`, `test_read_only_routes.py`, `test_route_auth_coverage.py` |
| [`api/routes/data_lab/players.py`](../../api/routes/data_lab/players.py) | 155 | The player name typeahead and a player's identity, for the Data Lab and the similarity UI. | 2: `test_read_only_routes.py`, `test_route_auth_coverage.py` |
| [`api/routes/data_lab/schema_introspect.py`](../../api/routes/data_lab/schema_introspect.py) | 95 | The read-only schema tree for the Data Lab's schema browser and the AI assistant. | 2: `test_read_only_routes.py`, `test_route_auth_coverage.py` |
| [`api/routes/data_lab/sql_runner.py`](../../api/routes/data_lab/sql_runner.py) | 104 | The Data Lab's SQL console: read-only ad-hoc SQL. | 3: `test_read_only_routes.py`, `test_sql_console_pool.py`, `test_route_auth_coverage.py` |
| [`api/routes/data_lab/sql_safety.py`](../../api/routes/data_lab/sql_safety.py) | 700 | The one read-only SQL path of the Data Lab. | 4: `test_sql_safety.py`, `test_api_main_wiring.py`, `test_read_only_routes.py` +1 |
| [`api/routes/similarity/__init__.py`](../../api/routes/similarity/__init__.py) | 1 | The Similarity Explorer routes: the engine query and the explorer panels. | 1: `test_route_auth_coverage.py` |
| [`api/__init__.py`](../../api/__init__.py) | 0 | Package marker. | — |
| [`api/app/__init__.py`](../../api/app/__init__.py) | 1 | The app: its boot, its state, the login, the middleware, the error answers and the run jobs. | 3: `test_trusted_proxy.py`, `test_bundle_versions.py`, `test_bundle_worker_and_boot.py` |

<a id="stage-11"></a>

## 11. Game day: the live service

The service that follows today's games, writes the posted lineups and pushes updates. The [review path](code-review-path.md#stage-11) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`live/run_live.py`](../../live/run_live.py) | 71 | The live service's entry point (the live slate, SIM-519; decision D2). | — |
| [`live/follow_games.py`](../../live/follow_games.py) | 863 | The game follower: every 30 seconds, act on each game's status. | 15: `test_live_bridge.py`, `test_odds_writers.py`, `test_live_pipeline.py` +12 |
| [`live/app.py`](../../live/app.py) | 178 | The live service's own small web app, and the browser socket route. | 6: `test_live_bridge.py`, `test_live_pipeline.py`, `test_api_end_to_end.py` +3 |
| [`live/settings.py`](../../live/settings.py) | 72 | The live service's settings: the MLB socket address, the poll and reconnect intervals, the cache lifetimes, the re-simulation cooldown and the odds cadences. | 4: `test_odds_writers.py`, `test_live_pipeline.py`, `test_odds_vocabulary.py` +1 |
| [`live/mlb_socket.py`](../../live/mlb_socket.py) | 86 | The league's change signal: the client of MLB's push socket for one live game. | — |
| [`live/broadcast.py`](../../live/broadcast.py) | 261 | The bridge between the live service and the browsers (the live slate, SIM-519). | 5: `test_live_bridge.py`, `test_odds_writers.py`, `test_live_pipeline.py` +2 |

<a id="stage-12"></a>

## 12. The frontend

The React app: the day slate, the game page, the Data Lab and the similarity explorer. The [review path](code-review-path.md#stage-12) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`frontend/index.html`](../../frontend/index.html) | 14 | The HTML page that loads the React app. | — |
| [`frontend/src/main.tsx`](../../frontend/src/main.tsx) | 23 | The frontend's entry point: it loads the bundled fonts and the styles, then mounts the React app. | — |
| [`frontend/src/App.tsx`](../../frontend/src/App.tsx) | 126 | AppShell — reads the auth state from the AuthProvider. | — |
| [`frontend/src/contexts/AuthContext.tsx`](../../frontend/src/contexts/AuthContext.tsx) | 126 | AuthContext.tsx — the auth state (authenticated, loading) and the auth actions (login, logout) for the whole component tree. | — |
| [`frontend/src/api/http.ts`](../../frontend/src/api/http.ts) | 75 | http.ts — the JSON request helpers every API client uses, and the error they throw. | — |
| [`frontend/src/api/typed.ts`](../../frontend/src/api/typed.ts) | 37 | typed.ts — the typed API surface, read from the generated OpenAPI schema. | — |
| [`frontend/src/api/assistant.ts`](../../frontend/src/api/assistant.ts) | 96 | assistant.ts — the streaming client (server-sent events) for the AI assistant (api/routes/data_lab/ai_assistant.py). | — |
| [`frontend/src/api/auth.ts`](../../frontend/src/api/auth.ts) | 50 | auth.ts — the browser's auth API client. | — |
| [`frontend/src/api/betting.ts`](../../frontend/src/api/betting.ts) | 138 | betting.ts — the client of the betting routes (/api/betting): the edges, the signals and the slate card's lines. | — |
| [`frontend/src/api/games.ts`](../../frontend/src/api/games.ts) | 692 | games.ts — the browser's client of the game routes (/api/games). | — |
| [`frontend/src/api/lab.ts`](../../frontend/src/api/lab.ts) | 171 | lab.ts — the browser's client for the Data Lab: the summary analytics, the data freshness, the schema tree, the read-only SQL runner and the AI-assistant capability probe. | — |
| [`frontend/src/api/players.ts`](../../frontend/src/api/players.ts) | 25 | players.ts — the name typeahead and the player identity client (api/routes/data_lab/players.py). | — |
| [`frontend/src/api/schema.d.ts`](../../frontend/src/api/schema.d.ts) | 4,986 | The TypeScript types of every API route and response (generated from openapi.json by `npm run gen:api`). | — |
| [`frontend/src/api/similarity.ts`](../../frontend/src/api/similarity.ts) | 153 | similarity.ts — the client for the Similarity Explorer (api/routes/similarity/similarity_explorer.py). | — |
| [`frontend/src/api/unauthorized.ts`](../../frontend/src/api/unauthorized.ts) | 22 | unauthorized.ts — the one signal that a data request came back 401 (no valid credential). | — |
| [`frontend/src/pages/DaySummaryPage.tsx`](../../frontend/src/pages/DaySummaryPage.tsx) *+ css* | 196 | DaySummaryPage.tsx — the Daily Diamond day slate. | — |
| [`frontend/src/components/slate/CardDetail.tsx`](../../frontend/src/components/slate/CardDetail.tsx) *+ css* | 514 | CardDetail.tsx — the open Daily Diamond card. | — |
| [`frontend/src/components/slate/CardField.tsx`](../../frontend/src/components/slate/CardField.tsx) *+ css* | 91 | CardField.tsx — the design's "On the field" diagram. | — |
| [`frontend/src/components/slate/DatePicker.tsx`](../../frontend/src/components/slate/DatePicker.tsx) *+ css* | 126 | DatePicker.tsx — the design's date control: ‹ and › step a day, the date button opens a month calendar, and "Today" shows when the slate is on another day. | — |
| [`frontend/src/components/slate/TeamBlock.tsx`](../../frontend/src/components/slate/TeamBlock.tsx) *+ css* | 43 | TeamBlock.tsx — one club on a Daily Diamond card: the logo, the colour chip with the abbreviation, the name and the record. | — |
| [`frontend/src/components/slate/cardText.ts`](../../frontend/src/components/slate/cardText.ts) | 54 | cardText.ts — the words on a Daily Diamond card's header: the state tag, the line under the score and our sim line. | — |
| [`frontend/src/components/slate/format.ts`](../../frontend/src/components/slate/format.ts) | 108 | format.ts — the Daily Diamond text helpers. | — |
| [`frontend/src/components/slate/slate.ts`](../../frontend/src/components/slate/slate.ts) | 25 | slate.ts — the slate's order and refresh interval. | — |
| [`frontend/src/pages/GamePage.tsx`](../../frontend/src/pages/GamePage.tsx) *+ css* | 444 | GamePage.tsx — the game page at /game/:gamePk. | — |
| [`frontend/src/components/games/ActualPlayByPlay.tsx`](../../frontend/src/components/games/ActualPlayByPlay.tsx) *+ css* | 133 | ActualPlayByPlay.tsx — the real game's play-by-play (the game page). | — |
| [`frontend/src/components/games/BettingCard.tsx`](../../frontend/src/components/games/BettingCard.tsx) *+ css* | 289 | BettingCard.tsx — the game page's betting card. | — |
| [`frontend/src/components/games/BoxscorePanel.tsx`](../../frontend/src/components/games/BoxscorePanel.tsx) *+ css* | 345 | BoxscorePanel.tsx — the per-player projections of the game page. | — |
| [`frontend/src/components/games/GameCard.tsx`](../../frontend/src/components/games/GameCard.tsx) *+ css* | 105 | GameCard.tsx — the Daily Diamond slate card. | — |
| [`frontend/src/components/games/PlayByPlayList.tsx`](../../frontend/src/components/games/PlayByPlayList.tsx) *+ css* | 208 | PlayByPlayList.tsx — the pitch-by-pitch scroll of a simulated game, grouped into plate appearances (PAs). | — |
| [`frontend/src/components/games/PropDistributionChart.tsx`](../../frontend/src/components/games/PropDistributionChart.tsx) *+ css* | 114 | PropDistributionChart.tsx — a compact bar chart of a prop's PMF (its probability of each outcome). | — |
| [`frontend/src/components/games/SimulationCard.tsx`](../../frontend/src/components/games/SimulationCard.tsx) *+ css* | 208 | SimulationCard.tsx — one simulation run per game. | — |
| [`frontend/src/components/games/WhatIfPanel.tsx`](../../frontend/src/components/games/WhatIfPanel.tsx) *+ css* | 527 | WhatIfPanel.tsx — go back to a plate appearance of the real game, make managerial changes, and simulate the rest of the game from there. | — |
| [`frontend/src/components/graphics/LinescoreGraphic.tsx`](../../frontend/src/components/graphics/LinescoreGraphic.tsx) *+ css* | 98 | LinescoreGraphic.tsx — the classic baseball linescore: a per-inning run grid and each team's Runs / Hits / Errors totals. | — |
| [`frontend/src/components/graphics/index.ts`](../../frontend/src/components/graphics/index.ts) | 3 | The graphics components' barrel export. | — |
| [`frontend/src/hooks/useAsync.ts`](../../frontend/src/hooks/useAsync.ts) | 40 | useAsync.ts — a small data-fetch hook. | — |
| [`frontend/src/hooks/useGameSocket.ts`](../../frontend/src/hooks/useGameSocket.ts) | 181 | useGameSocket.ts — the hook for the per-game live WebSocket. | — |
| [`frontend/src/pages/AssistantPage.tsx`](../../frontend/src/pages/AssistantPage.tsx) | 205 | AssistantPage.tsx — the Data Lab's AI assistant chat. | — |
| [`frontend/src/pages/ConsolePage.tsx`](../../frontend/src/pages/ConsolePage.tsx) | 271 | ConsolePage.tsx — the Data Lab's read-only SQL console. | — |
| [`frontend/src/pages/DataLabLayout.tsx`](../../frontend/src/pages/DataLabLayout.tsx) | 39 | DataLabLayout.tsx — the Data Lab shell: a persistent segmented tab control (Summary · SQL Console · AI Assistant) over a nested &lt;Outlet/&gt;. | — |
| [`frontend/src/pages/EngineExplorerPage.tsx`](../../frontend/src/pages/EngineExplorerPage.tsx) | 302 | EngineExplorerPage.tsx — one similarity engine's explorer. | — |
| [`frontend/src/pages/EngineIndexPage.tsx`](../../frontend/src/pages/EngineIndexPage.tsx) | 86 | EngineIndexPage.tsx — the Similarity Explorer's engine chooser. | — |
| [`frontend/src/pages/PlayerDetailPage.tsx`](../../frontend/src/pages/PlayerDetailPage.tsx) | 91 | PlayerDetailPage.tsx — the cross-engine hub for one player: the identity, the seasons on file, and a card per relevant similarity engine. | — |
| [`frontend/src/pages/SituationFinderPage.tsx`](../../frontend/src/pages/SituationFinderPage.tsx) | 155 | SituationFinderPage.tsx — the honest home for the KDTree situation engine (a nearest-neighbour search over game states): it compares GAME STATES, not players, and returns a DISTANCE (lower = more similar), not a 0–1 s... | — |
| [`frontend/src/pages/SummaryPage.tsx`](../../frontend/src/pages/SummaryPage.tsx) | 291 | SummaryPage.tsx — the descriptive dashboard over raw.pitches. | — |
| [`frontend/src/pages/assistant.module.css`](../../frontend/src/pages/assistant.module.css) | 198 | assistant.module.css — the Data Lab's AI assistant page. | — |
| [`frontend/src/pages/console.module.css`](../../frontend/src/pages/console.module.css) | 245 | console.module.css — the Data Lab's SQL Console page. | — |
| [`frontend/src/pages/dataLab.module.css`](../../frontend/src/pages/dataLab.module.css) | 140 | dataLab.module.css — the shared styles of the Data Lab pages. | — |
| [`frontend/src/pages/similarity.module.css`](../../frontend/src/pages/similarity.module.css) | 213 | similarity.module.css — the shared styles of the Similarity Explorer pages. | — |
| [`frontend/src/components/auth/LoginPage.tsx`](../../frontend/src/components/auth/LoginPage.tsx) *+ css* | 91 | LoginPage.tsx — the full-page login screen. | — |
| [`frontend/src/components/charts/charts.module.css`](../../frontend/src/components/charts/charts.module.css) | 204 | charts.module.css — the hand-rolled chart system. | — |
| [`frontend/src/components/charts/index.tsx`](../../frontend/src/components/charts/index.tsx) | 321 | charts/index.tsx — one hand-rolled chart system for the Data Lab and the | — |
| [`frontend/src/components/lab/ResultGrid.tsx`](../../frontend/src/components/lab/ResultGrid.tsx) *+ css* | 114 | ResultGrid.tsx — a dense, sortable result table. | — |
| [`frontend/src/components/lab/StatTile.tsx`](../../frontend/src/components/lab/StatTile.tsx) *+ css* | 39 | StatTile.tsx — a tile with a label, a big monospace number and an optional context line. | — |
| [`frontend/src/components/lab/csv.ts`](../../frontend/src/components/lab/csv.ts) | 20 | csv.ts — the client-side CSV export of a result set. | — |
| [`frontend/src/components/lab/starterQueries.ts`](../../frontend/src/components/lab/starterQueries.ts) | 153 | starterQueries.ts — the curated, ready-to-run example queries that seed the | — |
| [`frontend/src/components/lab/states.tsx`](../../frontend/src/components/lab/states.tsx) *+ css* | 82 | states.tsx — the shared loading / empty / error / engine-warming / not-configured states of the Data Lab and the Similarity Explorer. | — |
| [`frontend/src/components/similarity/CompTable.tsx`](../../frontend/src/components/similarity/CompTable.tsx) *+ css* | 82 | CompTable.tsx — the ranked comps grid: the rank, the player (→ /player/:id), the season, a composite bar, a mini-bar per sub-score and the sample size that drives the confidence discount. | — |
| [`frontend/src/components/similarity/ComponentScoreBars.tsx`](../../frontend/src/components/similarity/ComponentScoreBars.tsx) *+ css* | 77 | ComponentScoreBars.tsx — the core breakdown: one weighted bar per component sub-score (the fill is the raw 0..1 value; a faint tick marks the sub-score's weight), a composite header and an honest footnote. | — |
| [`frontend/src/components/similarity/PlayerSearchInput.tsx`](../../frontend/src/components/similarity/PlayerSearchInput.tsx) *+ css* | 145 | PlayerSearchInput.tsx — the debounced name type-ahead over /api/players/search (a pg_trgm search of raw.players). | — |
| [`frontend/src/components/ui/Badge.tsx`](../../frontend/src/components/ui/Badge.tsx) *+ css* | 61 | Badge — the design system's compact status indicator. | — |
| [`frontend/src/components/ui/Card.tsx`](../../frontend/src/components/ui/Card.tsx) *+ css* | 71 | Card — the design system's surface container, with an optional title and a header slot. | — |
| [`frontend/src/components/ui/Drawer.tsx`](../../frontend/src/components/ui/Drawer.tsx) *+ css* | 63 | Drawer — the design system's slide-over panel from the right edge (a full-width bottom sheet on mobile). | — |
| [`frontend/src/components/ui/Panel.tsx`](../../frontend/src/components/ui/Panel.tsx) *+ css* | 106 | Panel — the design system's content section. | — |
| [`frontend/src/components/ui/index.ts`](../../frontend/src/components/ui/index.ts) | 18 | The design system's primitives — the barrel export. | — |
| [`frontend/src/styles/global.css`](../../frontend/src/styles/global.css) | 284 | global.css — the base reset, the app shell and a few utility classes. | — |
| [`frontend/src/styles/tokens.css`](../../frontend/src/styles/tokens.css) | 208 | tokens.css — the design system's tokens. | — |
| [`frontend/src/teams.ts`](../../frontend/src/teams.ts) | 59 | teams.ts — the 30 MLB clubs by MLB team id. | — |
| [`frontend/src/vite-env.d.ts`](../../frontend/src/vite-env.d.ts) | 6 | / &lt;reference types="vite/client" /&gt; | — |
| [`frontend/e2e/gamepage.spec.ts`](../../frontend/e2e/gamepage.spec.ts) | 308 | gamepage.spec.ts — the game page's real game, what-if panel and collapsible panels. | — |
| [`frontend/e2e/simulation.spec.ts`](../../frontend/e2e/simulation.spec.ts) | 152 | simulation.spec.ts — one simulation run per game. | — |
| [`frontend/e2e/slate.spec.ts`](../../frontend/e2e/slate.spec.ts) | 339 | slate.spec.ts — the Daily Diamond slate. | — |
| [`frontend/e2e/smoke.spec.ts`](../../frontend/e2e/smoke.spec.ts) | 326 | smoke.spec.ts — the frontend's cross-browser smoke tests. | — |
| [`frontend/.eslintrc.cjs`](../../frontend/.eslintrc.cjs) | 26 | The ESLint rules for the frontend source. | — |
| [`frontend/Dockerfile`](../../frontend/Dockerfile) | 40 | Frontend image — SIM-401 | — |
| [`frontend/Dockerfile.dockerignore`](../../frontend/Dockerfile.dockerignore) | 23 | The files the frontend image build leaves out. | — |
| [`frontend/openapi.json`](../../frontend/openapi.json) | 9,733 | The API contract snapshot (generated by scripts/export_openapi.py; the frontend's types come from it). | — |
| [`frontend/package.json`](../../frontend/package.json) | 40 | The frontend's npm manifest: its dependencies and its scripts (dev, build, lint, e2e, gen:api). | — |
| [`frontend/playwright.config.ts`](../../frontend/playwright.config.ts) | 38 | Playwright config — SIM-400 | — |
| [`frontend/scripts/fetch-logos.mjs`](../../frontend/scripts/fetch-logos.mjs) | 23 | fetch-logos.mjs — SIM-519 Part T. | — |
| [`frontend/tsconfig.json`](../../frontend/tsconfig.json) | 31 | The TypeScript compiler settings for the frontend source. | — |
| [`frontend/tsconfig.node.json`](../../frontend/tsconfig.node.json) | 11 | The TypeScript settings for the Vite config file. | — |
| [`frontend/vite.config.ts`](../../frontend/vite.config.ts) | 57 | The Vite build and dev-server settings, including the proxy to the API. | — |

<a id="stage-13"></a>

## 13. Operations: the stack, the nightly jobs, the backups

How the services run, what runs every night, and how the data is backed up. The [review path](code-review-path.md#stage-13) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`docker-compose.yml`](../../docker-compose.yml) | 815 | MLB Baseball Simulation Platform — Docker Compose | — |
| [`Dockerfile`](../../Dockerfile) | 186 | MLB Baseball Simulation Platform — Dockerfile | — |
| [`Makefile`](../../Makefile) | 329 | MLB Baseball Simulation Platform — Makefile | — |
| [`.env.example`](../../.env.example) | 263 | MLB Baseball Simulation Platform — Environment Variables | — |
| [`.env.staging.example`](../../.env.staging.example) | 132 | MLB Baseball Simulation Platform — STAGING environment template | — |
| [`.env.production.example`](../../.env.production.example) | 126 | MLB Baseball Simulation Platform — PRODUCTION environment template | — |
| [`deploy/nginx/nginx.conf`](../../deploy/nginx/nginx.conf) | 293 | MLB Baseball Simulation Platform — nginx reverse proxy | — |
| [`deploy/ofelia/config.ini`](../../deploy/ofelia/config.ini) | 187 | Ofelia scheduler config — the nightly data jobs (docker-native cron). | — |
| [`operations/__init__.py`](../../operations/__init__.py) | 1 | operations — the nightly jobs, the backups and the secrets generator. | — |
| [`operations/jobs/with_mark.sh`](../../operations/jobs/with_mark.sh) | 42 | operations/jobs/with_mark.sh — mark a job as running, run it, record its exit. | — |
| [`operations/jobs/with_retry.sh`](../../operations/jobs/with_retry.sh) | 56 | operations/jobs/with_retry.sh — run a command again after a crash. | — |
| [`operations/jobs/wait_for_ingest.sh`](../../operations/jobs/wait_for_ingest.sh) | 70 | operations/jobs/wait_for_ingest.sh — hold the rebuild until the night's raw-data loads end. | — |
| [`operations/jobs/nightly_closing_lines.sh`](../../operations/jobs/nightly_closing_lines.sh) | 38 | operations/jobs/nightly_closing_lines.sh — load the odds of every finished game that is missing them. | — |
| [`operations/jobs/nightly_rebuild.sh`](../../operations/jobs/nightly_rebuild.sh) | 76 | operations/jobs/nightly_rebuild.sh — rebuild the current season's profiles and the engine bundle. | — |
| [`operations/backup/__init__.py`](../../operations/backup/__init__.py) | 25 | operations/backup — the backups of the three data stores and their off-site copy. | 5: `test_backup_sets.py`, `test_backup_common.py`, `test_backup_offsite.py` +2 |
| [`operations/backup/check_roots.py`](../../operations/backup/check_roots.py) | 121 | operations/backup/check_roots.py — step 1: refuse before any write. | 2: `test_backup_offsite.py`, `test_duckdb_bundle_backup.py` |
| [`operations/backup/common.py`](../../operations/backup/common.py) | 165 | operations/backup/common.py — what the two backup jobs share. | 5: `test_backup_common.py`, `test_backup_sets.py`, `test_backup_offsite.py` +2 |
| [`operations/backup/copy_offsite.py`](../../operations/backup/copy_offsite.py) | 329 | operations/backup/copy_offsite.py — the off-site copy (10:30 UTC): the recipe and the command. | 2: `test_backup_common.py`, `test_backup_offsite.py` |
| [`operations/backup/copy_stores.py`](../../operations/backup/copy_stores.py) | 204 | operations/backup/copy_stores.py — step 4 of the data backup: DuckDB and the bundle into /backups. | 1: `test_duckdb_bundle_backup.py` |
| [`operations/backup/copy_to_offsite.py`](../../operations/backup/copy_to_offsite.py) | 91 | operations/backup/copy_to_offsite.py — step 4 of the off-site copy: one set into /offsite, file by file. | 1: `test_backup_offsite.py` |
| [`operations/backup/duckdb_bundle_backup.py`](../../operations/backup/duckdb_bundle_backup.py) | 248 | operations/backup/duckdb_bundle_backup.py — the data backup (10:00 UTC): the recipe and the command. | 3: `test_duckdb_bundle_backup.py`, `test_backup_sets.py`, `test_backup_common.py` |
| [`operations/backup/find_sets.py`](../../operations/backup/find_sets.py) | 292 | operations/backup/find_sets.py — step 3: the complete sets, and the work to do. | 4: `test_backup_sets.py`, `test_backup_offsite.py`, `test_backup_age_gauge.py` +1 |
| [`operations/backup/prune_sets.py`](../../operations/backup/prune_sets.py) | 129 | operations/backup/prune_sets.py — step 7: dead folders first, old sets last. | 3: `test_backup_common.py`, `test_backup_offsite.py`, `test_duckdb_bundle_backup.py` |
| [`operations/backup/report_status.py`](../../operations/backup/report_status.py) | 197 | operations/backup/report_status.py — step 8: each store's newest set, its age, and the drills. | 3: `test_backup_sets.py`, `test_backup_offsite.py`, `test_backup_age_gauge.py` |
| [`operations/backup/restore_set.py`](../../operations/backup/restore_set.py) | 80 | operations/backup/restore_set.py — repair: put a DuckDB or bundle set back. | — |
| [`operations/backup/schedule_drill.py`](../../operations/backup/schedule_drill.py) | 258 | operations/backup/schedule_drill.py — run the restore drill once a month on each backup folder. | 1: `test_schedule_drill.py` |
| [`operations/backup/seal_set.py`](../../operations/backup/seal_set.py) | 140 | operations/backup/seal_set.py — step 6: the manifest goes last. | 1: `test_backup_offsite.py` |
| [`operations/backup/verify_set.py`](../../operations/backup/verify_set.py) | 184 | operations/backup/verify_set.py — step 5: check that a copy is right. | 2: `test_backup_offsite.py`, `test_duckdb_bundle_backup.py` |
| [`operations/backup/wait_for_quiet.py`](../../operations/backup/wait_for_quiet.py) | 269 | operations/backup/wait_for_quiet.py — step 2: wait until no job writes what this job reads. | 3: `test_backup_common.py`, `test_backup_offsite.py`, `test_duckdb_bundle_backup.py` |
| [`operations/backup/postgres/pg_backup.sh`](../../operations/backup/postgres/pg_backup.sh) | 430 | operations/backup/postgres/pg_backup.sh — the nightly Postgres backup. | — |
| [`operations/backup/postgres/pg_restore.sh`](../../operations/backup/postgres/pg_restore.sh) | 144 | operations/backup/postgres/pg_restore.sh — restore one Postgres backup set into an empty database. | — |
| [`operations/backup/backup_drill.py`](../../operations/backup/backup_drill.py) | 748 | operations/backup/backup_drill.py — prove that a backup set restores. | 2: `test_backup_drill.py`, `test_backup_sets.py` |
| [`db/roles/setup_roles.sh`](../../db/roles/setup_roles.sh) | 79 | SIM-443b: create the two least-privilege Postgres roles and grant them. | — |
| [`db/roles/setup_roles.sql`](../../db/roles/setup_roles.sql) | 72 | SIM-443b: the two least-privilege roles and their grants (idempotent). | — |
| [`operations/gen_secrets.py`](../../operations/gen_secrets.py) | 202 | operations/gen_secrets.py — generate the stack's secrets into `.env`. | 1: `test_gen_secrets.py` |
| [`deploy/monitoring/grafana/baseball_sim_dashboard.json`](../../deploy/monitoring/grafana/baseball_sim_dashboard.json) | 162 | The Grafana dashboard of the app's metrics. | — |
| [`deploy/monitoring/grafana/dashboards.yml`](../../deploy/monitoring/grafana/dashboards.yml) | 24 | Grafana dashboard provider — MLB Baseball Simulation Platform (SIM-374) | — |
| [`deploy/monitoring/grafana/datasource.yml`](../../deploy/monitoring/grafana/datasource.yml) | 22 | Grafana datasource provisioning — MLB Baseball Simulation Platform (SIM-374) | — |
| [`deploy/monitoring/prometheus.yml`](../../deploy/monitoring/prometheus.yml) | 64 | Prometheus scrape configuration — MLB Baseball Simulation Platform (SIM-374) | — |
| [`deploy/monitoring/secrets/app_api_key.example`](../../deploy/monitoring/secrets/app_api_key.example) | 1 | An example of the API key file Prometheus reads to scrape the app. | — |
| [`pyproject.toml`](../../pyproject.toml) | 130 | MLB Baseball Simulation Platform — pyproject.toml | — |
| [`requirements.txt`](../../requirements.txt) | 111 | The Python packages the app image installs. | — |
| [`requirements-dev.txt`](../../requirements-dev.txt) | 48 | The extra Python packages for tests, lint and type checks. | — |
| [`requirements-docs.txt`](../../requirements-docs.txt) | 5 | The packages that build the technical reference website (MkDocs). | — |
| [`mkdocs.yml`](../../mkdocs.yml) | 73 | The MkDocs settings that build the technical reference website from docs/technical/. | — |
| [`.pre-commit-config.yaml`](../../.pre-commit-config.yaml) | 24 | pre-commit configuration | — |
| [`.gitignore`](../../.gitignore) | 180 | MLB Baseball Simulation Platform — .gitignore | — |
| [`.gitattributes`](../../.gitattributes) | 24 | Normalize all text files to LF in the git object store. | — |
| [`.dockerignore`](../../.dockerignore) | 86 | .dockerignore — files excluded from Docker build context | — |

<a id="stage-14"></a>

## 14. Measurement and maintenance tools

The scripts that measure the simulator, rebuild the pools and backfill data. The [review path](code-review-path.md#stage-14) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`validation/__init__.py`](../../validation/__init__.py) | 6 | Step 14: measure the model. | 9: `test_fence_check.py`, `test_filter_cells.py`, `test_fence_counters.py` +6 |
| [`validation/sim_stats.py`](../../validation/sim_stats.py) | 665 | The scaled Monte-Carlo box-score harness. | 2: `test_fence_counters.py`, `test_smoke_outs_gate.py` |
| [`validation/balanced_game_set.py`](../../validation/balanced_game_set.py) | 387 | The BALANCED certifying game set (owner ruling 2026-09-09). | 1: `test_tools_follow_the_pool_window.py` |
| [`validation/accuracy/accuracy_comparison.py`](../../validation/accuracy/accuracy_comparison.py) | 600 | The sim-vs-closing-line accuracy comparison: the platform's validation of the simulator against the market. | 4: `test_accuracy_comparison.py`, `test_accuracy_comparison_props.py`, `test_odds_readers.py` +1 |
| [`validation/accuracy/__init__.py`](../../validation/accuracy/__init__.py) | 27 | The sim-vs-closing-line accuracy comparison, and the tools that read its reports. | 9: `test_sim_kwargs.py`, `test_odds_readers.py`, `test_pair_accuracy.py` +6 |
| [`validation/accuracy/calibrate_markets.py`](../../validation/accuracy/calibrate_markets.py) | 565 | The per-market CALIBRATION LAYER (SIM-548 §5.4 / §7): a map from the simulator's probability to a calibrated one. | 3: `test_odds_readers.py`, `test_market_calibration.py`, `test_accuracy_fit_instruments.py` |
| [`validation/accuracy/confidence.py`](../../validation/accuracy/confidence.py) | 249 | How far a row of a report can be trusted: the cluster bootstrap interval and the stated minimum sample size. | 3: `test_accuracy_comparison.py`, `test_accuracy_minimum_sample.py`, `test_accuracy_hypothetical_return.py` |
| [`validation/accuracy/grading.py`](../../validation/accuracy/grading.py) | 704 | What really happened, and one accuracy record per priced market. | 5: `test_odds_readers.py`, `test_segment_markets.py`, `test_prop_ground_truth.py` +2 |
| [`validation/accuracy/hypothetical_return.py`](../../validation/accuracy/hypothetical_return.py) | 369 | The hypothetical dollar return: an opt-in companion table (`--report-hypothetical-return`) that shows a probability disagreement in money. | 1: `test_accuracy_hypothetical_return.py` |
| [`validation/accuracy/market_skill.py`](../../validation/accuracy/market_skill.py) | 629 | The per-market SKILL table of one production read, and the composite objective between two reads (SIM-548 §5.1). | 3: `test_odds_readers.py`, `test_market_calibration.py`, `test_accuracy_fit_instruments.py` |
| [`validation/accuracy/pair_accuracy.py`](../../validation/accuracy/pair_accuracy.py) | 396 | Pair two accuracy-comparison reports (SIM-518). | 3: `test_pair_accuracy.py`, `test_odds_readers.py`, `test_accuracy_fit_instruments.py` |
| [`validation/accuracy/pricing.py`](../../validation/accuracy/pricing.py) | 565 | The closing prices: the graded book's row of each market, the best price a bettor could take, and the margin that prices a one-sided bet. | 3: `test_odds_readers.py`, `test_segment_markets.py`, `test_accuracy_comparison.py` |
| [`validation/accuracy/records.py`](../../validation/accuracy/records.py) | 257 | The accuracy record, and the market vocabulary every stage shares. | 8: `test_odds_readers.py`, `test_segment_markets.py`, `test_prop_ground_truth.py` +5 |
| [`validation/accuracy/replay.py`](../../validation/accuracy/replay.py) | 785 | Each game's replay and scoring, in one process or across a pool of worker processes. | 5: `test_sim_kwargs.py`, `test_odds_readers.py`, `test_prop_ground_truth.py` +2 |
| [`validation/accuracy/report.py`](../../validation/accuracy/report.py) | 366 | The accuracy table: the records rolled into one row per market, and the text table the run prints. | 4: `test_odds_readers.py`, `test_accuracy_comparison.py`, `test_accuracy_minimum_sample.py` +1 |
| [`validation/accuracy/selection.py`](../../validation/accuracy/selection.py) | 203 | The game selection: which games a run scores, and the frozen inputs it scores them with. | 1: `test_accuracy_comparison.py` |
| [`validation/weight_fit/designed_experiment.py`](../../validation/weight_fit/designed_experiment.py) | 542 | The DESIGNED EXPERIMENT on the full simulator (the accuracy fit, SIM-548 §5.3). | 2: `test_designed_experiment.py`, `test_accuracy_fit_instruments.py` |
| [`validation/weight_fit/__init__.py`](../../validation/weight_fit/__init__.py) | 1 | The designed experiment that fits the weights together (SIM-548). | 2: `test_designed_experiment.py`, `test_accuracy_fit_instruments.py` |
| [`validation/weight_fit/accuracy_baseline_1000.sh`](../../validation/weight_fit/accuracy_baseline_1000.sh) | 30 | The accuracy baseline of production on games 251 to 1,000 of 2024 (the accuracy fit, SIM-548). | — |
| [`validation/weight_fit/accuracy_split_arm.sh`](../../validation/weight_fit/accuracy_split_arm.sh) | 25 | The pitch / pitch-result split as one paired accuracy arm (the accuracy fit, SIM-548). | — |
| [`validation/weight_fit/designed_experiment_run.sh`](../../validation/weight_fit/designed_experiment_run.sh) | 37 | The designed experiment on the full simulator (the accuracy fit, SIM-548; the review's §4 design): four factors as a full 2^4 — the pitch draw's pitcher power 16 / 4, the result draw's pitcher power 16 / 4, the result... | — |
| [`validation/weight_fit/offline_draw_fit.py`](../../validation/weight_fit/offline_draw_fit.py) | 1,060 | The OFFLINE JOINT FIT of the pitch draws' weights against the real outcomes of held-out plays (the accuracy fit, SIM-548 §5.2; v2, 2026-09-15, after the instruments' review). | — |
| [`validation/fence_check.py`](../../validation/fence_check.py) | 1,441 | The certification of the outfield fence (SIM-478/479/480): the fence stage's decision against every real air ball of the pool window, with the thresholds of the plan's §7 (docs/audit/2026-09-20-sim478-480-fence-certif... | 2: `test_fence_check.py`, `test_tools_follow_the_pool_window.py` |
| [`validation/pool_window_census.py`](../../validation/pool_window_census.py) | 313 | Measure the three pool-window options and the pool-referenced frequency centres (the owner's questions of 2026-08-20). | 1: `test_tools_follow_the_pool_window.py` |
| [`validation/props/validate_props.py`](../../validation/props/validate_props.py) | 548 | Validate the simulator's win probabilities + prop PMFs (probability mass functions: the probability of each count) against REAL completed-game outcomes, write a validation report, and (optionally) fit the win-probabil... | 4: `test_validate_props.py`, `test_prop_ground_truth.py`, `test_accuracy_comparison_props.py` +1 |
| [`validation/props/__init__.py`](../../validation/props/__init__.py) | 1 | The prop validation and the win-probability reliability curve. | 4: `test_validate_props.py`, `test_prop_ground_truth.py`, `test_accuracy_comparison_props.py` +1 |
| [`validation/props/ground_truth.py`](../../validation/props/ground_truth.py) | 76 | Read what really happened in a game: the official box score and the plate appearances. | 3: `test_prop_ground_truth.py`, `test_odds_readers.py`, `test_accuracy_comparison_props.py` |
| [`validation/props/prop_validation.py`](../../validation/props/prop_validation.py) | 820 | Validate the simulator's PROBABILITY outputs against real outcomes, and FIT the win-probability reliability curve. | 4: `test_validate_props.py`, `test_boxscore_reader.py`, `test_prop_ground_truth.py` +1 |
| [`validation/backtesting/__init__.py`](../../validation/backtesting/__init__.py) | 16 | Offline validation harnesses: walk-forward backtests on in-memory data. | — |
| [`validation/backtesting/backtester.py`](../../validation/backtesting/backtester.py) | 541 | Score predicted outcome distributions: calibration, accuracy and a walk-forward ablation. | 1: `test_probabilistic_backtester.py` |
| [`validation/backtesting/recency_walk_forward.py`](../../validation/backtesting/recency_walk_forward.py) | 334 | A walk-forward check of the recency weight on a k-nearest-neighbour prediction. | 1: `test_recency_walk_forward.py` |
| [`validation/boxscore_audit.py`](../../validation/boxscore_audit.py) | 469 | The validation study for the official box-score ground truth: how far each per-player total the platform derives from `raw.pitches` sits from the official box score. | 2: `test_boxscore_reader.py`, `test_prop_ground_truth.py` |
| [`validation/measure_filter_cells.py`](../../validation/measure_filter_cells.py) | 1,356 | Measure how full the 2,880 hard-filter cells are (the filter-cell occupancy measurement, SIM-451). | 2: `test_filter_cells.py`, `test_pitch_cell_index.py` |
| [`validation/replay_chi_squared.py`](../../validation/replay_chi_squared.py) | 488 | The historical-replay harness: a chi-squared goodness-of-fit (GOF) test of the simulator's runs per team-game. | 1: `test_replay_chi_squared.py` |
| [`validation/running_game_replay.py`](../../validation/running_game_replay.py) | 1,472 | The running-game replay (the running game on the pitch, SIM-554). | 1: `test_running_game_replay.py` |
| [`scripts/rebuild_pitch_pool.py`](../../scripts/rebuild_pitch_pool.py) | 493 | scripts/rebuild_pitch_pool.py — the pitch-pool rebuild on the foul-tip coding (SIM-553), end to end. | — |
| [`scripts/pitch_pool_rebuild/__init__.py`](../../scripts/pitch_pool_rebuild/__init__.py) | 8 | The steps of the pitch-pool rebuild (`scripts/rebuild_pitch_pool.py`). | — |
| [`scripts/pitch_pool_rebuild/checks.py`](../../scripts/pitch_pool_rebuild/checks.py) | 403 | Step 3, the checks a to e inside the rebuild's transaction, the rollback and the restore. | — |
| [`scripts/pitch_pool_rebuild/common.py`](../../scripts/pitch_pool_rebuild/common.py) | 205 | The constants and the small helpers every step of the pitch-pool rebuild shares: the paths, the files of a whole pitch pool, the expected class moves, the exit codes. | — |
| [`scripts/pitch_pool_rebuild/export.py`](../../scripts/pitch_pool_rebuild/export.py) | 635 | Steps 4 to 6: the bundle copy, the pitch-pool export, the round-trip and the rollback text. | — |
| [`scripts/pitch_pool_rebuild/preflight.py`](../../scripts/pitch_pool_rebuild/preflight.py) | 623 | Step 0, the pre-flight: every reason the write path must not start, and the drift line (information only). | — |
| [`scripts/rebuild_steal_pool.py`](../../scripts/rebuild_steal_pool.py) | 458 | scripts/rebuild_steal_pool.py — the steal-pool rebuild for the running game on the pitch (SIM-554), end to end. | 1: `test_steal_pool_rebuild.py` |
| [`scripts/steal_pool_rebuild/__init__.py`](../../scripts/steal_pool_rebuild/__init__.py) | 9 | The steps of the steal-pool rebuild (`scripts/rebuild_steal_pool.py`). | — |
| [`scripts/steal_pool_rebuild/bundle.py`](../../scripts/steal_pool_rebuild/bundle.py) | 230 | The bundle's steal pool: whether it is whole, the rollback copy (step 4) and the hashes that prove the export touched nothing else. | 1: `test_steal_pool_rebuild.py` |
| [`scripts/steal_pool_rebuild/checks.py`](../../scripts/steal_pool_rebuild/checks.py) | 403 | Step 3, the checks a to h inside the rebuild's transaction, and the rollback. | 1: `test_steal_pool_rebuild.py` |
| [`scripts/steal_pool_rebuild/common.py`](../../scripts/steal_pool_rebuild/common.py) | 141 | The constants and the small helpers every step of the steal-pool rebuild shares: the paths, the files of a whole steal pool, the labels, the exit codes. | 1: `test_steal_pool_rebuild.py` |
| [`scripts/steal_pool_rebuild/export.py`](../../scripts/steal_pool_rebuild/export.py) | 350 | Steps 5 to 7: the export, the round-trip, the steal band centres and the rollback text. | 1: `test_steal_pool_rebuild.py` |
| [`scripts/steal_pool_rebuild/migration.py`](../../scripts/steal_pool_rebuild/migration.py) | 38 | DuckDB migration 0031, applied inside the rebuild's own transaction (step 2). | 1: `test_steal_pool_rebuild.py` |
| [`scripts/steal_pool_rebuild/pickoffs.py`](../../scripts/steal_pool_rebuild/pickoffs.py) | 145 | Step 1: the snapshot, and the pickoff rows counted from the play records (never from the builder's SQL). | — |
| [`scripts/steal_pool_rebuild/preflight.py`](../../scripts/steal_pool_rebuild/preflight.py) | 206 | Step 0, the pre-flight: every reason the write path must not start. | 1: `test_steal_pool_rebuild.py` |
| [`scripts/behaviour_fingerprint.py`](../../scripts/behaviour_fingerprint.py) | 546 | Prove that a refactor leaves the simulator's output unchanged. | — |
| [`scripts/check_file_integrity.py`](../../scripts/check_file_integrity.py) | 176 | The file-integrity guard: it catches a `.py` file that a file bridge truncated or filled with NUL bytes. | 1: `test_check_file_integrity.py` |
| [`scripts/docs_file_index.py`](../../scripts/docs_file_index.py) | 857 | Write the file index: every source file, in the order of the code review path. | 1: `test_docs_file_index.py` |
| [`scripts/docs_function_index.py`](../../scripts/docs_function_index.py) | 717 | Write the function index: every function and class of every Python program file. | 1: `test_docs_function_index.py` |
| [`scripts/export_openapi.py`](../../scripts/export_openapi.py) | 45 | Export the FastAPI OpenAPI schema to `frontend/openapi.json`. | — |
| [`scripts/genexpr_crash_probe.py`](../../scripts/genexpr_crash_probe.py) | 434 | The SIM-445 crash class — a probe that re-runs the workload that segfaulted, with and without the database. | — |
| [`scripts/trace_game.py`](../../scripts/trace_game.py) | 183 | scripts/trace_game.py — a per-pitch trace of one simulated game. | — |
| [`scripts/probes/fatigue_kernel_scan.py`](../../scripts/probes/fatigue_kernel_scan.py) | 743 | scripts/probes/fatigue_kernel_scan.py — SIM-518: the OFFLINE fatigue-kernel scan. | 1: `test_fatigue_kernel_scan.py` |
| [`scripts/probes/fatigue_probe.py`](../../scripts/probes/fatigue_probe.py) | 587 | scripts/probes/fatigue_probe.py — SIM-518: the IN-LOOP fatigue probe (plan §5.2). | 1: `test_odds_readers.py` |
| [`scripts/probes/manager_probe.py`](../../scripts/probes/manager_probe.py) | 920 | scripts/probes/manager_probe.py — SIM-427: the manager probe (plan part 4f). | 1: `test_odds_readers.py` |
| [`scripts/probes/steal_weight_volume_probe.py`](../../scripts/probes/steal_weight_volume_probe.py) | 1,164 | scripts/probes/steal_weight_volume_probe.py — why the steal draw's look-alike weights lower the number of steal attempts, and what restores it. | 1: `test_steal_weight_volume_probe.py` |

<a id="stage-15"></a>

## 15. Tests and CI

How the code is tested, and what CI runs on every push. The [review path](code-review-path.md#stage-15) says what to look for.

| File | Lines | What it is | Tested by |
|---|--:|---|---|
| [`tests/conftest.py`](../../tests/conftest.py) | 373 | Root test configuration: shared fixtures and pytest hooks. | — |
| [`tests/script_loader.py`](../../tests/script_loader.py) | 64 | Load a script from `scripts/` as a module, for a test. | 11: `test_filter_cells.py`, `test_odds_readers.py`, `test_boxscore_reader.py` +8 |
| [`tests/__init__.py`](../../tests/__init__.py) | 1 | Package marker. | — |
| [`tests/regression/__init__.py`](../../tests/regression/__init__.py) | 10 | Package marker. | — |
| [`tests/regression/conftest.py`](../../tests/regression/conftest.py) | 323 | Fixtures that build deterministic synthetic similarity engines for the regression gate (the engine invariant tests). | — |
| [`tests/regression/regression_config.py`](../../tests/regression/regression_config.py) | 52 | Tolerance constants for the similarity engine regression gate (the engine invariant tests). | 1: `test_engine_regression.py` |
| [`tests/regression/test_engine_regression.py`](../../tests/regression/test_engine_regression.py) | 443 | The similarity engine INVARIANT gate. | — |
| [`tests/acceptance/__init__.py`](../../tests/acceptance/__init__.py) | 10 | SIM-450 — the production-configuration acceptance-band lane. | 4: `test_band_arithmetic.py`, `test_pool_label_check.py`, `test_production_bands.py` +1 |
| [`tests/acceptance/bands.py`](../../tests/acceptance/bands.py) | 1,410 | The reference rates, the band rule, and the contract that governs both (the acceptance lane, SIM-450). | 4: `test_production_bands.py`, `test_band_arithmetic.py`, `test_pool_label_check.py` +1 |
| [`tests/acceptance/conftest.py`](../../tests/acceptance/conftest.py) | 955 | The fixtures that run the simulator in the PRODUCTION configuration (the acceptance lane, SIM-450). | 4: `test_fence_counters.py`, `test_band_arithmetic.py`, `test_pool_label_check.py` +1 |
| [`tests/acceptance/test_band_arithmetic.py`](../../tests/acceptance/test_band_arithmetic.py) | 1,494 | The band rule of the acceptance lane (SIM-450), tested on synthetic inputs. | — |
| [`tests/acceptance/test_pool_label_check.py`](../../tests/acceptance/test_pool_label_check.py) | 255 | SIM-553 — the standing label check: the pitch pool's count chain against real play. | — |
| [`tests/acceptance/test_production_bands.py`](../../tests/acceptance/test_production_bands.py) | 720 | The acceptance lane (SIM-450): the PRODUCTION simulator against reference rates. | — |
| [`tests/unit/api/test_api_auth.py`](../../tests/unit/api/test_api_auth.py) | 113 | The CORS allowlist and the latency middleware of `api/app/auth.py`. | — |
| [`tests/unit/api/test_api_auth_session.py`](../../tests/unit/api/test_api_auth_session.py) | 378 | The browser session login (`api/app/auth.py` and `api/routes/auth.py`). | — |
| [`tests/unit/api/test_api_data_health.py`](../../tests/unit/api/test_api_data_health.py) | 122 | The data-freshness route (`api/routes/data_lab/data_health.py`). | — |
| [`tests/unit/api/test_api_error_envelope.py`](../../tests/unit/api/test_api_error_envelope.py) | 72 | The app's exception handler and its structured error envelope (`api/app/errors.py`). | — |
| [`tests/unit/api/test_api_main_wiring.py`](../../tests/unit/api/test_api_main_wiring.py) | 571 | The app wiring of api/app/main.py: the routers, the lifespan, CORS and the rate limit. | — |
| [`tests/unit/api/test_api_plays_pagination.py`](../../tests/unit/api/test_api_plays_pagination.py) | 132 | The pagination of GET /api/games/{game_pk}/plays (`api/routes/game.py`). | — |
| [`tests/unit/api/test_api_state.py`](../../tests/unit/api/test_api_state.py) | 313 | The boot-time builders in api/app/state.py that the lifespan attaches to `app.state`. | — |
| [`tests/unit/api/test_game_type_filter.py`](../../tests/unit/api/test_game_type_filter.py) | 492 | The Data Lab reads the regular season alone by default (the Data Lab game-type filter, SIM-572). | — |
| [`tests/unit/api/test_metrics_endpoint.py`](../../tests/unit/api/test_metrics_endpoint.py) | 216 | The Prometheus metrics route (`api/routes/metrics.py`) and the monitoring config. | — |
| [`tests/unit/api/test_odds_live_pages.py`](../../tests/unit/api/test_odds_live_pages.py) | 750 | The live betting pages read one book per odds row and name the book. | — |
| [`tests/unit/api/test_openapi_snapshot.py`](../../tests/unit/api/test_openapi_snapshot.py) | 188 | The frontend's API snapshot matches the API (the API snapshot rule, SIM-573). | — |
| [`tests/unit/api/test_pitch_result_vocabulary.py`](../../tests/unit/api/test_pitch_result_vocabulary.py) | 784 | The Data Lab reads each pitch result from the pitch-result code (the Data Lab vocabulary fix, SIM-571). | — |
| [`tests/unit/api/test_read_only_routes.py`](../../tests/unit/api/test_read_only_routes.py) | 450 | The Data Lab read routes run only on the read-only pool. | — |
| [`tests/unit/api/test_route_auth_coverage.py`](../../tests/unit/api/test_route_auth_coverage.py) | 317 | The API requires a login on every data route, in every environment. | — |
| [`tests/unit/api/test_similarity_endpoint.py`](../../tests/unit/api/test_similarity_endpoint.py) | 561 | The pitcher similarity explorer endpoint (api/routes/similarity/similarity.py). | — |
| [`tests/unit/api/test_slate_card_odds.py`](../../tests/unit/api/test_slate_card_odds.py) | 191 | The card-odds route (`api/routes/betting_card.py`). | — |
| [`tests/unit/api/test_slate_endpoint.py`](../../tests/unit/api/test_slate_endpoint.py) | 394 | The schedule-driven slate route and the /status card (`api/routes/slate.py`). | — |
| [`tests/unit/api/test_sql_console_pool.py`](../../tests/unit/api/test_sql_console_pool.py) | 239 | The SQL console and the assistant run only on the read-only pool. | — |
| [`tests/unit/api/test_sql_safety.py`](../../tests/unit/api/test_sql_safety.py) | 575 | The read-only SQL guard of `api/routes/data_lab/sql_safety.py`. | — |
| [`tests/unit/api/test_trusted_proxy.py`](../../tests/unit/api/test_trusted_proxy.py) | 167 | The rate limiter behind nginx counts a request against the real client's address. | — |
| [`tests/unit/betting/test_bet_signal.py`](../../tests/unit/betting/test_bet_signal.py) | 340 | The bet-signal module: which edges become +EV bets, and how much to stake. | — |
| [`tests/unit/betting/test_bet_signal_run_line.py`](../../tests/unit/betting/test_bet_signal_run_line.py) | 226 | The run line (spread) EdgeReport of :mod:`betting.pricing`. | — |
| [`tests/unit/betting/test_betting_load.py`](../../tests/unit/betting/test_betting_load.py) | 339 | The one load path (SIM-645): `betting/load_odds_to_db.py` fetches, keeps, checks and writes. | — |
| [`tests/unit/betting/test_bettingpros_provider.py`](../../tests/unit/betting/test_bettingpros_provider.py) | 519 | Unit tests for the SIM-405 BettingPros odds provider. | — |
| [`tests/unit/betting/test_historical_odds_load.py`](../../tests/unit/betting/test_historical_odds_load.py) | 221 | SIM-435 — unit tests for (1) the BettingPros provider's CLOSING-line parsing and (2) the historical-odds loader (betting/historical_loader.py). | — |
| [`tests/unit/betting/test_odds_book_vocabulary.py`](../../tests/unit/betting/test_odds_book_vocabulary.py) | 121 | The book vocabulary: our book names, their kinds, the bettable books and the graded-book order. | — |
| [`tests/unit/betting/test_odds_closing_rows.py`](../../tests/unit/betting/test_odds_closing_rows.py) | 889 | Every live game's closing rows (the segment-market work, SIM-546). | — |
| [`tests/unit/betting/test_odds_game_markets.py`](../../tests/unit/betting/test_odds_game_markets.py) | 482 | Every game market the book posts (the prop-market work, SIM-421, owner ruling 2026-09-12). | — |
| [`tests/unit/betting/test_odds_hash.py`](../../tests/unit/betting/test_odds_hash.py) | 87 | Unit tests for the odds hash and its migration (SIM-157). | — |
| [`tests/unit/betting/test_odds_hash_dedup.py`](../../tests/unit/betting/test_odds_hash_dedup.py) | 240 | The live pipeline stores a game-odds quote once: `raw.game_odds` carries an `odds_hash` (SHA-256 of the quote) and a partial unique index on (game_pk, source, odds_hash), and `betting.load_odds_to_db.insert_odds_rows`... | — |
| [`tests/unit/betting/test_odds_last_seen.py`](../../tests/unit/betting/test_odds_last_seen.py) | 65 | SIM-519 Part G — odds currency: the last-seen stamp. | — |
| [`tests/unit/betting/test_odds_loader_retry.py`](../../tests/unit/betting/test_odds_loader_retry.py) | 510 | SIM-555 (2026-10-01) — the loader's retry option and its incomplete games. | — |
| [`tests/unit/betting/test_odds_matcher.py`](../../tests/unit/betting/test_odds_matcher.py) | 1,190 | SIM-555 (2026-10-01) — the matcher reads the PLAYED schedule entry of a game. | — |
| [`tests/unit/betting/test_odds_one_book_per_row.py`](../../tests/unit/betting/test_odds_one_book_per_row.py) | 1,753 | SIM-555 (2026-09-28) — every book's prices stored, one book per row, and a load guard. | — |
| [`tests/unit/betting/test_odds_provider_ingestion.py`](../../tests/unit/betting/test_odds_provider_ingestion.py) | 429 | SIM-340 — Real odds provider + prop ingestion (multi-book, sharp flag, cadence) | — |
| [`tests/unit/betting/test_odds_provider_pin.py`](../../tests/unit/betting/test_odds_provider_pin.py) | 87 | The test lane holds no vendor key (SIM-567, SIM-645). | — |
| [`tests/unit/betting/test_odds_provider_retry.py`](../../tests/unit/betting/test_odds_provider_retry.py) | 681 | SIM-555 (2026-10-01) — the BettingPros provider retries a transient read failure and counts every failed read it catches. | — |
| [`tests/unit/betting/test_odds_vocabulary.py`](../../tests/unit/betting/test_odds_vocabulary.py) | 753 | SIM-421 — the prop-bet types the market already offers but the platform did not price: the odds vocabulary, the BettingPros provider cache, the loaders and the CHECK-constraint migration. | — |
| [`tests/unit/betting/test_odds_writers.py`](../../tests/unit/betting/test_odds_writers.py) | 976 | SIM-555 (2026-09-28), SIM-645 — the writers store every book's row, guarded and batched. | — |
| [`tests/unit/betting/test_segment_markets.py`](../../tests/unit/betting/test_segment_markets.py) | 602 | The simulator prices every game market the book posts. | — |
| [`tests/unit/bundle/test_actor_powers.py`](../../tests/unit/bundle/test_actor_powers.py) | 446 | SIM-523 part F — the FIT's knobs (plan: docs/audit/2026-09-08-sim523-play-picker- redesign-plan.md, part F). | — |
| [`tests/unit/bundle/test_bundle_no_pickle.py`](../../tests/unit/bundle/test_bundle_no_pickle.py) | 135 | The engine-artifact bundle loads without a pickle (SIM-565). | — |
| [`tests/unit/bundle/test_bundle_versions.py`](../../tests/unit/bundle/test_bundle_versions.py) | 201 | SIM-563 — the engine-artifact bundle is published as a version behind a link. | — |
| [`tests/unit/bundle/test_bundle_worker_and_boot.py`](../../tests/unit/bundle/test_bundle_worker_and_boot.py) | 310 | The workers read only the bundle, and the app restarts on a new bundle version. | — |
| [`tests/unit/bundle/test_draw_conditioning.py`](../../tests/unit/bundle/test_draw_conditioning.py) | 662 | The draw-conditioning inputs: the pool columns that carry them and the draw weights that read them. | — |
| [`tests/unit/bundle/test_engine_artifacts_realism.py`](../../tests/unit/bundle/test_engine_artifacts_realism.py) | 341 | SIM-411 / SIM-413 / SIM-425b — the batted-ball-artifact realism-column plumbing. | — |
| [`tests/unit/bundle/test_engine_artifacts_shared_memory.py`](../../tests/unit/bundle/test_engine_artifacts_shared_memory.py) | 383 | The EngineArtifacts shared-memory publish/attach contract. | — |
| [`tests/unit/bundle/test_fence_carry_and_margin.py`](../../tests/unit/bundle/test_fence_carry_and_margin.py) | 780 | Tests of the fence certification's three amendments on the fielding draw. | — |
| [`tests/unit/bundle/test_fence_check.py`](../../tests/unit/bundle/test_fence_check.py) | 838 | SIM-478/479/480 — the fence certification script's metrics on fixtures with KNOWN answers (`validation/fence_check.py`). | — |
| [`tests/unit/bundle/test_fence_season_groups.py`](../../tests/unit/bundle/test_fence_season_groups.py) | 285 | The fence stage reads a version-2 park geometry (the fence certification, SIM-478/480): an eleven-sector grid (spray -55 to +55 degrees) and, per venue, SEASON GROUPS keyed `"FIRST-LAST"` (a fence that moved gets a ne... | — |
| [`tests/unit/bundle/test_fence_stage.py`](../../tests/unit/bundle/test_fence_stage.py) | 594 | Tests of the PARK GEOMETRY, the CARRY model and the FENCE STAGE. | — |
| [`tests/unit/bundle/test_fielding_draw.py`](../../tests/unit/bundle/test_fielding_draw.py) | 546 | The FIELDING draw's filters and weights (plan: docs/audit/2026-09-08-sim523-play-picker-redesign-plan.md, part C). | — |
| [`tests/unit/bundle/test_manager_draw.py`](../../tests/unit/bundle/test_manager_draw.py) | 652 | The manager decisions at the START of a plate appearance: the pitching change as a DRAW from an opportunity pool (the play-picker redesign plan: docs/audit/2026-09-08-sim523-play-picker-redesign-plan.md). | — |
| [`tests/unit/bundle/test_park_geometry_builder.py`](../../tests/unit/bundle/test_park_geometry_builder.py) | 873 | The fence certification (SIM-478/479/480; the plan at docs/audit/2026-09-20-sim478-480-fence-certification-plan.md, §4 and §5.1): the version-2 park-geometry builder's pure pieces on toy numpy balls (no DuckDB), and t... | — |
| [`tests/unit/bundle/test_pitch_result_split.py`](../../tests/unit/bundle/test_pitch_result_split.py) | 726 | Tests of the PITCH / PITCH-RESULT split (the play-picker redesign, SIM-523). | — |
| [`tests/unit/bundle/test_pitcher_sim_matrix.py`](../../tests/unit/bundle/test_pitcher_sim_matrix.py) | 259 | tests/unit/bundle/test_pitcher_sim_matrix.py — the dense pitcher similarity matrix. | — |
| [`tests/unit/bundle/test_realism_consumers.py`](../../tests/unit/bundle/test_realism_consumers.py) | 316 | The realism CONSUMERS of the batted-ball draw (flag-on mechanism tests). | — |
| [`tests/unit/bundle/test_receiving_ratio.py`](../../tests/unit/bundle/test_receiving_ratio.py) | 402 | Tests of the catcher RECEIVING ratio on taken pitches, which ships OFF. | — |
| [`tests/unit/bundle/test_sampler_hot_path_cache.py`](../../tests/unit/bundle/test_sampler_hot_path_cache.py) | 166 | tests/unit/bundle/test_sampler_hot_path_cache.py — the sampler's per-PA hot-path cache. | — |
| [`tests/unit/bundle/test_steal_draw.py`](../../tests/unit/bundle/test_steal_draw.py) | 765 | The steal opportunity pool and the steal draw. | — |
| [`tests/unit/bundle/test_steal_pool_data.py`](../../tests/unit/bundle/test_steal_pool_data.py) | 828 | SIM-554 — the data under the running game on the pitch. | — |
| [`tests/unit/bundle/test_steal_weights_seam.py`](../../tests/unit/bundle/test_steal_weights_seam.py) | 100 | The steal draw's weights as a seam. | — |
| [`tests/unit/bundle/test_synthetic_bundle.py`](../../tests/unit/bundle/test_synthetic_bundle.py) | 229 | The in-memory bundle every no-DB path draws from (`bundle/synthetic_bundle.py`). | — |
| [`tests/unit/bundle/test_take_shared_views.py`](../../tests/unit/bundle/test_take_shared_views.py) | 71 | The shared-view rule of the load side: a published view wins, and the disk is read only without one. | — |
| [`tests/unit/bundle/test_transition_pool.py`](../../tests/unit/bundle/test_transition_pool.py) | 752 | SIM-510 — transition columns on sim.outcome_pool + the advancement opportunity pool. | — |
| [`tests/unit/db/test_db_dsn.py`](../../tests/unit/db/test_db_dsn.py) | 116 | SIM-443b — the connection-string reader has no default password. | — |
| [`tests/unit/db/test_db_introspect.py`](../../tests/unit/db/test_db_introspect.py) | 93 | The existence probe (`db/introspect.py`), on a real in-memory DuckDB. | — |
| [`tests/unit/ingest/test_boxscore_ingest.py`](../../tests/unit/ingest/test_boxscore_ingest.py) | 761 | The official box-score ground truth (SIM-545): the parser over a REAL captured payload, the persist seams over in-memory fakes, and the fetch seam's retry. | — |
| [`tests/unit/ingest/test_bullpen_availability.py`](../../tests/unit/ingest/test_bullpen_availability.py) | 804 | SIM-433 — per-game bullpen availability + IL ingestion. | — |
| [`tests/unit/ingest/test_etl_connection_pool.py`](../../tests/unit/ingest/test_etl_connection_pool.py) | 222 | Before SIM-090, the game loader's `get_conn()` opened a fresh `psycopg2.connect(dsn)` and `conn.close()`-d it on every single DB round-trip. | — |
| [`tests/unit/ingest/test_etl_ensure_rows.py`](../../tests/unit/ingest/test_etl_ensure_rows.py) | 369 | The game loader's per-table prerequisite writers: ensure_teams, ensure_players, ensure_managers and ensure_game. | — |
| [`tests/unit/ingest/test_etl_error_ledger.py`](../../tests/unit/ingest/test_etl_error_ledger.py) | 161 | The ETL error ledger: `raw.etl_errors` holds one row per pitch the game loader skips, and the loader writes it on the pitch insert's cursor. | — |
| [`tests/unit/ingest/test_etl_hardening.py`](../../tests/unit/ingest/test_etl_hardening.py) | 716 | Covers the fixes that are NOT about the reload path (those live in `test_etl_reload_game.py`): | — |
| [`tests/unit/ingest/test_etl_historical_loader.py`](../../tests/unit/ingest/test_etl_historical_loader.py) | 1,360 | Targets: - Pure type-coercion helpers (to_float / to_int / to_bool / to_str, now shared in ingest/convert_values.py) - _build_row_dict column rename + coercion - _validate_row two-tier validation rules - parse_height,... | 1: `test_play_events.py` |
| [`tests/unit/ingest/test_etl_reload_game.py`](../../tests/unit/ingest/test_etl_reload_game.py) | 1,303 | Covers: * `reload_game` — DELETE + re-INSERT in ONE transaction, the only way to repair already-loaded `raw.pitches` rows (the INSERT carries `ON CONFLICT … DO NOTHING`, so plain `load_game` writes nothing). | — |
| [`tests/unit/ingest/test_etl_schedule_final_filter.py`](../../tests/unit/ingest/test_etl_schedule_final_filter.py) | 33 | Unit tests for the game loader's future/non-Final game guard (_schedule_game_is_final). | — |
| [`tests/unit/ingest/test_etl_starting_lineups.py`](../../tests/unit/ingest/test_etl_starting_lineups.py) | 98 | Unit tests for SIM-409's starting-lineup builder (build_starting_lineup_rows), which turns a feed/live boxscore into raw.game_lineups rows. | — |
| [`tests/unit/ingest/test_game_bullpen_listing.py`](../../tests/unit/ingest/test_game_bullpen_listing.py) | 172 | The per-game bullpen listing (Alembic 0025, `raw.game_bullpen`). | — |
| [`tests/unit/ingest/test_game_feed.py`](../../tests/unit/ingest/test_game_feed.py) | 214 | The card detail from the league's per-game feed. | — |
| [`tests/unit/ingest/test_game_loader_steps.py`](../../tests/unit/ingest/test_game_loader_steps.py) | 519 | The steps of the game loader as plain functions (SIM-647 part 2b). | — |
| [`tests/unit/ingest/test_live_game_state_builder.py`](../../tests/unit/ingest/test_live_game_state_builder.py) | 129 | The live service's game-state parse: the pitcher role it infers from a box line, and the play history it keeps across refreshes. | — |
| [`tests/unit/ingest/test_live_pipeline_bugs.py`](../../tests/unit/ingest/test_live_pipeline_bugs.py) | 459 | Permanent regression suite for the three P0 bugs fixed in this sprint. | — |
| [`tests/unit/ingest/test_live_twins.py`](../../tests/unit/ingest/test_live_twins.py) | 232 | The live service and the game loader share one copy of four steps (SIM-647 part 6). | — |
| [`tests/unit/ingest/test_load_games_sweep.py`](../../tests/unit/ingest/test_load_games_sweep.py) | 477 | The nightly sweep of the finished games (SIM-659). | — |
| [`tests/unit/ingest/test_mlb_client.py`](../../tests/unit/ingest/test_mlb_client.py) | 290 | The one MLB Stats API client: the sync GET, its retry policy and the async reader. | — |
| [`tests/unit/ingest/test_out_label.py`](../../tests/unit/ingest/test_out_label.py) | 278 | SIM-501a/c — the events-based out label, and the guard on `outs_on_pitch`. | — |
| [`tests/unit/ingest/test_play_events.py`](../../tests/unit/ingest/test_play_events.py) | 457 | SIM-502: the non-pitch play events `raw.pitches` cannot represent. | — |
| [`tests/unit/ingest/test_release_speed_bounds.py`](../../tests/unit/ingest/test_release_speed_bounds.py) | 154 | The release-speed bounds: the game loader's validator and the database trigger both accept 50 to 110 mph (a slow curve, an eephus, the real high-velocity tail) and flag anything outside it. | — |
| [`tests/unit/ingest/test_savant_loader.py`](../../tests/unit/ingest/test_savant_loader.py) | 819 | SIM-528 — the shared Baseball Savant loader. | — |
| [`tests/unit/ingest/test_savant_nightly.py`](../../tests/unit/ingest/test_savant_nightly.py) | 309 | The nightly Savant load: what it finds missing, and how it survives a failure. | — |
| [`tests/unit/ingest/test_savant_oaa_jump_boards.py`](../../tests/unit/ingest/test_savant_oaa_jump_boards.py) | 430 | SIM-532 — the loader side of the fielder's hand split and the outfield jump. | — |
| [`tests/unit/ingest/test_schedule_client.py`](../../tests/unit/ingest/test_schedule_client.py) | 199 | SIM-519 Part A — the schedule client over recorded league responses. | — |
| [`tests/unit/ingest/test_secrets_baseline.py`](../../tests/unit/ingest/test_secrets_baseline.py) | 79 | The secrets baseline: `.env.example` documents the required variables, `.gitignore` keeps `.env` out of git, `python-dotenv` is a requirement, the API refuses to boot without its variables, CI rejects a committed `.en... | — |
| [`tests/unit/ingest/test_starting_position.py`](../../tests/unit/ingest/test_starting_position.py) | 271 | SIM-559: the lineup loader stores each starter's STARTING position (`allPositions[0]`), not the last position he held (`position`). | — |
| [`tests/unit/ingest/test_sweep_streaming.py`](../../tests/unit/ingest/test_sweep_streaming.py) | 197 | `ingest/games/reload_seasons.py` must STREAM its child's output. | — |
| [`tests/unit/ingest/test_venue_id_fallback.py`](../../tests/unit/ingest/test_venue_id_fallback.py) | 148 | A game with no venue is stored with `venue_id` NULL, never a 0 sentinel: `raw.games.venue_id` is nullable (migration 0006), the live pipeline's `_upsert_game_record` binds None when the feed has no venue, and the venu... | — |
| [`tests/unit/ingest/test_venue_resolution.py`](../../tests/unit/ingest/test_venue_resolution.py) | 162 | SIM-447: venue resolution for games whose feed omits `gameData.venue`. | — |
| [`tests/unit/live/test_live_bridge.py`](../../tests/unit/live/test_live_bridge.py) | 273 | SIM-519 Part C — the live service: the Redis bridge, the heartbeat, the poll window, the Preview-to-Live hook and the vendor reads off the loop. | — |
| [`tests/unit/live/test_live_connection_manager.py`](../../tests/unit/live/test_live_connection_manager.py) | 51 | The live service's WebSocket connection manager: `broadcast` iterates a snapshot of a game's subscribers, so a client that connects during a send cannot break the loop. | — |
| [`tests/unit/live/test_live_pipeline.py`](../../tests/unit/live/test_live_pipeline.py) | 938 | SIM-348 — Live-ingestion-pipeline coverage. | — |
| [`tests/unit/live/test_live_pipeline_setup.py`](../../tests/unit/live/test_live_pipeline_setup.py) | 66 | What the live ingestion pipeline sets up at construction: the set of completed games a poll skips (hydrated from `raw.games` at boot), and a simulation callback that must be an async function. | — |
| [`tests/unit/live/test_live_resimulate_cooldown.py`](../../tests/unit/live/test_live_resimulate_cooldown.py) | 37 | The live service's manual resimulate endpoint is rate limited: a Redis cooldown key per game, and an HTTP 429 envelope with `retry_after_seconds` while the key lives. | — |
| [`tests/unit/live/test_published_lineup_writer.py`](../../tests/unit/live/test_published_lineup_writer.py) | 403 | SIM-519 Part B — the published-lineup load (`ingest.lineups.load_posted_lineups`). | — |
| [`tests/unit/operations/test_backup_age_gauge.py`](../../tests/unit/operations/test_backup_age_gauge.py) | 577 | The backup-age gauge on /metrics (the scheduled backups, SIM-525). | — |
| [`tests/unit/operations/test_backup_common.py`](../../tests/unit/operations/test_backup_common.py) | 167 | What the data backup and the off-site copy share: common.py, the one wait loop and the one prune rule. | — |
| [`tests/unit/operations/test_backup_drill.py`](../../tests/unit/operations/test_backup_drill.py) | 1,103 | The restore drill for the scheduled backups. | — |
| [`tests/unit/operations/test_backup_offsite.py`](../../tests/unit/operations/test_backup_offsite.py) | 834 | SIM-568 — the off-site copy of the backup sets: its run (operations/backup/copy_offsite.py) and its step files. | — |
| [`tests/unit/operations/test_backup_schedule.py`](../../tests/unit/operations/test_backup_schedule.py) | 384 | The scheduled backups of the three data stores: the wiring. | — |
| [`tests/unit/operations/test_backup_sets.py`](../../tests/unit/operations/test_backup_sets.py) | 295 | SIM-525 — the backup sets: the listers and readers (operations/backup/find_sets.py) and the status (operations/backup/report_status.py). | — |
| [`tests/unit/operations/test_duckdb_bundle_backup.py`](../../tests/unit/operations/test_duckdb_bundle_backup.py) | 675 | SIM-525 — the data backup of the DuckDB file and the engine bundle: its run (operations/backup/duckdb_bundle_backup.py) and its step files. | — |
| [`tests/unit/operations/test_gen_secrets.py`](../../tests/unit/operations/test_gen_secrets.py) | 147 | The secrets generator writes the eight secrets; `--append` and `--check` never print one. | — |
| [`tests/unit/operations/test_ingest_wait.py`](../../tests/unit/operations/test_ingest_wait.py) | 187 | The nightly rebuild waits for the night's raw-data loads. | — |
| [`tests/unit/operations/test_load_schedule.py`](../../tests/unit/operations/test_load_schedule.py) | 42 | The two 07:30 UTC load jobs in the scheduler file, and the rebuild that waits for them. | — |
| [`tests/unit/operations/test_nightly_rebuild.py`](../../tests/unit/operations/test_nightly_rebuild.py) | 176 | The nightly rebuild runs a failed bundle build once more, and only when there is time. | — |
| [`tests/unit/operations/test_pg_backup_script.py`](../../tests/unit/operations/test_pg_backup_script.py) | 549 | The scheduled Postgres backup and its restore (operations/backup/postgres). | — |
| [`tests/unit/operations/test_retry_wrapper.py`](../../tests/unit/operations/test_retry_wrapper.py) | 84 | The crash-retry wrapper (`operations/jobs/with_retry.sh`). | — |
| [`tests/unit/operations/test_schedule_drill.py`](../../tests/unit/operations/test_schedule_drill.py) | 197 | SIM-658 — the two monthly restore drills as Windows scheduled tasks. | — |
| [`tests/unit/operations/test_shell_dsn_guards.py`](../../tests/unit/operations/test_shell_dsn_guards.py) | 64 | The nightly shell scripts carry no default DSN. | — |
| [`tests/unit/pools/test_foul_tip_strike_three.py`](../../tests/unit/pools/test_foul_tip_strike_three.py) | 301 | A two-strike foul tip or foul bunt is strike three in the pitch pool. | — |
| [`tests/unit/pools/test_ibb_rates.py`](../../tests/unit/pools/test_ibb_rates.py) | 235 | The measured intentional-walk (IBB) rate table. | — |
| [`tests/unit/pools/test_pool_chain.py`](../../tests/unit/pools/test_pool_chain.py) | 845 | The count chain of the pitch pool and the label check. | — |
| [`tests/unit/pools/test_pool_cutoff.py`](../../tests/unit/pools/test_pool_cutoff.py) | 284 | The play pools must not offer plays that had not happened yet (the cutoff). | — |
| [`tests/unit/pools/test_pool_pull_relative_spray.py`](../../tests/unit/pools/test_pool_pull_relative_spray.py) | 237 | Unit tests for SIM-051 — handedness-corrected `pull_relative_spray_angle` on `sim.outcome_pool`, as corrected by SIM-440. | — |
| [`tests/unit/pools/test_pool_recency_and_incremental_rebuild.py`](../../tests/unit/pools/test_pool_recency_and_incremental_rebuild.py) | 360 | Unit tests for SIM-076 (recency_weight + pool_build_metadata) and SIM-095 (incremental pool rebuild) helpers. | — |
| [`tests/unit/pools/test_recency_walk_forward.py`](../../tests/unit/pools/test_recency_walk_forward.py) | 208 | The recency walk-forward validation harness. | — |
| [`tests/unit/pools/test_replace_pool_rows.py`](../../tests/unit/pools/test_replace_pool_rows.py) | 158 | SIM-661: each pool's season delete and insert run in one transaction. | — |
| [`tests/unit/pools/test_steal_pool_rebuild.py`](../../tests/unit/pools/test_steal_pool_rebuild.py) | 1,128 | The steal-pool rebuild (`scripts/rebuild_steal_pool.py` and its steps in `scripts/steal_pool_rebuild/`), on in-memory fixtures (no live DB, no bundle). | — |
| [`tests/unit/pools/test_uncaught_strike_three.py`](../../tests/unit/pools/test_uncaught_strike_three.py) | 220 | SIM-517 part A — the uncaught-strike-3 slice of the catcher receiving profile (`profiles.fill_late_columns.compute_catcher_uncaught_k3`). | — |
| [`tests/unit/profiles/test_arsenal_fit_reproducible.py`](../../tests/unit/profiles/test_arsenal_fit_reproducible.py) | 204 | The pitcher arsenal fit gives the same arsenal whatever order the pitch rows arrive in. | — |
| [`tests/unit/profiles/test_barrel_definition.py`](../../tests/unit/profiles/test_barrel_definition.py) | 203 | Validates :func:`profiles.sql.barrel_case_sql`, the DuckDB boolean expression that classifies a batted ball as a *barrel*. | — |
| [`tests/unit/profiles/test_batter_physical_features.py`](../../tests/unit/profiles/test_batter_physical_features.py) | 447 | The batter model's physical group (the swing and stance features), and the fielder and catcher arm measurements that the same profile build fills. | — |
| [`tests/unit/profiles/test_delete_seasons_coverage.py`](../../tests/unit/profiles/test_delete_seasons_coverage.py) | 95 | `delete_seasons` (`profiles/clear_seasons.py`) lists every season-keyed `derived.*` table, so a full rebuild leaves no stale rows behind. | — |
| [`tests/unit/profiles/test_fielder_oaa_jump_profile.py`](../../tests/unit/profiles/test_fielder_oaa_jump_profile.py) | 551 | SIM-532 — Savant's outs above average and the outfield jump on the fielder profile: the DuckDB migration, the canonical schema, the aggregator and the league rows. | — |
| [`tests/unit/profiles/test_fielder_placeholder_schema.py`](../../tests/unit/profiles/test_fielder_placeholder_schema.py) | 198 | SIM-542 — the fielder temp-table placeholders must name the columns the aggregator actually reads. | — |
| [`tests/unit/profiles/test_gmm_batch_pipeline.py`](../../tests/unit/profiles/test_gmm_batch_pipeline.py) | 158 | Unit tests for SIM-113 — GMM batch pipeline performance. | — |
| [`tests/unit/profiles/test_league_average_profiles.py`](../../tests/unit/profiles/test_league_average_profiles.py) | 389 | Regression test for Data Engineer ticket SIM-162 — the league averages. | — |
| [`tests/unit/profiles/test_manager_defensive_subs.py`](../../tests/unit/profiles/test_manager_defensive_subs.py) | 168 | `defensive_sub` is a per-pitch column on `raw.pitches`, but how MANY pitch rows carry the flag is a property of the ETL parser, not of the manager: | — |
| [`tests/unit/profiles/test_one_cutoff_per_table.py`](../../tests/unit/profiles/test_one_cutoff_per_table.py) | 287 | SIM-551 — one cutoff per profile table. | — |
| [`tests/unit/profiles/test_outfield_arm_block.py`](../../tests/unit/profiles/test_outfield_arm_block.py) | 626 | SIM-550 — the outfield arm block, rebuilt from our own advancement pool. | — |
| [`tests/unit/profiles/test_park_factors.py`](../../tests/unit/profiles/test_park_factors.py) | 477 | Unit tests for SIM-336 (park-factor UNPIVOT/factor_overall fix + real L/R splits + pool-neutralization policy) and SIM-345 (data-layer fixes: incremental watermark `>=` + row-count guard, canonical cross-pool recency_... | — |
| [`tests/unit/profiles/test_player_profile_computor.py`](../../tests/unit/profiles/test_player_profile_computor.py) | 923 | Covers: - Module-level constants & dataclass-like config - Pure math/physics helpers (_hc_to_feet, _euclidean_hc, _throw_time, _estimate_hang_time, _estimate_gb_travel_time, _classify_direction_of) - Logistic helpers... | — |
| [`tests/unit/profiles/test_point_in_time_batter.py`](../../tests/unit/profiles/test_point_in_time_batter.py) | 280 | SIM-534 — point-in-time batter profiles, and the guards against leakage. | — |
| [`tests/unit/profiles/test_point_in_time_pitcher_manager.py`](../../tests/unit/profiles/test_point_in_time_pitcher_manager.py) | 307 | SIM-537 — point-in-time pitcher and manager profiles. | — |
| [`tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py`](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py) | 664 | SIM-537 — point-in-time baserunner, catcher, and fielder profiles. | — |
| [`tests/unit/profiles/test_profile_code_sets.py`](../../tests/unit/profiles/test_profile_code_sets.py) | 230 | SIM-501: the profile SQL's pitch-code sets must agree with the pool build. | 1: `test_out_label.py` |
| [`tests/unit/profiles/test_profile_data_additions.py`](../../tests/unit/profiles/test_profile_data_additions.py) | 229 | SIM-523 part G — the DATA additions (plan part G): | — |
| [`tests/unit/profiles/test_profile_index_recreate.py`](../../tests/unit/profiles/test_profile_index_recreate.py) | 89 | Unit tests for the SIM-419 hardening of the DuckDB profile-rebuild index recreate. | — |
| [`tests/unit/profiles/test_shrink_to_league.py`](../../tests/unit/profiles/test_shrink_to_league.py) | 315 | The thin-sample rule has one copy, and that copy keeps every value the old copies gave (SIM-665). | — |
| [`tests/unit/profiles/test_steal_labels.py`](../../tests/unit/profiles/test_steal_labels.py) | 172 | SIM-506 — the steal labels read BOTH homes of a steal outcome. | — |
| [`tests/unit/profiles/test_write_temp_tables.py`](../../tests/unit/profiles/test_write_temp_tables.py) | 59 | The temp-table writer and the placeholders that the season aggregates read. | — |
| [`tests/unit/similarity/test_actor_matrices.py`](../../tests/unit/similarity/test_actor_matrices.py) | 624 | The nightly ACTOR SCORE MATRICES and the sampler factors that read them (the play-picker redesign plan: docs/audit/2026-09-08-sim523-play-picker-redesign-plan.md). | — |
| [`tests/unit/similarity/test_arm_angle_decision.py`](../../tests/unit/similarity/test_arm_angle_decision.py) | 238 | The guard for the pitcher arm-angle and spin-shape decision. | — |
| [`tests/unit/similarity/test_arsenal_cache_vectorized.py`](../../tests/unit/similarity/test_arsenal_cache_vectorized.py) | 371 | The matrix row lookup of the arsenal distance cache. | — |
| [`tests/unit/similarity/test_arsenal_w2_standardization.py`](../../tests/unit/similarity/test_arsenal_w2_standardization.py) | 352 | The arsenal W₂ distance reads a GMM's mean and covariance on one scale. | — |
| [`tests/unit/similarity/test_baserunner_extra_base_similarity.py`](../../tests/unit/similarity/test_baserunner_extra_base_similarity.py) | 118 | The baserunner extra-base similarity engine's core scores: range, self-exclusion, order, symmetry, the three sub-scores and their weights. | — |
| [`tests/unit/similarity/test_baserunner_steal_engine.py`](../../tests/unit/similarity/test_baserunner_steal_engine.py) | 404 | The scoring contract of the steal-runner similarity engine. | — |
| [`tests/unit/similarity/test_baserunner_steal_scores.py`](../../tests/unit/similarity/test_baserunner_steal_scores.py) | 251 | The baserunner steal engine's scores, and the generic similarity diagnostics (`similarity.check_scores.run_generic_diagnostics`) run over that engine. | — |
| [`tests/unit/similarity/test_batted_ball_engine.py`](../../tests/unit/similarity/test_batted_ball_engine.py) | 276 | The batted-ball similarity engine (a FAISS nearest-neighbour index). | — |
| [`tests/unit/similarity/test_batter_similarity.py`](../../tests/unit/similarity/test_batter_similarity.py) | 482 | The batter-to-batter similarity engine. | 1: `test_batter_physical_features.py` |
| [`tests/unit/similarity/test_calibration_fit_and_apply.py`](../../tests/unit/similarity/test_calibration_fit_and_apply.py) | 462 | Tests of how a fitted `CalibrationReport` reaches the engines. | — |
| [`tests/unit/similarity/test_calibration_reconciliation.py`](../../tests/unit/similarity/test_calibration_reconciliation.py) | 235 | The similarity calibrator and the `validate_props` script against the live DuckDB / Postgres schema. | — |
| [`tests/unit/similarity/test_calibration_report_json.py`](../../tests/unit/similarity/test_calibration_report_json.py) | 329 | The calibration report's JSON form, the win-probability map and the engine build. | — |
| [`tests/unit/similarity/test_catcher_engine_throwing.py`](../../tests/unit/similarity/test_catcher_engine_throwing.py) | 301 | Tests of the catcher engine's throwing and deterrence sub-scores. | — |
| [`tests/unit/similarity/test_catcher_similarity_scores.py`](../../tests/unit/similarity/test_catcher_similarity_scores.py) | 144 | The catcher similarity engine's scores: range, symmetry, self-exclusion, the four defensive sub-scores and the empirical-Bayes prior. | — |
| [`tests/unit/similarity/test_check_scores_command.py`](../../tests/unit/similarity/test_check_scores_command.py) | 43 | The score check's command, `python -m similarity.check_scores <engine>` (SIM-647 part 5). | — |
| [`tests/unit/similarity/test_engine_build_smoke.py`](../../tests/unit/similarity/test_engine_build_smoke.py) | 254 | Smoke tests of each similarity engine's build(). | — |
| [`tests/unit/similarity/test_engine_calibration_regression.py`](../../tests/unit/similarity/test_engine_calibration_regression.py) | 325 | The sigma fit of the RBF kernel on three engines' feature matrices, and the FAISS lookup of the two nearest-neighbour engines. | — |
| [`tests/unit/similarity/test_fielder_oaa_jump_model.py`](../../tests/unit/similarity/test_fielder_oaa_jump_model.py) | 1,073 | Savant's per-position outs above average (OAA) and the outfield jump in the fielder model and its calibration. | — |
| [`tests/unit/similarity/test_fielder_similarity.py`](../../tests/unit/similarity/test_fielder_similarity.py) | 1,350 | The fielder-to-fielder similarity engine, similarity/engines/fielder.py. | — |
| [`tests/unit/similarity/test_fit_all_engines.py`](../../tests/unit/similarity/test_fit_all_engines.py) | 82 | `fit_all_engines`, the one call of `make calibrate`'s fit (SIM-647 part 5). | — |
| [`tests/unit/similarity/test_lead_distance.py`](../../tests/unit/similarity/test_lead_distance.py) | 1,534 | Tests of lead distance in the stolen-base and baserunning models. | — |
| [`tests/unit/similarity/test_manager_similarity.py`](../../tests/unit/similarity/test_manager_similarity.py) | 129 | The manager similarity engine's scores: range, symmetry, the three sub-scores, the usage weight and the empirical-Bayes prior. | — |
| [`tests/unit/similarity/test_manager_usage_score.py`](../../tests/unit/similarity/test_manager_usage_score.py) | 86 | The manager profile's USAGE columns: computed from real pitching changes, never NULL placeholders, and carried through the engine and the calibrator. | — |
| [`tests/unit/similarity/test_outfield_arm_model.py`](../../tests/unit/similarity/test_outfield_arm_model.py) | 1,052 | Tests of the fielder engine's outfield arm group and its calibration. | — |
| [`tests/unit/similarity/test_pitch_pitch_engine.py`](../../tests/unit/similarity/test_pitch_pitch_engine.py) | 268 | The pitch-to-pitch similarity engine (a FAISS nearest-neighbour index). | — |
| [`tests/unit/similarity/test_pitcher_engine_calibration.py`](../../tests/unit/similarity/test_pitcher_engine_calibration.py) | 399 | The pitcher engine's arsenal calibration and its no-arsenal path. | — |
| [`tests/unit/similarity/test_pitcher_similarity.py`](../../tests/unit/similarity/test_pitcher_similarity.py) | 892 | Tests of the pitcher engine (`similarity/engines/pitcher.py`) and its arsenal cache (`similarity/engines/arsenal_cache.py`). | — |
| [`tests/unit/similarity/test_pitcher_similarity_contract.py`](../../tests/unit/similarity/test_pitcher_similarity_contract.py) | 87 | The pitcher engine's shape contract: `_score_pair` returns three scores (composite, arsenal, command), `SimilarityResult` carries no release-point score (the release point lives inside the GMM components), and `Arsena... | — |
| [`tests/unit/similarity/test_pitcher_steal_similarity.py`](../../tests/unit/similarity/test_pitcher_steal_similarity.py) | 137 | The pitcher steal-prevention similarity engine's scores and its group weights. | — |
| [`tests/unit/similarity/test_similarity_explorer_adapters.py`](../../tests/unit/similarity/test_similarity_explorer_adapters.py) | 81 | The Similarity Explorer's engine adapters (`api/routes/similarity/similarity_explorer.py`). | — |
| [`tests/unit/similarity/test_similarity_kernel.py`](../../tests/unit/similarity/test_similarity_kernel.py) | 248 | The kernel functions, the z-score functions and the arsenal distance functions (SIM-647 part 5). | — |
| [`tests/unit/similarity/test_situation_engine_queries.py`](../../tests/unit/similarity/test_situation_engine_queries.py) | 250 | The situation engine's KDTree queries (a KDTree is a search tree over the situation features): k results sorted by distance, batch queries equal to single ones, and the feature vector. | — |
| [`tests/unit/similarity/test_situation_metadata_store.py`](../../tests/unit/similarity/test_situation_metadata_store.py) | 396 | The columnar metadata store of the situation engine. | — |
| [`tests/unit/similarity/test_situation_similarity.py`](../../tests/unit/similarity/test_situation_similarity.py) | 531 | The situation engine, similarity/engines/situation.py. | — |
| [`tests/unit/similarity/test_weighted_rbf_kernel.py`](../../tests/unit/similarity/test_weighted_rbf_kernel.py) | 67 | The weighted kernel (`weighted_kernel` and `kernel_score`), an RBF kernel (radial basis function: a similarity that falls off with the weighted distance between two profiles): an identical pair scores 1, every score i... | — |
| [`tests/unit/simulation/test_accuracy_comparison_markets.py`](../../tests/unit/simulation/test_accuracy_comparison_markets.py) | 106 | Unit tests for the plain data in `validation/accuracy/records.py`: the 15-market prop vocabulary map (the original seven plus the eight of the prop-market work, SIM-421) and the market trust labels. | — |
| [`tests/unit/simulation/test_api_betting.py`](../../tests/unit/simulation/test_api_betting.py) | 410 | The betting routes under `/api/betting`. | — |
| [`tests/unit/simulation/test_api_game_card.py`](../../tests/unit/simulation/test_api_game_card.py) | 473 | The loop-output routes of api/routes/game.py: the game card, the fielders, the box. | — |
| [`tests/unit/simulation/test_api_games.py`](../../tests/unit/simulation/test_api_games.py) | 1,416 | The game routes under `/api/games`: the slate, /simulate, the override, the props. | — |
| [`tests/unit/simulation/test_api_games_plays.py`](../../tests/unit/simulation/test_api_games_plays.py) | 333 | The /plays and /state replay routes of api/routes/game.py, and the replay store. | — |
| [`tests/unit/simulation/test_api_realism_wiring.py`](../../tests/unit/simulation/test_api_realism_wiring.py) | 109 | The wiring that carries the realism inputs into the `simulate_game` GameSpec. | — |
| [`tests/unit/simulation/test_api_schemas.py`](../../tests/unit/simulation/test_api_schemas.py) | 336 | The API's response models (:mod:`api.schemas`) and :mod:`api.app.serialization`. | — |
| [`tests/unit/simulation/test_base_invariants.py`](../../tests/unit/simulation/test_base_invariants.py) | 369 | The base-state invariants and the runner-conservation check on `Bases`. | — |
| [`tests/unit/simulation/test_baseball_sniff.py`](../../tests/unit/simulation/test_baseball_sniff.py) | 484 | The **baseball sniff-test suite**: does the loop produce sane baseball? | — |
| [`tests/unit/simulation/test_batch_runner.py`](../../tests/unit/simulation/test_batch_runner.py) | 284 | Tests of the parallel batch runner, :mod:`simulation.run_batch`. | — |
| [`tests/unit/simulation/test_batch_runner_concurrency.py`](../../tests/unit/simulation/test_batch_runner_concurrency.py) | 320 | The **concurrency STRESS test** for the parallel batch runner (:mod:`simulation.run_batch`). | — |
| [`tests/unit/simulation/test_batch_runner_hit_rate.py`](../../tests/unit/simulation/test_batch_runner_hit_rate.py) | 149 | The batch runner's underscore-prefix convention for `sim_kwargs`. | — |
| [`tests/unit/simulation/test_bet_signal_pricing.py`](../../tests/unit/simulation/test_bet_signal_pricing.py) | 376 | The pricing half of :mod:`betting.pricing`: the implied probabilities and the edges. | — |
| [`tests/unit/simulation/test_boxscore_extended.py`](../../tests/unit/simulation/test_boxscore_extended.py) | 533 | The extended per-player box score: the batting fields `b2` (doubles), `b3` (triples), `r` (runs scored) and `sb` (stolen bases), the pitching fields `h_allowed` and `r_allowed`, and the exact total-bases formula of `p... | — |
| [`tests/unit/simulation/test_boxscore_reader.py`](../../tests/unit/simulation/test_boxscore_reader.py) | 485 | The official box-score ground truth (SIM-545): the reader `real_props_from_boxscore_rows` on rows parsed from the real captured payload, the `pair_props_for_validation` prop-tuple keyword, and the audit script's deriv... | — |
| [`tests/unit/simulation/test_bullpen_usage.py`](../../tests/unit/simulation/test_bullpen_usage.py) | 127 | SIM-427 — the pen's facts from the box (`simulation/setup/resolve_pen.py`). | — |
| [`tests/unit/simulation/test_cache_codec.py`](../../tests/unit/simulation/test_cache_codec.py) | 331 | tests/unit/simulation/test_cache_codec.py -- the Redis cache stores JSON, never a pickle. | — |
| [`tests/unit/simulation/test_dropped_third_strike_credits.py`](../../tests/unit/simulation/test_dropped_third_strike_credits.py) | 380 | The box-score credits on the dropped-third-strike play. | — |
| [`tests/unit/simulation/test_fatigue_kernel_scan.py`](../../tests/unit/simulation/test_fatigue_kernel_scan.py) | 165 | The arithmetic of the offline fatigue-kernel scan (scripts/probes/fatigue_kernel_scan.py). | — |
| [`tests/unit/simulation/test_fence_sector_index.py`](../../tests/unit/simulation/test_fence_sector_index.py) | 79 | The sampler's one sector helper equals the two copies it replaced. | — |
| [`tests/unit/simulation/test_fielder_map.py`](../../tests/unit/simulation/test_fielder_map.py) | 403 | The per-position fielder map: the builder in `simulation/setup/resolve_lineup.py` that turns a resolved lineup into the `{defensive-slot name: player_id}` map `FieldSnapshot.from_game_state` consumes. | — |
| [`tests/unit/simulation/test_fielding_and_baserunning_steps.py`](../../tests/unit/simulation/test_fielding_and_baserunning_steps.py) | 351 | The loop's **fielding** step and its **baserunning + steals** step (:class:`simulation.game.play_game.StateMachine`), plus the dropped-third-strike edge. | — |
| [`tests/unit/simulation/test_flag_registry.py`](../../tests/unit/simulation/test_flag_registry.py) | 138 | The `SIM_*` flag registry (`simulation/flags.py`). | — |
| [`tests/unit/simulation/test_game_page_grading.py`](../../tests/unit/simulation/test_game_page_grading.py) | 51 | The game page's betting box: each side graded on the real final. | — |
| [`tests/unit/simulation/test_game_page_whatif.py`](../../tests/unit/simulation/test_game_page_whatif.py) | 581 | The game page's "what if": the real plays, the state at a plate appearance, managerial changes, and simulating the rest of the game from that point. | — |
| [`tests/unit/simulation/test_game_sim_summary.py`](../../tests/unit/simulation/test_game_sim_summary.py) | 255 | The **multi-iteration aggregation contract** :class:`simulation.outputs.summarize_runs.GameSimSummary`. | — |
| [`tests/unit/simulation/test_game_state_contract.py`](../../tests/unit/simulation/test_game_state_contract.py) | 297 | Tests of the `GameState` / `PlayResult` dataclass contract. | — |
| [`tests/unit/simulation/test_hit_by_pitch.py`](../../tests/unit/simulation/test_hit_by_pitch.py) | 132 | Tests that a hit by pitch (HBP) is its own pitch outcome, never a walk. | — |
| [`tests/unit/simulation/test_incomplete_lineup_api.py`](../../tests/unit/simulation/test_incomplete_lineup_api.py) | 240 | A known game whose lineup rows do not make a playable game answers 503, not 404. | — |
| [`tests/unit/simulation/test_inning_grid.py`](../../tests/unit/simulation/test_inning_grid.py) | 273 | The inning grid on the per-game result and the cached summary. | — |
| [`tests/unit/simulation/test_invalid_state_detection.py`](../../tests/unit/simulation/test_invalid_state_detection.py) | 450 | The **invalid-state detection harness** for the simulation loop. | — |
| [`tests/unit/simulation/test_linescore.py`](../../tests/unit/simulation/test_linescore.py) | 261 | Tests of the per-inning linescore and the team R/H/E in simulation.outputs.linescore. | — |
| [`tests/unit/simulation/test_lineup_resolver.py`](../../tests/unit/simulation/test_lineup_resolver.py) | 621 | The runtime lineup / substitution resolver (`simulation/setup/resolve_lineup.py`): it reads the lineup store to BUILD a `GameState`. | — |
| [`tests/unit/simulation/test_live_run_lines.py`](../../tests/unit/simulation/test_live_run_lines.py) | 175 | The live betting pages price a run line by its shape. | — |
| [`tests/unit/simulation/test_manager_decisions.py`](../../tests/unit/simulation/test_manager_decisions.py) | 251 | The manager decisions of the simulation loop's pre-pitch hook (`simulation/game/play_game.py`): the leverage index and the intentional walk. | — |
| [`tests/unit/simulation/test_manager_model.py`](../../tests/unit/simulation/test_manager_model.py) | 383 | The manager plumbing around the pitching-change draw: the **pitch count** and the **SIM_MANAGER gate** (the manager wiring in the production factory and the `simulate_game` passthrough). | — |
| [`tests/unit/simulation/test_manager_profile_snapshot.py`](../../tests/unit/simulation/test_manager_profile_snapshot.py) | 461 | Tests that the API's runs read each manager's profile from the boot snapshot. | — |
| [`tests/unit/simulation/test_matchup_weight_cache.py`](../../tests/unit/simulation/test_matchup_weight_cache.py) | 341 | The full-pool weight cache has THREE lifetimes, not one. | — |
| [`tests/unit/simulation/test_no_pitch_readers.py`](../../tests/unit/simulation/test_no_pitch_readers.py) | 574 | Every reader of a per-pitch result handles the no-pitch result. | — |
| [`tests/unit/simulation/test_outs_identity.py`](../../tests/unit/simulation/test_outs_identity.py) | 306 | Every out on a pitcher's line: the identity over whole games. | — |
| [`tests/unit/simulation/test_park_factor_snapshot.py`](../../tests/unit/simulation/test_park_factor_snapshot.py) | 220 | Tests that the app holds no handle on the statistics DuckDB file. | — |
| [`tests/unit/simulation/test_persistent_process_pool.py`](../../tests/unit/simulation/test_persistent_process_pool.py) | 286 | The **persistent (warm) ProcessPool + shared-memory lifecycle** of :class:`simulation.run_batch.BatchRunner` for the long-lived API. | — |
| [`tests/unit/simulation/test_pitch_cell_index.py`](../../tests/unit/simulation/test_pitch_cell_index.py) | 435 | The pitch-draw CELL INDEX (plan: docs/audit/2026-09-04-sim467-518-plan.md §5). | — |
| [`tests/unit/simulation/test_pitcher_decisions.py`](../../tests/unit/simulation/test_pitcher_decisions.py) | 328 | Tests of the winning / losing / save pitcher attribution. | — |
| [`tests/unit/simulation/test_pitcher_outs_credit.py`](../../tests/unit/simulation/test_pitcher_outs_credit.py) | 478 | Every out on a pitcher's line (the plan's tests 1 to 18). | — |
| [`tests/unit/simulation/test_play_pitcher_decisions.py`](../../tests/unit/simulation/test_play_pitcher_decisions.py) | 767 | The play names its own pitcher, and the win module reads it. | — |
| [`tests/unit/simulation/test_play_recorder.py`](../../tests/unit/simulation/test_play_recorder.py) | 176 | Tests of simulation/outputs/record_plays.py: the capture of ONE game's ordered PlayResult stream, without changing the loop. | — |
| [`tests/unit/simulation/test_play_snapshots.py`](../../tests/unit/simulation/test_play_snapshots.py) | 312 | The field/baserunner state and pitch-level play-by-play snapshot contracts in `simulation.outputs.field_snapshots`. | — |
| [`tests/unit/simulation/test_player_stat_lines.py`](../../tests/unit/simulation/test_player_stat_lines.py) | 364 | Tests of the per-player stat lines the state machine keeps. | — |
| [`tests/unit/simulation/test_projections_on_pool.py`](../../tests/unit/simulation/test_projections_on_pool.py) | 370 | The game page's projections run on the worker pool and name each player. | — |
| [`tests/unit/simulation/test_prop_distributions.py`](../../tests/unit/simulation/test_prop_distributions.py) | 326 | The **prop-distribution aggregator** :mod:`simulation.outputs.prop_distributions`. | — |
| [`tests/unit/simulation/test_prop_wrappers.py`](../../tests/unit/simulation/test_prop_wrappers.py) | 382 | The seven prop markets beyond the eight core props in :mod:`simulation.outputs.prop_distributions` (the fifteen prop markets, SIM-421). | — |
| [`tests/unit/simulation/test_receiving_kernel_consumers.py`](../../tests/unit/simulation/test_receiving_kernel_consumers.py) | 213 | The got-away pitch: the sampler's read of the drawn row and its resolution in the loop. | — |
| [`tests/unit/simulation/test_relief_draw.py`](../../tests/unit/simulation/test_relief_draw.py) | 701 | Tests of each team's real manager for the pitching change. | — |
| [`tests/unit/simulation/test_replay_store.py`](../../tests/unit/simulation/test_replay_store.py) | 571 | The game page's linescore and play-by-play show a simulated game. | — |
| [`tests/unit/simulation/test_rng_streams.py`](../../tests/unit/simulation/test_rng_streams.py) | 279 | Tests that the loop rng and the full-pool rng are INDEPENDENT streams. | — |
| [`tests/unit/simulation/test_run_ledger.py`](../../tests/unit/simulation/test_run_ledger.py) | 716 | The run-value ledger is TOLD its two base-out states. | — |
| [`tests/unit/simulation/test_run_resolution.py`](../../tests/unit/simulation/test_run_resolution.py) | 227 | The Statcast events vocabulary and the RE24 run resolution. | — |
| [`tests/unit/simulation/test_runner_run_credit.py`](../../tests/unit/simulation/test_runner_run_credit.py) | 383 | The per-runner R credit on a terminal pitch (the prop-market work, SIM-421). | — |
| [`tests/unit/simulation/test_running_game_on_the_pitch.py`](../../tests/unit/simulation/test_running_game_on_the_pitch.py) | 1,134 | The running game on the pitch: the loop's order and its rules. | — |
| [`tests/unit/simulation/test_script_flag_names.py`](../../tests/unit/simulation/test_script_flag_names.py) | 68 | Every `SIM_*` name the tools of `scripts/` and `validation/` use is a registered flag (`simulation/flags.py`). | — |
| [`tests/unit/simulation/test_segment_edges.py`](../../tests/unit/simulation/test_segment_edges.py) | 729 | The twelve segment and team markets on /edges and /signals. | — |
| [`tests/unit/simulation/test_shared_memory_attach.py`](../../tests/unit/simulation/test_shared_memory_attach.py) | 285 | The **shared-memory zero-copy ATTACH** of the read-only payload (the engine-artifact arrays) into worker processes: :func:`simulation.run_batch.publish_shared_arrays` (parent) + :func:`~simulation.run_batch._worker_in... | — |
| [`tests/unit/simulation/test_sim_jobs.py`](../../tests/unit/simulation/test_sim_jobs.py) | 420 | The simulation run jobs: the runner's chunked job, the registry and the routes. | 1: `test_game_page_whatif.py` |
| [`tests/unit/simulation/test_sim_kwargs.py`](../../tests/unit/simulation/test_sim_kwargs.py) | 1,507 | The shared `simulate_game` kwargs builder + the park-factor resolver. | — |
| [`tests/unit/simulation/test_sim_store.py`](../../tests/unit/simulation/test_sim_store.py) | 467 | SIM-356 -- unit tests for db/sim_store.py (durable sim-result + pitch-snapshot persistence) and its two migrations (Alembic 0014 / DuckDB 0008). | — |
| [`tests/unit/simulation/test_simulate_game_driver.py`](../../tests/unit/simulation/test_simulate_game_driver.py) | 353 | The **full-game driver** `simulate_game()` and its game-level loop control (regulation / walk-off / extra innings / ghost runner / deterministic seeding) in `simulation/game/play_game.py`. | — |
| [`tests/unit/simulation/test_simulate_game_requires_lineup.py`](../../tests/unit/simulation/test_simulate_game_requires_lineup.py) | 127 | `simulate_game` refuses a game with no batting order BEFORE the first pitch. | — |
| [`tests/unit/simulation/test_simulate_matchup.py`](../../tests/unit/simulation/test_simulate_matchup.py) | 236 | The one way in (`simulation/simulate_matchup.py`): a game id to a finished batch. | — |
| [`tests/unit/simulation/test_simulation_constants.py`](../../tests/unit/simulation/test_simulation_constants.py) | 125 | Unit tests for the constants module (`simulation/vocabulary.py`). | — |
| [`tests/unit/simulation/test_situation_sigma_env.py`](../../tests/unit/simulation/test_situation_sigma_env.py) | 112 | The pitch draw's situation bandwidth has an environment variable. | — |
| [`tests/unit/simulation/test_situational_decisions.py`](../../tests/unit/simulation/test_situational_decisions.py) | 135 | Whole games with and without a manager profile complete validly. | — |
| [`tests/unit/simulation/test_smoke_outs_gate.py`](../../tests/unit/simulation/test_smoke_outs_gate.py) | 266 | The outs check in the smoke harness (tests 29 and 30 of the pitcher-outs plan, `docs/audit/2026-10-04-sim557-pitcher-outs-credit-plan.md`). | — |
| [`tests/unit/simulation/test_starter_resolution.py`](../../tests/unit/simulation/test_starter_resolution.py) | 438 | Tests that each side's starting pitcher comes from the official box, and that a game with a missing starter is refused (the real starter on both sides, SIM-558). | — |
| [`tests/unit/simulation/test_state_machine.py`](../../tests/unit/simulation/test_state_machine.py) | 310 | The GameState-driven plate-appearance / half-inning **state machine** (:class:`simulation.game.play_game.StateMachine`). | — |
| [`tests/unit/simulation/test_steal_run_credit.py`](../../tests/unit/simulation/test_steal_run_credit.py) | 125 | Tests that a steal run earns no RBI (Rule 9.04(b)) and stays EARNED (9.16(a)). | — |
| [`tests/unit/simulation/test_transition_draw.py`](../../tests/unit/simulation/test_transition_draw.py) | 499 | The transition fielding draw + the five-scenario advancement draws (the owner's rulings of 2026-08-19). | — |
| [`tests/unit/simulation/test_validate_props.py`](../../tests/unit/simulation/test_validate_props.py) | 528 | Validate prop PMFs (a probability for each count) and fit the win-probability reliability curve over synthetic, deterministic outcomes; derive real prop actuals from per-PA `events`. | — |
| [`tests/unit/simulation/test_win_probability.py`](../../tests/unit/simulation/test_win_probability.py) | 337 | Tests of the calibrated game win probability, :func:`simulation.outputs.win_probability.win_probability`. | — |
| [`tests/unit/simulation/test_worker_forkserver.py`](../../tests/unit/simulation/test_worker_forkserver.py) | 51 | tests/unit/simulation/test_worker_forkserver.py — the worker pool's start method. | — |
| [`tests/unit/simulation/test_worker_prewarm.py`](../../tests/unit/simulation/test_worker_prewarm.py) | 293 | The worker contracts the cold-worker `/simulate` speed rests on. | — |
| [`tests/unit/test_check_file_integrity.py`](../../tests/unit/test_check_file_integrity.py) | 150 | Unit tests for `scripts/check_file_integrity.py`, the file-integrity guard. | — |
| [`tests/unit/test_docs_alembic_head.py`](../../tests/unit/test_docs_alembic_head.py) | 58 | Doc guard: the Alembic head the living docs cite is the newest migration on disk. | — |
| [`tests/unit/test_docs_duckdb_version.py`](../../tests/unit/test_docs_duckdb_version.py) | 66 | Doc guard: the DuckDB schema version the living docs cite is the one on disk. | — |
| [`tests/unit/test_docs_file_index.py`](../../tests/unit/test_docs_file_index.py) | 64 | Doc guard: the file index lists every source file in its review stage. | — |
| [`tests/unit/test_docs_function_index.py`](../../tests/unit/test_docs_function_index.py) | 58 | Doc guard: the function index matches the code. | — |
| [`tests/unit/test_migration_chain.py`](../../tests/unit/test_migration_chain.py) | 40 | The first eleven Alembic migrations form one unbroken chain: each names the one before it as its `down_revision`. | — |
| [`tests/unit/test_nginx_resolve.py`](../../tests/unit/test_nginx_resolve.py) | 79 | nginx re-resolves the app's name while it runs. | — |
| [`tests/unit/test_no_default_password.py`](../../tests/unit/test_no_default_password.py) | 270 | Text guards on the deployment configuration. | — |
| [`tests/unit/test_pool_index_prune.py`](../../tests/unit/test_pool_index_prune.py) | 144 | Unit test for migration 0005, which prunes the DuckDB sim-pool indexes. | — |
| [`tests/unit/test_pool_index_reconcile.py`](../../tests/unit/test_pool_index_reconcile.py) | 213 | Unit test for migration 0006, which reconciles the DuckDB sim-pool indexes to the play-pool query contract (SIM-111, section 6.2) and adds `stand`-bearing composites. | — |
| [`tests/unit/test_schema_pitch_indexes.py`](../../tests/unit/test_schema_pitch_indexes.py) | 114 | The indexes on `raw.pitches`, in the canonical schema and in their migrations: the composite situation index (the situation similarity engine), the (pitcher, season) clean-row index (the profile computor's hot path),... | — |
| [`tests/unit/test_steal_weight_volume_probe.py`](../../tests/unit/test_steal_weight_volume_probe.py) | 116 | The steal-weight volume probe's arithmetic, on synthetic inputs (no DB, no bundle). | — |
| [`tests/unit/validation/test_accuracy_comparison.py`](../../tests/unit/validation/test_accuracy_comparison.py) | 1,166 | Unit tests for the sim-vs-closing-line accuracy comparison (`validation/accuracy/accuracy_comparison.py`). | — |
| [`tests/unit/validation/test_accuracy_comparison_props.py`](../../tests/unit/validation/test_accuracy_comparison_props.py) | 718 | The backtest wiring for the fifteen prop markets (the prop-market work, SIM-421) and the official box-score ground truth (the owner's ruling to grade props on the box, SIM-545), in the accuracy comparison (`validation... | — |
| [`tests/unit/validation/test_accuracy_fit_instruments.py`](../../tests/unit/validation/test_accuracy_fit_instruments.py) | 466 | The instruments of the joint-fit plan (the accuracy fit, SIM-548), on synthetic inputs (no DB, no bundle): | — |
| [`tests/unit/validation/test_accuracy_hypothetical_return.py`](../../tests/unit/validation/test_accuracy_hypothetical_return.py) | 404 | Unit tests for the hypothetical dollar return, an OPT-IN companion report to the accuracy comparison in `validation/accuracy/accuracy_comparison.py`. | — |
| [`tests/unit/validation/test_accuracy_minimum_sample.py`](../../tests/unit/validation/test_accuracy_minimum_sample.py) | 544 | Unit tests for the stated MINIMUM SAMPLE SIZE of the accuracy reports that need one (`validation/accuracy/confidence.py`): the sim-vs-closing-line accuracy comparison and the hypothetical dollar return. | — |
| [`tests/unit/validation/test_designed_experiment.py`](../../tests/unit/validation/test_designed_experiment.py) | 274 | The designed-experiment runner (validation/weight_fit/designed_experiment.py), on synthetic reports (no DB, no bundle). | — |
| [`tests/unit/validation/test_fence_counters.py`](../../tests/unit/validation/test_fence_counters.py) | 221 | The fence counters in the harness and the acceptance lane's JSON record. | — |
| [`tests/unit/validation/test_filter_cells.py`](../../tests/unit/validation/test_filter_cells.py) | 1,048 | Unit tests for the filter-cell measurement (`validation/measure_filter_cells.py`). | — |
| [`tests/unit/validation/test_market_calibration.py`](../../tests/unit/validation/test_market_calibration.py) | 253 | The calibration layer's fit and the composite objective (no DB, no bundle): | — |
| [`tests/unit/validation/test_odds_readers.py`](../../tests/unit/validation/test_odds_readers.py) | 1,060 | The odds readers (tests 15 and 16 of the one-book-per-row plan, SIM-555: `docs/audit/2026-09-25-sim555-one-book-per-odds-row-plan.md` §5.5, §7). | — |
| [`tests/unit/validation/test_pair_accuracy.py`](../../tests/unit/validation/test_pair_accuracy.py) | 173 | Pairing two accuracy-comparison reports (validation/accuracy/pair_accuracy.py). | — |
| [`tests/unit/validation/test_probabilistic_backtester.py`](../../tests/unit/validation/test_probabilistic_backtester.py) | 324 | The calibration and accuracy metrics of the probabilistic backtester. | — |
| [`tests/unit/validation/test_prop_ground_truth.py`](../../tests/unit/validation/test_prop_ground_truth.py) | 146 | The one copy of the prop ground-truth readers (SIM-618) and of the strikeout labels. | — |
| [`tests/unit/validation/test_replay_chi_squared.py`](../../tests/unit/validation/test_replay_chi_squared.py) | 348 | Tests of the historical-replay harness and its chi-squared goodness-of-fit. | — |
| [`tests/unit/validation/test_running_game_replay.py`](../../tests/unit/validation/test_running_game_replay.py) | 281 | The running-game replay's arithmetic, on synthetic inputs (no DB, no bundle). | — |
| [`tests/unit/validation/test_tools_follow_the_pool_window.py`](../../tests/unit/validation/test_tools_follow_the_pool_window.py) | 282 | The measuring tools read the pool window from the pool, so they follow the year turn (SIM-693). | — |
| [`tests/integration/__init__.py`](../../tests/integration/__init__.py) | 7 | Package marker. | — |
| [`tests/integration/conftest.py`](../../tests/integration/conftest.py) | 274 | Provides session-scoped testcontainers fixtures for PostgreSQL 15 and Redis 7. | 2: `test_etl_flow.py`, `test_schema_migrations.py` |
| [`tests/integration/test_api_end_to_end.py`](../../tests/integration/test_api_end_to_end.py) | 627 | The API + WebSocket + historical-replay END-TO-END test suite. | — |
| [`tests/integration/test_batch_runner_stress.py`](../../tests/integration/test_batch_runner_stress.py) | 460 | The stress / concurrency / leak suite for the persistent BatchRunner and the /simulate request path. | — |
| [`tests/integration/test_etl_flow.py`](../../tests/integration/test_etl_flow.py) | 425 | Verifies the end-to-end write path for the ETL freshness tracking system against the *canonical* schema created by Alembic migration 0003: | — |
| [`tests/integration/test_live_game_upsert.py`](../../tests/integration/test_live_game_upsert.py) | 233 | Drives the real `LiveIngestionPipeline._upsert_game_record()` (live/follow_games.py), which writes the row through `write_live_game_row()` (ingest/games/write_parent_rows.py), against the migrated schema. | — |
| [`tests/integration/test_live_pipeline_upsert.py`](../../tests/integration/test_live_pipeline_upsert.py) | 250 | Drives the real `write_live_state()` (ingest/games/write_live_state.py), the write the live service runs on each refresh, against the migrated schema: | — |
| [`tests/integration/test_schema_migrations.py`](../../tests/integration/test_schema_migrations.py) | 589 | Verifies that `alembic upgrade head` produces the complete production schema in a fresh PostgreSQL 15 database. | — |
| [`tests/performance/__init__.py`](../../tests/performance/__init__.py) | 1 | Performance benchmark suite. | — |
| [`tests/performance/bench_api_simulate.py`](../../tests/performance/bench_api_simulate.py) | 343 | The end-to-end `GET /api/games/{game_pk}/simulate` latency perf gate. | — |
| [`tests/performance/bench_simulation.py`](../../tests/performance/bench_simulation.py) | 634 | The performance benchmark harness. | — |
| [`tests/fixtures/mlb_game_feed/record_fixtures.py`](../../tests/fixtures/mlb_game_feed/record_fixtures.py) | 203 | Record trimmed league game feeds for the tests that parse the feed. | — |
| [`tests/bp_recorded.py`](../../tests/bp_recorded.py) | 183 | The real BettingPros provider, fed by recorded real responses. | 10: `test_betting_load.py`, `test_odds_writers.py`, `test_live_pipeline.py` +7 |
| [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) | 760 | MLB Baseball Simulation Platform — CI Pipeline (SIM-146) | — |
| [`.github/workflows/acceptance-nightly.yml`](../../.github/workflows/acceptance-nightly.yml) | 343 | MLB Baseball Simulation Platform — Production-config acceptance bands (SIM-450) | — |
| [`.github/workflows/docker-release.yml`](../../.github/workflows/docker-release.yml) | 89 | MLB Baseball Simulation Platform — Docker Release (SIM-146) | — |
| [`.github/workflows/frontend-release.yml`](../../.github/workflows/frontend-release.yml) | 84 | MLB Baseball Simulation Platform — Frontend Docker Release (SIM-401) | — |
| [`.github/workflows/integration-weekly.yml`](../../.github/workflows/integration-weekly.yml) | 81 | MLB Baseball Simulation Platform — Weekly Integration Tests (SIM-146) | — |
| [`.github/workflows/perf-weekly.yml`](../../.github/workflows/perf-weekly.yml) | 110 | MLB Baseball Simulation Platform — Weekly Performance Benchmarks (SIM-118) | — |
