# The code laid out by the steps the program runs (SIM-647) — plan

Status: IN PROGRESS. Every owner decision of section 8 is taken. Part 1 is deployed, Steps A
to C (2026-11-24, master 0f0fd61). Part 2 is deployed, Steps A to C
(2026-11-24, master 8775d1e). Part 3 is deployed, Steps A and C (2026-11-25, master
80167d7); part 3 has no Step B. The two year-turn fixes are deployed (2026-11-30). The
thin-sample function is deployed (2026-12-08, SIM-665). Part 2b, `ingest/` by processing
step and as functions, is built on the branch `sim647-part2b-ingest-by-step` (2026-12-08),
Steps A to C; it is not merged. Parts 4 to 7 have not started.
**Layout version 2 is approved (2026-12-05): section 10 replaces sections 2 to 9 where they
differ.** It asks for plain functions, 13 folders, one thin-sample function, and it sets the
order of the remaining work.

## 1. Why

The betting folder work (SIM-645, SIM-646) put the odds code in one folder, one file per step,
named for what the step does. The owner wants the same layout across the whole code base, so a
reader sees how the program runs from the folders alone. File sizes do not matter.

The folders today follow how the code grew:

- `pipeline/` (73 files, 27,692 lines) holds five stages: the raw data, the player profiles,
  the play pools, the bundle, the game-day service and the backups.
- `simulation/` (46 files, 18,765 lines) holds three jobs: one game (the loop and the draws),
  the batch of 100 games, and the numbers made from the batch.
- `scripts/` holds 18 files that the nightly jobs or `make` run. The images bake `scripts/` in;
  the containers do not mount it. A stale baked script nearly broke the nightly odds pass
  after SIM-645.
- Eleven files call the MLB Stats API, each with its own request code: `api/league_feed.py`,
  `betting/bettingpros/match_games.py`, `pipeline/mlb_schedule.py`,
  `pipeline/etl/etl_historical_loader.py`, `pipeline/etl/historical/venues.py`,
  `pipeline/etl/boxscore_ingest.py`, `pipeline/etl/mlb_venue_dimensions.py`,
  `pipeline/etl/venue_backfill_job.py`, `pipeline/live/bullpen_availability_ingest.py`,
  `pipeline/live/lineup_writer.py` and `pipeline/live/ingestion/constants.py`.
- `api/routes/games.py` (1,674 lines) holds the code that starts a simulation run beside the
  routes.
- 309 test files sit in one flat `tests/unit/` folder.

## 2. The rules (from the betting folder)

1. **One top-level folder per step of the program, in run order.** The folder name says the
   step. Python forbids a digit at the start of a package name, so `docs/technical/architecture.md`
   and each folder's `__init__.py` docstring state the order.
2. **One file per step inside a folder, named for what it does** (`load_games.py`,
   `build_pools.py`, `run_batch.py`). A file may be any size.
3. **No shim.** Every import names the new home (CLAUDE.md section 5).
4. **One copy of each step.** A step written twice is merged in the part's Step B.
5. **Three steps per part.** Step A moves code and changes no behaviour. Step B changes
   behaviour. Step C cleans up the code (rule 8). A reviewer reads each step apart.
6. **One branch per part, merged and deployed before the next part starts** (CLAUDE.md
   section 7). A part's tests move with it, into `tests/unit/<folder>/`.
7. **A mixin split stays as it is in Step A.** The loop, the sampler, the profile build and the
   historical loader split one class across files by step. They already follow rule 2. Turning
   a mixin into plain functions is a behaviour risk and is not in this plan.
8. **Step C, the clean-up (owner directive 2026-11-24).** The same pass the betting code had
   (SIM-642, SIM-643):
   - **The function review.** Each function and class in the part gets a one-line reason
     to exist on its own. Two functions that do one job become one. A helper with one caller
     moves into its caller when that reads more simply. A dead function is deleted.
   - **The comment rewrite.** Every module docstring, docstring and comment is rewritten in
     plain, short language (CLAUDE.md section 14). A docstring says what the function does
     and what it returns. A comment says why, never what the next line already says. Ticket
     history goes to `CHANGES.md`, not into the code.
   - The comment rewrite changes no behaviour, and the AST comparison of rule 5 proves it.
     A merge in the function review is a behaviour change: it has its own commit and its
     own tests.

## 3. The target layout

In run order:

| Folder | Its job |
|---|---|
| `ingest/` | Get the real data into Postgres `raw.*`: the MLB Stats API, Baseball Savant, the box scores, the bullpens, the venues. |
| `profiles/` | Build each player's season profile in DuckDB `derived.*`. |
| `pools/` | Build the play pools in DuckDB `sim.*`, and check their labels. |
| `similarity/` | Score how alike two players are, fit the engines' constants, build the score tables the draws read. |
| `bundle/` | Package the pools and the score tables into the versioned bundle, and load it in each worker. |
| `simulation/` | Play one game: the draws and the game loop. |
| `runs/` | Run many games of one matchup: the lineup, the inputs, the workers, the batch. |
| `outputs/` | Turn the runs into numbers: the summary, the props, the market prices, the win probability, the recorded plays. |
| `betting/` | The odds and the pricing (done, SIM-645). |
| `live/` | Game day: follow the games, build each game's state, the lineups, the odds hook, the broadcast. |
| `api/` | Serve the screens. |
| `validation/` | Measure the model: the accuracy comparison, prop validation, the replay test, the lanes' tools, the weight fit. |
| `operations/` | Keep the stack running: the nightly jobs, the backups, the secrets. |
| `db/` | The schemas, the migrations, the roles and the database helpers (unchanged in shape). |
| `scripts/` | Developer tools and one-off probes only. |

Version 2 (section 10) folds `runs/` and `outputs/` into `simulation/`, shrinks `live/` to the
watch loop, and deletes the probes.

## 4. The file map

"B" marks a change that lands in the part's Step B. Every other row is a Step A move. A name
in brackets is the class or function that moves.

### Part 1 — `operations/` and the production files out of `scripts/`

