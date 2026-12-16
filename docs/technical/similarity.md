# Similarity Engines

The `similarity/` folder scores how alike two things are: two players, two game states, two
pitches or two batted balls. It runs two steps of the program. Step 5 builds the score
matrices that the simulator's draws read as weights. Step 7 fits the engines' constants
(`make calibrate`). The app also builds all eleven engines at boot for the Similarity
Explorer. The profiles the engines read come from step 3 ([Player profiles](profiles.md));
the matrices travel to the workers in the bundle ([Bundle](bundle.md)).

## The steps, and the file of each

| Step | What it does | Files |
|---|---|---|
| The engines | Load one engine's profiles, shrink them, z-score them and score any two | [`engines/<actor>.py`](#the-player-engines), one per engine; the shared pieces [`engines/kernel.py`](#similarityengineskernelpy), [`engines/arsenal_distance.py`](#similarityenginesarsenal_distancepy), [`engines/arsenal_cache.py`](#similarityenginesarsenal_cachepy) |
| 5. Build the score matrices (nightly, in the bundle build) | Query each engine for every profile and write one matrix per role | [`build_actor_scores.py`](#similaritybuild_actor_scorespy) (the eight actor matrices); `build_pitcher_sim_matrix` in [`similarity/build_pitcher_scores.py`](../../similarity/build_pitcher_scores.py) (the pitcher matrix) |
| 5. Check the matrices | No matrix leans on the live player's own team | [`check_concentration.py`](#similaritycheck_concentrationpy) |
| 7. Fit the constants (by hand: `make calibrate`) | Fit every engine's bandwidths, priors and weights; write `/data/calibration.json` | [`fit_constants/run_fit.py`](#similarityfit_constantsrun_fitpy) (the run), [`fit_constants/fit_shared.py`](#similarityfit_constantsfit_sharedpy) (the shared fits), [`fit_constants/<engine>.py`](#similarityfit_constants-one-file-per-engine) (one fit per engine), [`fit_constants/write_report.py`](#similarityfit_constantswrite_reportpy) (the file) |
| Check an engine (by hand) | The spread, balance and symmetry of one engine's scores | [`check_scores.py`](#similaritycheck_scorespy): `python -m similarity.check_scores <engine>` |

[`similarity/backtesting/`](#similaritybacktesting) is an offline validation library; no
step calls it.

## The terms

| Term | Meaning |
|---|---|
| **Profile** | One player-season's numbers, as one engine reads them from a `derived.*` table. |
| **Sub-score** | The similarity of one feature group (a batter's discipline, a catcher's framing), from 0 to 1. |
| **Composite** | The weighted sum of an engine's sub-scores, times the pair confidence, clipped to [0, 1]. |
| **Kernel** | The function that turns the distance between two z-scored feature vectors into a sub-score: exp(−γ·d²), γ = 1 / (2σ²). An RBF kernel: a score that falls off as a bell curve with distance. |
| **Sigma (σ)** | A kernel's bandwidth: how fast its score falls with distance. |
| **Shrinkage** | The pull of a thin profile toward the season's league average: the player keeps the share α = n / (n + prior) of his own value (empirical-Bayes shrinkage). |
| **Pair confidence** | √min(α_a, α_b): a thin profile on either side lowers the composite. |
| **Group table** | The record of one engine's scoring arrays (`<X>Partition`): every profile's z-scored rows and α, built once, read by every query. |
| **W₂ distance** | The Wasserstein-2 distance between two pitch mixtures: the least cost to move one onto the other. |
| **GMM** | A Gaussian mixture model: one Gaussian per pitch cluster of a pitcher-season. |
| **Actor matrix** | One engine's score between every two player-seasons of one role, written to the bundle. |
| **Power** | The exponent the simulator puts on a score before it multiplies the score into a draw weight. Every power is 1 in production (owner ruling 2026-09-16). |

## How it fits together

The simulator never queries an engine during a game. A score reaches a draw through files on
disk:

1. The nightly bundle build runs `python -m bundle.build_bundle --what all`
   ([build_bundle.py](../../bundle/build_bundle.py); `make engine-artifacts`). It builds
   each engine fresh from DuckDB over the bundle's seasons: the four newest seasons of
   `sim.pitch_pool` (`RECENCY_FLOOR_SEASONS`).
2. `build_pitcher_sim_matrix` ([build_pitcher_scores.py](../../similarity/build_pitcher_scores.py))
   queries the pitcher engine once per profile. It writes the dense float32
   `pitcher_sim_matrix` into `pitcher_sim.npz`; a pair the engine did not score holds 0.0.
3. `build_actor_sim_matrices` ([build_actor_scores.py](../../similarity/build_actor_scores.py))
   queries seven engines the same way. It writes one matrix per role into `actor_sim/`:
   `manager_usage`, `batter`, `catcher`, `catcher_throwing`, `runner_steal`, `runner_adv`,
   `pitcher_steal` and one `fielder_<POS>` per position. A key is `id:season` (a fielder's is
   `id:POS:season`). The diagonal is 1.0, and an unscored pair is NaN. The two runner engines
   also score their thin profiles (`include_below_minimum=True`), so the matrices cover every
   runner the pools hold.
4. The same step writes `concentration.json`
   ([check_concentration.py](../../similarity/check_concentration.py)). For each catcher and
   fielder it compares the draw weight his matrix row puts on his own team's rows with that
   team's share of the pool. A p90 ratio above 3.0 (`CONCENTRATION_MAX_RATIO`) fails a build
   run with `--strict-concentration`; otherwise the build logs a warning.
5. Each simulation worker loads the bundle. The sampler gathers the live player's matrix row
   onto the player of each candidate pool row and multiplies the scores into the row weights
   ([Simulation](simulation.md)). At power 1 an unscored row weighs 1.0.
6. The build applies no calibration report. The matrices use each engine's module constants,
   so a refitted value reaches the simulator only when someone copies it into the constant.
   The app applies `/data/calibration.json` to its own engines at boot (`load_calibration`
   in [startup.py](../../api/app/startup.py) calls `apply_calibration_to_engines` in
   [state.py](../../api/app/state.py)). Which fitted values the draws should use is an open owner
   decision (SIM-587).

The app path: the lifespan builds the pitcher engine as `app.state.pitcher_engine` for the
pitcher distribution route, and all eleven engines as `app.state.engines` (`build_all_engines`
and `ENGINE_REGISTRY` in [state.py](../../api/app/state.py)). An engine that fails to build is
logged and left out.

The calibration path: `make calibrate` runs `python -m similarity.fit_constants.run_fit`, which
writes `/data/calibration.json`. The file reaches only the app's engines (point 6).

## The shared shape of a player engine

The eight player and manager engines share one design. Each stays a class, because it holds
its loaded profiles between queries:

- **One profile per player and season**, read from a `derived.*` table. The load skips a row
  that the profile build flagged `below_minimum_sample`, unless the build asks for thin
  profiles. The floors live in [`profiles/constants.py`](../../profiles/constants.py).
- **One cutoff per table** (SIM-551). Each engine reads the table's `asof_date` (the date the
  data runs through), refuses a table stamped at two dates, and exposes the date as
  `asof_date`.
- **Shrinkage** toward the season's league row of `derived.league_averages`. Every engine
  calls the one copy of the rule,
  [`profiles/shrink_to_league.py`](../../profiles/shrink_to_league.py), with its own prior
  (SIM-665). A missing own value takes the league value; a missing league value leaves the
  own value alone.
- **A normalizer** (`FeatureNormalizer`) fits each group's mean and standard deviation on the
  loaded profiles and z-scores a vector. The arithmetic is the one copy in
  [`kernel.py`](#similarityengineskernelpy) (`fit_zscore`, `zscore`).
- **A group table** (`<X>Partition`, a record of arrays). `build_partition` fills it once
  per build; `score_partition` scores one query against every profile in one vector step per
  sub-score. Both functions sit in the engine's own file.
- **The composite**: the weighted sum of the sub-scores, times the pair confidence, clipped to
  [0, 1].
- **`query(...)`** scores one profile against every profile of its table and leaves out only
  the exact query key; the player's other seasons stay in. **`query_pair(a, b)`** scores one
  pair through the engine's own pair path (`_score_pair` where the engine has one).
- **`apply_calibration(report)`** rebuilds the kernels from the report's fields. A field at
  0.0 or None keeps the module default.

**Watch out:** each engine runs `logging.basicConfig` when it is imported, and the
calibration report module imports the fielder engine, so importing either configures the
root logger.

## The shared pieces

### `similarity/engines/kernel.py`

[Source](../../similarity/engines/kernel.py) · 203 lines · Tests: [test_similarity_kernel.py](../../tests/unit/test_similarity_kernel.py), [test_weighted_rbf_kernel.py](../../tests/unit/test_weighted_rbf_kernel.py), [test_lead_distance.py](../../tests/unit/test_lead_distance.py)

The one copy of each kernel form and of the z-score. A kernel is the record
`Kernel(sigma, gamma, weights)`; the functions compute the score. The three forms give
different numbers, so they stay three:

| Function | What it does | Called from |
|---|---|---|
| `weighted_kernel(sigma, reliability_weights)` | A kernel whose weights are scaled to sum to 1. The exponent is then the weighted average squared distance per feature, so a sub-score's typical value does not depend on its feature count. | every player engine but the pitcher |
| `kernel_score` / `kernel_scores` | The weighted form, for one pair or one query against a matrix. A NaN gap counts as zero distance. | the batter, fielder, catcher, manager and both steal engines |
| `masked_kernel_score` / `masked_kernel_scores` | The weighted form over the features both sides have, divided by their weight. A missing feature drops out instead of reading as an exact match. A pair with no feature in common scores 1.0. | the advancement-runner engine |
| `mean_kernel(sigma)`, `mean_kernel_score` / `mean_kernel_scores` | No weights: the mean squared gap. A NaN gap counts as zero. | the pitcher's command sub-score |
| `fit_zscore(vecs)` | Each feature's mean and standard deviation, NaN-aware; no spread gives 1. | the normalizers of the batter, fielder, catcher, manager and pitcher |
| `fit_zscore_measured(vecs)` | The same; a feature no profile measured gets mean 0 and standard deviation 1. | the normalizers of the advancement runner and both steal engines |
| `zscore(vec, mean, std)` | The z-scores; a NaN becomes 0, the population mean. | every normalizer but the advancement runner's |
| `zscore_keep_nan(vec, mean, std)` | The z-scores; a NaN stays NaN, for the masked kernel. | the advancement runner's normalizer |

**Watch out:** do not merge the forms. The mean form equals the weighted form with equal
weights except in the last digit; the masked form differs wherever a feature is missing.

### `similarity/engines/arsenal_distance.py`

[Source](../../similarity/engines/arsenal_distance.py) · 151 lines · Tests: [test_similarity_kernel.py](../../tests/unit/test_similarity_kernel.py), [test_arsenal_w2_standardization.py](../../tests/unit/test_arsenal_w2_standardization.py), [test_pitcher_similarity.py](../../tests/unit/test_pitcher_similarity.py)

The W₂ distance between two pitchers' GMMs. The cost to move component i onto component j is
their squared Bures-Wasserstein distance (the closed-form W₂² between two Gaussians, which
reads the full covariance). An optimal transport between the components then gives the
distance.

| Function | What it does | Called from |
|---|---|---|
| `bures_wasserstein_sq(m1, C1, m2, C2)` | The closed form, with `scipy.linalg.sqrtm`; a tiny imaginary part is dropped and the result clamped at 0. | `build_cost_matrix` |
| `build_cost_matrix(gmm_a, gmm_b)` | The component-by-component cost matrix. | `arsenal_distance` |
| `arsenal_distance(gmm_a, gmm_b)` | The W₂ distance: POT's exact `ot.emd2` on the cost matrix, or `greedy_transport` without POT; inf when a GMM has no component. | `ArsenalCache`, `arsenal_score`, `run_fit.sample_arsenal_distances` |
| `greedy_transport(wa, wb, cost)` | Moves mass from the cheapest pair up. Not optimal, close for a few components. | `arsenal_distance` without POT |

**Watch out:** the distance is not bitwise symmetric: d(a, b) and d(b, a) can differ in the
last digit. The cache keeps the orientation it computes first.

### `similarity/engines/arsenal_cache.py`

[Source](../../similarity/engines/arsenal_cache.py) · 432 lines · Tests: [test_arsenal_cache_vectorized.py](../../tests/unit/test_arsenal_cache_vectorized.py), [test_pitcher_similarity.py](../../tests/unit/test_pitcher_similarity.py), [test_pitcher_engine_calibration.py](../../tests/unit/test_pitcher_engine_calibration.py)

`ArsenalCache`, the pitcher engine's store of pairwise W₂ distances. One distance costs about
0.5 ms, and a query scores every same-hand pitcher, so the cache keeps each distance once. It
stores the raw distance, not the score, so a new `ARSENAL_SCALE` needs no recompute. It stays
a class: it holds the distances between queries.

| Function / class | What it does | Called from |
|---|---|---|
| `row_distances(query, profiles)` | The query's whole row of raw distances: 0.0 for itself, inf for a pair without both GMMs. One slice of a dense matrix when one covers the population; otherwise each missing pair is computed and kept. | `pitcher.score_partition` |
| `precompute(profiles, n_workers)` | Fills every pair, serially or on a process pool (`_compute_w2_chunk`). | `PitcherSimilarityEngine.precompute_arsenal_cache` |
| `finite_distances()` | Every cached finite distance. | `PitcherSimilarityEngine.apply_calibration` (a fallback median) |
| `save` / `load` | A pickle file of the distances. | `precompute_arsenal_cache(save_path=...)`; `PitcherSimilarityEngine.build(arsenal_cache_path=...)` |

**Watch out:** `load` unpickles, which can run code from the file: load only a file this
engine wrote. `_compute_w2_chunk` is a process-pool target, so it stays at module level. The
cache logs as `pitcher_similarity`.

## The player engines

Each row: the engine's file, its feature groups and their weights, and the draw it feeds.
The flag defaults live in [flags.py](../../simulation/flags.py); the production values live
in the `app` service of [docker-compose.yml](../../docker-compose.yml).

| Engine | Feature groups (weight) | The draw it feeds today |
|---|---|---|
| Pitcher ([pitcher.py](../../similarity/engines/pitcher.py)) | Arsenal 0.65 (velocity, induced vertical break, horizontal break, spin rate, spin axis, release x, release z, extension); command 0.35 (seven plate-discipline rates) | The pitch draw, the pitch-result draw, the pitching-change draw and the reliever draw's "stuff" weight. Matrix: `pitcher_sim.npz`. |
| Batter ([batter.py](../../similarity/engines/batter.py)) | Discipline 0.32, batted ball 0.28, platoon 0.12, power 0.08, physical swing and stance 0.20 | The pitch draw, the pitch-result draw and the fielding draw. Matrix: `batter`. |
| Fielder ([fielder.py](../../similarity/engines/fielder.py)) | Infield: range 0.45, double play 0.30, errors 0.15, specialty 0.10. Outfield: range 0.40, arm 0.30, star plays 0.15, errors 0.15 | The fielding draw and the advancement draws. Matrices: `fielder_1B` … `fielder_RF`. |
| Advancement runner ([baserunner.py](../../similarity/engines/baserunner.py)) | Speed 0.35, aggression 0.40, success 0.25 | The advancement draws. Matrix: `runner_adv`. |
| Steal runner ([baserunner_steal.py](../../similarity/engines/baserunner_steal.py)) | Tendency 0.45, lead 0.45, success 0.10 | The pickoff draw and the steal draw. Matrix: `runner_steal`. |
| Catcher ([catcher.py](../../similarity/engines/catcher.py)) | Framing ≈0.529, blocking ≈0.235, throwing ≈0.141, deterrence ≈0.094 | The throwing sub-score alone feeds the pickoff and steal draws (matrix `catcher_throwing`). The composite matrix `catcher` feeds no draw. |
| Pitcher against the run ([pitcher_steal.py](../../similarity/engines/pitcher_steal.py)) | Outcome 0.35, hold 0.65 | The pickoff draw and the steal draw. Matrix: `pitcher_steal`. |
| Manager ([manager.py](../../similarity/engines/manager.py)) | Pitcher usage 0.40, offensive aggressiveness 0.35, platoon 0.25 | The usage sub-score alone weights the pitching-change draw. Matrix: `manager_usage`. |

### `similarity/engines/pitcher.py`

[Source](../../similarity/engines/pitcher.py) · 1,318 lines · Tests: [test_pitcher_similarity.py](../../tests/unit/test_pitcher_similarity.py), [test_pitcher_similarity_contract.py](../../tests/unit/test_pitcher_similarity_contract.py), [test_pitcher_engine_calibration.py](../../tests/unit/test_pitcher_engine_calibration.py), [test_arsenal_w2_standardization.py](../../tests/unit/test_arsenal_w2_standardization.py), [test_arm_angle_decision.py](../../tests/unit/test_arm_angle_decision.py)

Compares two pitcher-seasons of the same throwing hand. Each pitcher-season's arsenal is a GMM
over eight dimensions, fitted by the profile build. The arsenal score is
exp(−W₂ / `ARSENAL_SCALE`), with the scale 4.10 by default (the median pair at 0.50;
CLAUDE.md §10). The command score is the mean-form kernel over seven rates (walk, strikeout,
called-plus-swinging-strike, zone take, chase, zone and whiff rates). The composite is
0.65 × arsenal + 0.35 × command, times the pair confidence. A pair without both GMMs moves
the arsenal weight onto the command score (× 1 / 0.35). The shrinkage prior is 5 pitches.
Data: `derived.pitcher_season_metrics` and `derived.league_averages`.

| Function / class | What it does | Called from |
|---|---|---|
| `PitcherSimilarityEngine.build(seasons=None)` | Loads the league averages and the profiles, shrinks the command rates, merges each GMM component under 30 pitches into the component nearest in the fit's own standard deviations (`enforce_min_cluster_size`), moves every GMM into z-scores (`standardize_gmm`) and fills the two hand tables. | `api.app.state.build_pitcher_engine`, `api.app.state.build_all_engines`, `build_pitcher_sim_matrix`, `run_fit.sample_arsenal_distances` |
| `PitcherSimilarityEngine.query(pitcher_id, season, n=None)` | Scores one pitcher-season against every same-hand profile, highest first. | `api/routes/similarity/similarity.py`, `api/routes/similarity/similarity_explorer.py`, `build_pitcher_sim_matrix` |
| `PitcherSimilarityEngine.apply_calibration` | Converts the report's `arsenal_gamma` and median W₂ into the linear scale (`arsenal_scale_from_gamma`: scale = 1 / (γ · median)) and rewrites the module global `ARSENAL_SCALE`. It reads only the arsenal fields. | `api.app.state.apply_calibration_to_engines` |
| `HandednessPartition`, `build_partition`, `score_partition` | One hand's group table; the command scores in one step, the arsenal scores from one row of the cache. | `build`, `query` |
| `arsenal_score(gmm_a, gmm_b)` | exp(−W₂ / `ARSENAL_SCALE`); 0.0 for an infinite distance. | tests; the engine scores through the cache |

**Watch out:** `ARSENAL_SCALE` is a module global on purpose. `apply_calibration` rewrites it,
and `arsenal_score`, `score_partition` and `_score_pair` read it at call time, so a new scale
reaches every pitcher engine in the process. The report's `sigma_command` and
`eb_n_prior_pitcher` are fitted but not applied (SIM-587). The loader reads the chase and
zone-take rates into each other's slots of the command vector (SIM-579).

**The arm-angle and spin-shape decision (SIM-533, owner decision 2026-09-19).** Savant's arm
angle, active spin and spin-axis deviation are NOT features. The release point is already
three of the arsenal's eight dimensions, and the arm angle is the release point measured from
the shoulder; the rest is the shoulder's posture, which the ball's flight does not carry. The
spin-shape numbers are formulas on columns the arsenal already holds. On 67,941 same-hand
pairs of 2024, no candidate added more than 0.009 R² on the outcomes the score does not read.
A weight per arsenal dimension is a candidate for the comprehensive sweep (SIM-548), not a
feature. The record is the decision block above `GMM_FEATURE_NAMES` and
[the study plan](../audit/2026-09-18-sim533-pitcher-arm-angle-spin-shape-plan.md).
`tests/unit/test_arm_angle_decision.py` holds that no profile build, engine or artifact
builder reads Savant's arm angle.

### `similarity/engines/batter.py`

[Source](../../similarity/engines/batter.py) · 1,306 lines · Tests: [test_batter_similarity.py](../../tests/unit/test_batter_similarity.py), [test_batter_physical_features.py](../../tests/unit/profiles/test_batter_physical_features.py), [test_engine_build_smoke.py](../../tests/unit/test_engine_build_smoke.py)

Compares batter-seasons on five sub-scores:

- **Discipline (0.32):** first-pitch take, chase, zone swing, contact, whiff, strikeout and
  walk rates.
- **Batted ball (0.28):** ground-ball and fly-ball rates, pull and opposite-field rates
  relative to the batter's side, average exit velocity and launch angle, hard-hit and barrel
  rates.
- **Platoon (0.12):** discipline rates plus the ground-ball and barrel rates, split by
  pitcher hand and compared side for side. A split counts with 30 or more plate appearances.
- **Power (0.08):** home-run rate, xBA, xSLG and maximum exit velocity.
- **Physical swing and stance (0.20; SIM-529):** ten Statcast measurements of how the batter
  swings and stands, each held overall and per pitcher hand. Savant publishes them from 2023.

With a pitcher hand given (`vs_hand`), the platoon group leads: 0.24 / 0.20 / 0.28 / 0.08 /
0.20. When no batter in the built population has physical data, `sub_score_weights` drops the
physical group and uses the four-group split (0.40 / 0.35 / 0.15 / 0.10). The bats penalty
multiplies the composite: 0.92 for opposite sides, 0.97 against a switch hitter, 1.00 for the
same side. One table holds every batter. The shrinkage prior is 5 plate appearances. Data:
`derived.batter_season_metrics`.

| Function / class | What it does | Called from |
|---|---|---|
| `BatterSimilarityEngine.build` | Loads, shrinks, fits the normalizer and fills one table. | `api.app.state.build_all_engines`, `build_actor_sim_matrices` |
| `BatterSimilarityEngine.query(batter_id, season, n=None, vs_hand=None)` | Scores one batter-season against every other. | `build_actor_sim_matrices` (the `batter` matrix), `api/routes/similarity/similarity_explorer.py` |
| `BatterSimilarityEngine.apply_calibration` | Rebuilds the five kernels from the report's sigmas and reliability weights. | `api.app.state.apply_calibration_to_engines` |
| `BatterPartition`, `build_partition`, `score_partition` | The table and its vector scoring. | `build`, `query` |
| `bats_penalty` / `bats_penalty_vector` | The handedness multiplier. | `score_partition`, `_score_pair` |

**Watch out:** the profile build writes no xBA or xSLG, so both read 0.0 for every batter
(SIM-611). `_score_pair` (behind `query_pair`) disagrees with `score_partition` below 30 plate
appearances on a side (SIM-604). The calibration reads the batter columns by position;
change `fit_constants/batter.py` with any feature list.

### `similarity/engines/fielder.py`

[Source](../../similarity/engines/fielder.py) · 1,532 lines · Tests: [test_fielder_similarity.py](../../tests/unit/test_fielder_similarity.py), [test_fielder_oaa_jump_model.py](../../tests/unit/test_fielder_oaa_jump_model.py), [test_outfield_arm_model.py](../../tests/unit/test_outfield_arm_model.py)

Compares fielder-seasons strictly within one position; each of 1B, 2B, 3B, SS, LF, CF and RF
has its own table (`PositionPartition`), and a player's seasons at two positions are two
profiles.

- **Infield:** range 0.45 (our outs above average to the glove side, to the arm side,
  charging and going deep, the catch percentage added, and Savant's outs above average per
  100 of our chances), double play 0.30 (2B and SS add the pivot), errors 0.15 (fielding and
  throwing), specialty 0.10 (bunt defense; the scoop at 1B).
- **Outfield:** range 0.40 (the same six features plus the three parts of Savant's outfield
  jump: reaction, burst, route; SIM-532), arm 0.30 (throw velocity, advancement prevention,
  thrown-out rate; SIM-550), star plays 0.15 (catch rates on 5-star, 4-star and routine
  chances), errors 0.15.

The shrinkage prior is 15 batted balls, because defensive metrics stabilize slowly
(CLAUDE.md §10). The jump parts shrink on their own plays (prior 25) and the two arm rates on
the arm's chances (prior 50). Data: `derived.fielder_season_metrics`; the positional league
rows come from `derived.league_averages`.

| Function / class | What it does | Called from |
|---|---|---|
| `FielderSimilarityEngine.build` | Loads the positional averages and the profiles, shrinks them and fills one table per position. | `api.app.state.build_all_engines`, `build_actor_sim_matrices` |
| `FielderSimilarityEngine.query(player_id, position, season, n=None)` | Scores one fielder-season against the same position. An unknown position or profile returns an empty list. | `build_actor_sim_matrices` (one `fielder_<POS>` matrix per position), `api/routes/similarity/similarity_explorer.py` |
| `FielderSimilarityEngine.apply_calibration` | Rebuilds the eight position-group kernels from the report. | `api.app.state.apply_calibration_to_engines` |
| `PositionPartition`, `build_partition`, `score_partition` | One position's table and its vector scoring. | `build`, `query` |

**Watch out:** never widen a table across positions. Savant's outs above average and the
three jump parts load as NaN when a league row lacks them; an absent measurement is never
0.0. `query_pair` returns an infielder's specialty and error scores in the other order from
`query` (SIM-603).

### `similarity/engines/baserunner.py`

[Source](../../similarity/engines/baserunner.py) · 792 lines · Tests: [test_baserunner_extra_base_similarity.py](../../tests/unit/test_baserunner_extra_base_similarity.py), [test_lead_distance.py](../../tests/unit/test_lead_distance.py), [test_calibration_reconciliation.py](../../tests/unit/test_calibration_reconciliation.py)

The advancement-runner engine: compares runners on taking the extra base on a ball in play.
Speed 0.35 (sprint speed); aggression 0.40 (the overall and four per-situation attempt rates,
the stop rate, and Savant's attempt rate above expectation, SIM-531); success 0.25 (the
overall and per-situation success rates). One table holds every runner. It scores with the
masked kernel, and its normalizer keeps a NaN. The prior is 15 extra-base chances. Data:
`derived.baserunner_season_metrics`.

| Function / class | What it does | Called from |
|---|---|---|
| `BaserunnerSimilarityEngine.build(seasons=None, *, include_below_minimum=False)` | Loads the profiles; the flag also loads the thin ones. | `api.app.state.build_all_engines`, `build_actor_sim_matrices` (as `runner_adv`, thin profiles in) |
| `BaserunnerSimilarityEngine.apply_calibration` | Rebuilds the three kernels; refuses a reliability vector of the wrong length with a warning. | `api.app.state.apply_calibration_to_engines` |
| `BaserunnerPartition`, `build_partition`, `score_partition` | The table and its masked vector scoring. | `build`, `query` |

**Watch out:** Savant's attempt rate above expectation loads NULL as NaN, because 0.0 is a
real reading there. `RBF_SIGMA_SPEED` is a tuned 0.8171; the calibration's 0.0 value keeps it
when sprint speed is empty.

### `similarity/engines/baserunner_steal.py`

[Source](../../similarity/engines/baserunner_steal.py) · 774 lines · Tests: [test_baserunner_steal_engine.py](../../tests/unit/test_baserunner_steal_engine.py), [test_baserunner_steal_scores.py](../../tests/unit/test_baserunner_steal_scores.py), [test_lead_distance.py](../../tests/unit/test_lead_distance.py)

The steal-runner engine. Tendency 0.45 (attempts per plate appearance begun on first, and at
third per plate appearance begun on second); lead 0.45 (the lead off the bag and the jump on
the delivery, in feet, from Savant's basestealing board; SIM-531); success 0.10. Each weight
is the group's share of its year-to-year repeat (owner decision 2026-09-16). A pair without a
lead on both sides scores on tendency and success, renormalized, and `lead_score` is None.
The pair confidence uses chances (prior 50), and the success group shrinks on attempts (prior
20). Data: `derived.baserunner_steal_metrics`.

| Function / class | What it does | Called from |
|---|---|---|
| `BaserunnerStealSimilarityEngine.build(seasons=None, *, include_below_minimum=False)` | Loads the profiles; the flag also loads the thin ones. | `api.app.state.build_all_engines`, `build_actor_sim_matrices` (as `runner_steal`, thin profiles in) |
| `StealPartition`, `build_partition`, `score_partition` | The table; three groups when both sides carry a lead, otherwise two. | `build`, `query` |
| `BaserunnerStealSimilarityEngine.apply_calibration` | Rebuilds the three kernels. | `api.app.state.apply_calibration_to_engines` |

**Watch out:** `RBF_SIGMA_LEAD` (0.9836) is the value `make calibrate` fitted. The bundle
build reads no report, so a refit is copied in by hand.

### `similarity/engines/catcher.py`

[Source](../../similarity/engines/catcher.py) · 720 lines · Tests: [test_catcher_similarity_scores.py](../../tests/unit/test_catcher_similarity_scores.py), [test_catcher_engine_throwing.py](../../tests/unit/test_catcher_engine_throwing.py), [test_engine_calibration_regression.py](../../tests/unit/test_engine_calibration_regression.py)

Compares catcher-seasons on four defensive sub-scores: framing (strikes above expectation per
called pitch, framing runs, shadow-zone and heart-zone strike rates), blocking, throwing
execution (pop time, caught-stealing rate, arm strength; the result field `throwing_score`)
and deterrence (steal attempts against per opportunity). The weights keep the ratio
45 : 20 : 12 : 8. The prior is 15 called pitches (SIM-611). The load keeps the rows the
profile build does not flag `below_minimum_sample`; the build flags a catcher who faced fewer
than 10 steal attempts. A catcher with no deterrence vector sits at the population mean.
Data: `derived.catcher_season_metrics`.

| Function / class | What it does | Called from |
|---|---|---|
| `CatcherSimilarityEngine.build` | Loads and shrinks the profiles. | `api.app.state.build_all_engines`, `build_actor_sim_matrices` |
| `CatcherSimilarityEngine.query` / `query_pair` | Scores one catcher-season against every other. | `build_actor_sim_matrices` (`catcher` and `catcher_throwing`), `api/routes/similarity/similarity_explorer.py` |
| `CatcherSimilarityEngine.apply_calibration` | Rebuilds the four kernels from the report's sigmas. | `api.app.state.apply_calibration_to_engines` |
| `CatcherPartition`, `build_partition`, `score_partition` | The table and its vector scoring. | `build`, `query` |

**Watch out:** the catcher receiving ratio (`SIM_CATCHER_RECEIVING`, production 0; its enable
is SIM-526) is a separate mechanism built from `receiving.json`. It does not read this
engine.

### `similarity/engines/pitcher_steal.py`

[Source](../../similarity/engines/pitcher_steal.py) · 587 lines · Tests: [test_pitcher_steal_similarity.py](../../tests/unit/test_pitcher_steal_similarity.py), [test_lead_distance.py](../../tests/unit/test_lead_distance.py)

The pitcher-against-the-run engine. Outcome 0.35 (stolen bases allowed per nine innings, the
caught-stealing rate when runners go, the attempt rate allowed); hold 0.65 (the lead and the
jump the pitcher allows, in feet, from Savant's pitcher running-game board; SIM-531). A pair
without a hold measurement on both sides scores on the outcome alone, and `hold_score` is
None. Both groups shrink on baserunner events (prior 25). Holding runners is a skill of its
own, so this engine is apart from the pitcher engine. Data: `derived.pitcher_steal_metrics`.

| Function / class | What it does | Called from |
|---|---|---|
| `PitcherStealSimilarityEngine.build` | Loads and shrinks the profiles. | `api.app.state.build_all_engines`, `build_actor_sim_matrices` |
| `PitcherStealPartition`, `build_partition`, `score_partition` | The table; two groups when both sides carry a hold. | `build`, `query` |
| `PitcherStealSimilarityEngine.apply_calibration` | Rebuilds the kernels from the report's sigmas. | `api.app.state.apply_calibration_to_engines` |

### `similarity/engines/manager.py`

[Source](../../similarity/engines/manager.py) · 654 lines · Tests: [test_manager_similarity.py](../../tests/unit/test_manager_similarity.py), [test_manager_usage_score.py](../../tests/unit/test_manager_usage_score.py)

Compares manager-seasons. Pitcher usage 0.40 (starter pitch count, starts ended before 100
pitches, the closer's entry leverage, relievers' share of high-leverage pitches, opener and
bulk-relief rates, the share of available relievers used); offensive aggressiveness 0.35;
platoon and matchups 0.25. The prior is 30 games managed. Data:
`derived.manager_season_metrics`.

| Function / class | What it does | Called from |
|---|---|---|
| `ManagerSimilarityEngine.build` | Loads and shrinks the profiles. | `api.app.state.build_all_engines`, `build_actor_sim_matrices` |
| `ManagerSimilarityEngine.query` / `query_pair` | Scores one manager-season against every other. The result carries `usage_score`, which has no pair confidence. | `build_actor_sim_matrices` (`manager_usage`), `api/routes/similarity/similarity_explorer.py` |
| `ManagerSimilarityEngine.apply_calibration` | Rebuilds the three kernels from the report. | `api.app.state.apply_calibration_to_engines` |
| `ManagerPartition`, `build_partition`, `score_partition` | The table and its vector scoring. | `build`, `query` |

**Watch out:** the hit-and-run rate and the double-switch rate read 0.0 for every manager
(SIM-611). The calibration reads the seventeen columns by position.

## The distance engines

These three return a distance, not a 0-to-1 score, and no draw reads them.

### `similarity/engines/situation.py`

[Source](../../similarity/engines/situation.py) · 741 lines · Tests: [test_situation_similarity.py](../../tests/unit/test_situation_similarity.py), [test_situation_engine_queries.py](../../tests/unit/test_situation_engine_queries.py), [test_situation_metadata_store.py](../../tests/unit/test_situation_metadata_store.py)

Finds the K historical plate appearances whose state before the first pitch is nearest a
query state. It z-scores eleven features, scales each by the square root of its weight, and
indexes them in a KD-tree (a search tree that splits the space one feature at a time). The
score difference is clipped to ±5. Data: `derived.at_bat_situations`.

| Function / class | What it does | Called from |
|---|---|---|
| `SituationSimilarityEngine.build(seasons=None)` | Loads the situations, z-scores them and builds the tree. Refuses an empty load; warns under 1,000 rows. | `api.app.state.build_all_engines` |
| `query(vector, k=50)` / `query_batch` | The K-nearest lookup; raises `RuntimeError` before `build`. | `api/routes/similarity/similarity_explorer.py` (`POST /api/similarity/situation/query`) |
| `ColumnarSituationMeta` | Each row's metadata as parallel NumPy columns. | `query` |
| `build_coverage_report(engine)` | The count of situations by outs and inning, as text. | tests |

### `similarity/engines/pitch_pitch.py`

[Source](../../similarity/engines/pitch_pitch.py) · 515 lines · Tests: [test_pitch_pitch_engine.py](../../tests/unit/test_pitch_pitch_engine.py), [test_pitch_result_split.py](../../tests/unit/test_pitch_result_split.py), [test_engine_build_smoke.py](../../tests/unit/test_engine_build_smoke.py)

Indexes every pitch of `sim.pitch_pool` by ten physics features in FAISS (a library for fast
nearest-neighbour search; `IndexFlatL2`, an exact search; `index_kind="hnsw"` builds an
approximate graph index). The weights (`FEATURE_WEIGHTS`) are hand-set.

| Function / class | What it does | Called from |
|---|---|---|
| `PitchPitchSimilarityEngine.build(seasons=None, recency_boost=False)` | Loads the pool, z-scores and weights the features, builds the index. The boost adds a second copy of the last two seasons' pitches. | `api.app.state.build_all_engines` |
| `query` / `query_batch` | The K-nearest pitch lookup. | no route calls it |

**Watch out:** the sampler keeps a copy of `FEATURE_WEIGHTS` so it never imports FAISS.
`tests/unit/test_pitch_result_split.py` holds the copy equal to the engine's weights.

### `similarity/engines/batted_ball.py`

[Source](../../similarity/engines/batted_ball.py) · 520 lines · Tests: [test_batted_ball_engine.py](../../tests/unit/test_batted_ball_engine.py), [test_engine_build_smoke.py](../../tests/unit/test_engine_build_smoke.py)

Indexes the batted balls of `sim.outcome_pool` that carry all three launch measures, in FAISS.
Each neighbour carries its real outcome (`result_hits`: 0 = no hit, 1 = single … 4 = home
run).

| Function / class | What it does | Called from |
|---|---|---|
| `BattedBallSimilarityEngine.build(seasons=None, recency_boost=False)` | Picks `pull_relative_spray_angle` when the table has it (else `spray_angle`, with a log line) and builds the index. | `api.app.state.build_all_engines` |
| `query` / `query_batch` / `outcome_distribution` | The K-nearest lookup, and the share of each outcome among the K nearest. | no route calls them |

## Step 5: the score matrices

### `similarity/build_actor_scores.py`

[Source](../../similarity/build_actor_scores.py) · 226 lines · Tests: [test_actor_matrices.py](../../tests/unit/test_actor_matrices.py), [test_actor_powers.py](../../tests/unit/test_actor_powers.py), [test_bundle_no_pickle.py](../../tests/unit/bundle/test_bundle_no_pickle.py)

| Function / class | What it does | Called from |
|---|---|---|
| `build_actor_sim_matrices(duckdb_path, out_dir, seasons, *, limit=None, strict=False, only=None)` | Builds each engine once (the two runner engines with their thin profiles), queries every profile, and writes one `.npz` per matrix, `manifest.json` and `concentration.json`. `only` rebuilds the named matrices and merges their sizes into the manifest, with no concentration report. | `bundle.build_bundle` |
| `_ACTOR_SIM_ENGINES` / `_ACTOR_SIM_SPECS` | The engine of each role, and each matrix's engine, score field and key fields. | `build_actor_sim_matrices` |
| `_matrix_from_queries` | One matrix from one engine's query: 1.0 on the diagonal, NaN for an unscored pair. | `build_actor_sim_matrices` |
| `_ENGINE_LOADER` | The seam a test swaps for a fake engine. | tests |

**Watch out:** `_key_of` joins with a list, not a generator; the generator form crashed in
this loop once (the random crash class of CLAUDE.md §2a).

### `similarity/check_concentration.py`

[Source](../../similarity/check_concentration.py) · 182 lines · Tests: [test_actor_matrices.py](../../tests/unit/test_actor_matrices.py), [test_actor_powers.py](../../tests/unit/test_actor_powers.py)

| Function / class | What it does | Called from |
|---|---|---|
| `concentration_share(matrix, live_row, row_actor_col, row_pitcher, staff, power=1.0)` | Three shares of one live profile's row: the weighted own-staff share, the unweighted share and the effective-sample share. An unscored pair weighs 1.0. | `concentration_report` |
| `concentration_report(duckdb_path, sim_dir, seasons, powers=None)` | The check over the catcher matrices (on the pitch pool) and the fielder matrices (on the batted-ball pool): the median, p90 and maximum own-staff ratio of each. | `build_actor_sim_matrices` |
| `CONCENTRATION_MAX_RATIO` | 3.0: the largest p90 ratio a matrix may reach. | `build_actor_sim_matrices`, `bundle.build_bundle` |
| `FIELDER_POSITION_NAMES` | The fielder matrices' positions, 3 to 9. | both modules |

## Step 7: fit the constants

`make calibrate` fits each engine's constants from the spread of its profiles; it needs no
outcome data. Each fit re-reads its engine's profile columns with its own SQL and fits in the
same feature space the engine scores in.

### `similarity/fit_constants/run_fit.py`

[Source](../../similarity/fit_constants/run_fit.py) · 315 lines · Tests: [test_fit_all_engines.py](../../tests/unit/test_fit_all_engines.py)

| Function / class | What it does | Called from |
|---|---|---|
| `main(argv=None)` | The command: reads the seasons, samples the arsenal distances, fits, writes the JSON file, and with `--validate` logs the batter engine's median score. | `make calibrate` (`python -m similarity.fit_constants.run_fit`) |
| `fit_all_engines(duckdb_path, seasons, target_median_score=0.50, arsenal_w2_distances=None)` | Opens the file read-only and runs the batter, pitcher, arsenal, fielder, advancement-runner, catcher, steal-runner, pitcher-steal and manager fits in that order. Returns one `CalibrationReport`. | `main` |
| `resolve_seasons` | `--seasons`, else the seasons of `derived.batter_season_metrics`, else `DEFAULT_SEASONS`. | `main` |
| `sample_arsenal_distances(duckdb_path, seasons, n_pairs, seed)` | Builds the pitcher engine and samples 40,000 same-hand pairs' W₂ distances (seed 406). | `main` |
| `validate_engine_medians` | Best effort: the batter engine's mean per-query median score with the report applied. | `main --validate` |

**Watch out:** the catcher, steal-runner, pitcher-against-the-run and manager fits skip an
absent table; the batter, pitcher, fielder and advancement-runner fits raise on one. The run
writes the whole file, so it drops the win-probability reliability curve until
`scripts/validate_props.py --write-calibration` writes it back (CLAUDE.md §2b).

### `similarity/fit_constants/fit_shared.py`

[Source](../../similarity/fit_constants/fit_shared.py) · 420 lines · Tests: [test_calibration_reconciliation.py](../../tests/unit/test_calibration_reconciliation.py), [test_engine_calibration_regression.py](../../tests/unit/test_engine_calibration_regression.py), [test_calibration_fit_and_apply.py](../../tests/unit/test_calibration_fit_and_apply.py)

The fits every engine shares. Each reads a feature matrix and returns one fitted value.

| Function / class | What it does | Called from |
|---|---|---|
| `calibrate_sigma` | Samples random pairs and returns the kernel bandwidth σ that puts the median pair at the target score (0.50). Returns `degenerate_value` when the pairs have no spread. | `fit_sigma` |
| `fit_sigma(zmatrix, target)` | `calibrate_sigma`, but 0.0 (the engines' keep-the-default value) for an empty matrix or one with no spread, so a degenerate fit never overrides a tuned default. | every engine's fit |
| `zscore_matrix(mat)` | Z-scores each column, NaN-aware; a column with no spread divides by 1. | every engine's fit |
| `has_columns(conn, table, columns)` | Whether `derived.<table>` carries every column (through `db.introspect.duck_columns`). | the advancement-runner, steal-runner and pitcher-steal fits |
| `calibrate_arsenal_gamma` | The γ of exp(−γ·W₂²) that puts the median pitcher pair at the target; 0.173 when no distance is finite. | `fit_arsenal_constants` |
| `calibrate_eb_prior` | The shrinkage prior: the median ratio of within-player to between-player variance, clamped to [5, 200]; 50 with fewer than 20 rows. | the batter, pitcher and advancement-runner fits |
| `calibrate_reliability_weights` | One weight per feature: its correlation between consecutive seasons of one player, clamped to [0.1, 1]. A fielder id carries the position, so a pair never crosses positions. | the batter, fielder and advancement-runner fits |
| `keep_defaults_on_thin_entries` / `reliable_pair_count` | A feature that fewer than `RELIABILITY_MIN_PAIRS` (20) season pairs measure keeps its engine default weight and logs a warning. | the fielder fit |

**Watch out:** the batter and advancement-runner reliability fits pair each player's first
two rows in the table's stored order (SIM-637), and seven fits read their tables with no
`ORDER BY` (SIM-638), so two runs on two builds of the same data can fit other values.

### `similarity/fit_constants/` (one file per engine)

[Source](../../similarity/fit_constants/) · Tests: [test_calibration_fit_and_apply.py](../../tests/unit/test_calibration_fit_and_apply.py), [test_lead_distance.py](../../tests/unit/test_lead_distance.py), [test_fielder_oaa_jump_model.py](../../tests/unit/test_fielder_oaa_jump_model.py), [test_outfield_arm_model.py](../../tests/unit/test_outfield_arm_model.py)

Each function takes `(conn, seasons, target, report)` and returns the report with its
engine's fields set.

| Module | Lines | Function: what it fits |
|---|---|---|
| [`batter.py`](../../similarity/fit_constants/batter.py) | 195 | `fit_batter_constants`: the five batter sigmas, the prior and the reliability weights. The platoon block fits over batters with 30 or more plate appearances against right-handers; under 20 such rows it takes the discipline sigma. The physical block fits over the rows that carry all ten features. |
| [`pitcher.py`](../../similarity/fit_constants/pitcher.py) | 114 | `fit_pitcher_constants`: the command sigma and the prior. `fit_arsenal_constants(dists, target, report)`: the arsenal anchor from the W₂ distances the caller passes. |
| [`fielder.py`](../../similarity/fit_constants/fielder.py) | 360 | `fit_fielder_constants`: the infield and outfield sigmas and reliability weights. NULL loads as NaN, and a pair is two consecutive seasons at one position. |
| [`baserunner.py`](../../similarity/fit_constants/baserunner.py) | 150 | `fit_baserunner_constants`: the advancement runner's three sigmas, prior and weights. |
| [`catcher.py`](../../similarity/fit_constants/catcher.py) | 76 | `fit_catcher_constants`: the four catcher sigmas. |
| [`baserunner_steal.py`](../../similarity/fit_constants/baserunner_steal.py) | 69 | `fit_baserunner_steal_constants`: the tendency, success and lead sigmas. The lead fits over rows with both lead features. |
| [`pitcher_steal.py`](../../similarity/fit_constants/pitcher_steal.py) | 68 | `fit_pitcher_steal_constants`: the outcome and hold sigmas. The hold fits over rows with both hold features. |
| [`manager.py`](../../similarity/fit_constants/manager.py) | 69 | `fit_manager_constants`: the usage, aggression and platoon sigmas. |

**Watch out:** the fits read columns by position after a fixed prefix. When an engine's
SELECT or feature order changes, change its fit in the same commit, or the fit lands in the
wrong feature space with no error. The catcher fit repeats the engine's framing and blocking
SQL expressions; keep the two in step.

### `similarity/fit_constants/write_report.py`

[Source](../../similarity/fit_constants/write_report.py) · 344 lines · Tests: [test_calibration_report_json.py](../../tests/unit/test_calibration_report_json.py), [test_calibration_fit_and_apply.py](../../tests/unit/test_calibration_fit_and_apply.py), [test_validate_props.py](../../tests/unit/test_validate_props.py)

`CalibrationReport`, the record of every fitted value. It also carries the win-probability
reliability curve, which the prop validation writes.

| Function / class | What it does | Called from |
|---|---|---|
| `CalibrationReport` | The sigmas, priors, reliability weights, arsenal anchor (`arsenal_gamma`, `arsenal_median_w2`), the reliability curve and the fit's metadata. A field at 0.0 or None means "keep the default". | `api.app.state.load_calibration_report`, every engine's `apply_calibration`, `simulation.outputs.win_probability`, `simulation.prop_validation` |
| `summary()` | The report as text, with the reliability blocks of `_RELIABILITY_BLOCKS`. | `run_fit.main` |
| `to_json` / `from_json` / `equals` | A lossless JSON form; numpy arrays are tagged. An unknown key is ignored and a missing key takes its default. | `run_fit.main`, `api.app.state.load_calibration_report` |

## Checks by hand

### `similarity/check_scores.py`

[Source](../../similarity/check_scores.py) · 891 lines · Tests: [test_check_scores_command.py](../../tests/unit/test_check_scores_command.py), [test_baserunner_steal_scores.py](../../tests/unit/test_baserunner_steal_scores.py)

Checks a built engine's scores without changing the engine: a collapsed, inflated or flat
score, the balance between sub-scores, a player's similarity to his own other seasons, and
symmetry. `python -m similarity.check_scores <engine> [--duckdb-path ...] [--seasons ...]`
builds one of seven engines and prints its report.

| Function / class | What it does | Called from |
|---|---|---|
| `main(argv=None)` | The command. | by hand |
| `ScoreDistribution.from_array` | The spread of one score and three flags: collapsed (median under 0.05), inflated (median over 0.95), no discrimination (standard deviation under 0.05). | every runner |
| `run_batter_diagnostics` / `run_fielder_diagnostics` / `run_baserunner_diagnostics` | Engine-specific runners: sample query profiles, collect every sub-score, run the checks. | `main` |
| `run_generic_diagnostics(engine, sub_score_names, ...)` | The same for any engine keyed by (player, season) with named sub-scores. | `main` (the catcher, manager and both steal engines) |

## Backtesting

### `similarity/backtesting/`

[Source](../../similarity/backtesting/) · Tests: [test_probabilistic_backtester.py](../../tests/unit/test_probabilistic_backtester.py), [test_recency_walk_forward.py](../../tests/unit/pools/test_recency_walk_forward.py)

An offline validation library on in-memory data; no database, no live caller. The production
win-probability and prop calibration runs on the binary path of
[prop_validation.py](../../simulation/prop_validation.py), which imports only the constants
`DEFAULT_N_BINS` and `OUTCOME_PROB_EPS` from here.

| Module | Lines | What it holds |
|---|---|---|
| [`__init__.py`](../../similarity/backtesting/__init__.py) | 46 | Re-exports the two modules' public names. |
| [`backtester.py`](../../similarity/backtesting/backtester.py) | 540 | Scores of an (n, c) probability matrix against n labels: `expected_calibration_error` (the binned gap between stated confidence and hit rate), `brier_score`, `log_loss`, `reliability_curve`, `evaluate_distributions`. `walk_forward_ablation` scores a model against a league-average baseline on expanding-window folds. |
| [`recency_walk_forward.py`](../../similarity/backtesting/recency_walk_forward.py) | 334 | `walk_forward_folds` (expanding-window season splits), `recency_weighted_prediction` (a k-nearest-neighbour average, k 8, with or without the pool's `recency_weight`) and `walk_forward_recency_eval` (the error change the weight brings, per fold). |
