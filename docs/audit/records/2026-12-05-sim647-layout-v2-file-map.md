# The code layout, version 2: the file map (SIM-647)

The record behind section 10 of `docs/audit/2026-11-23-sim647-code-layout-plan.md`. The owner approved
this layout on 2026-12-05. Each row gives a target file, what it does, and where its code is on master
4464d9f. `(part)` marks a source file that splits across targets. A row with no source keeps its file
as it is. A script checked the map against the repository: every tracked program file has a place, and
every source exists (255 files, 226 rows). The files of `scripts/probes/` have no row: the owner ruled on
2026-12-05 that the folder goes.

## `ingest/` — Step 1 · Get the facts

Real data into Postgres raw.*. Six steps per source: find, fetch, parse, check, write, record.

| Target | What it does | From |
|---|---|---|
| `ingest/convert_values.py` | check: the one copy of the value converters | `ingest/games/coercion.py` |
| `ingest/mlb/client.py` | the one MLB Stats API client | `ingest/mlb/client.py` |
| `ingest/mlb/schedule.py` | the league schedule; which entry was played | `ingest/mlb/schedule.py` |
| `ingest/mlb/game_feed.py` | one game's feed | `ingest/mlb/game_feed.py` |
| `ingest/games/load_games.py` | run, 07:00: the recipe for one finished game | `ingest/games/load_games.py` (part) |
| `ingest/games/find_missing_games.py` | 1 find: the Final games not loaded yet | `ingest/games/load_games.py` (part), `ingest/games/date_windows.py`, `ingest/games/write_rows.py` (part) |
| `ingest/games/fetch_game.py` | 2 fetch: the feed, with retries | `ingest/games/load_games.py` (part) |
| `ingest/games/parse_pitches.py` | 3 parse: one row per pitch | `ingest/games/load_games.py` (part) |
| `ingest/games/parse_play_events.py` | 3 parse: pickoffs, steals, substitutions | `ingest/games/play_events.py` |
| `ingest/games/parse_game_details.py` | 3 parse: status, venue, weather | `ingest/games/game_values.py`, `ingest/games/venues.py` |
| `ingest/games/parse_box_score.py` | 3 parse: the official box, the pen listing | `ingest/load_boxscores.py` (part) |
| `ingest/games/parse_live_state.py` | 3 parse: a live game's state, from live/ | `pipeline/live/ingestion/game_state_builder.py` |
| `ingest/games/check_pitch_rows.py` | 4 check: refuse a bad row | `ingest/games/pitch_rows.py` |
| `ingest/games/write_parent_rows.py` | 5 write: venue, players, the game row | `ingest/games/reference_rows.py`, `ingest/games/load_games.py` (part), `pipeline/live/live_ingestion_pipeline.py` (part) |
| `ingest/games/write_box_score.py` | 5 write | `ingest/load_boxscores.py` (part) |
| `ingest/games/write_game_rows.py` | 5 write: pitches, events, the error ledger | `ingest/games/write_rows.py` (part) |
| `ingest/games/write_live_state.py` | 5 write: the live state row, from live/ | `pipeline/live/live_ingestion_pipeline.py` (part) |
| `ingest/games/record_outcome.py` | 6 record: loaded, failed, given up | `ingest/games/write_rows.py` (part), `ingest/games/load_games.py` (part) |
| `ingest/games/connection.py` | the Postgres connections of one run | `ingest/games/base.py` |
| `ingest/games/backfill_box_scores.py` | run, by hand | `ingest/load_boxscores.py` (part) |
| `ingest/games/repair_games.py` | repair: reload named games | `ingest/games/reload_games.py` |
| `ingest/games/reload_seasons.py` | repair: the resumable full sweep | `ingest/games/resumable_sweep.py` |
| `ingest/lineups/load_posted_lineups.py` | parse and write the posted lineups, from live/ | `pipeline/live/lineup_writer.py` |
| `ingest/bullpens/load_bullpen_availability.py` | run: steps 1, 5 and 6 | `ingest/load_bullpen_availability.py` (part) |
| `ingest/bullpens/fetch_rosters.py` | 2 fetch | `ingest/load_bullpen_availability.py` (part) |
| `ingest/bullpens/compute_workload.py` | 3 parse: pitches and days of rest | `ingest/load_bullpen_availability.py` (part) |
| `ingest/bullpens/decide_availability.py` | 4 check: who can pitch today | `ingest/load_bullpen_availability.py` (part) |
| `ingest/savant/board_registry.py` | 1 find: every board and its columns | `ingest/savant/boards.py` |
| `ingest/savant/fetch_savant.py` | 2 fetch: one copy for the three loaders | `ingest/savant/page_json.py`, `ingest/savant/load_leaderboards.py` (part), `ingest/savant/load_pitch_tracking.py` (part), `ingest/savant/load_sprint_speed.py` (part) |
| `ingest/savant/check_savant_rows.py` | 4 check: one copy | `ingest/savant/load_leaderboards.py` (part), `ingest/savant/load_pitch_tracking.py` (part), `ingest/savant/load_sprint_speed.py` (part) |
| `ingest/savant/write_savant_rows.py` | 5 write: one copy | `ingest/savant/load_leaderboards.py` (part), `ingest/savant/load_pitch_tracking.py` (part), `ingest/savant/load_sprint_speed.py` (part) |
| `ingest/savant/load_leaderboards.py` | run | `ingest/savant/load_leaderboards.py` (part) |
| `ingest/savant/load_pitch_tracking.py` | run | `ingest/savant/load_pitch_tracking.py` (part) |
| `ingest/savant/load_sprint_speed.py` | run | `ingest/savant/load_sprint_speed.py` (part) |
| `ingest/parks/load_fence_distances.py` | run: stays whole | `ingest/venues/load_venue_dimensions.py` |
| `ingest/parks/fill_missing_venues.py` | run: stays whole | `ingest/venues/backfill_venues.py` |

