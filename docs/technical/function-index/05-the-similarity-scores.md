# Function index: 5. The similarity scores

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-5) says what this stage is.

## `similarity/engines/kernel.py`

[Source](../../../similarity/engines/kernel.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `Kernel` (class) | One sub-score's kernel: the bandwidth σ, γ = 1 / (2σ²), and the feature weights. | `kernel_score`, `kernel_scores`, `masked_kernel_score`, `masked_kernel_scores`, `mean_kernel`, `mean_kernel_score`, `mean_kernel_scores`, `weighted_kernel`, +11 more; 1 test file | — |
| `weighted_kernel` | A kernel with per-feature reliability weights, scaled to sum to 1. | `baserunner.BaserunnerSimilarityEngine.__init__`, `baserunner.BaserunnerSimilarityEngine.apply_calibration`, `baserunner_steal.BaserunnerStealSimilarityEngine.__init__`, `baserunner_steal.BaserunnerStealSimilarityEngine.apply_calibration`, `baserunner_steal._default_lead_rbf`, `batter.BatterSimilarityEngine.__init__`, `batter.BatterSimilarityEngine.apply_calibration`, `catcher.CatcherSimilarityEngine.__init__`, +8 more; 14 test files | `Kernel` |
| `mean_kernel` | A kernel of the mean form: no weights. | `pitcher.PitcherSimilarityEngine.__init__`; 5 test files | `Kernel` |
| `kernel_score` | The weighted kernel between two vectors. | `baserunner_steal.BaserunnerStealSimilarityEngine.query_pair`, `batter.BatterSimilarityEngine._score_pair`, `catcher.CatcherSimilarityEngine.query_pair`, `fielder.FielderSimilarityEngine._score_pair`, `manager.ManagerSimilarityEngine.query_pair`, `pitcher_steal.PitcherStealSimilarityEngine.query_pair`; 5 test files | `Kernel` |
| `kernel_scores` | The weighted kernel between one query and each candidate row; shape (n_candidates,). | `baserunner_steal.score_partition`, `batter.score_partition`, `catcher.score_partition`, `fielder.score_partition`, `manager.score_partition`, `pitcher_steal.score_partition`; 4 test files | `Kernel` |
| `masked_kernel_score` | The masked kernel between two vectors. | `baserunner.BaserunnerSimilarityEngine._score_pair`; 2 test files | `Kernel` |
| `masked_kernel_scores` | The masked kernel between one query and each candidate row; shape (n_candidates,). | `baserunner.score_partition`; 2 test files | `Kernel` |
| `mean_kernel_score` | The mean-form kernel between two vectors, in [0, 1]. | `pitcher.PitcherSimilarityEngine._score_pair`; 3 test files | `Kernel` |
| `mean_kernel_scores` | The mean-form kernel between one query and each candidate row; shape (n_candidates,). | `pitcher.score_partition`; 2 test files | `Kernel` |
| `fit_zscore` | The mean and the standard deviation of each feature over `vecs`, NaN-aware. | `batter.FeatureNormalizer.fit`, `catcher.FeatureNormalizer.fit`, `fielder.FeatureNormalizer.fit`, `manager.FeatureNormalizer.fit`, `pitcher.FeatureNormalizer.fit`; 1 test file | — |
| `fit_zscore_measured` | :func:`fit_zscore`, with a mean of 0 and a standard deviation of 1 for a feature no vector measured. | `baserunner.FeatureNormalizer.fit`, `baserunner_steal.FeatureNormalizer.fit`, `pitcher_steal.FeatureNormalizer.fit`; 1 test file | — |
| `zscore` | The z-scores of one vector; a NaN becomes 0, the population mean. | `baserunner_steal.FeatureNormalizer.normalize_lead`, `baserunner_steal.FeatureNormalizer.normalize_success`, `baserunner_steal.FeatureNormalizer.normalize_tendency`, `batter.FeatureNormalizer.normalize_batted_ball`, `batter.FeatureNormalizer.normalize_discipline`, `batter.FeatureNormalizer.normalize_physical`, `batter.FeatureNormalizer.normalize_platoon_l`, `batter.FeatureNormalizer.normalize_platoon_r`, +12 more; 1 test file | — |
| `zscore_keep_nan` | The z-scores of one vector; a NaN stays NaN, for the masked kernel to drop. | `baserunner.FeatureNormalizer.normalize_aggression`, `baserunner.FeatureNormalizer.normalize_speed`, `baserunner.FeatureNormalizer.normalize_success`; 1 test file | — |

## `similarity/engines/pitcher.py`

[Source](../../../similarity/engines/pitcher.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `arsenal_scale_from_gamma` | Convert the calibrator's squared-form `arsenal_gamma` into the engine's linear `ARSENAL_SCALE`. | `PitcherSimilarityEngine.apply_calibration`; 1 test file | — |
| `GMMComponent` (class) | One component of a pitcher's GMM: one pitch cluster. | `GMMModel`, `GMMModel.from_json`, `enforce_min_cluster_size`, `standardize_gmm`, `arsenal_cache._deserialize_gmm`; 6 test files | — |
| `GMMModel` (class) | The GMM (Gaussian mixture model) of one pitcher-season. | `GMMModel.from_json`, `PitcherProfile`, `arsenal_score`, `enforce_min_cluster_size`, `standardize_gmm`, `arsenal_cache.ArsenalCache.get_or_compute`, `arsenal_cache._deserialize_gmm`, `arsenal_cache._serialize_gmm`, +2 more; 6 test files | `GMMComponent` |
| `GMMModel.from_json` | Build a GMMModel from the JSON in `pitcher_season_metrics.gmm_model`. | `PitcherSimilarityEngine._load_profiles`; 2 test files | `GMMComponent`, `GMMModel` |
| `PitcherProfile` (class) | One pitcher-season's profile, as the engine scores it. | `FeatureNormalizer.fit`, `HandednessPartition`, `PitcherSimilarityEngine.__init__`, `PitcherSimilarityEngine._load_profiles`, `PitcherSimilarityEngine._score_pair`, `PitcherSimilarityEngine.get_profile`, `build_partition`, `score_partition`, +4 more; 4 test files | `GMMModel` |
| `SimilarityResult` (class) | One candidate pitcher-season in a query's results. | `PitcherSimilarityEngine.query`, `PitcherSimilarityEngine.query_pair`, `score_partition`; 2 test files | — |
| `arsenal_score` | The arsenal score in [0, 1]: exp(-W₂ / ARSENAL_SCALE). | 4 test files | `GMMModel`, `arsenal_distance.arsenal_distance` |
| `standardize_gmm` | Move a GMM's component means and covariances from original units to z-scores (the gap from the population mean, in population standard deviations). | `PitcherSimilarityEngine._standardize_arsenals`; 2 test files | `GMMComponent`, `GMMModel`, `steal_weight_volume_probe.Factor.weight`, `field_snapshots.PlayByPlay.n_pitches` |
| `enforce_min_cluster_size` | Merge each GMM component with fewer than MIN_CLUSTER_SIZE pitches into its nearest other component. | `PitcherSimilarityEngine.build`; 1 test file | `GMMComponent`, `GMMModel`, `steal_weight_volume_probe.Factor.weight`, `field_snapshots.PlayByPlay.n_pitches` |
| `FeatureNormalizer` (class) | The z-score normalizer of the command vectors, fit on the loaded profiles. | `PitcherSimilarityEngine.__init__`, `build_partition`, `score_partition`; 4 test files | — |
| `FeatureNormalizer.fit` | Fit the mean and the standard deviation on every profile. | by name: `PitcherSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | `PitcherProfile`, `kernel.fit_zscore` |
| `FeatureNormalizer.normalize_command` | The z-scores of one command vector; the raw vector before `fit`. | `PitcherSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `HandednessPartition` (class) | Every profile of one throwing hand (L or R), with the z-scored command matrix built once. | `PitcherSimilarityEngine.__init__`, `build_partition`, `score_partition`; 4 test files | `PitcherProfile` |
| `build_partition` | Fill the partition and build the command matrix and the α array. | `PitcherSimilarityEngine.build`; 4 test files | `FeatureNormalizer`, `FeatureNormalizer.normalize_command`, `HandednessPartition`, `PitcherProfile` |
| `score_partition` | Score the query profile against EVERY profile in this partition. | `PitcherSimilarityEngine.query`; 2 test files | `FeatureNormalizer`, `FeatureNormalizer.normalize_command`, `HandednessPartition`, `PitcherProfile`, `SimilarityResult`, `arsenal_cache.ArsenalCache`, `arsenal_cache.ArsenalCache.row_distances`, `kernel.Kernel`, +1 more |
| `PitcherSimilarityEngine` (class) | The pitcher similarity engine: the composite score in [0, 1] of two pitcher-seasons, from the arsenal (W₂) and the command (RBF) sub-scores. | `state.build_pitcher_engine`, `build_pitcher_scores.build_pitcher_sim_matrix`, `run_fit.sample_arsenal_distances`; 5 test files | — |
| `PitcherSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `FeatureNormalizer`, `HandednessPartition`, `PitcherProfile`, `arsenal_cache.ArsenalCache`, `kernel.mean_kernel` |
| `PitcherSimilarityEngine.apply_calibration` | Apply a `CalibrationReport` to the arsenal score. | by name: `state.apply_calibration_to_engines`, `run_fit.validate_engine_medians` | `arsenal_scale_from_gamma`, `arsenal_cache.ArsenalCache.finite_distances`, `write_report.CalibrationReport` |
| `PitcherSimilarityEngine.arsenal_scale` | The arsenal scale that this engine's `apply_calibration` last set. | registered by `@property` | — |
| `PitcherSimilarityEngine.build` | Load the profiles from DuckDB and prepare them for scoring. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `PitcherSimilarityEngine._standardize_arsenals`, `build_partition`, `enforce_min_cluster_size` |
| `PitcherSimilarityEngine.precompute_arsenal_cache` | Compute every same-hand W₂ distance now, so no query computes one. | none found | `arsenal_cache.ArsenalCache.precompute` |
| `PitcherSimilarityEngine._load_league_averages` | Load each season's league-average command vector, the shrinkage target, from `derived.league_averages`. | by name: `PitcherSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | — |
| `PitcherSimilarityEngine._load_profiles` | Load the pitcher profiles at or above the minimum sample from `derived.pitcher_season_metrics`. | by name: `PitcherSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `GMMModel.from_json`, `PitcherProfile`, `introspect.duck_columns`, `shrink_to_league.own_share` |
| `PitcherSimilarityEngine._apply_shrinkage` | Shrink each profile's command vector toward its season's league average. | by name: `PitcherSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `shrink_to_league.shrink_to_league` |
| `PitcherSimilarityEngine._standardize_arsenals` | Fit the population mean and standard deviation of the GMM component means, then move every GMM into z-scores (`standardize_gmm`). | `PitcherSimilarityEngine.build` | `standardize_gmm`, `steal_weight_volume_probe.Factor.weight` |
| `PitcherSimilarityEngine.query` | Score the query pitcher-season against EVERY profile of the same hand. | by name: `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, +6 more | `SimilarityResult`, `score_partition`, `running_game_replay.Pass.score` |
| `PitcherSimilarityEngine.query_pair` | Score two pitcher-seasons against each other. | by name: `similarity_explorer._call_pair`, `check_scores._check_cross_season`, `check_scores._check_cross_season_fielder`, `check_scores._check_symmetry`, `check_scores._check_symmetry_fielder` | `SimilarityResult` |
| `PitcherSimilarityEngine._score_pair` | The two sub-scores and the composite of one pair, for `query_pair`. | by name: `PitcherSimilarityEngine.query_pair`, `baserunner.BaserunnerSimilarityEngine.query_pair`, `batter.BatterSimilarityEngine.query_pair`, `fielder.FielderSimilarityEngine.query_pair` | `FeatureNormalizer.normalize_command`, `PitcherProfile`, `arsenal_cache.ArsenalCache.get_or_compute`, `kernel.mean_kernel_score` |
| `PitcherSimilarityEngine.get_profile` | The loaded profile of one pitcher-season, or None. | by name: `similarity_explorer._call_get_profile` | `PitcherProfile` |
| `PitcherSimilarityEngine.profile_count` | The number of loaded profiles. | registered by `@property` | — |
| `PitcherSimilarityEngine.profile_ids` | Every loaded (pitcher_id, season). | by name: `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, `check_scores.run_fielder_diagnostics`, `check_scores.run_generic_diagnostics`, `run_fit.validate_engine_medians` | — |
| `PitcherSimilarityEngine.asof_date` | The cutoff every loaded profile declares, or `None` (the point-in-time rule, SIM-537). | registered by `@property` | — |
| `PitcherSimilarityEngine.arsenal_cache_size` | The number of cached W₂ distances. | registered by `@property` | — |

## `similarity/engines/arsenal_cache.py`

[Source](../../../similarity/engines/arsenal_cache.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_cache_key` | The symmetric key of a pair: the smaller (pitcher_id, season) first. | `ArsenalCache.get`, `ArsenalCache.put` | — |
| `ArsenalCache` (class) | The pairwise W₂ distances of one engine, filled lazily or in one batch. | `pitcher.PitcherSimilarityEngine.__init__`, `pitcher.score_partition`; 4 test files | — |
| `ArsenalCache.__init__` | *(no docstring)* | Python calls it | — |
| `ArsenalCache.get` | The cached distance of a pair, or None on a miss. | not traced (a built-in type has this name) | `_cache_key` |
| `ArsenalCache.put` | Store the distance of a pair. | by name: `ArsenalCache.get_or_compute`, `ArsenalCache.precompute` | `_cache_key` |
| `ArsenalCache.build_matrix` | Build the dense symmetric W₂ matrix of `profiles`. | `ArsenalCache.precompute` | `ArsenalCache.get_or_compute`, `pitcher.PitcherProfile` |
| `ArsenalCache.has_matrix` | True when the current dense matrix covers exactly `profiles`. | `ArsenalCache.row_distances` | `pitcher.PitcherProfile` |
| `ArsenalCache.row_distances` | The raw W₂ distances from `query_profile` to each of `profiles`, as one 1-D array in the order of `profiles`. | `pitcher.score_partition` | `ArsenalCache.get_or_compute`, `ArsenalCache.has_matrix`, `pitcher.PitcherProfile` |
| `ArsenalCache.get_or_compute` | The cached W₂ distance of a pair; on a miss, compute it and keep it. | `ArsenalCache.build_matrix`, `ArsenalCache.row_distances`, `pitcher.PitcherSimilarityEngine._score_pair` | `arsenal_distance.arsenal_distance`, `pitcher.GMMModel` |
| `ArsenalCache.precompute` | Fill the cache for every pair of `profiles`, then build their dense matrix. | `pitcher.PitcherSimilarityEngine.precompute_arsenal_cache` | `ArsenalCache.build_matrix`, `_compute_w2_chunk`, `_serialize_gmm`, `arsenal_distance.arsenal_distance`, `pitcher.PitcherProfile` |
| `ArsenalCache.size` | The number of cached distances. | registered by `@property` | — |
| `ArsenalCache.finite_distances` | Every cached W₂ distance as a 1-D array, without the inf values (the pairs with a missing GMM). | `pitcher.PitcherSimilarityEngine.apply_calibration`; 1 test file | — |
| `ArsenalCache.save` | Save the cache to a pickle file. | by name: `pitcher.PitcherSimilarityEngine.precompute_arsenal_cache` | — |
| `ArsenalCache.load` | Load a pickle file that `save` wrote, and merge it into the cache. | by name: `load_nightly.load_parts`, `pitcher.PitcherSimilarityEngine.build` | — |
| `_serialize_gmm` | The GMM's components as a plain dict, to send to a worker process. | `ArsenalCache.precompute` | `steal_weight_volume_probe.Factor.weight`, `pitcher.GMMModel` |
| `_deserialize_gmm` | Rebuild a minimal GMMModel (the weights, means and covariances only) from `_serialize_gmm`'s dict. | `_compute_w2_chunk` | `pitcher.GMMComponent`, `pitcher.GMMModel` |
| `_compute_w2_chunk` | The worker: the W₂ distance of each (i, j) pair of one chunk. | `ArsenalCache.precompute` | `_deserialize_gmm`, `arsenal_distance.arsenal_distance` |

## `similarity/engines/batter.py`

[Source](../../../similarity/engines/batter.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `sub_score_weights` | (discipline, batted ball, platoon, power, physical), summing to 1.0. | `BatterSimilarityEngine._score_pair`, `score_partition`; 1 test file | — |
| `_no_physical` | A physical vector meaning "Savant has no row for this batter-season". | `BatterProfile` | — |
| `BatterProfile` (class) | One batter-season's feature vectors, sample sizes and EB weight. | `BatterPartition`, `BatterSimilarityEngine.__init__`, `BatterSimilarityEngine._load_profiles`, `BatterSimilarityEngine._score_pair`, `BatterSimilarityEngine.get_profile`, `FeatureNormalizer.fit`, `build_partition`, `score_partition`; 2 test files | `_no_physical` |
| `SimilarityResult` (class) | One candidate in a query's output: the composite and its five sub-scores. | `BatterSimilarityEngine.query`, `BatterSimilarityEngine.query_pair`, `score_partition` | — |
| `FeatureNormalizer` (class) | Z-score normalizer fit on the population of batter profiles. | `BatterSimilarityEngine.__init__`, `build_partition`, `score_partition`; 1 test file | — |
| `FeatureNormalizer.fit` | *(no docstring)* | by name: `BatterSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | `BatterProfile`, `kernel.fit_zscore` |
| `FeatureNormalizer.normalize_discipline` | *(no docstring)* | `BatterSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_batted_ball` | *(no docstring)* | `BatterSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_power` | *(no docstring)* | `BatterSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_physical` | *(no docstring)* | `BatterSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_platoon_l` | *(no docstring)* | `BatterSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_platoon_r` | *(no docstring)* | `BatterSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `bats_penalty` | The bats penalty between two batters' sides (see BATS_PENALTY_OPPOSITE). | `BatterSimilarityEngine._score_pair`, `bats_penalty_vector`; 2 test files | — |
| `bats_penalty_vector` | The bats penalty of the query against each candidate. | `score_partition`; 1 test file | `bats_penalty` |
| `BatterPartition` (class) | Every batter profile, with its normalized feature matrices, for vectorized scoring. | `BatterSimilarityEngine.__init__`, `build_partition`, `score_partition`; 1 test file | `BatterProfile` |
| `build_partition` | Fill the record: the z-scored rows of every profile's five groups, each α, and the 30-PA flags. | `BatterSimilarityEngine.build`; 1 test file | `BatterPartition`, `BatterProfile`, `FeatureNormalizer`, `FeatureNormalizer.normalize_batted_ball`, `FeatureNormalizer.normalize_discipline`, `FeatureNormalizer.normalize_physical`, `FeatureNormalizer.normalize_platoon_l`, `FeatureNormalizer.normalize_platoon_r`, +1 more |
| `score_partition` | Score the query against EVERY profile in this partition. | `BatterSimilarityEngine.query` | `BatterPartition`, `BatterProfile`, `FeatureNormalizer`, `FeatureNormalizer.normalize_batted_ball`, `FeatureNormalizer.normalize_discipline`, `FeatureNormalizer.normalize_physical`, `FeatureNormalizer.normalize_platoon_l`, `FeatureNormalizer.normalize_platoon_r`, +6 more |
| `BatterSimilarityEngine` (class) | The batter-to-batter similarity engine. | `run_fit.validate_engine_medians`; 2 test files | — |
| `BatterSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `BatterPartition`, `BatterProfile`, `FeatureNormalizer`, `kernel.weighted_kernel` |
| `BatterSimilarityEngine.apply_calibration` | Rebuild the five sub-score kernels from a calibration report. | by name: `state.apply_calibration_to_engines`, `run_fit.validate_engine_medians` | `kernel.weighted_kernel`, `write_report.CalibrationReport` |
| `BatterSimilarityEngine.build` | Load the profiles, shrink them, fit the normalizer and build the partition. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `build_partition` |
| `BatterSimilarityEngine._load_league_averages` | *(no docstring)* | by name: `BatterSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | — |
| `BatterSimilarityEngine._load_profiles` | *(no docstring)* | by name: `BatterSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `BatterProfile`, `introspect.duck_columns`, `shrink_to_league.own_share` |
| `BatterSimilarityEngine._apply_shrinkage` | Shrink each profile's rate vectors toward the season's league mean. | by name: `BatterSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `shrink_to_league.shrink_to_league` |
| `BatterSimilarityEngine.query` | Score the query batter against ALL batter-season profiles. | by name: `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, +6 more | `SimilarityResult`, `score_partition`, `running_game_replay.Pass.score` |
| `BatterSimilarityEngine.query_pair` | Score one batter-season against another; None when either is missing. | by name: `similarity_explorer._call_pair`, `check_scores._check_cross_season`, `check_scores._check_cross_season_fielder`, `check_scores._check_symmetry`, `check_scores._check_symmetry_fielder` | `SimilarityResult` |
| `BatterSimilarityEngine._score_pair` | The composite and the five sub-scores between two profiles. | by name: `BatterSimilarityEngine.query_pair`, `baserunner.BaserunnerSimilarityEngine.query_pair`, `fielder.FielderSimilarityEngine.query_pair`, `pitcher.PitcherSimilarityEngine.query_pair` | `BatterProfile`, `FeatureNormalizer.normalize_batted_ball`, `FeatureNormalizer.normalize_discipline`, `FeatureNormalizer.normalize_physical`, `FeatureNormalizer.normalize_platoon_l`, `FeatureNormalizer.normalize_platoon_r`, `FeatureNormalizer.normalize_power`, `bats_penalty`, +2 more |
| `BatterSimilarityEngine.get_profile` | *(no docstring)* | by name: `similarity_explorer._call_get_profile` | `BatterProfile` |
| `BatterSimilarityEngine.asof_date` | The date every loaded profile's data runs through, or None. | registered by `@property` | — |
| `BatterSimilarityEngine.profile_count` | *(no docstring)* | registered by `@property` | — |
| `BatterSimilarityEngine.profile_ids` | *(no docstring)* | by name: `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, `check_scores.run_fielder_diagnostics`, `check_scores.run_generic_diagnostics`, `run_fit.validate_engine_medians` | — |

## `similarity/engines/fielder.py`

[Source](../../../similarity/engines/fielder.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `FielderProfile` (class) | One fielder-position-season profile, as the engine scores it. | `FeatureNormalizer.fit`, `FielderSimilarityEngine.__init__`, `FielderSimilarityEngine._load_profiles`, `FielderSimilarityEngine._score_pair`, `FielderSimilarityEngine.build`, `FielderSimilarityEngine.get_profile`, `PositionPartition`, `build_partition`, +1 more; 3 test files | — |
| `SimilarityResult` (class) | One candidate's score against the query fielder. | `FielderSimilarityEngine.query`, `FielderSimilarityEngine.query_pair`, `score_partition`; 1 test file | — |
| `FeatureNormalizer` (class) | The z-score of each feature group, fitted per position. | `FielderSimilarityEngine.__init__`, `build_partition`, `score_partition`; 1 test file | — |
| `FeatureNormalizer.fit` | Fit each position's means and standard deviations from its profiles. | by name: `FielderSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | `FielderProfile`, `kernel.fit_zscore` |
| `FeatureNormalizer._normalize` | *(no docstring)* | `FeatureNormalizer.normalize_arm`, `FeatureNormalizer.normalize_dp`, `FeatureNormalizer.normalize_error`, `FeatureNormalizer.normalize_range`, `FeatureNormalizer.normalize_specialty`, `FeatureNormalizer.normalize_star` | `kernel.zscore` |
| `FeatureNormalizer.normalize_range` | *(no docstring)* | `FielderSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `FeatureNormalizer._normalize` |
| `FeatureNormalizer.normalize_error` | *(no docstring)* | `FielderSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `FeatureNormalizer._normalize` |
| `FeatureNormalizer.normalize_dp` | *(no docstring)* | `FielderSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `FeatureNormalizer._normalize` |
| `FeatureNormalizer.normalize_specialty` | *(no docstring)* | `FielderSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `FeatureNormalizer._normalize` |
| `FeatureNormalizer.normalize_arm` | *(no docstring)* | `FielderSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `FeatureNormalizer._normalize` |
| `FeatureNormalizer.normalize_star` | *(no docstring)* | `FielderSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `FeatureNormalizer._normalize` |
| `PositionPartition` (class) | Every profile at one position, with its z-scored feature matrices. | `FielderSimilarityEngine.__init__`, `build_partition`, `score_partition`; 1 test file | `FielderProfile` |
| `PositionPartition.__post_init__` | *(no docstring)* | Python calls it | `sim_jobs.SimJobRegistry.position` |
| `build_partition` | Z-score every profile's vectors into the partition's matrices. | `FielderSimilarityEngine.build`; 3 test files | `FeatureNormalizer`, `FeatureNormalizer.normalize_arm`, `FeatureNormalizer.normalize_dp`, `FeatureNormalizer.normalize_error`, `FeatureNormalizer.normalize_range`, `FeatureNormalizer.normalize_specialty`, `FeatureNormalizer.normalize_star`, `FielderProfile`, +2 more |
| `score_partition` | Score the query against every profile in this partition but its own. | `FielderSimilarityEngine.query`; 1 test file | `FeatureNormalizer`, `FeatureNormalizer.normalize_arm`, `FeatureNormalizer.normalize_dp`, `FeatureNormalizer.normalize_error`, `FeatureNormalizer.normalize_range`, `FeatureNormalizer.normalize_specialty`, `FeatureNormalizer.normalize_star`, `FielderProfile`, +5 more |
| `_range_league_vector` | One league row's range vector, in `features`' order. | `FielderSimilarityEngine._load_positional_averages` | — |
| `FielderSimilarityEngine` (class) | The fielder-to-fielder similarity engine. | 4 test files | — |
| `FielderSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `FeatureNormalizer`, `FielderProfile`, `PositionPartition`, `kernel.weighted_kernel` |
| `FielderSimilarityEngine.apply_calibration` | Rebuild the nine sub-score kernels from a fitted calibration report. | by name: `state.apply_calibration_to_engines`, `run_fit.validate_engine_medians` | `kernel.weighted_kernel`, `write_report.CalibrationReport` |
| `FielderSimilarityEngine.build` | Load the league means and the profiles, shrink them, and build the partitions. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `FielderProfile`, `FielderSimilarityEngine._load_positional_averages`, `build_partition`, `sim_jobs.SimJobRegistry.position` |
| `FielderSimilarityEngine._load_positional_averages` | Load each position's league-mean vectors per season, the shrinkage targets. | `FielderSimilarityEngine.build` | `_range_league_vector` |
| `FielderSimilarityEngine._load_profiles` | Load every fielder-position-season profile that meets the minimum sample. | by name: `FielderSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `FielderProfile`, `introspect.duck_columns`, `shrink_to_league.own_share` |
| `FielderSimilarityEngine._apply_shrinkage` | Shrink every profile's vectors toward the position's league mean. | by name: `FielderSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `sim_jobs.SimJobRegistry.position`, `shrink_to_league.shrink_to_league` |
| `FielderSimilarityEngine._get_rbfs_for_position` | Return (range_rbf, secondary_rbf, tertiary_rbf, error_rbf) for a position. | `FielderSimilarityEngine._score_pair`, `FielderSimilarityEngine.query` | `kernel.Kernel` |
| `FielderSimilarityEngine.query` | Score the query fielder against every profile at the same position. | by name: `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, +6 more | `FielderSimilarityEngine._get_rbfs_for_position`, `SimilarityResult`, `score_partition`, `running_game_replay.Pass.score` |
| `FielderSimilarityEngine.query_pair` | Score fielder B against fielder A at one position. | by name: `similarity_explorer._call_pair`, `check_scores._check_cross_season`, `check_scores._check_cross_season_fielder`, `check_scores._check_symmetry`, `check_scores._check_symmetry_fielder` | `SimilarityResult`, `sim_jobs.SimJobRegistry.position` |
| `FielderSimilarityEngine._score_pair` | Score two profiles at one position. | by name: `FielderSimilarityEngine.query_pair`, `baserunner.BaserunnerSimilarityEngine.query_pair`, `batter.BatterSimilarityEngine.query_pair`, `pitcher.PitcherSimilarityEngine.query_pair` | `FeatureNormalizer.normalize_arm`, `FeatureNormalizer.normalize_dp`, `FeatureNormalizer.normalize_error`, `FeatureNormalizer.normalize_range`, `FeatureNormalizer.normalize_specialty`, `FeatureNormalizer.normalize_star`, `FielderProfile`, `FielderSimilarityEngine._get_rbfs_for_position`, +2 more |
| `FielderSimilarityEngine.get_profile` | *(no docstring)* | by name: `similarity_explorer._call_get_profile` | `FielderProfile` |
| `FielderSimilarityEngine.profile_count` | *(no docstring)* | registered by `@property` | — |
| `FielderSimilarityEngine.asof_date` | The cutoff (asof_date) every loaded profile declared, or `None`. | registered by `@property` | — |
| `FielderSimilarityEngine.profile_ids` | Every (player_id, position, season) key in the engine. | by name: `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, `check_scores.run_fielder_diagnostics`, `check_scores.run_generic_diagnostics`, `run_fit.validate_engine_medians` | — |
| `FielderSimilarityEngine.profile_ids_for_position` | Every profile key at one position. | none found | — |

## `similarity/engines/catcher.py`

[Source](../../../similarity/engines/catcher.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `CatcherProfile` (class) | One catcher-season's defensive profile. | `CatcherPartition`, `CatcherSimilarityEngine.__init__`, `CatcherSimilarityEngine._load_profiles`, `CatcherSimilarityEngine.get_profile`, `FeatureNormalizer.fit`, `build_partition`, `score_partition`; 3 test files | — |
| `SimilarityResult` (class) | One entry in the similarity query output. | `catcher` (module level), `CatcherSimilarityEngine.query`, `CatcherSimilarityEngine.query_pair`, `score_partition` | — |
| `FeatureNormalizer` (class) | The z-score of each feature, fit on the population of catcher profiles. | `CatcherSimilarityEngine.__init__`, `build_partition`, `score_partition`; 2 test files | — |
| `FeatureNormalizer.fit` | *(no docstring)* | by name: `CatcherSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | `CatcherProfile`, `kernel.fit_zscore` |
| `FeatureNormalizer.normalize_framing` | *(no docstring)* | `CatcherSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_blocking` | *(no docstring)* | `CatcherSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_throwing` | *(no docstring)* | `CatcherSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_deterrence` | *(no docstring)* | `CatcherSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `CatcherPartition` (class) | Every catcher profile, with its z-scored feature matrices for scoring a query against all of them at once. | `CatcherSimilarityEngine.__init__`, `build_partition`, `score_partition`; 3 test files | `CatcherProfile` |
| `_zero_vec` | A vector of zeros: a missing deterrence group at the population mean. | `build_partition`, `score_partition` | — |
| `build_partition` | Fill the record: the z-scored rows of every profile's four groups, and each α. | `CatcherSimilarityEngine.build`; 2 test files | `CatcherPartition`, `CatcherProfile`, `FeatureNormalizer`, `FeatureNormalizer.normalize_blocking`, `FeatureNormalizer.normalize_deterrence`, `FeatureNormalizer.normalize_framing`, `FeatureNormalizer.normalize_throwing`, `_zero_vec` |
| `score_partition` | Score `query` against every profile but its own. | `CatcherSimilarityEngine.query` | `CatcherPartition`, `CatcherProfile`, `FeatureNormalizer`, `FeatureNormalizer.normalize_blocking`, `FeatureNormalizer.normalize_deterrence`, `FeatureNormalizer.normalize_framing`, `FeatureNormalizer.normalize_throwing`, `SimilarityResult`, +3 more |
| `CatcherSimilarityEngine` (class) | The catcher engine. | 4 test files | — |
| `CatcherSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `CatcherPartition`, `CatcherProfile`, `FeatureNormalizer`, `kernel.weighted_kernel` |
| `CatcherSimilarityEngine.apply_calibration` | Rebuild the four kernels from a fitted report. | by name: `state.apply_calibration_to_engines`, `run_fit.validate_engine_medians` | `kernel.weighted_kernel`, `write_report.CalibrationReport` |
| `CatcherSimilarityEngine.build` | Load the catcher profiles, shrink them and build the scoring matrices. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `build_partition` |
| `CatcherSimilarityEngine._load_league_averages` | *(no docstring)* | by name: `CatcherSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | — |
| `CatcherSimilarityEngine._load_profiles` | *(no docstring)* | by name: `CatcherSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `CatcherProfile`, `introspect.duck_columns`, `shrink_to_league.own_share` |
| `CatcherSimilarityEngine._apply_shrinkage` | Pull every profile toward its season's league-average row on the catcher's called pitches. | by name: `CatcherSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `shrink_to_league.shrink_to_league` |
| `CatcherSimilarityEngine.query` | Score the query catcher against every catcher profile. | by name: `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, +6 more | `SimilarityResult`, `score_partition`, `running_game_replay.Pass.score` |
| `CatcherSimilarityEngine.query_pair` | The score of catcher-season `catcher_b` against `catcher_a`. | by name: `similarity_explorer._call_pair`, `check_scores._check_cross_season`, `check_scores._check_cross_season_fielder`, `check_scores._check_symmetry`, `check_scores._check_symmetry_fielder` | `FeatureNormalizer.normalize_blocking`, `FeatureNormalizer.normalize_deterrence`, `FeatureNormalizer.normalize_framing`, `FeatureNormalizer.normalize_throwing`, `SimilarityResult`, `kernel.kernel_score` |
| `CatcherSimilarityEngine.get_profile` | *(no docstring)* | by name: `similarity_explorer._call_get_profile` | `CatcherProfile` |
| `CatcherSimilarityEngine.profile_count` | *(no docstring)* | registered by `@property` | — |
| `CatcherSimilarityEngine.asof_date` | The cutoff every loaded profile declared, or `None`. | registered by `@property` | — |
| `CatcherSimilarityEngine.profile_ids` | *(no docstring)* | by name: `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, `check_scores.run_fielder_diagnostics`, `check_scores.run_generic_diagnostics`, `run_fit.validate_engine_medians` | — |

## `similarity/engines/baserunner_steal.py`

[Source](../../../similarity/engines/baserunner_steal.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_no_lead` | The lead vector of a runner with no Savant row: NaN, never 0.0. | `BaserunnerStealProfile` | — |
| `BaserunnerStealProfile` (class) | One runner-season's stolen-base profile. | `BaserunnerStealSimilarityEngine.__init__`, `BaserunnerStealSimilarityEngine._load_profiles`, `BaserunnerStealSimilarityEngine.get_profile`, `FeatureNormalizer.fit`, `StealPartition`, `build_partition`, `score_partition`; 5 test files | `_no_lead` |
| `SimilarityResult` (class) | One entry in the similarity query output. | `BaserunnerStealSimilarityEngine.query`, `BaserunnerStealSimilarityEngine.query_pair`, `score_partition` | — |
| `FeatureNormalizer` (class) | The z-score of each feature, fit on the population of runner profiles. | `BaserunnerStealSimilarityEngine.__init__`, `build_partition`, `score_partition`; 2 test files | — |
| `FeatureNormalizer.fit` | *(no docstring)* | by name: `BaserunnerStealSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | `BaserunnerStealProfile`, `kernel.fit_zscore_measured` |
| `FeatureNormalizer.normalize_tendency` | *(no docstring)* | `BaserunnerStealSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_success` | *(no docstring)* | by name: `BaserunnerStealSimilarityEngine.query_pair`, `build_partition`, `score_partition`, `baserunner.BaserunnerSimilarityEngine._score_pair`, `baserunner.build_partition`, `baserunner.score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_lead` | *(no docstring)* | `BaserunnerStealSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `StealPartition` (class) | Every steal profile, with its z-scored feature matrices for scoring a query against all of them at once. | `BaserunnerStealSimilarityEngine.__init__`, `build_partition`, `score_partition`; 4 test files | `BaserunnerStealProfile` |
| `build_partition` | Fill the record: the z-scored tendency, success and lead rows of every profile, and each α. | `BaserunnerStealSimilarityEngine.build`; 3 test files | `BaserunnerStealProfile`, `FeatureNormalizer`, `FeatureNormalizer.normalize_lead`, `FeatureNormalizer.normalize_tendency`, `StealPartition` |
| `score_partition` | Score `query` against every profile but its own. | `BaserunnerStealSimilarityEngine.query` | `BaserunnerStealProfile`, `FeatureNormalizer`, `FeatureNormalizer.normalize_lead`, `FeatureNormalizer.normalize_tendency`, `SimilarityResult`, `StealPartition`, `_default_lead_rbf`, `kernel.Kernel`, +1 more |
| `_default_lead_rbf` | The lead kernel at the module bandwidth. | `BaserunnerStealSimilarityEngine.__init__`, `BaserunnerStealSimilarityEngine.apply_calibration`, `BaserunnerStealSimilarityEngine.query_pair`, `score_partition` | `kernel.Kernel`, `kernel.weighted_kernel` |
| `BaserunnerStealSimilarityEngine` (class) | The steal-runner engine. | `genexpr_crash_probe.run_engine`; 5 test files | — |
| `BaserunnerStealSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `BaserunnerStealProfile`, `FeatureNormalizer`, `StealPartition`, `_default_lead_rbf`, `kernel.weighted_kernel` |
| `BaserunnerStealSimilarityEngine.chances` | The runner's chances: the basis of the confidence and of the tendency and lead shrinkage. | `BaserunnerStealSimilarityEngine._apply_shrinkage`, `BaserunnerStealSimilarityEngine._load_profiles`; 1 test file | — |
| `BaserunnerStealSimilarityEngine.apply_calibration` | Rebuild the tendency, success and lead kernels from a fitted report. | by name: `state.apply_calibration_to_engines`, `run_fit.validate_engine_medians` | `_default_lead_rbf`, `kernel.weighted_kernel`, `write_report.CalibrationReport` |
| `BaserunnerStealSimilarityEngine.build` | Load the steal profiles, shrink them and build the scoring matrices. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `build_partition` |
| `BaserunnerStealSimilarityEngine._load_league_averages` | *(no docstring)* | by name: `BaserunnerStealSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | — |
| `BaserunnerStealSimilarityEngine._load_profiles` | *(no docstring)* | by name: `BaserunnerStealSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `BaserunnerStealProfile`, `BaserunnerStealSimilarityEngine.chances`, `introspect.duck_columns`, `shrink_to_league.own_share` |
| `BaserunnerStealSimilarityEngine._apply_shrinkage` | Pull every profile toward its season's league mean. | by name: `BaserunnerStealSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `BaserunnerStealSimilarityEngine.chances`, `shrink_to_league.shrink_to_league` |
| `BaserunnerStealSimilarityEngine.query` | Score the query runner against every steal profile. | by name: `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, +6 more | `SimilarityResult`, `score_partition`, `running_game_replay.Pass.score` |
| `BaserunnerStealSimilarityEngine.query_pair` | The score of runner-season `runner_b` against `runner_a`. | by name: `similarity_explorer._call_pair`, `check_scores._check_cross_season`, `check_scores._check_cross_season_fielder`, `check_scores._check_symmetry`, `check_scores._check_symmetry_fielder` | `FeatureNormalizer.normalize_lead`, `FeatureNormalizer.normalize_tendency`, `SimilarityResult`, `_default_lead_rbf`, `kernel.kernel_score` |
| `BaserunnerStealSimilarityEngine.get_profile` | *(no docstring)* | by name: `similarity_explorer._call_get_profile` | `BaserunnerStealProfile` |
| `BaserunnerStealSimilarityEngine.profile_count` | *(no docstring)* | registered by `@property` | — |
| `BaserunnerStealSimilarityEngine.asof_date` | The cutoff every loaded profile declared, or `None`. | registered by `@property` | — |
| `BaserunnerStealSimilarityEngine.profile_ids` | *(no docstring)* | by name: `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, `check_scores.run_fielder_diagnostics`, `check_scores.run_generic_diagnostics`, `run_fit.validate_engine_medians` | — |

## `similarity/engines/pitcher_steal.py`

[Source](../../../similarity/engines/pitcher_steal.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_no_hold` | The hold vector of a pitcher with no Savant row: NaN, never 0.0. | `PitcherStealProfile` | — |
| `PitcherStealProfile` (class) | One pitcher-season's hold profile. | `FeatureNormalizer.fit`, `PitcherStealPartition`, `PitcherStealSimilarityEngine.__init__`, `PitcherStealSimilarityEngine._load_profiles`, `PitcherStealSimilarityEngine.get_profile`, `build_partition`, `score_partition`; 3 test files | `_no_hold` |
| `SimilarityResult` (class) | One entry in the similarity query output. | `PitcherStealSimilarityEngine.query`, `PitcherStealSimilarityEngine.query_pair`, `score_partition` | — |
| `FeatureNormalizer` (class) | The z-score of each feature, fit on the population of pitcher profiles. | `PitcherStealSimilarityEngine.__init__`, `build_partition`, `score_partition`; 1 test file | — |
| `FeatureNormalizer.fit` | *(no docstring)* | by name: `PitcherStealSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | `PitcherStealProfile`, `kernel.fit_zscore_measured` |
| `FeatureNormalizer.normalize_outcome` | *(no docstring)* | `PitcherStealSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_hold` | *(no docstring)* | `PitcherStealSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `PitcherStealPartition` (class) | Every pitcher-hold profile, with its z-scored feature matrices for scoring a query against all of them at once. | `PitcherStealSimilarityEngine.__init__`, `build_partition`, `score_partition`; 3 test files | `PitcherStealProfile` |
| `build_partition` | Fill the record: the z-scored outcome and hold rows of every profile, and each α. | `PitcherStealSimilarityEngine.build`; 1 test file | `FeatureNormalizer`, `FeatureNormalizer.normalize_hold`, `FeatureNormalizer.normalize_outcome`, `PitcherStealPartition`, `PitcherStealProfile` |
| `score_partition` | Score `query` against every profile but its own. | `PitcherStealSimilarityEngine.query` | `FeatureNormalizer`, `FeatureNormalizer.normalize_hold`, `FeatureNormalizer.normalize_outcome`, `PitcherStealPartition`, `PitcherStealProfile`, `SimilarityResult`, `_default_hold_rbf`, `kernel.Kernel`, +1 more |
| `_default_hold_rbf` | The hold kernel at the module bandwidth. | `PitcherStealSimilarityEngine.__init__`, `PitcherStealSimilarityEngine.apply_calibration`, `PitcherStealSimilarityEngine.query_pair`, `score_partition` | `kernel.Kernel`, `kernel.weighted_kernel` |
| `PitcherStealSimilarityEngine` (class) | The pitcher-hold engine. | 4 test files | — |
| `PitcherStealSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `FeatureNormalizer`, `PitcherStealPartition`, `PitcherStealProfile`, `_default_hold_rbf`, `kernel.weighted_kernel` |
| `PitcherStealSimilarityEngine.apply_calibration` | Rebuild the outcome and hold kernels from a fitted report. | by name: `state.apply_calibration_to_engines`, `run_fit.validate_engine_medians` | `_default_hold_rbf`, `kernel.weighted_kernel`, `write_report.CalibrationReport` |
| `PitcherStealSimilarityEngine.build` | Load the pitcher-hold profiles, shrink them and build the scoring matrices. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `build_partition` |
| `PitcherStealSimilarityEngine._load_league_averages` | *(no docstring)* | by name: `PitcherStealSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build` | — |
| `PitcherStealSimilarityEngine._load_profiles` | *(no docstring)* | by name: `PitcherStealSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build` | `PitcherStealProfile`, `introspect.duck_columns`, `shrink_to_league.own_share` |
| `PitcherStealSimilarityEngine._apply_shrinkage` | Pull both groups toward the season's league mean on the pitcher's baserunner events (prior 25). | by name: `PitcherStealSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build` | `shrink_to_league.shrink_to_league` |
| `PitcherStealSimilarityEngine.query` | Score the query pitcher against every pitcher-hold profile, best first; `n` keeps the top n. | by name: `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, +6 more | `SimilarityResult`, `score_partition`, `running_game_replay.Pass.score` |
| `PitcherStealSimilarityEngine.query_pair` | The score of pitcher-season `pitcher_b` against `pitcher_a`. | by name: `similarity_explorer._call_pair`, `check_scores._check_cross_season`, `check_scores._check_cross_season_fielder`, `check_scores._check_symmetry`, `check_scores._check_symmetry_fielder` | `FeatureNormalizer.normalize_hold`, `FeatureNormalizer.normalize_outcome`, `SimilarityResult`, `_default_hold_rbf`, `kernel.kernel_score` |
| `PitcherStealSimilarityEngine.get_profile` | *(no docstring)* | by name: `similarity_explorer._call_get_profile` | `PitcherStealProfile` |
| `PitcherStealSimilarityEngine.profile_count` | *(no docstring)* | registered by `@property` | — |
| `PitcherStealSimilarityEngine.asof_date` | The cutoff every loaded profile declared, or `None`. | registered by `@property` | — |
| `PitcherStealSimilarityEngine.profile_ids` | *(no docstring)* | by name: `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, `check_scores.run_fielder_diagnostics`, `check_scores.run_generic_diagnostics`, `run_fit.validate_engine_medians` | — |

## `similarity/engines/baserunner.py`

[Source](../../../similarity/engines/baserunner.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `BaserunnerProfile` (class) | One runner-season's extra-base profile. | `BaserunnerPartition`, `BaserunnerSimilarityEngine.__init__`, `BaserunnerSimilarityEngine._load_profiles`, `BaserunnerSimilarityEngine._score_pair`, `BaserunnerSimilarityEngine.get_profile`, `FeatureNormalizer.fit`, `build_partition`, `score_partition`; 2 test files | — |
| `SimilarityResult` (class) | One entry in the similarity query output. | `BaserunnerSimilarityEngine.query`, `BaserunnerSimilarityEngine.query_pair`, `score_partition` | — |
| `FeatureNormalizer` (class) | The z-score of each feature, fit on the population of runner profiles. | `BaserunnerSimilarityEngine.__init__`, `build_partition`, `score_partition`; 2 test files | — |
| `FeatureNormalizer.fit` | *(no docstring)* | by name: `BaserunnerSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, +10 more | `BaserunnerProfile`, `kernel.fit_zscore_measured` |
| `FeatureNormalizer.normalize_speed` | *(no docstring)* | `BaserunnerSimilarityEngine._score_pair`, `build_partition`, `score_partition` | `kernel.zscore_keep_nan` |
| `FeatureNormalizer.normalize_aggression` | *(no docstring)* | by name: `BaserunnerSimilarityEngine._score_pair`, `build_partition`, `score_partition`, `manager.ManagerSimilarityEngine.query_pair`, `manager.build_partition`, `manager.score_partition` | `kernel.zscore_keep_nan` |
| `FeatureNormalizer.normalize_success` | *(no docstring)* | by name: `BaserunnerSimilarityEngine._score_pair`, `build_partition`, `score_partition`, `baserunner_steal.BaserunnerStealSimilarityEngine.query_pair`, `baserunner_steal.build_partition`, `baserunner_steal.score_partition` | `kernel.zscore_keep_nan` |
| `BaserunnerPartition` (class) | Every runner profile, with its z-scored feature matrices for scoring a query against all of them at once. | `BaserunnerSimilarityEngine.__init__`, `build_partition`, `score_partition`; 1 test file | `BaserunnerProfile` |
| `build_partition` | Fill the record: the z-scored speed, aggression and success rows of every profile, and each α. | `BaserunnerSimilarityEngine.build`; 2 test files | `BaserunnerPartition`, `BaserunnerProfile`, `FeatureNormalizer`, `FeatureNormalizer.normalize_speed` |
| `score_partition` | Score `query` against every profile but its own, with the masked kernel. | `BaserunnerSimilarityEngine.query` | `BaserunnerPartition`, `BaserunnerProfile`, `FeatureNormalizer`, `FeatureNormalizer.normalize_speed`, `SimilarityResult`, `kernel.Kernel`, `kernel.masked_kernel_scores` |
| `BaserunnerSimilarityEngine` (class) | The extra-base runner engine. | 4 test files | — |
| `BaserunnerSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `BaserunnerPartition`, `BaserunnerProfile`, `FeatureNormalizer`, `kernel.weighted_kernel` |
| `BaserunnerSimilarityEngine.apply_calibration` | Rebuild the speed, aggression and success kernels from a fitted report. | by name: `state.apply_calibration_to_engines`, `run_fit.validate_engine_medians` | `kernel.weighted_kernel`, `write_report.CalibrationReport` |
| `BaserunnerSimilarityEngine.build` | Load the runner profiles, shrink them and build the scoring matrices. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `build_partition` |
| `BaserunnerSimilarityEngine._load_league_averages` | *(no docstring)* | by name: `BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | — |
| `BaserunnerSimilarityEngine._load_profiles` | *(no docstring)* | by name: `BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `BaserunnerProfile`, `introspect.duck_columns`, `shrink_to_league.own_share` |
| `BaserunnerSimilarityEngine._apply_shrinkage` | Pull every profile toward its season's league-average row on the runner's extra-base chances. | by name: `BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `manager.ManagerSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `shrink_to_league.shrink_to_league` |
| `BaserunnerSimilarityEngine.query` | Score the query runner against every runner-season profile. | by name: `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, +6 more | `SimilarityResult`, `score_partition`, `running_game_replay.Pass.score` |
| `BaserunnerSimilarityEngine.query_pair` | The score of runner-season `runner_b` against `runner_a`. | by name: `similarity_explorer._call_pair`, `check_scores._check_cross_season`, `check_scores._check_cross_season_fielder`, `check_scores._check_symmetry`, `check_scores._check_symmetry_fielder` | `SimilarityResult` |
| `BaserunnerSimilarityEngine._score_pair` | The composite and the three sub-scores of one pair. | by name: `BaserunnerSimilarityEngine.query_pair`, `batter.BatterSimilarityEngine.query_pair`, `fielder.FielderSimilarityEngine.query_pair`, `pitcher.PitcherSimilarityEngine.query_pair` | `BaserunnerProfile`, `FeatureNormalizer.normalize_speed`, `kernel.masked_kernel_score` |
| `BaserunnerSimilarityEngine.get_profile` | *(no docstring)* | by name: `similarity_explorer._call_get_profile` | `BaserunnerProfile` |
| `BaserunnerSimilarityEngine.profile_count` | *(no docstring)* | registered by `@property` | — |
| `BaserunnerSimilarityEngine.asof_date` | The cutoff every loaded profile declared, or `None`. | registered by `@property` | — |
| `BaserunnerSimilarityEngine.profile_ids` | *(no docstring)* | by name: `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, `check_scores.run_fielder_diagnostics`, `check_scores.run_generic_diagnostics`, `run_fit.validate_engine_medians` | — |

## `similarity/engines/manager.py`

[Source](../../../similarity/engines/manager.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ManagerProfile` (class) | One manager-season's feature vectors, sample size and EB weight. | `FeatureNormalizer.fit`, `ManagerPartition`, `ManagerSimilarityEngine.__init__`, `ManagerSimilarityEngine._load_profiles`, `ManagerSimilarityEngine.get_profile`, `build_partition`, `score_partition`; 2 test files | — |
| `SimilarityResult` (class) | One candidate in a query's output: the composite and its three sub-scores. | `ManagerSimilarityEngine.query`, `ManagerSimilarityEngine.query_pair`, `score_partition` | — |
| `FeatureNormalizer` (class) | Z-score normalizer fit on the population of manager profiles. | `ManagerSimilarityEngine.__init__`, `build_partition`, `score_partition`; 2 test files | — |
| `FeatureNormalizer.fit` | *(no docstring)* | by name: `ManagerSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | `ManagerProfile`, `kernel.fit_zscore` |
| `FeatureNormalizer.normalize_usage` | *(no docstring)* | `ManagerSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_aggression` | *(no docstring)* | by name: `ManagerSimilarityEngine.query_pair`, `build_partition`, `score_partition`, `baserunner.BaserunnerSimilarityEngine._score_pair`, `baserunner.build_partition`, `baserunner.score_partition` | `kernel.zscore` |
| `FeatureNormalizer.normalize_platoon` | *(no docstring)* | `ManagerSimilarityEngine.query_pair`, `build_partition`, `score_partition` | `kernel.zscore` |
| `ManagerPartition` (class) | Every manager profile, with its normalized feature matrices, for vectorized scoring. | `ManagerSimilarityEngine.__init__`, `build_partition`, `score_partition`; 2 test files | `ManagerProfile` |
| `build_partition` | Fill the record: the z-scored usage, aggression and platoon rows of every profile, and each α. | `ManagerSimilarityEngine.build`; 2 test files | `FeatureNormalizer`, `FeatureNormalizer.normalize_platoon`, `FeatureNormalizer.normalize_usage`, `ManagerPartition`, `ManagerProfile` |
| `score_partition` | Score the query against every profile, its own manager-season left out. | `ManagerSimilarityEngine.query` | `FeatureNormalizer`, `FeatureNormalizer.normalize_platoon`, `FeatureNormalizer.normalize_usage`, `ManagerPartition`, `ManagerProfile`, `SimilarityResult`, `kernel.Kernel`, `kernel.kernel_scores` |
| `ManagerSimilarityEngine` (class) | The manager-to-manager similarity engine. | 3 test files | — |
| `ManagerSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `FeatureNormalizer`, `ManagerPartition`, `ManagerProfile`, `kernel.weighted_kernel` |
| `ManagerSimilarityEngine.apply_calibration` | Rebuild the usage, aggression and platoon kernels from a calibration report. | by name: `state.apply_calibration_to_engines`, `run_fit.validate_engine_medians` | `kernel.weighted_kernel`, `write_report.CalibrationReport` |
| `ManagerSimilarityEngine.build` | Load the profiles, shrink them, fit the normalizer and build the partition. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `build_partition` |
| `ManagerSimilarityEngine._load_league_averages` | Read each season's league means, the shrinkage target. | by name: `ManagerSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | — |
| `ManagerSimilarityEngine._load_profiles` | *(no docstring)* | by name: `ManagerSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build`; 1 test file | `ManagerProfile`, `introspect.duck_columns`, `shrink_to_league.own_share` |
| `ManagerSimilarityEngine._apply_shrinkage` | Shrink each profile toward its season's league mean, by games managed. | by name: `ManagerSimilarityEngine.build`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, `batter.BatterSimilarityEngine.build`, `catcher.CatcherSimilarityEngine.build`, `fielder.FielderSimilarityEngine.build`, `pitcher.PitcherSimilarityEngine.build`, `pitcher_steal.PitcherStealSimilarityEngine.build` | `shrink_to_league.shrink_to_league` |
| `ManagerSimilarityEngine.query` | Every other manager-season, sorted by the composite, descending. | by name: `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, +6 more | `SimilarityResult`, `score_partition`, `running_game_replay.Pass.score` |
| `ManagerSimilarityEngine.query_pair` | Score one manager-season against another; None when either is missing. | by name: `similarity_explorer._call_pair`, `check_scores._check_cross_season`, `check_scores._check_cross_season_fielder`, `check_scores._check_symmetry`, `check_scores._check_symmetry_fielder` | `FeatureNormalizer.normalize_platoon`, `FeatureNormalizer.normalize_usage`, `SimilarityResult`, `kernel.kernel_score` |
| `ManagerSimilarityEngine.get_profile` | *(no docstring)* | by name: `similarity_explorer._call_get_profile` | `ManagerProfile` |
| `ManagerSimilarityEngine.profile_count` | *(no docstring)* | registered by `@property` | — |
| `ManagerSimilarityEngine.profile_ids` | *(no docstring)* | by name: `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, `check_scores.run_fielder_diagnostics`, `check_scores.run_generic_diagnostics`, `run_fit.validate_engine_medians` | — |
| `ManagerSimilarityEngine.asof_date` | The cutoff every loaded profile declared, or `None`. | registered by `@property` | — |

## `similarity/engines/pitch_pitch.py`

[Source](../../../similarity/engines/pitch_pitch.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `PitchVector` (class) | One pitch, as a query vector for the index. | `PitchPitchSimilarityEngine.query`, `PitchPitchSimilarityEngine.query_batch`; 2 test files | — |
| `PitchVector.to_array` | The ten features as a float array, in PITCH_FEATURES order. | by name: `PitchPitchSimilarityEngine.query`, `PitchPitchSimilarityEngine.query_batch`, `batted_ball.BattedBallSimilarityEngine.query`, `batted_ball.BattedBallSimilarityEngine.query_batch`, `situation.SituationSimilarityEngine.query`, `situation.SituationSimilarityEngine.query_batch` | — |
| `NearestPitch` (class) | One pitch in a query's K nearest neighbours. | `PitchPitchSimilarityEngine.__init__`, `PitchPitchSimilarityEngine._apply_recency_boost`, `PitchPitchSimilarityEngine._load_pool`, `PitchPitchSimilarityEngine.query`, `PitchPitchSimilarityEngine.query_batch`; 2 test files | — |
| `PitchNormalizer` (class) | The z-score normalizer of the pitch vectors. | `PitchPitchSimilarityEngine.__init__`; 2 test files | — |
| `PitchNormalizer.fit` | Fit each feature's mean and standard deviation on the pool. | by name: `PitchPitchSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | — |
| `PitchNormalizer.normalize` | Scale one vector. | by name: `PitchPitchSimilarityEngine.query`, `batted_ball.BattedBallSimilarityEngine.query`, `situation.SituationSimilarityEngine.query`, `situation.SituationSimilarityEngine.query_batch` | — |
| `PitchNormalizer.normalize_batch` | Scale each row of a matrix, as `normalize` scales one vector. | by name: `PitchPitchSimilarityEngine.build`, `PitchPitchSimilarityEngine.query_batch`, `batted_ball.BattedBallSimilarityEngine.build`, `batted_ball.BattedBallSimilarityEngine.query_batch`, `situation.SituationSimilarityEngine.build` | — |
| `PitchPitchSimilarityEngine` (class) | The pitch-to-pitch engine over a FAISS index. | 2 test files | — |
| `PitchPitchSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `NearestPitch`, `PitchNormalizer` |
| `PitchPitchSimilarityEngine.build` | Load the pitch pool, fit the normalizer and build the FAISS index. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | — |
| `PitchPitchSimilarityEngine._load_pool` | Read the pool's feature matrix and one NearestPitch per row (distance 0.0). | by name: `PitchPitchSimilarityEngine.build`, `batted_ball.BattedBallSimilarityEngine.build` | `NearestPitch`, `_f` |
| `PitchPitchSimilarityEngine._apply_recency_boost` | Copy each pitch of the last RECENCY_BOOST_SEASONS seasons once, so it appears twice in the index. | by name: `PitchPitchSimilarityEngine.build`, `batted_ball.BattedBallSimilarityEngine.build` | `NearestPitch` |
| `PitchPitchSimilarityEngine._build_faiss_index` | Build the FAISS index of the kind the engine holds, and add the rows. | by name: `PitchPitchSimilarityEngine.build`, `batted_ball.BattedBallSimilarityEngine.build` | — |
| `PitchPitchSimilarityEngine.query` | The K nearest pitches to `vector`, closest first. | by name: `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, `check_scores.run_batter_diagnostics`, +6 more | `NearestPitch`, `PitchVector` |
| `PitchPitchSimilarityEngine.query_batch` | The K nearest pitches for each of several vectors, in one FAISS search. | none found | `NearestPitch`, `PitchVector` |
| `PitchPitchSimilarityEngine.index_size` | The number of indexed rows, the recency copies included. | registered by `@property` | — |
| `PitchPitchSimilarityEngine.is_built` | True when the index holds at least one row. | registered by `@property` | — |
| `_f` | A DuckDB value as a float: a Decimal converts, and None becomes NaN. | `PitchPitchSimilarityEngine._load_pool` | — |

## `similarity/engines/situation.py`

[Source](../../../similarity/engines/situation.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `SituationVector` (class) | One game state, as a query or an indexed row. | `SituationSimilarityEngine.query`, `SituationSimilarityEngine.query_batch`, `similarity_explorer.situation_query`; 5 test files | — |
| `SituationVector.to_array` | *(no docstring)* | by name: `SituationSimilarityEngine.query`, `SituationSimilarityEngine.query_batch`, `batted_ball.BattedBallSimilarityEngine.query`, `batted_ball.BattedBallSimilarityEngine.query_batch`, `pitch_pitch.PitchPitchSimilarityEngine.query`, `pitch_pitch.PitchPitchSimilarityEngine.query_batch` | — |
| `NearestSituation` (class) | One of the K nearest historical states a query returns. | `ColumnarSituationMeta.__getitem__`, `ColumnarSituationMeta.row`, `SituationSimilarityEngine._row_from_meta`, `SituationSimilarityEngine.query`, `SituationSimilarityEngine.query_batch`; 4 test files | — |
| `ColumnarSituationMeta` (class) | The per-row situation metadata, as parallel NumPy column arrays. | `ColumnarSituationMeta.empty`, `ColumnarSituationMeta.from_columns`, `SituationSimilarityEngine.__init__`, `SituationSimilarityEngine._load_situations`; 1 test file | — |
| `ColumnarSituationMeta.__post_init__` | *(no docstring)* | Python calls it | `sql_safety.ReadOnlyRoleCheck.flags` |
| `ColumnarSituationMeta.empty` | An empty store (zero rows), for an engine with no loaded situations. | `ColumnarSituationMeta.from_columns`, `SituationSimilarityEngine.__init__`, `SituationSimilarityEngine._load_situations`, `compute_workload._load_workload_records`, `compute_workload.compute_bullpen_workload`; 2 test files | `ColumnarSituationMeta` |
| `ColumnarSituationMeta.from_columns` | Build the store from the per-field Python lists the load collects. | `SituationSimilarityEngine._load_situations`; 1 test file | `ColumnarSituationMeta`, `ColumnarSituationMeta.empty` |
| `ColumnarSituationMeta.__len__` | *(no docstring)* | Python calls it | — |
| `ColumnarSituationMeta.row` | Rebuild the NearestSituation at `idx`; `distance` defaults to 0.0. | `ColumnarSituationMeta.__getitem__`, `ColumnarSituationMeta.__iter__`, `SituationSimilarityEngine._row_from_meta` | `NearestSituation` |
| `ColumnarSituationMeta.__getitem__` | *(no docstring)* | Python calls it | `ColumnarSituationMeta.row`, `NearestSituation` |
| `ColumnarSituationMeta.__iter__` | *(no docstring)* | Python calls it | `ColumnarSituationMeta.row` |
| `SituationNormalizer` (class) | The z-score and weight scaling of a situation vector. | `SituationSimilarityEngine.__init__`; 3 test files | — |
| `SituationNormalizer.fit` | Fit the means and standard deviations on the index matrix (N × n_features). | by name: `SituationSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | — |
| `SituationNormalizer.normalize` | Z-score and weight one situation vector. | by name: `SituationSimilarityEngine.query`, `SituationSimilarityEngine.query_batch`, `batted_ball.BattedBallSimilarityEngine.query`, `pitch_pitch.PitchPitchSimilarityEngine.query` | — |
| `SituationNormalizer.normalize_batch` | Z-score and weight every row of a situation matrix. | by name: `SituationSimilarityEngine.build`, `batted_ball.BattedBallSimilarityEngine.build`, `batted_ball.BattedBallSimilarityEngine.query_batch`, `pitch_pitch.PitchPitchSimilarityEngine.build`, `pitch_pitch.PitchPitchSimilarityEngine.query_batch` | — |
| `SituationSimilarityEngine` (class) | The situation-to-situation engine: a KD-tree over historical game states. | `build_coverage_report`; 4 test files | — |
| `SituationSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `ColumnarSituationMeta`, `ColumnarSituationMeta.empty`, `SituationNormalizer` |
| `SituationSimilarityEngine.build` | Load the historical situations from DuckDB and build the KD-tree. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `SituationSimilarityEngine._load_situations` |
| `SituationSimilarityEngine._load_situations` | Load the situations into a feature matrix and the columnar metadata. | `SituationSimilarityEngine.build` | `ColumnarSituationMeta`, `ColumnarSituationMeta.empty`, `ColumnarSituationMeta.from_columns` |
| `SituationSimilarityEngine.query` | Find the K historical situations nearest the query state. | by name: `SituationSimilarityEngine.query_batch`, `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, +5 more | `NearestSituation`, `SituationSimilarityEngine._row_from_meta`, `SituationVector` |
| `SituationSimilarityEngine.query_batch` | Find the K nearest situations for each query state, in one KD-tree call. | none found | `NearestSituation`, `SituationSimilarityEngine._row_from_meta`, `SituationVector` |
| `SituationSimilarityEngine._row_from_meta` | Rebuild the NearestSituation at `idx` with the query's distance. | `SituationSimilarityEngine.query`, `SituationSimilarityEngine.query_batch` | `ColumnarSituationMeta.row`, `NearestSituation` |
| `SituationSimilarityEngine.index_size` | The number of historical situations in the index. | registered by `@property` | — |
| `SituationSimilarityEngine.is_built` | *(no docstring)* | none found | — |
| `SituationSimilarityEngine.situation_count_by_outs` | The index's row count per outs value: {outs: count}. | none found | — |
| `SituationSimilarityEngine.situation_count_by_inning` | The index's row count per inning, in inning order: {inning: count}. | none found | `sorted_dict` |
| `sorted_dict` | The dict with its keys in sorted order. | `SituationSimilarityEngine.situation_count_by_inning`; 1 test file | — |
| `build_coverage_report` | A text table of the index's row count per (inning, outs). | 1 test file | `SituationSimilarityEngine` |

## `similarity/engines/batted_ball.py`

[Source](../../../similarity/engines/batted_ball.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `BattedBallVector` (class) | A query for the index. | `BattedBallSimilarityEngine.outcome_distribution`, `BattedBallSimilarityEngine.query`, `BattedBallSimilarityEngine.query_batch`; 2 test files | — |
| `BattedBallVector.to_array` | *(no docstring)* | by name: `BattedBallSimilarityEngine.query`, `BattedBallSimilarityEngine.query_batch`, `pitch_pitch.PitchPitchSimilarityEngine.query`, `pitch_pitch.PitchPitchSimilarityEngine.query_batch`, `situation.SituationSimilarityEngine.query`, `situation.SituationSimilarityEngine.query_batch` | — |
| `NearestBattedBall` (class) | One neighbor in a query's output, with its real outcome. | `BattedBallSimilarityEngine.__init__`, `BattedBallSimilarityEngine._apply_recency_boost`, `BattedBallSimilarityEngine._load_pool`, `BattedBallSimilarityEngine.query`, `BattedBallSimilarityEngine.query_batch`; 2 test files | — |
| `BattedBallNormalizer` (class) | Z-score normalizer for the batted-ball features; it also applies the weights. | `BattedBallSimilarityEngine.__init__`; 2 test files | — |
| `BattedBallNormalizer.fit` | *(no docstring)* | by name: `BattedBallSimilarityEngine.build`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `steal_weight_volume_probe.run`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, +10 more | — |
| `BattedBallNormalizer.normalize` | *(no docstring)* | by name: `BattedBallSimilarityEngine.query`, `pitch_pitch.PitchPitchSimilarityEngine.query`, `situation.SituationSimilarityEngine.query`, `situation.SituationSimilarityEngine.query_batch` | — |
| `BattedBallNormalizer.normalize_batch` | *(no docstring)* | by name: `BattedBallSimilarityEngine.build`, `BattedBallSimilarityEngine.query_batch`, `pitch_pitch.PitchPitchSimilarityEngine.build`, `pitch_pitch.PitchPitchSimilarityEngine.query_batch`, `situation.SituationSimilarityEngine.build` | — |
| `BattedBallSimilarityEngine` (class) | The batted-ball-to-batted-ball FAISS engine. | 2 test files | — |
| `BattedBallSimilarityEngine.__init__` | *(no docstring)* | Python calls it | `BattedBallNormalizer`, `NearestBattedBall` |
| `BattedBallSimilarityEngine.build` | Load the batted balls of `seasons` (every season when None) and index them. | by name: `state.build_all_engines`, `state.build_pitcher_engine`, `genexpr_crash_probe.run_engine`, `steal_weight_volume_probe.load_confidence`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.main`, `run_fit.sample_arsenal_distances`, +1 more | `BattedBallSimilarityEngine._select_spray_column` |
| `BattedBallSimilarityEngine._select_spray_column` | The pull-relative spray column when the table has it, else the raw one. | `BattedBallSimilarityEngine.build`; 1 test file | `introspect.duck_columns` |
| `BattedBallSimilarityEngine._load_pool` | *(no docstring)* | by name: `BattedBallSimilarityEngine.build`, `pitch_pitch.PitchPitchSimilarityEngine.build` | `NearestBattedBall`, `_f` |
| `BattedBallSimilarityEngine._apply_recency_boost` | Append a copy of every row from the last RECENCY_BOOST_SEASONS seasons. | by name: `BattedBallSimilarityEngine.build`, `pitch_pitch.PitchPitchSimilarityEngine.build` | `NearestBattedBall` |
| `BattedBallSimilarityEngine._build_faiss_index` | *(no docstring)* | by name: `BattedBallSimilarityEngine.build`, `pitch_pitch.PitchPitchSimilarityEngine.build` | — |
| `BattedBallSimilarityEngine.query` | The `k` nearest batted balls, nearest first. | by name: `BattedBallSimilarityEngine.outcome_distribution`, `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._call_query`, `similarity_explorer.situation_query`, `genexpr_crash_probe.run_engine`, `build_actor_scores.build_actor_sim_matrices`, `build_pitcher_scores.build_pitcher_sim_matrix`, `check_scores.run_baserunner_diagnostics`, +6 more | `BattedBallVector`, `NearestBattedBall` |
| `BattedBallSimilarityEngine.query_batch` | `query` for each vector, in one FAISS search. | none found | `BattedBallVector`, `NearestBattedBall` |
| `BattedBallSimilarityEngine.outcome_distribution` | The share of each `result_hits` value among the `k` nearest neighbors; an outcome no neighbor had is absent. | none found | `BattedBallVector` |
| `BattedBallSimilarityEngine.index_size` | *(no docstring)* | registered by `@property` | — |
| `BattedBallSimilarityEngine.is_built` | *(no docstring)* | registered by `@property` | — |
| `BattedBallSimilarityEngine.spray_column_used` | The spray column the last build read, or None before a build. | registered by `@property` | — |
| `_f` | A float, with NULL read as NaN. | `BattedBallSimilarityEngine._load_pool` | — |

## `similarity/engines/arsenal_distance.py`

[Source](../../../similarity/engines/arsenal_distance.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `bures_wasserstein_sq` | The squared Bures-Wasserstein distance between N(m1, C1) and N(m2, C2):: | `build_cost_matrix`; 3 test files | — |
| `build_cost_matrix` | The \|K_a\| × \|K_b\| cost matrix: entry (i, j) is the squared Bures-Wasserstein distance between component i of gmm_a and component j of gmm_b. | `arsenal_distance`; 1 test file | `bures_wasserstein_sq`, `pitcher.GMMModel` |
| `arsenal_distance` | The W₂ distance between two GMMs. | `arsenal_cache.ArsenalCache.get_or_compute`, `arsenal_cache.ArsenalCache.precompute`, `arsenal_cache._compute_w2_chunk`, `pitcher.arsenal_score`, `run_fit.sample_arsenal_distances`; 4 test files | `build_cost_matrix`, `greedy_transport`, `steal_weight_volume_probe.Factor.weight`, `pitcher.GMMModel` |
| `greedy_transport` | A greedy transport, for a host without POT. | `arsenal_distance`; 1 test file | — |

## `similarity/fit_constants/run_fit.py`

[Source](../../../similarity/fit_constants/run_fit.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fit_all_engines` | Fit every engine's constants from the profiles of `seasons`. | `main`; 1 test file | `baserunner.fit_baserunner_constants`, `baserunner_steal.fit_baserunner_steal_constants`, `batter.fit_batter_constants`, `catcher.fit_catcher_constants`, `fielder.fit_fielder_constants`, `manager.fit_manager_constants`, `pitcher.fit_arsenal_constants`, `pitcher.fit_pitcher_constants`, +2 more |
| `resolve_seasons` | Return the seasons to calibrate over. | `main` | — |
| `sample_arsenal_distances` | Build the pitcher engine and SAMPLE same-hand pairwise arsenal W₂ distances. | `main` | `arsenal_distance.arsenal_distance`, `pitcher.PitcherSimilarityEngine` |
| `validate_engine_medians` | Best-effort: build batter + pitcher engines, apply the report, and log the median similarity over a small random query sample — a sanity check that the fit lands near 0.50. | `main` | `batter.BatterSimilarityEngine`, `write_report.CalibrationReport`, `running_game_replay.Pass.score` |
| `parse_args` | The command's arguments. | `main` | — |
| `main` | Fit every engine's constants and write the calibration file. | `run_fit` (module level) | `fit_all_engines`, `parse_args`, `resolve_seasons`, `sample_arsenal_distances`, `validate_engine_medians` |

## `similarity/fit_constants/fit_shared.py`

[Source](../../../similarity/fit_constants/fit_shared.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `calibrate_sigma` | Find the RBF sigma that puts the median random pair at the target score. | `fit_sigma`; 2 test files | — |
| `calibrate_arsenal_gamma` | Find the gamma of `score = exp(-gamma · W₂²)` that puts the median pitcher pair at the target score. | `pitcher.fit_arsenal_constants`; 1 test file | — |
| `calibrate_eb_prior` | Estimate the empirical-Bayes prior strength (N_PRIOR) from the spread of the population. | `baserunner.fit_baserunner_constants`, `batter.fit_batter_constants`, `pitcher.fit_pitcher_constants` | — |
| `calibrate_reliability_weights` | Compute one reliability weight per feature: the correlation of the feature between two seasons of one player. | `baserunner.fit_baserunner_constants`, `batter.fit_batter_constants`, `fielder.fit_fielder_constants`; 2 test files | — |
| `reliable_pair_count` | Count the consecutive-season pairs that fit one feature's reliability weight. | `keep_defaults_on_thin_entries` | — |
| `keep_defaults_on_thin_entries` | Overwrite each thin entry of `weights` with its engine default. | `fielder.fit_fielder_constants` | `reliable_pair_count` |
| `has_columns` | Whether `derived.<table>` carries every one of `columns`. | `baserunner.fit_baserunner_constants`, `baserunner_steal.fit_baserunner_steal_constants`, `pitcher_steal.fit_pitcher_steal_constants` | `introspect.duck_columns` |
| `zscore_matrix` | Z-score each column, NaN-aware; a column with no spread divides by 1.0. | `baserunner.fit_baserunner_constants`, `baserunner_steal.fit_baserunner_steal_constants`, `batter.fit_batter_constants`, `catcher.fit_catcher_constants`, `fielder.fit_fielder_constants`, `manager.fit_manager_constants`, `pitcher.fit_pitcher_constants`, `pitcher_steal.fit_pitcher_steal_constants`; 3 test files | — |
| `fit_sigma` | Fit the RBF sigma, or return 0.0 when the matrix cannot give one. | `baserunner.fit_baserunner_constants`, `baserunner_steal.fit_baserunner_steal_constants`, `batter.fit_batter_constants`, `catcher.fit_catcher_constants`, `fielder.fit_fielder_constants`, `manager.fit_manager_constants`, `pitcher.fit_pitcher_constants`, `pitcher_steal.fit_pitcher_steal_constants`; 5 test files | `calibrate_sigma` |

## `similarity/fit_constants/write_report.py`

[Source](../../../similarity/fit_constants/write_report.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `CalibrationReport` (class) | Every calibrated engine constant, with the context it was fitted in. | `CalibrationReport.equals`, `CalibrationReport.from_dict`, `CalibrationReport.from_json`, `baserunner.BaserunnerSimilarityEngine.apply_calibration`, `baserunner_steal.BaserunnerStealSimilarityEngine.apply_calibration`, `batter.BatterSimilarityEngine.apply_calibration`, `catcher.CatcherSimilarityEngine.apply_calibration`, `fielder.FielderSimilarityEngine.apply_calibration`, +14 more; 10 test files | — |
| `CalibrationReport.summary` | The report as text, for a person to read. | by name: `sim_jobs.SimJobRegistry._play`, `betting._summary_and_winprob`, `game._store_history_run`, `game.simulate_game_endpoint`, `game.simulate_with_override_endpoint`, `historical_loader.run`, `run_fit.main` | — |
| `CalibrationReport._encode_value` | Convert one field value into a JSON-safe, round-trippable form. | `CalibrationReport.to_dict` | — |
| `CalibrationReport._decode_value` | Inverse of :meth:`_encode_value`. | `CalibrationReport.from_dict` | — |
| `CalibrationReport.to_dict` | A lossless, round-trippable dict of EVERY field. | by name: `CalibrationReport.to_json`, `compute_workload._load_workload_records`, `prop_validation.PropValidationReport.to_json` | `CalibrationReport._encode_value` |
| `CalibrationReport.to_json` | Serialize to a JSON string (round-trips via :meth:`from_json`). | by name: `sim_jobs.SimJobRegistry._play`, `run_fit.main`, `cache_codec.encode`, `prop_validation.write_reliability_curve_to_calibration_report`, `validate_props.run` | — |
| `CalibrationReport.from_dict` | Rebuild a CalibrationReport from a :meth:`to_dict` payload. | registered by `@classmethod`; 1 test file | `CalibrationReport`, `CalibrationReport._decode_value` |
| `CalibrationReport.from_json` | Rebuild a CalibrationReport from a :meth:`to_json` string. | `state.load_calibration_report`, `prop_validation.write_reliability_curve_to_calibration_report`; 4 test files | `CalibrationReport` |
| `CalibrationReport.equals` | Compare field by field, the NDArray fields included. | none found | `CalibrationReport` |

## `similarity/fit_constants/baserunner.py`

[Source](../../../similarity/fit_constants/baserunner.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fit_baserunner_constants` | Fit the speed, aggression and success sigmas, the prior and the weights. | `run_fit.fit_all_engines`; 2 test files | `fit_shared.calibrate_eb_prior`, `fit_shared.calibrate_reliability_weights`, `fit_shared.fit_sigma`, `fit_shared.has_columns`, `fit_shared.zscore_matrix`, `write_report.CalibrationReport` |

## `similarity/fit_constants/baserunner_steal.py`

[Source](../../../similarity/fit_constants/baserunner_steal.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fit_baserunner_steal_constants` | Fit the stolen-base engine's tendency, success and lead sigmas. | `run_fit.fit_all_engines`; 1 test file | `fit_shared.fit_sigma`, `fit_shared.has_columns`, `fit_shared.zscore_matrix`, `write_report.CalibrationReport` |

## `similarity/fit_constants/batter.py`

[Source](../../../similarity/fit_constants/batter.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fit_batter_constants` | Fit the batter engine's sigmas, prior and reliability weights. | `run_fit.fit_all_engines` | `introspect.duck_columns`, `fit_shared.calibrate_eb_prior`, `fit_shared.calibrate_reliability_weights`, `fit_shared.fit_sigma`, `fit_shared.zscore_matrix`, `write_report.CalibrationReport` |

## `similarity/fit_constants/catcher.py`

[Source](../../../similarity/fit_constants/catcher.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fit_catcher_constants` | Fit the catcher engine's four defensive sigmas. | `run_fit.fit_all_engines` | `fit_shared.fit_sigma`, `fit_shared.zscore_matrix`, `write_report.CalibrationReport` |

## `similarity/fit_constants/fielder.py`

[Source](../../../similarity/fit_constants/fielder.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_nan_block` | `width` columns of every row from `start` on, NULL as NaN. | `fit_fielder_constants` | — |
| `_fielder_pair_ids` | The id the reliability fit pairs on: one per player AND position. | `fit_fielder_constants` | — |
| `fit_fielder_constants` | Fit the fielder engine's sigmas and reliability weights. | `run_fit.fit_all_engines`; 2 test files | `_fielder_pair_ids`, `_nan_block`, `fit_shared.calibrate_reliability_weights`, `fit_shared.fit_sigma`, `fit_shared.keep_defaults_on_thin_entries`, `fit_shared.zscore_matrix`, `write_report.CalibrationReport` |

## `similarity/fit_constants/manager.py`

[Source](../../../similarity/fit_constants/manager.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fit_manager_constants` | Fit the manager engine's usage, aggression and platoon sigmas. | `run_fit.fit_all_engines`; 1 test file | `fit_shared.fit_sigma`, `fit_shared.zscore_matrix`, `write_report.CalibrationReport` |

## `similarity/fit_constants/pitcher.py`

[Source](../../../similarity/fit_constants/pitcher.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fit_pitcher_constants` | Fit the command sigma and the prior over the pitcher profiles. | `run_fit.fit_all_engines`; 1 test file | `introspect.duck_columns`, `fit_shared.calibrate_eb_prior`, `fit_shared.fit_sigma`, `fit_shared.zscore_matrix`, `write_report.CalibrationReport` |
| `fit_arsenal_constants` | Fit the arsenal anchor: the W₂ distance that scores `target`. | `run_fit.fit_all_engines` | `fit_shared.calibrate_arsenal_gamma`, `write_report.CalibrationReport` |

## `similarity/fit_constants/pitcher_steal.py`

[Source](../../../similarity/fit_constants/pitcher_steal.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fit_pitcher_steal_constants` | Fit the pitcher steal-prevention engine's outcome and hold sigmas. | `run_fit.fit_all_engines`; 1 test file | `fit_shared.fit_sigma`, `fit_shared.has_columns`, `fit_shared.zscore_matrix`, `write_report.CalibrationReport` |

## `similarity/check_scores.py`

[Source](../../../similarity/check_scores.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ScoreDistribution` (class) | The spread of one score (the composite or one sub-score) and its flags. | `DiagnosticReport`, `ScoreDistribution.from_array` | — |
| `ScoreDistribution.from_array` | *(no docstring)* | `run_baserunner_diagnostics`, `run_batter_diagnostics`, `run_fielder_diagnostics`, `run_generic_diagnostics` | `ScoreDistribution` |
| `ScoreDistribution.format_row` | *(no docstring)* | `DiagnosticReport.__str__` | — |
| `DiagnosticReport` (class) | The checks' results for one engine; `str()` renders the report. | `_check_cross_season`, `_check_cross_season_fielder`, `_check_dimensional_balance`, `_check_symmetry`, `_check_symmetry_fielder`, `run_baserunner_diagnostics`, `run_batter_diagnostics`, `run_fielder_diagnostics`, +1 more; 1 test file | `ScoreDistribution` |
| `DiagnosticReport.__str__` | *(no docstring)* | Python calls it | `ScoreDistribution.format_row` |
| `run_batter_diagnostics` | Run full diagnostics on a built BatterSimilarityEngine. | `main` | `DiagnosticReport`, `ScoreDistribution.from_array`, `_check_cross_season`, `_check_dimensional_balance`, `_check_symmetry`, `running_game_replay.Pass.score` |
| `run_fielder_diagnostics` | Run full diagnostics on a built FielderSimilarityEngine. | `main` | `DiagnosticReport`, `ScoreDistribution.from_array`, `_check_cross_season_fielder`, `_check_dimensional_balance`, `_check_symmetry_fielder`, `running_game_replay.Pass.score` |
| `run_baserunner_diagnostics` | Run full diagnostics on a built BaserunnerSimilarityEngine. | `main` | `DiagnosticReport`, `ScoreDistribution.from_array`, `_check_cross_season`, `_check_dimensional_balance`, `_check_symmetry`, `running_game_replay.Pass.score` |
| `_check_dimensional_balance` | Verify sub-score medians are in comparable ranges. | `run_baserunner_diagnostics`, `run_batter_diagnostics`, `run_fielder_diagnostics`, `run_generic_diagnostics` | `DiagnosticReport` |
| `_check_cross_season` | Check that same-player cross-season pairs score above the population median. | `run_baserunner_diagnostics`, `run_batter_diagnostics`, `run_generic_diagnostics` | `DiagnosticReport`, `running_game_replay.Pass.score` |
| `_check_cross_season_fielder` | Check that same-player same-position cross-season pairs score above the population median. | `run_fielder_diagnostics` | `DiagnosticReport`, `running_game_replay.Pass.score` |
| `_check_symmetry` | Spot-check that score(A, B) == score(B, A) for random pairs. | `run_baserunner_diagnostics`, `run_batter_diagnostics`, `run_generic_diagnostics` | `DiagnosticReport`, `running_game_replay.Pass.score` |
| `_check_symmetry_fielder` | Spot-check that score(A, B) == score(B, A) for random same-position pairs. | `run_fielder_diagnostics` | `DiagnosticReport`, `running_game_replay.Pass.score` |
| `run_generic_diagnostics` | Run full diagnostics on any RBF similarity engine. | `main`; 1 test file | `DiagnosticReport`, `ScoreDistribution.from_array`, `_check_cross_season`, `_check_dimensional_balance`, `_check_symmetry`, `running_game_replay.Pass.score` |
| `main` | Build one engine from a DuckDB file and print its check. | `check_scores` (module level); 1 test file | `run_baserunner_diagnostics`, `run_batter_diagnostics`, `run_fielder_diagnostics`, `run_generic_diagnostics` |
