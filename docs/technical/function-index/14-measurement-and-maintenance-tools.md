# Function index: 14. Measurement and maintenance tools

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-14) says what this stage is.

## `validation/sim_stats.py`

[Source](../../../validation/sim_stats.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_dsn` | *(no docstring)* | `resolve_state` | `dsn.require_dsn` |
| `resolve_state` | Resolve the GameState and put the venue park factor on it (SIM-449). | `main`, `fatigue_probe.run`, `manager_probe.run`, `running_game_replay.build_sampler`, `offline_draw_fit.main` | `_dsn`, `build_game_inputs.resolve_manager_profiles_onto_state`, `build_game_inputs.resolve_park_run_factor`, `build_game_inputs.resolve_venue_id`, `resolve_lineup.resolve_game_state` |
| `_per_team_box` | Aggregate one team's box from boxscore lines filtered by lineup ids. | `_game_summary` | — |
| `_game_summary` | Per-game summary: both-teams totals + per-team home/away splits + final R. | `main`; 1 test file | `_per_team_box` |
| `outs_credit_check` | Compare the pitchers' credited outs with the outs each game played (SIM-557). | `main`; 1 test file | — |
| `_outs_credit_line` | The report line of the outs check. | `main`; 1 test file | — |
| `_outs_mismatch_lines` | One line for each differing game-simulation the check names (SIM-557). | `main` | — |
| `_mean_sd` | *(no docstring)* | `_aggregate` | — |
| `_aggregate` | Roll up a list of per-game (one entry per iter) summaries to a single flat dict of per-channel means. | `main` | `_mean_sd` |
| `_print_report` | *(no docstring)* | `main` | — |
| `_fence_counter_summary` | One report line and one record for the sampler's `fence_counts`. | `main`; 1 test file | — |
| `_margin_counter_summary` | One report line and one record for the sampler's `bb_margin_counts` (the wall-margin band, plan §12.7): [applied, fallback (too few rows), skipped (not an air ball / over / no margin / off)]. | `main`; 1 test file | — |
| `_fence_d_read` | The §7 D thresholds as a read: PASS when every share sits inside. | `main`; 1 test file | — |
| `main` | *(no docstring)* | `sim_stats` (module level); 1 test file | `_aggregate`, `_fence_counter_summary`, `_fence_d_read`, `_game_summary`, `_margin_counter_summary`, `_outs_credit_line`, `_outs_mismatch_lines`, `_print_report`, +8 more |

## `validation/balanced_game_set.py`

[Source](../../../validation/balanced_game_set.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_dsn` | *(no docstring)* | `main`, `fence_check.lane_expectations` | `dsn.require_dsn` |
| `_slates` | Every regular-season date in `seasons` with fifteen Final games, every home team distinct, and every game's starting lineups ingested. | `main` | — |
| `_lineups` | Each game's eighteen starting batters and two starting pitchers. | `main`, `fence_check.lane_expectations` | — |
| `PoolRates` (class) | Per actor-season own rates from the pools (recency-weighted) and the pool's own totals, over `seasons`. | `_game_expectation`, `main`, `fence_check.lane_expectations`; 1 test file | — |
| `PoolRates.__init__` | *(no docstring)* | Python calls it | `sql.sql_seasons` |
| `PoolRates.actor_rates` | *(no docstring)* | `_game_expectation`, `fence_check.expectation_se` | — |
| `_game_expectation` | The game's actor-matched expectation per channel: the batters' own rates (equal plate appearances) and the starters' own rates (the starter share of the game's plate appearances, the rest at the pool totals), averaged. | `main`, `fence_check.lane_expectations` | `PoolRates`, `PoolRates.actor_rates` |
| `_park_factors` | *(no docstring)* | `main`; 1 test file | `sql.sql_seasons` |
| `_balanced_order` | Extremes paired, each pair low-then-high (the bands.py rule). | `main` | — |
| `main` | *(no docstring)* | `balanced_game_set` (module level); 1 test file | `PoolRates`, `_balanced_order`, `_dsn`, `_game_expectation`, `_lineups`, `_park_factors`, `_slates`, `choose_seasons.last_n_seasons` |

## `validation/accuracy/accuracy_comparison.py`