## `betting/` — Steps 2 and 12 · Get the odds; price against them

The model folder. One file per step; only the live odds cycle joins it.

| Target | What it does | From |
|---|---|---|
| `betting/markets.py` | our market names and book labels | `betting/markets.py` |
| `betting/bettingpros/match_games.py` | fetch 1: the client; match our game to theirs | `betting/bettingpros/match_games.py` |
| `betting/bettingpros/fetch_odds.py` | fetch 2: one row per book | `betting/bettingpros/fetch_odds.py` |
| `betting/validate_odds.py` | check: the load guard | `betting/validate_odds.py` |
| `betting/load_odds_to_db.py` | write: the one load path; stamp the closing line | `betting/load_odds_to_db.py` |
| `betting/load_current_odds.py` | one game's lines now, every book, from live/ | `pipeline/live/ingestion/game_odds.py`, `pipeline/live/ingestion/prop_odds.py`, `pipeline/live/ingestion/odds_cycle.py`, `pipeline/live/ingestion/base.py` (part) |
| `betting/historical_loader.py` | run, 10:30: finished games missing a line | `betting/historical_loader.py` |
| `betting/pricing.py` | step 12: no-vig probability, edge, expected value, signal | `betting/pricing.py` |

## `profiles/` — Step 3 · Build the profiles

Each player's season into DuckDB derived.*. Plain functions that take the connection.

