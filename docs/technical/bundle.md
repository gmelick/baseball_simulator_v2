# The bundle

The `bundle/` folder packages the play pools and the score tables into the engine-artifact
bundle. It also loads the bundle in every worker. The bundle is a folder of arrays and small
documents on disk. The sampler reads it instead of a database. The steps before are the
nightly profile and pool build ([Player profiles](profiles.md), [Play pools](pools.md)).
The engines that score the players also run before it ([Similarity engines](similarity.md)).
The step after is the sampler in each worker ([Simulation](simulation.md)). The command
`python -m bundle.build_bundle --what all` runs the build. `EngineArtifacts.load` runs the
load, once in the app's parent process and once in each worker.

Two other parts touch the bundle. The app pins the version it boots with, and restarts
itself on a new one ([API](api.md#apiappbundle_watchpy)). The nightly data backup copies the
current version ([Operations](operations.md#operationsbackupduckdb_bundle_backuppy)).

## The steps, and the file of each

The bundle has two runs. The build writes a new version each night. The load reads one
version into a process. `bundle/__init__.py` holds the package docstring only: the files
by step. Import every name from its own module.

### The build: `python -m bundle.build_bundle`

| Step | File | What the step does |
|---|---|---|
| The run: the order of the steps, and the command | [`build_bundle.py`](#bundlebuild_bundlepy) | Parses the arguments, then runs steps 1 to 4 in order. |
| Shared: find the bundle | [`find_version.py`](#bundlefind_versionpy) | The link's path, the versions folder and the in-use markers. Steps 1, 3 and 4 read it, and so does the app's boot. |
| 1. Stage | [`stage_version.py`](#bundlestage_versionpy) | Copies the current version into a new folder. Deletes that folder when the build fails. |
| 2. Export the play pools (`--what pool`) | [`export_pitch_pool.py`](#bundleexport_pitch_poolpy), [`export_batted_ball_pool.py`](#bundleexport_batted_ball_poolpy), [`export_steal_pool.py`](#bundleexport_steal_poolpy), [`export_advancement_pool.py`](#bundleexport_advancement_poolpy) | Writes the four play pools, in this order. |
| 2. Export the actor embeddings (`actors`) | [`export_actor_embeddings.py`](#bundleexport_actor_embeddingspy) | Writes each player-season's metrics vector. |
| 2. Export the park geometry (`park`) | [`export_park_geometry.py`](#bundleexport_park_geometrypy) | Writes each park's fence by spray sector, and the carry model. |
| 2. Export the pitching-change pool (`manager`) | [`export_pitching_change_pool.py`](#bundleexport_pitching_change_poolpy) | Writes the change pool and the reliever role table. |
| 2. Export the catcher receiving document (`receiving`) | [`export_catcher_receiving.py`](#bundleexport_catcher_receivingpy) | Writes each catcher-season's framing and blocking. |
| 2. Export the reference tables (`reference`) | [`export_reference_tables.py`](#bundleexport_reference_tablespy) | Writes the intentional-walk rates and the venue run factors. |
| 2. Score the pitchers (`pitcher_sim`) | [`similarity/build_pitcher_scores.py`](#similaritybuild_pitcher_scorespy) | Writes the pitcher score table. |
| 2. Score the other actors (`actors_sim`) | [`similarity/build_actor_scores.py`](#similaritybuild_actor_scorespy-and-similaritycheck_concentrationpy) | Writes the actor score tables and runs the concentration check. |
| Shared by step 2 | [`select_columns.py`](#bundleselect_columnspy), [`write_files.py`](#bundlewrite_filespy) | The column readers; the file writers. |
| 3. Publish | [`publish_version.py`](#bundlepublish_versionpy) | Writes `.published` into the new folder, then moves the link onto it in one atomic step. |
| 4. Prune | [`prune_versions.py`](#bundleprune_versionspy) | Deletes the old versions. Keeps the newest three, the current one and every one in use. |

The rows of step 2 run in the order of the table. `--what` picks one row, and `--what all`
runs every row. The two score modules live in `similarity/` because they drive the
engines; they write into the bundle all the same.

### The load in every process: `EngineArtifacts.load`

| Step | File | What the step does |
|---|---|---|
| The run | [`load_bundle.py`](#bundleload_bundlepy) | `EngineArtifacts.load` runs steps 1 to 3. `extract_shared_arrays` names the arrays the parent shares. |
| 1. Take the shared views | [`take_shared_views.py`](#bundletake_shared_viewspy) | Takes each array from the parent's shared view, else from its file. |
| 2. Read the pools | [`read_pools.py`](#bundleread_poolspy) | Reads the five pools. |
| 2. Read the score tables and the embeddings | [`read_scores.py`](#bundleread_scorespy) | Reads the pitcher score table, the actor score tables and the actor embeddings. |
| 2. Read the documents | [`read_documents.py`](#bundleread_documentspy) | Reads the reference tables. Holds the lookups the draws apply to the park geometry and the receiving document. |
| 3. Hold the pools | [`worker_pools.py`](#bundleworker_poolspy) | The pool classes the readers fill, and the columns the workers share. |

One file is not a step: [`synthetic_bundle.py`](#bundlesynthetic_bundlepy) builds a small
bundle in memory for the tests.

## The terms

| Term | Meaning |
|---|---|
| **Bundle** | The engine-artifact bundle: the folder of arrays and documents that the sampler reads. It holds `.npy` files (one numpy array each) and `.npz` files (a zipped set of arrays). It also holds parquet files (a column-wise table file) and JSON documents. |
| **Artifact** | One part of the bundle: a pool, a score table, an embedding file or a document. |
| **Export** | One module of build step 2. It reads DuckDB and writes one artifact into the new version. |
| **Version** | One complete bundle folder, `engine_artifacts.versions/<build id>/`. The build id is the UTC start time, `YYYYMMDDTHHMMSSZ`. |
| **The link** | `engine_artifacts`: a relative symbolic link (a file that points to a folder) to the current version. `bundle_link()` gives its path, `$BASEBALL_PLAY_POOL_DIR/engine_artifacts`. |
| **Legacy folder** | A real folder at the link's path. `convert_legacy_bundle` moves it to `engine_artifacts.versions/legacy-<build id>` and links to it. A legacy folder sorts as the oldest version. |
| **Staging** | Build step 1. The build copies the current version into a new folder and writes there. No reader sees the new folder yet. |
| **Publish** | Build step 3. The build writes `.published` into the new version, then moves the link onto it in one atomic step. A reader sees the old version or the new one, never a mix. |
| **Prune** | Build step 4. The build deletes old versions. It keeps the newest three published versions, the current one and every version in use. |
| **Pin** | At boot, the app resolves the link and records the version in `BASEBALL_ENGINE_ARTIFACT_DIR`. Every worker reads that version. |
| **In-use marker** | `.in_use.<host name>`: the file the app writes into its pinned version, so the prune keeps it. |
| **The window** | The seasons the exports cover: the four newest seasons in `sim.pitch_pool` (`RECENCY_FLOOR_SEASONS` in `pools/choose_seasons.py`). Today that is the last three completed seasons plus the current one. |
| **Manifest** | `manifest.json` in a pool folder or in `actor_sim/`. It holds the seasons and the row counts, or the table sizes. A pool's manifest also names its columns. |
| **`game_ymd`** | A pool row's game date as a `YYYYMMDD` integer. The sampler drops every row after a backtest's game date. |
| **Parent** | The app's main process. It loads the bundle once and gives its large arrays to the batch runner, which places them in shared memory. |
| **Shared view** | A read-only numpy array over a shared-memory segment. The parent fills each segment once; every worker attaches it instead of reading the file. |
| **Score table** | An actor score matrix: one engine's 0-to-1 similarity between every two player-seasons of one role, with a key index. A draw multiplies the live player's row into its weights. |
| **Embedding** | One player-season's vector of numeric profile metrics, keyed `id:season` (a fielder's key also holds the position). The sampler uses the keys to map a pool row's player onto a score-table column. |
| **Concentration check** | The build's check that no score table leans a draw on the live player's own staff beyond its natural share. |

## How it fits together

**The nightly build.** The `nightly-rebuild` job runs
[`operations/jobs/nightly_rebuild.sh`](../../operations/jobs/nightly_rebuild.sh) at 08:00 UTC
in the `jobs` container. The job waits for the raw-data loads first. Then it rebuilds the
current season's profiles and pools (`python -m profiles.build_profiles`). Last, it runs
`python -m bundle.build_bundle --what all`, and runs it once more when it fails
([the rule](operations.md#operationsjobsnightly_rebuildsh)). `make engine-artifacts` runs the
same command in a fresh `app` container, once.

1. `main` finds the link (`bundle_link`).
2. With no `--out-dir`, `stage_bundle_version` copies the current version into a new folder.
3. `_build` opens the DuckDB file read-only. The seasons are `--seasons`, else the window
   (`last_n_seasons` in [`pools/choose_seasons.py`](../../pools/choose_seasons.py)).
4. `_build` runs the exports that `--what` names, in the order of the step table.
5. When every export succeeds, `publish_bundle_version` moves the link onto the new
   version. `prune_bundle_versions` then deletes the old versions.
6. When any export raises, an interrupt included, `discard_bundle_version` deletes the new
   folder. The link never moved.

With `--out-dir`, the build writes into that folder in place. It stages, publishes and
prunes nothing. Staging copies the current version first. So a partial build publishes a
version that keeps every file it did not rebuild.

**Docker.** [docker-compose.yml](../../docker-compose.yml) mounts `./bundle` into the `app`,
`live` and `jobs` services, and the image copies it too. An edit reaches those containers
without an image rebuild. The nightly job runs the mounted copy at its next start.

### The bundle on disk

| File or folder | What it holds | Written by | Read by |
|---|---|---|---|
| `pitch_pool/{L,R}.geom.npy`, `{L,R}.sit.npy` | Per batter hand, one row per real pitch: the ten pitch-geometry columns (speed, movement, spin, release point, plate location) and the six situation columns (balls, strikes, outs, runners, inning, score difference). | `build_pitch_pool_artifact` | `load_pitch_pools`: the pitch draw and the pitch-result draw |
| `pitch_pool/{L,R}.meta.parquet` | The same rows' pitch id, pitcher, batter, season, outcome type and recency weight. Optional: the catcher, the got-away flag, the batting side, the pitch count, the times through the order, the zone and `game_ymd`. | `build_pitch_pool_artifact` | `load_pitch_pools` |
| `pitch_pool/{L,R}.bb_row.npy` | For each pitch row, the row of its batted ball in the batted-ball pool, or −1. | `build_battedball_pool_artifact` | `load_pitch_pools`: the pitch-result draw, where a ball is born |
| `battedball_pool/{L,R}.geom.npy`, `.sit.npy`, `.pgeom.npy` | Per batter hand, one row per batted ball: exit velocity, launch angle and pull-relative spray; the situation; the ten geometry columns of the pitch that produced the ball. | `build_battedball_pool_artifact` | `load_battedball_pools`: the fielding draw, the fence stage, the advancement draws |
| `battedball_pool/{L,R}.meta.parquet` | The event, the hits, outs and runs, the recency weight, the pitcher's hand, the park and the fielder. Optional: the runner destinations, the thrown-out-advancing flags, the air-ball flag, the raw spray and distance, the batting side, the pitcher, the batted-ball class, the fielders and the putout and assist positions, and `game_ymd`. | `build_battedball_pool_artifact` | `load_battedball_pools` |
| `battedball_pool/{L,R}.pitch_id.npy` | Each batted-ball row's pitch id. | `build_battedball_pool_artifact` | no loader; the pitch-pool rebuild scripts (`scripts/pitch_pool_rebuild/`) |
| `steal_pool/{2,3}.sit.npy`, `{2,3}.meta.parquet` | Per target base, one row per pitch with a stealable runner, plus the pickoff rows: count, outs and score difference; runner, pitcher and catcher; `attempted`, `success`, the three pickoff flags, the pitch id, the pitch class, the pickoff-row flag and `game_ymd`. | `build_steal_pool_artifact` | `load_steal_pools`: the pickoff and steal draws |
| `advancement_pool/<key>.feat.npy`, `<key>.meta.parquet` | Per runner decision (eight keys): exit velocity, launch angle, spray, distance and outs; runner, fielder, position, `attempted`, `safe`, `error_extra`, the recency weight and `game_ymd`. | `build_advancement_pool_artifact` | `load_advancement_pools`: the advancement draws |
| `manager_pool/change.sit.npy`, `change.meta.parquet` | One row per plate-appearance boundary while a pitcher is on the mound, changed or not. The columns: pitch count, batters faced, inning, outs, runners, score difference; the pitcher, the incoming arm, the change flags, the fielding manager, the incoming arm's rest and hand, `game_ymd`. | `build_pitching_change_pool` | `load_change_pool`: the pitching-change draw and the reliever draw |
| `manager_pool/roles.parquet` | Per incoming arm and season: his entries, his share of high-leverage entries and his mean entry inning. | `build_pitching_change_pool` | `load_change_pool`: the reliever draw's role weight |
| `manifest.json` in each pool folder | The seasons, the row counts and the column names. The change pool's manifest adds its change rates and its coverage. | each pool export | four loaders check that it exists; `validation/accuracy/selection.py` records its time |
| `pitcher_sim.npz` | The pitcher score table: the index and the scores as JSON text, and the same scores as a dense matrix. | `build_pitcher_sim_matrix` | `load_pitcher_sim`: the pitch draw, the pitching-change draw and the reliever draw |
| `actor_sim/<name>.npz`, `actor_sim/manifest.json` | One score table and its key index per role; the seasons and each table's size. | `build_actor_sim_matrices` | `load_actor_sim`: every draw that weights by an actor |
| `actor_sim/concentration.json` | The concentration check's report. | `build_actor_sim_matrices` | no program; you read it after a build |
| `<actor>_emb.npz` | For batter, catcher, fielder, baserunner, manager and pitcher_steal: each player-season's metrics vector, the keys, each feature's mean and standard deviation, and the feature names. | `build_actor_embeddings` | `load_actor_embeddings`: the sampler's map from pool rows to score-table columns |
| `park_geometry.json` | Each park's effective fence by spray sector and season group, the carry model and each park's carry offset. | `build_park_geometry` | `EngineArtifacts.load`: the fence stage; `validation/fence_check.py` |
| `venue_dimensions.json` | The MLB Stats API's published fence distances, merged over the last copy. | `write_venue_dimensions` ([ingest](ingest.md#ingestparksload_fence_distancespy)), called by `build_park_geometry` | `build_park_geometry` |
| `park_geometry_overrides.json` | Optional fence corrections a person writes by hand. | a person | `build_park_geometry` |
| `receiving.json` | The league called-strike and got-away rates, and each catcher-season's framing multipliers and blocking ratio. | `build_receiving_profiles` | `EngineArtifacts.load`: the catcher receiving ratio |
| `ibb_rates.json`, `venue_run_factors.json` | The intentional-walk rate per base-out cell; the regressed run factor per park and season. | `build_reference_tables` | `EngineArtifacts.load`: the worker factory (`simulation/make_workers.py`) |
| `.published`, `.in_use.<host>` | The time of the publish; the app's in-use marker. | `publish_bundle_version`; `mark_in_use` | `prune_bundle_versions`; the backup reads `.published` |

### The load path in a worker

1. At boot, the app pins the version (`pin_bundle_version` in
   [`api/app/bundle_watch.py`](../../api/app/bundle_watch.py)).
2. `build_sim_runner` in [`api/app/startup.py`](../../api/app/startup.py) loads the bundle once with
   `EngineArtifacts.load`. It then calls `extract_shared_arrays`.
3. `BatchRunner` copies each array once into a named shared-memory segment
   (`publish_shared_arrays` in [`simulation/run_batch.py`](../../simulation/run_batch.py)).
4. The runner starts its workers through forkserver by default (`SIM_MP_START_METHOD`).
   Each worker starts from a lean server process. At start, `_worker_init` attaches every
   segment as a read-only shared view.
5. At its first game, a worker's factory picks the folder (`_artifact_dir` in
   [`simulation/make_workers.py`](../../simulation/make_workers.py)). It takes
   the link under the `_pool_dir` run argument, else `BASEBALL_ENGINE_ARTIFACT_DIR`, else
   the link.
6. `EngineArtifacts.load(folder, shared_views=views)` runs the three load steps. Each reader
   takes a shared array from its view. It reads the rest from disk: the text columns, the
   key indexes and the documents. The text columns are the outcome type, the event and the
   pitcher's hand.
7. A failed load raises `RuntimeError`. There is no fallback simulator. The worker keeps the
   loaded bundle and its sampler for its life.

A failed preload at boot never stops the app. The runner then starts without shared
arrays, and each worker reads the whole bundle from disk.

### The version pin and the restart

The app sets `BASEBALL_ENGINE_ARTIFACT_DIR` before its worker pool starts. A worker that
respawns after a rebuild therefore reads the same version as the parent's shared arrays.
The app also writes its in-use marker, so the prune keeps its version. The shutdown
removes the marker.

With `SIM_RESTART_ON_NEW_BUNDLE` on (the compose `app` service sets it), a task looks at the
link every 60 seconds. On a new version it waits for the run jobs (at most 600 seconds),
then for any DuckDB writer. It then stops the app, and Docker starts it again on the new
version. The [API page](api.md#apiappbundle_watchpy) describes the watch.

The nightly data backup copies the current version, without the in-use markers. A restore
copies a set into the versions folder and publishes it. The restore drill loads the copy
with `EngineArtifacts.load`
([Operations](operations.md#operationsbackupduckdb_bundle_backuppy)).

## The order rules and the traps

Read this table before you change the build or the load. Each file's own section below
adds the traps of that file.

| Rule | What breaks without it | Guarded by |
|---|---|---|
| The profile and pool build runs before the bundle build. | The exports read the `sim.*` pools and the `derived.*` profiles. `nightly_rebuild.sh` runs the two in sequence. A DuckDB writer needs the file to itself, so never run a second rebuild beside the nightly one. | the job's order; no test |
| Step 1 runs before step 2. Step 3 runs only when every export succeeds. Step 4 runs after step 3. | A reader would see a half-written version. `main` holds this order. | [test_bundle_versions.py](../../tests/unit/bundle/test_bundle_versions.py) covers the version functions; no test covers `main` |
| The pitch pool export runs before the batted-ball export. | The batted-ball export writes `pitch_pool/{L,R}.bb_row.npy` from the pitch pool's parquet. In a staged build, the reverse order joins against the old version's parquet. When the pitch pool changed, the join then points at the wrong rows. | `_build`'s order; [test_pitch_result_split.py](../../tests/unit/bundle/test_pitch_result_split.py) checks the join |
| The steal pool table carries the `pitch_class` and `is_pickoff_row` columns of DuckDB migration 0031. | The steal export raises before it writes a file. The build then discards the staged version. | [test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py) (`test_a_pre_0031_table_fails_the_export`) |
| The two files of a pool hold the same rows in the same order. | The steal and change exports sort both reads. The pitch, batted-ball and advancement exports read twice with no ORDER BY. Their rows line up only through DuckDB's stored order. | [test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py) (`test_the_sit_rows_align_with_the_meta_rows`); `load_steal_pools` refuses two files of different lengths |
| Never edit a published version in place. | A worker may open it at any time. Build a new version instead. | none |
| Every `np.load` passes `allow_pickle=False`, and no file holds an object array. | A pickle (numpy's form for an object array) can run code when numpy loads it. Put a text column in a parquet file, never in an `.npy` file. | [test_bundle_no_pickle.py](../../tests/unit/bundle/test_bundle_no_pickle.py) parses every module of `bundle/` and `similarity/build_actor_scores.py` |
| A shared array's view key reads `<prefix>.<sub>.<attribute>`, and the attribute sits in its pool's `*_SHAREABLE_ATTRS` tuple. | `extract_shared_arrays` builds each key from the attribute name. A reader that asks for another key finds no view. Every worker then reads its own copy from disk. | [test_engine_artifacts_shared_memory.py](../../tests/unit/bundle/test_engine_artifacts_shared_memory.py) (`test_every_published_array_comes_back_as_the_shared_view`) |
| The build side and the load side share one definition of each name. | The exports import `ADV_KEYS`, `ACTOR_TABLES`, the park grid and `RECV_PZ_EDGES` from the load modules. The receiving export's SQL repeats `recv_zone_group` and `recv_block_cell` by hand. Keep the two equal. | [test_receiving_ratio.py](../../tests/unit/bundle/test_receiving_ratio.py) checks each definition on its own cases; no test compares them |
| `STEAL_PITCH_CLASSES` equals `simulation.game_state.PITCH_OUTCOMES`. | The copy keeps `bundle/` free of a simulation import. The steal draw maps a pitch's class through it; a class missing from the copy finds no steal rows. | [test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py) |
| `POOL_WINDOW` in `tests/acceptance/bands.py` names as many seasons as `RECENCY_FLOOR_SEASONS`. | The bands would grade a window that the bundle does not export. | [test_pool_label_check.py](../../tests/acceptance/test_pool_label_check.py) |
| No module of `bundle/` reads the per-pitch arm angle. | The arm angle is not a feature of the model. | [test_arm_angle_decision.py](../../tests/unit/similarity/test_arm_angle_decision.py) parses every module of `bundle/` |

---

## The build

### `bundle/build_bundle.py`

[Source](../../bundle/build_bundle.py) · 161 lines · Tests: none

The nightly entry point. It stages a version, runs the exports, publishes the version and
prunes the old ones.

| Function | What it does | Called by |
|---|---|---|
| `main` | Parses the arguments. With no `--out-dir`, it stages a version, runs `_build`, publishes and prunes. On any error it discards the staged folder and raises again. Returns 0. | `operations/jobs/nightly_rebuild.sh`, `make engine-artifacts`, this module's `__main__` |
| `_build` | Opens the DuckDB file read-only. Runs the exports that `--what` names, in the order of the step table. | `main` |

| Argument | What it does |
|---|---|
| `--duckdb-path` | The DuckDB file to read. |
| `--out-dir` | Writes the bundle in place there, with no staging and no publish. |
| `--seasons` | Overrides the window. |
| `--what` | `pool` (the default), `pitcher_sim`, `actors`, `actors_sim`, `park`, `manager`, `receiving`, `reference` or `all`. |
| `--strict-concentration` | Fails the build when the concentration check fails. |
| `--pitcher-sim-limit N` | Scores only N profiles per score table, for a quick check. |
| `--matrix NAME` | Rebuilds only the named actor score table in the `actors_sim` step. The argument repeats. |

**Flags:** `BASEBALL_PLAY_POOL_DIR` (the link's folder; default `/data/play_pool`).
`BASEBALL_DUCKDB_PATH` (the `--duckdb-path` default; `/data/baseball_sim.duckdb`).
`BASEBALL_DB_DSN` (the change pool's one Postgres read).

**Watch out:**

- `--what` defaults to `pool`, not `all`. A bare run publishes a version with new pools and
  every other file copied from the current version.
- `--pitcher-sim-limit N` cuts the pitcher score table and every actor score table to N
  profiles. Without `--out-dir`, the same run publishes that cut bundle, and the app
  restarts onto it. Pass the limit only with a scratch `--out-dir` (refuse the limit
  without one, SIM-656).
- The nightly job runs without `--strict-concentration`. A failed concentration check
  only logs a warning.
- A build into a fresh `--out-dir` starts with no `park_geometry_overrides.json` and no
  `venue_dimensions.json`. Only a staged build copies them from the current version.

### `bundle/find_version.py`

[Source](../../bundle/find_version.py) · 75 lines · Tests: [test_bundle_versions.py](../../tests/unit/bundle/test_bundle_versions.py), [test_api_main_wiring.py](../../tests/unit/api/test_api_main_wiring.py)

A shared step: where the bundle is. A worker opens the link's path, and the link resolves
it to the current version. So a worker that starts during a rebuild never reads a
half-written file.

| Function | What it does | Called by |
|---|---|---|
| `bundle_link` | The link's path, `<pool_dir>/engine_artifacts`. `pool_dir` defaults to `$BASEBALL_PLAY_POOL_DIR`, else `/data/play_pool`. | `build_bundle.main`, `api/app/startup.py`, `api/app/bundle_watch.py`, `simulation/production_factory._artifact_dir`, `operations/backup/duckdb_bundle_backup.py`, `validation/accuracy/selection.py`, the pool-rebuild scripts, `validation/running_game_replay.py`, a probe |
| `versions_root` | The folder that holds the versions, `engine_artifacts.versions`. | steps 1, 3 and 4; `duckdb_bundle_backup.py` |
| `resolve_bundle_dir` | The real folder the link points to; the folder itself for a legacy folder. | steps 1 and 4; `api/app/bundle_watch.py`; `duckdb_bundle_backup.py` |
| `mark_in_use` / `unmark_in_use` | Writes or removes `.in_use.<tag>` in a version. The app's tag is its host name. A failed write logs a warning and returns None. | `api/bundle_watch.pin_bundle_version`; `api/startup.close_resources` |
| `VERSIONS_SUFFIX` / `IN_USE_PREFIX` / `LEGACY_PREFIX` / `PUBLISHED_MARKER` | `.versions`, `.in_use.`, `legacy-` and `.published`. | steps 1, 3 and 4; `duckdb_bundle_backup.py` |

**Flags:** `BASEBALL_PLAY_POOL_DIR` (default `/data/play_pool`).

### `bundle/stage_version.py`

[Source](../../bundle/stage_version.py) · 62 lines · Tests: [test_bundle_versions.py](../../tests/unit/bundle/test_bundle_versions.py)

Build step 1. The new version starts as a copy of the current one. So a partial build
keeps every file it does not rebuild.

| Function | What it does | Called by |
|---|---|---|
| `stage_bundle_version` | Creates `engine_artifacts.versions/<build id>/` and copies the current version into it. With no current bundle, the folder starts empty. Returns the folder. | `build_bundle.main` |
| `_ignore_markers` | The names the copy leaves out: the in-use markers, the `tmp_*` files and `.published`. A copied marker would make the new version look in use or published. | `stage_bundle_version` |
| `discard_bundle_version` | Deletes a staged version that failed. The link never pointed at it. | `build_bundle.main` |
| `build_id` / `unique_dir` | The UTC time as `YYYYMMDDTHHMMSSZ`; a free folder name, with `-2`, `-3` and so on after a taken one. | `stage_bundle_version`; `publish_version.convert_legacy_bundle` |

**Watch out:** a segfault skips the discard. The next prune deletes the dead folder.

---

## Build step 2: the exports

Each export reads DuckDB over the window and writes one artifact into the new version. The
pool tables are on the [play pools page](pools.md), and the profile tables on the
[player profiles page](profiles.md). Most pool exports probe their table for optional
columns, through `duck_columns` in [`db/introspect.py`](../../db/introspect.py) or an empty
SELECT. An older table then still exports, and the loader treats each missing column as
optional. The steal export is the exception: it refuses a table without the two columns
of migration 0031.

### `bundle/export_pitch_pool.py`

[Source](../../bundle/export_pitch_pool.py) · 96 lines · Tests: [test_engine_artifacts_realism.py](../../tests/unit/bundle/test_engine_artifacts_realism.py), [test_profile_data_additions.py](../../tests/unit/profiles/test_profile_data_additions.py), [test_draw_conditioning.py](../../tests/unit/bundle/test_draw_conditioning.py), [test_fielding_draw.py](../../tests/unit/bundle/test_fielding_draw.py), [test_pitch_result_split.py](../../tests/unit/bundle/test_pitch_result_split.py)

The pitch pool from `sim.pitch_pool`, one file set per batter hand.

| Function | What it does | Called by |
|---|---|---|
| `build_pitch_pool_artifact` | Per hand, writes `geom.npy` and `sit.npy` from one query, then `meta.parquet` through a DuckDB `COPY`. Writes the manifest. A NULL draw-conditioning value exports as unknown: batting side −1, pitch count −1, times through the order 0. Returns the rows per hand. | `build_bundle._build`, `scripts/pitch_pool_rebuild/export.py` |
| `_PP_CONDITIONING_COLS` | The three draw-conditioning columns. The export writes them only when all three exist. | `build_pitch_pool_artifact` |

**Watch out:** the arrays and the parquet come from two scans with no ORDER BY. A pool
build can change DuckDB's stored order. The pitch-result draw lowers a candidate's weight
where similar pitches crowd the set. It picks the reference rows for that density weight
by position. So the density weights move between pool builds (export the pitch pool in
pitch order, SIM-635).

### `bundle/export_batted_ball_pool.py`

[Source](../../bundle/export_batted_ball_pool.py) · 215 lines · Tests: [test_engine_artifacts_realism.py](../../tests/unit/bundle/test_engine_artifacts_realism.py), [test_profile_data_additions.py](../../tests/unit/profiles/test_profile_data_additions.py), [test_draw_conditioning.py](../../tests/unit/bundle/test_draw_conditioning.py), [test_fence_carry_and_margin.py](../../tests/unit/bundle/test_fence_carry_and_margin.py), [test_fence_season_groups.py](../../tests/unit/bundle/test_fence_season_groups.py), [test_fence_stage.py](../../tests/unit/bundle/test_fence_stage.py), [test_fielding_draw.py](../../tests/unit/bundle/test_fielding_draw.py), [test_pitch_result_split.py](../../tests/unit/bundle/test_pitch_result_split.py), [test_transition_pool.py](../../tests/unit/bundle/test_transition_pool.py)

The batted-ball pool from `sim.outcome_pool`, one file set per batter hand. The module
also writes the join from each pitch row to its ball.

| Function | What it does | Called by |
|---|---|---|
| `build_battedball_pool_artifact` | Per hand, exports the rows with an exit velocity, a launch angle and a spray angle. One query writes `geom.npy`, `sit.npy`, `pgeom.npy` and `pitch_id.npy`; a `COPY` writes `meta.parquet`. Writes `pitch_pool/{hand}.bb_row.npy` when the pitch pool's parquet exists. Writes the manifest. | `build_bundle._build` |
| `pitch_join_rows` | For every row of the pitch pool's parquet, the batted-ball row of its ball, else −1. It joins on the pitch id through `join_rows`. | `build_battedball_pool_artifact`, `scripts/pitch_pool_rebuild/export.py`, `scripts/pitch_pool_rebuild/preflight.py` |
| `BB_CLASS` | The batted-ball class codes: ground ball 1, line drive 2, fly ball 3, popup 4, every bunt 5, unknown 0. | the export's `bb_class` column; the fence and fielding tests |
| `_BB_GEOM_COLS` / `_BB_TRANSITION_SOURCE_COLS` | The three geometry columns; the eight columns the transition export needs. The export writes the transition columns only when all eight exist. | `build_battedball_pool_artifact` |

**Watch out:**

- The geometry arrays and the parquet come from two scans with no ORDER BY. The fielding
  draw picks its density reference rows by position, so its density weights move between
  pool builds. The simulated mix of hits then moves with no change in code or data. The
  fix is to export the batted-ball pool in pitch order (SIM-636).
- `pgeom.npy` keeps NaN; `geom.npy` and `sit.npy` turn NaN into 0. The pitch-similarity
  kernel (the function that turns a distance into a 0-to-1 score) reads a missing value
  as neutral. A 0.0 would be an outlier.
- The export keeps the rows whose runner transition fails the outs check. The fielding
  draw's cell index drops them (`dest_ok = 0`).

### `bundle/export_steal_pool.py`

[Source](../../bundle/export_steal_pool.py) · 141 lines · Tests: [test_steal_draw.py](../../tests/unit/bundle/test_steal_draw.py), [test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py), [test_steal_pool_rebuild.py](../../tests/unit/pools/test_steal_pool_rebuild.py)

The steal opportunity pools from `sim.steal_opportunity_pool`. Target "2" is the steal of
second base, target "3" the steal of third. One row is a pitch with a runner who could
steal, attempted or not. The pickoff rows sit in the same pool.

| Function | What it does | Called by |
|---|---|---|
| `build_steal_pool_artifact` | Refuses, before it writes a file, a table without the `pitch_class` and `is_pickoff_row` columns of DuckDB migration 0031. Writes each target's files under `tmp_` names. Moves them into place when both targets succeed, then writes the manifest. | `build_bundle._build`, `scripts/steal_pool_rebuild/export.py` |
| `_write_steal_pool_targets` | Writes one target's `sit.npy` and `meta.parquet`. Both queries sort by `pitch_id`, so row i of one file is row i of the other. Warns when a pitch row has no class. | `build_steal_pool_artifact` |
| `_STEAL_SIT_COLS` | The four situation columns: balls, strikes, outs, score difference. | `build_steal_pool_artifact` |

**Watch out:** a pitch row with no class comes from a season no builder has rebuilt since
migration 0031. One such row makes the whole bundle run the single pre-pitch steal draw.
The export still succeeds, and only warns. The migration applies only through
`scripts/rebuild_steal_pool.py --apply-migration` ([Scripts](scripts.md)).

### `bundle/export_advancement_pool.py`

[Source](../../bundle/export_advancement_pool.py) · 77 lines · Tests: [test_transition_pool.py](../../tests/unit/bundle/test_transition_pool.py)

The advancement opportunity pools from `sim.advancement_opportunity_pool`: one pool per
runner decision, attempted or not. A key reads `"{scenario}_{from_base}_{target_base}"`.
The five scenarios:

1. first to third on a single;
2. second to home on a single;
3. first to home on a double;
4. a tag-up on a caught ball;
5. the batter's try for an extra base.

| Function | What it does | Called by |
|---|---|---|
| `build_advancement_pool_artifact` | Per key of `ADV_KEYS`, writes `feat.npy` from one query and `meta.parquet` from a `COPY`. Writes the manifest. Returns `{}` and warns when the database has no advancement pool. | `build_bundle._build` |
| `_ADV_FEAT_COLS` | The five kernel features: exit velocity, launch angle, spray, distance, outs. | `build_advancement_pool_artifact` |

**Watch out:** the features and the parquet come from two scans with no ORDER BY, as in the
pitch pool. The open export-order fixes (SIM-635, SIM-636) cover only the pitch and
batted-ball pools. With no advancement pool, the advancement draw stages no extra-base try.

### `bundle/export_actor_embeddings.py`

[Source](../../bundle/export_actor_embeddings.py) · 105 lines · Tests: [test_engine_artifacts_realism.py](../../tests/unit/bundle/test_engine_artifacts_realism.py), [test_profile_data_additions.py](../../tests/unit/profiles/test_profile_data_additions.py)

The actor embeddings: each player-season's metrics vector from the `derived.*` profile
tables.

| Function | What it does | Called by |
|---|---|---|
| `build_actor_embeddings` | For each actor of `ACTOR_TABLES`, reads its `derived.<table>` and writes `<actor>_emb.npz`. The file holds the keys, the vectors (NaN as 0), each feature's mean and standard deviation, and the feature names. The features are the numeric columns, without the id, the season, the `sample_*` columns and the excluded ones. | `build_bundle._build` |
| `_EMBEDDING_EXCLUDE` | The catcher's got-away columns (passed balls, wild pitches, blocks), which never enter an embedding. | `build_actor_embeddings` |

**Watch out:** a fielder key is `player_id:position:season`; every other key is
`id:season`. A fielder key without the position would merge a player's positions. The
catcher's got-away columns stay out, because as a similarity feature they measure his
staff's wildness, not his blocking. A feature with no spread gets a standard deviation of
1.0.

### `bundle/export_park_geometry.py`

[Source](../../bundle/export_park_geometry.py) · 708 lines · Tests: [test_park_geometry_builder.py](../../tests/unit/bundle/test_park_geometry_builder.py), [test_fence_stage.py](../../tests/unit/bundle/test_fence_stage.py), [test_fence_check.py](../../tests/unit/bundle/test_fence_check.py)

Builds `park_geometry.json`, version 2. A sector is a 10-degree band of the field-side
spray angle; eleven sectors cover −55 to +55 degrees. A park's effective fence in a sector
is the carry a ball needs to leave the park. The pieces are pure functions over numpy
arrays, so `validation/fence_check.py` rebuilds a line from any subset of the balls. The grid
and the lookups the fence stage applies live in `read_documents.py`.

| Function | What it does | Called by |
|---|---|---|
| `build_park_geometry` | Loads the air balls and refreshes `venue_dimensions.json`. Reads `park_geometry_overrides.json`, builds the document and fits the carry model on the home runs. Writes `park_geometry.json`. | `build_bundle._build` |
| `build_geometry_document` | The document without the carry model. It holds the grid, the league line and each park's lines per season group, with sources and support. It also holds the league offset, the priors, the moves, the overrides and the carry offsets. | `build_park_geometry`, `validation/fence_check.py` |
| `load_air_balls` | The window's fly balls and line drives with a park, a distance and a spray angle. | `build_park_geometry` |
| `sector_line` | THE LINE RULE: the midpoint of the home runs' 10th percentile and the other air balls' 99th percentile. Each side needs 10 balls (`PARK_MIN_HR`, `PARK_MIN_KEPT`). | `_line_of`, `validation/fence_check.py` |
| `_line_of` | The line rule on the balls a mask selects. | `build_geometry_document`, `detect_moves` |
| `detect_moves` | THE CHANGE DETECTOR: splits a park's seasons where a sector's line moved. A move is a gap of 10 feet or more between the early and the late line. Each line rests on 10 home runs or more. | `build_geometry_document`, `validation/fence_check.py` |
| `_thin_rule` | THE THIN RULE: blends a thin sector's own line toward its prior at a weight of 10 home runs (`PARK_PRIOR_N`). Without an own line, the prior stands, else the league line. | `build_geometry_document` |
| `league_offsets` / `prior_lines` / `published_at` | The league's median gap between the effective and the published fence; one park's prior line; the published fence interpolated at a sector's middle angle. | `build_geometry_document`; `published_at` through the other two |
| `carry_offsets` / `carry_offset_design` | THE CARRY OFFSET: per park, its home-run carry against the league's at the same exit velocity, launch angle and spray. A park under 100 home runs gets none. The offsets centre on the median park. `carry_offset_design` is the fit's design matrix. | `build_geometry_document`; `carry_offset_design` through `carry_offsets` |
| `_apply_overrides` | Applies the hand-written corrections over the built lines. | `build_geometry_document` |

**Watch out:** `build_park_geometry` calls the MLB Stats API through `write_venue_dimensions`.
When the API is down, the last `venue_dimensions.json` stands. The carry model needs 50
home runs; with fewer, its coefficients stay None. The change detector misses a wall that
moved in the window's last season. It sees the move once that season holds 10 home runs in
the moved sector.

### `bundle/export_pitching_change_pool.py`

[Source](../../bundle/export_pitching_change_pool.py) · 250 lines · Tests: [test_manager_draw.py](../../tests/unit/bundle/test_manager_draw.py)

The pitching-change opportunity pool for the manager draw. A row is a plate-appearance
boundary while a pitcher is on the mound, changed or not. The rows with no change give the
draw its denominator. A row describes the pitcher of the PREVIOUS plate appearance on that
side. It holds his pitches and batters faced so far, and whether he started.

| Function | What it does | Called by |
|---|---|---|
| `build_pitching_change_pool` | Builds the pool in a temporary table. `sim.pitch_pool` gives each plate appearance's pitcher, pitches and recency; `derived.at_bat_situations` gives the boundary. Writes `change.sit.npy`, `change.meta.parquet`, `roles.parquet` and the manifest. Returns the manifest. | `build_bundle._build` |
| `_default_game_context` | The one Postgres read (`fetch_game_context_sync` in [`simulation/setup/resolve_pen.py`](../../simulation/setup/resolve_pen.py)): each game's two managers, each appearance's rest and each arm's throwing hand. Returns None when `BASEBALL_DB_DSN` is unset or the read fails. | `build_pitching_change_pool` |
| `_CHANGE_SIT_COLS` | The six situation columns: pitch count, batters faced, inning, outs, runners, score difference. | `build_pitching_change_pool` |

`game_context` picks the source of the manager and rest columns. `True` reads Postgres. A
`(managers, usage, throws)` triple supplies the values directly; the tests use it. `None`
or `False` leaves every row unknown.

**Flags:** `BASEBALL_DB_DSN` (the Postgres read; without it the pool still builds).

**Watch out:**

- Without the DSN, or after a failed read, the manager and rest columns read −1
  (unknown). The log warns, and the manifest's `manager_coverage` and `rest_coverage`
  show it.
- Every read of the temporary table sorts by game and at-bat number, so the two pool files
  share one row order.
- `roles.parquet` comes from a GROUP BY with no ORDER BY, so two builds write its rows in
  different orders. No reader uses the order. But a byte comparison of two bundles always
  differs (write the role file in a fixed row order, SIM-597).
- The role table counts an entry as high leverage at inning 7 or later within two runs.
  The manager profile's own high-leverage rule is narrower: within one run.

### `bundle/export_catcher_receiving.py`

[Source](../../bundle/export_catcher_receiving.py) · 165 lines · Tests: [test_receiving_ratio.py](../../tests/unit/bundle/test_receiving_ratio.py)

The catcher receiving document. The receiving ratio acts on taken pitches only. A
called-strike row takes the catcher's framing multiplier: his called-strike rate over the
league rate in the row's zone group. A ball row takes the mirror weight, so the taken
pitches keep their total weight. Blocking works the same way on the got-away rows.

| Function | What it does | Called by |
|---|---|---|
| `build_receiving_profiles` | Over the window's taken pitches, writes `receiving.json`. It holds the league called-strike rate per zone group and the got-away rate per blocking cell, per season and pooled. It also holds each catcher-season's framing multipliers and blocking ratio, shrunk toward the league. Returns the document. | `build_bundle._build` |
| `RECV_FRAME_PRIOR` / `RECV_BLOCK_PRIOR` | The shrinkage: 200 league-average taken pitches per zone group; 5 expected got-aways per catcher. Both go through the count form of the thin-sample rule (`shrink_counts_to_league` in [`profiles/shrink_to_league.py`](../../profiles/shrink_to_league.py)). | `build_receiving_profiles` |
| `RECV_FRAME_GROUPS` / `RECV_N_BLOCK_CELLS` | The three zone groups (heart, edge, outside); the eight blocking cells. | `build_receiving_profiles` |

**Watch out:** the pitch-result draw reads this document only with `SIM_CATCHER_RECEIVING`
on. Production runs it off (turn on the catcher pitch-receiving factor, SIM-526). The
league rates are per season, because the called-strike rate outside the zone moves between
seasons. The blocking ratio never uses the raw got-away rate, which measures the staff's
wildness.

### `bundle/export_reference_tables.py`

[Source](../../bundle/export_reference_tables.py) · 56 lines · Tests: [test_bundle_worker_and_boot.py](../../tests/unit/bundle/test_bundle_worker_and_boot.py)

The intentional-walk rates and the venue run factors. They ride the bundle, so a worker
never opens the DuckDB file, whose lock a rebuild may hold.

| Function | What it does | Called by |
|---|---|---|
| `build_reference_tables` | Writes `ibb_rates.json` from `sim.ibb_rates`, and `venue_run_factors.json` from the regressed run factors in `derived.park_factors`. Each file is a sorted `{"rows": [...]}` document. A table the database lacks writes no file. Each file moves into place from a `tmp_` name. | `build_bundle._build` |

### `similarity/build_pitcher_scores.py`

[Source](../../similarity/build_pitcher_scores.py) · 67 lines · Tests: none of its own; [test_pitcher_sim_matrix.py](../../tests/unit/bundle/test_pitcher_sim_matrix.py) loads a file of its shape

The pitcher score table. The pitch draw, the pitching-change draw and the reliever draw
weight by it.

| Function | What it does | Called by |
|---|---|---|
| `build_pitcher_sim_matrix` | Builds the pitcher engine and scores each pitcher profile of the window against the same-hand profiles. Writes `pitcher_sim.npz`: the index and the scores as JSON text, and a dense float32 matrix. A pair the engine did not score holds 0.0. The full run takes about an hour. `limit` scores only the first N profiles. | `build_bundle._build` |

**Watch out:** with `limit`, every row after the first N stays 0.0. The JSON copy of the
scores (`sims`) stays in the file for an older loader. A worker never reads it, because it
costs gigabytes per process.

### `similarity/build_actor_scores.py` and `similarity/check_concentration.py`

[Source](../../similarity/build_actor_scores.py) · 224 lines and [check_concentration.py](../../similarity/check_concentration.py) · 182 lines · Tests: [test_bundle_no_pickle.py](../../tests/unit/bundle/test_bundle_no_pickle.py), [test_actor_matrices.py](../../tests/unit/similarity/test_actor_matrices.py), [test_actor_powers.py](../../tests/unit/bundle/test_actor_powers.py)

The actor score tables (`build_actor_scores.py`) and the concentration check
(`check_concentration.py`). The build runs each engine's own query
for every profile of the window. It packs the scores into a dense float32 matrix. The
diagonal holds 1.0, and a pair the engine did not score holds NaN. The sampler reads a NaN
as neutral. Production sets every table's power to 1, so a draw uses the raw score. The
engines themselves are on the [similarity page](similarity.md).

| Score table | Engine and score | Read by |
|---|---|---|
| `batter` | the batter engine's composite | the pitch draw, the fielding draw |
| `fielder_1B` to `fielder_RF` (seven tables) | the fielder engine's composite, one table per position | the fielding draw, the advancement draws |
| `catcher_throwing` | the catcher engine's throwing score | the pickoff and steal draws |
| `runner_steal` | the steal-runner engine's composite, thin profiles included | the pickoff and steal draws |
| `pitcher_steal` | the composite of the engine for the pitcher against the run | the pickoff and steal draws |
| `runner_adv` | the baserunner engine's composite, thin profiles included | the advancement draws |
| `manager_usage` | the manager engine's usage score | the pitching-change draw |
| `catcher` | the catcher engine's composite | no draw; the concentration check reads it |

**The concentration check.** A catcher-season's staff is the pitchers whose pitches he
caught that season. A fielder-season's staff is the pitchers whose batted balls he fielded
at that position. The check takes his row of the score table over that season's pool rows.
The weighted own-staff share is the score weight on his staff's rows over the total weight.
The unweighted share is the plain fraction of those rows. Their ratio is 1 when the table
adds no lean toward his own team. The report gives each table's ratio at its 90th
percentile (p90) over the live profiles. It also gives the effective-sample share: the
effective sample size, (Σw)² / Σw², over the row count.

| Function | What it does | Called by |
|---|---|---|
| `build_actor_sim_matrices` | Builds each engine once over the window; the two runner engines also score their thin profiles. Writes one `<name>.npz` per table, then `manifest.json`. Runs the concentration check and writes `concentration.json`. `limit` keeps the first N profiles of each table. `only` rebuilds the named tables, merges their sizes into the manifest and skips the check. | `build_bundle._build` |
| `_matrix_from_queries` / `_key_of` | Scores every profile against the others with the engine's own query; the index key of one query result. | `build_actor_sim_matrices` |
| `_write_actor_sim` | Saves one table and its key index through `_savez_plain`. | `build_actor_sim_matrices` |
| `concentration_report` (`check_concentration.py`) | Runs the check over the tables on disk. It reads the catcher tables over the pitch pool, and the fielder tables over the batted-ball pool. Per table: the median, p90 and largest own-staff ratio, and the median effective-sample share. | `build_actor_sim_matrices` |
| `concentration_share` (`check_concentration.py`) | One live profile's three shares: weighted own-staff, unweighted own-staff and effective-sample. An unscored pair weighs 1.0. | `concentration_report` |
| `CONCENTRATION_MAX_RATIO` (`check_concentration.py`) | 3.0, the largest p90 own-staff ratio. Above it, a strict build raises `RuntimeError`; any other build logs a warning. | `build_actor_sim_matrices`; the help text of `--strict-concentration` |
| `_ACTOR_SIM_ENGINES` / `_ACTOR_SIM_SPECS` / `_THIN_PROFILE_ENGINES` / `_ENGINE_LOADER` | Role to engine class; table to engine, score and key columns; the engines that also score thin profiles; the importer a test swaps for a fake engine. | `build_actor_sim_matrices` |

**Watch out:**

- The check covers only the catcher and fielder tables, whose pool rows carry a pitching
  staff. The manager table leans on the live manager's own rows by design.
- `--matrix` (the `only` argument) skips the concentration check.
- The tests patch `_ENGINE_LOADER` and `concentration_report` on `build_actor_scores`.
  Keep the call to `concentration_report` through that module's imported name.
- `_key_of` joins a list, not a generator. It is a precaution against the stochastic
  segfault ([CLAUDE.md](../../CLAUDE.md) §2a), not a proven fix.

### `bundle/select_columns.py`

[Source](../../bundle/select_columns.py) · 84 lines · Tests: [test_pitch_result_split.py](../../tests/unit/bundle/test_pitch_result_split.py)

Shared by step 2: the column lists and the readers the exports share.

| Function | What it does | Called by |
|---|---|---|
| `GEOM_COLS` / `SIT_COLS` | The ten pitch-geometry columns and the six situation columns, in array order. | the pitch and batted-ball exports; `scripts/pitch_pool_rebuild/preflight.py` |
| `DEFAULT_DUCKDB_PATH` | `$BASEBALL_DUCKDB_PATH`, else `/data/baseball_sim.duckdb`, read at import. | `build_bundle.main` |
| `ymd_select` / `GAME_YMD_SQL` | The SELECT fragment that exports `game_date` as the `game_ymd` integer, or a blank when the table has no `game_date`. | the pitch, batted-ball, steal and advancement exports |
| `join_rows` | For each key, the index of its first match in the targets, else −1. A negative key never matches. | `export_batted_ball_pool.pitch_join_rows` |
| `float_columns` | Stacks columns of a DuckDB result into one float32 matrix. NULL and NaN read as 0. | every pool export |

**Flags:** `BASEBALL_DUCKDB_PATH` (default `/data/baseball_sim.duckdb`).

### `bundle/write_files.py`

[Source](../../bundle/write_files.py) · 32 lines · Tests: [test_bundle_no_pickle.py](../../tests/unit/bundle/test_bundle_no_pickle.py), [test_engine_artifacts_shared_memory.py](../../tests/unit/bundle/test_engine_artifacts_shared_memory.py), [test_pitcher_sim_matrix.py](../../tests/unit/bundle/test_pitcher_sim_matrix.py)

Shared by step 2: the two writers of the bundle files.

| Function | What it does | Called by |
|---|---|---|
| `_savez_plain` | Writes a compressed `.npz` and refuses an object array, naming the file and the member. A JSON string member is safe: numpy stores it as fixed-width text. | `build_actor_embeddings`, `build_pitcher_sim_matrix`, `build_actor_scores._write_actor_sim` |
| `write_json` | Writes a JSON document indented by two spaces. | the pool exports, `build_park_geometry`, `build_receiving_profiles` |

---

## Build steps 3 and 4

### `bundle/publish_version.py`

[Source](../../bundle/publish_version.py) · 42 lines · Tests: [test_bundle_versions.py](../../tests/unit/bundle/test_bundle_versions.py)

Build step 3: the link moves onto the finished version in one step.

| Function | What it does | Called by |
|---|---|---|
| `publish_bundle_version` | Converts a legacy folder first. Writes a temporary relative link beside the link, and `.published` into the version. Then moves the temporary link onto the link with `os.replace`. | `build_bundle.main`, `duckdb_bundle_backup.restore_bundle` |
| `convert_legacy_bundle` | Moves a real folder at the link's path to `engine_artifacts.versions/legacy-<build id>` and links to it. Does nothing when the path is a link or absent. | `publish_bundle_version`, `api/bundle_watch.pin_bundle_version` |

### `bundle/prune_versions.py`

[Source](../../bundle/prune_versions.py) · 73 lines · Tests: [test_bundle_versions.py](../../tests/unit/bundle/test_bundle_versions.py)

Build step 4: the old versions go.

| Function | What it does | Called by |
|---|---|---|
| `prune_bundle_versions` | Keeps the newest `KEEP_VERSIONS` (3) published versions, the current one and every version with an in-use marker. Deletes an unpublished folder older than the current version: a build whose process died. Keeps a newer unpublished folder, which may be a build in progress. Returns the deleted folders. | `build_bundle.main` |
| `_version_order` / `_published` / `_in_use` | The sort key (legacy folders first, then by build id); whether a folder is published (a legacy folder counts); whether it holds an in-use marker. | `prune_bundle_versions` |

---

## The load

### `bundle/load_bundle.py`

[Source](../../bundle/load_bundle.py) · 210 lines · Tests: 32 test files, among them [test_engine_artifacts_shared_memory.py](../../tests/unit/bundle/test_engine_artifacts_shared_memory.py), [test_engine_artifacts_realism.py](../../tests/unit/bundle/test_engine_artifacts_realism.py), [test_pitcher_sim_matrix.py](../../tests/unit/bundle/test_pitcher_sim_matrix.py) and [test_api_main_wiring.py](../../tests/unit/api/test_api_main_wiring.py); the [file index](file-index.md) lists all

`EngineArtifacts`: the loaded bundle a worker draws from. The parent loads it once to fill
the shared memory. Every worker loads it again over the shared views.

| Function | What it does | Called by |
|---|---|---|
| `EngineArtifacts` | The loaded bundle: both hands' pitch and batted-ball pools; the steal, advancement and change pools; the reliever role table; the pitcher score table and its index; the actor score tables and embeddings; the park geometry; the receiving document; the reference tables. A missing part loads as empty or None, and its factor stays neutral. | `simulation/production_factory._build_full_pool_sampler`, `api/startup.build_sim_runner`, `synthetic_bundle.synthetic_artifacts`; `FullPoolSampler` reads it |
| `EngineArtifacts.load` | Reads one folder. The five pool readers share one in-memory DuckDB connection for the parquet files. Then it reads the score tables, the embeddings, the reference tables and the two JSON documents. With `shared_views`, each shared array comes from its view and skips the disk. | `_build_full_pool_sampler`, `api/startup.build_sim_runner`, `duckdb_bundle_backup.load_bundle` (the restore drill); `scripts/behaviour_fingerprint.py` wraps it |
| `EngineArtifacts.extract_shared_arrays` | Returns every shareable numeric array, keyed `"<prefix>.<sub>.<attr>"` (for example `pool.R.geom`, `actor_sim.batter.matrix`) or `"<prefix>.<attr>"` (`change_pool.sit`, `pitcher_sim.matrix`). The values are the loaded buffers, not copies. | `api/startup.build_sim_runner`, which passes the result to `BatchRunner(shared_arrays=...)` |

**Flags:** none. The caller picks the folder (`BASEBALL_ENGINE_ARTIFACT_DIR`; see the load
path above).

**Watch out:**

- `has_reference` is one flag for two files: it is True when either reference file exists.
  A bundle with only one file skips the DuckDB fallback for the other. Then either no
  intentional walk fires or the park kernel stays neutral. The builder writes both files
  together, so this is unlikely (one flag per reference file, SIM-657).
- `load` never reads the pitcher score dictionary, about 2 GB per worker. The sampler reads
  the dense matrix.

### `bundle/take_shared_views.py`

[Source](../../bundle/take_shared_views.py) · 75 lines · Tests: [test_take_shared_views.py](../../tests/unit/bundle/test_take_shared_views.py)

Load step 1: the one rule of the load. A published view wins, and a reader touches the
disk only without one.

| Function | What it does | Called by |
|---|---|---|
| `take_shared` | The shared view by name, else the result of a read function. | `take_view`, `meta_column`, `optional_meta_column`, `recency_column` |
| `take_view` | The shared view by name, else `np.load` of the file. | the pool readers |
| `meta_column` / `optional_meta_column` | A metadata column as a typed array, from the shared view when one exists. A NULL reads as the fill value. `optional_meta_column` returns None when an older bundle lacks the column. | the pool readers |
| `recency_column` | The recency weight as float32; a NULL or NaN weight reads as 1.0. | the pool readers |
| `game_ymd_column` | The `game_ymd` column as int32 with NULL read as 0, or None without the column. It never reads a view. | the pool readers |

**Watch out:** `read_scores.py` and four readers in `read_pools.py` apply the same rule
inline: `bb_row`, `pgeom`, the fielders and the steal pitch class.

### `bundle/read_pools.py`

[Source](../../bundle/read_pools.py) · 416 lines · Tests: through `EngineArtifacts.load`, among them [test_engine_artifacts_shared_memory.py](../../tests/unit/bundle/test_engine_artifacts_shared_memory.py), [test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py), [test_transition_pool.py](../../tests/unit/bundle/test_transition_pool.py) and [test_manager_draw.py](../../tests/unit/bundle/test_manager_draw.py)

Load step 2: the five pools, each read into its class of `worker_pools.py`. Each reader
selects only the parquet columns the file holds, so an older bundle still loads.

| Function | What it does | Called by |
|---|---|---|
| `load_pitch_pools` | Builds both hands' `HandPool`. The worker always reads the parquet, because the outcome type is text. Reads `bb_row.npy` when the file exists. It needs the pitch pool: without its files, the load raises. | `EngineArtifacts.load` |
| `load_battedball_pools` | Builds both hands' `BattedBallPool`; `{}` without the manifest. Reads `pgeom.npy` when the file exists. | `EngineArtifacts.load` |
| `_bb_fielders` | The fielder ids at positions 2 to 9, from the shared view or the parquet's `fielder_2` to `fielder_9`. | `load_battedball_pools` |
| `load_steal_pools` | Builds the two `StealPool`s and maps the class names to codes; `{}` without the manifest. Raises `ValueError` when a target's two files hold different row counts. | `EngineArtifacts.load` |
| `load_advancement_pools` | Builds an `AdvancementPool` per key that has a parquet; `{}` without the manifest. | `EngineArtifacts.load` |
| `ADV_KEYS` | The eight decision keys, `"{scenario}_{from_base}_{target_base}"`. | `load_advancement_pools`, `export_advancement_pool.py`, `scripts/pitch_pool_rebuild/common.py` |
| `load_change_pool` | Builds the `ChangePool` and the role table, keyed `"pitcher_id:season"`; `(None, None)` without the manifest. A date column with no positive value reads as absent, so a date cutoff refuses the pool. | `EngineArtifacts.load` |

**Watch out:** `game_ymd` is a shared column of the change pool only. Every worker reads
the other four pools' dates from parquet. That costs memory per worker and changes no
number (put every pool's game date in shared memory, SIM-657).

### `bundle/read_scores.py`

[Source](../../bundle/read_scores.py) · 102 lines · Tests: through `EngineArtifacts.load`, among them [test_pitcher_sim_matrix.py](../../tests/unit/bundle/test_pitcher_sim_matrix.py), [test_actor_matrices.py](../../tests/unit/similarity/test_actor_matrices.py) and [test_engine_artifacts_realism.py](../../tests/unit/bundle/test_engine_artifacts_realism.py)

Load step 2: the score tables and the embeddings.

| Function | What it does | Called by |
|---|---|---|
| `load_pitcher_sim` | Returns the index and the dense matrix, the matrix from its shared view when one exists. It never parses the large `sims` JSON. `({}, None)` without the file. | `EngineArtifacts.load` |
| `load_actor_sim` | Loads each score table that `actor_sim/manifest.json` names, the matrix from its shared view when one exists. | `EngineArtifacts.load` |
| `load_actor_embeddings` | Loads each actor's file. The keys become a key-to-row index. The vectors, means and deviations come from the shared views when all three exist. | `EngineArtifacts.load` |
| `ACTOR_TABLES` | The actor-to-table map: batter, catcher, fielder, baserunner, manager and pitcher_steal. | `load_actor_embeddings`, `export_actor_embeddings.py` |

### `bundle/read_documents.py`

[Source](../../bundle/read_documents.py) · 165 lines · Tests: [test_bundle_worker_and_boot.py](../../tests/unit/bundle/test_bundle_worker_and_boot.py), [test_park_geometry_builder.py](../../tests/unit/bundle/test_park_geometry_builder.py), [test_fence_stage.py](../../tests/unit/bundle/test_fence_stage.py), [test_fence_check.py](../../tests/unit/bundle/test_fence_check.py), [test_receiving_ratio.py](../../tests/unit/bundle/test_receiving_ratio.py)

Load step 2: the documents, and the lookups the draws apply to them at draw time. The
park and receiving exports import their grid from here, so the build and the draw share
one definition.

| Function | What it does | Called by |
|---|---|---|
| `read_json` | A JSON document, or None when the file is absent. | `EngineArtifacts.load`, `read_scores.load_actor_sim`, `build_park_geometry` |
| `IBB_RATES_FILE` / `VENUE_RUN_FACTORS_FILE` / `read_reference_rows` | The two reference file names; the `rows` of one file, or None when it is absent. | `EngineArtifacts.load`; the file names also `export_reference_tables.py` |
| `ibb_rates_from_rows` | The intentional-walk share per (runners, outs, late, close) cell. None when no row has an opportunity. | `EngineArtifacts.load`, `production_factory._load_ibb_rates` |
| `venue_run_factors_from_rows` | The `(venue_id, season)` to factor map, keeping the factors from 0.5 to 2.0. None when none is left. | `EngineArtifacts.load`, `production_factory._load_venue_run_factors` |
| `PARK_SECTOR_DEG` / `PARK_SPRAY_MIN` / `PARK_SPRAY_MAX` / `PARK_N_SECTORS` | The park grid: 10-degree sectors from −55 to +55, eleven in all. | `export_park_geometry.py`, `validation/fence_check.py` |
| `sector_of` / `park_sector` / `sector_midpoint` | The sector of each spray angle; the sector of one angle (only a test calls it); a sector's middle angle. | `sector_of`: `build_geometry_document`, `validation/fence_check.py`. `sector_midpoint`: `published_at` |
| `carry_design` / `carry_predict` | The carry model's design matrix, a quadratic in exit velocity and launch angle; the modelled carry of one ball. | `carry_design`: `export_park_geometry.py`. `carry_predict`: [`simulation/draws/sampler.py`](../../simulation/draws/sampler.py) |
| `group_key` / `parse_group_key` / `group_for_season` | A season group's key, `"FIRST-LAST"`; its two seasons; the group that holds a season, else the latest. | `group_key`: `build_geometry_document`. `parse_group_key`: `simulation/draws/sampler.py`. `group_for_season`: `validation/fence_check.py` |
| `RECV_PZ_EDGES` | The pitch-height edges of the blocking cells: 0.5, 1.0 and 1.5 feet. | `recv_block_cell`, `export_catcher_receiving.py` |
| `recv_zone_group` | The zone group of every pitch: 1 the heart (zone 5), 2 the in-zone edge, 3 outside (zones 11–14), 0 unknown. | [`simulation/draws/sampler.py`](../../simulation/draws/sampler.py) |
| `recv_block_cell` | The blocking cell of every pitch, 0 to 7: four pitch-height buckets times in the zone or not. −1 when the geometry or zone is unknown. | `simulation/draws/sampler.py` |

`EngineArtifacts.load` reads `park_geometry.json` and `receiving.json` whole, through
`read_json`. The draws apply the lookups above to them.

### `bundle/worker_pools.py`

[Source](../../bundle/worker_pools.py) · 360 lines · Tests: 30 test files, among them [test_engine_artifacts_shared_memory.py](../../tests/unit/bundle/test_engine_artifacts_shared_memory.py), [test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py) and [test_uncaught_strike_three.py](../../tests/unit/pools/test_uncaught_strike_three.py); the [file index](file-index.md) lists all

Load step 3: the pool classes a worker draws from, and the columns of each pool that the
workers share. An optional column is None on a bundle exported before the column existed.
Its reader then stays neutral, unless the column's comment says otherwise.

| Function | What it does | Called by |
|---|---|---|
| `HandPool` | One batter hand's pitch pool: geometry, situation, pitcher, batter, season, outcome type, recency. Optional: catcher, got-away, batting side, pitch count, times through the order, batted-ball row, zone, `game_ymd`. | `load_pitch_pools`, `synthetic_bundle.pitch_pool`; the pitch and pitch-result draws |
| `BattedBallPool` | One batter hand's batted-ball pool: geometry, situation, batter, season, event, hits, outs, recency, and the optional columns of the parquet. | `load_battedball_pools`, `synthetic_bundle.battedball_pool`; the fielding draw, the fence stage, the advancement draws |
| `StealPool` | One target base's steal opportunity pool. A missing pickoff column becomes all zeros, so the draw stages no pickoff. | `load_steal_pools`, `synthetic_bundle.steal_pools`, `simulation/draws/sampler.py`, `validation/running_game_replay.py` |
| `AdvancementPool` | One runner decision's opportunity pool, attempted or not. | `load_advancement_pools`, `synthetic_bundle.advancement_pools` |
| `ChangePool` | The pitching-change opportunity pool. | `load_change_pool`, `synthetic_bundle.change_pool` |
| `STEAL_PITCH_CLASSES` / `STEAL_PITCH_CLASS_CODE` | The six pitch classes and their codes, 1 to 6. Code 0 means no class: a pickoff row. | `simulation/draws/sampler.py`, `synthetic_bundle`, `scripts/steal_pool_rebuild/` |
| `steal_pitch_class_codes` | Maps the exported class names to int8 codes, once per distinct name. An unknown name reads 0 and logs a warning. | `load_steal_pools` |
| `HAND_POOL_SHAREABLE_ATTRS` and the five other `*_SHAREABLE_ATTRS` tuples | The numeric columns of each pool, and the arrays of each actor embedding, that the parent places in shared memory. | `EngineArtifacts.extract_shared_arrays` |

**Watch out:** the text columns (`HandPool.outcome_type`, `BattedBallPool.event`,
`p_throws`) cannot go through shared memory. Every worker reads them from disk.

---

## The in-memory bundle

### `bundle/synthetic_bundle.py`

[Source](../../bundle/synthetic_bundle.py) · 645 lines · Tests: 27 test files, among them [test_synthetic_bundle.py](../../tests/unit/bundle/test_synthetic_bundle.py), [test_band_arithmetic.py](../../tests/acceptance/test_band_arithmetic.py) and [bench_simulation.py](../../tests/performance/bench_simulation.py); the [file index](file-index.md) lists all

A small `EngineArtifacts` built from a few numpy arrays, in the production loader's shape.
The no-database tests and the batch runner's no-database factory draw from it. They draw
through the production sampler and the production loop; only the rows are synthetic. A
batted-ball row states only the forced movement of the runners. The advancement draws
decide the rest.

| Function | What it does | Called by |
|---|---|---|
| `synthetic_artifacts` | The general builder: both hands' pitch pools, one batted-ball pool for both hands, and optional advancement, steal and change pools. | `league_artifacts`, `fixed_play_artifacts`, the tests |
| `league_artifacts` | The league-average bundle: every count, every base-out cell, the advancement pools and the change pool. A game drawn from it plays realistic baseball. | `batch_runner.rng_driven_machine_factory`, `validation/replay_chi_squared.py`, `scripts/behaviour_fingerprint.py`, `synthetic_sampler`, the tests |
| `fixed_play_artifacts` | One event in every base-out cell with its forced movement, and no advancement pools. It gives a unit test a deterministic play. | the tests |
| `synthetic_sampler` | A `FullPoolSampler` over a bundle, the league bundle by default. | `replay_chi_squared.py`, the tests |
| `pitch_pool` / `battedball_pool` / `inplay_rows` / `canonical_transition` / `PlayRow` | A pitch pool with one weighted row per (count, outcome); a batted-ball pool from `PlayRow` rows; one weighted row per (base-out cell, event) over the 24 cells; an event's forced movement from a cell; one synthetic batted-ball row. | `synthetic_artifacts`, `fixed_play_artifacts`, the tests |
| `advancement_pools` / `steal_pools` / `change_pool` | Three-row opportunity pools weighted to given rates; the steal pools by pitch class (or the single pre-pitch shape), with optional pickoff rows; the change pool over every cell the draw reads. | `synthetic_artifacts`, the tests |
| `LEAGUE_PITCH_MODEL` / `LEAGUE_INPLAY_MODEL` / `DEFAULT_ADVANCEMENT_RATES` / `DEFAULT_CHANGE_RATES` / `STEALABLE_CLASSES` | The league mixes and rates the builders use by default; the three pitch classes runners steal on. | the builders; `LEAGUE_INPLAY_MODEL`: `batch_runner._inplay_model_for` |

**Watch out:**

- Do not add a test-only draw path. The suite certifies the code production runs only
  because the tests draw through the production sampler.
- The bundle has no pitcher score table, no actor score table, no embedding, no park
  geometry and no receiving document. Every actor factor stays neutral, and the fence stage
  stays off.
- Its pitch pool has no `bb_row`, so no ball is born on the pitch. The in-play path draws
  the ball from the batted-ball pool.
