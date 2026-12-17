# Measuring the model

The `validation/` folder holds every tool that measures the simulator. It is step 14 of
the program: measure the model ([code review path](code-review-path.md#stage-14)). A tool
compares the simulator with real games, the play pool's own totals or the closing line.
The closing line is the market's last price before the game. No production step imports
the folder: the API, the live service and the nightly jobs run without it.

Every tool runs from the repository root as `python -m validation.<dotted name>`.
[How the tools run](#how-the-tools-run) says where a tool runs, what it reads and where
it writes.

## The tools, and what each measures

| What it measures | The numbers it reports | File | Command |
|---|---|---|---|
| A short smoke run of the production simulator | Per team-game: R, H, HR, 2B, 3B, BB, K, SB and CS against this project's 2025 season; the home and away split and the home win share; the fence stage's counters with the D read; the wall-margin band's counters; the outs check, its one gate | [`sim_stats.py`](#validationsim_statspy) | `python -m validation.sim_stats --iters 200 <game_pk> ...` |
| The balanced certifying game set | The 45 games of three full-day slates; each graded channel's expected rate against the pool's totals and the worst deviation; the mean park factor | [`balanced_game_set.py`](#validationbalanced_game_setpy) | `python -m validation.balanced_game_set --slates 3` |
| The pool windows, and the label check | Per window: the pool volumes; the pool-referenced centres (walks, strikeouts, hit by pitch and pitches per plate appearance); the thinnest filter cells; the label check against real plate appearances, PASS within 0.5% | [`pool_window_census.py`](#validationpool_window_censuspy) | `python -m validation.pool_window_census --strict` |
| The fence certification | Checks A1 to A7 of `park_geometry.json` against every real air ball of the pool window; with `--lane`, the per-park read B2 and the D read of a lane's counters | [`fence_check.py`](#validationfence_checkpy) | `python -m validation.fence_check` |
| The model against the closing line | Per market: the paired Brier and log-loss difference (the simulator minus the de-vigged closing line), its game-clustered interval and its minimum sample | [`accuracy/accuracy_comparison.py`](#validationaccuracyaccuracy_comparisonpy) | `python -m validation.accuracy.accuracy_comparison --seasons 2024` |
| Whether a change helped | Per market: the mean paired Brier and log-loss difference of two reports of the same games (ON minus OFF) | [`accuracy/pair_accuracy.py`](#validationaccuracypair_accuracypy) | `python -m validation.accuracy.pair_accuracy off.json on.json` |
| Each market's skill | The Brier score against a base rate, the gap to the line, the bias, the spread, the AUC and the reliability; with `--compare`, the composite Z of two reads | [`accuracy/market_skill.py`](#validationaccuracymarket_skillpy) | `python -m validation.accuracy.market_skill report.json ...` |
| A per-market calibration map | The map's two parameters; the Brier score, the bias and the gap to the line before and after the map, on a check set the fit never saw | [`accuracy/calibrate_markets.py`](#validationaccuracycalibrate_marketspy) | `python -m validation.accuracy.calibrate_markets --fit ... --check ...` |
| The win probability and the prop distributions | The win probability's ECE, Brier score, log loss and reliability curve; per prop and line, the over/under ECE and Brier score; the coverage of each prop distribution | [`props/validate_props.py`](#validationpropsvalidate_propspy) | `make validate-props FLAGS="--seasons 2024"` |
| How far the derived player totals sit from the box score | Per stat: the rows compared, the exact-match rate, the mean absolute difference and the ten worst players | [`boxscore_audit.py`](#validationboxscore_auditpy) | `python -m validation.boxscore_audit --seasons 2024 --max-games 500` |
| The weights, fitted together | Each factor's main effect, the two-way interactions by alias group, the curvature, the noise floor and the composite Z, over many accuracy-comparison runs | [`weight_fit/designed_experiment.py`](#validationweight_fitdesigned_experimentpy) | `python -m validation.weight_fit.designed_experiment --factors ... --out-dir ...` |
| The pitch draws' weights, offline | The six-outcome Brier score per pitch; the four-way Brier score per plate appearance; per start, the predicted strikeouts against the real ones | [`weight_fit/offline_draw_fit.py`](#validationweight_fitoffline_draw_fitpy) | `python -m validation.weight_fit.offline_draw_fit --draw both` |
| The ways of sampling a steal | The Brier score of each of eleven designs on the pitch's result and the steal together | [`running_game_replay.py`](#validationrunning_game_replaypy) | `python -m validation.running_game_replay pass --season 2026`, then `report` |
| How full the pitch draw's filter cells are | Per candidate minimum cell size, the share of draws that land in an under-full cell; what each widening step recovers | [`measure_filter_cells.py`](#validationmeasure_filter_cellspy) | `python -m validation.measure_filter_cells --output <path>` |
| The runs per team-game | The chi-squared statistic, the degrees of freedom and the p-value; the gate is p > 0.05 | [`replay_chi_squared.py`](#validationreplay_chi_squaredpy) | none: a library the unit tests drive |
| Offline scores of a probability distribution | The multi-class ECE, Brier score, log loss and reliability curve; a walk-forward ablation; the recency weight's error | [`backtesting/`](#validationbacktesting) | none: libraries the unit tests drive |

[`props/ground_truth.py`](#validationpropsground_truthpy) is not a tool. It reads what
really happened in a game, for the accuracy comparison and the prop validation. The
[data files](#the-data-files) hold the balanced set and the game lists of the weight fit.

## The terms

| Term | Meaning |
|---|---|
| **Closing line** | The market's last price before first pitch. It is the benchmark of the accuracy comparison (owner decision 2026-09-10). |
| **De-vigged probability** | A price's probability with the book's margin removed, so the sides add up to 1 ([Betting](betting.md#the-terms)). |
| **Brier score** | The mean squared gap between a probability and the 0 or 1 outcome. Lower is better. |
| **Log loss** | The mean of −log of the probability given to what happened. Lower is better. |
| **Proper scoring rule** | A score that a forecaster cannot improve by hedging, only by being right. The Brier score and log loss are two. |
| **Paired difference** | Two forecasts scored on the same outcome, and the difference taken per outcome. It needs fewer games than two separate averages. |
| **Game-clustered interval** | A bootstrap range that resamples whole games, because the outcomes of one game share its park, bullpen and score. |
| **Minimum sample** | The fewest observations a row needs before its result means anything ([`confidence.py`](#validationaccuracyconfidencepy)). |
| **Graded book** | The one book a market is graded against: the first book on `GRADED_BOOK_PREFERENCE` with a closing row ([Betting](betting.md#bettingmarketspy)). |
| **Arm** | One run of a measurement under one setting. Two arms on the same games, seeds and bundle pair. |
| **Provenance** | What a report was built from: the bundle, the calibration file, the flags, the seed, the game list and the graded odds rows. The tools that read two reports refuse a mismatch unless `--force`. |
| **Park-blind run** | A run whose park factor falls back to a neutral 1.0 because the sim DuckDB would not open. Two tools refuse it (exit 2) unless `--allow-neutral-parks`. |
| **Calibration file** | `/data/calibration.json` (`CALIBRATION_REPORT_PATH`): the engines' fitted bandwidths and the win probability's reliability curve. The app reads it at boot. |
| **Reliability curve** | Each predicted probability mapped to the rate at which the event really happened. The win probability's map is built from it. |
| **ECE** | The expected calibration error: the mean gap between the predicted and the observed rate, over probability bins. |
| **PMF** | A prop distribution: the probability of each count of a statistic. |
| **The official box score** | `raw.game_player_stats`: one row per player who appeared. Props grade on it (owner decision 2026-09-12). |
| **The event-label fallback** | The per-plate-appearance event of `raw.pitches`. It grades H, HR, TB, K and BB for a game with no box-score rows. |
| **Pool totals** | The play pool's own per-opportunity rates. The simulator's frequencies certify against them (owner ruling 2026-08-20). |
| **Count chain** | The pool's outcome shares at each count, run from 0-0 to the end of the plate appearance ([Play pools](pools.md)). |
| **Label check** | The count chain against real plate appearances from `raw.pitches`. A gap over 0.5% means a coding defect in the pool. |
| **Pool window** | The seasons the pools draw from: the last three completed seasons plus the current one. The tools read it from the pool (`last_n_seasons` in [`pools/choose_seasons.py`](pools.md#poolschoose_seasonspy)). It rolls when the first game of a new season reaches the pool, not on 1 January. |
| **The D read** | Check D of the fence certification: the fence stage's own counters in a run. The share of air balls the stage passed, the share with no matching rows, and the share it called over each have a pass line. |
| **Actor-matched expectation** | A game's expected rate from its own starters' and batters' pool rates, weighted by their plate appearances. |
| **The jar** | Every candidate row of one draw with its weight, read as a probability table instead of one draw. |
| **Point-in-time cutoff** | The day before a replayed game. No pool row or profile dated later is drawn. |

## How the tools run

**The command.** From the repository root, `python -m validation.<dotted name>`: for
example `python -m validation.sim_stats` or
`python -m validation.accuracy.accuracy_comparison`. A tool imports its siblings by
package name. The old form `python scripts/<name>.py` is gone.

**In the app container.** [docker-compose.yml](../../docker-compose.yml) mounts
`./validation` into the `app` and `jobs` services. The [Dockerfile](../../Dockerfile)
also copies it into the image. So an edit needs no image rebuild:

```
docker compose run --rm app python -m validation.sim_stats --iters 200 744795 661032
```

Compose mounts the program folders a tool imports too (`simulation/`, `bundle/`,
`pools/`, `db/`, `api/`, `betting/`, `similarity/`). A tool therefore runs against the
simulator of the same checkout. `scripts/` differs: it is baked into the image
([Scripts](scripts.md)). The `live` service does not mount `validation/`. From Git Bash,
prefix `MSYS_NO_PATHCONV=1` when an argument names a container path, and write a host path
as `C:/...`.

**On the host.** A tool that reads only report files runs on the host as it is:
`pair_accuracy.py` without `--dsn`, `market_skill.py`, `calibrate_markets.py`,
`designed_experiment.py --analyze-only` and `running_game_replay.py report`. A tool that
reads a database needs `BASEBALL_DB_DSN` set to a reachable Postgres, and a DuckDB file
the host can read. The live DuckDB file sits in the Docker volume `duckdb_data`.

**What each tool reads.** No DSN has a default password: a tool reads
`BASEBALL_DB_DSN` through `db.dsn.require_dsn`, which names the missing variable. Every
DuckDB open is read-only, so a tool never takes the write lock the nightly build needs.
The open fails while a writer holds the file.

| Tool | Postgres | The sim DuckDB | Other inputs |
|---|---|---|---|
| `sim_stats` | yes: each game's lineup | optional: without it every park factor is 1.0, and the run says so | the bundle |
| `balanced_game_set` | yes: the slates and the lineups | yes | — |
| `pool_window_census` | optional: the label check reads real plate appearances; without it the check reads NOT RUN | yes: exit 2 without it | — |
| `fence_check` | only with `--lane` | yes | `park_geometry.json`; a lane JSON with `--lane` |
| `accuracy_comparison` | yes: the games, the odds, the outcomes | yes: exit 2 without it, unless `--allow-neutral-parks` | the bundle; the calibration file |
| `pair_accuracy` | optional: the starters' real pitch counts | — | two reports |
| `market_skill`, `calibrate_markets` | — | — | reports |
| `validate_props` | yes | yes: exit 2 without it, unless `--allow-neutral-parks` | the bundle; the calibration file with `--write-calibration` |
| `boxscore_audit` | yes | — | — |
| `designed_experiment` | through each arm's accuracy comparison | through each arm | a game list; `--analyze-only` reads the arms' reports alone |
| `offline_draw_fit` | yes: one game's state | optional | the bundle |
| `running_game_replay pass` | yes: one game's state | yes: the steal pool; it raises without it | the bundle |
| `measure_filter_cells` | optional: the half-inning map (`--half-inning-source auto` tries Postgres, then DuckDB) | yes | — |
| `replay_chi_squared`, `backtesting/` | — | — | in-memory data |

**Where each tool writes.** A tool prints its report. A file output is opt-in unless the
table names a default.

| Tool | File output | Default | Creates the folder |
|---|---|---|---|
| `sim_stats` | `--json-out`: the means, the per-game series, the park factors, the flags, the counters, the outs check | none | no |
| `balanced_game_set` | `--json-out`: the set ([the data files](#the-data-files)) | none | no |
| `pool_window_census` | none | — | — |
| `fence_check` | `--json-out`: every number and the verdicts | none | no |
| `accuracy_comparison` | `--output`: the report | `CLV_BACKTEST_PATH`, else `/data/accuracy_comparison.json` | yes |
| `pair_accuracy` | `--json-out`; `--write-deep-start-list` | none | no |
| `market_skill` | `--json-out` | none | no |
| `calibrate_markets` | `--json-out`; `--write-calibration` merges the maps into a calibration file | none | no |
| `validate_props` | `--output`: the report; `--write-calibration` writes the curve into `--calibration-path` | `PROP_VALIDATION_PATH`, else `/data/prop_validation.json`; `CALIBRATION_REPORT_PATH`, else `/data/calibration.json` | yes |
| `boxscore_audit` | none | — | — |
| `designed_experiment` | `--out-dir` (required): `design.json`, one report and one log per arm, `analysis.json` | — | yes |
| `offline_draw_fit` | `--json-out`; `--checkpoint` (an `.npz` that makes the run resumable) | none | no |
| `running_game_replay` | `pass --out`: one `.npz` per setting; `report --json-out`, `--text-out` | `/app/results/sim554/sim554_replay_{season}_{config}.npz` | no |
| `measure_filter_cells` | `--output` | `docs/audit/2026-08-10-sim451-filter-cell-occupancy.json`, from the working folder | yes |

**Keep a container's output.** Compose mounts the Docker volume `duckdb_data` at `/data`,
so a file under `/data` outlives the container. Compose mounts neither `results/` nor
`docs/`, and the image holds no `/app/results` folder (`.dockerignore` leaves `results/`
out). A `docker compose run --rm` that writes under `/app/results` or `/app/docs` loses
the file when compose removes the container. Mount the folder to keep it, for example
`-v <checkout>/results:/app/results`. The three run scripts of `validation/weight_fit/`
mount the whole checkout (`-v "$PWD:/app"`) for the same reason. Create the folder first
for a tool the table marks "no".

## `validation/__init__.py`

[Source](../../validation/__init__.py) · 6 lines

The package docstring only: step 14, measure the model, and the command form. Import
every name from its own module.

## `validation/sim_stats.py`

[Source](../../validation/sim_stats.py) · 664 lines · Tests: [test_smoke_outs_gate.py](../../tests/unit/simulation/test_smoke_outs_gate.py), [test_fence_counters.py](../../tests/unit/validation/test_fence_counters.py)

The smoke run of the production simulator. It resolves each game's state, builds the
production machine and plays `--iters` games per game key (default 200) in one process. It
prints each team's means against `_MLB_2025`, this project's own 2025 season. It also
prints the realism flags it ran with, so a no-op never reads as "no effect". The
per-change smoke of the architecture rule's third clause is ten games of this tool (owner
ruling 2026-09-16).

| Name | What it does | Called from |
|---|---|---|
| `resolve_state(game_pk, duck)` | The game's state from the lineup resolver, with the venue's park factor, the venue and both managers' profiles on it. | `main`; `weight_fit/offline_draw_fit.py`, `running_game_replay.build_sampler`, `scripts/probes/fatigue_probe.py`, `manager_probe.py` |
| `FACTORY_REF` | The dotted path of the production factory. | the same callers |
| `_MLB_2025` / `_MLB_HOME_WIN_PCT` | The nine per-team rates and the home win share of the 2025 season. | `_print_report`; [test_band_arithmetic.py](../../tests/acceptance/test_band_arithmetic.py) parses them against `bands.py` |
| `_REALISM_FLAGS` | The `SIM_*` flags the report prints and records. | `main`; [test_script_flag_names.py](../../tests/unit/simulation/test_script_flag_names.py) scans them |
| `_game_summary` / `_aggregate` / `_print_report` | One game's totals and home/away split; the per-channel means; the report. | `main` |
| `outs_credit_check` | The pitchers' credited outs against the outs each game played (`outs_played`). A difference makes the tool exit 1: its one gate. It names up to five differing game-sims to replay. | `main` |
| `_fence_counter_summary` / `_fence_d_read` / `_margin_counter_summary` | The fence stage's counters and the D read (passed ≤ 0.1%, no rows ≤ 0.5%, over 9 ± 1%); the wall-margin band's counters. A read, not a gate. | `main` |

**Exit codes:** 0, or 1 when the pitchers' outs differ from the outs played.

**Watch out:** the fence counters live on the process's cached sampler, so the first
game zeroes them and the run reads its own. The tool reads each park factor from the sim
DuckDB. While a writer holds the file, every park factor is 1.0, and the run prints
"NEUTRAL".

## `validation/balanced_game_set.py`

[Source](../../validation/balanced_game_set.py) · 387 lines · Tests: [test_tools_follow_the_pool_window.py](../../tests/unit/validation/test_tools_follow_the_pool_window.py); [test_fence_check.py](../../tests/unit/bundle/test_fence_check.py) stands in for its `PoolRates`

Builds the balanced certifying set (owner ruling 2026-09-09) over the pool window, read
from the pool. A candidate is a full-day slate: fifteen regular-season Final games on one
date, every team on the field once, every lineup ingested. Each game's actor-matched
expectation covers eight channels. Three are per plate appearance: strikeouts, walks and
hit by pitch. Five are per ball in play: singles, doubles, triples, home runs and reach
on error. The tool picks `--slates` dates from distinct seasons (default 3). The pick
minimises the largest relative deviation from the pool's totals, then the distance of the
mean park factor from 1.0. It prints the games in a park-balanced order (extremes paired)
for `tests/acceptance/bands.py`.

| Name | What it does | Called from |
|---|---|---|
| `PoolRates` | Each actor-season's own recency-weighted rates in the pitch and batted-ball pools, and the pool's totals, over the seasons given. | `main`; `fence_check.lane_expectations` |
| `_slates` / `_lineups` | The candidate dates; each game's eighteen starting batters and two starting pitchers. | `main`; `_lineups` also `fence_check.lane_expectations` |
| `_game_expectation` | One game's expectation per channel: the batters' side and the pitchers' side, averaged. The pitchers' side gives the starters 60% of the plate appearances and the pool's totals the rest. | `main`; `fence_check.lane_expectations` |
| `_park_factors` / `_balanced_order` | The regressed run factor per venue and season; the game order. | `main` |

**Exit code:** 0.

**Watch out:** `--max-dev` is parsed and never read. The DuckDB path is
`BASEBALL_DUCKDB_PATH`, else `/data/baseball_sim.duckdb`.

## `validation/pool_window_census.py`

[Source](../../validation/pool_window_census.py) · 313 lines · Tests: [test_tools_follow_the_pool_window.py](../../tests/unit/validation/test_tools_follow_the_pool_window.py) (the windows); [test_pool_label_check.py](../../tests/acceptance/test_pool_label_check.py) runs the same label check

Measures three pool windows. `pool_windows` reads them from the pool, so they roll with it:

| Window | The seasons | In December 2026 |
|---|---|---|
| W1 | The pool window, which production uses | 2023 to 2026 |
| W2 | The pool window without its oldest season | 2024 to 2026 |
| W3 | A rolling three years, up to the newest game in the pool | 2023-10-29 to 2026-10-28 |

Per window it prints:

- the pitch pool's volume and its count-chain centres, flat and recency-weighted;
- the label check;
- the batted-ball pool's event mix, its five thinnest cells and the double-play rate;
- the steal pool's attempt rate and its thinnest cells;
- the four smallest advancement pools;
- the diagnosis run of 2026-08-20 (the constant `SIM`) against the window's centres.

The label check reads the chain over the pool rows of real plate appearances only, so
both sides count the same plate appearances. The pool's count must equal the real count,
or the window fails. The check comes from
[`pools/check_pool_labels.py`](../../pools/check_pool_labels.py) ([Play pools](pools.md)).

| Option | What it does |
|---|---|
| `--windows W1 W2 W3` | The windows to measure (default all three). |
| `--strict` | Exit 1 when a window's label check fails or cannot run. |

**Exit codes:** 0; 1 with `--strict` when a check failed or did not run; 2 when the sim
DuckDB will not open read-only.

## `validation/fence_check.py`

[Source](../../validation/fence_check.py) · 1,441 lines · Tests: [test_fence_check.py](../../tests/unit/bundle/test_fence_check.py); [test_tools_follow_the_pool_window.py](../../tests/unit/validation/test_tools_follow_the_pool_window.py) (the window)

The certification of the outfield fence lines in `park_geometry.json` (the fence
certification, SIM-478/479/480). It replays the fence stage's rule on every real fly ball
and line drive of the window. The ball's own distance is the carry. A ball with no
distance counts as passed. The thresholds sit in `THRESHOLDS`.

The window is `--seasons`, else the seasons the geometry was built on (its `seasons` key),
else the pool window. The per-park read B2 always takes its rates over the pool window.

| Check | What it reads | Pass line |
|---|---|---|
| A1 | The whole window: P(home run given over) and the share of home runs called short | ≥ 0.90; missed ≤ 10% |
| A2 | Every venue with 200 or more decided balls | ≥ 0.80; missed ≤ 15% |
| A3 | Each season held out, its lines rebuilt from the other seasons | within 3 points of A1 |
| A4 | The down-the-line balls (spray 45 degrees or more) | missed ≤ 12% |
| A5 | Moved walls, found by the builder's change detector | excess ≤ 5 points |
| A6 | Thin parks: a park whose last season still rests on the league line | none |
| A7 | Every pool air ball moved into each park, against that park's home-run rate | every park within 1.5 points; "not graded" without carry offsets |
| B2 (`--lane`) | Per venue, a lane's home runs per ball in play against the actor-matched expectation | no park beyond 3 combined standard errors |

| Name | What it does | Called from |
|---|---|---|
| `load_check_balls` / `load_games_by_venue` / `load_park_hr_factor` | The window's air balls; the games per venue; the pool's park home-run factor. | `main` |
| `decide` / `decision_check` | The production rule on every ball; A1, A2 and the breakdowns. | `decision_check`: `run_check`; `decide`: each check |
| `held_out` / `moved_walls` / `thin_parks` / `transfer_check` | A3, A5, A6 and A7. A3 rebuilds lines with the builder's own `build_geometry_document`. | `run_check` |
| `lane_expectations` / `park_table` / `counters_read` | B2 and the D read of a lane JSON. The expectations come from `balanced_game_set` and read the lineups from Postgres. | `main` |
| `verdicts` | One row per check. | `main` |

**Exit codes:** 0 when every verdict passes, 1 otherwise. It runs in the run book of every
geometry rebuild. [Bundle](bundle.md) describes the geometry and its builder.

## `validation/boxscore_audit.py`

[Source](../../validation/boxscore_audit.py) · 469 lines · Tests: [test_boxscore_reader.py](../../tests/unit/simulation/test_boxscore_reader.py), [test_prop_ground_truth.py](../../tests/unit/validation/test_prop_ground_truth.py)

The study behind the box-score ground truth (SIM-545). It derives every per-player total
the platform can build from `raw.pitches` and `raw.play_events`. It compares each with
the official box score for the same games. Its read is the evidence for the owner
decision to grade props on the box, never on the derivation. It reads in chunks of 100
games and writes nothing. Sample hundreds of games, never dozens.

| Name | What it does | Called from |
|---|---|---|
| `pitch_rows_sql` / `play_events_sql` / `boxscore_rows_sql` / `games_sql` | The four reads. | `run`; the test |
| `derive_totals` | The batter's H, HR, TB, 1B, 2B, 3B, R, SB and RBI and the pitcher's K, BB, H_ALLOWED, OUTS and ER from the pitch rows and the play events. The hit and walk labels come from `props/prop_validation.py`, the strikeout labels from `pools.check_pool_labels`. | `run` |
| `official_totals` / `compare_totals` / `format_report` | The box's totals; the per-stat comparison; the report. | `run` |

**Exit codes:** 0; 2 without `--seasons` or `--game-pks`.

## `validation/measure_filter_cells.py`

[Source](../../validation/measure_filter_cells.py) · 1,356 lines · Tests: [test_filter_cells.py](../../tests/unit/validation/test_filter_cells.py), [test_pitch_cell_index.py](../../tests/unit/simulation/test_pitch_cell_index.py)

Measures how full the pitch draw's 2,880 hard-filter cells are: base occupancy × outs ×
count × score band × home or away (the filter-cell occupancy measurement, SIM-451). The
headline is the share of all draws that land in an under-full cell, for each candidate
minimum cell size. It weights each cell by how often real play reaches it, because a thin
cell no game reaches does not matter. It then measures the widening ladder: the share
each relaxation step recovers (the score band, then home or away, then the count).

The cell algebra lives in [`simulation/draws/filter_cells.py`](../../simulation/draws/filter_cells.py),
so the sampler and this tool share one definition. The tool re-exports those names for
the tests.

| Name | What it does | Called from |
|---|---|---|
| `open_connection` / `build_half_inning_map` | The pools read-only, and each plate appearance's home or away side. | `run` |
| `cell_occupancy` | One pool configuration as a vector of 2,880 cell counts. | `run` |
| `occupancy_stats` / `widening_recovery` | The under-full draw share per minimum; each ladder step's recovery. | `run` |
| `health_report` | Whether the measurement is sound: every season present, every join covered. | `run` |
| `_redact_dsn` | The DSN's host part for the report; the password never reaches it. | `run` |

**Exit codes:** 0; 2 when the report is written but `coverage_ok` is false.

**Watch out:** the default `--output` sits inside `docs/audit/`, not `results/`. Pass
`--output`.

## `validation/running_game_replay.py`

[Source](../../validation/running_game_replay.py) · 1,472 lines · Tests: [test_running_game_replay.py](../../tests/unit/validation/test_running_game_replay.py), [test_steal_weights_seam.py](../../tests/unit/bundle/test_steal_weights_seam.py)

The running-game replay (the running game on the pitch, SIM-554). It replays real
pitches on which a steal was possible through the production sampler, without playing
games. It hides the pitch's own game and every later game. It reads the jar as a table
over the pitch's result and the steal outcome. It scores eleven ways of sampling the steal,
each at four strengths of the look-alike weights. The steal facts join the pitch rows in
memory, so no table is rebuilt and the app stays up.

| Name | What it does | Called from |
|---|---|---|
| `build_sampler` | The production sampler for one resolvable game (`--game-pk`) and the joined steal facts. It needs the pitch cell index on. | `main`; `scripts/probes/steal_weight_volume_probe.py` |
| `RunningData` | The steal facts of every pitch-pool row, and the in-memory steal pools. | `build_sampler` |
| `sample_pitches` | Every recorded steal pitch and one in `--nonatt-every` of the other opportunity pitches of the sampled pitcher-games. | `main` |
| `Pass` / `run_pass` | One base setting over the test pitches: every design at every strength. A pass checkpoints to its `.npz`. | `main` |
| `report` | Picks each design's strength on one season and scores it on another. | `main` |
| `day_before` | The point-in-time cutoff of a game date. | `Pass`; `steal_weight_volume_probe.py` |

**Exit codes:** 0; 1 on an unknown `--configs` name or a missing pass.

**Watch out:** `report --dir` defaults to `/app/scripts`, but a pass writes to
`/app/results/sim554/` by default. Pass `--dir`.

## `validation/replay_chi_squared.py`

[Source](../../validation/replay_chi_squared.py) · 488 lines · Tests: [test_replay_chi_squared.py](../../tests/unit/validation/test_replay_chi_squared.py) (slow)

The historical-replay harness: a chi-squared goodness-of-fit test of the simulator's runs
per team-game. It has no command. With no database, the default machine is the
production `StateMachine` over the in-memory league bundle
([`bundle/synthetic_bundle.py`](../../bundle/synthetic_bundle.py)). With real data, a
caller builds `HistoricalGame` rows from real box scores and passes a production factory.

| Name | What it does | Called from |
|---|---|---|
| `simulate_run_distribution` | The simulated runs per team-game of seeded games of one default matchup. | the test |
| `replay_historical_games` | The simulated runs per team-game of the real matchups. | `replay_and_test`; the test |
| `bin_run_totals` / `pool_low_expected_bins` | The histogram 0, 1, 2 … N+; the tail pooled until every expected count is large enough. | `chi_squared_gof` |
| `chi_squared_gof` / `ChiSquaredResult` | The test against a reference sample or distribution. | `replay_and_test`; the test |
| `replay_and_test` | Replay real games and test against their real runs. | the test |

## `validation/accuracy/`

The accuracy comparison and the three tools that read its reports. The comparison is the
platform's grade of the model: the closing line is the benchmark (owner decision
2026-09-10). Closing line value (how a bet's price compares with the closing price) is
not a measure the model is judged by (owner ruling 2026-09-28). No betting-value
measurement counts until every band the lanes grade is green (owner ruling 2026-09-08).
The stages that log use the logger `accuracy_comparison`.

| Step | File |
|---|---|
| The command line | [`accuracy_comparison.py`](#validationaccuracyaccuracy_comparisonpy) |
| 1. Select the games and record the provenance | [`selection.py`](#validationaccuracyselectionpy) |
| 2. Replay each game, in one process or over a pool of workers | [`replay.py`](#validationaccuracyreplaypy) |
| 3. Read the closing prices of the graded book | [`pricing.py`](#validationaccuracypricingpy) |
| 4. Read what really happened, and build one record per priced market | [`grading.py`](#validationaccuracygradingpy) |
| 5. Roll the records into the accuracy table | [`report.py`](#validationaccuracyreportpy) |
| 6. The opt-in dollar-return table | [`hypothetical_return.py`](#validationaccuracyhypothetical_returnpy) |
| The record and the market vocabulary; the shared statistics | [`records.py`](#validationaccuracyrecordspy), [`confidence.py`](#validationaccuracyconfidencepy) |
| Read two or more reports | [`pair_accuracy.py`](#validationaccuracypair_accuracypy), [`market_skill.py`](#validationaccuracymarket_skillpy), [`calibrate_markets.py`](#validationaccuracycalibrate_marketspy) |

**One game.** `replay._score_one_game` reads the graded closing row of each market and
every sportsbook's closing row. It resolves the lineup into a state, then puts the park
factor, the managers' profiles and the point-in-time cutoff on it. It replays the game
`--iterations` times through the production factory. From the replays it builds the
summary, the prop distributions and the win probability, through the calibration map the
app applies. `grading.py` scores each market on a fixed reference side (home, or over),
never the model's own pick. A push gives no record. `pricing.attach_best_prices` adds the
best price a bettor could take; the scoring never reads it.

### `validation/accuracy/accuracy_comparison.py`

[Source](../../validation/accuracy/accuracy_comparison.py) · 598 lines · Tests: [test_accuracy_comparison.py](../../tests/unit/validation/test_accuracy_comparison.py), [test_accuracy_comparison_props.py](../../tests/unit/validation/test_accuracy_comparison_props.py), [test_accuracy_hypothetical_return.py](../../tests/unit/validation/test_accuracy_hypothetical_return.py), [test_odds_readers.py](../../tests/unit/validation/test_odds_readers.py), [test_sim_kwargs.py](../../tests/unit/simulation/test_sim_kwargs.py)

The command line. `run` loads the calibration file, opens the sim DuckDB, selects the
games, replays them, prints the tables and writes the report. The report holds the
parameters and the provenance, the counters, the accuracy table and every record.

| Option | What it does |
|---|---|
| `--seasons` (required), `--max-games`, `--game-pks-file` | The games: the Final games of the seasons, cut to a file's list for a paired arm. |
| `--iterations` (100), `--base-seed` (0) | The replays per game and the seed. |
| `--markets game\|props\|all` | The markets to score (default all). |
| `--workers` (6) | Whole games at once on `forkserver` workers; 1 is the serial path. |
| `--output`, `--dsn`, `--duckdb`, `--calibration-path` | The report and the inputs. |
| `--allow-neutral-parks` | Run park-blind: a plumbing smoke test only. |
| `--benchmark-book` | Grade against one named book (`bettingprosconsensus` is the vendor's blend) instead of the preference list. |
| `--report-hypothetical-return`, `--edge-threshold` (0.02) | Add the dollar-return table. |
| `--bootstrap-samples` (2,000), `--bootstrap-seed` (538) | The interval's resamples. |

**Exit codes** (the `EXIT_*` constants). A run that measured nothing never exits 0.

| Code | Meaning |
|---|---|
| 0 | At least one game scored. |
| 2 | The sim DuckDB will not open, and `--allow-neutral-parks` is absent. |
| 3 | A worker cannot build its event loop, its Postgres pool or its park-factor source. |
| 4 | A game replayed park-blind: a defect in the tool. |
| 5 | The run scored no game. The report is still written. |
| 6 | The parent process cannot reach Postgres. |

**Watch out:** the cutoff bounds the pool rows a draw can use. The player profiles that
weight the draws come from one bundle built on one date. So a player's later form can
still weight a backtest game.

### `validation/accuracy/selection.py`

[Source](../../validation/accuracy/selection.py) · 203 lines · Tests: [test_accuracy_comparison.py](../../tests/unit/validation/test_accuracy_comparison.py), [test_script_flag_names.py](../../tests/unit/simulation/test_script_flag_names.py)

| Name | What it does | Called from |
|---|---|---|
| `_fetch_final_games` | The Final games of the seasons with both final scores, in game order. | `accuracy_comparison.run` |
| `_read_game_pks_file` | A JSON list, or one game key per line. | `accuracy_comparison.run` |
| `bundle_provenance` | The bundle manifests' stamps, the calibration file's hash and the flags that pick each arm (`_flag_as_set`). | `accuracy_comparison.run` |

### `validation/accuracy/replay.py`

[Source](../../validation/accuracy/replay.py) · 785 lines · Tests: [test_accuracy_comparison.py](../../tests/unit/validation/test_accuracy_comparison.py), [test_accuracy_comparison_props.py](../../tests/unit/validation/test_accuracy_comparison_props.py), [test_odds_readers.py](../../tests/unit/validation/test_odds_readers.py), [test_sim_kwargs.py](../../tests/unit/simulation/test_sim_kwargs.py)

| Name | What it does | Called from |
|---|---|---|
| `_score_one_game` | One game end to end. Its status is `scored`, `no_odds`, `unresolved` or `empty`. | `_run_serial`; `_process_one_game` |
| `_replay_game` | The game's replays and inning grids. It refuses an unresolved park factor. | `_score_one_game` |
| `_run_serial` / `_run_parallel` | `--workers 1`, or a `ProcessPoolExecutor` of whole games. Both give the same records for the same games, seed and iterations. | `accuracy_comparison.run` |
| `_worker_lazy_init` / `_process_one_game` / `_worker_shutdown` | A worker's one-time loop, Postgres pool, DuckDB and calibration map; one game; the release at exit. | `_run_parallel` |
| `WorkerInitError` / `_is_process_broken` | A broken process stops the run with a named cause; a bad game is skipped and counted. | `_is_process_broken`: `_score_one_game`, `_process_one_game`, `_run_parallel`; `accuracy_comparison.run` catches `WorkerInitError` |
| `_Counters` / `_tally` | The run's tallies, the games per prop ground-truth source included. | both paths |
| `DEFAULT_DSN` / `DEFAULT_DUCKDB_PATH` / `DEFAULT_CALIBRATION_PATH` / `DEFAULT_WORKERS` | `BASEBALL_DB_DSN`; `BASEBALL_DUCKDB_PATH`, else `/data/baseball_sim.duckdb`; `CALIBRATION_REPORT_PATH`, else `/data/calibration.json`; 6. | `accuracy_comparison.parse_args` |

**Flag:** `SIM_MP_START_METHOD` picks the workers' start method (`forkserver` by
default), as in `simulation/run_batch.py`.

### `validation/accuracy/pricing.py`

[Source](../../validation/accuracy/pricing.py) · 565 lines · Tests: [test_odds_readers.py](../../tests/unit/validation/test_odds_readers.py), [test_accuracy_comparison.py](../../tests/unit/validation/test_accuracy_comparison.py), [test_segment_markets.py](../../tests/unit/betting/test_segment_markets.py)

The closing prices. Only the listed sportsbooks are graded: never the vendor's blend, a
fantasy app, an exchange or a prediction market ([Betting](betting.md#bettingmarketspy)).

| Name | What it does | Called from |
|---|---|---|
| `_fetch_game_odds` / `_fetch_prop_odds` | The graded row and every sportsbook's closing row of each game market and player prop of one game. | `replay._score_one_game` |
| `graded_game_odds_sql` / `graded_prop_odds_sql` / `graded_book_filter_sql` | The SQL of the graded row: the preference list's first book with a row, else the one benchmark book. | the fetches |
| `attach_best_prices` / `best_bettable_price` | The highest-payout sportsbook price at the graded line, on each record. | `replay._score_one_game` |
| `ClosingPrices` / `_closing_prices` | A two-way market's closing prices and its line. | `grading.py` |
| `reference_margin` | The book's margin on the same game's two-way markets, which prices a one-sided bet. | `grading.score_run_line_market` |
| `odds_row_provenance` / `resolve_benchmark_book` | The report's stamp of the graded odds rows; `--benchmark-book`'s book. | `accuracy_comparison.py` |

### `validation/accuracy/grading.py`

[Source](../../validation/accuracy/grading.py) · 704 lines · Tests: [test_accuracy_comparison.py](../../tests/unit/validation/test_accuracy_comparison.py), [test_accuracy_comparison_props.py](../../tests/unit/validation/test_accuracy_comparison_props.py), [test_segment_markets.py](../../tests/unit/betting/test_segment_markets.py), [test_odds_readers.py](../../tests/unit/validation/test_odds_readers.py), [test_prop_ground_truth.py](../../tests/unit/validation/test_prop_ground_truth.py)

What really happened, and one record per priced market. A run line is a pair only when
the away spread is the negative of the home spread. Otherwise it is two separate bets
(the run lines scored by shape, SIM-549). Each separate bet is priced from its own price
over the book's margin.

| Name | What it does | Called from |
|---|---|---|
| `_fetch_final_score` / `_fetch_official_grid` | The real final score; the official run grid by inning. | `replay._score_one_game` |
| `_fetch_prop_ground_truth` | The box score's totals when the game has rows, else the event labels' five props, through `props/ground_truth.py`. | `replay._score_one_game` |
| `score_game_accuracy` | The moneyline (through the calibration map), the total and the run line. | `replay._score_one_game` |
| `score_segment_market_accuracy` | The twelve segment and team markets, against the official grid. | `replay._score_one_game` |
| `score_prop_accuracy` | The props on the over side. | `replay._score_one_game` |
| `score_run_line_market` | A run line's records by its shape. | `score_game_accuracy`, `score_segment_market_accuracy` |
| `market_shape_tally` / `warn_market_shapes` | Each run line's shape and each pair's margin; a warning at load time. | `accuracy_comparison.run` |
| `RUN_LINE_SCORING_VERSION` | The report's stamp of this scoring (`sim549.1`). | `accuracy_comparison.run` |

### `validation/accuracy/records.py`

[Source](../../validation/accuracy/records.py) · 257 lines · Tests: [test_accuracy_comparison_markets.py](../../tests/unit/simulation/test_accuracy_comparison_markets.py), [test_segment_markets.py](../../tests/unit/betting/test_segment_markets.py)

| Name | What it does | Called from |
|---|---|---|
| `AccuracyRecord` | One paired observation: the simulator's and the market's probability, the outcome, the prices. | every stage |
| `PROP_VOCAB_MAP` | Each stored prop market's name in the simulator's output (`strikeouts` → `K`). | `grading.py`, `pricing.py` |
| `MARKET_TRUST` / `trust_label` / `TRUST_TIER_ORDER` | Each market's trust tier, which groups the table. | `report.py`, `hypothetical_return.py` |
| `PropGroundTruth` / `BOXSCORE_SCORED_PROPS` / `EVENT_LABEL_SCORED_PROPS` | One game's real totals with their source, and the props each source grades. | `grading.py` |
| `run_line_market_key` | A run-line bet's key: the market for the home bet, `<market>_away` for the away bet. | `grading.py`, `pricing.py` |

### `validation/accuracy/report.py`

[Source](../../validation/accuracy/report.py) · 368 lines · Tests: [test_accuracy_comparison.py](../../tests/unit/validation/test_accuracy_comparison.py), [test_accuracy_minimum_sample.py](../../tests/unit/validation/test_accuracy_minimum_sample.py)

| Name | What it does | Called from |
|---|---|---|
| `aggregate_accuracy_comparison` | One row per market, per trust tier and overall: both Brier scores and log losses, the paired difference with a seeded game-clustered interval, the minimum sample. Pure. | `accuracy_comparison.run` |
| `format_accuracy_comparison` | The text table, grouped by trust tier, with the graded book named. | `accuracy_comparison.run` |

### `validation/accuracy/confidence.py`

[Source](../../validation/accuracy/confidence.py) · 249 lines · Tests: [test_accuracy_minimum_sample.py](../../tests/unit/validation/test_accuracy_minimum_sample.py), [test_accuracy_hypothetical_return.py](../../tests/unit/validation/test_accuracy_hypothetical_return.py)

The minimum sample: the edge floor `betting.pricing.DEFAULT_MIN_EDGE` (0.02), shrunk by
`DETECTION_MARGIN` (1.6), at a two-sided 0.05 level Bonferroni-corrected by the number of
market rows. The spread is clustered by game. A row backed by fewer than ten games
(`MIN_CLUSTERS_FOR_INFERENCE`) reads as undetermined.

| Name | What it does | Called from |
|---|---|---|
| `_bootstrap_paired_diff_ci` | The 95% cluster-bootstrap interval of a mean. | `report.py`, `hypothetical_return.py`, `pair_accuracy.py` |
| `_minimum_observations_clustered` / `_clustered_se` | The minimum sample with the clustering; the cluster-robust standard error. | `report.py`, `hypothetical_return.py`, `pair_accuracy.py` |
| `_bonferroni_alpha` / `_json_safe` | The corrected level; a dict with every non-finite float as `null`. | `report.py`, `hypothetical_return.py` |

### `validation/accuracy/hypothetical_return.py`

[Source](../../validation/accuracy/hypothetical_return.py) · 369 lines · Tests: [test_accuracy_hypothetical_return.py](../../tests/unit/validation/test_accuracy_hypothetical_return.py)

The opt-in dollar-return table (`--report-hypothetical-return`). It selects each record
where the two probabilities differ by at least `--edge-threshold`. For each, it prices a
1-unit bet at the closing price, on the side the simulator favours. It reports the model's
own expected value and the return the bet really made. Its `certified` flag is always
false: it is a diagnostic, not a betting edge.

| Name | What it does | Called from |
|---|---|---|
| `score_hypothetical_return` | The qualifying records as priced, graded bets. | `aggregate_hypothetical_return` |
| `aggregate_hypothetical_return` / `format_hypothetical_return` | The table and its text. | `accuracy_comparison.run` |

### `validation/accuracy/pair_accuracy.py`

[Source](../../validation/accuracy/pair_accuracy.py) · 396 lines · Tests: [test_pair_accuracy.py](../../tests/unit/validation/test_pair_accuracy.py), [test_accuracy_fit_instruments.py](../../tests/unit/validation/test_accuracy_fit_instruments.py), [test_odds_readers.py](../../tests/unit/validation/test_odds_readers.py)

Pairs two accuracy reports of the same games, seeds and bundle: the OFF arm (A) and the
ON arm (B). The buckets are all records, each market type and each market. With a DSN,
the props also split by the starter's real pitch count. Per bucket it reports:

- the records and the games;
- the mean paired Brier and log-loss difference, B minus A (negative means B was more
  accurate), with its game-clustered range;
- the minimum sample at `--floor` (0.0005 Brier);
- each arm's lead over the market.

| Name | What it does | Called from |
|---|---|---|
| `provenance_mismatches` | Every reason two reports must not pair: the bundle, the calibration hash, the seed, the iterations, the game list, the run-line stamp, the graded odds rows. | `main` |
| `pair_records` / `summarize` | One row per record in both reports; the paired read of a bucket. | `main` |

**Exit codes:** 0; 2 on a provenance mismatch without `--force`.

### `validation/accuracy/market_skill.py`

[Source](../../validation/accuracy/market_skill.py) · 629 lines · Tests: [test_market_calibration.py](../../tests/unit/validation/test_market_calibration.py), [test_accuracy_fit_instruments.py](../../tests/unit/validation/test_accuracy_fit_instruments.py), [test_odds_readers.py](../../tests/unit/validation/test_odds_readers.py)

The per-market skill table of one read (the accuracy fit, SIM-548). It merges several
reports of one configuration on disjoint game sets. Per market it prints:

- the records and the games;
- the simulator's and the market's Brier score, and a base forecast that knows only the
  outcome rate;
- the skill: the base minus the model;
- the gap to the line, with a game-clustered range;
- the bias and the spread;
- the AUC: the chance that a real "yes" drew the higher probability;
- the reliability in six bins.

`--compare` adds the composite Z. Z sums each market's paired Brier change in units of its
own standard error, with weights. A negative Z means the compared read is more accurate.

| Name | What it does | Called from |
|---|---|---|
| `load_reports` | Merges reports of one configuration. It refuses a provenance mismatch or overlapping games unless `--force`. | `main`; `weight_fit/designed_experiment.analyze` |
| `market_rows` / `composite` | The table; the composite Z. | `main` |

**Exit codes:** 0; 1 on a refusal.

### `validation/accuracy/calibrate_markets.py`

[Source](../../validation/accuracy/calibrate_markets.py) · 565 lines · Tests: [test_market_calibration.py](../../tests/unit/validation/test_market_calibration.py), [test_accuracy_fit_instruments.py](../../tests/unit/validation/test_accuracy_fit_instruments.py), [test_odds_readers.py](../../tests/unit/validation/test_odds_readers.py)

Fits a per-market calibration map on the `--fit` reports and reads it on the `--check`
reports, which must share no game. The default map is logistic,
`logit(p') = a + b·logit(p)`; `--method isotonic` fits a monotone step map. The map
corrects probabilities, never plays. A map passes only when it improves the check set.
The moneyline fits on the raw home-win share (`sim_prob_raw`). `--write-calibration`
merges the passing maps into a calibration file under `market_calibration`; no app code
reads that key.

| Name | What it does | Called from |
|---|---|---|
| `load_fit_and_check` / `refuse_mixed_odds_rows` | The two record sets; a refusal when the reports graded different odds rows. | `main` |
| `fit_logistic` / `fit_isotonic` / `fit_market` | The two fits; one market's fit and check. An unconverged fit never passes. | `main` |

**Exit codes:** 0; 1 on a refusal.

## `validation/props/`

The prop validation, the win probability's reliability curve and the one prop ground-truth
reader.

### `validation/props/validate_props.py`

[Source](../../validation/props/validate_props.py) · 546 lines · Tests: [test_validate_props.py](../../tests/unit/simulation/test_validate_props.py), [test_calibration_reconciliation.py](../../tests/unit/similarity/test_calibration_reconciliation.py), [test_prop_ground_truth.py](../../tests/unit/validation/test_prop_ground_truth.py), [test_sim_kwargs.py](../../tests/unit/simulation/test_sim_kwargs.py)

Validates the win probabilities and the prop distributions against completed games. Per
Final game it resolves the state and its park factor. It then replays the game
`--iterations` times (100) through the production factory, one game at a time. It pairs
the raw home win probability with the real score. It pairs each prop distribution with the
official box score, or with the event labels for a game with no box rows. It writes the
report and prints the games each source paired. `--write-calibration` writes the fitted
curve into the calibration file, so the next app boot applies it.

| Option | What it does |
|---|---|
| `--seasons` (required), `--max-games`, `--iterations`, `--base-seed` (407), `--bins` (10) | The games and the replays. |
| `--no-props` | The win probability alone: a fast smoke run. |
| `--no-official-boxscore` | Pair every game on the event labels. |
| `--output`, `--write-calibration`, `--calibration-path`, `--duckdb`, `--dsn` | The outputs and the inputs. |
| `--allow-neutral-parks` | Run park-blind: a smoke test only. |

| Name | What it does | Called from |
|---|---|---|
| `_fetch_final_games` | The Final games with their real scores. | `run` |
| `_collect_game_results` | One game's replays. It refuses an unresolved park factor. | `run` |
| `_pair_game_props` | One game's props against the box, else the event labels; returns the source. | `run` |

**Exit codes:** 0, also when no game is found; 2 when the sim DuckDB will not open
without `--allow-neutral-parks`.

Run: `make validate-props FLAGS="--seasons 2024 --iterations 100 --write-calibration"`.
`make calibrate` drops the curve from the calibration file; this tool writes it back.

### `validation/props/prop_validation.py`

[Source](../../validation/props/prop_validation.py) · 820 lines · Tests: [test_validate_props.py](../../tests/unit/simulation/test_validate_props.py), [test_boxscore_reader.py](../../tests/unit/simulation/test_boxscore_reader.py), [test_prop_ground_truth.py](../../tests/unit/validation/test_prop_ground_truth.py)

The scoring of yes/no forecasts and the prop totals. It reuses the log-loss clip and the
bin count of [`backtesting/backtester.py`](#validationbacktestingbacktesterpy), so the two
layers agree.

| Name | What it does | Called from |
|---|---|---|
| `binary_reliability_curve` / `binary_ece` / `binary_brier` / `binary_log_loss` | The metrics of a yes/no forecast. | `build_validation_report`; `binary_brier` and `binary_log_loss` also `accuracy/report.py` |
| `fit_reliability_curve` | The `[[predicted, observed], ...]` anchors the calibration file carries. | `build_validation_report` |
| `validate_prop_over_under` / `pit_values` / `pmf_coverage` | A prop's over/under calibration at a line; the probability integral transform (PIT) of each distribution; the coverage of its central interval. | `build_validation_report` |
| `real_props_from_boxscore_rows` | Real totals of every priced prop from the box score. A player who did not play is absent. | `validate_props._pair_game_props`, `accuracy/grading.py`, `boxscore_audit.py` |
| `real_props_from_pa_events` | Real H, HR, TB, K and BB from the event labels. | the same, less `boxscore_audit.py` |
| `_HIT_EVENTS` / `_WALK_EVENTS` | The hit labels with their total bases; the walk labels, the intentional walk included. The strikeout labels come from `pools.check_pool_labels._STRIKEOUT_EVENTS`. | `real_props_from_pa_events`; `boxscore_audit.py` |
| `BOXSCORE_BATTER_PROPS` / `BOXSCORE_PITCHER_PROPS` / `DERIVABLE_BATTER_PROPS` / `DERIVABLE_PITCHER_PROPS` | The props each source grades: fifteen from the box, five from the labels. | `validate_props.py`, `accuracy/records.py` |
| `PropValidationReport` / `build_validation_report` | The report and its builder. | `validate_props.run` |
| `write_reliability_curve_to_calibration_report` | Writes the curve into an existing calibration file. It returns false on an empty curve or a missing file, and never raises. | `validate_props.run` |

### `validation/props/ground_truth.py`

[Source](../../validation/props/ground_truth.py) · 76 lines · Tests: [test_prop_ground_truth.py](../../tests/unit/validation/test_prop_ground_truth.py), [test_accuracy_comparison_props.py](../../tests/unit/validation/test_accuracy_comparison_props.py)

The one reader of what really happened in a game (SIM-618). The prop validation and the
accuracy comparison both grade on it, and neither keeps a copy. The callers take the box
score when the game has rows, else the event labels.

| Name | What it does | Called from |
|---|---|---|
| `fetch_official_boxscore` | Every `raw.game_player_stats` row of one game, as plain dicts. A missing table reads as empty, with one warning per process. | `validate_props._pair_game_props`, `grading._fetch_prop_ground_truth` |
| `fetch_pa_events` | One `(batter, pitcher, event)` tuple per plate appearance: the `raw.pitches` rows with an event. | the same |
| `GROUND_TRUTH_OFFICIAL` / `GROUND_TRUTH_EVENT_LABEL` | The two source names a report counts games by: `official_boxscore` and `event_label`. | `validate_props.py`, `grading.py`, `replay.py` |

## `validation/weight_fit/`

The designed experiment that fits the weights together (the accuracy fit, SIM-548). The
weights are fitted together, once, when the owner calls the model final (owner ruling
2026-09-16).

### `validation/weight_fit/designed_experiment.py`

[Source](../../validation/weight_fit/designed_experiment.py) · 542 lines · Tests: [test_designed_experiment.py](../../tests/unit/validation/test_designed_experiment.py), [test_accuracy_fit_instruments.py](../../tests/unit/validation/test_accuracy_fit_instruments.py)

The designed experiment on the full simulator. `--factors` names one to six `SIM_*`
weights, each with a production level, a candidate level and an optional mid level. Up to
four factors run the full factorial; five run a half fraction; six run a quarter
fraction. `--baseline-repeats` (3) adds production arms under fresh seeds: the noise
floor. `--centre-arms` (0) adds arms at every mid level: the curvature.

Each arm is one accuracy-comparison run in a child process, with the arm's settings in
its environment. An arm whose report exists is skipped, so the run resumes. The read
covers, per market, the games every arm holds. It gives:

- each factor's main effect;
- one effect per alias group of two-way interactions;
- the curvature and the noise floor;
- the composite Z and the best corner.

| Name | What it does | Called from |
|---|---|---|
| `fractional_factorial` / `build_arms` / `alias_groups` | The design's rows; the arms with their seeds; the interactions that share a column. | `main` |
| `run_arm` | One arm: `python -m validation.accuracy.accuracy_comparison` from the repository root. | `main` |
| `analyze` / `print_analysis` | The read, through `market_skill.load_reports`. | `main` |

**Exit codes:** 0; 1 with a message on a bad design or no report to read.

### `validation/weight_fit/offline_draw_fit.py`

[Source](../../validation/weight_fit/offline_draw_fit.py) · 1,060 lines · Tests: none

The offline joint fit of the pitch draws' weights. It replays the real pitches of sampled
starts (`--starts`, 120) through the production sampler, without playing games. For each
pitch it sets the cutoff to the day before the game. It then reads the jar as a
distribution over the six pitch outcomes. It re-implements no weight. It scores at three
levels:

- per pitch;
- per plate appearance: the count buckets run as a chain to the plate appearance's end;
- per start: the predicted strikeouts against the real ones.

`--holdout-season` scores production and the top settings on another season.

| Name | What it does | Called from |
|---|---|---|
| `TestSet` / `sample_starts` | Whole starts of one season: every pitch, its plate appearance, its start. | `main` |
| `Pass` | One weight setting over the test set. `main` builds one, and `run_settings` runs it per setting. | `main` |
| `pa_level` / `start_level` / `discrimination` | The plate-appearance, start and per-pitcher reads. | `summarize` |
| `build_design` / `run_settings` | The settings to score; the loop with the `.npz` checkpoint. | `main` |

**Exit code:** 0.

### The run scripts

Each script runs inside the app container with the whole checkout mounted, and writes
under `/app/results/sim548/`.

| Script | What it runs |
|---|---|
| [`accuracy_baseline_1000.sh`](../../validation/weight_fit/accuracy_baseline_1000.sh) (30 lines) | The accuracy baseline of production on games 251 to 1,000 of 2024: three 250-game chunks, each its own report. |
| [`accuracy_split_arm.sh`](../../validation/weight_fit/accuracy_split_arm.sh) (25 lines) | The pitch / pitch-result split as one paired arm (the pitcher at power 16 in both draws, the batter at power 8) on 250 games. |
| [`designed_experiment_run.sh`](../../validation/weight_fit/designed_experiment_run.sh) (37 lines) | A four-factor experiment on games 1,001 to 1,250 of 2024, then two arms with the split off. Stop the app first: ten workers need the memory. |

Run one: `MSYS_NO_PATHCONV=1 docker compose run -d --rm -v "$PWD:/app" app sh validation/weight_fit/<name>.sh`.

## `validation/backtesting/`

Two offline harnesses on in-memory data. No live code calls them, and neither reads a
database. The package re-exports nothing.

### `validation/backtesting/backtester.py`

[Source](../../validation/backtesting/backtester.py) · 541 lines · Tests: [test_probabilistic_backtester.py](../../tests/unit/validation/test_probabilistic_backtester.py)

Scores a probability distribution over discrete outcomes against the outcome that
happened. A row's confidence is its largest probability.

| Name | What it does | Called from |
|---|---|---|
| `expected_calibration_error` / `brier_score` / `log_loss` / `reliability_curve` / `evaluate_distributions` | The multi-class metrics. | the test |
| `walk_forward_ablation` | Each held-out season's scores against a league-average baseline. | the test |
| `OUTCOME_PROB_EPS` / `DEFAULT_N_BINS` | The log-loss clip (1e-15) and the bin count (10). | `props/prop_validation.py` |

### `validation/backtesting/recency_walk_forward.py`

[Source](../../validation/backtesting/recency_walk_forward.py) · 334 lines · Tests: [test_recency_walk_forward.py](../../tests/unit/pools/test_recency_walk_forward.py)

Checks whether the pools' `recency_weight` column improves an out-of-sample
k-nearest-neighbour prediction (an average over the k most similar training rows) of a
scalar outcome.

| Name | What it does | Called from |
|---|---|---|
| `walk_forward_folds` | The expanding-window season folds. | `walk_forward_recency_eval`; `backtester.walk_forward_ablation` |
| `recency_weighted_prediction` / `walk_forward_recency_eval` | One prediction; the weighted and unweighted errors (MAE, RMSE) per fold. | the test |

## The data files

| File | What it holds | Written by | Read by |
|---|---|---|---|
| [`balanced_game_set.json`](../../validation/balanced_game_set.json) (356 lines) | The balanced certifying set: the three dates, the worst deviation, the mean park factor, the expectation, the pool totals, the deviations and the 45 games in order. | `python -m validation.balanced_game_set --json-out /app/validation/balanced_game_set.json` | [`scripts/probes/fatigue_probe.py`](../../scripts/probes/fatigue_probe.py), [`manager_probe.py`](../../scripts/probes/manager_probe.py) |
| [`weight_fit/games_2024_chunk2.txt`](../../validation/weight_fit/games_2024_chunk2.txt), [`chunk3`](../../validation/weight_fit/games_2024_chunk3.txt), [`chunk4`](../../validation/weight_fit/games_2024_chunk4.txt) (250 lines each) | Games 251 to 1,000 of 2024 by game key, one key per line. | no tool in the repository | `accuracy_baseline_1000.sh` (`--game-pks-file`) |
| [`weight_fit/games_2024_design.txt`](../../validation/weight_fit/games_2024_design.txt) (250 lines) | Games 1,001 to 1,250 of 2024 by game key. | no tool in the repository | `designed_experiment_run.sh` |

The acceptance lane does not read the JSON file: `tests/acceptance/bands.py` holds the
same 45 games, in the same order, in `BALANCED_GAME_ORDER`.

## Who calls the folder

| Caller | What it uses |
|---|---|
| [Makefile](../../Makefile) | `make validate-props` runs `python -m validation.props.validate_props` in the app container |
| [`scripts/probes/`](../../scripts/probes/) | `sim_stats.resolve_state` and `FACTORY_REF`; `running_game_replay.build_sampler`; the balanced set's JSON ([Scripts](scripts.md#probes)) |
| [`scripts/pitch_pool_rebuild/export.py`](../../scripts/pitch_pool_rebuild/export.py) | Prints the census, the balanced set and the smoke run as the run book's next steps |
| [`tests/acceptance/`](../../tests/acceptance/) | `test_band_arithmetic.py` parses `sim_stats._MLB_2025`; `bands.py` restates it ([Tests](tests.md#the-acceptance-lane)) |
| The unit tests | Import each tool by package name, for example `from validation import sim_stats` ([Tests](tests.md#measurement-tools-validation)) |