| Target | What it does | From |
|---|---|---|
| `profiles/build_profiles.py` | run, 08:00: the recipe, every step in order | `profiles/build_profiles.py` (part) |
| `profiles/connection.py` | open DuckDB, attach Postgres, apply the schema | `profiles/build_profiles.py` (part) |
| `profiles/keep_one_cutoff.py` | 1, 8: refuse a mixed cutoff; stamp it | `profiles/base.py` (part) |
| `profiles/clear_seasons.py` | 2: the season delete, the indexes | `profiles/base.py` (part), `profiles/build_profiles.py` (part) |
| `profiles/read_sources.py` | 3: the shared readers (the outs, the Savant seasons) | `profiles/base.py` (part), `profiles/baserunner.py` (part) |
| `profiles/sql.py` | shared SQL pieces | `profiles/sql.py` |
| `profiles/constants.py` | sample floors and priors | `profiles/constants.py` |
| `profiles/shrink_to_league.py` | the one thin-sample rule, for every profile type | new code |
| `profiles/build_park_factors.py` | 3: one statement per table | `profiles/park_factors.py` |
| `profiles/build_pitcher_profiles.py` | 3 | `profiles/pitcher.py` |
| `profiles/build_batter_profiles.py` | 3 | `profiles/batter.py` |
| `profiles/build_running_game_profiles.py` | 3: runners, steal runners, pitchers against the run | `profiles/baserunner.py` (part) |
| `profiles/build_manager_profiles.py` | 3 | `profiles/manager.py` |
| `profiles/build_at_bat_situations.py` | 3: moves here from pools/ | `pools/build_at_bat_situations.py` |
| `profiles/fit_arsenals.py` | 4 fit: each pitcher's pitch mixture | `profiles/arsenal_fit.py` |
| `profiles/build_run_expectancy.py` | 4 fit: runs expected from each base-out state | `profiles/leverage.py` |
| `profiles/fit_play_models.py` | 4 fit: the catch and out models | `profiles/fielder_plays.py` (part) |
| `profiles/field_geometry.py` | 4: distances, hang time, throw time | `profiles/defense.py` |
| `profiles/score_catcher_pitches.py` | 5 score each play: framing, blocking, throwing | `profiles/catcher.py` (part) |
| `profiles/score_fielder_plays.py` | 5 score each play: range, double plays, bunts, errors | `profiles/fielder_plays.py` (part) |
| `profiles/aggregate_catcher_seasons.py` | 6 add up each season | `profiles/catcher.py` (part) |
| `profiles/aggregate_fielder_seasons.py` | 6 add up each season | `profiles/fielder.py` (part) |
| `profiles/fill_late_columns.py` | 7: uncaught third strike, outfield arm | `profiles/catcher.py` (part), `profiles/fielder.py` (part) |
| `profiles/check_leakage.py` | 9 check: no table reads past its cutoff | `profiles/base.py` (part), `profiles/catcher.py` (part), `profiles/fielder.py` (part), `profiles/baserunner.py` (part) |
| `profiles/compute_league_averages.py` | 10: the targets a thin profile shrinks to | `profiles/league_averages.py` |

## `pools/` — Step 4 · Build the pools

The real plays every draw picks from, in DuckDB sim.*. Plain functions.

| Target | What it does | From |
|---|---|---|
| `pools/choose_seasons.py` | 1: the pool window and the rebuild gate | `pools/pool_metadata.py` (part), `bundle/common.py` (part) |
| `pools/weight_by_recency.py` | 2: the weights; re-weight the kept rows | `pools/pool_metadata.py` (part) |
| `pools/label_game_state.py` | 5: runners on base, score difference | `pools/pool_metadata.py` (part) |
| `pools/build_pitch_pool.py` | 3 to 5: one statement per pool | `pools/build_pitch_pool.py` |
| `pools/build_batted_ball_pool.py` |  | `pools/build_batted_ball_pool.py` |
| `pools/build_stolen_base_pool.py` |  | `pools/build_steal_pool.py` (part) |
| `pools/build_steal_opportunity_pool.py` |  | `pools/build_steal_pool.py` (part) |
| `pools/build_advancement_pool.py` |  | `pools/build_advancement_pool.py` |
| `pools/build_ibb_rates.py` | the intentional-walk rates | `pools/build_ibb_rates.py` |
| `pools/record_builds.py` | 6: the records the gate reads | `pools/pool_metadata.py` (part) |
| `pools/check_pool_labels.py` | check: stays whole | `pools/check_pool_labels.py` |

## `similarity/` — Steps 5 and 7 · Score how alike players are; fit the constants

Both score builds live here now. The eleven engines stay classes: each holds its loaded profiles.

