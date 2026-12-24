# Function index: 4. The sampler's data: the bundle

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-4) says what this stage is.

## `bundle/build_bundle.py`

[Source](../../../bundle/build_bundle.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `main` | Parse the arguments, build the bundle and publish it. | `build_bundle` (module level) | `_build`, `find_version.bundle_link`, `prune_versions.prune_bundle_versions`, `publish_version.publish_bundle_version`, `stage_version.discard_bundle_version`, `stage_version.stage_bundle_version` |
| `_build` | Build step 2: write the parts `args.what` names into `args.out_dir`. | `main` | `export_actor_embeddings.build_actor_embeddings`, `export_advancement_pool.build_advancement_pool_artifact`, `export_batted_ball_pool.build_battedball_pool_artifact`, `export_catcher_receiving.build_receiving_profiles`, `export_park_geometry.build_park_geometry`, `export_pitch_pool.build_pitch_pool_artifact`, `export_pitching_change_pool.build_pitching_change_pool`, `export_reference_tables.build_reference_tables`, +4 more |

## `bundle/find_version.py`

[Source](../../../bundle/find_version.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `bundle_link` | The published bundle link `<pool_dir>/engine_artifacts`. | `bundle_watch.pin_bundle_version`, `startup.build_sim_runner`, `startup.start_bundle_watch`, `build_bundle.main`, `copy_stores.backup_bundle`, `restore_set.restore_bundle`, `common` (module level), `fatigue_kernel_scan` (module level), +4 more | — |
| `versions_root` | The folder that holds the versions of `link`. | `prune_versions.prune_bundle_versions`, `publish_version.convert_legacy_bundle`, `stage_version.stage_bundle_version`, `restore_set.restore_bundle`; 1 test file | — |
| `resolve_bundle_dir` | The real folder `link` points to (`link` itself for a legacy folder). | `bundle_watch.pin_bundle_version`, `bundle_watch.watch_for_new_bundle`, `prune_versions.prune_bundle_versions`, `stage_version.stage_bundle_version`, `copy_stores.backup_bundle`; 1 test file | — |
| `mark_in_use` | Write the in-use marker `tag` into a version. | `bundle_watch.pin_bundle_version`; 1 test file | — |
| `unmark_in_use` | Remove an in-use marker :func:`mark_in_use` wrote. | `startup.close_resources`; 1 test file | — |

## `bundle/stage_version.py`

[Source](../../../bundle/stage_version.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_id` | The build id: the UTC time as `YYYYMMDDTHHMMSSZ`. | `stage_bundle_version`, `publish_version.convert_legacy_bundle` | — |
| `unique_dir` | `root/name`, or `root/name-N` with the first free N from 2. | `stage_bundle_version`, `publish_version.convert_legacy_bundle` | — |
| `_ignore_markers` | The names a staged copy leaves out: the in-use markers, `tmp_*` and the published marker. | `stage_bundle_version` | — |
| `stage_bundle_version` | Create a new version folder, seeded with a copy of the current version. | `build_bundle.main`; 1 test file | `_ignore_markers`, `build_id`, `unique_dir`, `find_version.resolve_bundle_dir`, `find_version.versions_root` |
| `discard_bundle_version` | Delete a staged version that failed to build. | `build_bundle.main`; 1 test file | — |

## `bundle/select_columns.py`

[Source](../../../bundle/select_columns.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ymd_select` | The SELECT fragment for the game-date column of `table`, or a blank when it has none. | `export_advancement_pool.build_advancement_pool_artifact`, `export_batted_ball_pool.build_battedball_pool_artifact`, `export_pitch_pool.build_pitch_pool_artifact`, `export_steal_pool._write_steal_pool_targets` | `introspect.duck_columns` |
| `join_rows` | For each `keys[i]`, the first index j with `targets[j] == keys[i]`, else -1. | `export_batted_ball_pool.pitch_join_rows`; 1 test file | — |
| `float_columns` | The `cols` of a `fetchnumpy` result as one float32 matrix, NULL and NaN read as 0. | `export_advancement_pool.build_advancement_pool_artifact`, `export_batted_ball_pool.build_battedball_pool_artifact`, `export_pitch_pool.build_pitch_pool_artifact`, `export_pitching_change_pool.build_pitching_change_pool`, `export_steal_pool._write_steal_pool_targets` | — |

## `bundle/write_files.py`

[Source](../../../bundle/write_files.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_savez_plain` | Write a compressed npz file that loads without a pickle. | `export_actor_embeddings.build_actor_embeddings`, `build_actor_scores._write_actor_sim`, `build_pitcher_scores.build_pitcher_sim_matrix`; 3 test files | — |
| `write_json` | Write `doc` to `path` as JSON indented by two spaces. | `export_advancement_pool.build_advancement_pool_artifact`, `export_batted_ball_pool.build_battedball_pool_artifact`, `export_catcher_receiving.build_receiving_profiles`, `export_park_geometry.build_park_geometry`, `export_pitch_pool.build_pitch_pool_artifact`, `export_pitching_change_pool.build_pitching_change_pool`, `export_steal_pool.build_steal_pool_artifact` | — |

## `bundle/export_pitch_pool.py`

[Source](../../../bundle/export_pitch_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_pitch_pool_artifact` | Write both hands' pitch pools over `seasons` and the manifest. | `build_bundle._build`, `export._export`; 5 test files | `select_columns.float_columns`, `select_columns.ymd_select`, `write_files.write_json`, `introspect.duck_columns`, `sql.sql_seasons` |

## `bundle/export_batted_ball_pool.py`

[Source](../../../bundle/export_batted_ball_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_battedball_pool_artifact` | Write both hands' batted-ball pools over `seasons` and the manifest. | `build_bundle._build`; 6 test files | `pitch_join_rows`, `select_columns.float_columns`, `select_columns.ymd_select`, `write_files.write_json`, `sql.sql_seasons` |
| `pitch_join_rows` | For every row of the pitch pool's meta parquet, the batted-ball pool row of its ball. | `build_battedball_pool_artifact`, `export._export`, `preflight._bb_row_problems` | `select_columns.join_rows` |

## `bundle/export_steal_pool.py`

[Source](../../../bundle/export_steal_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_steal_pool_artifact` | Write the steal opportunity pools, one per target base, and the manifest. | `build_bundle._build`, `export.export`; 3 test files | `_write_steal_pool_targets`, `write_files.write_json`, `introspect.duck_columns`, `sql.sql_seasons` |
| `_write_steal_pool_targets` | Write each target's sit and meta files under temporary names (`tmp_<target>.*`). | `build_steal_pool_artifact` | `select_columns.float_columns`, `select_columns.ymd_select` |

## `bundle/export_advancement_pool.py`

[Source](../../../bundle/export_advancement_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_advancement_pool_artifact` | Write the advancement opportunity pools, one per decision, and the manifest. | `build_bundle._build`; 1 test file | `select_columns.float_columns`, `select_columns.ymd_select`, `write_files.write_json`, `introspect.duck_table_exists`, `sql.sql_seasons` |

## `bundle/export_pitching_change_pool.py`

[Source](../../../bundle/export_pitching_change_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_default_game_context` | Read each game's two managers and every appearance's rest from Postgres. | `build_pitching_change_pool` | `resolve_pen.fetch_game_context_sync` |
| `build_pitching_change_pool` | Write the change pool, the reliever role table and the manifest. | `build_bundle._build`; 1 test file | `_default_game_context`, `select_columns.float_columns`, `write_files.write_json`, `introspect.duck_columns`, `sql.sql_seasons` |

## `similarity/build_pitcher_scores.py`

[Source](../../../similarity/build_pitcher_scores.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_pitcher_sim_matrix` | Score each pitcher profile in `seasons` against the same-hand profiles; write the npz. | `build_bundle._build` | `write_files._savez_plain`, `pitcher.PitcherSimilarityEngine`, `running_game_replay.Pass.score` |

## `similarity/build_actor_scores.py`

[Source](../../../similarity/build_actor_scores.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_default_actor_engine_loader` | Import `module_path` and return its class `class_name`. | `build_actor_scores` (module level) | — |
| `_key_of` | The matrix index key of one query result: its key attributes joined by `:`. | `_matrix_from_queries` | — |
| `_matrix_from_queries` | Score each profile against the others with the engine's own query. | `build_actor_sim_matrices` | `_key_of` |
| `_write_actor_sim` | Save one matrix and its key index as `<out_dir>/<name>.npz`. | `build_actor_sim_matrices`; 1 test file | `write_files._savez_plain` |
| `build_actor_sim_matrices` | Write the actor score matrices of `seasons` to `<out_dir>/actor_sim/`. | `build_bundle._build`; 2 test files | `_matrix_from_queries`, `_write_actor_sim`, `check_concentration.concentration_report` |

## `similarity/check_concentration.py`

[Source](../../../similarity/check_concentration.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `concentration_share` | Return the three concentration shares of one live profile's matrix row. | `concentration_report`; 2 test files | — |
| `concentration_report` | Run the concentration check on the matrices in `sim_dir`. | `build_actor_scores.build_actor_sim_matrices` | `concentration_share`, `sql.sql_seasons` |

## `bundle/export_actor_embeddings.py`

[Source](../../../bundle/export_actor_embeddings.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_actor_embeddings` | Write one embedding file per actor engine. | `build_bundle._build`; 2 test files | `write_files._savez_plain` |

## `bundle/export_park_geometry.py`

[Source](../../../bundle/export_park_geometry.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `load_air_balls` | The window's fly balls and line drives that have a venue, a distance and a spray angle. | `build_park_geometry` | `sql.sql_seasons` |
| `carry_offset_design` | The carry offset's design matrix (`CARRY_OFFSET_FEATURES` order). | `carry_offsets` | `read_documents.carry_design` |
| `carry_offsets` | THE CARRY OFFSET per park: the park term of the home-run carry model, refitted with one dummy column per park. | `build_geometry_document`; 1 test file | `carry_offset_design` |
| `sector_line` | THE LINE RULE on one sector's balls; returns `(line, source, n_hr, n_kept)`. | `_line_of`, `fence_check._whole_window_lines`; 1 test file | — |
| `published_at` | The published fence at a sector's midpoint angle: the five published points (the lines at +-45 degrees, the alleys at +-22.5, centre at 0) linearly interpolated at the midpoint, clamped to [-45, +45] so the outer sect... | `league_offsets`, `prior_lines`; 1 test file | `read_documents.sector_midpoint` |
| `league_offsets` | Per sector, the median over venues of (own whole-window line minus the published fence at the sector) — the league's typical gap between the effective and the published fence. | `build_geometry_document`; 1 test file | `published_at` |
| `prior_lines` | One venue's PRIOR line per sector: the published fence at the sector's midpoint plus the league offset; `None` when either is missing. | `build_geometry_document`; 1 test file | `published_at` |
| `_line_of` | The line rule on the balls a mask selects. | `build_geometry_document`, `detect_moves` | `sector_line` |
| `_thin_rule` | THE THIN RULE for one group and sector; returns `(line, source)`. | `build_geometry_document` | — |
| `detect_moves` | THE CHANGE DETECTOR on ONE venue's balls (`balls` holds `season`, `sec`, `dist`, `hr`); returns the groups as `(first, last)` season pairs, and the moves. | `build_geometry_document`, `fence_check.moved_walls`; 1 test file | `_line_of` |
| `_apply_overrides` | Apply the hand-curated corrections over the built lines, in place. | `build_geometry_document` | — |
| `build_geometry_document` | The version-2 geometry document WITHOUT the carry block. | `build_park_geometry`, `fence_check.rebuild_lines`; 1 test file | `_apply_overrides`, `_line_of`, `_thin_rule`, `carry_offsets`, `detect_moves`, `league_offsets`, `prior_lines`, `read_documents.group_key`, +1 more |
| `build_park_geometry` | Write `<out_dir>/park_geometry.json` (version 2) from the pool window; return the document. | `build_bundle._build`; 1 test file | `build_geometry_document`, `load_air_balls`, `read_documents.carry_design`, `read_documents.read_json`, `write_files.write_json`, `load_fence_distances.write_venue_dimensions`, `sql.sql_seasons` |

## `bundle/export_catcher_receiving.py`

[Source](../../../bundle/export_catcher_receiving.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_receiving_profiles` | Write `<out_dir>/receiving.json` and return the document. | `build_bundle._build`; 1 test file | `write_files.write_json`, `shrink_to_league.shrink_counts_to_league`, `sql.sql_seasons` |

## `bundle/export_reference_tables.py`

[Source](../../../bundle/export_reference_tables.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `build_reference_tables` | Write the intentional-walk rates and the venue run factors into the bundle. | `build_bundle._build`; 1 test file | — |

## `bundle/publish_version.py`

[Source](../../../bundle/publish_version.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `convert_legacy_bundle` | Move a legacy real folder under the versions folder and link to it. | `publish_bundle_version`, `bundle_watch.pin_bundle_version` | `find_version.versions_root`, `stage_version.build_id`, `stage_version.unique_dir` |
| `publish_bundle_version` | Point `link` at `version_dir` in one atomic step. | `build_bundle.main`, `restore_set.restore_bundle`; 1 test file | `convert_legacy_bundle` |

## `bundle/prune_versions.py`

[Source](../../../bundle/prune_versions.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_version_order` | The sort key of a version folder: legacy folders first, then by build id. | `prune_bundle_versions` | — |
| `_in_use` | True when the version holds an in-use marker. | `prune_bundle_versions` | — |
| `_published` | True for a legacy folder or a version that holds the published marker. | `prune_bundle_versions` | — |
| `prune_bundle_versions` | Delete old versions and dead builds. | `build_bundle.main`; 1 test file | `_in_use`, `_published`, `_version_order`, `find_version.resolve_bundle_dir`, `find_version.versions_root` |

## `bundle/load_bundle.py`

[Source](../../../bundle/load_bundle.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `EngineArtifacts` (class) | The loaded bundle a worker draws from: the pools, the score tables and the documents. | `EngineArtifacts.load`, `synthetic_bundle.fixed_play_artifacts`, `synthetic_bundle.league_artifacts`, `synthetic_bundle.synthetic_artifacts`, `synthetic_bundle.synthetic_sampler`, `behaviour_fingerprint.in_memory_bundle`, `sampler.FullPoolSampler.__init__`; 29 test files | — |
| `EngineArtifacts.__init__` | *(no docstring)* | Python calls it | `worker_pools.AdvancementPool`, `worker_pools.BattedBallPool`, `worker_pools.ChangePool`, `worker_pools.HandPool`, `worker_pools.StealPool` |
| `EngineArtifacts.extract_shared_arrays` | Return the bundle's shareable numpy arrays, keyed by flat name. | `startup.build_sim_runner` | — |
| `EngineArtifacts.load` | Load the bundle from `art_dir`, one loader per artifact, and return it. | `startup.build_sim_runner`, `verify_set.load_bundle`, `behaviour_fingerprint.in_memory_bundle`, `make_workers._build_full_pool_sampler`; 14 test files | `EngineArtifacts`, `read_documents.ibb_rates_from_rows`, `read_documents.read_json`, `read_documents.read_reference_rows`, `read_documents.venue_run_factors_from_rows`, `read_pools.load_advancement_pools`, `read_pools.load_battedball_pools`, `read_pools.load_change_pool`, +5 more |

## `bundle/take_shared_views.py`

[Source](../../../bundle/take_shared_views.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `take_shared` | The shared view `key` when the parent published one, else `read()`. | `meta_column`, `optional_meta_column`, `recency_column`, `take_view`; 1 test file | — |
| `take_view` | The shared view `key` when the parent published one, else the array at `disk_path`. | `read_pools.load_advancement_pools`, `read_pools.load_battedball_pools`, `read_pools.load_change_pool`, `read_pools.load_pitch_pools`, `read_pools.load_steal_pools`; 1 test file | `take_shared` |
| `meta_column` | The shared view `key`, else the metadata column `col` as `dtype`. | `read_pools.load_advancement_pools`, `read_pools.load_battedball_pools`, `read_pools.load_change_pool`, `read_pools.load_pitch_pools`, `read_pools.load_steal_pools`; 1 test file | `take_shared` |
| `optional_meta_column` | As :func:`meta_column`, but None when an older bundle lacks the column. | `read_pools.load_battedball_pools`, `read_pools.load_change_pool`, `read_pools.load_pitch_pools`, `read_pools.load_steal_pools`; 1 test file | `take_shared` |
| `recency_column` | The shared view `key`, else the `recency_weight` column as float32. | `read_pools.load_advancement_pools`, `read_pools.load_battedball_pools`, `read_pools.load_change_pool`, `read_pools.load_pitch_pools`, `read_pools.load_steal_pools`; 1 test file | `take_shared` |
| `game_ymd_column` | The `game_ymd` column as int32, with NULL read as 0. | `read_pools.load_advancement_pools`, `read_pools.load_battedball_pools`, `read_pools.load_pitch_pools`, `read_pools.load_steal_pools`; 1 test file | — |

## `bundle/read_pools.py`

[Source](../../../bundle/read_pools.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `load_pitch_pools` | Load both hands' pitch pools; each array comes from `views` when the parent shared it. | `load_bundle.EngineArtifacts.load` | `take_shared_views.game_ymd_column`, `take_shared_views.meta_column`, `take_shared_views.optional_meta_column`, `take_shared_views.recency_column`, `take_shared_views.take_view`, `worker_pools.HandPool` |
| `_bb_fielders` | The (N, 8) fielder ids at positions 2 to 9: the shared view, else the parquet columns. | `load_battedball_pools` | — |
| `load_battedball_pools` | Load both hands' batted-ball pools; {} when the bundle has none. | `load_bundle.EngineArtifacts.load` | `_bb_fielders`, `take_shared_views.game_ymd_column`, `take_shared_views.meta_column`, `take_shared_views.optional_meta_column`, `take_shared_views.recency_column`, `take_shared_views.take_view`, `worker_pools.BattedBallPool` |
| `load_steal_pools` | Load the steal pools by target base; {} when the bundle has none. | `load_bundle.EngineArtifacts.load` | `take_shared_views.game_ymd_column`, `take_shared_views.meta_column`, `take_shared_views.optional_meta_column`, `take_shared_views.recency_column`, `take_shared_views.take_view`, `worker_pools.StealPool`, `worker_pools.steal_pitch_class_codes` |
| `load_advancement_pools` | Load the advancement pools by decision key; {} when the bundle has none. | `load_bundle.EngineArtifacts.load` | `take_shared_views.game_ymd_column`, `take_shared_views.meta_column`, `take_shared_views.recency_column`, `take_shared_views.take_view`, `worker_pools.AdvancementPool` |
| `load_change_pool` | Load the change pool and the reliever role table; (None, None) with no manager pool. | `load_bundle.EngineArtifacts.load` | `take_shared_views.meta_column`, `take_shared_views.optional_meta_column`, `take_shared_views.recency_column`, `take_shared_views.take_view`, `worker_pools.ChangePool` |

## `bundle/read_scores.py`

[Source](../../../bundle/read_scores.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `load_pitcher_sim` | Load the pitcher similarity index and its dense matrix. | `load_bundle.EngineArtifacts.load` | — |
| `load_actor_sim` | Load the actor score matrices, each from its shared view when one exists. | `load_bundle.EngineArtifacts.load` | `read_documents.read_json` |
| `load_actor_embeddings` | Load each actor's embedding; an actor without a file is absent. | `load_bundle.EngineArtifacts.load` | — |

## `bundle/read_documents.py`

[Source](../../../bundle/read_documents.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `read_json` | The JSON document `name` in `art_dir`, or None when the file is absent. | `read_reference_rows`, `export_park_geometry.build_park_geometry`, `load_bundle.EngineArtifacts.load`, `read_scores.load_actor_sim` | — |
| `park_sector` | The sector index (0 .. | 1 test file | — |
| `sector_of` | The sector index of every spray angle: `floor((spray - spray_min) / sector_deg)`, clamped to the grid. | `export_park_geometry.build_geometry_document`, `fence_check._whole_window_lines`, `fence_check.decide`, `fence_check.moved_walls`; 1 test file | — |
| `sector_midpoint` | The field-side angle at the middle of a sector. | `export_park_geometry.published_at` | — |
| `carry_design` | The carry model's design matrix, in the order of `export_park_geometry.CARRY_FEATURES`. | `carry_predict`, `export_park_geometry.build_park_geometry`, `export_park_geometry.carry_offset_design` | — |
| `carry_predict` | The modelled carry (feet) of a ball hit at `ev` mph and `la` degrees. | `sampler.FullPoolSampler.carry_of`; 1 test file | `carry_design` |
| `group_key` | A season group's document key, `"FIRST-LAST"`. | `export_park_geometry.build_geometry_document`; 1 test file | — |
| `parse_group_key` | The `(first, last)` seasons of a group key. | `group_for_season`, `sampler.FullPoolSampler._fence_line`; 1 test file | — |
| `group_for_season` | The group key whose range holds `season`; the LATEST group (the largest last season) when none does or the season is `None`. | `fence_check._venue_entry`; 1 test file | `parse_group_key` |
| `recv_zone_group` | The zone group of every pitch: 1 the heart (Statcast zone 5), 2 the in-zone edge (zones 1-4 and 6-9), 3 outside (zones 11-14), 0 unknown. | `sampler.FullPoolSampler._recv_factor`; 1 test file | — |
| `recv_block_cell` | The blocking cell of every pitch, 0 to 7, or -1 when its geometry or zone is unknown. | `sampler.FullPoolSampler._recv_factor`; 1 test file | — |
| `ibb_rates_from_rows` | The intentional-walk share per cell, from `(rs, outs, late, close, opp, issued)`. | `load_bundle.EngineArtifacts.load`, `make_workers._load_ibb_rates`; 1 test file | — |
| `venue_run_factors_from_rows` | The `(venue_id, season) -> factor` map, without the implausible factors. | `load_bundle.EngineArtifacts.load`, `make_workers._load_venue_run_factors`; 1 test file | — |
| `read_reference_rows` | The `rows` list of the bundle file `name`, or None when the file is absent. | `load_bundle.EngineArtifacts.load` | `read_json` |

## `bundle/worker_pools.py`

[Source](../../../bundle/worker_pools.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `HandPool` (class) | The pitch pool of one batter hand: one row per real pitch, the rows the pitch draw scores. | `load_bundle.EngineArtifacts.__init__`, `read_pools.load_pitch_pools`, `synthetic_bundle.pitch_pool`, `synthetic_bundle.synthetic_artifacts`, `sampler.FullPoolSampler._pool_meta`; 16 test files | — |
| `HandPool.n` | *(no docstring)* | registered by `@property` | — |
| `BattedBallPool` (class) | The batted-ball pool of one batter hand: the rows the fielding draw picks from. | `load_bundle.EngineArtifacts.__init__`, `read_pools.load_battedball_pools`, `synthetic_bundle.battedball_pool`; 14 test files | — |
| `BattedBallPool.n` | *(no docstring)* | registered by `@property` | — |
| `StealPool` (class) | The steal opportunity pool of one target base. | `load_bundle.EngineArtifacts.__init__`, `read_pools.load_steal_pools`, `synthetic_bundle.steal_pools`, `sampler.FullPoolSampler.steal_weights`, `running_game_replay.RunningData.__init__`; 6 test files | — |
| `StealPool.__post_init__` | *(no docstring)* | Python calls it | — |
| `StealPool.n` | *(no docstring)* | registered by `@property` | — |
| `steal_pitch_class_codes` | Map the exported class names to int8 codes. | `read_pools.load_steal_pools`; 1 test file | — |
| `AdvancementPool` (class) | The opportunity pool of one advancement decision. | `load_bundle.EngineArtifacts.__init__`, `read_pools.load_advancement_pools`, `synthetic_bundle.advancement_pools`, `synthetic_bundle.synthetic_artifacts`; 1 test file | — |
| `AdvancementPool.n` | *(no docstring)* | registered by `@property` | — |
| `ChangePool` (class) | The pitching-change opportunity pool: one row per plate-appearance boundary while a pitcher is on the mound, changed or not. | `load_bundle.EngineArtifacts.__init__`, `read_pools.load_change_pool`, `synthetic_bundle.change_pool`; 2 test files | — |
| `ChangePool.n` | *(no docstring)* | registered by `@property` | — |

## `pools/check_pool_labels.py`

[Source](../../../pools/check_pool_labels.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_sql_pa_flag` | The SQL group test of a plate appearance: 1 when a row's `col` is a batting event. | `_sql_pa_keys`, `real_pa_rates` | `statcast_codes.sql_list` |
| `_sql_pa_keys` | The SQL of the plate-appearance keys of `sim.pitch_pool WHERE ({pred})`. | `pa_group_count`, `pool_count_matrix` | `_sql_pa_flag` |
| `pa_group_count` | Count the plate appearances the `pa_only` chain reads under `pred`. | `run_label_check`; 1 test file | `_sql_pa_keys` |
| `solve_chain` | Solve the count chain from 0-0: how the plate appearance ends, and its pitches. | `chain_rates`, `pool_window_census.main`; 1 test file | — |
| `pool_count_matrix` | Read the pitch pool's class volume at each count: 12 rows x 6 classes. | `chain_rates`, `pool_window_census.main`; 1 test file | `_sql_pa_keys` |
| `chain_rates` | Solve the count chain of `sim.pitch_pool WHERE {pred}` (:func:`solve_chain`). | `run_label_check`, `checks._check_label`; 2 test files | `pool_count_matrix`, `solve_chain` |
| `real_pa_rates` | Per-plate-appearance rates of real play from `pg.raw.pitches`. | `run_label_check`; 1 test file | `_sql_pa_flag`, `statcast_codes.sql_list` |
| `label_check` | Compare the pool's chain with real plate appearances, channel by channel. | `run_label_check`, `pool_window_census.main`; 2 test files | — |
| `LabelCheckRun` (class) | One run of the label check (:func:`run_label_check`). | `run_label_check`; 1 test file | — |
| `run_label_check` | The label check over `pred`: the `pa_only` chain against real plate appearances. | `checks._check_label`, `pool_window_census.main`; 2 test files | `LabelCheckRun`, `chain_rates`, `label_check`, `pa_group_count`, `real_pa_rates` |
| `format_label_check` | Render :func:`label_check` rows as aligned text lines, one per channel. | `checks._check_label`, `pool_window_census.main`; 2 test files | — |
| `format_pa_count` | Render the plate-appearance count check as one line, aligned with the channel lines. | `checks._check_label`, `pool_window_census.main`; 2 test files | — |
| `format_gaps` | Render :func:`label_check` rows' gaps on one line, for a for-the-record read. | `pool_window_census.main`; 2 test files | — |