| Today | Moves to |
|---|---|
| `scripts/nightly_ingest.sh`, `nightly_finals.sh`, `nightly_rebuild.sh`, `nightly_closing_lines.sh`, `weekly_refresh.sh` | `operations/jobs/` (same names) |
| `scripts/wait_for_ingest.sh`, `with_mark.sh`, `with_retry.sh` | `operations/jobs/` |
| `pipeline/backup/data_stores.py` | `operations/backup/back_up_data_stores.py`; renamed `duckdb_bundle_backup.py` (SIM-658, 2026-11-25) |
| `pipeline/backup/offsite.py` | `operations/backup/copy_offsite.py` |
| `pipeline/backup/status.py` | `operations/backup/backup_status.py`; renamed `backup_sets.py` (SIM-658, 2026-11-25) |
| `pipeline/backup/common.py` | `operations/backup/common.py` |
| `scripts/backup_drill.py` | `operations/backup/backup_drill.py` |
| `db/backup/pg_backup.sh`, `pg_restore.sh` | `operations/backup/postgres/` (as built: the `db` container mounts only this folder) |
| `scripts/gen_secrets.py` | `operations/gen_secrets.py` |
| `pipeline/db_dsn.py` | `db/dsn.py` |

The config that names these paths: `deploy/ofelia/config.ini` (11 lines), the Makefile, the
compose file (a new `./operations` mount in `app`, `live` and `jobs`; the `db` service's backup
mount moves to `./operations/backup/postgres`), the Dockerfile's `COPY` lines. The tests move to
`tests/unit/operations/`.

The deploy (as built): merge and recreate in one window, after about 11:00 UTC and before the
07:00 UTC finals, with no `.running` mark. The mounted `pipeline/` loses `backup/` the moment the
host checkout moves, so the old scheduler entries for the two backup jobs fail until the
recreate. Rebuild `app`, `live` and `jobs`; recreate them, `db` (a short Postgres restart) and the
scheduler.

### Part 2 — `ingest/`

| Today | Moves to |
|---|---|
| `pipeline/mlb_schedule.py` | `ingest/mlb/schedule.py` |
| `pipeline/mlb_game_feed.py` | `ingest/mlb/game_feed.py` |
| `api/league_feed.py` | `ingest/mlb/client.py` (B: the one MLB Stats API client; the eleven callers of section 1 use it) |
| `pipeline/etl/etl_historical_loader.py` | `ingest/games/load_games.py` |
| `pipeline/etl/historical/base.py` | `ingest/games/base.py` |
| `pipeline/etl/historical/schedule.py` | `ingest/games/date_windows.py` |
| `pipeline/etl/historical/game_values.py` | `ingest/games/game_values.py` |
| `pipeline/etl/historical/rows.py` | `ingest/games/pitch_rows.py` |
| `pipeline/etl/historical/reference_rows.py` | `ingest/games/reference_rows.py` |
| `pipeline/etl/historical/venues.py` | `ingest/games/venues.py` |
| `pipeline/etl/historical/writes.py` | `ingest/games/write_rows.py` |
| `pipeline/etl/play_events.py` | `ingest/games/play_events.py` |
| `pipeline/etl/coercion.py` | `ingest/games/coercion.py` |
| `scripts/reload_games.py`, `scripts/resumable_sweep.py` | `ingest/games/reload_games.py`, `ingest/games/resumable_sweep.py` |
| `pipeline/etl/boxscore_ingest.py` | `ingest/load_boxscores.py` |
| `scripts/load_official_boxscores.py` | merged into `ingest/load_boxscores.py` (B: one box-score load path) |
| `pipeline/live/bullpen_availability_ingest.py` | `ingest/load_bullpen_availability.py` |
| `pipeline/etl/mlb_venue_dimensions.py` | `ingest/venues/load_venue_dimensions.py` |
| `pipeline/etl/venue_backfill_job.py` | `ingest/venues/backfill_venues.py` (or deleted: the venue backfill ticket, SIM-625) |
| `pipeline/etl/savant_boards.py` | `ingest/savant/boards.py` |
| `pipeline/etl/savant_loader.py` | `ingest/savant/load_leaderboards.py` |
| `pipeline/etl/savant_pitch_tracking_loader.py` | `ingest/savant/load_pitch_tracking.py` |
| `pipeline/etl/etl_sprint_speed_loader.py` | `ingest/savant/load_sprint_speed.py` |
| `pipeline/etl/historical/savant.py` | `ingest/savant/page_json.py` |
| `pipeline/statcast_events.py` | `ingest/statcast_events.py` |

Step B also moves the schedule read of `betting/bettingpros/match_games.py` onto
`ingest/mlb/client.py`.

The client's design (2026-11-24). Today three callers carry their own copy of a retry
policy: the game loader (ten retries, a linear wait, `Retry-After` replaces the wait), the
box-score load (four attempts, a doubling wait) and the odds provider (an env-set count, a
doubling wait with a cap, `Retry-After` as a floor). The rest retry nothing.

- **One sync GET** in `ingest/mlb/client.py`, built from the game loader's (`urllib`, the
  `HttpError` type, the case-insensitive response). It takes a timeout, headers and a
  retry policy per caller. Every sync caller uses it, the BettingPros reads included.
- **One retry shape:** the wait doubles from the caller's first wait, a numeric
  `Retry-After` sets a floor, and a cap ends the growth. 408, 425, 429, every 5xx and every
  connection error retry; any other status fails at once. Each caller keeps its own count
  and first wait.
- **One async reader**, the app's `LeagueFeed`, serves the live service's feed and lineup
  reads and the venue backfill.
- `MLB_BASE` and the URL of each endpoint (schedule, feed, box score, people, venues,
  coaches, roster) live in the client once. The check: a row comparison at scale, as in SIM-645. Record every MLB
response of 300+ games with the old code, replay them through the new code, and compare the
rows each loader writes.

### Part 3 — `profiles/`, `pools/` and `bundle/`