| Target | What it does | From |
|---|---|---|
| `similarity/engines/pitcher.py` | one engine per file, eleven files | `similarity/engines/pitcher_similarity.py` (part) |
| `similarity/engines/batter.py` |  | `similarity/engines/batter_similarity.py` (part) |
| `similarity/engines/fielder.py` |  | `similarity/engines/fielder_similarity.py` (part) |
| `similarity/engines/catcher.py` |  | `similarity/engines/catcher_similarity.py` (part) |
| `similarity/engines/manager.py` |  | `similarity/engines/manager_similarity.py` (part) |
| `similarity/engines/baserunner.py` |  | `similarity/engines/baserunner_similarity.py` (part) |
| `similarity/engines/baserunner_steal.py` |  | `similarity/engines/baserunner_steal_similarity.py` (part) |
| `similarity/engines/pitcher_steal.py` |  | `similarity/engines/pitcher_steal_similarity.py` (part) |
| `similarity/engines/situation.py` |  | `similarity/engines/situation_similarity.py` |
| `similarity/engines/pitch_pitch.py` |  | `similarity/engines/pitch_pitch_similarity.py` |
| `similarity/engines/batted_ball.py` |  | `similarity/engines/batted_ball_similarity.py` |
| `similarity/engines/kernel.py` | the weighted kernel: one copy, as functions | `similarity/engines/rbf_kernel.py`, `similarity/engines/baserunner_similarity.py` (part), `similarity/engines/pitcher_similarity.py` (part) |
| `similarity/engines/arsenal_distance.py` | the distance between two pitch mixtures, as functions | `similarity/engines/pitcher_similarity.py` (part) |
| `similarity/engines/arsenal_cache.py` | the fitted mixtures, kept in memory | `similarity/engines/arsenal_cache.py` |
| `similarity/build_pitcher_scores.py` | step 5: the pitcher-by-pitcher matrix, from bundle/ | `bundle/export_pitcher_scores.py` (part) |
| `similarity/build_actor_scores.py` | step 5: the eight actor matrices | `similarity/build_score_tables.py` (part) |
| `similarity/check_concentration.py` | check: no matrix favours a player's own team | `similarity/build_score_tables.py` (part) |
| `similarity/check_scores.py` | check: the score diagnostics | `similarity/similarity_diagnostics.py` |
| `similarity/fit_constants/run_fit.py` | step 7, run by hand: make calibrate | `similarity/similarity_calibration.py`, `scripts/fit_calibration.py` |
| `similarity/fit_constants/fit_shared.py` | the fits every engine shares | `similarity/calibration/base.py`, `similarity/calibration/fitting.py` |
| `similarity/fit_constants/pitcher.py` | one file per engine, eight files, as functions | `similarity/calibration/pitcher.py` |
| `similarity/fit_constants/batter.py` |  | `similarity/calibration/batter.py` |
| `similarity/fit_constants/fielder.py` |  | `similarity/calibration/fielder.py` |
| `similarity/fit_constants/catcher.py` |  | `similarity/calibration/catcher.py` |
| `similarity/fit_constants/manager.py` |  | `similarity/calibration/manager.py` |
| `similarity/fit_constants/baserunner.py` |  | `similarity/calibration/baserunner.py` |
| `similarity/fit_constants/baserunner_steal.py` |  | `similarity/calibration/baserunner_steal.py` |
| `similarity/fit_constants/pitcher_steal.py` |  | `similarity/calibration/pitcher_steal.py` |
| `similarity/fit_constants/write_report.py` | the calibration file's reader and writer | `similarity/calibration/report.py` |

## `bundle/` — Steps 6 and 8 · Package the bundle; load it

Two halves: the nightly build and the reader every worker runs. It no longer scores anything.

