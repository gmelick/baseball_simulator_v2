# `similarity/` laid out by step, as functions: the proofs (SIM-647, part 5)

The record behind part 5 of the code layout plan
(`docs/audit/2026-11-23-sim647-code-layout-plan.md`, section 10.5 item 7). `similarity/` now
follows its steps: the engines score (`engines/`, one file per engine and three shared
pieces), the bundle build writes the score matrices (`build_actor_scores.py`,
`check_concentration.py`, and `build_pitcher_scores.py` from part 3b), `make calibrate` fits
the constants (`fit_constants/`), and `check_scores.py` checks an engine by hand. The branch
is `sim647-part5-similarity-by-step`, stacked on part 4. It is not merged.

## What moved

- **The engines** lose the `_similarity` suffix: `similarity/engines/pitcher.py`, `batter.py`,
  `fielder.py` and the rest. `rbf_kernel.py` is `kernel.py`.
- **The score matrices:** `build_score_tables.py` splits into `build_actor_scores.py` (the
  eight actor matrices) and `check_concentration.py` (the own-staff check).
- **The fit:** `similarity_calibration.py`, `scripts/fit_calibration.py` and the
  `calibration/` package become `fit_constants/`: `run_fit.py` (the command), `fit_shared.py`
  (the shared fitting), one file per engine and `write_report.py` (`CalibrationReport`).
  `make calibrate` runs `python -m similarity.fit_constants.run_fit`.
- **The check by hand:** `similarity_diagnostics.py` is `check_scores.py`.
  `python -m similarity.check_scores <engine>` replaces nine engine `__main__` blocks.

## Step A: the move

The piece comparison, old tree (d2f9b58) against new, docstrings removed: 1,065 old pieces,
1,061 identical in their new file. The 4 others: `_RELIABILITY_BLOCKS` names the new modules;
the `_REPO_ROOT` and `sys.path` insert of the old script are gone; the stale `__main__` of the
calibrator is gone.

## Step B: the classes become functions

- `kernel.py` holds the record `Kernel`, the kernel functions and one copy of the
  normalizers' z-score helpers. `arsenal_distance.py` holds the W₂ distance functions (the
  Wasserstein-2 distance between two pitchers' pitch-mix models).
- The eight `<X>Partition` classes each became a record, `build_partition` and
  `score_partition`.
- The calibrator class and its eight mixins became `fit_<engine>_constants` and
  `fit_all_engines`.

Method against function, under the conversion rules: 335 methods, 326 identical; 9 differ
only by an inlined temporary, a renamed helper argument (`_norm` is `zscore`) or a new name.
The 7 nested fit helpers are identical to their one copy. 13 old pieces are gone by design (8
table constructors, 3 kernel constructors, a call-time import of the cache, the calibrator's
`__init__`). The 220 module constants are unchanged.

## The behaviour

Synthetic profiles, old code against new, 8 engines: full queries, the top 7, about 300 pair
scores per engine, the normalizers, after a full and after a partial calibration report.

| Run | Values compared | Differences |
|---|---:|---:|
| Seed 20261208, after Step B | 2,634,098 | 0 |
| Seed 20261208, after Step C | 2,634,098 | 0 |
| Three more seeds | 2,401,777 / 2,413,305 / 2,442,317 | 0 |
| Negative control (one weight changed) | — | 395,546 |

The arsenal cache filled through a pool of two workers equals the serial fill (1,731 pairs),
old and new. The calibration fit on a synthetic DuckDB file with the real schema (2,143
profile rows): the old `calibrate_from_population` against the new `fit_all_engines`, 60 report
fields, 0 differences (34 bandwidths and priors, 18 weight arrays). The comment commits change
no code: 16 files, then 1, syntax trees equal with docstrings removed.

**The real-data checks did not run** (Docker down). They compare the old and the new code on
the frozen DuckDB copy (`/data/sim647_bytecheck/old.duckdb`): an engine digest, the eight actor
matrices and the first 300 rows of the pitcher matrix, and the fit. They write only into
`/data/sim647_part5/`. The new side is the part 5 worktree, which now holds parts 3b and 4 as
well. From Git Bash, once Docker runs:

    bash /c/Users/grego/Documents/baseball_simulator_v2/.claude/worktrees/sim647-part5/results/part5/real/run_real.sh prep digest matrices calibrate compare

## The stack

Part 5 was rebased onto part 4 (7654401). The conflicts were import lines and the review
path's list of files; each kept both sides' edits. A check of every line parts 3b and 4 added
to a file part 5 also changed found none missing outside the generated file index and the
similarity page, which part 5 rewrote and which this record's commit repoints.

## The checks

ruff, the format check and mypy pass on the stack. The builder's host lanes, before the
rebase: the old tree 5,990 passed and 79 skipped, the branch 6,029 passed and 75 skipped; the
failures are the same in both (3 host-only tests and 7 files that need `sqlglot`). The new
tests: `test_similarity_kernel.py` (23) and `test_fit_all_engines.py` (3).

## What changed on purpose

- **The command:** `make calibrate` runs `python -m similarity.fit_constants.run_fit`.
- **The engines' `__main__` blocks are gone;** `python -m similarity.check_scores <engine>`
  covers seven engines. The engines no longer import the check.
- **Names:** `_POT_AVAILABLE` and `ot` live in `engines/arsenal_distance.py`; the arsenal cache
  imports the distance at the top; the table fields lose the underscore (`_eb_alphas` is
  `eb_alphas`); `Kernel` is a frozen record (its sigma, gamma and weights are the same);
  `_FIELDER_POSITION_NAMES` is `FIELDER_POSITION_NAMES`.
- **Deleted, with no reader:** five sample minimums (`MIN_BATTER_PA` and
  `MIN_PITCHER_PITCHES` among them). Kept: `MIN_STEAL_ATTEMPTS` and `MIN_BASERUNNER_EVENTS`
  (a comment in `profiles/constants.py` names them) and `MIN_FIELDER_BATTED_BALLS` (tests read
  it).
- **Logger names are unchanged** (`similarity_calibration`, `similarity_diagnostics`,
  `fit_calibration`), so log searches keep working.
- `pyproject.toml`'s coverage omit list names `similarity/fit_constants/*` and
  `similarity/check_scores.py`.

**Watch out:** the batter, pitcher, fielder and advancement-runner fits raise on an absent
table; the catcher, steal-runner, pitcher-steal and manager fits skip one.

No computed number and no flag default changed.
