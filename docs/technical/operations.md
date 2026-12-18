# Operations

The `operations/` folder keeps the stack running. It holds the nightly shell jobs and
their wrappers, the backups of the three data stores with their off-site copy, and the
secrets generator. No file here serves a user request; the API imports only
`operations.backup.report_status`, for its backup-age gauges. The scheduler, the `make`
targets and the operator run the rest.

| Part | Folder |
|---|---|
| The nightly shell jobs and their wrappers | [`operations/jobs/`](../../operations/jobs/) |
| The backups, the off-site copy and the restore drill | [`operations/backup/`](../../operations/backup/) |
| The two Postgres backup scripts the `db` container runs | [`operations/backup/postgres/`](../../operations/backup/postgres/) |
| The secrets generator | [`operations/gen_secrets.py`](../../operations/gen_secrets.py) |

The run book (how to run, check and recover each job) is the operator's manual,
[WORKFLOW.md](../../WORKFLOW.md). The code the jobs call is on
[Player profiles](profiles.md), [Play pools](pools.md), [The bundle](bundle.md) and
[Data ingestion](ingest.md).

## The backup steps, and the file of each

Three backup jobs run every night, and each runs the same eight steps. The two Python
jobs share one file per step: each step file holds both jobs' version side by side. The
Postgres backup is one shell script, because the `db` container has no Python; the last
column names the part of the script that runs each step. A name in parentheses is the
function of the step.