| Today | Moves to |
|---|---|
| `pipeline/batch/player_profile_computor.py` | `profiles/build_profiles.py` |
| `pipeline/batch/profiles/base.py`, `constants.py`, `sql.py`, `defense.py` | `profiles/` (same names) |
| `pipeline/batch/profiles/pitcher.py`, `batter.py`, `fielder.py`, `fielder_plays.py`, `catcher.py`, `baserunner.py`, `manager.py`, `leverage.py`, `league_averages.py` | `profiles/` (same names) |
| `pipeline/batch/profiles/gmm.py` | `profiles/arsenal_fit.py` |
| `pipeline/batch/profiles/park.py` | `profiles/park_factors.py` |
| `pipeline/batch/profiles/pools.py` | `pools/` split one file per pool: `build_pitch_pool.py`, `build_batted_ball_pool.py`, `build_steal_pool.py`, `build_advancement_pool.py`, `build_pitching_change_pool.py`, and `build_pools.py` for the order |
| `pipeline/batch/profiles/pool_meta.py` | `pools/pool_metadata.py` |
| `pipeline/batch/pool_chain.py` | `pools/check_pool_labels.py` |
| `pipeline/batch/engine_artifacts.py` | split: `bundle/build_bundle.py` (the nightly build), `bundle/load_bundle.py` (the per-worker loader), and `similarity/build_score_tables.py` (`build_actor_sim_matrices`) |
| `pipeline/batch/bundle_versions.py` | `bundle/versions.py` |
| `pipeline/batch/artifacts/common.py` | `bundle/common.py` |
| `pipeline/batch/artifacts/pools.py` | `bundle/worker_pools.py` |
| `pipeline/batch/artifacts/pitch_pool.py`, `battedball_pool.py`, `steal_pool.py`, `advancement_pool.py` | `bundle/export_pitch_pool.py`, `export_batted_ball_pool.py`, `export_steal_pool.py`, `export_advancement_pool.py` |
| `pipeline/batch/artifacts/manager_pool.py` | `bundle/export_pitching_change_pool.py` |
| `pipeline/batch/artifacts/pitcher_sim.py` | `bundle/export_pitcher_scores.py` |
| `pipeline/batch/artifacts/actor_embeddings.py` | `bundle/export_actor_embeddings.py` |
| `pipeline/batch/artifacts/park_geometry.py` | `bundle/park_geometry.py` |
| `pipeline/batch/artifacts/receiving.py` | `bundle/catcher_receiving.py` |
| `pipeline/batch/artifacts/reference.py` | `bundle/reference_tables.py` |
| `simulation/synthetic_bundle.py` | `bundle/synthetic_bundle.py` |

As built (2026-11-24), the pools split follows the code, not the names above: six mixins,
one per pool method group — `build_pitch_pool.py`, `build_batted_ball_pool.py`,
`build_steal_pool.py` (the stolen-base and the steal-opportunity pools),
`build_advancement_pool.py`, `build_ibb_rates.py` and `build_at_bat_situations.py`. There is
no `build_pitching_change_pool.py`: the change pool is built at export time, in
`bundle/export_pitching_change_pool.py`. There is no `build_pools.py`: the build order lives in
`profiles/build_profiles.py`, interleaved with the outfield arm step that reads the
advancement pool.

The nightly shell jobs call `python -m pipeline.batch.player_profile_computor` and
`python -m pipeline.batch.engine_artifacts`; both change. The check: one profile build and one
bundle build on a frozen DuckDB copy with the old code and the new code; the tables and the
bundle's arrays must be byte-identical.

As run (2026-11-25, `docs/audit/records/2026-11-25-sim647-part3-byte-check.md`): the two
builds write the same rows. DuckDB stores the rebuilt season's rows in a different order,
and the bundle exports read with no ORDER BY, so the bundle files hold the same rows in
another order. Sums over the rows in that order differ only by float rounding. The pitcher
fits differ only in their date stamp.

### Part 2b — `ingest/` by processing step (approved 2026-11-30)

Part 2 moved `ingest/` by data source, so most files still hold every step of their load.
`ingest/games/load_games.py` holds five of the six steps of the nightly load, and six of the
eight loaders keep every step in one file. This part splits each load into its steps.

Every loader runs the same six steps, in this order:

1. **Find:** decide what to load (the schedule, the ingest ledger, the give-up list).
2. **Fetch:** read the source, one GET with retries.
3. **Parse:** turn the payload into records.
4. **Check:** make each record typed and valid; a broken row goes to the error ledger.
5. **Write:** store the parent rows first, then the records.
6. **Record:** note what happened (the ingest ledger, the failed-load record, the freshness
   record, the counts and the exit code).

The command that runs steps 1 to 6 and the repair tools sit around them. The folders stay one
per kind of data, because a reader follows one load at a time. Inside a folder, each file is
one step, named verb-first. Each folder's `__init__.py` states the run order.

