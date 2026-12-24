# Function index: 6. Profiles and pools: the DuckDB layer

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-6) says what this stage is.

## `profiles/build_profiles.py`

[Source](../../../profiles/build_profiles.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `run` | Run the nightly build for `seasons` (default: the current year). | `main`; 1 test file | `build_all`, `connection.open_connection` |
| `build_all` | Call every step of the build in order, on an open connection: the recipe. | `run`; 6 test files | `build_advancement_pool.build_advancement_opportunity_pool`, `build_batted_ball_pool.build_outcome_pool`, `build_ibb_rates.build_ibb_rates`, `build_pitch_pool.build_pitch_pool`, `build_steal_opportunity_pool.build_steal_opportunity_pool`, `build_stolen_base_pool.build_stolen_base_pool`, `aggregate_catcher_seasons.aggregate_catcher_season_metrics`, `aggregate_fielder_seasons.aggregate_fielder_season_metrics`, +22 more |
| `main` | Parse the arguments, run the build, then compute the league averages. | `build_profiles` (module level); 1 test file | `run`, `compute_league_averages.compute_league_averages` |

## `profiles/connection.py`

[Source](../../../profiles/connection.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `open_connection` | Open the DuckDB file, attach Postgres as `pg` and apply the schema; return the connection. | `build_profiles.run`; 1 test file | `apply_schema`, `dsn.attach_pg` |
| `apply_schema` | Create the DuckDB tables from `db/schemas/02_duckdb_schema.sql` when absent. | `open_connection`; 1 test file | `introspect.duck_relation_readable` |

## `profiles/keep_one_cutoff.py`

[Source](../../../profiles/keep_one_cutoff.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `refuse_a_mixed_cutoff` | Raise RuntimeError when a rebuild of `seasons` would leave `table` at two cutoffs. | `aggregate_catcher_seasons.aggregate_catcher_season_metrics`, `aggregate_fielder_seasons.aggregate_fielder_season_metrics`, `build_batter_profiles.compute_batter_profiles`, `build_manager_profiles.compute_manager_profiles`, `build_pitcher_profiles.compute_pitcher_profiles`, `build_profiles.build_all`, `build_running_game_profiles.build_baserunner_steal_metrics`, `build_running_game_profiles.build_pitcher_steal_metrics`, +1 more; 1 test file | `_season_last_game_date`, `sql.sql_seasons` |
| `_season_last_game_date` | Return the date of `season`'s last game in `raw.pitches`. | `refuse_a_mixed_cutoff` | — |
| `stamp_one_cutoff` | Stamp every row of `table` at the build's cutoff, not only the rows with no stamp. | `aggregate_catcher_seasons.aggregate_catcher_season_metrics`, `aggregate_fielder_seasons.aggregate_fielder_season_metrics`, `build_batter_profiles.compute_batter_profiles`, `build_manager_profiles.compute_manager_profiles`, `build_pitcher_profiles.compute_pitcher_profiles`, `build_running_game_profiles.build_baserunner_steal_metrics`, `build_running_game_profiles.build_pitcher_steal_metrics`, `build_running_game_profiles.compute_baserunner_profiles`; 1 test file | — |

## `profiles/clear_seasons.py`

[Source](../../../profiles/clear_seasons.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ensure_index_if_not_exists` | Return a `CREATE [UNIQUE] INDEX` statement with `IF NOT EXISTS` added. | `_recreate_indexes`; 1 test file | — |
| `delete_season_rows` | Delete `seasons` from `table`, and every later season on a cutoff build. | `aggregate_catcher_seasons.aggregate_catcher_season_metrics`, `aggregate_fielder_seasons.aggregate_fielder_season_metrics`, `build_batter_profiles.compute_batter_profiles`, `build_manager_profiles.compute_manager_profiles`, `build_pitcher_profiles.compute_pitcher_profiles`, `build_running_game_profiles.build_baserunner_steal_metrics`, `build_running_game_profiles.build_pitcher_steal_metrics`, `build_running_game_profiles.compute_baserunner_profiles` | `sql.sql_seasons` |
| `delete_seasons` | Remove the rows of `seasons` from every season-keyed derived table, on a full rebuild. | `build_profiles.build_all`; 1 test file | `_recreate_indexes`, `sql.sql_seasons` |
| `_recreate_indexes` | Recreate the dropped secondary indexes; return the names that failed. | `delete_seasons`; 1 test file | `ensure_index_if_not_exists` |

## `profiles/read_sources.py`

[Source](../../../profiles/read_sources.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `play_events_outs_cte` | Return the SQL of the pickoff outs per (pitcher, season), from `raw.play_events`. | `build_pitcher_profiles.compute_pitcher_profiles`, `build_running_game_profiles.build_pitcher_steal_metrics`; 1 test file | `introspect.duck_relation_readable`, `sql.sql_date_cutoff` |
| `savant_season_sql` | Return the SQL of the season that an undated Savant board joins on. | `aggregate_catcher_seasons.aggregate_catcher_season_metrics`, `aggregate_fielder_seasons.aggregate_fielder_season_metrics`, `build_running_game_profiles.build_baserunner_steal_metrics`, `build_running_game_profiles.build_pitcher_steal_metrics`, `build_running_game_profiles.compute_baserunner_profiles`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |
| `play_events_disengagement_cte` | Return the SQL of the pickoff throws and step-offs per (pitcher, season). | `build_running_game_profiles.build_pitcher_steal_metrics`; 1 test file | `introspect.duck_relation_readable`, `sql.sql_date_cutoff` |

## `profiles/sql.py`

[Source](../../../profiles/sql.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `sql_seasons` | Render seasons as the inside of a SQL `IN` list: `2025, 2026`. | `export_advancement_pool.build_advancement_pool_artifact`, `export_batted_ball_pool.build_battedball_pool_artifact`, `export_catcher_receiving.build_receiving_profiles`, `export_park_geometry.build_park_geometry`, `export_park_geometry.load_air_balls`, `export_pitch_pool.build_pitch_pool_artifact`, `export_pitching_change_pool.build_pitching_change_pool`, `export_steal_pool.build_steal_pool_artifact`, +65 more | — |
| `sql_date_cutoff` | Return the `AND game_date <= DATE '...'` filter of a cutoff build; "" with no cutoff. | `build_manager_profiles.compute_manager_profiles`, `build_pitcher_profiles.compute_pitcher_profiles`, `build_run_expectancy.build_run_expectancy_matrix`, `build_running_game_profiles.build_baserunner_steal_metrics`, `build_running_game_profiles.build_pitcher_steal_metrics`, `build_running_game_profiles.compute_baserunner_profiles`, `fill_late_columns.compute_catcher_uncaught_k3`, `fill_late_columns.fill_outfield_arm_block`, +11 more; 2 test files | — |
| `sql_swing_pivot` | Return the SQL that turns the three split ROWS per batter-season into one row of columns. | `build_batter_profiles.compute_batter_profiles` | — |
| `sql_stance_pivot` | Return the SQL that turns the per-batting-side stance ROWS into one row of columns. | `build_batter_profiles.compute_batter_profiles` | — |
| `sql_swing_select` | Return the SQL of the swing columns, one line per (feature, split). | `build_batter_profiles.compute_batter_profiles`; 2 test files | — |
| `sql_pitch_swing_agg` | Return the SQL of the per-pitch swing aggregate, one line per (feature, split). | `build_batter_profiles.compute_batter_profiles`; 1 test file | — |
| `sql_stance_select` | Return the SQL of the stance columns, one line per (feature, split). | `build_batter_profiles.compute_batter_profiles`; 1 test file | — |
| `barrel_case_sql` | Return a DuckDB boolean expression, TRUE when the row is a Statcast barrel. | `build_batter_profiles.compute_batter_profiles`; 1 test file | — |
| `sql_credit_mask` | Return the SQL of a POSITION bitmask of fielding credits. | `build_batted_ball_pool.build_outcome_pool`; 1 test file | — |

## `profiles/shrink_to_league.py`

[Source](../../../profiles/shrink_to_league.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `own_share` | Return the share of the result that the player's own value keeps. | `shrink_to_league`, `baserunner.BaserunnerSimilarityEngine._load_profiles`, `baserunner_steal.BaserunnerStealSimilarityEngine._load_profiles`, `batter.BatterSimilarityEngine._load_profiles`, `catcher.CatcherSimilarityEngine._load_profiles`, `fielder.FielderSimilarityEngine._load_profiles`, `manager.ManagerSimilarityEngine._load_profiles`, `pitcher.PitcherSimilarityEngine._load_profiles`, +1 more; 7 test files | — |
| `shrink_to_league` | Blend own values with the league's: `share * own + (1 - share) * league`. | `baserunner.BaserunnerSimilarityEngine._apply_shrinkage`, `baserunner_steal.BaserunnerStealSimilarityEngine._apply_shrinkage`, `batter.BatterSimilarityEngine._apply_shrinkage`, `catcher.CatcherSimilarityEngine._apply_shrinkage`, `fielder.FielderSimilarityEngine._apply_shrinkage`, `manager.ManagerSimilarityEngine._apply_shrinkage`, `pitcher.PitcherSimilarityEngine._apply_shrinkage`, `pitcher_steal.PitcherStealSimilarityEngine._apply_shrinkage`; 4 test files | `own_share` |
| `shrink_counts_to_league` | Return the count form of the rule: `(own_total + prior * league) / (n + prior)`. | `export_catcher_receiving.build_receiving_profiles`; 1 test file | — |
| `shrink_counts_to_league_sql` | Return :func:`shrink_counts_to_league` as a SQL expression. | `build_park_factors.compute_park_factors`, `fill_late_columns.compute_catcher_uncaught_k3`; 1 test file | — |

## `profiles/build_park_factors.py`

[Source](../../../profiles/build_park_factors.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `compute_park_factors` | Rebuild `derived.park_factors`: one row per venue, season and event type. | `build_profiles.build_all`; 1 test file | `shrink_to_league.shrink_counts_to_league_sql`, `sql.sql_seasons` |

## `profiles/build_pitcher_profiles.py`

[Source](../../../profiles/build_pitcher_profiles.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `compute_pitcher_profiles` | Rebuild the pitcher profiles of `seasons` and their arsenal mixtures. | `build_profiles.build_all`; 3 test files | `check_leakage.assert_pitcher_profiles_have_no_leakage`, `clear_seasons.delete_season_rows`, `fit_arsenals.chunk_tasks`, `fit_arsenals.fit_gmm_batch`, `fit_arsenals.flush_gmm_results`, `fit_arsenals.resolve_gmm_workers`, `keep_one_cutoff.refuse_a_mixed_cutoff`, `keep_one_cutoff.stamp_one_cutoff`, +3 more |

## `profiles/build_batter_profiles.py`

[Source](../../../profiles/build_batter_profiles.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `compute_batter_profiles` | Rebuild `derived.batter_season_metrics` for `seasons`. | `build_profiles.build_all`; 3 test files | `check_leakage.assert_batter_profiles_have_no_leakage`, `clear_seasons.delete_season_rows`, `keep_one_cutoff.refuse_a_mixed_cutoff`, `keep_one_cutoff.stamp_one_cutoff`, `sql.barrel_case_sql`, `sql.sql_pitch_swing_agg`, `sql.sql_seasons`, `sql.sql_stance_pivot`, +3 more |

## `profiles/build_running_game_profiles.py`

[Source](../../../profiles/build_running_game_profiles.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `compute_baserunner_profiles` | Build each runner's season profile: the extra-base advancement rates and the stolen-base rates, from the runner columns of `raw.pitches`. | `build_profiles.build_all`; 3 test files | `statcast_codes.sql_steal_attempt`, `statcast_codes.sql_steal_success`, `check_leakage.assert_baserunner_profiles_have_no_leakage`, `clear_seasons.delete_season_rows`, `keep_one_cutoff.refuse_a_mixed_cutoff`, `keep_one_cutoff.stamp_one_cutoff`, `read_sources.savant_season_sql`, `sql.sql_date_cutoff`, +1 more |
| `build_baserunner_steal_metrics` | Build `derived.baserunner_steal_metrics`, the table the steal-runner similarity engine reads. | `build_profiles.build_all`; 3 test files | `statcast_codes.sql_steal_attempt`, `statcast_codes.sql_steal_success`, `check_leakage.assert_baserunner_steal_profiles_have_no_leakage`, `clear_seasons.delete_season_rows`, `keep_one_cutoff.refuse_a_mixed_cutoff`, `keep_one_cutoff.stamp_one_cutoff`, `read_sources.savant_season_sql`, `sql.sql_date_cutoff`, +1 more |
| `build_pitcher_steal_metrics` | Build `derived.pitcher_steal_metrics`, the table the pitcher-hold similarity engine reads. | `build_profiles.build_all`; 5 test files | `statcast_codes.sql_steal_attempt`, `statcast_codes.sql_steal_success`, `check_leakage.assert_pitcher_steal_profiles_have_no_leakage`, `clear_seasons.delete_season_rows`, `keep_one_cutoff.refuse_a_mixed_cutoff`, `keep_one_cutoff.stamp_one_cutoff`, `read_sources.play_events_disengagement_cte`, `read_sources.play_events_outs_cte`, +3 more |

## `profiles/build_manager_profiles.py`

[Source](../../../profiles/build_manager_profiles.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `compute_manager_profiles` | Build each manager's season profile in the manager engine's terms: usage, aggression and platoon. | `build_profiles.build_all`; 4 test files | `statcast_codes.sql_steal_attempt`, `check_leakage.assert_manager_profiles_have_no_leakage`, `clear_seasons.delete_season_rows`, `keep_one_cutoff.refuse_a_mixed_cutoff`, `keep_one_cutoff.stamp_one_cutoff`, `sql.sql_date_cutoff`, `sql.sql_seasons` |

## `profiles/build_at_bat_situations.py`

[Source](../../../profiles/build_at_bat_situations.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_at_bat_situations` | Write `derived.at_bat_situations`: one row per plate appearance of `seasons`. | `build_profiles.build_all` | `sql.sql_seasons` |

## `profiles/fit_arsenals.py`

[Source](../../../profiles/fit_arsenals.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_fit_gmm_for_pitcher` | Fit one pitcher-season's mixture; return `(model_json, component_rows)`. | `fit_gmm_batch`; 1 test file | `_label_component` |
| `resolve_gmm_workers` | Return the worker count of the mixture-fit pool: one per CPU core, less one for the parent. | `build_pitcher_profiles.compute_pitcher_profiles`; 1 test file | — |
| `chunk_tasks` | Deal `tasks` in turn into at most `n_chunks` non-empty lists. | `build_pitcher_profiles.compute_pitcher_profiles`; 1 test file | — |
| `fit_gmm_batch` | Fit the mixtures of a *chunk* of pitchers in one worker process. | `build_pitcher_profiles.compute_pitcher_profiles`; 1 test file | `_fit_gmm_for_pitcher` |
| `flush_gmm_results` | Write every mixture result in three set-based statements over registered frames. | `build_pitcher_profiles.compute_pitcher_profiles`; 1 test file | — |
| `_label_component` | Return a readable pitch-type label for a component, from its speed and movement, or None. | `_fit_gmm_for_pitcher`; 1 test file | — |

## `profiles/build_run_expectancy.py`

[Source](../../../profiles/build_run_expectancy.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_run_expectancy_matrix` | Build the 24-state run-expectancy matrix from the plate appearances of `seasons`. | `build_profiles.build_all`; 2 test files | `sql.sql_date_cutoff`, `sql.sql_seasons` |

## `profiles/fit_play_models.py`

[Source](../../../profiles/fit_play_models.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `compute_outfield_catch_probability` | Fit the outfield catch-probability model and score each play's OAA. | `build_profiles.build_all`; 2 test files | `statcast_codes.batter_retired`, `field_geometry.classify_direction_of`, `field_geometry.estimate_hang_time`, `field_geometry.fit_logistic_model`, `field_geometry.hc_to_feet`, `field_geometry.nearest_position`, `field_geometry.predict_proba`, `field_geometry.quick_auc`, +3 more |
| `compute_infield_oaa` | Fit the infield out-probability model and score each play's OAA. | `build_profiles.build_all`; 2 test files | `statcast_codes.play_outs`, `field_geometry.classify_direction_of`, `field_geometry.estimate_gb_travel_time`, `field_geometry.euclidean_hc`, `field_geometry.fit_logistic_model`, `field_geometry.hc_to_feet`, `field_geometry.nearest_position`, `field_geometry.predict_proba`, +6 more |

## `profiles/field_geometry.py`

[Source](../../../profiles/field_geometry.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `hc_to_feet` | Convert a distance in hit-coordinate units to feet. | `fit_play_models.compute_infield_oaa`, `fit_play_models.compute_outfield_catch_probability`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |
| `euclidean_hc` | Return the straight-line distance between two points, in hit-coordinate units. | `nearest_position`, `fit_play_models.compute_infield_oaa`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |
| `throw_seconds` | Return the seconds a throw takes over `distance_ft`; 999.0 for a speed of 0 or less. | `fit_play_models.compute_infield_oaa`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |
| `estimate_hang_time` | Estimate a batted ball's hang time in seconds, at least 0.5; None for an invalid input. | `fit_play_models.compute_outfield_catch_probability`; 1 test file | — |
| `estimate_gb_travel_time` | Estimate the seconds a ground ball takes to travel `distance_ft`, at least 0.1. | `fit_play_models.compute_infield_oaa`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |
| `classify_direction_of` | Classify the direction a fielder moves from his spot to the ball. | `fit_play_models.compute_infield_oaa`, `fit_play_models.compute_outfield_catch_probability`; 1 test file | — |
| `fit_logistic_model` | Fit a logistic regression on standardized features; return the model, or None. | `fit_play_models.compute_infield_oaa`, `fit_play_models.compute_outfield_catch_probability`, `score_catcher_pitches.compute_catcher_blocking`, `score_catcher_pitches.compute_catcher_framing`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |
| `predict_proba` | Return the positive-class probabilities of a model from `fit_logistic_model`. | `fit_play_models.compute_infield_oaa`, `fit_play_models.compute_outfield_catch_probability`, `score_catcher_pitches.compute_catcher_blocking`, `score_catcher_pitches.compute_catcher_framing`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |
| `quick_auc` | Return the AUC (area under the ROC curve) of `y_score`, or 0.0 when it fails. | `fit_play_models.compute_infield_oaa`, `fit_play_models.compute_outfield_catch_probability`; 1 test file | — |
| `nearest_position` | Return the position whose average spot is nearest the ball, and that distance in hc units. | `fit_play_models.compute_infield_oaa`, `fit_play_models.compute_outfield_catch_probability` | `euclidean_hc` |
| `sprint_speed_map` | Return each (player, season)'s sprint speed in ft/s; a NULL speed takes the default. | `fit_play_models.compute_infield_oaa`, `score_fielder_plays.compute_dp_metrics` | — |

## `profiles/score_catcher_pitches.py`

[Source](../../../profiles/score_catcher_pitches.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `compute_catcher_framing` | Fit a called-strike model on the taken pitches and compute each catcher's framing runs. | `build_profiles.build_all`; 2 test files | `field_geometry.fit_logistic_model`, `field_geometry.predict_proba`, `sql.sql_date_cutoff`, `sql.sql_seasons`, `write_temp_tables.write_temp_table` |
| `compute_catcher_blocking` | Fit a wild-pitch and passed-ball model and compute each catcher's blocks above average. | `build_profiles.build_all`; 2 test files | `field_geometry.fit_logistic_model`, `field_geometry.predict_proba`, `sql.sql_date_cutoff`, `sql.sql_seasons`, `write_temp_tables.write_temp_table` |
| `compute_catcher_throwing` | Compute each catcher's stolen-base prevention, by the base attempted. | `build_profiles.build_all`; 1 test file | `statcast_codes.sql_any_steal_attempt`, `statcast_codes.sql_steal_attempt`, `statcast_codes.sql_steal_success`, `sql.sql_date_cutoff`, `sql.sql_seasons` |

## `profiles/score_fielder_plays.py`

[Source](../../../profiles/score_fielder_plays.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `compute_dp_metrics` | Fit the double-play model and score each chance (Tango's method). | `build_profiles.build_all`; 2 test files | `statcast_codes.batter_retired`, `statcast_codes.play_outs`, `field_geometry.estimate_gb_travel_time`, `field_geometry.euclidean_hc`, `field_geometry.fit_logistic_model`, `field_geometry.hc_to_feet`, `field_geometry.predict_proba`, `field_geometry.sprint_speed_map`, +5 more |
| `compute_bunt_defense` | Build the bunt fielding rates of the first and third basemen into `_tmp_bunt_defense`. | `build_profiles.build_all`; 1 test file | `sql.sql_date_cutoff`, `sql.sql_seasons` |
| `compute_first_base_scooping` | Build the first baseman's success rate on long throws into `_tmp_1b_scoop`. | `build_profiles.build_all`; 1 test file | `sql.sql_date_cutoff`, `sql.sql_seasons` |
| `compute_error_decomposition` | Build each fielder's fielding-error and throwing-error rates into `_tmp_errors`. | `build_profiles.build_all`; 1 test file | `sql.sql_date_cutoff`, `sql.sql_seasons` |

## `profiles/aggregate_catcher_seasons.py`

[Source](../../../profiles/aggregate_catcher_seasons.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `aggregate_catcher_season_metrics` | Join the framing, blocking and throwing temp tables and two Savant boards into `derived.catcher_season_metrics`. | `build_profiles.build_all`; 2 test files | `clear_seasons.delete_season_rows`, `keep_one_cutoff.refuse_a_mixed_cutoff`, `keep_one_cutoff.stamp_one_cutoff`, `read_sources.savant_season_sql`, `write_temp_tables.ensure_placeholder_tables` |

## `profiles/aggregate_fielder_seasons.py`

[Source](../../../profiles/aggregate_fielder_seasons.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_ensure_fielder_temp_tables_exist` | Create an empty placeholder for each per-play temp table that does not exist yet. | `aggregate_fielder_season_metrics`; 1 test file | `write_temp_tables.ensure_placeholder_tables` |
| `aggregate_fielder_season_metrics` | Join the per-play temp tables and four Savant boards into the rows of `derived.fielder_season_metrics`. | `build_profiles.build_all`; 6 test files | `_ensure_fielder_temp_tables_exist`, `check_leakage.assert_fielder_profiles_have_no_leakage`, `clear_seasons.delete_season_rows`, `keep_one_cutoff.refuse_a_mixed_cutoff`, `keep_one_cutoff.stamp_one_cutoff`, `read_sources.savant_season_sql` |

## `profiles/fill_late_columns.py`

[Source](../../../profiles/fill_late_columns.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `compute_catcher_uncaught_k3` | Add the uncaught-third-strike slice to the catcher receiving profile. | `build_profiles.build_all`; 2 test files | `check_leakage.assert_catcher_profiles_have_no_leakage`, `shrink_to_league.shrink_counts_to_league_sql`, `sql.sql_date_cutoff`, `sql.sql_seasons` |
| `fill_outfield_arm_block` | Fill the outfield arm columns from `sim.advancement_opportunity_pool`, per (fielder, position, season). | `build_profiles.build_all`; 3 test files | `introspect.duck_table_exists`, `check_leakage.check_leakage`, `sql.sql_date_cutoff`, `sql.sql_seasons` |

## `profiles/write_temp_tables.py`

[Source](../../../profiles/write_temp_tables.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `write_temp_table` | Replace the temp table `table` with the rows of the data frame `frame`. | `fit_play_models.compute_infield_oaa`, `fit_play_models.compute_outfield_catch_probability`, `score_catcher_pitches.compute_catcher_blocking`, `score_catcher_pitches.compute_catcher_framing`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |
| `ensure_placeholder_tables` | Run each placeholder `CREATE TABLE IF NOT EXISTS`; log a failure and go on. | `aggregate_catcher_seasons.aggregate_catcher_season_metrics`, `aggregate_fielder_seasons._ensure_fielder_temp_tables_exist`; 1 test file | — |

## `profiles/check_leakage.py`

[Source](../../../profiles/check_leakage.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `assert_fielder_profiles_have_no_leakage` | Run the cutoff leakage check on `raw.pitches`. | `aggregate_fielder_seasons.aggregate_fielder_season_metrics`; 1 test file | `check_pitch_sources_leakage` |
| `check_leakage` | Raise RuntimeError when `sql`'s newest date passes the cutoff. | `assert_batter_profiles_have_no_leakage`, `check_pitch_sources_leakage`, `fill_late_columns.fill_outfield_arm_block` | — |
| `check_pitch_sources_leakage` | Check `raw.pitches`, and `raw.play_events` with `play_events`, for leakage. | `assert_baserunner_profiles_have_no_leakage`, `assert_baserunner_steal_profiles_have_no_leakage`, `assert_batter_profiles_have_no_leakage`, `assert_catcher_profiles_have_no_leakage`, `assert_fielder_profiles_have_no_leakage`, `assert_manager_profiles_have_no_leakage`, `assert_pitcher_profiles_have_no_leakage`, `assert_pitcher_steal_profiles_have_no_leakage` | `check_leakage`, `introspect.duck_relation_readable`, `sql.sql_seasons` |
| `assert_batter_profiles_have_no_leakage` | Raise RuntimeError when a source of the batter profiles postdates the cutoff. | `build_batter_profiles.compute_batter_profiles`; 1 test file | `check_leakage`, `check_pitch_sources_leakage`, `sql.sql_seasons` |
| `assert_manager_profiles_have_no_leakage` | Run the cutoff leakage check on `raw.pitches`. | `build_manager_profiles.compute_manager_profiles`; 1 test file | `check_pitch_sources_leakage` |
| `assert_pitcher_profiles_have_no_leakage` | Raise RuntimeError when a source of the pitcher profiles postdates the cutoff. | `build_pitcher_profiles.compute_pitcher_profiles`; 1 test file | `check_pitch_sources_leakage` |
| `assert_baserunner_profiles_have_no_leakage` | Run the cutoff leakage check on `raw.pitches`. | `build_running_game_profiles.compute_baserunner_profiles`; 1 test file | `check_pitch_sources_leakage` |
| `assert_baserunner_steal_profiles_have_no_leakage` | Run the cutoff leakage check on `raw.pitches`. | `build_running_game_profiles.build_baserunner_steal_metrics` | `check_pitch_sources_leakage` |
| `assert_pitcher_steal_profiles_have_no_leakage` | Run the cutoff leakage check on `raw.pitches` and `raw.play_events`. | `build_running_game_profiles.build_pitcher_steal_metrics`; 1 test file | `check_pitch_sources_leakage` |
| `assert_catcher_profiles_have_no_leakage` | Run the cutoff leakage check on `raw.pitches`. | `fill_late_columns.compute_catcher_uncaught_k3`; 1 test file | `check_pitch_sources_leakage` |

## `profiles/compute_league_averages.py`

[Source](../../../profiles/compute_league_averages.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_mean` | Return the JSON key `col` and the SQL of its plain mean over the full-sample rows. | `league_average_rows` | — |
| `_game_weighted_mean` | Return the JSON key `col` and the SQL of its mean weighted by each row's games. | `league_average_rows` | — |
| `league_average_rows` | Return the rows to write: (entity type, source table, extra filter, keys and their SQL). | `compute_league_averages` | `_game_weighted_mean`, `_mean`, `introspect.duck_columns` |
| `league_average_sql` | Return the `INSERT OR REPLACE` of one entity type's league-average row per season. | `compute_league_averages` | — |
| `compute_league_averages` | Write the league-average rows of `seasons` into `derived.league_averages`. | `build_profiles.main`; 5 test files | `league_average_rows`, `league_average_sql`, `sql.sql_seasons` |

## `pools/choose_seasons.py`

[Source](../../../pools/choose_seasons.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `last_n_seasons` | The `n` newest seasons in `sim.pitch_pool`, oldest first. | `build_bundle._build`, `build_ibb_rates.build_ibb_rates`, `rebuild_pitch_pool._check_only`, `rebuild_pitch_pool._rebuild`, `rebuild_steal_pool._check_only`, `rebuild_steal_pool._rebuild`, `balanced_game_set.main`, `fence_check.lane_expectations`, +2 more; 2 test files | — |
| `canonical_ref_season` | The recency reference season of a pool build. | `seasons_to_build`; 1 test file | — |
| `seasons_to_build` | Return `(seasons, ref_season)` for a build of `sim.<pool_name>`, or None. | `build_advancement_pool.build_advancement_opportunity_pool`, `build_batted_ball_pool.build_outcome_pool`, `build_pitch_pool.build_pitch_pool`, `build_steal_opportunity_pool.build_steal_opportunity_pool`, `build_stolen_base_pool.build_stolen_base_pool`; 1 test file | `canonical_ref_season`, `seasons_needing_rebuild`, `weight_by_recency.reweight_to_reference` |
| `seasons_needing_rebuild` | The seasons whose source or builder changed since their last build. | `seasons_to_build`; 2 test files | `record_builds.source_state` |

## `pools/weight_by_recency.py`

[Source](../../../pools/weight_by_recency.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `recency_weight` | The sampling recency weight of a row from `season` against `ref_season`. | 3 test files | — |
| `recency_weight_sql` | The SQL `CASE` form of :func:`recency_weight` for the season column `season_expr`. | `reweight_to_reference`, `build_advancement_pool.build_advancement_opportunity_pool`, `build_batted_ball_pool.build_outcome_pool`, `build_pitch_pool.build_pitch_pool`, `build_steal_opportunity_pool.build_steal_opportunity_pool`, `build_stolen_base_pool.build_stolen_base_pool`; 1 test file | — |
| `reweight_to_reference` | Give every row of `sim.<pool_name>` outside `rebuilt` the weight of `ref_season`. | `choose_seasons.seasons_to_build`; 1 test file | `recency_weight_sql`, `sql.sql_seasons` |

## `pools/label_game_state.py`

[Source](../../../pools/label_game_state.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `sql_runners_state` | The base-state bitmask (bit 0 = 1B, bit 1 = 2B, bit 2 = 3B); `q` prefixes the columns. | `build_ibb_rates.build_ibb_rates`, `build_pitch_pool.build_pitch_pool`, `build_stolen_base_pool.build_stolen_base_pool` | — |
| `sql_score_diff` | The batting side's lead, clamped to -5..5; `q` prefixes the columns. | `build_pitch_pool.build_pitch_pool`, `build_steal_opportunity_pool.build_steal_opportunity_pool`, `build_stolen_base_pool.build_stolen_base_pool` | — |

## `pools/build_pitch_pool.py`

[Source](../../../pools/build_pitch_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_pitch_pool` | Rebuild `sim.pitch_pool` from `raw.pitches`, without the quality-flagged rows. | `build_profiles.build_all`, `rebuild_pitch_pool._rebuild`; 7 test files | `choose_seasons.seasons_to_build`, `label_game_state.sql_runners_state`, `label_game_state.sql_score_diff`, `record_builds.record_pool_build`, `replace_pool_rows.replace_pool_rows`, `weight_by_recency.recency_weight_sql`, `sql.sql_seasons` |

## `pools/build_batted_ball_pool.py`

[Source](../../../pools/build_batted_ball_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_outcome_pool` | Rebuild `sim.outcome_pool` from the in-play rows of `sim.pitch_pool`. | `build_profiles.build_all`; 3 test files | `statcast_codes.sql_batter_dest`, `statcast_codes.sql_play_outs`, `statcast_codes.sql_runner_dest`, `choose_seasons.seasons_to_build`, `record_builds.record_pool_build`, `replace_pool_rows.replace_pool_rows`, `weight_by_recency.recency_weight_sql`, `sql.sql_credit_mask`, +1 more |

## `pools/build_stolen_base_pool.py`

[Source](../../../pools/build_stolen_base_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_stolen_base_pool` | Rebuild `sim.stolen_base_pool`: one row per steal attempt in `raw.pitches`. | `build_profiles.build_all` | `statcast_codes.sql_steal_attempt`, `statcast_codes.sql_steal_success`, `choose_seasons.seasons_to_build`, `label_game_state.sql_runners_state`, `label_game_state.sql_score_diff`, `record_builds.record_pool_build`, `replace_pool_rows.replace_pool_rows`, `weight_by_recency.recency_weight_sql`, +1 more |

## `pools/build_steal_opportunity_pool.py`

[Source](../../../pools/build_steal_opportunity_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_require_steal_pool_0031` | Raise `RuntimeError` when sim.steal_opportunity_pool lacks the migration-0031 columns. | `build_steal_opportunity_pool` | `introspect.duck_columns` |
| `build_steal_opportunity_pool` | Rebuild `sim.steal_opportunity_pool`: one row per pitch where a steal was POSSIBLE. | `build_profiles.build_all`, `rebuild_steal_pool._rebuild`; 3 test files | `_pickoff_outcomes_cte`, `_require_steal_pool_0031`, `statcast_codes.sql_steal_attempt`, `statcast_codes.sql_steal_success`, `choose_seasons.seasons_to_build`, `label_game_state.sql_score_diff`, `record_builds.record_pool_build`, `replace_pool_rows.replace_pool_rows`, +2 more |
| `_pickoff_outcomes_cte` | Return the SQL of each pickoff throw, mapped to the pair of its held runner. | `build_steal_opportunity_pool` | `introspect.duck_relation_readable` |

## `pools/build_advancement_pool.py`

[Source](../../../pools/build_advancement_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_advancement_opportunity_pool` | Rebuild `sim.advancement_opportunity_pool`: one row per advancement decision. | `build_profiles.build_all`; 1 test file | `choose_seasons.seasons_to_build`, `record_builds.record_pool_build`, `replace_pool_rows.replace_pool_rows`, `weight_by_recency.recency_weight_sql`, `sql.sql_seasons` |

## `pools/build_ibb_rates.py`

[Source](../../../pools/build_ibb_rates.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_ibb_rates` | Rebuild `sim.ibb_rates` over the pool window: the intentional-walk rate of each cell. | `build_profiles.build_all`; 2 test files | `choose_seasons.last_n_seasons`, `label_game_state.sql_runners_state`, `replace_pool_rows.replace_pool_rows`, `sql.sql_seasons` |

## `pools/replace_pool_rows.py`

[Source](../../../pools/replace_pool_rows.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `replace_pool_rows` | Delete the rows of `seasons` from `sim.<pool>` and run `insert_sql`, as one unit. | `build_advancement_pool.build_advancement_opportunity_pool`, `build_batted_ball_pool.build_outcome_pool`, `build_ibb_rates.build_ibb_rates`, `build_pitch_pool.build_pitch_pool`, `build_steal_opportunity_pool.build_steal_opportunity_pool`, `build_stolen_base_pool.build_stolen_base_pool`; 1 test file | `sql.sql_seasons` |

## `pools/record_builds.py`

[Source](../../../pools/record_builds.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `source_state` | `(MAX(game_date), COUNT(*))` of usable source rows for `season`. | `record_pool_build`, `choose_seasons.seasons_needing_rebuild`, `preflight.watermark_problems` | — |
| `record_pool_build` | Insert or replace the build record of each (pool, season) in `sim.pool_build_metadata`. | `build_advancement_pool.build_advancement_opportunity_pool`, `build_batted_ball_pool.build_outcome_pool`, `build_pitch_pool.build_pitch_pool`, `build_steal_opportunity_pool.build_steal_opportunity_pool`, `build_stolen_base_pool.build_stolen_base_pool`; 2 test files | `source_state` |
| `read_pool_builds` | Return `season -> (columns...)` of one pool's build records, in season order. | `pool_builder_versions`, `checks._check_metadata`, `checks.check_metadata`, `preflight.watermark_problems` | `sql.sql_seasons` |
| `pool_builder_versions` | `season -> builder_version` of one pool's `seasons` (:func:`read_pool_builds`). | `checks._matches_snapshot`, `preflight._preflight`, `preflight._rollback_point_problems`, `rebuild_pitch_pool._rebuild`, `rebuild_steal_pool._rebuild`, `checks.matches_snapshot`, `preflight.pitch_pool_problems`; 1 test file | `read_pool_builds` |