[Source](../../../validation/accuracy/accuracy_comparison.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_open_parent_duckdb` | The sim DuckDB of the parent process, or `None`. | `run` | `build_game_inputs.open_sim_duckdb` |
| `run` | Run the comparison, print its tables, write the JSON report and return the exit code. | `main`; 3 test files | `_open_parent_duckdb`, `state.load_calibration_report`, `dsn.dsn_label`, `win_probability.CalibrationMap.from_report`, `build_game_inputs.UnresolvedParkFactorError`, `grading.market_shape_tally`, `grading.warn_market_shapes`, `hypothetical_return.aggregate_hypothetical_return`, +10 more |
| `parse_args` | *(no docstring)* | `main`; 4 test files | `pricing.resolve_benchmark_book` |
| `main` | *(no docstring)* | `accuracy_comparison` (module level) | `parse_args`, `run`, `dsn.require_dsn` |

## `validation/accuracy/calibrate_markets.py`

[Source](../../../validation/accuracy/calibrate_markets.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `odds_row_key` | SIM-555: the odds rows one report was graded against, from its `params`. | `refuse_mixed_odds_rows`; 1 test file | — |
| `_describe` | A stamp's value for the refusal message; `None` = the stamp is missing. | `refuse_mixed_odds_rows` | — |
| `refuse_mixed_odds_rows` | SIM-555: refuse reports graded against different odds rows. | `load_fit_and_check`, `load_records` | `_describe`, `odds_row_key` |
| `_read_reports` | *(no docstring)* | `load_fit_and_check`, `load_records` | — |
| `_records` | *(no docstring)* | `load_fit_and_check`, `load_records` | — |
| `load_records` | The accuracy records of several reports, merged. | 1 test file | `_read_reports`, `_records`, `refuse_mixed_odds_rows` |
| `load_fit_and_check` | (the fit records, the check records). | `main`; 1 test file | `_read_reports`, `_records`, `refuse_mixed_odds_rows` |
| `by_market` | *(no docstring)* | `main` | — |
| `sim_probability` | The probability the layer is fitted on: the raw one where a map already applies (the moneyline), the recorded one everywhere else. | `fit_market` | — |
| `shown_probability` | The probability production shows today (`sim_prob`): on the moneyline the stale reliability curve's output, elsewhere the same as the raw one. | `fit_market` | — |
| `_logit` | *(no docstring)* | `apply_logistic`, `fit_logistic`; 1 test file | — |
| `_sigmoid` | *(no docstring)* | `apply_logistic`, `fit_logistic` | — |
| `_log_likelihood` | The Bernoulli log-likelihood of the coefficients, computed in a stable form. | `fit_logistic`; 1 test file | — |
| `fit_logistic` | Maximum-likelihood a, b for logit(p') = a + b * logit(p). | `fit_market`; 2 test files | `_log_likelihood`, `_logit`, `_sigmoid` |
| `apply_logistic` | *(no docstring)* | `fit_market`; 2 test files | `_logit`, `_sigmoid` |
| `fit_isotonic` | Pool-adjacent-violators: a non-decreasing step map from p to the outcome rate. | `fit_market`; 2 test files | — |
| `apply_isotonic` | *(no docstring)* | `fit_market`; 2 test files | — |
| `_brier` | *(no docstring)* | `fit_market` | — |
| `_reliability` | *(no docstring)* | `fit_market` | — |
| `_game_bootstrap_mean` | *(no docstring)* | `fit_market` | — |
| `fit_market` | Fit one market's map on the fit records and read it on the check records. | `main`; 2 test files | `_brier`, `_game_bootstrap_mean`, `_reliability`, `apply_isotonic`, `apply_logistic`, `fit_isotonic`, `fit_logistic`, `shown_probability`, +1 more |
| `_f` | *(no docstring)* | `print_report` | — |
| `print_report` | *(no docstring)* | `main` | `_f` |
| `main` | *(no docstring)* | `calibrate_markets` (module level); 1 test file | `by_market`, `fit_market`, `load_fit_and_check`, `print_report`, `docs_function_index.Resolver.method` |

## `validation/accuracy/confidence.py`

[Source](../../../validation/accuracy/confidence.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_json_safe` | A flat dict with every non-finite float (`nan`, `inf`, `-inf`) replaced by `None` (JSON `null`). | `hypothetical_return.ReturnComparisonRow.to_jsonable`, `hypothetical_return.ReturnRecord.to_jsonable`, `report.AccuracyComparisonRow.to_jsonable`; 1 test file | — |
| `_bonferroni_alpha` | The Bonferroni-corrected two-sided significance level. | `hypothetical_return.aggregate_hypothetical_return`, `report.aggregate_accuracy_comparison`; 1 test file | — |
| `_z_two_sided` | The two-sided critical z-value of significance level `alpha`. | `_minimum_paired_observations`; 1 test file | — |
| `_minimum_paired_observations` | The fewest paired observations that detect a mean difference of at least `floor` at two-sided level `alpha`, given the sample's own standard deviation `sd`. | `_minimum_observations_clustered`; 1 test file | `_z_two_sided` |
| `_clustered_se` | The cluster-robust (by game) standard error of the mean of per-observation values, such as Brier or log-loss differences. | `_minimum_observations_clustered`, `pair_accuracy.summarize`; 1 test file | — |
| `_minimum_observations_clustered` | The fewest total observations that trust a mean differing from its reference by `floor` at level `alpha`, given the market's own clustering by game. | `hypothetical_return._return_row_for`, `pair_accuracy.summarize`, `report._accuracy_row_for`; 1 test file | `_clustered_se`, `_minimum_paired_observations` |
| `_bootstrap_paired_diff_ci` | The 95% percentile cluster-bootstrap interval of the mean of `diffs`. | `hypothetical_return._bootstrap_mean_ci`, `pair_accuracy.summarize`, `report._accuracy_row_for`; 2 test files | — |

## `validation/accuracy/grading.py`

[Source](../../../validation/accuracy/grading.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_fetch_final_score` | The real final score of one game, or None when it is missing. | `replay._score_one_game` | — |
| `_fetch_official_grid` | The official per-inning run grid of one game (`raw.games.inning_scores` = `{"home": [...], "away": [...]}`), or `None` when the game has none. | `replay._score_one_game` | — |
| `_fetch_prop_ground_truth` | One game's real per-player prop totals, from the best source the database holds. | `replay._score_one_game`; 1 test file | `records.PropGroundTruth`, `ground_truth.fetch_official_boxscore`, `ground_truth.fetch_pa_events`, `prop_validation.real_props_from_boxscore_rows`, `prop_validation.real_props_from_pa_events` |
| `score_run_line_market` | The accuracy records of one run-line market, by the shape of its closing row. | `score_game_accuracy`, `score_segment_market_accuracy`; 1 test file | `pricing.devig`, `pricing.devig_one_sided`, `pricing.prob_to_american`, `pricing.run_line_is_pair`, `box_score.BoxScore.line`, `pricing.ClosingPrices`, `pricing.reference_margin`, `records.AccuracyRecord`, +1 more |
| `one_sided_line_check` | Whether a one-sided bet's closing line matches its own outcome rate (pure). | `market_shape_tally` | `records.AccuracyRecord` |
| `market_shape_tally` | The shape of every run-line market and the mean margin of every priced pair, from the records alone (pure). | `accuracy_comparison.run`; 1 test file | `one_sided_line_check`, `pricing._implied`, `records.AccuracyRecord`, `records.run_line_market_key` |
| `warn_market_shapes` | Name three things at load time, not at read time: a run-line market the book lists as two separate bets, a one-sided line far from its own outcome rate, and a market whose paired prices do not add up to a two-way margin. | `accuracy_comparison.run`; 2 test files | — |
| `score_game_accuracy` | Score the three full-game markets on a FIXED reference side against the CLOSING line and the real final score. | `replay._score_one_game`; 1 test file | `score_run_line_market`, `pricing.MarketSide`, `pricing.OddsQuote`, `pricing.moneyline_edge_report`, `pricing.run_line_bet_cover_prob`, `pricing.samples_over_under_edge_report`, `box_score.BoxScore.line`, `pricing._closing_prices`, +1 more |
| `score_segment_market_accuracy` | Score the twelve segment and team markets (owner ruling 2026-09-12) on a FIXED reference side against the CLOSING line and the official per-inning grid. | `replay._score_one_game`; 2 test files | `score_run_line_market`, `pricing.devig`, `box_score.BoxScore.line`, `game_market_prices.SegmentRuns`, `game_market_prices.SegmentRuns.from_official_grid`, `game_market_prices.market_outcome`, `game_market_prices.market_probability`, `pricing._closing_prices`, +1 more |
| `score_prop_accuracy` | Score the player props on the OVER side against the CLOSING line and the real per-player total. | `replay._score_one_game`; 2 test files | `pricing.MarketSide`, `pricing.OddsQuote`, `pricing.prop_edge_report`, `records.AccuracyRecord` |

## `validation/accuracy/hypothetical_return.py`

[Source](../../../validation/accuracy/hypothetical_return.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ReturnRecord` (class) | One hypothetical 1-unit bet, priced and graded. | `_return_row_for`, `aggregate_hypothetical_return`, `score_hypothetical_return`; 1 test file | — |
| `ReturnRecord.to_jsonable` | *(no docstring)* | by name: `aggregate_hypothetical_return`, `fatigue_probe.run`, `manager_probe.run`, `accuracy_comparison.run`, `replay._process_one_game`, `report.aggregate_accuracy_comparison` | `confidence._json_safe` |
| `_favored_side_prob_and_price` | The side the simulator favours, its probability, and its closing price (pure). | `score_hypothetical_return`; 1 test file | `records.AccuracyRecord` |
| `score_hypothetical_return` | The qualifying records as priced, graded bets (pure). | `aggregate_hypothetical_return`; 1 test file | `ReturnRecord`, `_favored_side_prob_and_price`, `pricing.american_to_decimal`, `pricing.expected_value`, `records.AccuracyRecord` |
| `_bootstrap_mean_ci` | The 95% cluster-bootstrap interval of the mean of `values` (a per-bet realized return). | `_return_row_for`; 1 test file | `confidence._bootstrap_paired_diff_ci` |
| `ReturnComparisonRow` (class) | The hypothetical return of one group of bets. | `_return_row_for` | — |
| `ReturnComparisonRow.to_jsonable` | *(no docstring)* | by name: `aggregate_hypothetical_return`, `fatigue_probe.run`, `manager_probe.run`, `accuracy_comparison.run`, `replay._process_one_game`, `report.aggregate_accuracy_comparison` | `confidence._json_safe` |
| `_return_row_for` | One bucket of bets rolled into one row (pure). | `aggregate_hypothetical_return`; 1 test file | `ReturnComparisonRow`, `ReturnRecord`, `_bootstrap_mean_ci`, `confidence._minimum_observations_clustered` |
| `aggregate_hypothetical_return` | The return report of the accuracy records (pure). | `accuracy_comparison.run`; 1 test file | `ReturnRecord`, `_return_row_for`, `score_hypothetical_return`, `confidence._bonferroni_alpha`, `records.AccuracyRecord`, `records.trust_label` |
| `format_hypothetical_return` | The hypothetical-return report as a text table. | `accuracy_comparison.run`; 1 test file | `report._fmt_min_n` |

## `validation/accuracy/market_skill.py`

[Source](../../../validation/accuracy/market_skill.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `odds_row_key` | SIM-555: the odds-row stamps of one report's `params`. | `_provenance_key` | — |
| `odds_row_mismatches` | SIM-555: the odds-row stamps on which two provenance keys (from :func:`load_reports`) differ; [] when the two reads may be paired. | `main`; 1 test file | — |
| `_provenance_key` | *(no docstring)* | `load_reports`; 1 test file | `odds_row_key` |
| `load_reports` | Merge the accuracy records of several reports of ONE configuration. | `main`, `designed_experiment.analyze`; 2 test files | `_provenance_key` |
| `auc` | *(no docstring)* | `market_rows`; 1 test file | — |
| `game_bootstrap` | Bootstrap a ratio-of-sums statistic (a mean over records) by resampling GAMES with replacement — records of one game are not independent. | `market_rows` | — |
| `per_game_sums` | *(no docstring)* | `market_rows` | — |
| `_implied` | *(no docstring)* | `_mean_overround` | `pricing.implied_prob_from_american` |
| `_mean_overround` | The mean of the two prices' implied probabilities added up, over the records that carry both prices. | `market_rows` | `_implied` |
| `_one_sided_line` | SIM-549: the line's calibration over a market's one-sided run-line records (no fade price). | `market_rows` | — |
| `market_rows` | *(no docstring)* | `main`; 1 test file | `_mean_overround`, `_one_sided_line`, `auc`, `game_bootstrap`, `per_game_sums` |
| `_order` | *(no docstring)* | `main`; 1 test file | — |
| `composite` | *(no docstring)* | `main`; 2 test files | — |
| `_f` | *(no docstring)* | `print_table` | — |
| `print_table` | *(no docstring)* | `main`; 1 test file | `_f` |
| `print_composite` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `market_skill` (module level); 1 test file | `_order`, `composite`, `load_reports`, `market_rows`, `odds_row_mismatches`, `print_composite`, `print_table` |

## `validation/accuracy/pair_accuracy.py`

[Source](../../../validation/accuracy/pair_accuracy.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `provenance_mismatches` | Every reason the two reports must not be paired; [] when they may. | `main`; 3 test files | — |
| `_brier` | *(no docstring)* | `pair_records` | — |
| `_log_loss` | *(no docstring)* | `pair_records` | — |
| `_key` | *(no docstring)* | `pair_records` | — |
| `pair_records` | One row per record present in BOTH reports, with each arm's Brier and log loss, the market's, and the paired differences (B minus A). | `main`; 2 test files | `_brier`, `_key`, `_log_loss` |
| `summarize` | The paired read for one bucket of rows. | `main`; 1 test file | `confidence._bootstrap_paired_diff_ci`, `confidence._clustered_se`, `confidence._minimum_observations_clustered` |
| `_fetch_depth` | *(no docstring)* | `main` | — |
| `_fmt_row` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `pair_accuracy` (module level); 1 test file | `_fetch_depth`, `_fmt_row`, `pair_records`, `provenance_mismatches`, `summarize` |

## `validation/accuracy/pricing.py`

[Source](../../../validation/accuracy/pricing.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `graded_book_filter_sql` | The WHERE tail that keeps the rows a reader may grade against. | `pricing` (module level), `graded_game_odds_sql`, `graded_prop_odds_sql` | — |
| `graded_query_args` | The parameters after the game (`$2` on) of a graded-row query. | `fetch_graded_game_odds`, `fetch_graded_prop_odds` | — |
| `_graded_order_sql` | The ORDER BY tail after the keys: the graded book first, then the newest fetch. | `graded_game_odds_sql`, `graded_prop_odds_sql` | `markets.graded_row_order_sql` |
| `graded_game_odds_sql` | The graded row per (market type, line type) of one game (`$1`). | `fetch_graded_game_odds`; 1 test file | `_graded_order_sql`, `graded_book_filter_sql` |
| `graded_prop_odds_sql` | The graded row per (player, prop market, line type) of one game (`$1`). | `fetch_graded_prop_odds`; 1 test file | `_graded_order_sql`, `graded_book_filter_sql` |
| `odds_row_provenance` | The report's stamp of the odds rows a run graded against. | `accuracy_comparison.run`; 1 test file | — |
| `resolve_benchmark_book` | `--benchmark-book`: the book the name stands for. | `accuracy_comparison.parse_args` | `markets.resolve_book` |
| `fetch_graded_game_odds` | `{market_type: {line_type: row}}`, the graded row of each game market of one game. | `_fetch_game_odds`; 1 test file | `graded_game_odds_sql`, `graded_query_args` |
| `fetch_graded_prop_odds` | `{(player_id, prop_stat): {line_type: row}}`, the graded row of each player prop of one game. | `_fetch_prop_odds` | `graded_prop_odds_sql`, `graded_query_args` |
| `fetch_bettable_game_closes` | `{market_type: [row, ...]}`, every sportsbook's latest closing row of each game market of one game. | `_fetch_game_odds`; 1 test file | — |
| `fetch_bettable_prop_closes` | `{(player_id, prop_stat): [row, ...]}`, every sportsbook's latest closing row of each player prop of one game. | `_fetch_prop_odds` | — |
| `_fetch_game_odds` | `{market_type: {line_type: row_dict}}` for one game's game odds. | `replay._score_one_game`; 1 test file | `fetch_bettable_game_closes`, `fetch_graded_game_odds` |
| `_fetch_prop_odds` | `{(player_id, prop_stat): {line_type: row_dict}}` for one game. | `replay._score_one_game`; 1 test file | `fetch_bettable_prop_closes`, `fetch_graded_prop_odds` |
| `best_bettable_price` | The highest-payout sportsbook price for one side (pure). | `attach_best_prices`; 1 test file | `pricing.american_to_decimal` |
| `_best_price_side` | The record's reference side as `(price column, line column, required columns)`, or `None` for a market the comparison does not know. | `attach_best_prices` | `records.AccuracyRecord`, `records.run_line_market_key` |
| `attach_best_prices` | Each record with its best bettable closing price (pure). | `replay._score_one_game`; 1 test file | `_best_price_side`, `best_bettable_price`, `records.AccuracyRecord` |
| `ClosingPrices` (class) | The closing two-way price of one market, with the closing row's own line. | `_closing_prices`, `grading.score_run_line_market`; 1 test file | — |
| `_closing_prices` | The :class:`ClosingPrices` of a game market, from its closing row alone. | `reference_margin`, `grading.score_game_accuracy`, `grading.score_segment_market_accuracy`; 2 test files | `ClosingPrices` |
| `_implied` | The raw (vig-included) implied probability of one American price. | `grading.market_shape_tally` | `pricing.implied_prob_from_american` |
| `_own_book_closing_row` | `book`'s own closing row of one market, or `None`. | `reference_margin` | — |
| `reference_margin` | The book's margin on the same game's two-way markets: `(margin, source)`. | `grading.score_run_line_market`; 2 test files | `_closing_prices`, `_own_book_closing_row`, `pricing.reference_margin_from_prices` |

## `validation/accuracy/records.py`

[Source](../../../validation/accuracy/records.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `trust_label` | The trust tier of a market key (a game market type or a model prop stat). | `hypothetical_return.aggregate_hypothetical_return`, `report.aggregate_accuracy_comparison`; 3 test files | — |
| `PropGroundTruth` (class) | One game's real per-player prop totals, the source that gave them, and the props that source can grade. | `grading._fetch_prop_ground_truth`; 1 test file | — |
| `run_line_market_key` | The record key of one run-line bet: the market type for the home bet, `<market_type>_away` for the away bet (the owner's decision 2 in the run-line plan, SIM-549). | `grading.market_shape_tally`, `grading.score_run_line_market`, `pricing._best_price_side`; 1 test file | — |
| `AccuracyRecord` (class) | One paired observation of one market of one game: the simulator's probability, the closing line's probability and the real outcome. | `AccuracyRecord.from_jsonable`, `grading.market_shape_tally`, `grading.one_sided_line_check`, `grading.score_game_accuracy`, `grading.score_prop_accuracy`, `grading.score_run_line_market`, `grading.score_segment_market_accuracy`, `hypothetical_return._favored_side_prob_and_price`, +8 more; 5 test files | — |
| `AccuracyRecord.to_jsonable` | *(no docstring)* | by name: `fatigue_probe.run`, `manager_probe.run`, `accuracy_comparison.run`, `hypothetical_return.aggregate_hypothetical_return`, `replay._process_one_game`, `report.aggregate_accuracy_comparison` | — |
| `AccuracyRecord.from_jsonable` | The record a parallel worker returned as a dict, rebuilt. | `replay._run_parallel`; 2 test files | `AccuracyRecord` |

## `validation/accuracy/replay.py`

[Source](../../../validation/accuracy/replay.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_pool_mp_context` | The multiprocessing context of the across-games pool. | `_run_parallel` | — |
| `_replay_game` | Replay one resolved game `n_iter` times. | `_score_one_game` | `linescore.Linescore.away_by_inning`, `linescore.Linescore.home_by_inning`, `linescore.linescore_from_plays`, `record_plays.record_game_plays`, `run_batch.derive_seed`, `build_game_inputs.sim_kwargs_from_state` |
| `_score_one_game` | Resolve, replay and score ONE game; return `(accuracy_records, status, park_factor, ground_truth_source)`. | `_process_one_game`, `_run_serial`; 3 test files | `_is_process_broken`, `_replay_game`, `game._resolve_state_or_error`, `game_market_prices.SegmentRuns.from_inning_grids`, `prop_distributions.PropDistributionSet.from_results`, `summarize_runs.GameSimSummary.from_results`, `win_probability.win_probability`, `build_game_inputs.resolve_asof_ymd`, +12 more |
| `WorkerInitError` (class) | A worker process could not build the resources every game needs. | `_is_process_broken`, `_worker_lazy_init`, `accuracy_comparison.run` | — |
| `_is_process_broken` | Whether `exc` means "this PROCESS is broken", not "this game is bad". | `_process_one_game`, `_run_parallel`, `_score_one_game` | `WorkerInitError` |
| `_close_worker_resources` | Release whatever a failed setup built. | `_worker_lazy_init`, `_worker_shutdown` | — |
| `_worker_lazy_init` | The one-time setup of a worker (on its first call; a no-op after). | `_process_one_game` | `WorkerInitError`, `_close_worker_resources`, `_worker_shutdown`, `state.load_calibration_report`, `make_workers.warm_worker_cache`, `win_probability.CalibrationMap.from_report`, `build_game_inputs.open_sim_duckdb` |
| `_worker_shutdown` | Release the worker's loop, pool and DuckDB at process exit. | `_worker_lazy_init` | `_close_worker_resources` |
| `_process_one_game` | The picklable across-games worker: score ONE game end to end. | `_run_parallel`; 3 test files | `_is_process_broken`, `_score_one_game`, `_worker_lazy_init`, `build_game_inputs.UnresolvedParkFactorError` |
| `_Counters` (class) | The running tallies of the run summary. | `_run_parallel`, `_run_serial`, `_tally`; 1 test file | `records.AccuracyRecord` |
| `_tally` | Fold one game's status into the run counters (both paths). | `_run_parallel`, `_run_serial`; 1 test file | `_Counters` |
| `_run_serial` | The serial in-process path (`--workers 1`). | `accuracy_comparison.run` | `_Counters`, `_score_one_game`, `_tally` |
| `_run_parallel` | The across-games parallel path (`--workers > 1`). | `accuracy_comparison.run` | `_Counters`, `_is_process_broken`, `_pool_mp_context`, `_process_one_game`, `_tally`, `build_game_inputs.UnresolvedParkFactorError`, `records.AccuracyRecord.from_jsonable` |

## `validation/accuracy/report.py`

[Source](../../../validation/accuracy/report.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `AccuracyComparisonRow` (class) | The paired accuracy comparison of one group of records. | `_accuracy_row_for` | — |
| `AccuracyComparisonRow.to_jsonable` | The row as a JSON-safe dict: several fields are `nan` at n = 0 or `inf` when underpowered, and neither is legal JSON (:func:`_json_safe`). | by name: `aggregate_accuracy_comparison`, `fatigue_probe.run`, `manager_probe.run`, `accuracy_comparison.run`, `hypothetical_return.aggregate_hypothetical_return`, `replay._process_one_game` | `confidence._json_safe` |
| `_accuracy_row_for` | One bucket of accuracy records rolled into one row (pure). | `aggregate_accuracy_comparison`; 2 test files | `AccuracyComparisonRow`, `confidence._bootstrap_paired_diff_ci`, `confidence._minimum_observations_clustered`, `records.AccuracyRecord`, `prop_validation.binary_brier`, `prop_validation.binary_log_loss` |
| `aggregate_accuracy_comparison` | The accuracy report of a list of accuracy records (pure). | `accuracy_comparison.run`; 4 test files | `_accuracy_row_for`, `confidence._bonferroni_alpha`, `records.AccuracyRecord`, `records.trust_label` |
| `_fmt_min_n` | A minimum sample size for a text table. | `format_accuracy_comparison`, `hypothetical_return.format_hypothetical_return` | — |
| `_fmt_or_na` | A float that may be `None`, for a text table. | `format_accuracy_comparison` | — |
| `_graded_book_line` | The header line that names the graded book (one graded book per market, SIM-555). | `format_accuracy_comparison` | `markets.book_display_name` |
| `format_accuracy_comparison` | The accuracy comparison as a text table, grouped by trust tier. | `accuracy_comparison.run`; 4 test files | `_fmt_min_n`, `_fmt_or_na`, `_graded_book_line` |

## `validation/accuracy/selection.py`

[Source](../../../validation/accuracy/selection.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_read_game_pks_file` | The game_pks in `path`: a JSON list, or one integer per line (blank lines and `#` comments ignored). | `accuracy_comparison.run` | — |
| `_flag_as_set` | The `SIM_*` flag `name` as the environment sets it, or `None` when unset. | `bundle_provenance` | `flags.is_registered` |
| `bundle_provenance` | What the run's probabilities were built from: the bundle manifests' timestamps, the calibration file's hash and the flags that pick each arm. | `accuracy_comparison.run`; 1 test file | `_flag_as_set`, `find_version.bundle_link`, `make_workers.apply_running_game_env` |
| `_fetch_final_games` | The game_pks of the Final games of `seasons`, in game_pk order, at most `max_games`. | `accuracy_comparison.run` | — |

## `validation/weight_fit/designed_experiment.py`

[Source](../../../validation/weight_fit/designed_experiment.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fractional_factorial` | Rows of ±1 for k factors. | `build_arms`; 2 test files | — |
| `arm_kind` | The arm's kind: `factorial`, `baseline` or `centre`. | `analyze`; 1 test file | — |
| `build_arms` | The arms of the design: the factorial runs, then the baseline repeats, then the centre arms. | `main`; 2 test files | `fractional_factorial` |
| `run_arm` | *(no docstring)* | `main` | — |
| `_per_game_market_brier` | market -&gt; game -&gt; (sum of Brier, n records). | `analyze` | — |
| `alias_groups` | Group the two-way product columns of the design `X` into alias groups. | `analyze`; 1 test file | — |
| `analyze` | *(no docstring)* | `main`; 2 test files | `_per_game_market_brier`, `alias_groups`, `arm_kind`, `market_skill.load_reports` |
| `print_analysis` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `designed_experiment` (module level) | `analyze`, `build_arms`, `print_analysis`, `run_arm` |

## `validation/weight_fit/offline_draw_fit.py`

[Source](../../../validation/weight_fit/offline_draw_fit.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_prev_day` | *(no docstring)* | `Pass.run` | — |
| `_row` | *(no docstring)* | `sample_starts` | — |
| `TestSet` (class) | Whole starts of one season: every pitch, its plate appearance, its start. | `Pass.__init__`, `_ckpt_meta`, `discrimination`, `pa_level`, `print_report`, `sample_starts`, `season_shares`, `start_level`, +1 more | — |
| `TestSet.__init__` | *(no docstring)* | Python calls it | — |
| `TestSet.fingerprint` | *(no docstring)* | `_ckpt_meta`, `steal_weight_volume_probe.run` | — |
| `sample_starts` | `n_starts` random (pitcher, game day) pairs of `season` with at least `min_pitches` pitches across both hand pools, every pitch of each. | `main` | `TestSet`, `_row` |
| `season_shares` | Each test pitcher's real whiff-plus-called share over his rows of the season OUTSIDE the test set (the discrimination read's yardstick). | `main` | `TestSet` |
| `pa_end_probabilities` | Run the twelve count buckets' outcome shares as an absorbing chain from the count `first` to the four ends (K, BB, in play, HBP). | `Pass.run` | — |
| `Pass` (class) | One evaluation of one weight setting over the test set. | `main`, `run_settings` | — |
| `Pass.__init__` | *(no docstring)* | Python calls it | `TestSet` |
| `Pass._oc` | *(no docstring)* | `Pass._fallback_shares`, `Pass.run` | `sampler.FullPoolSampler._pool_meta` |
| `Pass._fallback_shares` | The hand's whole-pool outcome shares per count bucket (the fallback for an empty bucket). | `Pass.run` | `Pass._oc`, `sampler.FullPoolSampler._pool_meta` |
| `Pass._shares` | *(no docstring)* | `Pass._result_shares`, `Pass.run` | — |
| `Pass._brier` | *(no docstring)* | `Pass.run` | — |
| `Pass._ess` | (the effective rows, the admissible rows, the effective share of the admissible rows) — rows the cutoff zeroed do not count. | `Pass.run` | — |
| `Pass._result_shares` | *(no docstring)* | `Pass._chain_shares`, `Pass.run` | `Pass._shares`, `sampler.FullPoolSampler.result_weights` |
| `Pass._chain_shares` | The split through the pitch draw's own mixture: `k` anchors drawn from the pitch draw's weights (unbiased at every power), each anchoring the result draw; the average of their result shares. | `Pass.run` | `Pass._result_shares` |
| `Pass.run` | *(no docstring)* | by name: `run_settings`, `simulate_matchup.run_matchup` | `Pass._brier`, `Pass._chain_shares`, `Pass._ess`, `Pass._fallback_shares`, `Pass._oc`, `Pass._result_shares`, `Pass._shares`, `_nanmean`, +8 more |
| `_nanmean` | *(no docstring)* | `Pass.run` | — |
| `_nanpct` | *(no docstring)* | `Pass.run` | — |
| `pa_level` | The four-way Brier per plate appearance, and the strikeout share predicted against real. | `summarize` | `TestSet` |
| `start_level` | Per start: the sum of P(strikeout) over its plate appearances against the real strikeouts — the correlation, the slope of real on predicted, the bias, and the spread ratio. | `summarize` | `TestSet` |
| `discrimination` | Per pitcher: the mean PREDICTED whiff-plus-called share on the test pitches against his season share from rows outside the test set. | `summarize` | `TestSet` |
| `_cluster_delta` | mean(a − b) with a pitcher-clustered bootstrap range (NaNs dropped pairwise). | `summarize` | — |
| `summarize` | *(no docstring)* | `main` | `TestSet`, `_cluster_delta`, `discrimination`, `pa_level`, `start_level` |
| `_g` | *(no docstring)* | `print_report`, `run_settings` | — |
| `print_report` | *(no docstring)* | `main` | `TestSet`, `_g` |
| `interaction_read` | For each pair (A, B): the best value of A at each value of B under `score` (a function of a row; lower is better). | `main` | — |
| `build_design` | *(no docstring)* | `main` | — |
| `_ckpt_path` | *(no docstring)* | `main` | — |
| `_ckpt_meta` | *(no docstring)* | `main` | `TestSet`, `TestSet.fingerprint` |
| `run_settings` | *(no docstring)* | `main` | `Pass`, `_g` |
| `main` | *(no docstring)* | `offline_draw_fit` (module level) | `Pass`, `_ckpt_meta`, `_ckpt_path`, `build_design`, `interaction_read`, `print_report`, `run_settings`, `sample_starts`, +8 more |

## `validation/fence_check.py`

[Source](../../../validation/fence_check.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `Thresholds` (class) | The plan's §7 pass lines. | `fence_check` (module level), `_a7_verdict`, `park_table`, `verdicts` | — |
| `Grid` (class) | The sector grid a document describes. | `fence_check` (module level), `_whole_window_lines`, `document_grid`, `rebuild_lines` | — |
| `Grid.lo` | *(no docstring)* | `decision_check`, `moved_walls` | — |
| `Grid.hi` | *(no docstring)* | `decision_check`, `moved_walls` | — |
| `document_grid` | *(no docstring)* | `decide`, `decision_check`, `held_out`, `main`; 1 test file | `Grid` |
| `_name` | *(no docstring)* | `decision_check`, `moved_walls`, `park_table`, `thin_parks`, `transfer_check`, `verdicts` | — |
| `_share` | *(no docstring)* | `_rates`, `counters_read`, `decision_check`, `transfer_check` | — |
| `_venue_entry` | One venue's per-sector list from a document block (`venues`, `source`, `support_hr`): the season's group on a version-2 document, the plain list on an old one, `None` when the venue is absent. | `line_for`, `thin_parks` | `read_documents.group_for_season` |
| `line_for` | The venue's fence lines for the season (its group), or `None`. | `decide`, `thin_parks`; 1 test file | `_venue_entry` |
| `subset` | *(no docstring)* | `_whole_window_lines`, `held_out`, `moved_walls`, `transfer_check`, `with_carry` | — |
| `Decision` (class) | The production rule on a set of balls: the clamped sector, the fence line per ball (NaN without one), and the over / short / decided masks. | `_rates`, `decide` | — |
| `decide` | The fence stage's decision on every ball under the document: the document's grid, the clamped sector, the group of the ball's season, the ball's own distance as the carry. | `decision_check`, `held_out`, `moved_walls`, `transfer_check`; 1 test file | `Decision`, `document_grid`, `line_for`, `read_documents.sector_of` |
| `_rates` | P(HR\|over), P(HR\|short), missed, over-but-kept and the counts on a mask. | `decision_check`, `held_out`, `moved_walls` | `Decision`, `_share` |
| `decision_check` | §2.2 on the document: the whole window (every decided ball under the clamp), then the breakdowns — the \|carry - fence\| bands, the home runs by margin, the sectors, the venues (200+ decided) — on the balls INSIDE the g... | `run_check`; 1 test file | `Grid.hi`, `Grid.lo`, `_name`, `_rates`, `_share`, `decide`, `document_grid` |
| `_whole_window_lines` | The line rule on a grid the builder does not carry (an old document): one line per venue and sector over all the balls, the league line the median over venues; a document `decide` reads (plain lists). | `rebuild_lines` | `Grid`, `subset`, `export_park_geometry.sector_line`, `read_documents.sector_of` |
| `rebuild_lines` | A geometry document from these balls alone: the builder's own `build_geometry_document` (no prior, no overrides) when the grid is the builder's; the same line rule on the grid otherwise. | `held_out`, `moved_walls`; 1 test file | `Grid`, `_whole_window_lines`, `export_park_geometry.build_geometry_document` |
| `with_carry` | The balls with their own distance (what a rebuild may use). | `held_out`, `moved_walls` | `subset` |
| `held_out` | §2.3: for each season, the lines rebuilt from the other seasons and the decision on the held-out season's balls inside the grid. | `run_check`; 1 test file | `_rates`, `decide`, `document_grid`, `rebuild_lines`, `subset`, `with_carry` |
| `moved_walls` | §2.4 defect 2: the change detector on every venue (the builder's grid); for every move, the checked document's read on the late seasons' balls at the moved sectors against a line built on the late seasons alone. | `run_check`; 1 test file | `Grid.hi`, `Grid.lo`, `_name`, `_rates`, `decide`, `rebuild_lines`, `subset`, `with_carry`, +2 more |
| `thin_parks` | §2.4 defect 3: the venues with balls in the window's last season whose group for that season has a league-line sector (the verdict) or a sector under `THIN_HR` home runs (informational), with the pool's game count. | `run_check`; 1 test file | `_name`, `_venue_entry`, `line_for` |
| `document_offsets` | The document's carry offsets (`carry_offset_ft`, feet per venue); a null value or an absent park reads as no offset. | `transfer_check`; 1 test file | — |
| `transfer_cells` | A7: one integer cell index per ball on the `TRANSFER_CELL` grid (exit velocity, launch angle, \|spray\|); balls in one cell share an index from 0 to the number of occupied cells minus one. | `transfer_check`; 1 test file | — |
| `transfer_check` | A7 (the plan's §11): every pool air ball "born" into each park. | `run_check`; 1 test file | `_name`, `_share`, `decide`, `document_offsets`, `subset`, `transfer_cells` |
| `expectation_se` | B2: the standard error of one game's `hr_bip` expectation (`balanced_game_set._game_expectation`) from the actors' own sample sizes. | `lane_expectations`; 1 test file | `balanced_game_set.PoolRates.actor_rates` |
| `park_table` | B2, the arithmetic: per venue the sim's HR per ball in play against the BIP-weighted mean of its games' expected `hr_bip`; the residual against the pool's park home-run factor. | `main`; 1 test file | `Thresholds`, `_name` |
| `counters_read` | The stage's own counters from a lane JSON (informational, the plan's D): [over, short, band, passed, no matching rows, not an air ball]; a ground ball counts in both [1] and [5]. | `main`; 1 test file | `_share` |
| `verdicts` | The §7 checks on a summary (`decision`, `held_out`, `moves`, `thin`, and `park` when a lane was read). | `main`; 1 test file | `Thresholds`, `_a7_verdict`, `_name` |
| `_a7_verdict` | A7's row: PASS when every park's (c) sits within `a7_gap` of its target; "not graded" (passed, so the run does not fail) when the document carries no offsets or no park qualifies. | `verdicts`; 1 test file | `Thresholds` |
| `load_check_balls` | Every fly ball and line drive of the window with a venue — the builder's `load_air_balls` columns WITHOUT its distance and spray filters, so the balls the stage passes are counted. | `main` | — |
| `load_games_by_venue` | *(no docstring)* | `main` | — |
| `load_park_hr_factor` | The pool's park home-run factor: the venue's home runs per ball in play over the window divided by the pool's overall (plain counts). | `main` | — |
| `lane_expectations` | Each lane game's actor-matched `hr_bip` expectation from the game-set builder (the pools' own rates over the pool window for the game's starters, the lineups from Postgres) and its standard error (`expectation_se`), a... | `main`; 1 test file | `expectation_se`, `choose_seasons.last_n_seasons`, `balanced_game_set.PoolRates`, `balanced_game_set._dsn`, `balanced_game_set._game_expectation`, `balanced_game_set._lineups` |
| `_fmt` | *(no docstring)* | `print_decision`, `print_held_out`, `print_moves`, `print_park` | — |
| `_pct` | *(no docstring)* | `print_counters`, `print_transfer` | — |
| `print_decision` | *(no docstring)* | `main` | `_fmt` |
| `print_held_out` | *(no docstring)* | `main` | `_fmt` |
| `print_moves` | *(no docstring)* | `main` | `_fmt` |
| `print_thin` | *(no docstring)* | `main` | — |
| `print_transfer` | *(no docstring)* | `main`; 1 test file | `_pct` |
| `print_park` | *(no docstring)* | `main` | `_fmt` |
| `print_counters` | *(no docstring)* | `main`; 1 test file | `_pct` |
| `run_check` | The offline checks A1-A7 on a document and the window's balls. | `main`; 1 test file | `decision_check`, `held_out`, `moved_walls`, `thin_parks`, `transfer_check` |
| `main` | *(no docstring)* | `fence_check` (module level); 1 test file | `_jsonable`, `_without_nan`, `counters_read`, `document_grid`, `lane_expectations`, `load_check_balls`, `load_games_by_venue`, `load_park_hr_factor`, +11 more |
| `_without_nan` | `x` with every non-finite float (a plain one or numpy's) as None, through dicts, lists and tuples. | `main` | — |
| `_jsonable` | *(no docstring)* | `main` | — |

## `validation/pool_window_census.py`

[Source](../../../validation/pool_window_census.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `pool_windows` | Each window's label and SQL predicate, by short name, read from the live pool. | `main`; 1 test file | `choose_seasons.last_n_seasons`, `sql.sql_seasons` |
| `_parse_args` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `pool_window_census` (module level); 1 test file | `_parse_args`, `pool_windows`, `dsn.attach_pg`, `check_pool_labels.format_gaps`, `check_pool_labels.format_label_check`, `check_pool_labels.format_pa_count`, `check_pool_labels.label_check`, `check_pool_labels.pool_count_matrix`, +3 more |

## `validation/props/validate_props.py`

[Source](../../../validation/props/validate_props.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_fetch_final_games` | Return completed-game rows `{game_pk, home_score, away_score}` for the requested seasons, ordered for reproducibility. | `run` | — |
| `_pair_game_props` | Pair one game's prop PMFs against the best ground truth the database holds; return `(pairs_added, source)`. | `run`; 2 test files | `prop_distributions.PropDistributionSet`, `ground_truth.fetch_official_boxscore`, `ground_truth.fetch_pa_events`, `prop_validation.pair_props_for_validation`, `prop_validation.real_props_from_boxscore_rows`, `prop_validation.real_props_from_pa_events` |
| `_collect_game_results` | Replay one already-resolved game N times; return the per-iteration results. | `run`; 1 test file | `record_plays.record_game_plays`, `run_batch.derive_seed`, `build_game_inputs.sim_kwargs_from_state` |
| `_close_quietly` | Close the sim-DuckDB connection; never let a close failure sink the run. | `run` | — |
| `run` | *(no docstring)* | `main` | `_close_quietly`, `_collect_game_results`, `_fetch_final_games`, `_pair_game_props`, `_summary_text`, `game._resolve_state_or_error`, `prop_distributions.PropDistributionSet.from_results`, `win_probability.win_probability`, +4 more |
| `_summary_text` | Render the report for the console. | `run`; 1 test file | `prop_validation.PropValidationReport` |
| `parse_args` | *(no docstring)* | `main`; 2 test files | — |
| `main` | *(no docstring)* | `validate_props` (module level) | `parse_args`, `run`, `dsn.require_dsn` |

## `validation/props/ground_truth.py`

[Source](../../../validation/props/ground_truth.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fetch_pa_events` | One `(batter, pitcher, events)` tuple per completed plate appearance. | `grading._fetch_prop_ground_truth`, `validate_props._pair_game_props`; 1 test file | — |
| `fetch_official_boxscore` | Every `raw.game_player_stats` row of one game, as plain dicts. | `grading._fetch_prop_ground_truth`, `validate_props._pair_game_props`; 2 test files | — |

## `validation/props/prop_validation.py`

[Source](../../../validation/props/prop_validation.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_as_prob_outcome` | Validate + coerce a (predicted positive-class prob, 0/1 outcome) pair. | `binary_brier`, `binary_ece`, `binary_log_loss`, `binary_reliability_curve`, `fit_reliability_curve` | — |
| `_bin_edges` | *(no docstring)* | `binary_reliability_curve` | — |
| `binary_reliability_curve` | Binary reliability-diagram points: predicted prob vs observed positive rate. | `binary_ece`, `fit_reliability_curve`, `validate_prop_over_under`; 1 test file | `_as_prob_outcome`, `_bin_edges` |
| `binary_ece` | Binary Expected Calibration Error — population-weighted mean bin gap. | `build_validation_report`, `validate_prop_over_under`; 1 test file | `_as_prob_outcome`, `binary_reliability_curve` |
| `binary_brier` | Binary Brier score — mean squared error of the forecast vs the 0/1 outcome. | `build_validation_report`, `validate_prop_over_under`, `report._accuracy_row_for`; 1 test file | `_as_prob_outcome` |
| `binary_log_loss` | Binary cross-entropy with eps clipping (a confident-wrong forecast yields a large-but-finite penalty, never `inf`). | `build_validation_report`, `validate_prop_over_under`, `report._accuracy_row_for`; 1 test file | `_as_prob_outcome` |
| `fit_reliability_curve` | Fit the `[[predicted_p, observed_p], ...]` reliability curve that `CalibrationReport.reliability_curve` consumes (and `CalibrationMap.from_report` turns into a monotone p→p win-prob map). | `build_validation_report`; 1 test file | `_as_prob_outcome`, `binary_reliability_curve` |
| `PropCalibration` (class) | Calibration metrics for ONE prop's over/under forecast vs real outcomes. | `validate_prop_over_under` | — |
| `validate_prop_over_under` | Score a prop's PMF over/under forecast against the realized values. | `build_validation_report`; 1 test file | `PropCalibration`, `binary_brier`, `binary_ece`, `binary_log_loss`, `binary_reliability_curve`, `prop_distributions.PropDistribution`, `prop_distributions.PropDistribution.p_over` |
| `pit_values` | Deterministic mid-P Probability Integral Transform of discrete PMFs. | `pmf_coverage`; 1 test file | `prop_distributions.PropDistribution`, `prop_distributions.PropDistribution.p_less`, `prop_distributions.PropDistribution.prob` |
| `pmf_coverage` | Empirical coverage of the PMF's central interval at a nominal level. | `build_validation_report`; 1 test file | `pit_values`, `prop_distributions.PropDistribution` |
| `real_props_from_pa_events` | Aggregate per-PA `events` rows into real per-player prop totals. | `grading._fetch_prop_ground_truth`, `validate_props._pair_game_props`; 2 test files | — |
| `_row_int` | Read an integer column from a box-score row (a mapping or an asyncpg Record). | `real_props_from_boxscore_rows` | — |
| `real_props_from_boxscore_rows` | Turn official box-score rows into real per-player prop totals. | `grading._fetch_prop_ground_truth`, `boxscore_audit.official_totals`, `validate_props._pair_game_props`; 2 test files | `_row_int` |
| `pair_props_for_validation` | Pair this game's sim prop PMFs with the realized per-player prop totals. | `validate_props._pair_game_props`; 2 test files | — |
| `PropValidationReport` (class) | The aggregated validation output: win-prob calibration + the fitted reliability curve + per-prop over/under calibration + PMF coverage. | `PropValidationReport.from_dict`, `PropValidationReport.from_json`, `build_validation_report`, `reliability_curve_for_calibration_report`, `write_reliability_curve_to_calibration_report`, `validate_props._summary_text`; 2 test files | — |
| `PropValidationReport.to_dict` | *(no docstring)* | by name: `PropValidationReport.to_json`, `compute_workload._load_workload_records`, `write_report.CalibrationReport.to_json` | — |
| `PropValidationReport.to_json` | *(no docstring)* | by name: `write_reliability_curve_to_calibration_report`, `sim_jobs.SimJobRegistry._play`, `run_fit.main`, `cache_codec.encode`, `validate_props.run` | — |
| `PropValidationReport.from_dict` | *(no docstring)* | registered by `@classmethod`; 1 test file | `PropValidationReport` |
| `PropValidationReport.from_json` | *(no docstring)* | registered by `@classmethod`; 1 test file | `PropValidationReport` |
| `reliability_curve_for_calibration_report` | The win-prob reliability curve in the exact shape `CalibrationReport.reliability_curve` expects (a list of `[pred, obs]`). | `write_reliability_curve_to_calibration_report`; 1 test file | `PropValidationReport` |
| `build_validation_report` | Assemble a :class:`PropValidationReport` from collected predictions + actuals. | `validate_props.run`; 1 test file | `PropValidationReport`, `binary_brier`, `binary_ece`, `binary_log_loss`, `fit_reliability_curve`, `pmf_coverage`, `validate_prop_over_under`, `prop_distributions.PropDistribution` |
| `write_reliability_curve_to_calibration_report` | Write the fitted win-prob reliability curve INTO an existing `CalibrationReport` JSON file. | `validate_props.run`; 1 test file | `PropValidationReport`, `reliability_curve_for_calibration_report`, `write_report.CalibrationReport.from_json` |

## `validation/backtesting/backtester.py`

[Source](../../../validation/backtesting/backtester.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `probs_from_dicts` | Stack a sequence of outcome-probability dicts into an `(n, c)` matrix. | 1 test file | `normalize_probs` |
| `normalize_probs` | Scale each row of an `(n, c)` matrix into a valid probability vector. | `probs_from_dicts`, `walk_forward_ablation`; 1 test file | — |
| `_validate` | Check the shapes and the label range for the metric functions. | `brier_score`, `evaluate_distributions`, `expected_calibration_error`, `log_loss`, `reliability_curve` | — |
| `_confidence_and_correct` | Per row: the confidence (the largest probability) and the hit (1 or 0). | `evaluate_distributions`, `reliability_curve` | — |
| `_bin_edges` | *(no docstring)* | `reliability_curve` | — |
| `reliability_curve` | The points of a reliability diagram: the mean confidence against the hit rate. | `evaluate_distributions`, `expected_calibration_error`; 1 test file | `_bin_edges`, `_confidence_and_correct`, `_validate` |
| `expected_calibration_error` | The expected calibration error (ECE), binned on the confidence. | `evaluate_distributions`; 1 test file | `_validate`, `reliability_curve` |
| `brier_score` | The multi-class Brier score: the mean squared error of the probability vector. | `evaluate_distributions`; 1 test file | `_validate` |
| `log_loss` | The multi-class cross-entropy (log-loss), clipped at `eps`. | `evaluate_distributions`; 1 test file | `_validate` |
| `evaluate_distributions` | Every metric of predicted distributions against the actual labels, at once. | `walk_forward_ablation`; 1 test file | `_confidence_and_correct`, `_validate`, `brier_score`, `expected_calibration_error`, `log_loss`, `reliability_curve` |
| `league_average_distribution` | The league-average predictor: the outcome frequencies of the training rows. | `walk_forward_ablation`; 1 test file | — |
| `_column` | A column of `df` as a list (`df` is a DataFrame or a mapping). | `walk_forward_ablation` | — |
| `_subset_indices` | The row indices whose season is in `wanted`. | `walk_forward_ablation` | — |
| `walk_forward_ablation` | A walk-forward backtest of predicted distributions, with a league-average ablation. | 1 test file | `_column`, `_subset_indices`, `evaluate_distributions`, `league_average_distribution`, `normalize_probs`, `recency_walk_forward.walk_forward_folds` |

## `validation/backtesting/recency_walk_forward.py`

[Source](../../../validation/backtesting/recency_walk_forward.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `walk_forward_folds` | The expanding-window walk-forward folds over the distinct `seasons`. | `walk_forward_recency_eval`, `backtester.walk_forward_ablation`; 1 test file | — |
| `_stack_features` | The feature column of a frame or a mapping as an `(n, d)` float array. | `recency_weighted_prediction`, `walk_forward_recency_eval` | — |
| `recency_weighted_prediction` | Predict the outcome of `query` by a weighted k-NN average. | `walk_forward_recency_eval`; 1 test file | `_stack_features` |
| `_mae` | *(no docstring)* | `recency_walk_forward` (module level) | — |
| `_rmse` | *(no docstring)* | `recency_walk_forward` (module level) | — |
| `walk_forward_recency_eval` | Run the expanding-window folds and compare the weighted with the unweighted error. | 1 test file | `_stack_features`, `_subset`, `recency_weighted_prediction`, `walk_forward_folds` |
| `_subset` | The rows of `df` where `mask` is true, as a dict of column lists. | `walk_forward_recency_eval` | — |

## `validation/boxscore_audit.py`

[Source](../../../validation/boxscore_audit.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `pitch_rows_sql` | The per-pitch SELECT the derivation reads. | `run`; 1 test file | `statcast_codes.sql_outs_recorded`, `statcast_codes.sql_steal_success` |
| `play_events_sql` | The non-pitch plays the derivation adds: pickoff outs + intentional walks. | `run`; 1 test file | — |
| `boxscore_rows_sql` | The official rows for the same games (`raw.game_player_stats`). | `run`; 1 test file | — |
| `games_sql` | Final games with box-score rows for `seasons`, ordered by game_pk. | `_fetch_game_pks`; 1 test file | — |
| `_blank` | *(no docstring)* | `derive_totals` | — |
| `derive_totals` | Per-player game totals from pitch rows the way the platform derives them. | `run`; 1 test file | `_blank` |
| `official_totals` | The official totals keyed like :func:`derive_totals`, via the shared reader. | `run`; 1 test file | `prop_validation.real_props_from_boxscore_rows` |
| `WorstRow` (class) | One of the largest disagreements for a stat. | `StatComparison`, `compare_totals` | — |
| `StatComparison` (class) | Derived-vs-official agreement for ONE stat over every official player-game. | `compare_totals`, `format_report` | `WorstRow` |
| `StatComparison.exact_rate` | *(no docstring)* | `format_report` | — |
| `StatComparison.mean_abs_diff` | *(no docstring)* | `format_report` | — |
| `StatComparison.mean_signed_diff` | *(no docstring)* | `format_report` | — |
| `compare_totals` | Compare the derived totals with the official ones, stat by stat. | `run`; 1 test file | `StatComparison`, `WorstRow` |
| `derived_only_keys` | Player-games the derivation credits but the box says did not play. | `run`; 1 test file | — |
| `format_report` | Render the per-stat table + the worst rows as plain text. | `run`; 1 test file | `StatComparison`, `StatComparison.exact_rate`, `StatComparison.mean_abs_diff`, `StatComparison.mean_signed_diff` |
| `_fetch_game_pks` | *(no docstring)* | `run` | `games_sql` |
| `run` | *(no docstring)* | `main` | `_fetch_game_pks`, `boxscore_rows_sql`, `compare_totals`, `derive_totals`, `derived_only_keys`, `format_report`, `official_totals`, `pitch_rows_sql`, +1 more |
| `parse_args` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `boxscore_audit` (module level) | `parse_args`, `run`, `dsn.require_dsn` |

## `validation/measure_filter_cells.py`

[Source](../../../validation/measure_filter_cells.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_artifact_common` | Import `pools.choose_seasons` lazily and return the module. | `last_n_seasons`, `recency_floor_seasons` | — |
| `recency_floor_seasons` | Return `RECENCY_FLOOR_SEASONS` from the artifact builder. | `_print_header`, `parse_args`, `run` | `_artifact_common` |
| `last_n_seasons` | Return the newest `n` seasons through the artifact builder's own call. | `run` | `_artifact_common` |
| `_score_band_sql` | Return a SQL expression that computes :func:`score_band` of `expr`. | `_cell_key_sql` | — |
| `_count_bucket_sql` | Return a SQL expression that computes :func:`count_bucket`. | `_cell_key_sql` | — |
| `_cell_key_sql` | Return a SQL expression that computes :func:`cell_key` for a pool row. | `cell_occupancy` | `_count_bucket_sql`, `_score_band_sql` |
| `occupancy_stats` | Summarise one length-2880 occupancy vector. | `run` | — |
| `emptiest_reachable` | Return the `k` thinnest cells of `occ_target` that real play REACHES. | `run` | `filter_cells.decode_cell` |
| `unreachable_cells` | Return the cells the reference configuration never reaches. | `run` | `filter_cells.decode_cell` |
| `_cell_coordinate_vectors` | Return the coordinate of every cell id, one length-2880 vector per dimension. | `measure_filter_cells` (module level) | — |
| `widen_group_ids` | Return `(group_id_of_each_cell, n_groups)` after dropping `dropped`. | `_widen_step_stats`, `widened_group_size_per_cell` | — |
| `widened_group_size_per_cell` | Return, for every cell, the row count of the widened group it falls into. | `_widen_step_stats` | `widen_group_ids` |
| `_widen_step_stats` | Measure one relaxation step against the exact-cell baseline. | `widening_recovery` | `widen_group_ids`, `widened_group_size_per_cell` |
| `widening_recovery` | Measure how much under-full draw share each relaxation step recovers. | `run` | `_widen_step_stats` |
| `_assemble_dsn_label` | Join the three safe parts, then refuse anything that fails the shape gate. | `_redact_keyword_dsn`, `_redact_url_dsn` | — |
| `_redact_url_dsn` | Redact a URL-form DSN, e.g. | `_redact_dsn` | `_assemble_dsn_label` |
| `_redact_keyword_dsn` | Redact a libpq keyword DSN, e.g. | `_redact_dsn` | `_assemble_dsn_label` |
| `_redact_dsn` | Return the host part of a DSN. | `run` | `_redact_keyword_dsn`, `_redact_url_dsn` |
| `open_connection` | Open the pools READ ONLY and return `(connection, half_inning_source)`. | `run` | `dsn.attach_pg` |
| `build_half_inning_map` | Build TEMP TABLE `ha(game_pk, at_bat_number, bat_is_home)` and return its row count. | `run` | — |
| `season_row_counts` | Return the per-season row count of one pool. | `run` | — |
| `join_coverage` | Return the per-season share of pool rows the half-inning map matches. | `run` | — |
| `cell_occupancy` | Cross-tab one pool configuration into a length-2880 occupancy vector. | `run` | `_cell_key_sql` |
| `health_report` | Decide whether the measurement is sound, and say why when it is not. | `run` | — |
| `all_seasons` | Return every season the pitch pool holds. | `run` | — |
| `_print_header` | *(no docstring)* | `run` | `recency_floor_seasons` |
| `_print_season_counts` | *(no docstring)* | `run` | — |
| `_print_coverage` | *(no docstring)* | `run` | — |
| `_print_config` | *(no docstring)* | `run` | — |
| `_print_widening` | Print the widening ladder for one configuration. | `run` | — |
| `_print_emptiest` | *(no docstring)* | `run` | — |
| `_print_doc_correction` | *(no docstring)* | `run` | — |
| `run` | *(no docstring)* | `main` | `_print_config`, `_print_coverage`, `_print_doc_correction`, `_print_emptiest`, `_print_header`, `_print_season_counts`, `_print_widening`, `_redact_dsn`, +13 more |
| `parse_args` | *(no docstring)* | `main` | `recency_floor_seasons` |
| `main` | *(no docstring)* | `measure_filter_cells` (module level) | `parse_args`, `run` |

## `validation/replay_chi_squared.py`

[Source](../../../validation/replay_chi_squared.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `HistoricalGame` (class) | One historical team-game with its KNOWN run total: the real-data input. | `replay_and_test`, `replay_historical_games`; 1 test file | — |
| `ChiSquaredResult` (class) | The result of one chi-squared goodness-of-fit test. | `chi_squared_gof`, `replay_and_test`; 1 test file | — |
| `ChiSquaredResult.passed` | *(no docstring)* | registered by `@property` | — |
| `_league_artifacts` | The league bundle, built once; every replay draws from it. | `_default_state_machine` | `synthetic_bundle.league_artifacts` |
| `_default_state_machine` | The no-DB league machine for one seeded replay game. | `replay_historical_games`, `simulate_run_distribution` | `_league_artifacts`, `synthetic_bundle.synthetic_sampler`, `play_game.StateMachine` |
| `simulate_run_distribution` | Replay `n_games` games through `simulate_game()` and return the SIMULATED per-TEAM-game run totals (a flat list of `2 * n_games` integers -- home + away of each game). | 1 test file | `_default_state_machine`, `box_score.GameSimResult`, `play_game.simulate_game`, `game_state.GameState` |
| `replay_historical_games` | Replay each :class:`HistoricalGame`'s matchup through `simulate_game()` and return the SIMULATED per-team-game run totals (the real-data replay path). | `replay_and_test`; 1 test file | `HistoricalGame`, `_default_state_machine`, `box_score.GameSimResult`, `play_game.simulate_game`, `game_state.GameState` |
| `bin_run_totals` | Histogram a sequence of integer per-team-game run totals into bins `0, 1, 2, ..., (max_bin)+` -- the last bin is a `max_bin+` tail that absorbs every total &gt;= `max_bin`. | `chi_squared_gof`, `run_total_distribution`; 1 test file | — |
| `pool_low_expected_bins` | Pool adjacent TAIL bins until every EXPECTED count is &gt;= `min_expected`, so the chi-squared approximation is valid (the classic Cochran rule: expected counts should not be tiny). | `chi_squared_gof`; 1 test file | — |
| `run_total_distribution` | The histogram of runs per team-game: an alias of :func:`bin_run_totals`. | 1 test file | `bin_run_totals` |
| `chi_squared_gof` | Test the SIMULATED run distribution against a reference with a chi-squared GOF test. | `replay_and_test`; 1 test file | `ChiSquaredResult`, `bin_run_totals`, `pool_low_expected_bins` |
| `replay_and_test` | Replay `historical_games` through the loop and test the simulated run distribution against the games' ACTUAL run totals. | 1 test file | `ChiSquaredResult`, `HistoricalGame`, `chi_squared_gof`, `replay_historical_games` |

## `validation/running_game_replay.py`

[Source](../../../validation/running_game_replay.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `slots_of` | The per-pitch record of one probability table (`NCELL` odds, result x steal) against the real result `c_real` and the real steal outcome `s_real` (0 none, 1 stolen base, 2 caught). | `Pass.score`; 1 test file | — |
| `day_before` | *(no docstring)* | `Pass._setup` | — |
| `RunningData` (class) | The steal facts of every pitch-pool row, joined in memory by pitch id, and the in-memory steal pools built from the same rows. | `Pass.__init__`, `build_sampler`, `run_pass`, `sample_pitches` | — |
| `RunningData.__init__` | *(no docstring)* | Python calls it | `RunningData._emb_rows`, `worker_pools.StealPool` |
| `RunningData._emb_rows` | *(no docstring)* | `RunningData.__init__` | — |
| `RunningData.tiers` | (batter, season) -&gt; 1..3 by whiffs per swing (1 = the most contact); (runner, season) -&gt; 1..3 by recorded attempts per opportunity pitch. | `sample_pitches`, `steal_weight_volume_probe.run` | — |
| `sample_pitches` | Every recorded steal pitch and one in `nonatt_every` of the other opportunity pitches of `n_games` random (pitcher, game day) pairs. | `main` | `RunningData`, `RunningData.tiers` |
| `fingerprint` | *(no docstring)* | `run_pass` | — |
| `Pass` (class) | One base setting over the test pitches: every design at every level. | `run_pass` | — |
| `Pass.__init__` | *(no docstring)* | Python calls it | `RunningData` |
| `Pass._cls_shares` | *(no docstring)* | `Pass.score` | — |
| `Pass._joint` | *(no docstring)* | `Pass._two_step`, `Pass.score`; 1 test file | — |
| `Pass._two_step` | One jar read in two steps. | `Pass.score`; 1 test file | `Pass._joint` |
| `Pass._setup` | *(no docstring)* | `Pass.score` | `day_before`, `sampler.FullPoolSampler.new_half_inning`, `sampler.FullPoolSampler.new_plate_appearance`, `sampler.FullPoolSampler.set_asof` |
| `Pass.score` | (designs, levels, slots) for one real pitch, or None when the pitch step has no candidate row. | `run_pass`, `similarity._result_to_member`, `similarity.build_bins`, `similarity.get_pitcher_similarity_distribution`, `similarity_explorer._build_bins`, `similarity_explorer._member`, `similarity_explorer.engine_query`, `slate._schedule_card`, +20 more | `Pass._cls_shares`, `Pass._joint`, `Pass._setup`, `Pass._two_step`, `slots_of`, `sampler.FullPoolSampler._matrix_gather`, `sampler.FullPoolSampler.result_weights`, `sampler.FullPoolSampler.steal_weights` |
| `run_pass` | *(no docstring)* | `main` | `Pass`, `Pass.score`, `RunningData`, `fingerprint` |
| `_load` | *(no docstring)* | `report` | — |
| `_per_pitch` | The per-pitch losses of one (design, level) over the pitches `keep`. | `_metrics`, `report`; 1 test file | — |
| `_metrics` | *(no docstring)* | `report`; 1 test file | `_per_pitch` |
| `_tier_table` | *(no docstring)* | `report` | — |
| `_runner_rates` | (real, predicted) steals per opportunity pitch of every runner with at least 150 weighted pitches — the same runners for every design. | `_runner_read`, `report` | — |
| `_corr_gap` | corr(real, a) minus corr(real, b), with a standard error from resampling runners. | `report` | — |
| `_runner_read` | Each runner's expected steals against his real ones (the prop's quantity). | `report` | `_runner_rates` |
| `_paired` | The difference of two per-pitch losses, a minus b, with a standard error from resampling whole pitcher-games. | `report` | — |
| `_lv` | *(no docstring)* | `report` | — |
| `report` | *(no docstring)* | `main`; 1 test file | `_corr_gap`, `_load`, `_lv`, `_metrics`, `_paired`, `_per_pitch`, `_runner_rates`, `_runner_read`, +1 more |
| `build_sampler` | *(no docstring)* | `main` | `RunningData`, `find_version.bundle_link`, `make_workers.production_machine_factory`, `run_batch.GameSpec`, `build_game_inputs.open_sim_duckdb`, `build_game_inputs.sim_kwargs_from_state`, `sim_stats.resolve_state` |
| `main` | *(no docstring)* | `running_game_replay` (module level) | `build_sampler`, `report`, `run_pass`, `sample_pitches` |

## `scripts/rebuild_pitch_pool.py`

[Source](../../../scripts/rebuild_pitch_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_code_report` | --check-only: the class of every MOVE_CODES pitch at each strike count, today and under the new coding, joined pool to source. | `_check_only` | `sql.sql_seasons` |
| `_check_only` | *(no docstring)* | `main` | `_code_report`, `dsn.attach_pg`, `choose_seasons.last_n_seasons` |
| `_open_writable` | Open the DuckDB file writable, or return None when another process holds its lock. | `_rebuild` | — |
| `_rebuild` | *(no docstring)* | `main` | `_open_writable`, `dsn.attach_pg`, `build_pitch_pool.build_pitch_pool`, `choose_seasons.last_n_seasons`, `record_builds.pool_builder_versions`, `sql.sql_seasons` |
| `_parse` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `rebuild_pitch_pool` (module level) | `_check_only`, `_parse`, `_rebuild` |

## `scripts/pitch_pool_rebuild/checks.py`

[Source](../../../scripts/pitch_pool_rebuild/checks.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_check_rows` | Check a: the rows per season equal the snapshot's; every row keeps its pitch_id; no class is NULL or outside the chain's six. | none found | `sql.sql_seasons`, `common._log`, `common._pool_counts`, `common._sql_in` |
| `_move_verdict` | *(no docstring)* | `_check_moves` | — |
| `_check_moves` | Check b: the rows that changed class are exactly the expected rows. | none found | `_move_verdict`, `sql.sql_seasons`, `common._log`, `common._raw_code_rows_sql`, `common._sql_in` |
| `_window_moves` | Every window pitch the export writes (the batting sides 'L' and 'R') whose raw code moves under the new coding: its `pitch_id` and its move `'old>new'` (check b's `raw_move`, never blanked on a re-run). | none found | `sql.sql_seasons` |
| `_check_got_away` | Check c: no moved foul tip or foul bunt carries the got-away flag. | none found | `sql.sql_seasons`, `common._log`, `common._sql_in` |
| `_check_label` | Check d: the count chain of the window pool's plate appearances against real plate appearances, every channel within LABEL_CHECK_TOLERANCE. | none found | `check_pool_labels.chain_rates`, `check_pool_labels.format_label_check`, `check_pool_labels.format_pa_count`, `check_pool_labels.run_label_check`, `sql.sql_seasons`, `common._log` |
| `_check_metadata` | Check e: the build metadata names the running builder for every season, and its row count is the table's. | none found | `record_builds.read_pool_builds`, `common._log`, `common._pool_counts` |
| `_matches_snapshot` | TRUE when the pool holds the snapshot's rows, classes and builders. | `_restore`, `_rollback` | `record_builds.pool_builder_versions`, `common._pool_counts` |
| `_rollback` | Roll the rebuild's transaction back and show the table is as it was. | none found | `_matches_snapshot`, `common._log` |
| `_restore` | --no-transaction: put the snapshot's classes and builders back after a failed check. | none found | `_matches_snapshot`, `common._log`, `common._pool_counts` |

## `scripts/pitch_pool_rebuild/common.py`

[Source](../../../scripts/pitch_pool_rebuild/common.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_log` | *(no docstring)* | `checks._check_got_away`, `checks._check_label`, `checks._check_metadata`, `checks._check_moves`, `checks._check_rows`, `checks._restore`, `checks._rollback`, `export._backup_bundle`, +10 more | — |
| `_sql_in` | *(no docstring)* | `_raw_code_rows_sql`, `checks._check_got_away`, `checks._check_moves`, `checks._check_rows`, `preflight._rollback_point_problems` | — |
| `_pool_counts` | Rows per season of `sim.pitch_pool`. | `checks._check_metadata`, `checks._check_rows`, `checks._matches_snapshot`, `checks._restore`, `preflight._preflight` | `sql.sql_seasons` |
| `_source_counts` | Rows per season of `pg.raw.pitches` under the pool build's own filter. | `preflight._preflight` | `sql.sql_seasons` |
| `_raw_code_rows_sql` | The `raw.pitches` rows of the MOVE_CODES: the code, the count, the new class (SQL_OUTCOME_TYPE), the expected move and the raw got-away label. | `checks._check_moves`, `preflight._rollback_point_problems` | `_sql_in`, `sql.sql_seasons` |
| `_sha256` | *(no docstring)* | `export._compare_pool_dir`, `preflight._copy_problem` | — |
| `_pq` | *(no docstring)* | `export._columns`, `export._copy_coding`, `export._parquet_equal`, `export._roundtrip_pitch_pool`, `preflight._pitch_pool_problem`, `preflight._rollback_point_problems` | — |
| `_tree_files` | Every file under `root`: its path relative to `root` (`/`-separated) -&gt; its size. | `preflight._bundle_problems`, `preflight._copy_problem` | — |
| `_npy_shape` | The shape of a `.npy` file. | `_npy_rows`, `preflight._pitch_pool_problem` | — |
| `_npy_rows` | The first dimension of a `.npy` file. | `export._roundtrip_pitch_pool` | `_npy_shape` |

## `scripts/pitch_pool_rebuild/export.py`

[Source](../../../scripts/pitch_pool_rebuild/export.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_backup_bundle` | Copy the bundle aside, and return the rollback point (`backup_dir`). | none found | `common._log`, `preflight._copy_problem`, `preflight._pitch_pool_problem`, `preflight._pitch_pool_strays` |
| `_export` | Step 4: export the pitch pool ONLY, then recompute its batted-ball join. | none found | `export_batted_ball_pool.pitch_join_rows`, `export_pitch_pool.build_pitch_pool_artifact`, `common._log` |
| `_npy_equal` | *(no docstring)* | `_compare_pool_dir` | — |
| `_columns` | *(no docstring)* | `_parquet_equal`, `_roundtrip_pitch_pool` | `common._pq` |
| `_parquet_equal` | Row-for-row equality of two parquet files, in file order. | `_compare_pool_dir` | `_columns`, `common._pq` |
| `_compare_pool_dir` | One pool the export does not write, against the rollback point, file by file. | `_roundtrip` | `_npy_equal`, `_parquet_equal`, `common._log`, `common._sha256` |
| `_file_order_ids` | *(no docstring)* | `_roundtrip_pitch_pool` | — |
| `_coding_label` | The coding a pitch pool reads, from its window pitches that move. | `_copy_coding`, `_roundtrip_pitch_pool` | — |
| `_copy_coding` | The coding the rollback point's pitch pool holds, read from its files now. | `_print_rollback` | `_coding_label`, `common._pq` |
| `_roundtrip_pitch_pool` | The exported pitch pool, graded on its own. | `_roundtrip` | `_coding_label`, `_columns`, `_file_order_ids`, `sql.sql_seasons`, `common._log`, `common._npy_rows`, `common._pq`, `preflight._pitch_pool_problem` |
| `_roundtrip` | Step 5: the exported pitch pool (:func:`_roundtrip_pitch_pool`), then the pools the export does not write, file by file against the rollback point. | none found | `_compare_pool_dir`, `_roundtrip_pitch_pool` |
| `_print_rollback` | *(no docstring)* | none found | `_copy_coding`, `common._log` |
| `_smoke_games` | The before smoke's ten games (`results/sim553/sim553_smoke_before.json`), for the after smoke. | `_print_next_steps` | — |
| `_print_next_steps` | *(no docstring)* | none found | `_smoke_games`, `common._log` |

## `scripts/pitch_pool_rebuild/preflight.py`

[Source](../../../scripts/pitch_pool_rebuild/preflight.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_unknown_codes` | Source rows the new coding gives no class (owner decision 3, the design's §14: no ELSE). | `_preflight` | `sql.sql_seasons` |
| `_pitch_pool_strays` | The entries of `root/pitch_pool/` that no export writes. | `_bundle_problems`, `_pitch_pool_problem`, `export._backup_bundle` | — |
| `_export_replaces` | TRUE for a stray the next export replaces. | `_bundle_problems` | — |
| `_pitch_pool_problem` | Why `root`'s pitch pool is not whole by its OWN manifest, or None. | `_bundle_problems`, `_copy_problem`, `export._backup_bundle`, `export._roundtrip_pitch_pool` | `_pitch_pool_strays`, `common._npy_shape`, `common._pq` |
| `_copy_problem` | Why `backup_dir` cannot be the rollback point, or None when it can. | `_bundle_problems`, `export._backup_bundle` | `_pitch_pool_problem`, `common._sha256`, `common._tree_files` |
| `_bb_row_problems` | A fresh join of `source`'s pitch and batted-ball ids must reproduce its own `bb_row`. | `_bundle_problems` | `export_batted_ball_pool.pitch_join_rows`, `common._log` |
| `_rollback_point_problems` | The rollback point's pitch pool against DuckDB's window, pitch by pitch. | `_bundle_problems` | `record_builds.pool_builder_versions`, `sql.sql_seasons`, `common._log`, `common._pq`, `common._raw_code_rows_sql`, `common._sql_in` |
| `_bundle_problems` | The bundle, its window, the rollback point, the batted-ball join and write access. | `_preflight` | `_bb_row_problems`, `_copy_problem`, `_export_replaces`, `_pitch_pool_problem`, `_pitch_pool_strays`, `_rollback_point_problems`, `common._log`, `common._tree_files` |
| `_newer_rows` | The DuckDB rows dated after the bundle pool's newest game, as a phrase. | `_pool_drift` | `sql.sql_seasons` |
| `_pool_drift` | INFORMATION, never a stop: DuckDB's window rows against the bundle's manifests, for the pools this rebuild leaves alone (`DRIFT_POOLS`). | `_preflight` | `_newer_rows`, `sql.sql_seasons`, `common._log` |
| `_preflight` | Every reason the write path must not start. | none found | `_bundle_problems`, `_pool_drift`, `_unknown_codes`, `record_builds.pool_builder_versions`, `common._log`, `common._pool_counts`, `common._source_counts` |

## `scripts/rebuild_steal_pool.py`

[Source](../../../scripts/rebuild_steal_pool.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_open_writable` | Open the DuckDB file writable, or return None when another process holds its lock. | `_rebuild` | — |
| `_seasons` | *(no docstring)* | `_check_only`, `_rebuild` | — |
| `_check_only` | *(no docstring)* | `main` | `_seasons`, `dsn.attach_pg`, `choose_seasons.last_n_seasons` |
| `_rebuild` | *(no docstring)* | `main` | `_open_writable`, `_seasons`, `dsn.attach_pg`, `build_steal_opportunity_pool.build_steal_opportunity_pool`, `choose_seasons.last_n_seasons`, `record_builds.pool_builder_versions` |
| `_parse` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `rebuild_steal_pool` (module level) | `_check_only`, `_parse`, `_rebuild` |

## `scripts/steal_pool_rebuild/bundle.py`

[Source](../../../scripts/steal_pool_rebuild/bundle.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_strays` | The entries of a steal pool directory other than the pool's five files. | `steal_pool_problem`, `preflight.bundle_problems` | — |
| `_export_replaces` | TRUE for a stray the next export overwrites: one of its staging files. | `steal_pool_problem`, `preflight.bundle_problems` | — |
| `steal_pool_problem` | Why the steal pool in `pool_dir` is not whole by its OWN manifest, or None. | `backup_plan`, `take_backup`, `export.roundtrip`, `preflight.bundle_problems` | `_export_replaces`, `_strays`, `common._npy_shape`, `common._pq` |
| `_has_classes` | TRUE when the pool's meta parquet carries the pitch class (a post-0031 export). | `backup_plan` | `common._columns` |
| `_same_files` | *(no docstring)* | `backup_plan`, `take_backup` | `common._sha256`, `common._tree_files` |
| `BackupPlan` (class) | What step 4 does with the copy: keep it, copy the bundle's steal pool to it, or rename a copy aside and copy again (`--force-backup`). | `backup_plan` | — |
| `export_marker` | The file that says this rebuild started an export after taking the copy. | `backup_plan` | — |
| `backup_plan` | Decide the rollback point, with no write. | `take_backup`, `preflight.bundle_problems` | `BackupPlan`, `_has_classes`, `_same_files`, `export_marker`, `steal_pool_problem` |
| `take_backup` | Step 4: carry out :func:`backup_plan`. | none found | `_same_files`, `backup_plan`, `steal_pool_problem`, `common._log` |
| `bundle_hashes` | The SHA-256 of every bundle file OUTSIDE `steal_pool/`. | `export.roundtrip` | `common._sha256`, `common._tree_files` |
| `compare_hashes` | The differences between two :func:`bundle_hashes` reads (empty = identical). | `export.roundtrip` | — |

## `scripts/steal_pool_rebuild/checks.py`

[Source](../../../scripts/steal_pool_rebuild/checks.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_examples` | *(no docstring)* | `check_new_rows`, `check_pickoff_rows`, `check_snapshot_back` | — |
| `check_snapshot_back` | Check a: every snapshot PITCH row is back with the same six values. | none found | `_examples`, `common._log`, `common._ok` |
| `check_new_rows` | Check b: every row the snapshot does not hold is a pickoff row. | none found | `_examples`, `sql.sql_seasons`, `common._log`, `common._ok` |
| `check_pickoff_rows` | Check c: the pickoff rows are exactly the counted outcomes, one row each, and each row carries its outcome's facts. | none found | `_examples`, `sql.sql_seasons`, `common._log`, `common._ok`, `pickoffs.PickoffCount` |
| `check_identity` | Check d: tagged rows + pickoff rows equal the outcomes that fit a pair, less the listed ones (no runner or pitcher id; a second outcome folded into one tag). | none found | `sql.sql_seasons`, `common._log`, `common._ok`, `pickoffs.PickoffCount`, `pickoffs.PickoffCount.folded` |
| `check_classes` | Check e: the class is set on every pitch row and NULL on every pickoff row; it equals the pitch pool's class for the same pitch, so the shares per (target, outs, balls, strikes) equal the pitch pool's. | none found | `sql.sql_seasons`, `common._log`, `common._ok` |
| `check_dead_ball_attempts` | Check f: no attempted row rides a ball in play or a hit by pitch. | none found | `sql.sql_seasons`, `common._log`, `common._ok` |
| `check_pickoff_row_ids` | Check g: every pickoff row has a game date, a runner and a pitcher. | none found | `sql.sql_seasons`, `common._log`, `common._ok` |
| `check_metadata` | Check h: the build metadata names the builder for every season, with the table's row count. | none found | `record_builds.read_pool_builds`, `common._builder`, `common._log`, `common._ok`, `preflight._steal_counts` |
| `matches_snapshot` | TRUE when the pool holds exactly the snapshot's rows, labels and builders. | `rollback` | `record_builds.pool_builder_versions`, `preflight._steal_counts` |
| `_log_migration_rolled_back` | After a rollback (exit 1 or 2), say what became of migration 0031's columns. | none found | `common._log`, `migration.missing_columns` |
| `rollback` | Roll the rebuild's transaction back and prove the table is as it was. | none found | `matches_snapshot`, `common._log` |

## `scripts/steal_pool_rebuild/common.py`

[Source](../../../scripts/steal_pool_rebuild/common.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_log` | *(no docstring)* | `bundle.take_backup`, `checks._log_migration_rolled_back`, `checks.check_classes`, `checks.check_dead_ball_attempts`, `checks.check_identity`, `checks.check_metadata`, `checks.check_new_rows`, `checks.check_pickoff_row_ids`, +14 more | — |
| `_ok` | *(no docstring)* | `checks.check_classes`, `checks.check_dead_ball_attempts`, `checks.check_identity`, `checks.check_metadata`, `checks.check_new_rows`, `checks.check_pickoff_row_ids`, `checks.check_pickoff_rows`, `checks.check_snapshot_back`, +2 more | — |
| `_builder` | The builder the computor writes. | `checks.check_metadata`, `preflight.preflight` | — |
| `_sha256` | *(no docstring)* | `bundle._same_files`, `bundle.bundle_hashes` | — |
| `_sql_path` | A file path as DuckDB reads it in SQL (forward slashes on every host). | `_pq`, `export._file_order_ids`, `export.roundtrip` | — |
| `_pq` | *(no docstring)* | `_columns`, `bundle.steal_pool_problem`, `export.read_pool_centres`, `export.roundtrip_target` | `_sql_path` |
| `_npy_shape` | The shape of a `.npy` file. | `bundle.steal_pool_problem` | — |
| `_columns` | *(no docstring)* | `bundle._has_classes`, `export.read_pool_centres`, `export.roundtrip_target` | `_pq` |
| `_tree_files` | Every file under `root`: its path relative to `root` (`/`-separated) -&gt; its size. | `bundle._same_files`, `bundle.bundle_hashes`, `preflight.bundle_problems` | — |

## `scripts/steal_pool_rebuild/export.py`

[Source](../../../scripts/steal_pool_rebuild/export.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `export` | Step 5: the steal pool ONLY, from a read-only connection. | none found | `export_steal_pool.build_steal_pool_artifact`, `common._log` |
| `_file_order_ids` | *(no docstring)* | `roundtrip_target` | `common._sql_path` |
| `roundtrip_target` | One target of the exported pool against DuckDB's `table`, per pitch_id. | `roundtrip` | `_file_order_ids`, `sql.sql_seasons`, `common._columns`, `common._log`, `common._ok`, `common._pq` |
| `roundtrip` | Step 6: the exported steal pool against DuckDB, then the rest of the bundle. | none found | `roundtrip_target`, `bundle.bundle_hashes`, `bundle.compare_hashes`, `bundle.steal_pool_problem`, `common._log`, `common._ok`, `common._sql_path` |
| `steal_centres` | The steal band centres of one target's pool, over PITCH rows only. | `read_pool_centres` | — |
| `class_codes` | The pool's class strings as codes: 1-6 in `STEAL_PITCH_CLASSES` order, 0 for the empty class of a pickoff row, -1 for a string outside the six. | `read_pool_centres` | — |
| `read_pool_centres` | :func:`steal_centres` per target, read from a steal pool directory. | `print_centres` | `class_codes`, `steal_centres`, `common._columns`, `common._pq` |
| `band_centres` | The steal band centres of `tests/acceptance/bands.py` (pure arithmetic; loaded from its file), else the fallback copy. | `print_centres` | — |
| `print_centres` | Step 7: the artifact pool's centres over pitch rows, beside the bands'. | none found | `band_centres`, `read_pool_centres`, `common._log` |
| `print_rollback` | *(no docstring)* | none found | `common._log` |
| `print_next_steps` | *(no docstring)* | none found | `common._log` |

## `scripts/steal_pool_rebuild/migration.py`

[Source](../../../scripts/steal_pool_rebuild/migration.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `migration_statements` | The statements of a migration file. | `apply_migration` | — |
| `missing_columns` | The migration-0031 columns the steal pool does not have yet (both when the table is absent). | `checks._log_migration_rolled_back`, `preflight.preflight` | `introspect.duck_columns` |
| `apply_migration` | Apply migration 0031 (idempotent: ADD COLUMN IF NOT EXISTS). | none found | `migration_statements` |

## `scripts/steal_pool_rebuild/pickoffs.py`

[Source](../../../scripts/steal_pool_rebuild/pickoffs.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `take_snapshot` | Every pool row's six values (and its pair) into a TEMP table. | none found | `introspect.duck_columns`, `sql.sql_seasons` |
| `count_pickoff_rows` | Count, into a TEMP table, every pickoff outcome of the play records that fits a pair, and whether the snapshot holds a pitch of its pair. | none found | `sql.sql_seasons` |
| `PickoffCount` (class) | The counted pickoff outcomes of one season (:func:`pickoff_summary`). | `log_pickoff_summary`, `pickoff_summary`, `checks.check_identity`, `checks.check_pickoff_rows` | — |
| `PickoffCount.folded` | Outcomes that share a tag with another in the same plate appearance. | `log_pickoff_summary`, `checks.check_identity` | — |
| `pickoff_summary` | Per season, from the counted table (:func:`count_pickoff_rows`). | none found | `PickoffCount` |
| `log_pickoff_summary` | *(no docstring)* | none found | `PickoffCount`, `PickoffCount.folded`, `common._log` |

## `scripts/steal_pool_rebuild/preflight.py`

[Source](../../../scripts/steal_pool_rebuild/preflight.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_steal_counts` | *(no docstring)* | `checks.check_metadata`, `checks.matches_snapshot` | `sql.sql_seasons` |
| `pitch_pool_problems` | The window's pitch pool must be present per season and built by a builder whose class the steal pool may copy. | `preflight` | `record_builds.pool_builder_versions`, `sql.sql_seasons`, `common._log` |
| `watermark_problems` | The steal pool's build watermark must equal `raw.pitches` today, per season. | `preflight` | `record_builds.read_pool_builds`, `record_builds.source_state`, `common._log` |
| `bundle_problems` | The bundle's steal pool and the rollback point. | `preflight` | `bundle._export_replaces`, `bundle._strays`, `bundle.backup_plan`, `bundle.steal_pool_problem`, `common._log`, `common._tree_files` |
| `preflight` | Every reason the write path must not start. | none found | `bundle_problems`, `pitch_pool_problems`, `watermark_problems`, `common._builder`, `common._log`, `migration.missing_columns` |

## `scripts/behaviour_fingerprint.py`

[Source](../../../scripts/behaviour_fingerprint.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `canonical` | Turn `obj` into plain JSON data with a fixed order. | `digest` | `_object_attrs` |
| `_object_attrs` | The instance attributes of a plain object, sorted by name, or None. | `canonical` | — |
| `digest` | The SHA-256 of `obj`'s canonical form. | `game_digest`, `run_bundle` | `canonical` |
| `game_digest` | One hash for a recorded game: the result, every play, every context. | `_run_games` | `digest` |
| `compose_app_flags` | The `SIM_*` values of the app service in `docker-compose.yml`. | `run_production`, `run_synthetic` | — |
| `sim_flags` | Set exactly `flags` as the `SIM_*` environment for the block. | `run_nodb`, `run_production`, `run_synthetic` | — |
| `in_memory_bundle` | Make the production factory load the in-memory league bundle. | `run_synthetic` | `load_bundle.EngineArtifacts`, `load_bundle.EngineArtifacts.load`, `synthetic_bundle.league_artifacts`, `make_workers.reset_caches` |
| `_synthetic_kwargs` | *(no docstring)* | `run_nodb`, `run_synthetic` | — |
| `_run_games` | *(no docstring)* | `run_nodb`, `run_production`, `run_synthetic` | `game_digest`, `record_plays.record_game` |
| `run_nodb` | *(no docstring)* | `main` | `_run_games`, `_synthetic_kwargs`, `sim_flags` |
| `run_synthetic` | *(no docstring)* | `main` | `_run_games`, `_synthetic_kwargs`, `compose_app_flags`, `in_memory_bundle`, `sim_flags` |
| `balanced_game_pks` | *(no docstring)* | `main` | — |
| `_real_kwargs` | *(no docstring)* | `production_kwargs` | `dsn.require_dsn`, `build_game_inputs.build_sim_kwargs`, `build_game_inputs.open_sim_duckdb`, `resolve_lineup.resolve_game_state` |
| `_encode` | Encode a sim-kwargs value as JSON that keeps its types: int keys, tuples, float bits. | `production_kwargs` | — |
| `_decode` | *(no docstring)* | `production_kwargs` | — |
| `production_kwargs` | The games' sim-kwargs, from `cache_path` when it exists. | `run_production` | `_decode`, `_encode`, `_real_kwargs` |
| `run_production` | *(no docstring)* | `main` | `_run_games`, `compose_app_flags`, `production_kwargs`, `sim_flags`, `make_workers.reset_caches` |
| `run_bundle` | Hash every file of a bundle by content. | `main` | `digest` |
| `_git_head` | The checked-out commit: from git, or read from `.git` where git is absent. | `write_record` | — |
| `_environment` | The interpreter and numpy versions. | `write_record` | — |
| `write_record` | *(no docstring)* | `main` | `_environment`, `_git_head` |
| `compare` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `behaviour_fingerprint` (module level) | `_required`, `balanced_game_pks`, `compare`, `run_bundle`, `run_nodb`, `run_production`, `run_synthetic`, `write_record` |
| `_required` | *(no docstring)* | `main` | — |

## `scripts/check_file_integrity.py`

[Source](../../../scripts/check_file_integrity.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `Offender` (class) | A single integrity violation for one file. | `check_file`, `main` | — |
| `Offender.__init__` | *(no docstring)* | Python calls it | — |
| `Offender.__repr__` | *(no docstring)* | Python calls it | — |
| `_is_excluded_dir` | *(no docstring)* | `iter_python_files` | — |
| `iter_python_files` | Yield `.py` files for the given paths. | `main` | `_is_excluded_dir` |
| `check_file` | Return an :class:`Offender` describing the first problem found, else None. | `main` | `Offender` |
| `main` | Entry point. | `check_file_integrity` (module level) | `Offender`, `check_file`, `iter_python_files` |

## `scripts/docs_file_index.py`

[Source](../../../scripts/docs_file_index.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `Row` (class) | One file of the index. | `_tests_cell`, `build_rows`, `index_key`, `render` | — |
| `tracked_files` | Every tracked path that exists on disk, from `git ls-files`. | `build_rows` | — |
| `is_source` | True for a source or config file the index lists. | `build_rows` | — |
| `_literal_prefix` | The length of a pattern's literal head, before its first wildcard. | `place` | — |
| `place` | (stage, pattern order) of the most specific pattern that matches the path. | `build_rows` | `_literal_prefix` |
| `_first_sentence` | The first sentence of the first paragraph, on one line, at most 220 characters. | `describe` | — |
| `_headline` | A header comment's title line alone, when it is a title (no full stop) and the next line starts a new thought. | `describe` | — |
| `_python_text` | The module docstring, less a leading reST title block (a title line over a line of `=` or `-`). | `describe` | — |
| `_comment_text` | The leading block of `marker` comment lines (after a shebang or blank lines). | `_block_comment_text`, `describe` | — |
| `_block_comment_text` | The first `/* ... | `describe` | `_comment_text` |
| `describe` | The file's purpose: the first sentence of its docstring or header comment. | `build_rows` | `_block_comment_text`, `_comment_text`, `_first_sentence`, `_headline`, `_python_text` |
| `module_keys` | The names a test uses to import the file at `path`. | `build_rows` | — |
| `test_imports` | {test file: the module names it imports or loads}. | `build_rows` | — |
| `_rank_tests` | The tests that import a file, the ones named after it first. | `build_rows` | — |
| `build_rows` | The index rows, and the source files no stage claims. | `main` | `Row`, `_rank_tests`, `describe`, `is_source`, `module_keys`, `place`, `test_imports`, `tracked_files` |
| `index_key` | The hash of each row's stage, path and first sentence. | `main`, `render` | `Row` |
| `_cell` | Text safe inside a Markdown table cell: pipes escaped, angle brackets outside code spans escaped. | `render` | — |
| `_tests_cell` | *(no docstring)* | `render` | `Row` |
| `render` | The Markdown page. | `main` | `Row`, `_cell`, `_tests_cell`, `index_key` |
| `committed_key` | The key on the first line of a written index, or None. | `main` | — |
| `main` | *(no docstring)* | `docs_file_index` (module level) | `build_rows`, `committed_key`, `index_key`, `render` |

## `scripts/docs_function_index.py`

[Source](../../../scripts/docs_function_index.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `Definition` (class) | One function, class or method. | `_used_by_cell`, `build`, `render` | — |
| `Module` (class) | One parsed Python file: its definitions and what its names point at. | `Resolver.__init__`, `Resolver.resolve`, `_follow`, `_import_base`, `_scopes`, `bind_names`, `build`, `parse`, +1 more | — |
| `module_name` | The dotted module name of a file path (`a/b/__init__.py` is `a.b`). | `parse` | — |
| `is_program_file` | True for a Python file the index lists. | `build` | — |
| `parse` | One file as a :class:`Module`, or `None` when the file does not parse. | `build` | `Module`, `module_name` |
| `_import_base` | The absolute module an `from ... | `bind_names` | `Module` |
| `bind_names` | Fill the module's name table from its own definitions and its imports. | `build` | `Module`, `_import_base` |
| `_follow` | A name table value as a definition key, a module name, or `None`. | `Resolver.resolve` | `Module` |
| `Resolver` (class) | Turns an expression of one module into the definition it names. | `build`, `references` | — |
| `Resolver.__init__` | *(no docstring)* | Python calls it | `Module` |
| `Resolver.method` | The method `attr` of a class, looked up through its base classes. | `Resolver.resolve`, `errors.install_exception_handlers`, `similarity_explorer.engine_meta`, `similarity_explorer.engine_query`, `similarity_explorer.list_engines`, `summary.ConfidenceIntervalModel.from_dataclass`, `play_game.StateMachine._commit_run_delta`, `summarize_runs._ci_to_json`, +1 more | — |
| `Resolver.resolve` | A definition key, a module name, or `None` for an expression. | not traced (a built-in type has this name) | `Module`, `Resolver.method`, `_follow` |
| `_local_names` | The parameters and the assigned names of a function, nested scopes included. | `references` | — |
| `references` | Every definition the code under `node` names, and the loose method names. | `build` | `Module`, `Resolver`, `_local_names` |
| `_scopes` | (name, node, class) of each scope of a file: the module level, then each definition. | `build` | `Module` |
| `_decorator` | A decorator as the text of its name (`router.get`). | `build` | — |
| `build` | Every definition of every program file, by file path, in source order. | `main` | `Definition`, `Module`, `Resolver`, `_decorator`, `_scopes`, `bind_names`, `is_program_file`, `parse`, +1 more |
| `_stem` | A file's short name in a cell: its stem, or its folder for `__init__.py`. | `_label` | — |
| `_label` | A definition's name in a cell: bare in its own file, with the file's stem elsewhere. | `_listed` | `_stem` |
| `_listed` | The names of a cell: the same file's first, then the others, at most `MAX_LISTED`. | `_used_by_cell`, `render` | `_label` |
| `_used_by_cell` | The "Used by" cell: the users, the count of test files, or the decorator. | `render` | `Definition`, `_listed` |
| `slug` | A stage title as a file name part. | `page_name` | — |
| `page_name` | The file name of one stage's page. | `render` | `slug` |
| `render` | Every page of the index, by file name. | `main` | `Definition`, `_listed`, `_used_by_cell`, `page_name` |
| `stale_pages` | The pages whose committed text differs, and the committed pages that are extra. | `main` | — |
| `main` | Write the pages, or check them with `--check`. | `docs_function_index` (module level) | `build`, `render`, `stale_pages` |

## `scripts/export_openapi.py`

[Source](../../../scripts/export_openapi.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `main` | *(no docstring)* | `export_openapi` (module level) | — |

## `scripts/genexpr_crash_probe.py`

[Source](../../../scripts/genexpr_crash_probe.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `SimilarityResult` (class) | The steal engine's query result, field for field (plain ints and floats, as DuckDB hands them to the engine). | `_bases_of`, `make_results`, `run_long` | — |
| `make_results` | Fresh result objects for profile `i` — the engine builds a new list per query, so the probe does too. | `run_long`, `run_short` | `SimilarityResult` |
| `key_of_genexpr` | *(no docstring)* | `_apply_short` | — |
| `key_of_listcomp` | *(no docstring)* | `_apply_short` | — |
| `key_of_concat` | *(no docstring)* | `_apply_short` | — |
| `score_band_genexpr` | *(no docstring)* | `_apply_short` | — |
| `score_band_loop` | *(no docstring)* | `_apply_short` | — |
| `runner_ids_genexpr` | *(no docstring)* | `_apply_short` | — |
| `runner_ids_listcomp` | *(no docstring)* | `_apply_short` | — |
| `any_none_genexpr` | *(no docstring)* | `_apply_short` | — |
| `any_none_loop` | *(no docstring)* | `_apply_short` | — |
| `_bases_of` | Three optional runner ids derived from the result, so every shape reads the same objects. | `_apply_short` | `SimilarityResult` |
| `_apply_short` | Run `shape` over one query's results. | `run_engine`, `run_short` | `_bases_of`, `any_none_genexpr`, `any_none_loop`, `key_of_concat`, `key_of_genexpr`, `key_of_listcomp`, `runner_ids_genexpr`, `runner_ids_listcomp`, +3 more |
| `run_short` | One generator (or its replacement) per synthetic result. | `run_shape` | `_apply_short`, `make_results` |
| `run_engine` | The original reproduction: the live steal engine's query results, every profile against every other, through `shape`. | `run_shape` | `_apply_short`, `baserunner_steal.BaserunnerStealSimilarityEngine` |
| `run_long` | ONE generator over every result, pulled by one C call — the pool-column shape (`np.fromiter((... | `run_shape` | `SimilarityResult`, `make_results` |
| `run_shape` | *(no docstring)* | `main` | `run_engine`, `run_long`, `run_short` |
| `_last_count` | The furthest 'results N' the shape reported before it stopped. | `drive` | — |
| `drive` | *(no docstring)* | `main` | `_last_count` |
| `main` | *(no docstring)* | `genexpr_crash_probe` (module level) | `drive`, `run_shape` |

## `scripts/trace_game.py`

[Source](../../../scripts/trace_game.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_dsn` | *(no docstring)* | `_resolve_state` | `dsn.require_dsn` |
| `_resolve_state` | *(no docstring)* | `main` | `_dsn`, `resolve_lineup.resolve_game_state` |
| `_box_totals` | Aggregate (AB, H, HR, RBI) across every batter line; (0,0,0,0) if no box. | `main` | — |
| `_pitches_thrown` | The pitches thrown in the trace. | `main` | — |
| `_state_snap` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `trace_game` (module level) | `_box_totals`, `_pitches_thrown`, `_resolve_state`, `_state_snap`, `play_game.simulate_game`, `make_workers.production_machine_factory`, `run_batch.GameSpec` |

## `scripts/probes/fatigue_kernel_scan.py`

[Source](../../../scripts/probes/fatigue_kernel_scan.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `gaussian_matrix` | `K[i, j] = exp(-((i - j) * scale)^2 / (2 sigma^2))`; all ones when the term is flat (sigma 0 = OFF in the sampler). | `expected_conditional` | — |
| `pc_band_of` | *(no docstring)* | `band_matrix`, `within_pitcher_reference` | — |
| `outcome_codes` | 0..5 for the six outcomes, -1 for anything else. | `load_pool_columns` | — |
| `subcell_ids` | The sampler's own sub-cell id (`FullPoolSampler._cell_meta`, the three-valued side axis), so the scan partitions the pool exactly the way the draw does. | `run_scan` | `filter_cells.score_band_array` |
| `build_histograms` | Per sub-cell (compacted to the occupied ones): `H[S, pc, tto, out]` (row mass), `M[S, pc, tto]` (total mass) and `Q[S, pc, tto, k]` (mass-weighted quality sums, one per quality column). | `run_scan` | — |
| `smooth` | The kernel-weighted sum at every live (pc, tto): `E[S, c, t, ...] = sum_{pc', t'} k_pc[c, pc'] k_tto[t, t'] H[S, pc', t', ...]`. | `expected_conditional` | — |
| `band_matrix` | `B[b, c]` = 1 when pitch count `c` is in band `b`. | `expected_conditional`, `marginal_reference` | `pc_band_of` |
| `marginal_reference` | Reference A: the pool's own outcome mix by pitch-count band, by TTO and by (band, TTO), aggregated over sub-cells by row mass. | `run_scan` | `_mix`, `band_matrix` |
| `_mix` | *(no docstring)* | `marginal_reference`, `within_pitcher_reference` | — |
| `expected_conditional` | The kernel's expected outcome mix at each live state, aggregated to the bands with the pool's own live mass; the effective sample share; the kernel-weighted row-pitcher quality by live band. | `run_scan` | `band_matrix`, `gaussian_matrix`, `smooth` |
| `within_pitcher_reference` | Reference B: for each pitcher-season, his outcome mix per pitch-count band (and per TTO) minus his own overall mix; pooled across pitchers weighted by his rows in that band. | `run_scan` | `_mix`, `pc_band_of` |
| `pitcher_quality` | Per row: the row pitcher's own season whiff share and ball share over all his rows, his ROLE (1 = starter, by the share of his rows past the first time through) and the two products the within-starter quality read nee... | `run_scan` | — |
| `_spread` | Top band minus bottom band among the bands that carry mass. | `read_arm` | — |
| `read_arm` | Per channel: the kernel's expected band deltas against A's and B's, the spread ratios, and the survivorship read. | `run_scan` | `_spread` |
| `_fmt` | *(no docstring)* | `print_report` | — |
| `print_report` | *(no docstring)* | `main` | `_fmt` |
| `load_pool_columns` | The pitch pool's scan columns for one hand, read straight from the bundle (no sampler needed): sit, pitcher/season, outcome, recency and the SIM-518 conditioning columns from the meta parquet. | `main` | `outcome_codes` |
| `run_scan` | *(no docstring)* | `main` | `build_histograms`, `expected_conditional`, `marginal_reference`, `pitcher_quality`, `read_arm`, `subcell_ids`, `within_pitcher_reference` |
| `_parse_sigmas` | *(no docstring)* | `main` | — |
| `main` | *(no docstring)* | `fatigue_kernel_scan` (module level) | `_parse_sigmas`, `load_pool_columns`, `print_report`, `run_scan` |

## `scripts/probes/fatigue_probe.py`

[Source](../../../scripts/probes/fatigue_probe.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_load_scan_module` | *(no docstring)* | `fatigue_probe` (module level) | — |
| `Rec` (class) | Everything one arm records; serialized to JSON at the end. | `install`, `run` | — |
| `Rec.__init__` | *(no docstring)* | Python calls it | `field_snapshots.PlayByPlay.n_pitches` |
| `Rec.to_jsonable` | *(no docstring)* | by name: `run`, `manager_probe.run`, `accuracy_comparison.run`, `hypothetical_return.aggregate_hypothetical_return`, `replay._process_one_game`, `report.aggregate_accuracy_comparison` | `field_snapshots.PlayByPlay.n_pitches` |
| `_row_quality_by_hand` | Per hand: the pool rows' pitcher quality columns (the scan's `pitcher_quality`: whiff, ball, starter, whiff×starter, ball×starter). | `run` | — |
| `install` | Wrap the per-game machine's pitch draw. | `run` | `Rec`, `play_game.StateMachine._full_pool_outcome`, `values.times_through_order`, `field_snapshots.PlayByPlay.n_pitches` |
| `_k_lines` | The closing strikeout line per (game, pitcher) from raw.prop_odds, when loaded; {} when the database is unreachable. | `run` | `dsn.require_dsn` |
| `_parse_arm` | *(no docstring)* | `run` | — |
| `run` | *(no docstring)* | `main` | `Rec`, `_k_lines`, `_parse_arm`, `_row_quality_by_hand`, `install`, `box_score.BoxScore`, `play_game.simulate_game`, `make_workers.production_machine_factory`, +5 more |
| `_mix` | *(no docstring)* | `_within_pitcher`, `report` | — |
| `_within_pitcher` | The scan's B construction on the sim's own pitches: per live pitcher, the mix per band minus his overall mix, pooled by his pitches; NaN where no pitcher qualifies. | `report` | `_mix` |
| `_fmt` | *(no docstring)* | `report` | — |
| `report` | *(no docstring)* | `main` | `_fmt`, `_mix`, `_within_pitcher` |
| `main` | *(no docstring)* | `fatigue_probe` (module level) | `report`, `run` |

## `scripts/probes/manager_probe.py`

[Source](../../../scripts/probes/manager_probe.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_load_scan_module` | *(no docstring)* | `manager_probe` (module level) | — |
| `Arm` (class) | *(no docstring)* | `Arm.parse` | — |
| `Arm.parse` | *(no docstring)* | `run` | `Arm` |
| `Arm.label` | *(no docstring)* | by name: `run`, `betting.get_game_edges`, `betting.get_game_signals`, `markets.BetSignalModel.from_dataclass`, `markets.EdgeReportModel.from_dataclass`, `snapshots.PlayerRefModel.from_dataclass`, `pricing.bet_signals_from_edges`, `steal_weight_volume_probe.Factor.__init__`, +3 more | `sampler.FullPoolSampler.draw` |
| `Arm.as_dict` | *(no docstring)* | `run` | — |
| `Arm.apply` | *(no docstring)* | by name: `run`, `win_probability.win_probability` | `sampler.FullPoolSampler.draw` |
| `Rec` (class) | Everything one arm records; serialized to JSON at the end. | `install`, `run` | — |
| `Rec.to_jsonable` | *(no docstring)* | by name: `run`, `fatigue_probe.run`, `accuracy_comparison.run`, `hypothetical_return.aggregate_hypothetical_return`, `replay._process_one_game`, `report.aggregate_accuracy_comparison` | `field_snapshots.PlayByPlay.n_pitches` |
| `install` | Wrap the per-game machine's pull hook and pitch draw. | `run` | `Rec`, `play_game.StateMachine._full_pool_outcome`, `play_game.StateMachine._maybe_pull_starter`, `values.times_through_order`, `game_state.GameState.bat_hand_for`, `game_state.GameState.defense`, `game_state.Team`, `field_snapshots.PlayByPlay.n_pitches` |
| `_pg_connect` | *(no docstring)* | `_box_reference`, `_k_lines` | `dsn.require_dsn` |
| `_box_reference` | The official box score's usage numbers for the seasons: pitchers per team-game, the starters' pitches (mean, SD) and outs. | `run` | `_pg_connect` |
| `_k_lines` | The closing strikeout line per (game, pitcher), when loaded. | `run` | `_pg_connect` |
| `_pool_reference` | The change pool's own rates: overall per (role, boundary), per manager on starter rows, and the incoming arms' role, rest and hand mix. | `run` | — |
| `run` | *(no docstring)* | `main` | `Arm.as_dict`, `Arm.parse`, `Rec`, `_box_reference`, `_k_lines`, `_pool_reference`, `install`, `box_score.BoxScore`, +8 more |
| `_f` | *(no docstring)* | `report` | — |
| `_usage` | *(no docstring)* | `report` | — |
| `_manager_tiers` | manager_id -&gt; tier index by the manager's own starter pitch count (terciles over the set's managers with a profile). | `_manager_read`, `_pull_depth_by_tier` | — |
| `_manager_read` | Per tier: boundaries visited (starter on the mound), changes, the sim's rate per boundary, the pool's own rate on those managers' starter rows. | `report` | `_manager_tiers` |
| `_pull_depth_by_tier` | Per manager tier: the sim's starter pitches at the pull (mean over the tier's starter pulls), the spread across the tier's starter-games, and the tier's own profile mean (the managers' measured `starter_avg_pitch_coun... | `report` | `_manager_tiers` |
| `_reliever_read` | *(no docstring)* | `report` | — |
| `_prediction_shift` | *(no docstring)* | `report` | — |
| `report` | *(no docstring)* | `main` | `_f`, `_manager_read`, `_prediction_shift`, `_pull_depth_by_tier`, `_reliever_read`, `_usage` |
| `main` | *(no docstring)* | `manager_probe` (module level) | `report`, `run` |

## `scripts/probes/steal_weight_volume_probe.py`

[Source](../../../scripts/probes/steal_weight_volume_probe.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_all` | *(no docstring)* | `steal_weight_volume_probe` (module level) | — |
| `fit_margin` | The balance of the score-margin bell curve inside every count cell: per target base and cell, one weight per margin (-5..5) for which the cell's rows, replayed through the curve, keep the mass they hold. | `run` | `balance_weight`, `replay_ratio`, `sampler.FullPoolSampler._steal_meta` |
| `kernel` | The score matrix to `power` (float64). | `Factor.fit` | — |
| `density_weight` | One step: the inverse of each actor's mean score against the pool (`n` = the mass of each actor's rows), normalized to a pool mean of 1. | `Factor.fit` | — |
| `balance_weight` | The per-actor weight d(y) for which the pool, replayed through its own draw, leaves every actor's rows the mass they hold: | `Factor.fit`, `fit_margin` | — |
| `balance_weight_live` | The same balance when only SOME actors are ever live — the current season's. | `Factor.fit` | — |
| `replay_ratio_live` | The live actors alone drawing from the whole pool through one factor: their predicted attempt rate over the pool's own rate. | `Factor.fit` | — |
| `replay_ratio` | The pool replayed through one factor alone (no cells): the attempts the draw predicts over the attempts the pool holds. | `Factor.fit`, `fit_margin` | — |
| `received_by_group` | The pool replayed through one factor alone: the mass each group of actors receives over the mass it holds. | `Factor.fit` | — |
| `load_confidence` | key -&gt; the profile's sample confidence (`eb_alpha`), read from the engine the matrix was built with. | `Factor.__init__` | — |
| `Factor` (class) | One look-alike factor: its matrix, its column per pool row, and the per-actor weights of the density and balanced rules. | `run` | — |
| `Factor.__init__` | *(no docstring)* | Python calls it | `load_confidence`, `sampler.FullPoolSampler._actor_matrix`, `sampler.FullPoolSampler._emb_to_mat`, `sampler.FullPoolSampler._steal_meta` |
| `Factor.fit` | The density and balanced weights per target base and power, and the closed-form read. | by name: `run`, `field_geometry.fit_logistic_model`, `fit_arsenals._fit_gmm_for_pitcher`, `checks.check_identity`, `pickoffs.log_pickoff_summary`, `pickoffs.pickoff_summary`, `baserunner.BaserunnerSimilarityEngine.build`, `baserunner_steal.BaserunnerStealSimilarityEngine.build`, +10 more | `balance_weight`, `balance_weight_live`, `density_weight`, `kernel`, `received_by_group`, `replay_ratio`, `replay_ratio_live` |
| `Factor.raw` | The live actor's raw scores on the draw's rows, or None when the live actor has no score (the factor is then neutral, as in production). | `run` | — |
| `Factor.weight` | *(no docstring)* | `run`, `synthetic_bundle.inplay_rows`, `arsenal_cache._serialize_gmm`, `arsenal_distance.arsenal_distance`, `pitcher.PitcherSimilarityEngine._standardize_arsenals`, `pitcher.enforce_min_cluster_size`, `pitcher.standardize_gmm` | — |
| `run` | *(no docstring)* | `main` | `Factor`, `Factor.raw`, `Factor.weight`, `fit_margin`, `sampler.FullPoolSampler.set_asof`, `sampler.FullPoolSampler.steal_weights`, `running_game_replay.RunningData.tiers`, `offline_draw_fit.TestSet.fingerprint` |
| `_runner_read` | *(no docstring)* | `report` | — |
| `report` | *(no docstring)* | `main` | `_runner_read` |
| `main` | *(no docstring)* | `steal_weight_volume_probe` (module level) | `report`, `run` |