| Target | What it does | From |
|---|---|---|
| `bundle/build_bundle.py` | run, 08:15: stage, export, publish, prune | `bundle/build_bundle.py` |
| `bundle/find_version.py` | the version link and the in-use marks | `bundle/versions.py` (part) |
| `bundle/stage_version.py` | build 1: a copy to build into | `bundle/versions.py` (part) |
| `bundle/select_columns.py` | build 2: the shared column readers | `bundle/common.py` (part) |
| `bundle/write_files.py` | build 2: the array and JSON writers | `bundle/common.py` (part) |
| `bundle/export_pitch_pool.py` | build 2: one file per artifact, nine files | `bundle/export_pitch_pool.py` (part) |
| `bundle/export_batted_ball_pool.py` |  | `bundle/export_batted_ball_pool.py` (part) |
| `bundle/export_steal_pool.py` |  | `bundle/export_steal_pool.py` (part) |
| `bundle/export_advancement_pool.py` |  | `bundle/export_advancement_pool.py` (part) |
| `bundle/export_pitching_change_pool.py` |  | `bundle/export_pitching_change_pool.py` (part) |
| `bundle/export_actor_embeddings.py` |  | `bundle/export_actor_embeddings.py` (part) |
| `bundle/export_park_geometry.py` |  | `bundle/park_geometry.py` (part) |
| `bundle/export_catcher_receiving.py` |  | `bundle/catcher_receiving.py` (part) |
| `bundle/export_reference_tables.py` |  | `bundle/reference_tables.py` (part) |
| `bundle/publish_version.py` | build 3: move the link in one step | `bundle/versions.py` (part) |
| `bundle/prune_versions.py` | build 4: keep three, and any in use | `bundle/versions.py` (part) |
| `bundle/load_bundle.py` | step 8, run in every worker | `bundle/load_bundle.py` (part) |
| `bundle/take_shared_views.py` | load 1: attach the parent's shared arrays | `bundle/common.py` (part), `bundle/load_bundle.py` (part) |
| `bundle/read_pools.py` | load 2: the five pools | `bundle/export_pitch_pool.py` (part), `bundle/export_batted_ball_pool.py` (part), `bundle/export_steal_pool.py` (part), `bundle/export_advancement_pool.py` (part), `bundle/export_pitching_change_pool.py` (part) |
| `bundle/read_scores.py` | load 2: the score matrices and embeddings | `bundle/export_pitcher_scores.py` (part), `bundle/export_actor_embeddings.py` (part) |
| `bundle/read_documents.py` | load 2: reference tables, park grid, receiving | `bundle/park_geometry.py` (part), `bundle/catcher_receiving.py` (part), `bundle/reference_tables.py` (part) |
| `bundle/worker_pools.py` | load 3: the worker's pool objects | `bundle/worker_pools.py` |
| `bundle/synthetic_bundle.py` | the in-memory bundle the tests use | `bundle/synthetic_bundle.py` |

## `simulation/` — Steps 9 to 11 · Simulate: set up, play, summarize

One folder for the whole simulation: set up the matchup, play the games, summarize the runs. The game loop and the sampler stay classes, each whole in one file (your decision of 5 December).