| Today | Moves to | Step |
|---|---|---|
| `ingest/games/coercion.py` | `ingest/convert_values.py` (B: the three other integer converters merge in: `_int` in `ingest/load_boxscores.py`, `_opt_int` in `ingest/load_bullpen_availability.py`, `int_or_none` in `ingest/mlb/schedule.py`) | 4 |
| the played-entry rule written in `ingest/games/load_games.py`, `pipeline/live/live_ingestion_pipeline.py` and `pipeline/live/ingestion/odds_cycle.py` | B: deleted; each caller reads `played_index` and `is_postponed` in `ingest/mlb/schedule.py` | 1 |
| `refresh_seasons`, `load_date_range`, `_load_schedule_dates`, `_default_seasons` (`load_games.py`); `ingest/games/date_windows.py`; `_game_already_loaded`, `_given_up_games` (`write_rows.py`) | `ingest/games/find_missing_games.py` | 1 |
| `_http_get`, `_connect`, the retry policy (`load_games.py`) | `ingest/games/fetch_game.py` (B: the reads inside the feed parser and inside the parent-row writes move here) | 2 |
| `_fetch_game_pitches` (`load_games.py`) | `ingest/games/parse_pitches.py` | 3 |
| `ingest/games/play_events.py` | `ingest/games/parse_play_events.py` | 3 |
| `ingest/games/game_values.py`, `ingest/games/venues.py` | `ingest/games/parse_game_details.py` | 3 |
| `parse_boxscore`, `parse_bullpen_listing` and their row classes (`ingest/load_boxscores.py`) | `ingest/games/parse_box_score.py` | 3 |
| `ingest/games/pitch_rows.py` | `ingest/games/check_pitch_rows.py` | 4 |
| `ingest/games/reference_rows.py`; `_ensure_prerequisites`, `_ensure_venue`, `_ensure_players`, `_ensure_game_player_stats` (`load_games.py`) | `ingest/games/write_parent_rows.py` | 5 |
| `persist`, `persist_sync` and the bullpen-listing writes (`ingest/load_boxscores.py`) | `ingest/games/write_box_score.py` | 5 |
| `_process_and_insert`, `_batch_insert`, `_write_play_events`, `_write_error_ledger` (`write_rows.py`) | `ingest/games/write_game_rows.py` | 5 |
| `_write_ingest_outcome`, `_record_failed_load`, `_log_freshness` (`write_rows.py`); `_record_pending_failures`, `_empty_summary`, `_log_summary` (`load_games.py`) | `ingest/games/record_outcome.py` | 6 |
| `ingest/games/base.py` | `ingest/games/connection.py` | — |
| the class, `load_game`, `reload_game`, `_dispatch_game`, `main` | stay in `ingest/games/load_games.py`; the command keeps its name, so the scheduler, `wait_for_ingest.sh` and the Makefile need no edit | run |
| the rest of `ingest/load_boxscores.py` (its game query, its fetch, its run) | `ingest/games/backfill_box_scores.py` | run |
| `ingest/games/reload_games.py`, `ingest/games/resumable_sweep.py` | `ingest/games/repair_games.py`, `ingest/games/reload_seasons.py` | repair |
| `ingest/load_bullpen_availability.py` | `ingest/bullpens/`: `fetch_rosters.py` (2), `compute_workload.py` (3), `decide_availability.py` (4) and `load_bullpen_availability.py` (the run, with steps 1, 5 and 6). Its class becomes mixins, like the game loader's. | 1–6 |
| `ingest/venues/load_venue_dimensions.py`, `ingest/venues/backfill_venues.py` | `ingest/parks/load_fence_distances.py`, `ingest/parks/fill_missing_venues.py`, one file each | run |
| `ingest/savant/boards.py` | `ingest/savant/board_registry.py` | 1 |
| `ingest/savant/page_json.py`; the CSV read and the season probe of the three Savant loaders | `ingest/savant/fetch_savant.py` (one copy) | 2 |
| the type, season, unknown-player and day checks of the three Savant loaders | `ingest/savant/check_savant_rows.py` (one copy) | 4 |
| the upserts of the three Savant loaders | `ingest/savant/write_savant_rows.py` (one copy) | 5 |
| the rest of `load_leaderboards.py`, `load_pitch_tracking.py` and `load_sprint_speed.py` | the same names in `ingest/savant/` | run |
| `ingest/statcast_events.py` | `db/statcast_codes.py`: the meaning of the `raw.pitches` codes. The profiles, the pools and the Data Lab routes read it; no loader does. | — |

Two names do not change: `python -m ingest.games.load_games` and the `ingest/mlb/` modules
that the app, the live service and the odds matcher import.

Step B has three merges: one played-entry rule, one converter module, and the reads taken out
of the feed parser and the parent-row writes. Taking the reads out of the parser is the one
change with a behaviour risk. The check is the row comparison of part 2: record the MLB
responses of 300 or more games with the old code, replay them through the new code, and
compare every row each loader writes.

Step C also gives two shared helpers public names: `_build_starting_lineup_rows` and
`_parse_height`, which the API and the live service import.

`docs/technical/ingest.md` is rewritten from the code, with the step table at its top, like
the betting page. The deploy restarts `app`, `live` and `jobs` inside the deploy window, because
compose mounts `ingest/` into all three. No image rebuild, and no scheduler change.

**Built 2026-12-08, on the branch `sim647-part2b-ingest-by-step`.** The build follows the
table above and section 10.5 (functions, not mixins), with these differences:

- **The two loops stay in `ingest/games/load_games.py`.** The table put `refresh_seasons`,
  `load_date_range` and `_load_schedule_dates` in the find file. They are the loops that
  call every step of the recipe. As functions in the find file, the find file would import
  the recipe and the recipe would import the find file. The find file holds what decides
  which games to load: `season_schedule`, `window_schedules`, `final_games`,
  `game_already_loaded`, `given_up_games` and `default_seasons`.
- **The played-entry rule is `was_moved`.** The table named `played_index` and
  `is_postponed` for the three copies. Those two answer another question: which of one
  game's entries was played. The three copies skip the first entry of a game that the league
  moved to a later entry. A swap changes which entry of a suspended game the loader and the
  live service act on. `ingest/mlb/schedule.py` now holds the three copies' rule once, as
  `was_moved`; the odds cycle also reads `is_postponed` in place of its inline copy.
- **The converters.** `ingest/convert_values.py` gains `int_or_none` (the schedule's and
  the bullpen load's converter, which were equal) and `int_or_zero` (the box score's).
  `to_int` stays apart: it reads the text `"3.0"` as 3, and the other two do not.
- **The failure limit and the failure streak** sit in `record_outcome.py`, beside the
  failed-load record they drive.
- **The box-score backfill's fetch class, the venue fill's class and the sprint-speed
  loader's class** are functions too. With the game loader and the bullpen loader, five
  classes went; the league client's class stays.
- **Each folder has an `__init__.py`** that lists its files by step, `ingest/mlb/` included.
- **The deploy rebuilds the three images.** The paragraph above says no image rebuild. Three
  scripts that are baked into the images import the Statcast code sets
  (`scripts/boxscore_audit.py`, `scripts/rebuild_pitch_pool.py`,
  `scripts/pitch_pool_rebuild/checks.py`). Their baked copies name the old file, which the
  mounted `ingest/` no longer holds. So the deploy is: merge, `docker compose build app live
  jobs`, recreate the three services. The scheduler needs nothing.

