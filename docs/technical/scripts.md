# Scripts

The `scripts/` folder holds the command-line tools that are not a step of the program. They
are the two pool rebuilds, the calibration fit, the repository tools, a per-pitch trace,
the crash probe and four probes. No script serves a user request; the API and the
simulator never import one. Operators and the test lanes run them.

The tools that measure the model live in `validation/`: see
[Measuring the model](validation.md). The loaders live in `ingest/` and `betting/`
([Data ingestion](ingest.md), [Betting](betting.md)). The nightly shell jobs, the backups
and the secrets generator live in `operations/` ([Operations](operations.md)).

| Kind | Files |
|---|---|
| The pool rebuilds | [`rebuild_pitch_pool.py`](#scriptsrebuild_pitch_poolpy-and-scriptspitch_pool_rebuild) with `pitch_pool_rebuild/`; [`rebuild_steal_pool.py`](#scriptsrebuild_steal_poolpy-and-scriptssteal_pool_rebuild) with `steal_pool_rebuild/` |
| The calibration fit | [`fit_calibration.py`](#scriptsfit_calibrationpy) |
| The repository tools | [`export_openapi.py`](#scriptsexport_openapipy), [`check_file_integrity.py`](#scriptscheck_file_integritypy), [`docs_file_index.py`](#scriptsdocs_file_indexpy), [`behaviour_fingerprint.py`](#scriptsbehaviour_fingerprintpy) |
| Debugging | [`trace_game.py`](#scriptstrace_gamepy), [`genexpr_crash_probe.py`](#scriptsgenexpr_crash_probepy) |
| The probes | [`probes/`](#probes): three probes and the offline scan two of them load |

## How it fits together

Every script runs in one of two places:

1. **The `app` container**, through a `make` target or
   `docker compose run --rm -v "$PWD:/app" app python scripts/<name>.py`. Most tools need
   the container's Postgres network and the `/data` volume.
2. **The host**, for the standard-library tools (`check_file_integrity.py`,
   `docs_file_index.py`).

Four rules apply to every script:

- **`scripts/` is baked into the app image.** Compose does not mount it
  ([docker-compose.yml](../../docker-compose.yml) mounts the program folders and
  `validation/`). A script edit reaches the `app` and `jobs` containers only after
  `docker compose build app` (or `jobs`) and a recreate. To run the checkout's copy now,
  mount it: `docker compose run --rm -v "$PWD:/app" app python scripts/<name>.py`. From Git
  Bash, prefix `MSYS_NO_PATHCONV=1`, or Git Bash rewrites `/app/...` into a Windows path.
- **No database password has a default.** A script reads `BASEBALL_DB_DSN` through
  `db.dsn.require_dsn` and stops, naming the variable, when it is missing. The containers
  compose the DSN from `.env`; on the host you set it yourself.
- **Run outputs go to `results/`**, which git and Docker ignore. A small record that a
  document cites goes to `docs/audit/records/`.
- **A test loads a script through [tests/script_loader.py](../../tests/script_loader.py).**
  `load_script(name)` looks in `scripts/` and `scripts/probes/`, and `scripts_on_path()`
  lets a test import a stage package (`pitch_pool_rebuild`, `steal_pool_rebuild`) by name.
  [test_script_flag_names.py](../../tests/unit/test_script_flag_names.py) fails when a file
  of `scripts/` (less `scripts/probes/`) or `validation/` names a `SIM_*` flag that
  `simulation/flags.py` does not register.

---

## The pool rebuilds

Both rebuilds rewrite one pool in DuckDB inside one transaction. Each proves the rebuild
moved only the rows the design says it moves. Each exports that pool alone into the bundle,
and proves the export changed nothing else. Both share one set of exit codes:

| Code | Meaning |
|---|---|
| 0 | Complete. |
| 1 | An unexpected error before the export. The rebuild is undone. |
| 2 | A pre-flight or pool check failed. Nothing was exported. |
| 3 | The DuckDB file is locked. |
| 4 | The export or its round-trip failed. The bundle needs the printed rollback. |

**Watch out:** stop the app first. The export rewrites, in place, the bundle version the
app's workers read. Run from the main checkout with the code mounted (`-v "$PWD:/app"`).

### `scripts/rebuild_pitch_pool.py` and `scripts/pitch_pool_rebuild/`

[Source](../../scripts/rebuild_pitch_pool.py) · 493 lines · Tests: none ([test_pool_label_check.py](../../tests/acceptance/test_pool_label_check.py) runs check d's label check on the live pool)

Rebuilds `sim.pitch_pool` on the foul-tip coding: a two-strike foul tip or foul bunt is
strike three (the foul-tip strike three, SIM-553; builder `sim553.1`). Steps: 0 the
pre-flight, 1 a snapshot of every pitch's class, 2 the rebuild, 3 the checks inside the
transaction, 4–6 the bundle copy, the export and the round-trip. `--check-only` runs the
pre-flight alone. At the end it prints the run book's next steps. Three of them run
measuring tools: `python -m validation.pool_window_census`,
`python -m validation.balanced_game_set` and `python -m validation.sim_stats`.

| Module | What it holds |
|---|---|
| [`pitch_pool_rebuild/preflight.py`](../../scripts/pitch_pool_rebuild/preflight.py) (622 lines) | Step 0: every reason the write must not start, and an information-only drift line for the other pools. |
| [`pitch_pool_rebuild/checks.py`](../../scripts/pitch_pool_rebuild/checks.py) (403 lines) | Step 3: checks a–e inside the transaction (row counts, exactly the expected class moves, no moved foul tip with the got-away flag, the label check), the rollback and the restore. |
| [`pitch_pool_rebuild/export.py`](../../scripts/pitch_pool_rebuild/export.py) (635 lines) | Steps 4–6: the bundle copy, the pitch-pool export, the round-trip, the rollback text and the next steps. |
| [`pitch_pool_rebuild/common.py`](../../scripts/pitch_pool_rebuild/common.py) (205 lines) | The paths, the files of a whole pitch pool, the expected class moves and the exit codes. |
| [`pitch_pool_rebuild/__init__.py`](../../scripts/pitch_pool_rebuild/__init__.py) (8 lines) | The step map. |

### `scripts/rebuild_steal_pool.py` and `scripts/steal_pool_rebuild/`

[Source](../../scripts/rebuild_steal_pool.py) · 459 lines · Tests: [test_steal_pool_rebuild.py](../../tests/unit/test_steal_pool_rebuild.py)

Rebuilds `sim.steal_opportunity_pool` for the running game on the pitch (SIM-554; builder
`sim554.1`). The pool gains the class of the pitch each row rode (`pitch_class`) and the
pickoff rows thrown before any pitch (`is_pickoff_row`). `--apply-migration` applies
DuckDB migration 0031 inside the rebuild's own transaction, after the snapshot, so a
failed check rolls the columns back with the rows. Never apply 0031 as a separate step.

| Module | What it holds |
|---|---|
| [`steal_pool_rebuild/preflight.py`](../../scripts/steal_pool_rebuild/preflight.py) (206 lines) | Step 0: the builder version, the migration, the window's pitch pool, the build watermark, a whole bundle pool. |
| [`steal_pool_rebuild/pickoffs.py`](../../scripts/steal_pool_rebuild/pickoffs.py) (145 lines) | Step 1: the snapshot, and the pickoff rows counted from the play records, never from the builder's SQL. |
| [`steal_pool_rebuild/migration.py`](../../scripts/steal_pool_rebuild/migration.py) (38 lines) | DuckDB migration 0031, applied inside step 2. |
| [`steal_pool_rebuild/checks.py`](../../scripts/steal_pool_rebuild/checks.py) (403 lines) | Step 3: checks a–h inside the transaction, and the rollback. |
| [`steal_pool_rebuild/bundle.py`](../../scripts/steal_pool_rebuild/bundle.py) (230 lines) | Step 4: whether the bundle's steal pool is whole, the rollback copy and the hashes that prove the export touched nothing else. |
| [`steal_pool_rebuild/export.py`](../../scripts/steal_pool_rebuild/export.py) (350 lines) | Steps 5–7: the export, the round-trip, the steal band centres and the rollback text. |
| [`steal_pool_rebuild/common.py`](../../scripts/steal_pool_rebuild/common.py) (141 lines) | The paths, the files of a whole steal pool, the labels and the exit codes. |
| [`steal_pool_rebuild/__init__.py`](../../scripts/steal_pool_rebuild/__init__.py) (9 lines) | The step map. |

---

## The calibration fit

### `similarity/fit_constants/run_fit.py`

[Source](../../similarity/fit_constants/run_fit.py) · 296 lines · Tests: none

Fits the `CalibrationReport` over the DuckDB profiles and writes it to `--output`
(`CALIBRATION_REPORT_PATH`, else `/data/calibration.json`). The app loads that file at
boot. It applies the per-engine bandwidths to every similarity engine that exposes
`apply_calibration`, and derives the win-probability map from any reliability curve the
file holds. `SimilarityCalibrator.calibrate_from_population` fits the batter, pitcher,
fielder and baserunner engines and the bandwidths of the catcher, steal-runner,
pitcher-steal and manager engines. The pitcher arsenal anchor samples same-hand W₂
distances (the Wasserstein-2 distance between two pitchers' pitch-mix models) from the
built pitcher engine (`--arsenal-sample`, 40,000 pairs). `--no-arsenal`, or a failed
sample, keeps the 4.10 default. `--validate` builds the batter engine alone. It logs the
engine's mean per-query median similarity against the 0.50 target. A build error skips
the check with a warning.

Run: `make calibrate`, after the profile computor.

**Watch out:** the script writes the whole file, so it drops the win-probability
reliability curve. Write the curve back with
`python -m validation.props.validate_props --write-calibration`, or with
`write_reliability_curve_to_calibration_report` from `/data/prop_validation.json`
([Measuring the model](validation.md#validationpropsprop_validationpy)), or the app boots
uncalibrated.

---

## Debugging

### `scripts/trace_game.py`

[Source](../../scripts/trace_game.py) · 183 lines · Tests: [test_no_pitch_readers.py](../../tests/unit/test_no_pitch_readers.py)

Runs one game through the production loop and writes a CSV with one row per pitch: the
state before, the box totals before, the pitch and its resolution, the state after and the
totals after. A no-pitch pickoff for the third out is a row with
`pitch_outcome = no_pitch`. Use it to find where a hit goes unrecorded or a run is
over-credited.

Run: `python scripts/trace_game.py 744980 --seed 42 > trace.csv` in the app container (the
summary goes to stderr).

### `scripts/genexpr_crash_probe.py`

[Source](../../scripts/genexpr_crash_probe.py) · 434 lines · Tests: none

The probe for the stochastic interpreter crash (the SIM-445 crash class). It reruns the
workload that crashed, in generator-expression and list-comprehension forms, with and
without the live engine. Run it on the day the crash recurs: when the old shapes crash and
the new ones pass, the shape matters; when both crash, it does not.

---

## Repository tools

The secrets generator and the restore drill live in `operations/`; see
[Operations](operations.md).

### `scripts/export_openapi.py`

[Source](../../scripts/export_openapi.py) · 45 lines · Tests: [test_openapi_snapshot.py](../../tests/unit/test_openapi_snapshot.py)

Writes the FastAPI schema to `frontend/openapi.json`, indented with sorted keys.
`npm run gen:api` then generates the frontend's TypeScript types from it. Run it whenever
the API contract changes, in the app image with the checkout mounted, never on the host:
the host's Pydantic drops `additionalProperties: true`.

Run: `docker compose run --rm -v "$PWD:/app" app python scripts/export_openapi.py`, then
`cd frontend && npm run gen:api`, and commit both files.

### `scripts/check_file_integrity.py`

[Source](../../scripts/check_file_integrity.py) · 176 lines · Tests: [test_check_file_integrity.py](../../tests/unit/test_check_file_integrity.py)

Catches a `.py` file that a file bridge truncated or filled with NUL bytes: it flags any
file with a NUL byte or one that `ast.parse` rejects, and exits 1 on an offender. With
paths it checks those; with none it walks the repository. Standard library only. The
pre-commit hook (`.pre-commit-config.yaml`) and the CI `file-integrity` job run it.

### `scripts/behaviour_fingerprint.py`

[Source](../../scripts/behaviour_fingerprint.py) · 546 lines · Tests: none

Proves a refactor leaves the simulator's output unchanged. It runs seeded games and writes
one SHA-256 hash per game (the play stream, the box score, the linescore) to a JSON record;
equal records before and after a change mean the change is behaviour-neutral. Modes:
`nodb` (the no-database factory over the in-memory bundle), `synthetic` (the production
factory with the code defaults and with the compose flags), `production` (a real bundle
and the 45 balanced games; pass a copy of one bundle version and `--kwargs-cache`),
`bundle` (hash every array of a built bundle) and `compare` (exit 1 on any difference). The
record compares two commits on one day; it is not a golden file.

### `scripts/docs_file_index.py`

[Source](../../scripts/docs_file_index.py) · 847 lines · Tests: [test_docs_file_index.py](../../tests/unit/test_docs_file_index.py)

Writes [file-index.md](file-index.md): every tracked source and config file, grouped by the
stage of the [code review path](code-review-path.md) that reads it, with its size, the
first sentence of its docstring or header comment, and the test files that import it.
`--check` exits 1 when the page is stale; the unit test does the same check. It needs
`git` and the standard library only.

Run on the host: `python scripts/docs_file_index.py` after you add, move or remove a file,
or change a file's first docstring sentence.

---

## Probes

`scripts/probes/` holds four files: three probes, and the offline scan that two of them
load. Each probe is an instrument for one decision. The docstring at the top of each file
gives its usage and the command that runs the probe in the app container. The two in-loop
probes import `resolve_state` and `FACTORY_REF` from `validation/sim_stats.py`, and read
the balanced set from `validation/balanced_game_set.json`. The steal-weight probe imports
the running-game replay (`validation/running_game_replay.py`).

| Probe | What it does | Tests |
|---|---|---|
| [`fatigue_kernel_scan.py`](../../scripts/probes/fatigue_kernel_scan.py) (748 lines) | The offline scan of the pitcher-fatigue kernel at a ladder of bandwidths, from the pool alone (the fatigue fit, SIM-518). | [test_fatigue_kernel_scan.py](../../tests/unit/test_fatigue_kernel_scan.py) |
| [`fatigue_probe.py`](../../scripts/probes/fatigue_probe.py) (587 lines) | The in-loop fatigue probe: one bandwidth arm per process on the balanced set; `report` pairs the arms. | via [test_odds_readers.py](../../tests/unit/test_odds_readers.py) |
| [`manager_probe.py`](../../scripts/probes/manager_probe.py) (920 lines) | The manager probe: one pitching-change arm per process; reads pitchers per game, the starter's pitches at the pull, the change rate by manager tier and the entering arm's rest (SIM-427). | via [test_odds_readers.py](../../tests/unit/test_odds_readers.py) |
| [`steal_weight_volume_probe.py`](../../scripts/probes/steal_weight_volume_probe.py) (1,164 lines) | Why the steal draw's look-alike weights lower the steal attempts, and which balance weight restores them (the steal-weight volume finding, SIM-556). | [test_steal_weight_volume_probe.py](../../tests/unit/test_steal_weight_volume_probe.py) |