| Target | What it does | From |
|---|---|---|
| `simulation/simulate_matchup.py` | run: the one way in. A game id to a finished batch: set up, play, summarize | `api/routes/games.py` (part) |
| `simulation/what_if.py` | run: two runs with one seed | `simulation/whatif.py` |
| `simulation/game_state.py` | shared: the game in progress, as one record | `simulation/game_state.py` |
| `simulation/flags.py` | shared: every SIM_* switch | `simulation/flags.py` |
| `simulation/vocabulary.py` | shared: the outcome names | `simulation/constants.py` |
| `simulation/setup/resolve_lineup.py` | 1 set up: lineups, starters, defense, hands | `simulation/lineup_resolver.py` |
| `simulation/setup/resolve_pen.py` | 1 set up: each side's bullpen | `pipeline/bullpen_usage.py` |
| `simulation/setup/build_game_inputs.py` | 1 set up: park, managers, the cutoff date | `simulation/sim_kwargs.py` |
| `simulation/setup/start_from_play.py` | 1 set up: start a game from a real plate appearance | `simulation/start_state.py` |
| `simulation/make_workers.py` | 2 play: what each worker builds once | `simulation/production_factory.py` |
| `simulation/run_batch.py` | 2 play: 100 games on the worker processes; the result cache | `simulation/batch_runner.py` |
| `simulation/game/play_game.py` | 2 play: one game, pitch by pitch. The game loop is one class, whole in this file | `simulation/sim_loop.py`, `simulation/loop/base.py`, `simulation/loop/manager.py`, `simulation/loop/running_game.py`, `simulation/loop/in_play.py`, `simulation/loop/terminals.py`, `simulation/loop/credit.py` |
| `simulation/game/values.py` |  | `simulation/loop/values.py` |
| `simulation/game/box_score.py` |  | `simulation/loop/boxscore.py` |
| `simulation/game/run_value.py` |  | `simulation/run_resolution.py` |
| `simulation/draws/sampler.py` | 2 play: every draw, in loop order. The sampler is one class, whole in this file | `simulation/full_pool_sampler.py`, `simulation/sampler/base.py`, `simulation/sampler/pitch.py`, `simulation/sampler/pitch_result.py`, `simulation/sampler/steal.py`, `simulation/sampler/fence.py`, `simulation/sampler/fielding.py`, `simulation/sampler/advancement.py`, `simulation/sampler/manager.py` |
| `simulation/draws/kernels.py` |  | `simulation/sampler/kernels.py` |
| `simulation/draws/filter_cells.py` | the hard filters | `simulation/filter_cells.py` |
| `simulation/outputs/summarize_runs.py` | 3 summarize: scores, win shares, inning grids | `simulation/results.py` |
| `simulation/outputs/prop_distributions.py` | 3 summarize: every player's distribution for every prop | `simulation/prop_distributions.py` |
| `simulation/outputs/win_probability.py` | 3 summarize: the calibrated win probability | `simulation/win_probability.py` |
| `simulation/outputs/game_market_prices.py` | 3 summarize: the fifteen game markets | `simulation/game_market_distributions.py` |
| `simulation/outputs/linescore.py` |  | `simulation/linescore.py` |
| `simulation/outputs/pitcher_decisions.py` | win, loss, save | `simulation/pitcher_decisions.py` |
| `simulation/outputs/record_plays.py` | one recorded game per run | `simulation/play_recorder.py` |
| `simulation/outputs/field_snapshots.py` | the field after each pitch | `simulation/snapshots.py` |
| `simulation/outputs/cache_codec.py` | results to and from the cache | `simulation/cache_codec.py` |

## `live/` — Trigger · Game status

Only the watch loop. It decides when; ingest/ and betting/ do the work.

| Target | What it does | From |
|---|---|---|
| `live/run_live.py` | the service's entry point | `pipeline/live/run_live.py` |
| `live/follow_games.py` | every 30 seconds: act on each game's status | `pipeline/live/live_ingestion_pipeline.py` (part), `pipeline/live/ingestion/base.py` (part) |
| `live/app.py` | the service's own small web app | `pipeline/live/live_ingestion_pipeline.py` (part) |
| `live/settings.py` | the cadences | `pipeline/live/ingestion/constants.py` |
| `live/mlb_socket.py` | the league's change signal | `pipeline/live/ingestion/mlb_websocket.py` |
| `live/broadcast.py` | the Redis channel to the browsers | `pipeline/live/broadcast.py` |

## `api/` — Step 13 · Serve the screens

Routes hold only the request and the response.