The proofs are in `docs/audit/records/2026-12-08-sim647-part2b-ingest-by-step-proof.md`.

### Part 4 — `simulation/`, `runs/` and `outputs/`

Version 2 changes this part's targets (section 10.5): one `simulation/` folder holds the three
steps, and the game loop and the sampler each become one class in one file.

| Today | Moves to |
|---|---|
| `simulation/game_state.py`, `flags.py` | `simulation/` (same names) |
| `simulation/constants.py` | `simulation/vocabulary.py` |
| `simulation/full_pool_sampler.py` | `simulation/draws/sampler.py` |
| `simulation/sampler/base.py`, `kernels.py`, `pitch.py`, `pitch_result.py`, `fielding.py`, `fence.py`, `advancement.py`, `steal.py` | `simulation/draws/` (same names) |
| `simulation/sampler/manager.py` | `simulation/draws/pitching_change.py` |
| `simulation/filter_cells.py` | `simulation/draws/filter_cells.py` |
| `simulation/sim_loop.py` | `simulation/game/play_game.py` |
| `simulation/loop/base.py`, `values.py`, `running_game.py`, `manager.py`, `credit.py` | `simulation/game/` (same names) |
| `simulation/loop/terminals.py` | `simulation/game/plate_appearance_ends.py` |
| `simulation/loop/in_play.py` | `simulation/game/ball_in_play.py` |
| `simulation/loop/boxscore.py` | `simulation/game/box_score.py` |
| `simulation/run_resolution.py` | `simulation/game/run_value.py` |
| `simulation/lineup_resolver.py` | `runs/resolve_lineup.py` |
| `pipeline/bullpen_usage.py` | `runs/resolve_pen.py` |
| `simulation/sim_kwargs.py` | `runs/build_game_inputs.py` |
| `simulation/start_state.py` | `runs/start_from_play.py` |
| `simulation/whatif.py` | `runs/what_if.py` |
| `simulation/production_factory.py` | `runs/make_workers.py` |
| `simulation/batch_runner.py` | `runs/run_batch.py` |
| the simulation seam in `api/routes/games.py` | `runs/simulate_matchup.py` (B: the route keeps only the request and the response) |
| `simulation/results.py` | `outputs/summarize_runs.py` |
| `simulation/linescore.py`, `pitcher_decisions.py`, `prop_distributions.py`, `win_probability.py`, `cache_codec.py` | `outputs/` (same names) |
| `simulation/game_market_distributions.py` | `outputs/game_market_prices.py` |
| `simulation/play_recorder.py` | `outputs/record_plays.py` |
| `simulation/snapshots.py` | `outputs/field_snapshots.py` |

Part 3's review left these for this part. `bundle.park_geometry.park_sector` and the sector
expression in `simulation/sampler/fence.py` (twice) are one job; fence.py also still reads a
plain-list (version 1) venue entry that only one test fixture holds. The sampler's
`_pitcher_prof_score` (base.py) and the manager draw's `_pitcher_prof_scores` do one job but
disagree on an all-zero matrix row (None against a row of zeros). The sampler's pitcher dict
path (base.py, manager.py) serves only test fixtures, because the loader leaves the dict
empty; once it goes, the bundle can stop writing the `sims` member of pitcher_sim.npz (about
330 MB). `simulation/production_factory.py`'s DuckDB fallback repeats the two reference-table
SELECTs of `bundle/reference_tables.py`.

The tests that read the loop's source (the run ledger and the outs writer, CLAUDE.md
section 15) follow the new file names. The check: `scripts/behaviour_fingerprint.py` reads the
same fingerprint before and after; the unit, regression and acceptance-arithmetic lanes pass.

### Part 5 — `similarity/`

| Today | Moves to |
|---|---|
| `similarity/engines/<actor>_similarity.py` (11 files) | `similarity/engines/<actor>.py` |
| `similarity/engines/rbf_kernel.py`, `arsenal_cache.py` | `similarity/engines/kernel.py`, `arsenal_cache.py` |
| `similarity/similarity_calibration.py`, `similarity/calibration/*` | `similarity/fit_constants/` (one file per engine, as today) |
| `scripts/fit_calibration.py` | `similarity/fit_constants/run_fit.py` |
| `similarity/similarity_diagnostics.py` | `similarity/check_scores.py` |
| `similarity/backtesting/*` | `validation/backtesting/` (part 7) |

Part 3's review left one item here: `MIN_BATTER_PA` and `MIN_PITCHER_PITCHES` are copied into
the batter and pitcher engines and never read there.

Step B: the engine constants the draws read (SIM-587) come from one place. The check: the
regression lane, and the score tables built on a frozen DuckDB copy are byte-identical.

### Part 6 — `live/` and `api/`

Version 2 changes this part's targets (section 10.5): `live/` keeps the watch loop only, and
its copies of the load steps merge into `ingest/` and `betting/` in this part's Step B.

| Today | Moves to |
|---|---|
| `pipeline/live/run_live.py`, `broadcast.py` | `live/` (same names) |
| `pipeline/live/live_ingestion_pipeline.py` | `live/follow_games.py` |
| `pipeline/live/ingestion/base.py` | `live/base.py` |
| `pipeline/live/ingestion/constants.py` | `live/settings.py` |
| `pipeline/live/ingestion/mlb_websocket.py` | `live/mlb_socket.py` |
| `pipeline/live/ingestion/game_state_builder.py` | `live/build_game_state.py` |
| `pipeline/live/ingestion/game_odds.py`, `prop_odds.py`, `odds_cycle.py` | `live/odds_hook.py` (one file) |
| `pipeline/live/lineup_writer.py` | `live/write_lineups.py` |
| `api/main.py`, `startup.py`, `env_check.py`, `middleware.py`, `errors.py`, `auth.py`, `state.py`, `bundle_watch.py`, `serialization.py`, `sim_jobs.py` | `api/app/` (same names) |
| `api/routes/games.py`, `games_slate.py`, `games_feed.py`, `games_runs.py`, `games_models.py` | `api/routes/game.py`, `slate.py`, `game_feed.py`, `game_runs.py`, `game_models.py` |
| `api/routes/ai_assistant.py`, `analytics.py`, `data_health.py`, `players.py`, `schema_introspect.py`, `sql_runner.py`, `sql_safety.py` | `api/routes/data_lab/` |
| `api/routes/similarity.py`, `similarity_explorer.py` | `api/routes/similarity/` |
| the other routes and `api/schemas/` | unchanged |

