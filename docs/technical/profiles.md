# Player profiles

The `profiles/` folder builds each player's season profile into the DuckDB `derived.*`
tables. A profile is the set of numbers that a similarity engine compares. The folder is
the second step of the program. The step before loads the real games into Postgres
`raw.*` ([Data ingestion](ingest.md)). The steps after read the profiles: the similarity
engines ([Similarity engines](similarity.md)) and the nightly bundle build
([The bundle](bundle.md)). The folder's recipe also builds the pools of real plays. The
pools have their own page ([Play pools](pools.md)). The nightly rebuild runs the command
`python -m profiles.build_profiles --seasons <year>`. The table layouts are on the
[database page](database.md#profiles-derived).

## The steps, and the file of each

`profiles/__init__.py` lists the files by step. The recipe, `build_all` in
`build_profiles.py`, calls the steps in the order of the rows below. Steps 8 and 9 run
inside each builder. A shared row names a file that several steps use.

| Step | What it does | File |
|---|---|---|
| The run | Opens the connection and runs the recipe. Then the command runs the league averages. | [`build_profiles.py`](#profilesbuild_profilespy) |
| Open | Opens the DuckDB file and attaches Postgres read-only. Applies the schema to a new file. | [`connection.py`](#profilesconnectionpy) |
| 1. Refuse | Refuses a build that would leave a profile table at two cutoffs. | [`keep_one_cutoff.py`](#profileskeep_one_cutoffpy) (`refuse_a_mixed_cutoff`) |
| 2. Clear | On a full rebuild, deletes the run's seasons from every season-keyed table. | [`clear_seasons.py`](#profilesclear_seasonspy) |
| 3. Build | The park factors, the pitchers, the batters, the runners with the two steal tables, and the managers. | [`build_park_factors.py`](#profilesbuild_park_factorspy), [`build_pitcher_profiles.py`](#profilesbuild_pitcher_profilespy), [`build_batter_profiles.py`](#profilesbuild_batter_profilespy), [`build_running_game_profiles.py`](#profilesbuild_running_game_profilespy), [`build_manager_profiles.py`](#profilesbuild_manager_profilespy) |
| 3, shared | The source readers that several builders share: the pickoffs and the Savant season shift. | [`read_sources.py`](#profilesread_sourcespy) |
| 4. Fit | Each pitcher's arsenal mixture, inside the pitcher step. Then the run-expectancy matrix. | [`fit_arsenals.py`](#profilesfit_arsenalspy), [`build_run_expectancy.py`](#profilesbuild_run_expectancypy) |
| 5. Score | Scores each catcher pitch and each fielding play. Each function writes one temp table. | [`score_catcher_pitches.py`](#profilesscore_catcher_pitchespy), [`fit_play_models.py`](#profilesfit_play_modelspy), [`score_fielder_plays.py`](#profilesscore_fielder_playspy) |
| 5 and 6, shared | The field geometry and the logistic fit; the temp-table writer and the placeholders. | [`field_geometry.py`](#profilesfield_geometrypy), [`write_temp_tables.py`](#profileswrite_temp_tablespy) |
| 6. Aggregate | Adds up the temp tables into the fielder rows, then the catcher rows. | [`aggregate_fielder_seasons.py`](#profilesaggregate_fielder_seasonspy), [`aggregate_catcher_seasons.py`](#profilesaggregate_catcher_seasonspy) |
| 7. Fill | The uncaught third strike of the catcher rows. | [`fill_late_columns.py`](#profilesfill_late_columnspy) (`compute_catcher_uncaught_k3`) |
| The pools | The pitch, batted-ball, stolen-base, steal-opportunity and advancement pools. | [`pools/`](../../pools/) ([Play pools](pools.md)) |
| 7. Fill | The outfield arm block of the fielder rows. It reads the advancement pool, so it follows the pools. | [`fill_late_columns.py`](#profilesfill_late_columnspy) (`fill_outfield_arm_block`) |
| The intentional-walk rates | A pool step over the pool window ([Play pools](pools.md)). | [`pools/build_ibb_rates.py`](../../pools/build_ibb_rates.py) |
| 3. Build, last | The game state before each plate appearance. | [`build_at_bat_situations.py`](#profilesbuild_at_bat_situationspy) |
| 8. Stamp | Inside each builder of a stamped table, after its insert. | [`keep_one_cutoff.py`](#profileskeep_one_cutoffpy) (`stamp_one_cutoff`) |
| 9. Check | Inside each builder, at its end: no source row after the cutoff. | [`check_leakage.py`](#profilescheck_leakagepy) |
| 10. Average | The league-average rows. The command runs this step after the recipe. | [`compute_league_averages.py`](#profilescompute_league_averagespy) |
| Shared | The SQL fragments; the sample floors, the priors and the column orders; the thin-sample rule. | [`sql.py`](#profilessqlpy), [`constants.py`](#profilesconstantspy), [`shrink_to_league.py`](#profilesshrink_to_leaguepy) |

## The terms

| Term | Meaning |
|---|---|
| **Profile** | One row per player, manager or venue per season in a `derived.*` table. A similarity engine compares two players through it. |
| **The recipe** | `build_all` in `build_profiles.py`. It calls every step, in order, on one open connection. |
| **Cutoff** (`asof_date`) | The date a row's data runs through. The nightly build stamps today. A cutoff build stamps its `--asof` date. |
| **Cutoff build** | A build with `--asof <date>`, for a backtest: a simulation of a past game. Every dated source stops at the cutoff. |
| **Stamped table** | A profile table that carries `asof_date`. Eight tables carry it (`STAMPED_TABLES`). |
| **The one-cutoff rule** | Every engine refuses a stamped table whose rows carry two cutoffs. |
| **Survivor** | A row of a season that the run does not rebuild. The one-cutoff guard decides whether a survivor may take the new stamp. |
| **The Savant season shift** | A Savant board with no date joins by season. On a cutoff build, the cutoff's own season joins the prior season's row. Its own row holds later games. |
| **The thin-sample rule** | A blend of a player's own rate with the league's rate, by sample size: `(own × n + league × prior) / (n + prior)`. The prior is the sample at which the two weigh the same. Its textbook name is empirical-Bayes shrinkage: the league rate comes from the same data. |
| **League-average row** | One JSON profile per entity type and season in `derived.league_averages`. An engine pulls a thin profile toward it. |
| **Sample floor** (`below_minimum_sample`) | TRUE when a profile's sample is under its floor in `constants.py`. The engines then fall back to the league-average row. |
| **Temp table** | A `_tmp_*` table that one scoring step writes. One aggregate reads it and drops it. It is a plain table in the DuckDB file, not a DuckDB TEMP table. |
| **Placeholder table** | An empty `CREATE TABLE IF NOT EXISTS` stand-in for a temp table. A scoring step writes no table on a small sample; the placeholder keeps the aggregate's join working. |
| **Logistic fit** | A fit of a yes-or-no outcome to a probability between 0 and 1. A catch and a called strike are two such outcomes. |
| **Leakage check** | A check, at the end of a builder, that no source row carries a date after the cutoff. The checks cannot fail today (see [`check_leakage.py`](#profilescheck_leakagepy)). |
| **Run expectancy** | The average runs from one state of outs and bases to the end of the half-inning. Three out counts times eight base states give 24 states. |
| **Positional insert** | An `INSERT` with no column list. DuckDB matches the `SELECT` to the table by position, so the column order matters. |
| **Outs above average (OAA)** | The outs a fielder makes beyond what an average fielder makes on the same chances. |

## How it fits together

### Who runs the build

| Caller | What it runs |
|---|---|
| The `nightly-rebuild` job at 08:00 UTC ([`deploy/ofelia/config.ini`](../../deploy/ofelia/config.ini)) | [`operations/jobs/nightly_rebuild.sh`](../../operations/jobs/nightly_rebuild.sh) in the `jobs` container. The script waits for the finals load. Then it runs `python -m profiles.build_profiles --seasons <UTC year>`, then the bundle build. `with_retry.sh` gives the job up to three attempts after a crash. |
| `make profile-computor` | The same command with no flags: the current season. |
| A full recompute, by hand ([WORKFLOW.md](../../WORKFLOW.md)) | `--seasons 2017 … 2026 --full-rebuild`. Then check `sim.pool_build_metadata.builder_version`, rebuild the bundle and refit the calibration. |
| The bullpen load ([`ingest/bullpens/compute_workload.py`](../../ingest/bullpens/compute_workload.py), `_load_workload_records`) | `open_connection` only. It borrows the build's connection for `compute_bullpen_workload`, then closes it. |

The operations page describes the nightly jobs and their marks ([Operations](operations.md)).

### One run

1. `run` opens the connection (`open_connection`) and hands it to the recipe. It closes
   the connection, after an error too.
2. The recipe checks all eight stamped tables at the cutoff: the `--asof` date, else
   today. A refusal stops the run before any write. A refused run never waits an hour
   behind the arsenal fit.
3. With `--full-rebuild`, `delete_seasons` deletes the run's seasons from fourteen
   `derived.*` tables.
4. The step-3 builders write their profiles. The pitcher step runs the arsenal fit, the
   slowest step.
5. `build_run_expectancy_matrix` builds the matrix and returns it. The recipe hands it to
   the double-play step.
6. The scoring steps write their temp tables. The two aggregates read the tables and drop
   them.
7. `compute_catcher_uncaught_k3` updates the catcher rows.
8. The five pools build ([Play pools](pools.md)). A pool rebuilds only the seasons whose
   source changed, except on a full rebuild.
9. `fill_outfield_arm_block` updates the fielder rows from the advancement pool.
10. `build_ibb_rates`, then `build_at_bat_situations`, run last.
11. `main` opens a second connection, with no Postgres attached. It runs
    `compute_league_averages` over the same seasons, unless you pass
    `--skip-league-averages`.

### A cutoff build (`--asof`)

A backtest simulates a past game, so its profiles must hold nothing recorded after that
day. `--asof <date>` makes a cutoff build:

- Each dated builder keeps `raw.pitches` and `raw.play_events` to `game_date` on or
  before the cutoff (`sql_date_cutoff`).
- The batter's swing sources keep the rows on or before the cutoff. The per-pitch
  tracking uses its pitch's date. The bat-tracking, swing-path and stance boards use
  their own `asof_date`.
- The Savant boards with no date take the Savant season shift. The runner boards are
  sprint speed, baserunning and basestealing. The pitcher board is the pitcher running
  game. The defence boards are pop time, catcher throwing, arm strength, outs above
  average and the outfield jump.
- Each stamped builder first deletes the run's seasons and every later season. So a
  season that had not started at the cutoff leaves the table.
- Every stamped table ends stamped at the cutoff.
- The run-expectancy matrix stays in memory. The table's key is the season range, so a
  write would replace the live rows of that range.
- The arm block reads the advancement pool up to the cutoff date.
- Four parts take no cutoff: the park factors, the plate-appearance situations, the pools
  ([Play pools](pools.md)) and the league averages. The park factors are a defect: hold
  them to the cutoff (SIM-654).

Run a cutoff build on a copy of the DuckDB file (`--duckdb-path`). The build deletes every
season after the cutoff's year from the stamped tables. The nightly build does not restore
them: it rebuilds the current season only. Its guard then refuses the cutoff's season,
which carries a stamp from inside that season.

### Change the code safely

**The order rules.** The recipe carries data from step to step. Keep these orders.

| Rule | Why | Guarded by |
|---|---|---|
| The recipe checks every stamped table before `delete_seasons` and before the first builder. | A refused run writes nothing. | `test_build_all_checks_every_table_before_any_section_writes` ([test_one_cutoff_per_table.py](../../tests/unit/profiles/test_one_cutoff_per_table.py)) |
| Each stamped builder calls `refuse_a_mixed_cutoff` before its first delete or insert. It calls `stamp_one_cutoff` after its insert. | A refusal leaves the table unchanged. The stamp leaves one cutoff. | `test_the_check_runs_before_the_first_write_in_every_builder` and `test_every_builder_checks_before_writing_and_stamps_the_whole_table` (the same file) |
| The run-expectancy matrix comes before the double-play step. | `compute_dp_metrics` reads the matrix for `dp_run_value`. | `test_build_all_hands_the_run_expectancy_matrix_to_the_double_play_step` ([test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py)) |
| The runner profiles come before the double-play step and the pools. The catcher aggregate comes before the pools. | The double-play step reads its runner speeds from `derived.baserunner_season_metrics`. The stolen-base pool reads the runner rows and the catcher rows ([`pools/build_stolen_base_pool.py`](../../pools/build_stolen_base_pool.py)). | No test holds this order. |
| Each scoring step comes before its aggregate. The catcher aggregate comes before `compute_catcher_uncaught_k3`. | An aggregate reads the temp tables. The uncaught-third-strike step updates the catcher rows. | No test holds this order. |
| The fielder aggregate, then the advancement pool, then the arm block. | The arm block updates the fielder rows from the advancement pool. | `test_the_fill_runs_after_the_pools_in_run` ([test_outfield_arm_block.py](../../tests/unit/profiles/test_outfield_arm_block.py)); `test_fielder_asof_is_threaded_from_run` ([test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)) |
| The pitch pool comes before the intentional-walk rates. | The rates read the pitch pool's newest seasons. | `test_the_nightly_builds_the_rates_after_the_pitch_pool` ([test_ibb_rates.py](../../tests/unit/pools/test_ibb_rates.py)) |
| The league averages come after the recipe. | They read the profile tables as they stand. | No test holds the order. `test_main_runs_the_league_average_pass_on_the_duckdb_file_and_closes_it` checks that `main` runs both ([test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py)). |

**The traps.**

- **The positional inserts.** Six inserts carry no column list. `ALTER TABLE ... ADD
  COLUMN` appends a column at the table's end. So a new column goes last in the table and
  last in the `SELECT`, in the same order.
  - The batter insert ends with the physical block, in `PHYSICAL_COLUMN_ORDER`, then
    `asof_date`. [test_batter_physical_features.py](../../tests/unit/profiles/test_batter_physical_features.py)
    holds the migration and the schema file to that order.
  - The runner insert ends with `asof_date`, then `XB_COLUMN_ORDER`.
    [test_lead_distance.py](../../tests/unit/similarity/test_lead_distance.py) holds the table's tail
    and the `SELECT` to `BASERUNNER_TAIL_COLUMNS`.
  - The fielder insert ends with `sprint_speed`, `asof_date`, then
    `OAA_JUMP_COLUMN_ORDER`.
    [test_fielder_oaa_jump_profile.py](../../tests/unit/profiles/test_fielder_oaa_jump_profile.py)
    holds the table's tail and the `SELECT` to `FIELDER_TAIL_COLUMNS`.
  - The park factors, the arsenal components and the league averages also insert by
    position. The component insert is `SELECT * FROM comp_df`. So the key order of each
    component row in `_fit_gmm_for_pitcher` must follow the table's columns.
- **The one-cutoff rule.** A partial recompute must include the season in progress. Two
  tests read the builders' source for the exact call text:
  `refuse_a_mixed_cutoff(conn, "<table>", seasons, asof_date)` and
  `stamp_one_cutoff(conn, "<table>", asof_sql)`. A new stamped table goes on
  `STAMPED_TABLES`. `test_the_stamped_table_list_matches_the_schema` holds the list to
  the schema file.
- **The pools' transaction (SIM-661).** Each pool builder deletes and inserts its seasons
  in one transaction of its own ([`pools/replace_pool_rows.py`](../../pools/replace_pool_rows.py)).
  DuckDB refuses a nested `BEGIN`, so never call the recipe inside a transaction. The
  profile steps open no transaction: each statement commits on its own. A failed insert
  after a builder's delete leaves that table without the run's seasons until a rerun.
  [test_replace_pool_rows.py](../../tests/unit/pools/test_replace_pool_rows.py) guards the
  pools' transaction.
- **The recipe's source text.** Several tests read the recipe's source and look for each
  call as written, such as `compute_dp_metrics(conn, seasons, asof=asof,`. A change to a
  call's arguments needs the same change in those tests. The tests also patch each step
  on `profiles.build_profiles`, by the name the recipe imports.
- **The season delete's list.** A new season-keyed `derived.*` table goes on the list in
  `delete_seasons`.
  [test_delete_seasons_coverage.py](../../tests/unit/profiles/test_delete_seasons_coverage.py)
  reads that list from the source, with a regular expression on the function's signature.
- **The temp tables.** A scoring step that skips on a small sample does not drop an older
  table. So a temp table left by a crashed run reaches the aggregate. A placeholder must
  name the columns its scoring step writes.
  [test_fielder_placeholder_schema.py](../../tests/unit/profiles/test_fielder_placeholder_schema.py)
  holds the fielder placeholders to that rule.
- **The working directory.** `apply_schema` reads `db/schemas/02_duckdb_schema.sql` from
  the working directory, so run the command from the repository root.

**Docker.** [docker-compose.yml](../../docker-compose.yml) mounts `./profiles` into the
`app`, `live` and `jobs` services, and the image copies it too. An edit reaches those
containers without an image rebuild. A scheduled job runs the mounted copy at its next
start.

---

## The run

### `profiles/__init__.py`

[Source](../../profiles/__init__.py) · 38 lines · Tests: none

The package docstring only: the files by step, the shared files, and the steps before and
after. Import every name from its own module.

### `profiles/build_profiles.py`

[Source](../../profiles/build_profiles.py) · 276 lines · Tests: [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_one_cutoff_per_table.py](../../tests/unit/profiles/test_one_cutoff_per_table.py), [test_outfield_arm_block.py](../../tests/unit/profiles/test_outfield_arm_block.py), [test_point_in_time_pitcher_manager.py](../../tests/unit/profiles/test_point_in_time_pitcher_manager.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py), [test_ibb_rates.py](../../tests/unit/pools/test_ibb_rates.py)

The run: the connection, the recipe and the command. Every step is a plain function that
takes the connection.

| Function | What it does | Called by |
|---|---|---|
| `main` | The command. It reads `--seasons`, `--full-rebuild`, `--asof`, `--dsn`, `--duckdb-path` and `--skip-league-averages`. It calls `run`, then `compute_league_averages` on a new connection. It exits 2 with no Postgres address. | `python -m profiles.build_profiles`: the nightly rebuild, `make profile-computor` |
| `run` | Opens the connection, calls `build_all` and closes the connection in a `finally`. `seasons` defaults to the current year. | `main` |
| `build_all` | The recipe: every step, in the order of [the table above](#the-steps-and-the-file-of-each). `full_rebuild` deletes the seasons first and rebuilds every pool in full. `asof` makes a cutoff build. | `run` |

**Settings:** `BASEBALL_DB_DSN` (required; `--dsn` overrides it). `BASEBALL_DUCKDB_PATH`
(default `/data/baseball_sim.duckdb`; `--duckdb-path` overrides it).

**Watch out:** the bullpen workload is not a step here. The bullpen load computes it
against the live roster ([Data ingestion](ingest.md#ingestbullpenscompute_workloadpy)).
`--full-rebuild` deletes no pool row itself: each pool builder replaces all the run's
seasons.

### `profiles/connection.py`

[Source](../../profiles/connection.py) · 53 lines · Tests: [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py)

The build's one connection: the DuckDB file, with Postgres attached read-only as `pg`.

| Function | What it does | Called by |
|---|---|---|
| `open_connection` | Opens the DuckDB file, creating it when absent. Attaches Postgres read-only (`db.dsn.attach_pg`). Applies the schema. The caller closes the connection. | `build_profiles.run`; `ingest/bullpens/compute_workload.py` (`_load_workload_records`) |
| `apply_schema` | Runs `db/schemas/02_duckdb_schema.sql` when `derived.pitcher_season_metrics` is not readable. Every statement there is `CREATE ... IF NOT EXISTS`. Without the file, it creates the two schemas only and logs a warning. | `open_connection` |

---

## Steps 1 and 2: refuse and clear

### `profiles/keep_one_cutoff.py`

[Source](../../profiles/keep_one_cutoff.py) · 147 lines · Tests: [test_one_cutoff_per_table.py](../../tests/unit/profiles/test_one_cutoff_per_table.py)

Steps 1 and 8: the one-cutoff guard, and the stamp.

| Function | What it does | Called by |
|---|---|---|
| `STAMPED_TABLES` | The eight tables that carry `asof_date`: the pitcher, batter, baserunner, runner-steal, pitcher-steal, manager, fielder and catcher tables. | `build_all`; the test holds it equal to the tables that declare the column |
| `refuse_a_mixed_cutoff` | Raises `RuntimeError` when a rebuild would leave the table at two cutoffs. It reads the survivors of the seasons up to the cutoff's year. The rules for a survivor follow this table. An empty season list passes. | `build_all`; each stamped builder, before its first write |
| `_season_last_game_date` | The date of a season's last game in `raw.pitches`, or None when the source cannot answer. | `refuse_a_mixed_cutoff` |
| `stamp_one_cutoff` | Stamps every row of the table at the build's cutoff, survivors included. | each stamped builder, after its insert |

The guard's rules for a survivor:

- a survivor stamped at the new cutoff passes;
- a survivor of the cutoff's own season fails: add that season to the run;
- a survivor of an earlier season passes when it has no stamp, or a stamp after its season;
- a survivor stamped inside its own season passes only when the stamp is on or after its
  last game; else it fails as a truncated build;
- a survivor stamped before its season began fails.

**Watch out:** a table with no `asof_date` column makes the guard raise. The message
names DuckDB migrations 0026 to 0028.

### `profiles/clear_seasons.py`

[Source](../../profiles/clear_seasons.py) · 161 lines · Tests: [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_profile_index_recreate.py](../../tests/unit/profiles/test_profile_index_recreate.py), [test_delete_seasons_coverage.py](../../tests/unit/profiles/test_delete_seasons_coverage.py)

Step 2: the deletes of the seasons a build rewrites.

| Function | What it does | Called by |
|---|---|---|
| `delete_seasons` | The full rebuild's delete: the run's seasons from fourteen named `derived.*` tables, children before parents. It drops the secondary indexes first, because a large delete on an indexed table is slow. It recreates them in a `finally`, and logs an ERROR for each index that is missing after. | `build_all`, with `full_rebuild` |
| `delete_season_rows` | Deletes the run's seasons from one table. On a cutoff build it also deletes every later season. | On every build: the fielder and catcher aggregates and the arsenal components. On a cutoff build: the pitcher, batter, runner, runner-steal, pitcher-steal and manager builders. |
| `_recreate_indexes` | Recreates each dropped index: `DROP INDEX IF EXISTS`, then `CREATE ... IF NOT EXISTS`. It checks each one in `duckdb_indexes()` and returns the names that failed. | `delete_seasons` |
| `ensure_index_if_not_exists` | Adds `IF NOT EXISTS` to a `CREATE [UNIQUE] INDEX` statement. Any other statement comes back unchanged. | `_recreate_indexes` |

**Watch out:** `delete_seasons` leaves out two kinds of table on purpose. The
run-expectancy matrix is keyed by a season range, not a season. Each pool's build deletes
its own seasons. The list also clears the three per-play detail tables
(`derived.outfield_play_detail`, `derived.infield_play_detail`, `derived.dp_play_detail`),
which no code writes.

---

## Step 3: build the profiles

### `profiles/build_park_factors.py`

[Source](../../profiles/build_park_factors.py) · 244 lines · Tests: [test_park_factors.py](../../tests/unit/profiles/test_park_factors.py)

`derived.park_factors`. A factor is a venue's rate of an event over the league's rate, so
1.0 is neutral.

| Function | What it does | Called by |
|---|---|---|
| `compute_park_factors` | One row per venue, season and event type: HR, 1B, 2B, 3B, BB, K, GB, FB and R (runs). `regressed_factor` pulls the overall factor toward 1.0 by the thin-sample rule, with the prior `PARK_PRIOR_PA` (2,000 plate appearances). `factor_vs_l` and `factor_vs_r` split on the batter's side (`stand`), unshrunk. A factor with no events reads 1.0. | `build_all` |

The readers take the `R` row's `regressed_factor`: the simulator
(`simulation/setup/build_game_inputs.py`, `simulation/make_workers.py`), the situation engine
and the bundle's reference tables.

**Watch out:** the park factors ignore the cutoff, a defect: hold them to the cutoff
(SIM-654). `compute_park_factors` takes no `asof`, filters no date and deletes no later
season. A cutoff build writes the season in progress from every game, the later games
included. It also keeps the later seasons' rows. The table has no `asof_date`, so the
one-cutoff guard does not see it. A walk here is `events = 'walk'`: the walk rates leave
out intentional walks (the intentional-walk decision, SIM-504). The insert is positional.

### `profiles/build_pitcher_profiles.py`

[Source](../../profiles/build_pitcher_profiles.py) · 335 lines · Tests: [test_arsenal_fit_reproducible.py](../../tests/unit/profiles/test_arsenal_fit_reproducible.py), [test_point_in_time_pitcher_manager.py](../../tests/unit/profiles/test_point_in_time_pitcher_manager.py), [test_one_cutoff_per_table.py](../../tests/unit/profiles/test_one_cutoff_per_table.py)

`derived.pitcher_season_metrics` and `derived.pitcher_gmm_components`, in two passes.

| Function | What it does | Called by |
|---|---|---|
| `compute_pitcher_profiles` | Pass 1 (SQL): the walk, strikeout, zone, chase, take, whiff and called-strike-plus-whiff rates. It also computes the batted-ball mix and five result statistics. Two are ERA (earned runs per nine innings) and FIP (fielding-independent pitching). xFIP is FIP with a league home-run rate on fly balls. The last two are home runs per nine and WHIP (walks and hits per inning). The innings count adds the pickoff outs. Pass 2: the arsenal fit of each pitcher-season at or above the floor of 200 pitches, in a process pool ([`fit_arsenals.py`](#profilesfit_arsenalspy)). Then the stamp and the leakage check. | `build_all` |

**Watch out:** two pitch-code lists here differ from the shared code sets, a defect (read
the shared sets, SIM-652). The chase rate's swing list leaves out the pitchout codes Q and
R, which `SQL_SWING` counts. The called-strike-plus-whiff rate (`csw_rate`) leaves out Q,
which `sql_csw` counts. Pass 2 reads each season's pitches in key order (game, at-bat,
pitch): the seeded fit depends on the row order. FIP and xFIP use one league constant for
every season (`FIP_CONSTANT` 3.17; xFIP's home runs per fly ball, 0.105). The step deletes
the run's component rows on every build, and its own rows on a cutoff build only.

### `profiles/build_batter_profiles.py`

[Source](../../profiles/build_batter_profiles.py) · 446 lines · Tests: [test_point_in_time_batter.py](../../tests/unit/profiles/test_point_in_time_batter.py), [test_profile_code_sets.py](../../tests/unit/profiles/test_profile_code_sets.py), [test_batter_physical_features.py](../../tests/unit/profiles/test_batter_physical_features.py), [test_one_cutoff_per_table.py](../../tests/unit/profiles/test_one_cutoff_per_table.py)

`derived.batter_season_metrics`: one row per batter-season, with a split against each
pitcher hand.

| Function | What it does | Called by |
|---|---|---|
| `compute_batter_profiles` | The plate-discipline, whiff, contact, walk and strikeout rates. The batted-ball mix, the pull and opposite-field rates, the exit velocity, and the hard-hit and barrel rates. Then the physical block: six swing measurements and four stance measurements, each overall and per pitcher hand. Every source stops at the build's date, the nightly build included. | `build_all` |

The swing measurements come from the per-pitch tracking (`raw.savant_pitch_tracking`)
when it saw at least 80% of the leaderboard's swings. Otherwise they come from the
`raw.savant_bat_tracking` and `raw.savant_swing_path` boards. A competitive swing has a
bat speed of 62 mph or more. A switch hitter's stance crosses over: against a
left-handed pitcher he bats right-handed.

**Watch out:** the contact rate counts only D, E, F and X as contact. That is a defect
(read the shared sets, SIM-652). Foul tips (T), foul bunts (L, O) and foul pitchouts (R) count as
swings, not as contact. Each one lowers the rate as a miss does, in all three places. The
insert is positional: the physical block comes in `PHYSICAL_COLUMN_ORDER`, then
`asof_date` ([`sql.py`](#profilessqlpy)). The step deletes rows on a cutoff build only; a
nightly build replaces rows by key.

### `profiles/build_running_game_profiles.py`

[Source](../../profiles/build_running_game_profiles.py) · 605 lines · Tests: [test_lead_distance.py](../../tests/unit/similarity/test_lead_distance.py), [test_steal_labels.py](../../tests/unit/profiles/test_steal_labels.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py), [test_point_in_time_pitcher_manager.py](../../tests/unit/profiles/test_point_in_time_pitcher_manager.py), [test_one_cutoff_per_table.py](../../tests/unit/profiles/test_one_cutoff_per_table.py)

Three tables: the runner's season profile and the two tables of the steal engines.

| Function | What it does | Called by |
|---|---|---|
| `compute_baserunner_profiles` | `derived.baserunner_season_metrics`: the attempt and success rates in four extra-base situations, the steal rates and the sprint speed. Then Savant's four extra-base columns. Two situations follow a single: first to third, and second to home. The others are first to home on a double, and third to home on a fly. | `build_all` |
| `build_baserunner_steal_metrics` | `derived.baserunner_steal_metrics`, the steal-runner engine's table: the attempts and successes per runner, his chances on first and on second, and Savant's lead in feet. Every runner with a chance gets a row. | `build_all` |
| `build_pitcher_steal_metrics` | `derived.pitcher_steal_metrics`, the pitcher-hold engine's table. It holds the steal attempts and steals he allows, and the caught-stealing rate. It also holds the pickoff and step-off rates and the lead he allows. | `build_all` |

**Watch out:** a double steal goes to the wrong runner, a defect (credit each runner,
SIM-651). In `build_baserunner_steal_metrics`, the `attempts` step gives the pitch to the
runner on first. It counts the play as his attempt from second: `is_2b_steal` is the
steal-of-third flag. The runner on second gets nothing. The step's comment says the lead
runner; the code credits the trailing one. In `compute_baserunner_profiles`, the
`sb_stats` step names the lead runner but reads the trailing runner's result. `stop_rate`
is exactly 1 minus the extra-base attempt rate. So the engine reads that rate twice (an
open owner decision, SIM-611). The season profile's insert is positional: `asof_date`,
then Savant's columns in `XB_COLUMN_ORDER` ([`constants.py`](#profilesconstantspy)). The
feed records step-offs only from 2023, so an earlier step-off rate is 0.

### `profiles/build_manager_profiles.py`

[Source](../../profiles/build_manager_profiles.py) · 380 lines · Tests: [test_manager_usage_score.py](../../tests/unit/similarity/test_manager_usage_score.py), [test_manager_defensive_subs.py](../../tests/unit/profiles/test_manager_defensive_subs.py), [test_point_in_time_pitcher_manager.py](../../tests/unit/profiles/test_point_in_time_pitcher_manager.py), [test_one_cutoff_per_table.py](../../tests/unit/profiles/test_one_cutoff_per_table.py)

`derived.manager_season_metrics`: the manager engine's usage, aggression and platoon
tendencies. The batting manager owns the offensive calls. The fielding manager owns the
usage and the late defensive substitution.

| Function | What it does | Called by |
|---|---|---|
| `compute_manager_profiles` | Seven usage metrics, five aggression metrics and five platoon metrics. Six usage metrics come from the pitcher stints in `raw.pitches`. The seventh, `available_reliever_usage_rate`, divides the relievers used by those used plus the available arms held (`raw.game_bullpen_availability`). | `build_all` |
| `_SQL_FIELDING_MANAGER` | The fielding team's manager: the home manager in the top half, the away manager in the bottom. | `compute_manager_profiles` |
| `_SQL_HIGH_LEVERAGE`, `_SQL_LOW_LEVERAGE`, `_SQL_LI_BUCKET`, `_SQL_LI_LEVEL` | The leverage tests. A game within one run in the seventh inning or later is high. Four or more runs apart, or the fifth inning or earlier, is low. The bucket is a label; the level is 0, 1 or 2. | `compute_manager_profiles` |

**Watch out:** the hit-and-run and double-switch columns stay NULL: Statcast flags
neither. A manager-season with no availability rows reads NULL for the seventh usage
metric. The availability table takes no date filter of its own. It reaches the output
only through a join onto the cut pitcher stints.

### `profiles/read_sources.py`

[Source](../../profiles/read_sources.py) · 84 lines · Tests: [test_point_in_time_pitcher_manager.py](../../tests/unit/profiles/test_point_in_time_pitcher_manager.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)

A shared part of step 3: the source readers that several builders use. Each reader
returns SQL text. A builder puts the two `play_events` readers in its WITH clause as a
common table expression (CTE: a named subquery).

| Function | What it does | Called by |
|---|---|---|
| `play_events_outs_cte` | The pickoff outs per pitcher and season, from `raw.play_events`. A pickoff out lives in no pitch row. The relation is empty when the table is absent. | `compute_pitcher_profiles`, `build_pitcher_steal_metrics` |
| `play_events_disengagement_cte` | The pickoff throws and step-offs per pitcher and season, from `raw.play_events`. A pickoff error still counts as a throw. The relation is empty when the table is absent. | `build_pitcher_steal_metrics` |
| `savant_season_sql` | The SQL of the season an undated Savant board joins on: the Savant season shift. With no cutoff it returns the column as it is. | the three running-game builders, `compute_dp_metrics`, both aggregates |

---

## Step 4: fit

### `profiles/fit_arsenals.py`

[Source](../../profiles/fit_arsenals.py) · 348 lines · Tests: [test_gmm_batch_pipeline.py](../../tests/unit/profiles/test_gmm_batch_pipeline.py), [test_arsenal_fit_reproducible.py](../../tests/unit/profiles/test_arsenal_fit_reproducible.py), [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py)

The arsenal fit: one Gaussian mixture per pitcher-season. A Gaussian mixture (GMM) models
the pitches as a sum of bell-shaped clusters, roughly one per pitch type. The fit reads
eight features: velocity, induced vertical break, horizontal break, spin rate, spin axis,
the release point's x and z, and extension. The pitcher step calls it.

| Function | What it does | Called by |
|---|---|---|
| `GMM_FEATURE_NAMES`, `GMM_MIN_K`, `GMM_MAX_K`, `GMM_MIN_PITCHES_PER_K`, `GMM_IVB_CAP_SD` | The eight features; 2 to 7 components; at least 50 pitches per component; the induced vertical break capped at ±3 standard deviations. | this file; `GMM_FEATURE_NAMES` also `compute_pitcher_profiles` |
| `_fit_gmm_for_pitcher` | Standardizes the features and fits each component count. It keeps the lowest BIC (Bayesian information criterion: the fit's quality less a penalty per parameter). It returns the `gmm_model` JSON and one row per component. It returns None under 100 clean pitches, or when every fit fails. | `fit_gmm_batch` |
| `resolve_gmm_workers` | One worker per CPU core less one, at most one per task, at least 1. | `compute_pitcher_profiles` |
| `chunk_tasks` | Deals the tasks in turn into at most n chunks, so the chunks' run times balance. | `compute_pitcher_profiles` |
| `fit_gmm_batch` | Fits one chunk in one worker process. Each task carries a float32 array, not a DataFrame. | the process pool in `compute_pitcher_profiles` |
| `flush_gmm_results` | Three set-based statements: flag the failed fits `below_minimum_sample`, write `gmm_model`, insert the component rows. | `compute_pitcher_profiles` |
| `_label_component` | A display label from the component's speed and movement, such as "Sweeping Slider". No score reads it. | `_fit_gmm_for_pitcher` |

**Watch out:** the JSON stores the covariance in standardized units, where each feature's
variance is near 1. Never de-standardize it: the spin rate's entries grow about 14,000
times and swamp every similarity score. Two builds on different days differ in
`fit_diagnostics.fit_date`, so compare arsenals without it. A crashed worker chunk marks
every pitcher in it `below_minimum_sample`. The component insert is positional: the key
order of each component row follows the table's columns. The `jobs` container sets
`OPENBLAS_NUM_THREADS=1`, one numpy math thread per process. Without it the workers
compete for the cores, and the fit runs about four times slower.

### `profiles/build_run_expectancy.py`

[Source](../../profiles/build_run_expectancy.py) · 171 lines · Tests: [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)

The run-expectancy matrix, from the plate appearances of innings 1 to 8.

| Function | What it does | Called by |
|---|---|---|
| `build_run_expectancy_matrix` | Returns a dict of (outs, bases) to the average runs to the end of the half-inning. `bases` is a bitmask: bit 0 first, bit 1 second, bit 2 third. A live build replaces the rows of `derived.run_expectancy_matrix` under the key of the run's season range. A cutoff build writes nothing. | `build_all` |
| `RE24_APPROX` | Fixed run expectancies for ten states: the fallback when the built matrix lacks a state. | `compute_dp_metrics` |

**Watch out:** the nightly run builds the matrix from the current season alone, under the
key `<year>-<year>`. A half-inning's final score is the greater of two lower bounds: the
highest score seen, and the first score plus the runs on every pitch. Each bound misses
runs the other catches.

---

## Step 5: score

### `profiles/score_catcher_pitches.py`

[Source](../../profiles/score_catcher_pitches.py) · 483 lines · Tests: [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)

The catcher's three per-pitch scores, each into one temp table. Framing is the called
strikes a catcher gains beyond what the pitch location predicts. Blocking is the wild
pitches and passed balls he prevents.

| Function | What it does | Called by |
|---|---|---|
| `compute_catcher_framing` | A logistic fit of the called strike on the taken pitches. It reads the location, the distance outside the zone, the count and both hands. It sums each catcher's strikes above the fit, overall and in four regions. It adds the strike rates in the heart of the zone and in the shadow just outside it. Writes `_tmp_framing`. It skips below 1,000 taken pitches. | `build_all` |
| `compute_catcher_blocking` | A logistic fit of the wild pitch and passed ball, after Tom Tango's published method. The main input is the pitch's height at the catcher. The others are the bounce, two distances from the zone, the end speed and the two breaks. Writes `_tmp_blocking`. It skips below 1,000 pitches. | `build_all` |
| `compute_catcher_throwing` | The steal attempts faced and the caught-stealing rates by base. `steal_attempt_rate_against` divides the attempts of second and third by the steal chances. It is NULL below 100 chances. Writes `_tmp_catcher_throwing`. | `build_all` |

**Watch out:** the steal chances count a plate appearance once per base state. That is a
defect (count each plate appearance once, SIM-653). `catcher_pa_state` takes DISTINCT over the
plate appearance and its runners. A plate appearance whose runners move counts two or
more times. The comment above it says once.

### `profiles/fit_play_models.py`

[Source](../../profiles/fit_play_models.py) · 388 lines · Tests: [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)

The outfield catch model and the infield out model. Each function fits a logistic curve
and scores each play's outs above average: the out (1 or 0) minus the fit's probability.

| Function | What it does | Called by |
|---|---|---|
| `compute_outfield_catch_probability` | Statcast's method. The play goes to the outfielder whose average spot is nearest the ball. The speed needed divides his distance by the hang time plus 0.4 s. Going back adds 1 ft/s. A catch earns 1 − P; a miss costs P. Writes `_tmp_of_plays`. It skips below 500 plays read, or 200 plays kept. | `build_all` |
| `compute_infield_oaa` | The time-margin model: the batter-runner's time to first base minus the defense's time. The defense's time is the ball's travel, the exchange and the throw. A move away from first base costs time. Writes `_tmp_if_plays`. It reads `raw.sprint_speed`, and takes the Savant season shift in Python. It skips below 500 plays read, or 200 plays kept. | `build_all` |

**Watch out:** the outfield model leaves out home runs: no outfielder can catch one. A
catch is a play that retires the batter (`batter_retired`). The infield model counts a
play with at least one out (`play_outs`).

### `profiles/score_fielder_plays.py`

[Source](../../profiles/score_fielder_plays.py) · 489 lines · Tests: [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)

The other four fielding scores, each into one temp table.

| Function | What it does | Called by |
|---|---|---|
| `compute_dp_metrics` | Tom Tango's published double-play model, on ground balls with a runner on first only and fewer than two outs. It credits the fielder who fields the ball and the pivot. `dp_run_value` is the drop in run expectancy, from the matrix the recipe passes in (`re_matrix`). Writes `_tmp_dp_plays`. It skips below 200 chances read, or 100 kept. | `build_all` |
| `compute_bunt_defense` | The bunt fielding rates of the first and third basemen. Writes `_tmp_bunt_defense`. | `build_all` |
| `compute_first_base_scooping` | The first baseman's success on long throws: ground balls fielded at third base or shortstop. Writes `_tmp_1b_scoop`. | `build_all` |
| `compute_error_decomposition` | The fielding-error and throwing-error rates per fielder and position. Writes `_tmp_errors`. | `build_all` |

**Watch out:** the double-play model reads runner speed only from the runner table, a
defect (SIM-653). A batter with a Savant sprint speed but no row in
`derived.baserunner_season_metrics` gets the 27.0 ft/s default. The infield model reads
`raw.sprint_speed` directly. With no logistic fit, every chance reads the sample's
double-play rate.

### `profiles/field_geometry.py`

[Source](../../profiles/field_geometry.py) · 290 lines · Tests: [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_simulation_constants.py](../../tests/unit/simulation/test_simulation_constants.py)

A shared part of steps 5 and 6: the defensive constants and the field geometry. Positions
are in Statcast's hit coordinates (`hc_x`, `hc_y`); `hc_y` grows toward home plate.

| Function | What it does | Called by |
|---|---|---|
| `HC_SCALE`, `FIRST_BASE`, `SECOND_BASE`, `AVG_FIELDER_POS`, `AVG_THROW_VELO`, `INFIELD_EXCHANGE_TIME`, `OF_GOING_BACK_PENALTY_FPS`, `IF_AWAY_FROM_BAG_PENALTY_S`, `DEFAULT_SPRINT_SPEED_FPS` | 2.48 hit-coordinate units per foot; the bases; each position's average spot by batter side; the throw speeds; the 0.8 s exchange; the two penalties; the 27.0 ft/s default speed. | `fit_play_models.py`, `score_fielder_plays.py` |
| `RUNS_PER_OAA_INFIELD`, `RUNS_PER_OAA_OUTFIELD`, `RUNS_PER_BLOCK_SAVED`, `RUNS_PER_STRIKE_ABOVE_AVG` | The run values from `simulation/vocabulary.py`: 0.75, 0.90, 0.25 and 0.125. | `aggregate_fielder_seasons.py`, `score_catcher_pitches.py` |
| `GRAVITY_FPS2`, `ZONE_HALF_WIDTH` | Gravity in ft/s²; half the plate's width in feet. | `score_catcher_pitches.py`; `GRAVITY_FPS2` also `estimate_hang_time` |
| `hc_to_feet`, `euclidean_hc`, `throw_seconds` | A hit-coordinate distance in feet; the straight-line distance; a throw's time (999.0 for no speed). | the outfield, infield and double-play steps |
| `estimate_hang_time` | A batted ball's hang time: projectile motion with a drag correction, at least 0.5 s. | `compute_outfield_catch_probability` |
| `estimate_gb_travel_time` | A ground ball's time to a distance, slowed by the grass. None when the ball stops short. | `compute_infield_oaa`, `compute_dp_metrics` |
| `classify_direction_of` | The direction a fielder moves: glove side, arm side, charging or deep. | the outfield and infield steps |
| `nearest_position` | The position whose average spot is nearest the ball, and the distance. | the outfield and infield steps |
| `fit_logistic_model`, `predict_proba` | A logistic fit on standardized features, and its probabilities. None under 100 rows, or under 5 rows of either outcome. | the framing, blocking, outfield, infield and double-play steps |
| `quick_auc` | The AUC (area under the curve: how well a fit ranks the outcomes, 0.5 for a coin flip), for the log. | the outfield and infield steps |
| `sprint_speed_map` | Each player-season's sprint speed; a NULL reads 27.0 ft/s. | the infield and double-play steps |

**Watch out:** the run values are a settled design decision (CLAUDE.md §10). Change them
in [`simulation/vocabulary.py`](../../simulation/vocabulary.py), never here.

### `profiles/write_temp_tables.py`

[Source](../../profiles/write_temp_tables.py) · 37 lines · Tests: [test_write_temp_tables.py](../../tests/unit/profiles/test_write_temp_tables.py)

A shared part of steps 5 and 6: the temp-table writer and the placeholders.

| Function | What it does | Called by |
|---|---|---|
| `write_temp_table` | Replaces a temp table with the rows of a data frame: `DROP TABLE IF EXISTS`, then `CREATE TABLE ... AS`. | framing, blocking, the outfield, infield and double-play steps |
| `ensure_placeholder_tables` | Runs each placeholder `CREATE TABLE IF NOT EXISTS`. A failure logs a warning, and the run goes on. | both aggregates |

The catcher throwing, bunt, scoop and error steps write their tables with their own
`CREATE TABLE ... AS`.

---

## Step 6: aggregate

### `profiles/aggregate_fielder_seasons.py`

[Source](../../profiles/aggregate_fielder_seasons.py) · 458 lines · Tests: [test_fielder_placeholder_schema.py](../../tests/unit/profiles/test_fielder_placeholder_schema.py), [test_fielder_oaa_jump_profile.py](../../tests/unit/profiles/test_fielder_oaa_jump_profile.py), [test_outfield_arm_block.py](../../tests/unit/profiles/test_outfield_arm_block.py), [test_batter_physical_features.py](../../tests/unit/profiles/test_batter_physical_features.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py), [test_one_cutoff_per_table.py](../../tests/unit/profiles/test_one_cutoff_per_table.py)

`derived.fielder_season_metrics`: one row per player, position and season.

| Function | What it does | Called by |
|---|---|---|
| `aggregate_fielder_season_metrics` | Joins the six temp tables and four Savant boards: sprint speed, arm strength, outs above average and the outfield jump. The insert replaces nothing, so it deletes the run's seasons first. The arm columns go in NULL. Then the stamp and the leakage check. It drops the temp tables after. | `build_all` |
| `_ensure_fielder_temp_tables_exist`, `_FIELDER_PLACEHOLDER_DDL` | The six placeholder tables. | `aggregate_fielder_season_metrics` |
| `_SQL_IS_OF` | True on an outfield row. It picks the runs per out and keeps the jump columns to the outfield. | `aggregate_fielder_season_metrics` |

**Watch out:** `dp_success_rate` is NULL in every row, yet the fielder engine reads it (an
open owner decision, SIM-611). `dp_attempt_rate` holds the double plays turned per
chance, and `dp_attempts` is NULL. `innings_played` is the constant 0.0. A row exists
only for a player-position with a range play in `_tmp_of_plays` or `_tmp_if_plays`. The
insert is positional: `sprint_speed`, `asof_date`, then the six Savant columns in
`OAA_JUMP_COLUMN_ORDER` ([`constants.py`](#profilesconstantspy)). Savant's outs above
average join per position; the jump joins per player, on the outfield rows only. At a
cutoff, `savant_oaa_per_100` divides the prior season's outs by the prior season's
chances.

### `profiles/aggregate_catcher_seasons.py`

[Source](../../profiles/aggregate_catcher_seasons.py) · 219 lines · Tests: [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py), [test_one_cutoff_per_table.py](../../tests/unit/profiles/test_one_cutoff_per_table.py)

`derived.catcher_season_metrics`: framing, blocking and throwing by base.

| Function | What it does | Called by |
|---|---|---|
| `aggregate_catcher_season_metrics` | Joins the three temp tables (a full outer join) and the Savant pop-time and catcher-throwing boards. The insert replaces nothing, so it deletes the run's seasons first. Then the stamp. It drops the temp tables after. | `build_all` |
| `_CATCHER_PLACEHOLDER_DDL` | The three placeholder tables. | `aggregate_catcher_season_metrics` |

**Watch out:** the catcher's leakage check runs in `compute_catcher_uncaught_k3`, the
last catcher step. `pop_time_mean` reads Savant's pop time, else the catcher-throwing
board. With neither, it reads a proxy from the caught-stealing rate. `pop_time_std` is
the constant 0.08. The pickoff columns are NULL.

---

## Step 7: fill

### `profiles/fill_late_columns.py`

[Source](../../profiles/fill_late_columns.py) · 210 lines · Tests: [test_uncaught_strike_three.py](../../tests/unit/pools/test_uncaught_strike_three.py), [test_outfield_arm_block.py](../../tests/unit/profiles/test_outfield_arm_block.py), [test_batter_physical_features.py](../../tests/unit/profiles/test_batter_physical_features.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)

The columns a season aggregate cannot fill itself. Both functions update the rows an
aggregate wrote.

| Function | What it does | Called by |
|---|---|---|
| `compute_catcher_uncaught_k3` | Updates the catcher rows with the third strikes received, the uncaught ones and `uncaught_k3_rate_eb`. The rate leans toward the season's league rate by the thin-sample rule, with a prior of 2,000 third strikes (`_UNCAUGHT_K3_EB_PRIOR_N`). Then it runs the catcher leakage check. | `build_all`, after the catcher aggregate |
| `fill_outfield_arm_block` | Resets the seven arm columns of the run's seasons. Then it fills six from `sim.advancement_opportunity_pool`: the chances, holds and assists, the hold rate, the thrown-out rate and the prevention. The prevention compares the attempts against him with the pool's rate in the same season, decision, outs and position. Then it checks the pool for leakage. | `build_all`, after the pools |

**Watch out:** the uncaught third strike is a text match on the strikeout's description
(`des`): a wild pitch or a passed ball. With no advancement pool (a new database), the arm
block logs a warning and stays NULL. The next nightly build fills it. `of_arm_runs` stays
NULL: the model does not read it.

---

## Step 3, last: the plate-appearance situations

### `profiles/build_at_bat_situations.py`

[Source](../../profiles/build_at_bat_situations.py) · 88 lines · Tests: only the recipe's smoke run in [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py)

`derived.at_bat_situations`: the game state before each plate appearance. The situation
engine indexes the table.

| Function | What it does | Called by |
|---|---|---|
| `build_at_bat_situations` | One row per plate appearance of the run's seasons, at its first pitch: the inning, the outs, the bases and the score. It adds a leverage index, the product of four factors: the inning, the score margin, the runners and the outs. It adds the pitcher's pitches before the plate appearance and the batter's turn in the game. `INSERT OR REPLACE` on the key (game, at-bat) makes a rerun safe. | `build_all`, last |

**Watch out:** the step takes no cutoff. A cutoff build writes every plate appearance of
the run's seasons.

---

## Step 9: check

### `profiles/check_leakage.py`

[Source](../../profiles/check_leakage.py) · 196 lines · Tests: [test_point_in_time_batter.py](../../tests/unit/profiles/test_point_in_time_batter.py), [test_point_in_time_pitcher_manager.py](../../tests/unit/profiles/test_point_in_time_pitcher_manager.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)

Step 9: each builder's check that no source row is dated after the cutoff. The cutoff is
the build's `asof`, or today on a nightly build.

| Function | What it does | Called by |
|---|---|---|
| `check_leakage` | Raises `RuntimeError` when a query's newest date passes the cutoff. On a failed query, no rows, or a value that is not a date, it logs and returns. | `check_pitch_sources_leakage`, `assert_batter_profiles_have_no_leakage`, `fill_outfield_arm_block` |
| `check_pitch_sources_leakage` | Runs `check_leakage` on `raw.pitches`, and on `raw.play_events` when asked and present. | every `assert_*` function |
| `assert_pitcher_profiles_have_no_leakage` | `raw.pitches` and `raw.play_events`. | `compute_pitcher_profiles` |
| `assert_batter_profiles_have_no_leakage` | `raw.pitches` and the four Savant swing sources. | `compute_batter_profiles` |
| `assert_baserunner_profiles_have_no_leakage`, `assert_baserunner_steal_profiles_have_no_leakage` | `raw.pitches`. | `compute_baserunner_profiles`; `build_baserunner_steal_metrics` |
| `assert_pitcher_steal_profiles_have_no_leakage` | `raw.pitches` and `raw.play_events`. | `build_pitcher_steal_metrics` |
| `assert_manager_profiles_have_no_leakage` | `raw.pitches`. | `compute_manager_profiles` |
| `assert_fielder_profiles_have_no_leakage` | `raw.pitches`. | `aggregate_fielder_season_metrics` |
| `assert_catcher_profiles_have_no_leakage` | `raw.pitches`. | `compute_catcher_uncaught_k3` |

**Watch out:** the leakage checks cannot fail, a defect (make them able to fail,
SIM-655). Each check's query keeps only the rows on or before the cutoff. It then raises
when the newest row is after the cutoff, which never happens. The checks never read the
rows the builder's insert read. A check query that errors logs a warning and passes.

---

## Step 10: average

### `profiles/compute_league_averages.py`

[Source](../../profiles/compute_league_averages.py) · 230 lines · Tests: [test_league_average_profiles.py](../../tests/unit/profiles/test_league_average_profiles.py), [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_fielder_oaa_jump_profile.py](../../tests/unit/profiles/test_fielder_oaa_jump_profile.py), [test_outfield_arm_block.py](../../tests/unit/profiles/test_outfield_arm_block.py), [test_lead_distance.py](../../tests/unit/similarity/test_lead_distance.py)

`derived.league_averages`, the target the engines pull a thin profile toward.

| Function | What it does | Called by |
|---|---|---|
| `compute_league_averages` | Creates the table when it is absent (`LEAGUE_AVG_DDL`): the schema file does not declare it. Then it writes one JSON row per entity type and season. | `build_profiles.main` |
| `league_average_rows` | The rows to write: `pitcher`, `batter`, `fielder_<position>`, `baserunner`, `baserunner_steal`, `pitcher_steal`, `catcher` and `manager`. A key joins its row only when the table carries the column. A steal row joins only when its table exists. | `compute_league_averages` |
| `league_average_sql` | The `INSERT OR REPLACE` of one entity type: one row per season, over the profiles at or above the sample floor. | `compute_league_averages` |
| `_mean`, `_game_weighted_mean` | A plain mean; a mean weighted by each manager's games. | `league_average_rows` |
| `PITCHER_KEYS`, `BATTER_KEYS`, `FIELDER_KEYS`, `FIELDER_ARM_KEYS`, `FIELDER_SAVANT_KEYS`, `FIELDER_POSITIONS`, `BASERUNNER_KEYS`, `STEAL_RUNNER_KEYS`, `PITCHER_HOLD_KEYS`, `CATCHER_KEYS`, `MANAGER_KEYS` | The keys of each row. | `league_average_rows` |

The readers: the eight player and manager engines, and `simulation/setup/build_game_inputs.py`, which
reads the manager rows.

**Watch out:** the step takes no cutoff. It reads the profile tables as they stand, so
run it after the build it describes. The position loop asks for a `fielder_C` row, but
the fielder table holds no catcher, so no `fielder_C` row exists.
`--skip-league-averages` keeps the previous build's rows.

---

## The shared files

### `profiles/sql.py`

[Source](../../profiles/sql.py) · 366 lines · Tests: [test_profile_code_sets.py](../../tests/unit/profiles/test_profile_code_sets.py), [test_barrel_definition.py](../../tests/unit/profiles/test_barrel_definition.py), [test_batter_physical_features.py](../../tests/unit/profiles/test_batter_physical_features.py), [test_point_in_time_batter.py](../../tests/unit/profiles/test_point_in_time_batter.py), [test_profile_data_additions.py](../../tests/unit/profiles/test_profile_data_additions.py), [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_draw_conditioning.py](../../tests/unit/bundle/test_draw_conditioning.py), [test_foul_tip_strike_three.py](../../tests/unit/pools/test_foul_tip_strike_three.py), [test_hit_by_pitch.py](../../tests/unit/simulation/test_hit_by_pitch.py), [test_pitch_result_vocabulary.py](../../tests/unit/api/test_pitch_result_vocabulary.py)

The SQL fragments the profile and pool builds share. The pitch-result fragments render
from the code sets in [`db/statcast_codes.py`](../../db/statcast_codes.py).

| Function | What it does | Called by |
|---|---|---|
| `sql_seasons` | Seasons as the inside of a SQL `IN` list: `2025, 2026`. | every builder in `profiles/` and `pools/`; the `bundle/` exporters; `similarity/build_actor_scores.py`; the pool rebuild scripts |
| `sql_date_cutoff` | The `AND game_date <= DATE '...'` filter of a cutoff build; empty with no cutoff. | every dated builder; `read_sources.py` |
| `SQL_OUTCOME_TYPE` | The pitch pool's class of one pitch: hit by pitch, ball, called strike, swinging strike, foul or in play. A two-strike foul tip or foul bunt is a swinging strike (strike three). | `pools/build_pitch_pool.py`; `scripts/pitch_pool_rebuild/` |
| `SQL_WHIFF`, `SQL_SWING`, `SQL_IN_PLAY` | The whiff, swing and in-play row filters. | the pitcher and batter steps; `SQL_IN_PLAY` also `fit_play_models.py` and `score_fielder_plays.py` |
| `SQL_OUTS_RECORDED`, `SQL_FIELDING_OUT`, `SQL_BATTER_RETIRED` | The out labels, from `events`, never from `outs_on_pitch`. | `SQL_OUTS_RECORDED`: the pitcher step, `build_pitcher_steal_metrics`. The other two: `score_fielder_plays.py` |
| `SQL_PULL_SPRAY` | The spray angle flipped by `stand`, so a negative angle is the pull side for both hands. | `compute_batter_profiles` |
| `SWING_FEATURES`, `STANCE_FEATURES`, `PHYSICAL_COLUMN_ORDER`, `COMPETITIVE_BAT_SPEED_MIN` | The swing and stance features and their source columns; the physical block's column order; the 62 mph floor of a competitive swing. | the five generators below; `COMPETITIVE_BAT_SPEED_MIN` also `compute_batter_profiles`; `PHYSICAL_COLUMN_ORDER` only the tests |
| `sql_swing_pivot`, `sql_stance_pivot`, `sql_swing_select`, `sql_pitch_swing_agg`, `sql_stance_select` | The generated SQL of the physical block. | `compute_batter_profiles` |
| `barrel_case_sql`, `HARD_HIT_MIN_VELO` | Statcast's sliding barrel: 98 mph or more, with a launch-angle band from 26–30° that widens to 8–50°. A hard-hit ball is 95 mph or more. | `compute_batter_profiles` |
| `sql_credit_mask`, `PUTOUT_SLOTS`, `ASSIST_SLOTS` | A position bitmask of every fielder credited on a play. | `pools/build_batted_ball_pool.py` |
| `SQL_PITCHER_PITCH_COUNT`, `SQL_TIMES_THROUGH_ORDER` | The two fatigue columns, as window expressions over `raw.pitches`. | `pools/build_pitch_pool.py`; `SQL_PITCHER_PITCH_COUNT` also `build_at_bat_situations` |

**Watch out:** change a code set in `db/statcast_codes.py`, never a copy. Three lists
written inline in the pitcher and batter steps differ from the shared sets (SIM-652).
`SQL_OUTCOME_TYPE` has no `ELSE`: an unknown code yields NULL, and the NOT NULL column
refuses the insert. Its two-strike branch must come before its foul branch.

### `profiles/constants.py`

[Source](../../profiles/constants.py) · 69 lines · Tests: [test_player_profile_computor.py](../../tests/unit/profiles/test_player_profile_computor.py), [test_fielder_oaa_jump_profile.py](../../tests/unit/profiles/test_fielder_oaa_jump_profile.py), [test_outfield_arm_block.py](../../tests/unit/profiles/test_outfield_arm_block.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py), [test_lead_distance.py](../../tests/unit/similarity/test_lead_distance.py), [test_outfield_arm_model.py](../../tests/unit/similarity/test_outfield_arm_model.py), [test_fielder_oaa_jump_model.py](../../tests/unit/similarity/test_fielder_oaa_jump_model.py)

The sample floors, the priors and the column orders of two positional inserts.

| Function | What it does | Called by |
|---|---|---|
| `MIN_PITCHER_PITCHES` (200), `MIN_BATTER_PA` (100), `MIN_RUNNER_ADV_OPPS` (20), `MIN_RUNNER_SB_ATTEMPTS` (5), `MIN_FIELDER_PLAYS` (50), `MIN_CATCHER_SB_ATTEMPTS` (10), `MIN_MANAGER_GAMES` (50), `MIN_RUNNER_STEAL_ATTEMPTS` (10), `MIN_PITCHER_BASERUNNER_EVENTS` (30) | The sample floors behind each table's `below_minimum_sample`. | the builders |
| `PARK_PRIOR_PA` (2,000), `FIP_CONSTANT` (3.17) | The park factor's prior; the FIP constant. | `compute_park_factors`; `compute_pitcher_profiles` |
| `ARM_ALPHA_PRIOR_CHANCES` (50), `JUMP_ALPHA_PRIOR_PLAYS` (25) | The priors of the outfield arm and the outfield jump. | the tests; no builder reads them |
| `XB_COLUMN_ORDER` / `BASERUNNER_TAIL_COLUMNS`, `OAA_JUMP_COLUMN_ORDER` / `FIELDER_TAIL_COLUMNS` | The last columns of the runner and fielder tables, in order. | the tests |

**Watch out:** the builders write the two tails by hand in their `SELECT`. The tail
constants only feed the tests, so change both together. The fielder engine keeps its own
copies of the arm and jump priors
([`similarity/engines/fielder.py`](../../similarity/engines/fielder.py)).
[test_outfield_arm_model.py](../../tests/unit/similarity/test_outfield_arm_model.py) and
[test_fielder_oaa_jump_model.py](../../tests/unit/similarity/test_fielder_oaa_jump_model.py) hold the
copies equal.

### `profiles/shrink_to_league.py`

[Source](../../profiles/shrink_to_league.py) · 92 lines · Tests: [test_shrink_to_league.py](../../tests/unit/profiles/test_shrink_to_league.py)

The one copy of the thin-sample rule. A thin sample is a player-season with few plays.
The rule pulls its numbers toward the league average. The player's own value keeps the
share `n / (n + prior)`, and the league average takes the rest. Each caller passes its
own prior. The module has no state and reads no database.

The rule has two forms, and both give the same number. Each form keeps its own order of
arithmetic, because the last digit of a float depends on that order. A caller that holds
counts uses the count form, so its stored values keep their last digit.

| Function | What it does | Called by |
|---|---|---|
| `own_share(n, prior)` | The share of the result that the player's own value keeps: `n / (n + prior)`. | the eight profile engines of `similarity/engines/` (each profile's `eb_alpha`) |
| `shrink_to_league(own, league, n, prior)` | The rate form: `share × own + (1 − share) × league`, on one value or on arrays. A missing own value (NaN) takes the league value. A missing league value leaves the own value alone. When both are missing, the result is missing. | the eight profile engines |
| `shrink_counts_to_league(own_total, n, league, prior)` | The count form: `(own_total + prior × league) / (n + prior)`, where `own_total` is the own rate times `n`. | `bundle/export_catcher_receiving.py` (the called-strike rate and the got-away ratio) |
| `shrink_counts_to_league_sql(own_total, n, league, prior)` | The count form as a SQL expression, for a statement that shrinks inside DuckDB. The three expressions come from our own code, never from a request. | `compute_park_factors` (`regressed_factor`), `compute_catcher_uncaught_k3` (`uncaught_k3_rate_eb`) |

Two blends in the code are not this rule, because they do not pull toward a league
average: the fence line toward a park's published distance, and the win probability
toward 0.5.