| Target | What it does | From |
|---|---|---|
| `api/app/main.py` | the app and its boot (step 8, load) | `api/main.py` |
| `api/app/startup.py` |  | `api/startup.py` |
| `api/app/state.py` | build the engines, apply the calibration | `api/state.py` |
| `api/app/bundle_watch.py` | restart on a new bundle | `api/bundle_watch.py` |
| `api/app/sim_jobs.py` | the run jobs | `api/sim_jobs.py` |
| `api/app/auth.py` |  | `api/auth.py` |
| `api/app/middleware.py` |  | `api/middleware.py` |
| `api/app/errors.py` |  | `api/errors.py` |
| `api/app/env_check.py` |  | `api/env_check.py` |
| `api/app/serialization.py` |  | `api/serialization.py` |
| `api/routes/game.py` | the game page | `api/routes/games.py` (part) |
| `api/routes/slate.py` |  | `api/routes/games_slate.py` |
| `api/routes/game_feed.py` |  | `api/routes/games_feed.py` |
| `api/routes/game_runs.py` |  | `api/routes/games_runs.py` |
| `api/routes/game_models.py` |  | `api/routes/games_models.py` |
| `api/routes/betting.py` | the betting card, four files as today | `api/routes/betting.py`, `api/routes/betting_card.py`, `api/routes/betting_pricing.py`, `api/routes/betting_stored_odds.py` |
| `api/routes/auth.py` |  | `api/routes/auth.py` |
| `api/routes/metrics.py` |  | `api/routes/metrics.py` |
| `api/routes/_common.py` |  | `api/routes/_common.py` |
| `api/routes/data_lab/` | statistics, the SQL console, the assistant: seven files | `api/routes/ai_assistant.py`, `api/routes/analytics.py`, `api/routes/data_health.py`, `api/routes/players.py`, `api/routes/schema_introspect.py`, `api/routes/sql_runner.py`, `api/routes/sql_safety.py` |
| `api/routes/similarity/` | the Similarity Explorer: two files | `api/routes/similarity.py`, `api/routes/similarity_explorer.py` |
| `api/schemas/` | the shape of every response: unchanged | `api/schemas/_base.py`, `api/schemas/game_card.py`, `api/schemas/live.py`, `api/schemas/markets.py`, `api/schemas/props.py`, `api/schemas/snapshots.py`, `api/schemas/summary.py` |

## `validation/` — Step 14 · Measure the model

New folder, out of scripts/, simulation/ and similarity/.

| Target | What it does | From |
|---|---|---|
| `validation/accuracy/` | the accuracy comparison against the closing line | `scripts/accuracy_comparison.py`, `scripts/accuracy/confidence.py`, `scripts/accuracy/grading.py`, `scripts/accuracy/hypothetical_return.py`, `scripts/accuracy/pricing.py`, `scripts/accuracy/records.py`, `scripts/accuracy/replay.py`, `scripts/accuracy/report.py`, `scripts/accuracy/selection.py`, `scripts/pair_accuracy.py`, `scripts/market_skill.py`, `scripts/calibrate_markets.py` |
| `validation/weight_fit/` | the designed experiment that fits the weights | `scripts/designed_experiment.py`, `scripts/designed_experiment_run.sh`, `scripts/offline_draw_fit.py`, `scripts/accuracy_baseline_1000.sh`, `scripts/accuracy_split_arm.sh` |
| `validation/props/` | prop validation; the win-probability curve | `scripts/validate_props.py`, `simulation/prop_validation.py` |
| `validation/backtesting/` | the engines' backtests | `similarity/backtesting/backtester.py`, `similarity/backtesting/recency_walk_forward.py` |
| `validation/replay_chi_squared.py` |  | `simulation/validation/replay_chi_squared.py` |
| `validation/sim_stats.py` | the ten-game smoke of every channel | `scripts/sim_stats.py` |
| `validation/balanced_game_set.py` | the 45 certifying games | `scripts/balanced_game_set.py` |
| `validation/fence_check.py` |  | `scripts/fence_check.py` |
| `validation/pool_window_census.py` |  | `scripts/pool_window_census.py` |
| `validation/boxscore_audit.py` |  | `scripts/boxscore_audit.py` |
| `validation/running_game_replay.py` |  | `scripts/running_game_replay.py` |
| `validation/measure_filter_cells.py` |  | `scripts/measure_filter_cells.py` |

## `operations/` — Step 15 · Keep it running

The two backup jobs split into their eight shared steps.