Part 2's review left two twins for this part: the live service's game-status map duplicates
`ingest/games/game_values._map_game_status` (but ignores `codedGameState`), and its lineup
writer builds a `raw.players` row the way the game loader's `_ensure_players` does, with a
different position source and conflict rule. A merge changes what the live service writes, so
it needs the owner's ruling.

The live service's entry point changes (`python -m live.run_live`); the compose file's `live`
command follows. The API snapshot is regenerated in the image (CLAUDE.md section 15). The check:
the unit lane, the API snapshot, and a live check on the next game day.

### Part 7 — `validation/` and the rest of `scripts/`

Part 3's review left one twin here: the strikeout event set of `pools/check_pool_labels.py`
(`_STRIKEOUT_EVENTS`) is copied in `simulation/prop_validation.py` and
`scripts/boxscore_audit.py`, and written inline in `profiles/catcher.py`.

| Today | Moves to |
|---|---|
| `scripts/accuracy_comparison.py`, `scripts/accuracy/*`, `pair_accuracy.py`, `market_skill.py`, `calibrate_markets.py` | `validation/accuracy/` |
| `scripts/designed_experiment.py`, `designed_experiment_run.sh`, `offline_draw_fit.py`, `accuracy_baseline_1000.sh`, `accuracy_split_arm.sh`, `scripts/data/games_2024_*.txt` | `validation/weight_fit/` |
| `scripts/validate_props.py`, `simulation/prop_validation.py` | `validation/props/` (B: one copy of the prop ground-truth readers, SIM-618) |
| `simulation/validation/replay_chi_squared.py` | `validation/replay_chi_squared.py` |
| `scripts/sim_stats.py`, `balanced_game_set.py` (+ `scripts/data/balanced_game_set.json`), `fence_check.py`, `pool_window_census.py`, `boxscore_audit.py`, `running_game_replay.py`, `measure_filter_cells.py` | `validation/` |
| `similarity/backtesting/*` | `validation/backtesting/` |
| `scripts/behaviour_fingerprint.py`, `check_file_integrity.py`, `docs_file_index.py`, `export_openapi.py`, `trace_game.py`, `genexpr_crash_probe.py`, `rebuild_pitch_pool.py` (+ package), `rebuild_steal_pool.py` (+ package) | stay in `scripts/` |
| `scripts/probes/` | deleted (owner decision 2026-12-05, section 10.6) |
| `tests/unit/*` not yet moved | `tests/unit/<folder>/` |

## 5. What every part touches

- **The compose file:** one mount per new folder in `app`, `live` and `jobs`; the old mount
  goes when its folder empties. About twelve mounts at the end, from six today.
- **The Dockerfile:** one `COPY` line per folder.
- **CI and the tools:** the mypy scope (`ci.yml` and the Makefile), the coverage flags, the
  `pyproject.toml` omit lines, the file-index stages (`scripts/docs_file_index.py` `STAGES`).
- **The docs:** the `docs/technical/` page of the area is rewritten from the code; the file
  index is regenerated; CLAUDE.md sections 2a, 4, 5 and 8 name the new paths.
- **The backlog:** the rows that name a moved file get the new path in the same commit.
- **The deploy:** rebuild `app`, `live` and `jobs`, then recreate them after about 11:00 UTC;
  recreate the scheduler when `config.ini` changes (parts 1, 2 and 3).

## 6. The checks of every part

- ruff, the format check and mypy over the new scope.
- The container unit lane in two halves, with the worktree's code folders mounted over the
  service's own mounts.
- Step A: the AST comparison of each moved function (its code with docstrings and imports
  removed) against the old one.
- The part's own output check (sections 4 and 7): the row comparison, the byte comparison or
  the behaviour fingerprint.
- Step C: the AST comparison (docstrings removed) for the comment-rewrite commit; for the
  function-review commit, the part's tests plus a test for each merged function. The function
  review's table (each function, its reason, and kept, merged or deleted) goes in the
  `CHANGES.md` entry.
- An independent QA pass over the diff.

## 7. Order and sequencing

The parts run in the order of section 4. Part 1 is first because it is small and ends the
baked-script trap. Part 2 is next because it is the one with the most duplicated code. Part 2b
runs after the two year-turn fixes, because they have a date: the intentional-walk rates
(SIM-649) and the recency weights (SIM-650), both before 2027-01-01. The schedule for the
hand-run Savant and bullpen loaders lands after part 2b, in its new files, so no file moves
twice. A part's
branch lives a few days at most. Open defect tickets that edit a part's files land before that
part starts, or after it merges. The weight fit (SIM-548) is paused; no part changes a computed
number, so the order does not touch the fit.

## 8. Owner decisions

1. **Flat folders (decided, 2026-11-23).** Each step is a top-level folder (`ingest/`,
   `runs/`). The imports stay short; the compose file carries about twelve mounts. The owner
   chose this over one parent package (`mlb/ingest/`).
2. **The priority: P2 (decided, 2026-11-23).** The ticket sits after the model defects,
   because each part touches files those tickets edit.
3. **The frontend stays out (decided, 2026-11-23).** Its folders already follow the screens
   (`components/slate`, `components/games`, `components/lab`).
4. **The file names: section 4's names for now (decided, 2026-11-23).** The owner reviews them
   and names any change; the plan's file map then follows.
5. **`ingest/` split by processing step (decided, 2026-11-30).** The owner approved part 2b
   as proposed. `games/`, `savant/` and `bullpens/` split by step. The two park loaders stay
   one file each: each is small enough to be one step.
6. **The Statcast codes move to `db/statcast_codes.py` (decided, 2026-11-30).** The file
   describes the `raw.pitches` codes, and no loader reads it.
