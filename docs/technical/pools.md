# Play pools

The `pools/` folder builds the play pools: the tables of real plays that the simulator's
draws sample. A pool is a DuckDB table in the `sim` schema. Each row is one real event,
such as a pitch or a ball in play. A draw keeps the rows that fit the live situation and
picks one row by weight. The folder also builds the intentional-walk rates. It checks the
pitch pool's labels against real plate appearances.

The folder has no command of its own. The nightly recipe, `build_all` in
[`profiles/build_profiles.py`](../../profiles/build_profiles.py), calls the pool builders
after the profile steps ([Player profiles](profiles.md)). The stolen-base pool reads the
profile tables, so the profiles come first. The nightly job runs the recipe as
`python -m profiles.build_profiles --seasons <the current year>`. The step after is the
bundle build. It exports the pools into the files the sampler reads ([The bundle](bundle.md)).
The table layouts are on the [database page](database.md#play-pools-sim). The
plate-appearance situations are not a pool: `profiles/build_at_bat_situations.py` builds them.

## The steps, and the file of each

Each of the five season pools runs the same five steps. The intentional-walk rates use
three of them. Five shared files hold the steps, and the six builders call them.
`pools/__init__.py` lists the files by step.

| Step | File | What it does |
|---|---|---|
| The run: the order of the builds, and the command | [`profiles/build_profiles.py`](../../profiles/build_profiles.py) (`build_all`), on the [profiles page](profiles.md) | Calls the six builders below in this order, after the profile steps. |
| 1. Choose (shared) | [`choose_seasons.py`](#poolschoose_seasonspy) | The pool window, the reference season and the seasons a build writes. |
| 2. Weight (shared) | [`weight_by_recency.py`](#poolsweight_by_recencypy) | The recency weight of each row. The re-weight of the seasons a build keeps. |
| 3. Replace (shared) | [`replace_pool_rows.py`](#poolsreplace_pool_rowspy) | The delete and the insert of a pool's seasons, in one transaction. |
| 4. Label (shared) | [`label_game_state.py`](#poolslabel_game_statepy) | The SQL of the base state and the score margin in each row. |
| 5. Record (shared) | [`record_builds.py`](#poolsrecord_buildspy) | The builder version. The build record of each pool and season. |
| Build 1 | [`build_pitch_pool.py`](#poolsbuild_pitch_poolpy) | `sim.pitch_pool`: one row per clean pitch. |
| Build 2 | [`build_batted_ball_pool.py`](#poolsbuild_batted_ball_poolpy) | `sim.outcome_pool`: one row per ball in play, from the pitch pool. |
| Build 3 | [`build_stolen_base_pool.py`](#poolsbuild_stolen_base_poolpy) | `sim.stolen_base_pool`: one row per steal attempt. |
| Build 4 | [`build_steal_opportunity_pool.py`](#poolsbuild_steal_opportunity_poolpy) | `sim.steal_opportunity_pool`: one row per pitch with a runner who can steal, and the pickoff rows. |
| Build 5 | [`build_advancement_pool.py`](#poolsbuild_advancement_poolpy) | `sim.advancement_opportunity_pool`: one row per runner decision on a ball in play, from the batted-ball pool. |
| Build 6 | [`build_ibb_rates.py`](#poolsbuild_ibb_ratespy) | `sim.ibb_rates`: the intentional-walk rate of each cell, over the pool window. |
| Beside the build: the check | [`check_pool_labels.py`](#poolscheck_pool_labelspy) | The pitch pool's count chain against real plate appearances. The nightly build does not run it. |

Between builds 5 and 6, the recipe runs a profile step, `fill_outfield_arm_block`. It fills
the fielders' arm columns from the advancement pool.

Each builder runs the shared steps its own way:

| Build | 1. Choose | 2. Weight: the season the weight reads | 3. Replace | 4. Label | 5. Record |
|---|---|---|---|---|---|
| Pitch pool | `seasons_to_build` | the year of the game date (`SEASON_OF_ROW`) | the seasons | the base state, the score margin | yes |
| Batted-ball pool | `seasons_to_build` | the pitch pool's `season` | the seasons | none | yes |
| Stolen-base pool | `seasons_to_build` | `raw.pitches.season` | the seasons | the base state, the score margin | yes |
| Steal-opportunity pool | `seasons_to_build` | `raw.pitches.season`; `raw.play_events.season` for a pickoff row | the seasons | the score margin | yes |
| Advancement pool | `seasons_to_build` | the batted-ball pool's `season` | the seasons | none | yes |
| Intentional-walk rates | `last_n_seasons` only | none | the whole table | the base state | none |

## The terms

| Term | Meaning |
|---|---|
| **Pool** | A table of real plays that one draw samples. The drawn row is the play: the simulator never adjusts it. |
| **Opportunity pool** | A pool with one row per chance to act, taken or not. The rows with no attempt give the draw its denominator. One draw then answers "does he go" and "safe or out" together. |
| **Pool window** | The four newest seasons in `sim.pitch_pool` (`RECENCY_FLOOR_SEASONS`), 2023 to 2026 today. The bundle exports these seasons. The tables hold every season a run built. |
| **Clean pitch** | A `raw.pitches` row with `data_quality_flag = FALSE`. Every pool reads clean pitches only. |
| **Pitch class** | The pitch pool's `outcome_type`: `ball`, `called_strike`, `swinging_strike`, `foul`, `in_play` or `hit_by_pitch`. The simulator's count machine reads it. |
| **Cell** | One combination of the values a draw filters on exactly. The intentional-walk cell is the base state, the outs, a late inning and a close score. |
| **runners_state** | A number from 0 to 7 for the occupied bases. First counts 1, second 2 and third 4, added together. |
| **Score margin** | `score_diff`: the batting side's lead in runs, clamped to −5 to +5. |
| **Got-away** | A pitch the catcher did not hold: a wild pitch, a passed ball or an uncaught third strike. |
| **Pickoff row** | A steal-opportunity row for a pickoff out or error whose plate appearance holds no pitch of its pair. It sits at a 0-0 count. |
| **Recency weight** | The draw weight a row carries for the age of its season. Each row stores it in `recency_weight`. |
| **Reference season** | The season a recency weight counts age from. It is the newest season a run asks for, or a newer one in any build record. |
| **Build record** | One row of `sim.pool_build_metadata` per pool and season. It holds the pool's row count, the source watermark, the source row count, the reference season and the builder version. |
| **Source watermark** | The newest `game_date` among a season's clean pitches. The build record stores it. |
| **Builder version** | `POOL_BUILDER_VERSION`, `sim554.1` today. Raise it with any formula change to a pool's SELECT. |
| **Incremental gate** | The check that skips a season whose source and builder have not changed since its build record. A build with `incremental` writes only the stale seasons. |
| **The pools' transaction** | One DuckDB transaction around a build's delete and insert of its seasons (SIM-661). A failed insert leaves the old rows in place. |
| **Positional insert** | An `INSERT` with no column list. The SELECT's column order must match the table's order in `db/schemas/02_duckdb_schema.sql`. |
| **Count chain** | The walk through the twelve ball-strike counts, 0-0 to 3-2. At each count, the pitch class moves the count or ends the plate appearance. Its solution is the rates a sampler produces when it draws each class at the pool's own share. |
| **Label check** | The comparison of the count chain with real plate appearances. The real side reads `events`, not the pool's classes, so a wrong class opens a gap. |

## How it fits together

### Which draw samples each pool

| Table | Bundle files | The draw that samples it | Other readers |
|---|---|---|---|
| `sim.pitch_pool` | `pitch_pool/{L,R}.*`, one set per batter hand | the pitch draw (`draw`, `simulation/draws/sampler.py`) and the pitch-result draw (`_result_draw`, `simulation/draws/sampler.py`) | the batted-ball pool and the two steal pools; the pitching-change and catcher-receiving exports; the pitch-to-pitch engine; the actor score tables; the label check |
| `sim.outcome_pool` | `battedball_pool/{L,R}.*` | the fielding draw (`battedball_draw`, `simulation/draws/sampler.py`). The pitch-result draw's batted ball is a row of this pool, found through `pitch_pool/{L,R}.bb_row.npy`. | the advancement pool; the park-geometry export; the batted-ball engine; the actor score tables |
| `sim.steal_opportunity_pool` | `steal_pool/{2,3}.*`, one set per target base | the pickoff draw (`pickoff_draw`) and the steal draw (`steal_draw`), in `simulation/draws/sampler.py` | the steal-pool rebuild's checks; `validation/pool_window_census.py`; `validation/running_game_replay.py` |
| `sim.advancement_opportunity_pool` | `advancement_pool/{key}.*`, one set per decision | the advancement draw (`advancement_draw`, `simulation/draws/sampler.py`) | the outfield arm block (`fill_outfield_arm_block`, `profiles/fill_late_columns.py`); `validation/pool_window_census.py` |
| `sim.ibb_rates` | `ibb_rates.json` | the intentional walk (`_should_issue_ibb`, `simulation/game/play_game.py`) | none |
| `sim.stolen_base_pool` | none | none | none |

### The nightly order

1. The `nightly-rebuild` job runs
   [`operations/jobs/nightly_rebuild.sh`](../../operations/jobs/nightly_rebuild.sh) at
   08:00 UTC, in the `jobs` container ([Operations](operations.md#operationsjobsnightly_rebuildsh)).
2. The script runs `python -m profiles.build_profiles --seasons ${YEAR}`: the current UTC
   year only.
3. `build_all` builds the profiles and the defensive metrics.
4. `build_pitch_pool` writes the pitch pool from `pg.raw.pitches`.
5. `build_outcome_pool` writes the batted-ball pool from the pitch pool's in-play rows.
6. `build_stolen_base_pool` writes the steal attempts. It joins the pitch pool and the
   runner and catcher profile tables.
7. `build_steal_opportunity_pool` writes the steal opportunities and the pickoff rows. It
   joins the pitch pool.
8. `build_advancement_opportunity_pool` writes the advancement pool from the batted-ball pool.
9. `fill_outfield_arm_block` fills the fielders' arm columns from the advancement pool.
10. `build_ibb_rates` rewrites the intentional-walk rates over the pool window.
11. `build_at_bat_situations` writes the plate-appearance situations.
12. The script runs `python -m bundle.build_bundle --what all`, which exports the pools.

Steps 4 to 8 pass `incremental=True`, except on `--full-rebuild`. A full rebuild deletes
the seasons' `derived.*` rows first (`delete_seasons` in `profiles/clear_seasons.py`). It
leaves the `sim.*` pools alone: each pool build deletes its own seasons. When a build
raises, the command fails. The script's `set -eu` then stops it before the bundle step,
so the published bundle keeps its pools.

### Inside one pool build

1. `seasons_to_build` reads the reference season from the full season list
   (`canonical_ref_season`).
2. With `incremental`, the gate keeps only the stale seasons (`seasons_needing_rebuild`).
3. `reweight_to_reference` gives the rows of every other season the reference season's weight.
4. With no stale season, the build logs "all seasons fresh" and returns.
5. The builder writes its INSERT. The SELECT carries the recency weight and the label SQL.
6. `replace_pool_rows` deletes the seasons' rows and runs the INSERT, in one transaction.
7. `record_pool_build` writes one build record per season built.

In the nightly build, steps 3 and 7 run outside the pools' transaction. Each of them
commits on its own. When a rebuild script holds its own transaction, all seven steps run
inside it.

**The gate.** A season is fresh only when three things hold:

* the build record's watermark is not older than the newest `game_date` of the season's
  clean pitches;
* the build record's source row count equals the current count;
* the build record names the running `POOL_BUILDER_VERSION`.

A season with no build record, or with no watermark on either side, is stale. A missing
`sim.pool_build_metadata` table makes every season stale. The row count catches a late game
or a double-header on a date already seen. Such a row does not move the newest date.

**The recency weights.** The weight is 2.0 for the reference season and the season before.
Each older season takes ×0.75, with a floor of 0.25. With 2026 as the reference season, the
pool window reads:

| Season | 2026 | 2025 | 2024 | 2023 |
|---|---|---|---|---|
| Weight | 2.0 | 2.0 | 1.5 | 1.125 |

The older seasons read 0.84, 0.63, 0.47, 0.36 and 0.27, then 0.25.

The first nightly of a new year takes that year as the reference season. The year has no
game yet. Step 3 then moves every older row one step down. With 2027 as the
reference, 2026 reads 2.0, 2025 1.5, 2024 1.125 and 2023 0.84. The second UPDATE of step 3
gives the older seasons' build records the new reference.

**The export into the bundle.** The bundle build opens the DuckDB file read-only. It takes
the pool window from `last_n_seasons` and writes one file set per pool. The export copies
each row's stored recency weight. No pool INSERT has an ORDER BY, so each build stores the
rows in a new order. The pitch-pool, batted-ball and advancement exports keep that stored
order ([The bundle](bundle.md)).

**The two rebuild scripts.** `scripts/rebuild_pitch_pool.py` and
`scripts/rebuild_steal_pool.py` rebuild one pool over named seasons
([Scripts](scripts.md#the-pool-rebuilds)). Each calls its builder with `incremental=False`
and `own_transaction=False`. By default, each script holds one transaction around the
build and its checks. A failed check then rolls the build back. Each script checks
the builder version it was written for (`EXPECTED_BUILDER`). The steal-pool script expects
`sim554.1`. The pitch-pool script expects `sim553.1`, so it stops at its pre-flight today.

**Docker.** [docker-compose.yml](../../docker-compose.yml) mounts `./pools` into the `app`,
`live` and `jobs` services, and the image copies it too. The nightly job runs the mounted
copy at its next start, with no image rebuild.

## Change the code safely

**The order of the builds.**

* The pitch pool builds first. The batted-ball pool and the two steal pools join it. The
  intentional-walk rates take their window from it.
  [test_ibb_rates.py](../../tests/unit/pools/test_ibb_rates.py) pins the pitch pool before
  the rates. No test pins it before the other pool builds.
* The pools build after the profiles: the stolen-base pool reads the runner and catcher
  profile tables.
* The advancement pool reads the batted-ball pool, so it builds after it.
* `fill_outfield_arm_block` reads the advancement pool, so it runs after it.
  [test_outfield_arm_block.py](../../tests/unit/profiles/test_outfield_arm_block.py) and
  [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)
  pin that order in the source of `build_all`.

**The positional inserts.** Every INSERT in this folder has no column list. A new column
goes last: in the DDL, in a numbered DuckDB migration and in the SELECT, together. The
[database page](database.md) holds the migration rule. These tests run a builder against
the real DDL, so a column out of order fails them:

* [test_foul_tip_strike_three.py](../../tests/unit/pools/test_foul_tip_strike_three.py): the pitch pool;
* [test_transition_pool.py](../../tests/unit/bundle/test_transition_pool.py): the batted-ball and advancement pools;
* [test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py): the steal-opportunity pool;
* [test_ibb_rates.py](../../tests/unit/pools/test_ibb_rates.py): the intentional-walk rates.

[test_draw_conditioning.py](../../tests/unit/bundle/test_draw_conditioning.py) checks the order
of the pitch pool's last columns, in the SELECT and in the DDL. No test builds the
stolen-base pool.

**The pools' transaction (SIM-661).** A builder's DELETE and INSERT go through
`replace_pool_rows`, never as two bare statements. A caller inside its own transaction
passes `own_transaction=False`. Every pool table has a primary key, and a rebuild inserts
the same keys again. DuckDB 1.1, the host's, refuses that in one transaction ("Duplicate
key"). The container's DuckDB 1.5 accepts it, so run the pool builds in the container.
[test_replace_pool_rows.py](../../tests/unit/pools/test_replace_pool_rows.py) guards the
rule.

**The builder version.** Raise `POOL_BUILDER_VERSION` with any formula change to a pool's
SELECT. The watermark sees only the source rows, so without the raise the gate skips the
change. The gate checks only the seasons a run passes, and the nightly passes the current
season. So a raised version rebuilds only the current season at night. Rebuild the older
seasons with `--seasons 2017 … 2026 --full-rebuild`. The watermark reads `pg.raw.pitches`
for every pool, never the pitch pool. So the gates of the pools built on the pitch pool
cannot see a rebuild of the pitch pool alone.
[test_pool_recency_and_incremental_rebuild.py](../../tests/unit/pools/test_pool_recency_and_incremental_rebuild.py)
guards the gate.

**The stored weights.** Each row stores its recency weight, and the bundle exports the
stored weight. A script that writes pool rows outside `seasons_to_build` must write them
at the reference season of the build records. Otherwise the next nightly rewrites them. A
run that names a future season by mistake (`--seasons 2028`) moves the reference, and
every pool row with it. To undo it, set `recency_ref_season` back in
`sim.pool_build_metadata`. The next nightly then rewrites the weights.
[test_pool_recency_and_incremental_rebuild.py](../../tests/unit/pools/test_pool_recency_and_incremental_rebuild.py)
guards the year turn.

**No cutoff in a pool.** No pool build takes a cutoff date, so a pool holds every play of
its seasons. The one-cutoff rule of the profile tables (one `asof_date` stamp per table)
does not reach the pools. A backtest drops the later plays at draw time, through each
row's game date (`set_asof`, `simulation/draws/sampler.py`).
[test_pool_cutoff.py](../../tests/unit/pools/test_pool_cutoff.py) guards that cutoff. The
intentional-walk rates have no game date, so no cutoff can cut them.

**A migration of a pool table.** The nightly job applies no DuckDB migration. Apply
migration 0031 only through `scripts/rebuild_steal_pool.py --apply-migration`.
[test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py) and
[test_steal_pool_rebuild.py](../../tests/unit/pools/test_steal_pool_rebuild.py) guard the rule.

---

## The package

### `pools/__init__.py`

[Source](../../pools/__init__.py) · 28 lines · Tests: none

The package docstring only. It lists the five steps, the six builders in run order and the
label check. It names the steps before and after. Import every name from its own module.

---

## The shared steps

### `pools/choose_seasons.py`

[Source](../../pools/choose_seasons.py) · 131 lines · Tests: [test_pool_recency_and_incremental_rebuild.py](../../tests/unit/pools/test_pool_recency_and_incremental_rebuild.py), [test_park_factors.py](../../tests/unit/profiles/test_park_factors.py), [test_filter_cells.py](../../tests/unit/validation/test_filter_cells.py), [test_tools_follow_the_pool_window.py](../../tests/unit/validation/test_tools_follow_the_pool_window.py), [test_pool_label_check.py](../../tests/acceptance/test_pool_label_check.py)

Step 1, choose. The seasons a build covers, and the reference season it weighs them
against.

| Function | What it does | Called by |
|---|---|---|
| `RECENCY_FLOOR_SEASONS` | The size of the pool window: 4 seasons. `POOL_WINDOW` in `tests/acceptance/bands.py` must name as many. | `last_n_seasons`; `scripts/pitch_pool_rebuild/preflight.py`, `scripts/steal_pool_rebuild/preflight.py`, `validation/measure_filter_cells.py`, `validation/pool_window_census.py`; the acceptance label check |
| `last_n_seasons` | The `n` newest seasons in `sim.pitch_pool`, oldest first. With the default `n`, the pool window. | `bundle/build_bundle.py`, `build_ibb_rates`, `scripts/rebuild_pitch_pool.py`, `scripts/rebuild_steal_pool.py`, `validation/balanced_game_set.py`, `validation/pool_window_census.py`, `validation/fence_check.py`, `validation/measure_filter_cells.py`, the acceptance label check |
| `canonical_ref_season` | The reference season: the newest season asked for, or a newer `recency_ref_season` of any build record. With no build-record table, the newest season asked for. | `seasons_to_build` |
| `seasons_to_build` | Returns the seasons to write and the reference season, or None when every season is fresh. The reference reads the full season list, before the gate narrows it. The function re-weights the other seasons first (`reweight_to_reference`). `season_expr` is the SQL season the build's weight reads. | the five season builders |
| `seasons_needing_rebuild` | The incremental gate: the stale seasons of one pool. | `seasons_to_build` |

**Watch out:** `canonical_ref_season` reads the build records of every pool. So the pools
of one run share one reference season, and a fresh pool still takes a new reference.

### `pools/weight_by_recency.py`

[Source](../../pools/weight_by_recency.py) · 84 lines · Tests: [test_pool_recency_and_incremental_rebuild.py](../../tests/unit/pools/test_pool_recency_and_incremental_rebuild.py), [test_recency_walk_forward.py](../../tests/unit/pools/test_recency_walk_forward.py), [test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py)

Step 2, weight. The weight a row carries for the age of its season.

| Function | What it does | Called by |
|---|---|---|
| `RECENCY_RECENT_SEASONS`, `RECENCY_DECAY`, `RECENCY_FLOOR`, `RECENCY_PEAK` | 2 seasons at the peak, the reference included; ×0.75 a season after them; a floor of 0.25; a peak of 2.0. | `recency_weight`, `recency_weight_sql` |
| `recency_weight` | The recency weight of a season against a reference season, in Python. | the tests: the oracle of `recency_weight_sql` |
| `recency_weight_sql` | The same formula as a SQL `CASE` over a season expression. | the five season builders; `reweight_to_reference` |
| `reweight_to_reference` | Rewrites the weight of every row outside the rebuilt seasons, where it differs from the reference season's weight. A second UPDATE gives those seasons' build records the new reference. It returns the number of pool rows rewritten. | `seasons_to_build` |

**Watch out:** each UPDATE writes only the rows that differ, so a night with no move
writes nothing. With no build-record table, the second UPDATE is skipped.

### `pools/replace_pool_rows.py`

[Source](../../pools/replace_pool_rows.py) · 51 lines · Tests: [test_replace_pool_rows.py](../../tests/unit/pools/test_replace_pool_rows.py)

Step 3, replace: the pools' transaction (SIM-661). A failed insert, or a crash between the
two statements, leaves the old rows in place.

| Function | What it does | Called by |
|---|---|---|
| `replace_pool_rows` | Deletes the rows of `seasons` from `sim.<pool>`, then runs the insert. `seasons` None deletes every row. With `own_transaction` (the default), it opens a transaction. It commits when both statements succeed and rolls back when either raises. Without it, the function runs the two statements bare. | the six builders |

**Watch out:** DuckDB refuses a nested `BEGIN`. A caller inside its own transaction must
pass `own_transaction=False`. If it does not, the `BEGIN` fails before the delete, so no
row is lost. Under the pitch-pool script's `--no-transaction`, the two statements run in
autocommit. An error in the middle of the insert then leaves the seasons deleted.

### `pools/label_game_state.py`

[Source](../../pools/label_game_state.py) · 20 lines · Tests: none of its own; the builder tests run its SQL

Step 4, label. The game state each pool row stores.

| Function | What it does | Called by |
|---|---|---|
| `sql_runners_state` | The SQL of `runners_state`: 1 for a runner on first, 2 on second, 4 on third, added together. `q` prefixes the column names. | `build_pitch_pool`, `build_stolen_base_pool`, `build_ibb_rates` |
| `sql_score_diff` | The SQL of the score margin: the batting side's lead, clamped to −5 to +5. `q` prefixes the column names. | `build_pitch_pool`, `build_stolen_base_pool`, `build_steal_opportunity_pool` |

**Watch out:** `raw.play_events` stores its own `runners_state`. The intentional-walk
numerator and the pickoff rows read that column, not this SQL.

### `pools/record_builds.py`

[Source](../../pools/record_builds.py) · 80 lines · Tests: [test_pool_recency_and_incremental_rebuild.py](../../tests/unit/pools/test_pool_recency_and_incremental_rebuild.py), [test_park_factors.py](../../tests/unit/profiles/test_park_factors.py), [test_profile_data_additions.py](../../tests/unit/profiles/test_profile_data_additions.py), [test_draw_conditioning.py](../../tests/unit/bundle/test_draw_conditioning.py), [test_hit_by_pitch.py](../../tests/unit/simulation/test_hit_by_pitch.py), [test_foul_tip_strike_three.py](../../tests/unit/pools/test_foul_tip_strike_three.py), [test_steal_pool_rebuild.py](../../tests/unit/pools/test_steal_pool_rebuild.py)

Step 5, record. The builder version, and one build record per pool and season. The gate
reads the records. The two rebuild scripts read them back to check a rebuild.

| Function | What it does | Called by |
|---|---|---|
| `POOL_BUILDER_VERSION` | The builder version, `sim554.1`. `CHANGES.md` records what each version changed. | `seasons_needing_rebuild`, `record_pool_build`; `scripts/rebuild_pitch_pool.py`, `scripts/pitch_pool_rebuild/checks.py` and `preflight.py`, `scripts/steal_pool_rebuild/common.py` |
| `source_state` | `(MAX(game_date), COUNT(*))` of a season's clean pitches in `pg.raw.pitches`: the watermark and the source row count. | `seasons_needing_rebuild`, `record_pool_build`; `scripts/steal_pool_rebuild/preflight.py` |
| `record_pool_build` | Inserts or replaces the build record of each season built. The record's `row_count` is the pool's own row count for the season. | the five season builders |
| `read_pool_builds` | One pool's build records, as `season → (columns…)`, in season order. | `scripts/pitch_pool_rebuild/checks.py`, `scripts/steal_pool_rebuild/checks.py` and `preflight.py` |
| `pool_builder_versions` | One pool's builder version per season. | `scripts/rebuild_pitch_pool.py`, `scripts/rebuild_steal_pool.py`, `scripts/pitch_pool_rebuild/checks.py` and `preflight.py`, `scripts/steal_pool_rebuild/checks.py` and `preflight.py` |

**Watch out:** the build record follows the pools' transaction. With `own_transaction=False`
it joins the caller's transaction instead.

---

## The pool builders

Each builder is a plain function. It takes the open DuckDB connection, with Postgres
attached read-only as `pg`. Each season builder takes `seasons`, `incremental` and the
keyword `own_transaction`, and calls the five shared steps.

### `pools/build_pitch_pool.py`

[Source](../../pools/build_pitch_pool.py) · 186 lines · Tests: [test_replace_pool_rows.py](../../tests/unit/pools/test_replace_pool_rows.py), [test_uncaught_strike_three.py](../../tests/unit/pools/test_uncaught_strike_three.py), [test_foul_tip_strike_three.py](../../tests/unit/pools/test_foul_tip_strike_three.py), [test_hit_by_pitch.py](../../tests/unit/simulation/test_hit_by_pitch.py), [test_draw_conditioning.py](../../tests/unit/bundle/test_draw_conditioning.py), [test_park_factors.py](../../tests/unit/profiles/test_park_factors.py), [test_pool_recency_and_incremental_rebuild.py](../../tests/unit/pools/test_pool_recency_and_incremental_rebuild.py)

Build 1: `sim.pitch_pool`, one row per clean pitch. The pitch draw and the pitch-result
draw sample it. The batted-ball pool and the two steal pools read it, so it builds first.

| Function | What it does | Called by |
|---|---|---|
| `build_pitch_pool` | Replaces the seasons' rows with one row per clean pitch. Each row adds the `pitch_id` key: the game, then the at-bat and the pitch number, each padded to three digits. It adds `runners_state`, the score margin and the pitch class. It adds the previous pitch's speed, movement and result code (`type`), in the same plate appearance. It adds the recency weight, the catcher (`fielder_2`) and the got-away label. Last come the batting side (`bat_home`) and the two fatigue columns. | `build_all`; `scripts/rebuild_pitch_pool.py` |
| `SEASON_OF_ROW` | The season a row's recency weight reads: the year of its game date. The gate's re-weight reads the same expression. | `build_pitch_pool` |
| `SQL_GOT_AWAY` | The got-away label. It is TRUE on the parser's wild-pitch or passed-ball flag. It is also TRUE on a strikeout's last pitch whose description names either one. | `build_pitch_pool`; `scripts/pitch_pool_rebuild/common.py` |

The build takes three expressions from `profiles/sql.py`. `SQL_OUTCOME_TYPE` gives the
pitch class: a hit by pitch first, then the `type` code. A two-strike foul tip or foul
bunt reads `swinging_strike`, strike three. `SQL_PITCHER_PITCH_COUNT` gives the pitcher's
pitches in the game before the plate appearance. `SQL_TIMES_THROUGH_ORDER` gives his times
through the order: a new time every nine plate appearances he faces.

**Flags:** none in the build. The loop reads the got-away label under `SIM_GOT_AWAY`
(default 0, production 1). It reads the times through the order under
`SIM_FATIGUE_TTO_SIGMA` (default 0, production 0.5).

**Watch out:** `SQL_OUTCOME_TYPE` has no `ELSE`, so an unknown `type` code yields NULL.
The NOT NULL `outcome_type` column then refuses the insert, and the season keeps its old
rows. The `stand` column is the side the batter hit from in this plate appearance, never
`S`. Never key on `bat_hand`: it is the declared side, `S` for a switch hitter. The WHERE
runs before the windows. So the previous pitch and the fatigue columns count clean pitches
only.

### `pools/build_batted_ball_pool.py`

[Source](../../pools/build_batted_ball_pool.py) · 253 lines · Tests: [test_transition_pool.py](../../tests/unit/bundle/test_transition_pool.py), [test_pool_pull_relative_spray.py](../../tests/unit/pools/test_pool_pull_relative_spray.py), [test_etl_reload_game.py](../../tests/unit/ingest/test_etl_reload_game.py)

Build 2: `sim.outcome_pool`, one row per ball in play, with the whole base-out transition
of the play. The fielding draw samples it.

| Function | What it does | Called by |
|---|---|---|
| `build_outcome_pool` | Reads the in-play rows of `sim.pitch_pool` and joins each to its `pg.raw.pitches` row. It adds the batted ball and the positions that fielded it and made an error. It adds the hits, the outs, the runs and the recency weight. It adds the venue, the fielder, and the runners before and after. It adds each runner's and the batter's destination, and the outs check. Last come the batting side, the eight fielders, and the putout and assist position masks. | `build_all` |

The batted ball holds the exit velocity, the launch angle and two spray angles, raw and
pull-relative. It also holds the batted-ball type, the distance and the landing
point. The outs come from `events` through `sql_play_outs` (`db/statcast_codes.py`). The
destinations come from `sql_runner_dest` and `sql_batter_dest`. NULL is no runner, 0 is
retired, 1 to 3 is the base after the play, and 4 is scored. `dest_outs_consistent` is
TRUE when the retired runners and batter equal the play's outs. The masks come from
`sql_credit_mask` (`profiles/sql.py`).

**Watch out:** the outer SELECT uses `EXCLUDE` to move `bat_home`, the eight fielders and
the two masks last. That order matches the DDL. A new column goes after `assist_pos_mask`.
The pull-relative spray angle keys on `stand`. A negative value is the pull side for both
hands. The fielded and error positions match only the fielders at positions 2 to 9. A ball
the pitcher fields reads NULL. The export keeps the rows whose
`dest_outs_consistent` is FALSE; the fielding draw skips them.

### `pools/build_stolen_base_pool.py`

[Source](../../pools/build_stolen_base_pool.py) · 149 lines · Tests: no test builds the pool; [test_pool_recency_and_incremental_rebuild.py](../../tests/unit/pools/test_pool_recency_and_incremental_rebuild.py) runs the re-weight against its table

Build 3: `sim.stolen_base_pool`, one row per steal attempt of second, third or home.

| Function | What it does | Called by |
|---|---|---|
| `build_stolen_base_pool` | One row per clean pitch with a steal attempt, joined to the pitch pool for its `pitch_id`. The row holds the runner, the pitcher, the catcher, the base and the situation. It copies the runner's sprint speed and steal success rate, and the catcher's pop time and arm strength. Each comes from the same season. The pitcher's metric is NULL. | `build_all` |

The attempt and success labels are `sql_steal_attempt` and `sql_steal_success`
(`db/statcast_codes.py`). On one pitch, an attempt of home wins over third, and third over
second.

**Watch out:** the build reads `derived.baserunner_season_metrics`,
`derived.catcher_season_metrics` and `pg.raw.sprint_speed`. So it runs after the profile
steps. The computor builds the pool every night, and no code reads it. No draw, export or
script uses it (delete or wire up the data nobody reads, SIM-631).

### `pools/build_steal_opportunity_pool.py`

[Source](../../pools/build_steal_opportunity_pool.py) · 396 lines · Tests: [test_steal_pool_data.py](../../tests/unit/bundle/test_steal_pool_data.py), [test_steal_pool_rebuild.py](../../tests/unit/pools/test_steal_pool_rebuild.py), [test_steal_draw.py](../../tests/unit/bundle/test_steal_draw.py)

Build 4: `sim.steal_opportunity_pool`, one row per pitch where a steal was possible,
attempted or not, plus the pickoff rows. The pickoff draw and the steal draw sample it.

An opportunity is the lead runner and the open base ahead of him. A runner on first with
second open targets base 2. A runner on second with third open targets base 3, whether or
not first is taken. The outs are 0 to 2. Steals of home are out of scope.

| Function | What it does | Called by |
|---|---|---|
| `build_steal_opportunity_pool` | One row per opportunity pitch. The row holds the runner, the pitcher, the catcher, the target base and the situation. It holds `attempted`, `success`, the recency weight, three pickoff flags and the pitch class (`pitch_class`). The build tags each pickoff outcome on one pitch of its pair, or makes a pickoff row. | `build_all`; `scripts/rebuild_steal_pool.py` |
| `_pickoff_outcomes_cte` | The SQL of each pickoff throw in `raw.play_events`, mapped to the pair of its held runner. An out at the next base is a picked-off caught stealing (`is_adv_i`). The relation is empty when `pg.raw.play_events` is absent. | `build_steal_opportunity_pool` |
| `_require_steal_pool_0031` | Raises `RuntimeError` before the delete when the table lacks the migration-0031 columns. The message names the migration file. | `build_steal_opportunity_pool` |
| `STEAL_POOL_0031_COLUMNS` / `MIGRATION_0031` | The two columns migration 0031 adds (`pitch_class`, `is_pickoff_row`), and its file. | `_require_steal_pool_0031`; `scripts/steal_pool_rebuild/checks.py`, `migration.py`, `common.py` |

A strikeout double play counts as attempted and never as a success. A pickoff outcome is
an out or an error. When its plate appearance holds a pitch of its pair, the outcome tags
the first pitch with no attempt. An out beats an error. Otherwise the outcome becomes a
pickoff row, with `is_pickoff_row` TRUE. The row's `pitch_id` is the negative of the play
record's id. Its `pitch_number` is 0, its count 0-0 and its `pitch_class` NULL. A pickoff
row is never attempted. Its catcher comes from the nearest pitch of the same half-inning.
On a tie, the earlier plate appearance wins. With no such pitch, the catcher is NULL.

**Flags:** none in the build. `SIM_STEAL_PITCH_CLASS` (default 1) makes the loop draw the
steal after the pitch, among the rows of the drawn pitch's class. At 0, or on a bundle with
an unclassed pitch row, the loop runs one steal draw before the pitch.

**Watch out:** the pickoff rows sit at 0-0, so the simulator's pickoffs happen mostly at
0-0. The build drops the throws that fit no pair, about 0.006 a team-game. They are a
runner held at third, an out at home, and a pickoff at first with second base taken.

### `pools/build_advancement_pool.py`

[Source](../../pools/build_advancement_pool.py) · 196 lines · Tests: [test_transition_pool.py](../../tests/unit/bundle/test_transition_pool.py); the run order: [test_outfield_arm_block.py](../../tests/unit/profiles/test_outfield_arm_block.py), [test_point_in_time_runner_catcher_fielder.py](../../tests/unit/profiles/test_point_in_time_runner_catcher_fielder.py)

Build 5: `sim.advancement_opportunity_pool`, one row per runner decision on a ball in play,
attempted or not. A decision is a runner's choice to try for an extra base. The advancement
draw samples the pool, one file set per decision.

| Function | What it does | Called by |
|---|---|---|
| `build_advancement_opportunity_pool` | Builds one SELECT per decision over `sim.outcome_pool` and joins them with `UNION ALL`. Each row holds the runner, the fielder and his position, the outs and the batted ball. It holds `attempted`, `safe`, `error_extra` and the recency weight. | `build_all` |

| Scenario | Runner, from and to | The play |
|---|---|---|
| 1 | first to third | a single |
| 2 | second to home | a single |
| 3 | first to home | a double |
| 4 | third to home; second to third; first to second | a tag-up: the batter out on a fly ball, popup or line drive, with fewer than two outs |
| 5 | the batter to second; the batter to third | a single; a double |

`attempted` is TRUE when the runner reached the target, or the defence threw him out
advancing. `safe` is TRUE when he reached the target. `error_extra` is TRUE when he went
past it. A runner doubled off on a tag-up had no decision, so his row leaves the pool.

**Watch out:** the build drops the rows with no batter destination, and the rows whose
`dest_outs_consistent` is not TRUE. The loop limits these five movements in the drawn
fielding row to station to station (`_normalized_dests`, `simulation/game/play_game.py`).
Each runner then moves only as many bases as the hit, so no extra base counts twice.

### `pools/build_ibb_rates.py`

[Source](../../pools/build_ibb_rates.py) · 113 lines · Tests: [test_ibb_rates.py](../../tests/unit/pools/test_ibb_rates.py), [test_replace_pool_rows.py](../../tests/unit/pools/test_replace_pool_rows.py)

Build 6: `sim.ibb_rates`, the real intentional-walk rate of each cell. The cell is
`runners_state`, the outs, a late inning and a close score. A late inning is the seventh or
later. A close score is a margin of one run or less. The table holds at most 96 cells. The
loop rolls once per plate appearance, on its first pitch, against `issued / opportunities`.
No similarity weight applies.

| Function | What it does | Called by |
|---|---|---|
| `build_ibb_rates` | Deletes the whole table and rebuilds it over the pool window (`last_n_seasons`), whatever seasons the run builds. The numerator counts the `intent_walk` rows of `raw.play_events`. The denominator counts the pitched plate appearances at their first pitch, and the intentional walks with no pitch. `GREATEST` keeps each rate at 1 or less. With no season in the pitch pool, the table keeps its rows. | `build_all` |

The table has no season column, no build record and no recency weight. The function takes
no season list: the window comes from the pitch pool. So the first nightly of a new year
keeps the rates of the four seasons before it. The window moves when the new year's first
game reaches the pool.

**Flags:** `SIM_MANAGER` (default 0, production 1). The loop reads the rates only with a
manager wired.

**Watch out:** the table has no game date. So neither a cutoff build (`--asof`) nor the
backtest's draw-time cutoff can cut it. A cutoff build's rates read the whole pool window,
the seasons after the cutoff included.

---

## The label check

### `pools/check_pool_labels.py`

[Source](../../pools/check_pool_labels.py) · 481 lines · Tests: [test_pool_chain.py](../../tests/unit/pools/test_pool_chain.py), [test_pool_label_check.py](../../tests/acceptance/test_pool_label_check.py)

The count chain of the pitch pool, and the label check against real plate appearances. The
acceptance bands grade the simulator against the chain of the pool's own labels. A wrong
label moves that centre with the simulator, so the band reads green. The label check
counts the same rates from real plate appearances in `raw.pitches`, from `events`. The two
sides share no label, so a coding defect opens a gap. The tolerance is 0.5%.

The two sides count the same plate appearances. A plate appearance is a
`(game_pk, at_bat_number)` group with a batting event in `events`. The label check reads
the chain with `pa_only=True`: only the pool rows of such groups. The band centres keep
`pa_only=False`, because the simulator draws every pool row.

| Function | What it does | Called by |
|---|---|---|
| `solve_chain` | Solves the count chain from 0-0 in closed form. It returns how the plate appearances end: the walk, strikeout, in-play and hit-by-pitch shares. It also returns the expected pitches. A two-strike count of fouls only raises `ValueError`. | `chain_rates`; `validation/pool_window_census.py` |
| `pool_count_matrix` | The pool's class volume at each count: 12 rows by 6 classes, in rows or in summed recency weight. `pa_only` keeps the rows of real plate appearances. It raises on an unknown or NULL class, a count outside the twelve, or a count with no volume. | `chain_rates`; `validation/pool_window_census.py` |
| `chain_rates` | `solve_chain` over `pool_count_matrix`. | `run_label_check`; `scripts/pitch_pool_rebuild/checks.py`; the acceptance test |
| `real_pa_rates` | The strikeouts, walks, hit by pitch and pitches per plate appearance in `pg.raw.pitches`, and `n_pa`. It needs `db.dsn.attach_pg` first. | `run_label_check` |
| `pa_group_count` | The plate appearances the `pa_only` chain reads. It must equal `n_pa`. | `run_label_check` |
| `label_check` | One row per channel: the chain value, the real value, the relative gap and the verdict against the tolerance. | `run_label_check`; `validation/pool_window_census.py`; the acceptance test |
| `run_label_check` / `LabelCheckRun` | One run of the check. `ok` holds when the two counts are equal and every channel is inside the tolerance. | `scripts/pitch_pool_rebuild/checks.py` (`_check_label`), `validation/pool_window_census.py`, the acceptance test |
| `format_label_check` / `format_pa_count` / `format_gaps` | The printed lines: one per channel, the count line, and the gaps on one line. | the same three callers; `format_gaps` only the census and the acceptance test |
| `LABEL_CHECK_TOLERANCE` / `LABEL_CHANNELS` | The tolerance, 0.005; the channels `k`, `walk`, `hbp` and `pitches`. | `label_check`; the tolerance also `scripts/pitch_pool_rebuild/checks.py`, `validation/pool_window_census.py` and the acceptance test |
| `_sql_pa_flag` / `_sql_pa_keys` | The one group test of a plate appearance, and the SQL of the groups it keeps. Both sides use it, so they cannot disagree on what a plate appearance is. | `real_pa_rates`, `pool_count_matrix`, `pa_group_count` |

**Watch out:** the nightly build does not run the check. The pitch-pool rebuild script, the
census and the acceptance test run it. The check cannot see a swap between a called and a
swinging strike. Nor can it see a swap between two in-play kinds: the count machine treats
each pair alike. The truth tables in
[test_foul_tip_strike_three.py](../../tests/unit/pools/test_foul_tip_strike_three.py) guard
those. The pitch clock's automatic balls have no pitch row. So the chain's walks read a few
tenths of a percent low. That gap is not a label error. A new runner event in `events`
counts as a plate appearance until you add it to `_NON_PA_EVENTS`. A FAIL is a coding
defect to find, never a reason to widen the tolerance.