| Target | What it does | From |
|---|---|---|
| `operations/jobs/` | one script per scheduled job: as is | `operations/jobs/nightly_closing_lines.sh`, `operations/jobs/nightly_rebuild.sh`, `operations/jobs/wait_for_ingest.sh`, `operations/jobs/with_mark.sh`, `operations/jobs/with_retry.sh` |
| `operations/gen_secrets.py` | one job: stays whole | `operations/gen_secrets.py` |
| `operations/backup/common.py` | shared values, the clock, the loggers | `operations/backup/common.py` |
| `operations/backup/check_roots.py` | 1: refuse before any write | `operations/backup/duckdb_bundle_backup.py` (part), `operations/backup/copy_offsite.py` (part) |
| `operations/backup/wait_for_quiet.py` | 2: the copy lock, the running marks | `operations/backup/duckdb_bundle_backup.py` (part), `operations/backup/copy_offsite.py` (part) |
| `operations/backup/find_sets.py` | 3: the complete sets | `operations/backup/backup_sets.py` (part), `operations/backup/copy_offsite.py` (part) |
| `operations/backup/copy_stores.py` | 4: DuckDB and the bundle into /backups | `operations/backup/duckdb_bundle_backup.py` (part) |
| `operations/backup/copy_to_offsite.py` | 4: the sets into /offsite | `operations/backup/copy_offsite.py` (part) |
| `operations/backup/verify_set.py` | 5: counts, hashes, a bundle that loads | `operations/backup/duckdb_bundle_backup.py` (part), `operations/backup/copy_offsite.py` (part) |
| `operations/backup/seal_set.py` | 6: manifest last, flush, rename | `operations/backup/duckdb_bundle_backup.py` (part), `operations/backup/copy_offsite.py` (part) |
| `operations/backup/prune_sets.py` | 7: dead folders first, old sets last | `operations/backup/duckdb_bundle_backup.py` (part), `operations/backup/copy_offsite.py` (part) |
| `operations/backup/report_status.py` | 8: each store's newest set, the drills | `operations/backup/backup_sets.py` (part) |
| `operations/backup/restore_set.py` | repair: put a set back | `operations/backup/duckdb_bundle_backup.py` (part) |
| `operations/backup/duckdb_bundle_backup.py` | run, 10:00 | `operations/backup/duckdb_bundle_backup.py` (part) |
| `operations/backup/copy_offsite.py` | run, 10:30 | `operations/backup/copy_offsite.py` (part) |
| `operations/backup/backup_drill.py` | run on Windows, monthly: stays whole | `operations/backup/backup_drill.py` |
| `operations/backup/schedule_drill.py` | tool: stays whole | `operations/backup/schedule_drill.py` |
| `operations/backup/postgres/` | the db container mounts it alone | `operations/backup/postgres/pg_backup.sh`, `operations/backup/postgres/pg_restore.sh` |

## `db/` — Support · The stores

Schemas, migrations and roles. Not a step.

| Target | What it does | From |
|---|---|---|
| `db/schemas/, migrations/, roles/` | unchanged | `db/roles/setup_roles.sh` |
| `db/dsn.py` | the database address reader | `db/dsn.py` |
| `db/introspect.py` | does this table or column exist | `db/introspect.py` |
| `db/sim_store.py` | the replay file | `db/sim_store.py` |
| `db/statcast_codes.py` | what the raw.pitches codes mean | `ingest/statcast_events.py` |

## `scripts/` — Support · Developer tools

No production step is left here.

| Target | What it does | From |
|---|---|---|
| `scripts/behaviour_fingerprint.py` | proves a move changed nothing | `scripts/behaviour_fingerprint.py` |
| `scripts/docs_file_index.py, export_openapi.py, check_file_integrity.py` | the doc and CI tools | `scripts/docs_file_index.py`, `scripts/export_openapi.py`, `scripts/check_file_integrity.py` |
| `scripts/trace_game.py, genexpr_crash_probe.py` |  | `scripts/trace_game.py`, `scripts/genexpr_crash_probe.py` |
| `scripts/rebuild_pitch_pool.py, rebuild_steal_pool.py` | the two live pool rebuilds, with their packages | `scripts/rebuild_pitch_pool.py`, `scripts/rebuild_steal_pool.py`, `scripts/pitch_pool_rebuild/checks.py`, `scripts/pitch_pool_rebuild/common.py`, `scripts/pitch_pool_rebuild/export.py`, `scripts/pitch_pool_rebuild/preflight.py`, `scripts/steal_pool_rebuild/bundle.py`, `scripts/steal_pool_rebuild/checks.py`, `scripts/steal_pool_rebuild/common.py`, `scripts/steal_pool_rebuild/export.py`, `scripts/steal_pool_rebuild/migration.py`, `scripts/steal_pool_rebuild/pickoffs.py`, `scripts/steal_pool_rebuild/preflight.py` |