7. **The order (decided, 2026-11-30).** The year-turn fixes first, part 2b second, the Savant
   and bullpen schedule third (section 7).

## 9. Out of scope

- ~~Turning the mixin splits into plain functions (rule 7).~~ In scope since version 2
  (section 10.3).
- The frontend.
- Any change to a computed number. A defect found during a move is filed as its own ticket,
  unless it is a duplicate step that Step B of the part merges.

## 10. Layout version 2 (approved 2026-12-05)

The owner reviewed the layout on 2026-12-04 and 2026-12-05. The owner writes plain functions and
calls them in order, and asked for that style, for fewer classes, and for one function for the
thin-sample rule. This section replaces sections 2 to 9 where they differ. The file map of
every target is the record `docs/audit/records/2026-12-05-sim647-layout-v2-file-map.md`: 226
rows that place all 255 tracked program files of master 4464d9f.

### 10.1 The rules, as amended

- **Rule 1 holds, and a step can be a sub-folder.** `simulation/` holds three steps: set up
  the matchup, play the games, summarize the runs. `ingest/` already works this way.
- **Rule 7 is replaced: plain functions, called in order.** A class stays only where it holds
  something loaded or alive between calls: loaded profiles, an open connection, running
  workers. A mixin (a file of methods that Python joins into one class) goes. Its methods
  become functions, and what they shared through `self` becomes an argument.
- **The exception to rule 7: the simulator (owner decision 2026-12-05).** The game loop and
  the sampler stay classes. Each class sits whole in one file, with no mixins.
- **Rule 9, new: a trigger decides when, and a step does the work.** The four triggers are
  the schedule, a game's status, a request from a screen, and a person at the keyboard. The
  live service is a trigger. It keeps its watch loop and calls the steps in `ingest/` and
  `betting/`.
- **Rule 4 (one copy of each step) covers the thin-sample rule** (section 10.4).

### 10.2 The folders

Thirteen top-level folders, in run order:

| Folder | Steps |
|---|---|
| `ingest/` | 1 Get the facts |
| `betting/` | 2 Get the odds; 12 Price against the odds |
| `profiles/` | 3 Build the profiles |
| `pools/` | 4 Build the pools |
| `similarity/` | 5 Score similarity (both score builds); 7 Fit the constants |
| `bundle/` | 6 Package the bundle; 8 Load it in each worker |
| `simulation/` | 9 Set up the matchup (`setup/`); 10 Play the games (`run_batch.py`, `game/`, `draws/`); 11 Summarize the runs (`outputs/`). `simulate_matchup.py` calls the three in order. |
| `api/` | 13 Serve the screens |
| `live/` | The game-status trigger: six files, the watch loop only |
| `validation/` | 14 Measure the model |
| `operations/` | 15 Keep the stack running |
| `db/` | The stores |
| `scripts/` | Developer tools |

`pipeline/` goes. No new top-level folder is needed for the simulation, so that part adds no
Docker mount.

### 10.3 The class plan

The program folders and `scripts/` hold 422 classes. 290 only describe data (163 records, 97
API models, 23 errors, 5 enums, 2 protocols) and stay. 111 classes do work in the program
folders. The plan cuts them to 34.

| Group | Today | After | What replaces them | Part |
|---|---|---|---|---|
| The profile and pool build: one class of 15 mixins | 17 | 0 | Functions that take the DuckDB connection; `build_profiles.py` calls them in order | 3b |
| Helpers copied inside the engines: the thin-sample rule (8), the kernel (3), the mixture distance (1) | 12 | 0 | `shrink_to_league`, kernel functions, distance functions | first, then 5 |
| The engines' group tables | 8 | 0 | A record of arrays, and one scoring function in each engine's file | 5 |
| The eleven engines and the mixture cache | 12 | 12 | They stay: each holds its loaded profiles | 5 |
| The calibration fitter: one class of 9 mixins | 10 | 0 | One fit function per engine | 5 |
| The loaders: games, sprint speed, venues, the league client | 7 | 1 | Functions; the league client stays | 2b |
| The live service | 10 | 4 | The game follower, the league socket, the broadcaster and the bridge stay | 6 |
| The odds provider and its three mixins; the refusal tally | 5 | 2 | One provider with no mixins | after 7 |
| The simulator: the game loop (7), the draws (9), the recorder (2) | 18 | 4 | The game loop and the sampler, each one class in one file; the two recorder classes | 4 |
| The batch runner, its caches, the loaded bundle | 7 | 6 | They stay; the loaded bundle becomes a record | 3b, 4 |
| The API: middleware, the run jobs, a cache | 5 | 5 | They stay | 6 |
| **Classes that do work** | **111** | **34** | | |

The 21 working classes in `scripts/` are outside the count. 15 of them sit in
`scripts/probes/` and go with that folder; the measuring tools that move to `validation/` are
converted when they move.

Each conversion has its proof. The build side: the old and the new code run on a frozen copy
of the DuckDB file, and a script compares every table and every bundle file by content. The
engines: the score matrices are equal. The simulator: each class keeps the same methods with
the same bodies (the AST comparison), and the behaviour fingerprint reads the same.

### 10.4 One function for the thin-sample rule (deployed 2026-12-08, SIM-665)

A thin sample is a player-season with few plays. The rule pulls its numbers toward the league
average: `share = n / (n + prior)`, `result = share * own + (1 - share) * league`. The code
wrote the rule in 12 places: eight `EmpiricalBayesShrinkage` classes in `similarity/engines/`,
two formulas in `bundle/catcher_receiving.py`, and two SQL statements (`profiles/park_factors.py`,
`profiles/catcher.py`). An earlier version of this section said 11; the count was wrong.

`profiles/shrink_to_league.py` replaces them (SIM-665, built 2026-12-06, deployed 2026-12-08
on master 3e593e2). It holds the rule
in two forms that give the same number:

- **The rate form**, `shrink_to_league(own, league, n, prior)`, with `own_share(n, prior)`.
  The eight engines call it. A missing own value takes the league value. A missing league
  value leaves the own value alone.