| Step | The data backup, 10:00 UTC | The off-site copy, 10:30 UTC | The Postgres backup, 10:00 UTC |
|---|---|---|---|
| The run: the recipe and the command | [`duckdb_bundle_backup.py`](#operationsbackupduckdb_bundle_backuppy) (`run_backup`) | [`copy_offsite.py`](#operationsbackupcopy_offsitepy) (`run_copy`, `mirror_store`) | [`pg_backup.sh`](#operationsbackuppostgres) |
| 1. Refuse before any write | [`check_roots.py`](#operationsbackupcheck_rootspy) (`check_backup_root`, `free_space_for_set`) | `check_roots.py` (`check_offsite_roots`, `free_space_for_copies`) | the root check (1) and the free-space guard (3) |
| 2. Wait until no job writes what the job reads | [`wait_for_quiet.py`](#operationsbackupwait_for_quietpy) (`wait_for_marks`) | `wait_for_quiet.py` (`take_lock`, `wait_until_quiet`) | the lock folder (1b) |
| 3. Find the complete sets and the work to do | [`find_sets.py`](#operationsbackupfind_setspy) (`complete_sets`, `recent_sets`) | `find_sets.py` (`plan_store`, `is_mirrored`) | the set lister (`complete_sets`, `broken_sets`) |
| 4. Copy | [`copy_stores.py`](#operationsbackupcopy_storespy) (`backup_duckdb`, `backup_bundle`) | [`copy_to_offsite.py`](#operationsbackupcopy_to_offsitepy) (`copy_set`) | `pg_dump` (4) |
| 5. Check the copy | [`verify_set.py`](#operationsbackupverify_setpy) (`count_copy`, `check_hashes`) | `verify_set.py` (`check_source`, `file_matches`); `copy_set` reads each copy back | `pg_restore --list` (4) |
| 6. Seal: the manifest last | [`seal_set.py`](#operationsbackupseal_setpy) (`seal_set`) | `seal_set.py` (`write_manifest`) | the manifest (5) |
| 7. Prune: dead folders first, old sets last | [`prune_sets.py`](#operationsbackupprune_setspy) (`clear_partials`, `prune_sets`) | `prune_sets.py` (`clean_dead_folders`, `prune_offsite`) | the dead partial sets (2) and the retention (6) |
| 8. Report each store's newest set | [`report_status.py`](#operationsbackupreport_statuspy) (`print_local_status`) | `report_status.py` (`print_offsite_status`) | none: the data backup's `--status` lists it |
| Repair: put a set back | [`restore_set.py`](#operationsbackuprestore_setpy) (`restore_duckdb`, `restore_bundle`) | none: the restore drill reads the off-site copy in place | [`pg_restore.sh`](#operationsbackuppostgres) |

[`common.py`](#operationsbackupcommonpy) holds what both Python jobs share. The restore
drill, [`backup_drill.py`](#operationsbackupbackup_drillpy), and its schedule,
[`schedule_drill.py`](#operationsbackupschedule_drillpy), stay whole: they run on the
Windows host and import nothing from the package.

## The terms

| Term | Meaning |
|---|---|
| **Store** | One of the three things backed up: `postgres` (the statistics database), `duckdb` (the analytics file and the small `/data` files) and `bundle` (the engine-artifact bundle). |
| **Set** | One backup of one store: a folder named by the run's UTC start time, `%Y%m%dT%H%M%SZ` (the set id). |
| **Manifest** | `manifest.json` in a set: the list of its files with their sizes and sha256 hashes. The writer writes it last. |
| **Complete set** | A set whose manifest reads as one JSON object. |
| **Broken set** | A set whose manifest exists but does not read. No lister counts it, and no prune deletes it; the run logs its name for a person to check. |
| **Partial set** | A `<set id>.partial` folder: a set in progress, or one a dead run left. |
| **Running mark** | `/data/ingest_marks/<job>.running`, which `with_mark.sh` writes while a job runs. It holds the start time; a mark over six hours old is stale. |
| **Copy lock** | `offsite-copy.lock` in the mark folder: one off-site copy run at a time. |
| **Wanted sets** | The newest `keep` complete local sets of a store, which the off-site copy must hold. |
| **Mirrored** | An off-site set whose manifest equals the local one byte for byte, with every listed file at its size. |
| **Dead folder** | An off-site folder no wanted set needs, that is partial or has no manifest that reads. |
| **Restore drill** | A monthly proof that a set restores, in a scratch cluster that never touches the live database. |

## How it fits together

**Where each file runs.**

1. **The `jobs` container.** The scheduler, Ofelia (a cron for Docker containers), runs
   the shell jobs and the two Python backup jobs there as `appuser`. Its jobs live in
   [`deploy/ofelia/config.ini`](../../deploy/ofelia/config.ini).
2. **The `app` container.** The nightly odds pass runs there, because only `app` reads the
   vendor key from `.env`. `make ingest-catch-up` also starts a fresh `app` container.
   The API's backup-age gauges read `report_status.py` there.
3. **The `db` container.** The Postgres backup and restore scripts run there as the
   `postgres` OS user. Compose mounts `operations/backup/postgres/` at
   `/opt/baseball/backup`.
4. **The host.** The restore drill, its schedule script and the secrets generator run
   with the Windows `py` launcher. All three use the standard library only. Two Windows
   scheduled tasks (Task Scheduler, folder `\baseball-sim\`) run the drill once a
   month; `schedule_drill.py` registers them.

**The mount.** [docker-compose.yml](../../docker-compose.yml) mounts `./operations` at
`/app/operations` in the `app`, `live` and `jobs` services. An edit to a job or a backup
module reaches those containers without an image rebuild. A scheduled job runs the
mounted copy at its next start.

**The nightly order (UTC).** Ofelia has no job dependencies, so the jobs order themselves
through marks. Every scheduled job in `jobs` runs inside `with_mark.sh`. That wrapper
writes `/data/ingest_marks/<job>.running` while the job runs, and `<job>.last` when it
ends. `with_retry.sh` reruns a job after a crash; the rebuild reruns each of its two steps
by its own rule.

1. **07:00** — `nightly-finals` runs `python -m ingest.games.load_games`: every Final game
   of last season and this season that is not loaded yet, into Postgres. A night with no
   new game loads nothing ([Data ingestion](ingest.md)).
2. **07:30** — two loads at the same time. `nightly-savant` runs
   `python -m ingest.savant.load_nightly`: the Savant pitch tracking, the season boards and
   the sprint speeds that Postgres lacks. `nightly-bullpen` runs
   `python -m ingest.bullpens.load_bullpen_availability --missing`: the pitchers each team
   could use, for each game with no such rows. Both run all year. In the offseason they
   find nothing to load.
3. **08:00** — `nightly-rebuild` runs `nightly_rebuild.sh`. It waits for the three loads
   (`wait_for_ingest.sh`), rebuilds the current season's profiles and pools, then builds
   and publishes a new engine-artifact bundle. The app sees the new bundle and restarts
   itself. A failed bundle build runs once more.
4. **10:00** — the backups. `nightly-backup-postgres` runs
   `operations/backup/postgres/pg_backup.sh` in the `db` container. `nightly-backup-data`
   runs `python -m operations.backup.duckdb_bundle_backup` in `jobs`; it waits while the
   rebuild or the finals load runs.
5. **10:30** — `nightly-backup-offsite` runs `python -m operations.backup.copy_offsite`. It
   waits for both backups, then copies the newest complete sets into the OneDrive folder.
   `nightly-closing-lines` runs `nightly_closing_lines.sh` in the `app` container.

**The backup sets.** The sets land in `/backups`, the host folder `BACKUP_DIR`: one
folder per store, and `drills/` for the restore drill's reports. The off-site copies land
in `/offsite`, the host folder `OFFSITE_BACKUP_DIR` (a OneDrive folder). The status, the
pruning and the restore skip a broken set, and pruning never deletes it. The off-site
copy deletes a broken copy of its own as dead, because the local set is the truth.

**The `make` targets.**

| Target | What it runs |
|---|---|
| `make ingest-catch-up` | `python -m ingest.games.load_games` in a fresh `app` container, inside `with_mark.sh nightly-finals` and `with_retry.sh 6`. `SEASONS="2023 2024"` names other seasons |
| `make backup` | `pg_backup.sh` in `db`, then `duckdb_bundle_backup --new-set` in `jobs` inside `with_mark.sh nightly-backup` |
| `make backup-offsite` | `copy_offsite` in `jobs`, inside `with_mark.sh nightly-backup-offsite`; it refuses while another copy's mark is under 6 hours old |
| `make backup-status` | `duckdb_bundle_backup --status` and `copy_offsite --status` in `jobs` |
| `make backup-drill` | `backup_drill.py` on the host (`SET=<ts>` picks a set; `OFFSITE=1` restores from the off-site copy) |
| `make backup-drill-schedule` | `schedule_drill.py` on the host: registers the two monthly drill tasks (`REMOVE=1` deletes them). Run it from the main checkout |
| `make restore-postgres SET=<ts>` | `pg_restore.sh` in `db` |
| `make gen-secrets` | `gen_secrets.py --append .env` on the host |

Run `make backup`, `make backup-offsite` and `make backup-status` from cmd.exe. Git Bash
rewrites the container paths in their `docker compose exec` lines.

---

## The nightly shell jobs and their wrappers

All of these are POSIX `sh` scripts that run in the Debian app image. Each job stops at
once without `BASEBALL_DB_DSN`. [test_shell_dsn_guards.py](../../tests/unit/operations/test_shell_dsn_guards.py)
and [test_no_default_password.py](../../tests/unit/test_no_default_password.py) hold that rule.

The three loads have no script of their own. The scheduler runs each loader's command
inside the two wrappers:
`with_mark.sh nightly-finals with_retry.sh 6 python -m ingest.games.load_games`, and the
same for `nightly-savant` and `nightly-bullpen`. Each command stops at once without
`BASEBALL_DB_DSN` too. [Data ingestion](ingest.md) describes them.
[test_load_games_sweep.py](../../tests/unit/ingest/test_load_games_sweep.py) and
[test_load_schedule.py](../../tests/unit/operations/test_load_schedule.py) hold the wiring.

### `operations/jobs/nightly_rebuild.sh`

[Source](../../operations/jobs/nightly_rebuild.sh) · 76 lines · Tests: [test_nightly_rebuild.py](../../tests/unit/operations/test_nightly_rebuild.py), [test_ingest_wait.py](../../tests/unit/operations/test_ingest_wait.py), [test_backup_schedule.py](../../tests/unit/operations/test_backup_schedule.py), [test_shell_dsn_guards.py](../../tests/unit/operations/test_shell_dsn_guards.py)

Rebuilds the current season's profiles and the engine-artifact bundle, in three steps:

1. `wait_for_ingest.sh`.
2. `python -m profiles.build_profiles --seasons <year>`, inside `with_retry.sh 3`: it runs
   again only after a crash.
3. `python -m bundle.build_bundle --what all`: it runs once more after any failure.

The profile step writes DuckDB and needs its write lock; the bundle step opens it
read-only. The app holds no handle on that file, so the job runs beside the app. The
bundle step publishes a new bundle version, and the app restarts itself on the new
version (`api/app/bundle_watch.py`).

**The second bundle build (SIM-709).** The image's random memory fault can surface as an
ordinary exception with exit 1 (CLAUDE.md §2a), which `with_retry.sh` does not read as a
crash. So the script runs a failed bundle build once more, 30 seconds later
(`RETRY_SLEEP_S`), whatever its exit code. A real bug fails twice, and the job exits with
the second code. The profile step never runs again for a bundle failure.

A second build must not outlast the data backup, which waits 2 hours for this job and then
skips the DuckDB copy. The longest of nine published builds took 96 minutes. So the second
build starts only until the backup has waited 20 minutes (`REBUILD_RETRY_LIMIT_S`, 1200):
10:20 UTC on a normal night. The script reads that wait from the `nightly-backup.running`
mark, so the limit also holds when the laptop wakes late and the jobs start together.
Before the backup starts, there is always time. A second build can publish during the
10:30 closing pass; the app's restart then stops that pass, and the next night loads the
games it missed.

Run: the scheduler at 08:00 UTC, through `with_mark.sh nightly-rebuild`. The scheduler puts no `with_retry.sh` around the script, because that would multiply the tries. By hand: `docker compose run --rm app sh /app/operations/jobs/nightly_rebuild.sh`.

### `operations/jobs/nightly_closing_lines.sh`

[Source](../../operations/jobs/nightly_closing_lines.sh) · 38 lines · Tests: [test_odds_closing_rows.py](../../tests/unit/betting/test_odds_closing_rows.py), [test_shell_dsn_guards.py](../../tests/unit/operations/test_shell_dsn_guards.py)

The nightly odds pass. It runs the historical odds loader over last season and this one:
`python -m betting.historical_loader --seasons <last year> <this year>`. The loader picks
only the Final games missing an opening or a closing row, and tries each game on two
nights at most, so a loaded game costs nothing.
The live service stores each game's closing line at first pitch, but no opening line, and
it misses every game while it is down. This pass fills both gaps. BettingPros returns
each market's opener with every offer, so an opening line can be loaded at any time.
Without `ODDS_API_KEY`, the script exits 1 before it loads anything.

Run: the scheduler at 10:30 UTC, inside the running `app` container (`sh /app/operations/jobs/nightly_closing_lines.sh`). The `app` container reads `ODDS_API_KEY` from `.env`. The loader is on [the betting page](betting.md#bettinghistorical_loaderpy).

### `operations/jobs/with_retry.sh`

[Source](../../operations/jobs/with_retry.sh) · 56 lines · Tests: [test_retry_wrapper.py](../../tests/unit/operations/test_retry_wrapper.py), [test_backup_schedule.py](../../tests/unit/operations/test_backup_schedule.py)

`with_retry.sh <max_attempts> <command...>` runs the command again after a crash, up to
`max_attempts` times, 30 seconds apart (`RETRY_SLEEP_S`). A crash is exit 139 (a
segmentation fault) or output that holds "Fatal Python error". That is the stochastic
interpreter crash of the app image (the SIM-445 crash class, CLAUDE.md §2a). Any other
non-zero exit stops the wrapper at once with that code. The loaders are idempotent per
game, so a rerun resumes where the crash stopped. The wrapper cannot see a memory fault
that surfaces as an ordinary exception; `nightly_rebuild.sh` has its own rule for that.

### `operations/jobs/with_mark.sh`

[Source](../../operations/jobs/with_mark.sh) · 42 lines · Tests: [test_ingest_wait.py](../../tests/unit/operations/test_ingest_wait.py), [test_backup_schedule.py](../../tests/unit/operations/test_backup_schedule.py)

`with_mark.sh <name> <command...>` writes `$INGEST_MARK_DIR/<name>.running` (default
`/data/ingest_marks`) with the start time. It runs the command, then removes the mark and
writes `<name>.last` as one line: the UTC date, the exit code and the UTC timestamp. The
mark spans every attempt of a `with_retry.sh` inside it. When the folder cannot be
written, the command still runs, unmarked.

### `operations/jobs/wait_for_ingest.sh`

[Source](../../operations/jobs/wait_for_ingest.sh) · 70 lines · Tests: [test_ingest_wait.py](../../tests/unit/operations/test_ingest_wait.py), [test_load_schedule.py](../../tests/unit/operations/test_load_schedule.py)

The rebuild's first step. It makes sure the finals load ran today before the rebuild
reads Postgres. It waits `INGEST_GRACE_S` (60 s), so a job fired in the same second can
write its mark. Then it waits while a fresh mark of `nightly-finals`, `nightly-savant` or
`nightly-bullpen` exists: at most `INGEST_WAIT_S` (2 hours), and a mark older than 6 hours
is stale. It never starts the Savant or the bullpen load: what they missed waits for the
next night. After the 2 hours it stops the wait; a finals load that still runs is left
alone. When
`nightly-finals.last` shows today, the rebuild goes on. When it does not, the script runs
the finals load first, with the scheduler's command (`INGEST_FINALS_CMD` overrides it).
It never fails the rebuild.

---

## The backups

### `operations/backup/__init__.py`

[Source](../../operations/backup/__init__.py) · 25 lines · Tests: none

The package docstring: the step files, the two run files, which files the API and the
off-site copy import, and why `postgres/` is a folder of its own (it is the only part the
`db` container mounts).

### `operations/backup/common.py`

[Source](../../operations/backup/common.py) · 165 lines · Tests: [test_backup_common.py](../../tests/unit/operations/test_backup_common.py), [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py)

What both Python jobs share. Pure standard library: the off-site copy and the API import
it.

| Name | What it is | Used by |
|---|---|---|
| `STORES`, `MANIFEST`, `MANIFEST_TMP`, `PARTIAL_SUFFIX`, `SET_ID_FORMAT` | The layout of a backup root: the three stores in report order, the manifest's name and its temporary name, the suffix of a set in progress, the format of a set id. | the step files |
| `DUCKDB_COPY`, `WAL_SUFFIX` | The DuckDB copy's name inside a set, and the suffix DuckDB gives its WAL (its write-ahead log). | `copy_stores`, `verify_set`, `restore_set` |
| `DATA_DEFAULTS`, `OFFSITE_DEFAULTS` | Each job's default times in seconds; each one has a command-line flag. | the run files, `wait_for_quiet`, `copy_stores` |
| `BackupError`, `OffsiteError` | A failed store of the data backup or of the off-site copy; the message says why. | the step files, the run files |
| `Clock`, `Sleep` | The types of the clock and the sleep the waits take. The tests pass fakes of both. | the waits |
| `log_data`, `log_offsite` | One log line, stamped `[backup-data <UTC time>]` or `[backup-offsite <UTC time>]`. | the step files |
| `root_path`, `env_float` | A root from its flag, else its variable, else its default; a number from a variable. | the run files |
| `sha256_file`, `fsync_fd`, `fsync_path` | A file's hash in 8 MiB reads; flush a file or a folder to the disk (a file system that cannot flush does not stop a backup). | the copy, check and seal steps |
| `copy_file_synced` | Copies one file with `shutil.copyfile` and flushes it. The data backup and its restore use it; the off-site copy has its own routine (see the watch-out below). | `copy_stores`, `restore_set` |
| `unlink_quiet`, `iso_utc`, `human_bytes`, `GIB`, `CHUNK` | Small helpers: delete a file and ignore an error; a UTC stamp; a size as text; one GiB; the read size. | the step files |

### `operations/backup/check_roots.py`

[Source](../../operations/backup/check_roots.py) · 121 lines · Tests: [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py), [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py)

Step 1: refuse before any write. A refusal exits 2.

| Function | What it does | Called from |
|---|---|---|
| `check_backup_root` | The data backup: the backup root must exist and be writable. | `run_backup` |
| `free_space_for_set` | The data backup: needs max(`BACKUP_MIN_FREE_GB` 10 GiB, `BACKUP_FREE_FACTOR` 1.5 × the newest set) free. When short, it deletes the oldest complete set while more than two remain, then refuses. | `run_backup` |
| `check_offsite_roots` | The off-site copy: both roots must exist, the off-site root must be writable, and the two must not be one folder. Two mounts of one folder have different paths, so the check writes a probe file off-site and looks for it under the backup root. A dry run writes nothing and compares the real paths only. | `run_copy` |
| `free_space_for_copies` | The off-site copy: needs max(10 GiB, 1.5 × the bytes to copy) free on the local disk. The container cannot see the OneDrive quota. | `run_copy` (through `_plans_with_room`) |

### `operations/backup/wait_for_quiet.py`

[Source](../../operations/backup/wait_for_quiet.py) · 269 lines · Tests: [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py), [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py), [test_backup_common.py](../../tests/unit/operations/test_backup_common.py)

Step 2: wait until no job writes what the job reads.

| Function | What it does | Called from |
|---|---|---|
| `fresh_marks` / `wait_while_busy` | Both jobs: the jobs whose running mark is fresh; the one poll loop. The loop sleeps a grace first, so a job fired in the same second can write its mark, then polls until nothing runs or the wait ends. | `wait_for_marks`, `wait_until_quiet` |
| `wait_for_marks` | The data backup: waits while the rebuild or the finals load runs (`WRITER_MARKS`), up to two hours. On a timeout the DuckDB store fails and the bundle still runs. | `run_backup` |
| `take_lock` / `lock_holder` / `release_lock` | The off-site copy: one run at a time. `O_EXCL` stops two runs from both creating the lock. A lock is stale after six hours, or when this host took it and its pid is gone. A mark folder that cannot be written runs the copy unlocked. | `run_copy` |
| `busy_reasons` / `wait_until_quiet` | The off-site copy: waits while the data backup's `nightly-backup` mark or the Postgres backup's `postgres/.lock/owner` is fresh, up to two hours, then copies anyway: a complete set is always safe to copy. | `run_copy`, `_copy_locked` |

### `operations/backup/find_sets.py`

[Source](../../operations/backup/find_sets.py) · 292 lines · Tests: [test_backup_sets.py](../../tests/unit/operations/test_backup_sets.py), [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py), [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py)

Step 3: the complete sets, and the work to do. Pure standard library: the API reaches it
through `report_status.py`.

| Function / class | What it does | Called from |
|---|---|---|
| `SetInfo` | One complete set: store, set id, path, creation time, bytes. | the step files |
| `complete_sets` / `newest_complete_set` / `broken_sets` | Every complete set of a store, the oldest first; the newest; the broken sets. A set's time is its manifest's `created_at`, else its name. | the step files, the run files |
| `read_manifest_file` | The manifest as a JSON object, or None when it is missing or does not read. The one rule of a complete set. | `complete_sets`, `broken_sets`, `read_manifest`, `dead_folders` |
| `outside_set` | The path rule both manifest readers share (SIM-663): it refuses an absolute path, a path with `..`, and the manifest's own name or its temporary name. | `read_manifest`, `read_manifest_bytes` |
| `find_set` / `read_manifest` | The data backup: a set by id (`latest` is the newest); its manifest, with a file list, table counts and no path outside the set, else a `BackupError`. | `verify_set`, `restore_set` |
| `recent_sets` | The data backup: the stores whose newest set is under `rerun_window_s` (an hour) old, so a crash rerun skips them and reuses their set id. | `run_backup` |
| `read_manifest_bytes` / `FileEntry` | The off-site copy: a manifest's bytes and its file list, with an integer size per file and no path outside the set, else an `OffsiteError`. | `copy_set`, `is_mirrored` |
| `is_mirrored` | The off-site copy: True when the off-site manifest equals the local one byte for byte and every listed file has its size. It never hashes: a stat does not download an online-only OneDrive file. | `plan_store`, `offsite_status_rows` |
| `plan_store` / `StorePlan` | The off-site copy: a store's wanted sets, and the ones not yet mirrored. | `run_copy` |

### `operations/backup/copy_stores.py`

[Source](../../operations/backup/copy_stores.py) · 204 lines · Tests: [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py)

Step 4 of the data backup. Each set starts as `<set id>.partial` (`start_set`).

| Function | What it does | Called from |
|---|---|---|
| `backup_duckdb` | Opens the DuckDB file read-only, counts every table, copies the file and its `.wal` while it holds the handle, then opens the copy and requires the same counts. Adds the small files (`backup_small_files`: the calibration report, the prop validation, the `*.last` marks). | `run_backup` |
| `open_read_only` / `is_lock_error` | Opens the file read-only. While a writer holds the file, it retries every minute for up to 30 minutes; any other error rises at once. | `backup_duckdb` |
| `backup_bundle` | Copies the published version behind the link into `bundle/<set id>/<build id>/`, without the app's in-use markers. | `run_backup` |

### `operations/backup/copy_to_offsite.py`

[Source](../../operations/backup/copy_to_offsite.py) · 91 lines · Tests: [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py)

Step 4 of the off-site copy.

| Function | What it does | Called from |
|---|---|---|
| `copy_set` | Copies one set file by file, only the files its manifest lists, with no `.partial` folder and no rename: OneDrive holds new files open, and a Windows rename then fails. It deletes an older manifest first, keeps each file that already matches (a rerun resumes a crashed copy), reads each new copy back and compares the hash, then writes the manifest last. | `mirror_store` |
| `copy_and_hash` | Copies one file with plain reads and writes, hashes the bytes it reads, and flushes the copy. | `copy_set` |

### `operations/backup/verify_set.py`

[Source](../../operations/backup/verify_set.py) · 184 lines · Tests: [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py), [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py)

Step 5: check that a copy is right. The file imports duckdb only inside `count_copy`,
because the off-site copy imports this file.

| Function | What it does | Called from |
|---|---|---|
| `verify_set` / `verify_duckdb_set` / `verify_bundle_set` | The data backup's `--verify-set`: every file's size and sha256 (`check_hashes`), then the DuckDB copy's table counts, or a load of the bundle copy with the engine-artifact loader (`load_bundle`). True when at least one set exists and every set found passes. | `main --verify-set`, the restore drill |
| `table_counts` / `count_copy` / `count_diff` | The row count of every table; the counts of a copy opened read-only; the tables that differ, as one line. | `backup_duckdb`, `verify_duckdb_set` |
| `check_hashes` | Each listed file's size and sha256, or only the files named. | `verify_duckdb_set`, `verify_bundle_set`, `restore_set` |
| `check_source` / `file_matches` | The off-site copy: each local file must have its manifest size before the copy; a destination file that already has the size (and, with the hash on, the sha256) stays. | `copy_set` |

### `operations/backup/seal_set.py`

[Source](../../operations/backup/seal_set.py) · 140 lines · Tests: [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py), [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py)

Step 6: the manifest goes last, so a set without one reads as incomplete.

| Function | What it does | Called from |
|---|---|---|
| `seal_set` | The data backup: hashes every file of the `.partial` folder, writes the manifest (with `DATA_TOOL` and the job's own fields), flushes, then renames the folder. | `backup_duckdb`, `backup_bundle` |
| `write_manifest` | The off-site copy: writes the local manifest's bytes unchanged to `manifest.json.tmp`, then moves it over `manifest.json`. The move retries on `PermissionError`, which OneDrive raises while it holds the folder (10 tries, 3 s apart). On give-up the `.tmp` goes and the set stays incomplete. | `copy_set` |

### `operations/backup/prune_sets.py`

[Source](../../operations/backup/prune_sets.py) · 129 lines · Tests: [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py), [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py), [test_backup_common.py](../../tests/unit/operations/test_backup_common.py)

Step 7: dead folders first, old sets last. `prune_victims` is the one rule: every set but
the newest `keep`, and never a protected one.

| Function | What it does | Called from |
|---|---|---|
| `clear_partials` | The data backup: deletes every `*.partial` set of its two stores at the start of a run. The scheduler never overlaps two runs, so such a set is dead. The Postgres partials belong to the `db` container's job. | `run_backup` |
| `prune_sets` | The data backup: keeps the newest `keep` complete sets (`BACKUP_KEEP`, 3) and the set of this run always, only when every store succeeded. It logs a broken set and leaves it. | `run_backup` |
| `dead_folders` / `clean_dead_folders` | The off-site copy: deletes the dead off-site folders of a store. A wanted set's folder stays, for the copy to resume. | `mirror_store`, `print_dry_run` |
| `prune_offsite` | The off-site copy: keeps the newest `keep` off-site sets and never prunes a wanted set. A pruned set loses its manifest first, so a half-deleted set never reads as complete. | `mirror_store` |

### `operations/backup/report_status.py`

[Source](../../operations/backup/report_status.py) · 197 lines · Tests: [test_backup_sets.py](../../tests/unit/operations/test_backup_sets.py), [test_backup_age_gauge.py](../../tests/unit/operations/test_backup_age_gauge.py), [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py), [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py)

Step 8: each store's newest set, its age, and the newest restore drill. Pure standard
library, because the API imports it.

| Function / class | What it does | Called from |
|---|---|---|
| `newest_complete_sets` / `age_hours` | The newest complete set of each store; the hours since a set's creation, −1.0 when there is none. | `api/routes/metrics.py` (the gauges `baseball_sim_backup_age_hours` and `baseball_sim_offsite_backup_age_hours`) |
| `drill_reports` / `DrillInfo` | The reports in `<root>/drills/` by name, oldest first, each with its verdict: PASS, FAIL, REFUSED, CRASHED, or UNREADABLE when the report does not parse. | `drill_line` |
| `drill_line` | The status line of the newest drill. It ends OVERDUE when no drill passed in `DRILL_DUE_DAYS` (35), so a run of refusals still reads overdue. | both print functions |
| `local_status_rows` / `print_local_status` | The data backup's `--status`: the newest set of each store, as text or JSON. The text ends with the newest drill of the local folder. | `main --status`, `make backup-status` |
| `offsite_status_rows` / `print_offsite_status` | The off-site copy's `--status`: per store, the newest local and off-site set and whether the copy mirrors it. The text ends with the newest drill of the off-site folder. | `main --status`, `make backup-status` |

### `operations/backup/restore_set.py`

[Source](../../operations/backup/restore_set.py) · 80 lines · Tests: [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py)

Repair: put a set back. Both need `--yes`; a failure exits 1.

| Function | What it does | Called from |
|---|---|---|
| `restore_duckdb` | Checks the set's DuckDB copy and WAL by size and sha256, copies them beside the live path, moves the live WAL aside, then puts the copy in place with `os.replace`. Stop every DuckDB reader first, and restart the app after. | `main --restore-duckdb` |
| `restore_bundle` | Checks every file of a bundle set, copies its build folder back as a version, and publishes it. A version that exists needs `--force`. | `main --restore-bundle` |

### `operations/backup/duckdb_bundle_backup.py`

[Source](../../operations/backup/duckdb_bundle_backup.py) · 248 lines · Tests: [test_duckdb_bundle_backup.py](../../tests/unit/operations/test_duckdb_bundle_backup.py), [test_backup_schedule.py](../../tests/unit/operations/test_backup_schedule.py), [test_backup_drill.py](../../tests/unit/operations/test_backup_drill.py)

The data backup's run: the recipe and the command. The module docstring lists the steps
in run order. Exit codes: 0 every store succeeded; 1 a store failed (the job still tried
the other); 2 a refusal before any write.

| Function | What it does | Called from |
|---|---|---|
| `run_backup` | Checks the root; deletes the dead partial sets; skips a store a crash rerun already finished (`--new-set` turns that off); checks the free space; picks the set id; waits for the writer jobs (DuckDB only); backs up each store under the one set id; prunes each store only when every store succeeded. One store's failure never stops the other. | `main` |
| `main` / `_paths` | The command: a backup run, `--status`, `--verify-set`, `--restore-duckdb`, `--restore-bundle`. A `--data-root` flag beats the path variables, which beat `/data`. The tests pass a fake clock, sleep and DuckDB opener. | `python -m operations.backup.duckdb_bundle_backup` |

### `operations/backup/copy_offsite.py`

[Source](../../operations/backup/copy_offsite.py) · 329 lines · Tests: [test_backup_offsite.py](../../tests/unit/operations/test_backup_offsite.py), [test_backup_schedule.py](../../tests/unit/operations/test_backup_schedule.py)

The off-site copy's run: the recipe and the command (SIM-568). It copies the newest
complete sets of each store from `/backups` to `/offsite`. The OneDrive client uploads
them, and this job cannot see that upload. The exit codes are those of the data backup.

| Function | What it does | Called from |
|---|---|---|
| `run_copy` / `_copy_locked` | Checks the roots; takes the copy lock; waits for the backup jobs; plans each store and checks the free space once (`_plans_with_room`); copies and prunes each store; releases the lock. A failed store prunes nothing, and the others still run. | `main` |
| `mirror_store` | One store: deletes its dead off-site folders, copies each wanted set not yet mirrored (the oldest first), then prunes with every wanted set protected. | `_copy_locked` |
| `print_dry_run` | `--dry-run`: the folders a run would delete and the sets it would copy and prune. A dry run writes nothing, takes no lock and does not wait. | `run_copy` |
| `resolve_keep` | `--keep`, else `OFFSITE_KEEP`, else `BACKUP_KEEP`, else 3; a value under 1 reads as 1. | `main` |

**Watch out:**

- The API, the off-site copy and every step file they import never import duckdb at
  their top. `verify_set.py` imports it inside `count_copy`. `test_backup_sets.py` and
  `test_backup_offsite.py` fail when duckdb loads.
- The API's gauge imports `report_status` inside its read and reads −1 when that import
  fails, so a broken import looks like "no backup". `test_backup_age_gauge.py` imports the
  module at its top and proves the gauge reads through it, so a renamed module fails the
  tests.
- The API reads the backup root from `BACKUPS_ROOT`; the backup jobs read `BACKUP_ROOT`.
  Both default to `/backups`.
- The two jobs copy a file two ways (SIM-664, the owner's decision). The data backup uses
  `shutil.copyfile` (`copy_file_synced`). The off-site copy uses plain reads and writes
  (`copy_and_hash`), because `shutil.copyfile` uses `sendfile`, which is unpredictable over
  the Docker Desktop mount. Both check each copy afterwards.

### `operations/backup/backup_drill.py`

[Source](../../operations/backup/backup_drill.py) · 748 lines · Tests: [test_backup_drill.py](../../tests/unit/operations/test_backup_drill.py), [test_backup_schedule.py](../../tests/unit/operations/test_backup_schedule.py)

The restore drill. It proves a backup set restores, without touching the live database:

1. It starts a scratch Postgres cluster with no network.
2. It runs the real `operations/backup/postgres/pg_restore.sh` against that cluster.
3. It verifies the DuckDB and bundle copies in the `jobs` container
   (`python -m operations.backup.duckdb_bundle_backup --verify-set`).
4. It removes the scratch cluster, whatever happened.

It writes `<backup dir>/drills/<start>.json`. `--offsite` restores from the OneDrive copy
instead. It exits 0 on a pass, 1 when a step fails, 2 when it refuses to start. It uses
the standard library only, so it keeps its own copy of the set lister and of the lock;
[test_backup_sets.py](../../tests/unit/operations/test_backup_sets.py) holds its lister
to the package's. It needs about 20 GB free in Docker's disk image while it runs.

One drill runs at a time: `take_lock` creates `sim525_drill.lock` in the host's temp
folder, and a lock over 12 hours old belongs to a dead drill. A drill by hand refuses
while another holds the lock.

`--scheduled` is the mode of the two scheduled tasks. Before it starts, the drill waits
(`wait_for_a_free_moment`, up to `SCHEDULED_WAIT_S`, seven hours) while `busy_reason`
gives a reason or another drill holds the lock. The reasons: Docker does not answer
within a minute; the time is inside 05:00 to 11:15 UTC (`NIGHTLY_WINDOW_UTC`: the
finals load starts at 07:00, so a drill of up to two hours that starts at 04:59 ends
before it); a `.running` mark under six hours old is in `/data/ingest_marks`
(`running_marks`); or that probe hangs. A probe with a time limit writes its output to
temporary files and, on a timeout, kills its whole process tree (`_run_bounded`): a
pipe held by the compose plugin would block `subprocess.run`. The drill checks the window only at its start.
A refusal in this mode also writes a report, with the reason in `refused`, and a crash
writes one with the error in `crashed`, so `make backup-status` shows both.

Run on the host: `make backup-drill` or `make backup-drill OFFSITE=1`.

### `operations/backup/schedule_drill.py`

[Source](../../operations/backup/schedule_drill.py) · 258 lines · Tests: [test_schedule_drill.py](../../tests/unit/operations/test_schedule_drill.py)

Registers the two monthly drills as Windows scheduled tasks in the task folder
`\baseball-sim\`. `restore-drill-local` drills the local folder on the 1st and
`restore-drill-offsite` the off-site folder on the 15th, at 14:00 local time. Each runs
`backup_drill.py --scheduled` from this checkout, in a hidden PowerShell window, with the
Python that registered it. A task runs only while the owner is logged on (Docker Desktop
runs only then), so it stores no password. A missed time runs at the next chance.

| Function / class | What it does | Called from |
|---|---|---|
| `TASKS` / `DrillTask` | The two tasks: name, day of the month, folder. | `register`, `remove`, `main --show` |
| `task_xml` | One task's Task Scheduler definition. Settings: start when available, run on battery, one instance, a 12-hour limit. | `register`, `main --show` |
| `drill_command` | The PowerShell command the task runs; its exit code is the drill's. It sets `$ErrorActionPreference = 'Stop'`, so a missing Python exits 1, not 0. | `task_xml` |
| `in_worktree` | True for a checkout under `.claude/worktrees`, which is deleted on merge. | `register` |
| `register` / `remove` | `schtasks /Create /XML … /F` for each task (a UTF-16 file); `schtasks /Delete … /F`. `register` refuses (exit 2) in a worktree. | `main` |

Run on the host, from the main checkout: `make backup-drill-schedule` (or `REMOVE=1`).
Run it again after a Python reinstall. The hidden window keeps no output: a task's
result is its report, Task Scheduler's last run result and the status line.

### `operations/backup/postgres/`

[pg_backup.sh](../../operations/backup/postgres/pg_backup.sh) · 430 lines · [pg_restore.sh](../../operations/backup/postgres/pg_restore.sh) · 144 lines · Tests: [test_pg_backup_script.py](../../tests/unit/operations/test_pg_backup_script.py), [test_backup_sets.py](../../tests/unit/operations/test_backup_sets.py), [test_backup_drill.py](../../tests/unit/operations/test_backup_drill.py), [test_backup_schedule.py](../../tests/unit/operations/test_backup_schedule.py)

The two scripts run inside the `db` container as the `postgres` OS user over the unix
socket, so they need no password. Compose mounts this folder read-only at
`/opt/baseball/backup`.

| Script | What it does | Called from |
|---|---|---|
| `pg_backup.sh` | Dumps the database in directory format (`pg_dump -Fd`, the format that restores in parallel) into `$BACKUP_ROOT/postgres/<TS>/`, with the row count of every table just before and just after the dump. It builds the set as `<TS>.partial`, opens its permissions so the jobs container can read it, writes `manifest.json` last, then renames the folder. It keeps the newest `BACKUP_KEEP` (3) complete sets. A lock folder allows one run at a time; a free-space guard needs the larger of 10 GiB and 1.5 × the newest set. Its set lister counts a set only when the manifest reads as one JSON object, the Python rule; the guard and the retention neither count nor delete a broken set, and the run logs its name (SIM-662). Exit 2 is a refusal before any write. | the Ofelia job `nightly-backup-postgres` at 10:00 UTC; `make backup` |
| `pg_restore.sh <set>` | Restores one set into an EMPTY database. It waits for the server, then drops the empty `raw` and `sim` schemas without CASCADE. A populated database fails the drop, and the script exits 3 before it restores anything. It runs `pg_restore` in parallel with `--exit-on-error`, then checks each table's count against the two counts in the set. | `make restore-postgres SET=<ts>`; the restore drill (`operations/backup/backup_drill.py`) |

**Watch out:**

- After a restore, run `make db-roles` (the grants), then
  `docker compose run --rm migrate alembic current` (expect the head).
- The set lister reads a manifest with an awk program, because the container has no
  Python and no JSON tool. `test_backup_sets.py` runs that block with the host's `sh` and
  awk (GNU awk under Git Bash), not with the container's BusyBox awk.

---

## The secrets generator

### `operations/gen_secrets.py`

[Source](../../operations/gen_secrets.py) · 202 lines · Tests: [test_gen_secrets.py](../../tests/unit/operations/test_gen_secrets.py)

Generates the stack's eight secrets: the three Postgres role passwords, the Redis
password, the Grafana admin password, the session-signing key, the login password and one
API key. Each value is `secrets.token_urlsafe(32)`. `--append .env` adds only the missing
or blank keys and never changes a value. `--check .env` exits 1 when a secret is missing.
It prints key names only, never a value. It uses the standard library only.

Run on the host: `make gen-secrets` (`py operations/gen_secrets.py --append .env`).

The code reads the database address through `db/dsn.py`, which carries no default
password; see [the database page](database.md#dbdsnpy).