- **The count form**, `shrink_counts_to_league(own_total, n, league, prior)`, and the same
  form as SQL text, `shrink_counts_to_league_sql`. The receiving file and the two SQL
  statements call it.

The count form exists because the last digit of a float depends on the order of the
arithmetic. The receiving file and the two statements held counts, so they keep the count
form, and no stored value moves. The first design had one form and let the last digits of
the receiving file move.

Each profile type passes its own prior, as before. Two blends stay outside, because they do
not pull toward a league average: the fence line toward a park's published distance, and the
win probability toward 0.5.

The proof ran on 2026-12-06 on a frozen copy of the profiles
(`docs/audit/records/2026-12-06-sim665-thin-sample-proof.md`): 24,776 profiles, 68,854 calls
and 319,708 shrunk values, with no difference between the eight classes and the one function.
The receiving file and the park factors' column are the same too. One rule changed: four
engines returned a missing value when the league value was missing and the own value was
present; the one function keeps the own value. The profiles hold no such cell.

### 10.5 The parts and their order

1. **The thin-sample function**, on its own ticket (SIM-665; deployed 2026-12-08, section 10.4).
   Done.
2. **Part 2b, `ingest/` by step, as functions.** This amends the approved part: the game
   loader and the bullpen loader become functions, not mixins. Built 2026-12-08 on the
   branch `sim647-part2b-ingest-by-step`; not merged (section 4, "Part 2b").
3. **The schedule for the hand-run Savant and bullpen loads**, in the new files.
4. **Part 1b, `operations/` by step.** The backup's eight steps each get a file. The three
   backup tickets fit here (SIM-662, SIM-663, SIM-664).
   Built 2026-12-08 on the branch `sim647-part1b-operations-by-step`, stacked on part 2b; not
   merged. SIM-662 and SIM-663 are fixed there; SIM-664 waits for the owner
   (`docs/audit/records/2026-12-08-sim647-part1b-operations-by-step-proof.md`).
5. **Part 3b, `profiles/`, `pools/` and `bundle/` by step, as functions.** The pitcher score
   build moves to `similarity/build_pitcher_scores.py`. The pools' transaction ticket fits here
   (SIM-661).
   Built 2026-12-08 on the branch `sim647-part3b-build-by-step`, stacked on part 1b; not
   merged. SIM-661 is fixed there. The build comparison on the frozen database waits for
   Docker (`docs/audit/records/2026-12-08-sim647-part3b-build-by-step-proof.md`).
6. **Part 4, `simulation/`.** Step A moves the files into `setup/`, `game/`, `draws/` and
   `outputs/`. Then the class merge: `sim_loop.py` and its six mixin files become
   `game/play_game.py` (about 2,400 lines), and `full_pool_sampler.py` and its eight mixin
   files become `draws/sampler.py` (about 3,400 lines).
   Built 2026-12-08 on the branch `sim647-part4-simulation-by-step`, stacked on part 3b; not
   merged. The production fingerprint waits for Docker
   (`docs/audit/records/2026-12-08-sim647-part4-simulation-by-step-proof.md`).
7. **Part 5, `similarity/`.** The kernels, the group tables and the fitter.
   Built 2026-12-08 on the branch `sim647-part5-similarity-by-step`, stacked on part 4; not
   merged. The real-data checks wait for Docker
   (`docs/audit/records/2026-12-08-sim647-part5-similarity-by-step-proof.md`).
8. **Part 6, `live/` and `api/`.** Step A moves the live service's reading and writing files
   to `ingest/` and `betting/`. Step B merges each pair of twins into one copy: the reader of
   a game's feed, the table that turns the league's status into ours, the writer of the game
   row and the writer of player rows. The proof needs no live game: the league serves a
   finished game's feed as it stood at any moment (`feed/live?timecode=`, checked 2026-12-05 on
   game 823570: 528 moments, status Live in the fifth inning). The old and the new code read
   the same moments of hundreds of finished games, and a script compares the rows. A row
   comparison on the first live game days follows as a check.
   Built 2026-12-08 on the branch `sim647-part6-live-and-api`, stacked on part 5; not merged.
   The twin merge is on its own branch, `sim647-part6-twins`, for the owner (SIM-692)
   (`docs/audit/records/2026-12-08-sim647-part6-live-and-api-proof.md`).
9. **Part 7, `validation/`.** Then the odds provider's mixins.
   Built 2026-12-08 on the branch `sim647-part7-validation`, stacked on part 6; not merged.
   SIM-618 is fixed there (`docs/audit/records/2026-12-08-sim647-part7-validation-proof.md`).

### 10.6 The owner's decisions of 2026-12-05

8. **One `simulation/` folder.** `runs/` and `outputs/` fold into it (decision 1 keeps flat
   folders for every other step).
9. **Plain functions; fewer classes.** Rule 7 as amended; the class plan of section 10.3.
10. **The simulator keeps two classes, each whole in one file.** The owner accepts a file of
    3,400 lines.
11. **One thin-sample function for every profile type** (section 10.4).
12. **The live service is a trigger only, and its twins merge** in part 6.
13. **`scripts/probes/` is deleted.** Git history keeps each probe. 23 of its 27 files are
    gone (master 1834b4b). Four stay by the owner's decision of 2026-12-05, because open
    tickets name three of them as tools:
    `manager_probe.py` and `fatigue_probe.py` (the weight fit's 35-minute screen, SIM-548; the
    manager follow-ons, SIM-547), `steal_weight_volume_probe.py` (the reference fit of the
    steal balance weight, SIM-556), and `fatigue_kernel_scan.py`, which the first two load.
14. **The findings of the 2 December mapping are filed.** Five new rows: the two fly-ball
    rules (SIM-660, P2), the pools' transaction (SIM-661), the broken backup set (SIM-662),
    the manifest path (SIM-663) and the copy routine (SIM-664). The sixth finding, two export
    reads paired by row number, is the same code and the same fix as the export-order tickets
    (SIM-635, SIM-636); those rows now state the pairing risk.
15. **The order of section 10.5.**
