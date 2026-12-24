# Function index: 13. Operations: the stack, the nightly jobs, the backups

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-13) says what this stage is.

## `operations/backup/check_roots.py`

[Source](../../../operations/backup/check_roots.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `check_backup_root` | Return None when the data backup may write under `root`, else the reason it refuses. | `duckdb_bundle_backup.run_backup` | — |
| `free_space_for_set` | Return True when the backup disk has room for a new set of `store`. | `duckdb_bundle_backup.run_backup`; 1 test file | `common.human_bytes`, `common.log_data`, `find_sets.complete_sets` |
| `_same_by_realpath` | Return True when two paths resolve to one folder. | `check_offsite_roots` | — |
| `check_offsite_roots` | Return None when the run may go on, else the reason it refuses. | `copy_offsite.run_copy` | `_same_by_realpath`, `common.unlink_quiet` |
| `free_space_for_copies` | Return True when the off-site disk has room for `needed_bytes`. | `copy_offsite._plans_with_room` | `common.human_bytes`, `common.log_offsite` |

## `operations/backup/common.py`

[Source](../../../operations/backup/common.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `BackupError` (class) | A store's backup, verify or restore failed. | `copy_stores.backup_bundle`, `copy_stores.backup_duckdb`, `copy_stores.start_set`, `duckdb_bundle_backup.main`, `find_sets.read_manifest`, `restore_set.restore_bundle`, `restore_set.restore_duckdb`; 2 test files | — |
| `OffsiteError` (class) | A store's off-site copy failed. | `copy_to_offsite.copy_set`, `find_sets.is_mirrored`, `find_sets.read_manifest_bytes`, `seal_set.write_manifest`, `verify_set.check_source`; 2 test files | — |
| `iso_utc` | Return a time as `YYYY-MM-DDTHH:MM:SSZ` in UTC. | `log_data`, `log_offsite`, `report_status.local_status_rows`, `report_status.offsite_status_rows`, `seal_set.seal_set`; 1 test file | — |
| `log_data` | Print one line of the data backup's log, with a UTC stamp. | `check_roots.free_space_for_set`, `copy_stores.backup_small_files`, `copy_stores.open_read_only`, `duckdb_bundle_backup.main`, `duckdb_bundle_backup.run_backup`, `prune_sets.clear_partials`, `prune_sets.prune_sets`, `restore_set.restore_bundle`, +4 more | `iso_utc` |
| `log_offsite` | Print one line of the off-site copy's log, with a UTC stamp. | `check_roots.free_space_for_copies`, `copy_offsite._copy_locked`, `copy_offsite._plans_with_room`, `copy_offsite.mirror_store`, `copy_offsite.resolve_keep`, `copy_offsite.run_copy`, `prune_sets.clean_dead_folders`, `prune_sets.prune_offsite`, +3 more | `iso_utc` |
| `root_path` | Return the flag's path, else the variable `env`, else `default`. | `copy_offsite.main`, `duckdb_bundle_backup.main`; 1 test file | — |
| `env_float` | Return the variable `name` as a float, or `default` when unset or bad. | `copy_offsite._plans_with_room`, `duckdb_bundle_backup.run_backup` | — |
| `human_bytes` | Return a size as text, in the largest unit up to GiB that keeps it at 1 or more. | `check_roots.free_space_for_copies`, `check_roots.free_space_for_set`, `copy_offsite._plans_with_room`, `report_status.print_local_status`, `report_status.print_offsite_status`, `verify_set.verify_set` | — |
| `sha256_file` | Return a file's sha256, read in chunks because the DuckDB file is gigabytes. | `copy_to_offsite.copy_set`, `seal_set.seal_set`, `verify_set.check_hashes`, `verify_set.file_matches`; 2 test files | — |
| `fsync_fd` | Flush an open file to the disk. | `fsync_path`, `copy_to_offsite.copy_and_hash`, `seal_set.write_manifest`; 1 test file | — |
| `fsync_path` | Flush a file, or a folder's entries, to the disk. | `copy_file_synced`, `copy_stores.backup_bundle`, `copy_to_offsite.copy_set`, `restore_set.restore_duckdb`, `seal_set.seal_set`, `seal_set.write_manifest`; 1 test file | `fsync_fd` |
| `copy_file_synced` | Copy one file and flush the copy to the disk. | `copy_stores.backup_duckdb`, `copy_stores.backup_small_files`, `restore_set.restore_duckdb` | `fsync_path` |
| `unlink_quiet` | Delete a file; ignore an error. | `check_roots.check_offsite_roots`, `seal_set.write_manifest`, `wait_for_quiet.release_lock`, `wait_for_quiet.take_lock` | — |

## `operations/backup/copy_offsite.py`

[Source](../../../operations/backup/copy_offsite.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `resolve_keep` | Return the off-site sets kept per store: `--keep`, else OFFSITE_KEEP, else BACKUP_KEEP, else 3. | `main`; 1 test file | `common.log_offsite` |
| `mirror_store` | Copy the store's work list, the oldest first, then prune. | `_copy_locked` | `common.log_offsite`, `copy_to_offsite.copy_set`, `find_sets.StorePlan`, `prune_sets.clean_dead_folders`, `prune_sets.prune_offsite` |
| `print_dry_run` | Print the folders a run would delete and the sets it would copy and prune. | `run_copy` | `find_sets.StorePlan`, `find_sets.complete_sets`, `prune_sets.dead_folders`, `prune_sets.prune_victims` |
| `_plans_with_room` | Return the store plans, or None when the free-space guard refuses them. | `_copy_locked`, `run_copy` | `check_roots.free_space_for_copies`, `common.env_float`, `common.human_bytes`, `common.log_offsite`, `find_sets.StorePlan`, `find_sets.plan_store` |
| `run_copy` | Copy the stores off-site. | `main` | `_copy_locked`, `_plans_with_room`, `print_dry_run`, `check_roots.check_offsite_roots`, `common.log_offsite`, `wait_for_quiet.busy_reasons`, `wait_for_quiet.lock_holder`, `wait_for_quiet.release_lock`, +1 more |
| `_copy_locked` | Wait, then copy, while this run holds the copy lock. | `run_copy` | `_plans_with_room`, `mirror_store`, `common.log_offsite`, `wait_for_quiet.wait_until_quiet` |
| `_parser` | Return the command-line parser. | `main` | — |
| `main` | Run the command line. | `copy_offsite` (module level); 1 test file | `_parser`, `resolve_keep`, `run_copy`, `common.root_path`, `report_status.print_offsite_status` |

## `operations/backup/copy_stores.py`

[Source](../../../operations/backup/copy_stores.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `is_lock_error` | Return True for the error DuckDB raises while another process holds the file. | `open_read_only` | — |
| `open_read_only` | Open a DuckDB file read-only. | `backup_duckdb`; 1 test file | `is_lock_error`, `common.log_data` |
| `start_set` | Create an empty `<set_id>.partial` folder. | `backup_bundle`, `backup_duckdb` | `common.BackupError` |
| `backup_small_files` | Copy the small data files into `<set>/data_files`. | `backup_duckdb` | `common.copy_file_synced`, `common.log_data` |
| `backup_duckdb` | Back up the DuckDB file and the small files into `duckdb/<set_id>`. | `duckdb_bundle_backup.run_backup`; 1 test file | `backup_small_files`, `open_read_only`, `start_set`, `common.BackupError`, `common.copy_file_synced`, `seal_set.seal_set`, `verify_set.count_copy`, `verify_set.count_diff`, +1 more |
| `_ignore_in_use` | Return the app's in-use markers among `names`, for `copytree` to skip. | `backup_bundle` | — |
| `backup_bundle` | Copy the published bundle version into `bundle/<set_id>/<build id>`. | `duckdb_bundle_backup.run_backup` | `_ignore_in_use`, `start_set`, `find_version.bundle_link`, `find_version.resolve_bundle_dir`, `common.BackupError`, `common.fsync_path`, `seal_set.files_under`, `seal_set.seal_set` |

## `operations/backup/copy_to_offsite.py`

[Source](../../../operations/backup/copy_to_offsite.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `CopyResult` (class) | What one set copy did: files copied, files kept, bytes and seconds. | `copy_set` | — |
| `copy_and_hash` | Copy `src` to `dest` and flush it. | `copy_set`; 1 test file | `common.fsync_fd` |
| `copy_set` | Copy one local set into `offsite_root/<store>/<set id>`, the manifest last. | `copy_offsite.mirror_store` | `CopyResult`, `copy_and_hash`, `common.OffsiteError`, `common.fsync_path`, `common.sha256_file`, `find_sets.SetInfo`, `find_sets.read_manifest_bytes`, `seal_set.write_manifest`, +2 more |

## `operations/backup/duckdb_bundle_backup.py`

[Source](../../../operations/backup/duckdb_bundle_backup.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_parser` | Return the command-line parser. | `main` | — |
| `_paths` | Return the data paths. | `main` | — |
| `run_backup` | Back up the stores. | `main` | `client.RetryPolicy.wait_s`, `check_roots.check_backup_root`, `check_roots.free_space_for_set`, `common.env_float`, `common.log_data`, `copy_stores.backup_bundle`, `copy_stores.backup_duckdb`, `find_sets.recent_sets`, +3 more |
| `main` | Run the command line. | `duckdb_bundle_backup` (module level); 2 test files | `_parser`, `_paths`, `run_backup`, `common.BackupError`, `common.log_data`, `common.root_path`, `report_status.print_local_status`, `restore_set.restore_bundle`, +2 more |

## `operations/backup/find_sets.py`

[Source](../../../operations/backup/find_sets.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `SetInfo` (class) | One complete backup set of one store. | `StorePlan`, `_read_set`, `complete_sets`, `find_set`, `is_mirrored`, `newest_complete_set`, `read_manifest`, `copy_to_offsite.copy_set`, +6 more; 1 test file | — |
| `parse_set_id` | Return the UTC time a set id names, or None when the name is not a set id. | `_read_set`, `recent_sets`, `report_status.drill_reports`; 1 test file | — |
| `_parse_created_at` | Return a manifest's `created_at` as a UTC time, or None when it does not parse. | `_read_set` | — |
| `read_manifest_file` | Return the manifest in the set folder `path`, or None when it is missing or does not read. | `_read_set`, `broken_sets`, `read_manifest`, `prune_sets.dead_folders` | — |
| `outside_set` | Return True when a manifest's file path leaves its set folder or names the manifest. | `read_manifest`, `read_manifest_bytes`; 1 test file | — |
| `_read_set` | Return the set in `path`, or None when it is not a complete set. | `complete_sets` | `SetInfo`, `_parse_created_at`, `parse_set_id`, `read_manifest_file` |
| `broken_sets` | Return the set folders of `store` whose manifest exists but does not read. | `prune_sets.prune_sets`; 1 test file | `read_manifest_file` |
| `complete_sets` | Return every complete set of `store` under `root`, the oldest first. | `find_set`, `newest_complete_set`, `plan_store`, `check_roots.free_space_for_set`, `copy_offsite.print_dry_run`, `prune_sets.prune_offsite`, `prune_sets.prune_sets`, `report_status.local_status_rows`, +1 more; 3 test files | `SetInfo`, `_read_set` |
| `newest_complete_set` | Return the newest complete set of `store`, or None when there is none. | `find_set`, `recent_sets`, `report_status.newest_complete_sets`, `report_status.offsite_status_rows`; 1 test file | `SetInfo`, `complete_sets` |
| `find_set` | Return the complete set `set_id` of `store` ('latest' is the newest), or None. | `restore_set.restore_bundle`, `restore_set.restore_duckdb`, `verify_set.verify_set` | `SetInfo`, `complete_sets`, `newest_complete_set` |
| `read_manifest` | Return the manifest of a complete set. | `restore_set.restore_bundle`, `restore_set.restore_duckdb`, `verify_set.verify_bundle_set`, `verify_set.verify_duckdb_set`; 2 test files | `SetInfo`, `outside_set`, `read_manifest_file`, `common.BackupError` |
| `recent_sets` | Return `{store: set id}` for each store whose newest set is under `window_s` old. | `duckdb_bundle_backup.run_backup` | `newest_complete_set`, `parse_set_id` |
| `FileEntry` (class) | One file of a set, as its manifest lists it. | `read_manifest_bytes`, `verify_set.check_source`, `verify_set.file_matches` | — |
| `read_manifest_bytes` | Return a set's manifest as its bytes and its file list. | `is_mirrored`, `copy_to_offsite.copy_set`; 1 test file | `FileEntry`, `outside_set`, `common.OffsiteError` |
| `is_mirrored` | Return True when `dest` holds a complete copy of the local set `info`. | `plan_store`, `report_status.offsite_status_rows` | `SetInfo`, `read_manifest_bytes`, `common.OffsiteError` |
| `StorePlan` (class) | The wanted sets of one store, and the ones among them that need a copy. | `plan_store`, `copy_offsite._plans_with_room`, `copy_offsite.mirror_store`, `copy_offsite.print_dry_run` | `SetInfo` |
| `plan_store` | Return the newest `keep` local sets of `store` and the ones not yet mirrored. | `copy_offsite._plans_with_room` | `StorePlan`, `complete_sets`, `is_mirrored` |

## `operations/backup/prune_sets.py`

[Source](../../../operations/backup/prune_sets.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `prune_victims` | Return the set ids to prune: all but the newest `keep`, never one in `protect`. | `prune_offsite`, `prune_sets`, `copy_offsite.print_dry_run`; 1 test file | — |
| `clear_partials` | Delete every `*.partial` set of the stores. | `duckdb_bundle_backup.run_backup` | `common.log_data` |
| `prune_sets` | Keep the newest `keep` sets of `store`, and `current` always. | `duckdb_bundle_backup.run_backup`; 2 test files | `prune_victims`, `common.log_data`, `find_sets.broken_sets`, `find_sets.complete_sets` |
| `dead_folders` | Return the dead off-site folders of `store` that no wanted set needs. | `clean_dead_folders`, `copy_offsite.print_dry_run`; 1 test file | `find_sets.read_manifest_file` |
| `clean_dead_folders` | Delete the dead off-site folders of `store`. | `copy_offsite.mirror_store` | `dead_folders`, `common.log_offsite` |
| `prune_offsite` | Keep the newest `keep` off-site sets of `store`. | `copy_offsite.mirror_store`; 1 test file | `prune_victims`, `common.log_offsite`, `find_sets.complete_sets` |

## `operations/backup/report_status.py`

[Source](../../../operations/backup/report_status.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `newest_complete_sets` | Return the newest complete set of each store (None for a store with none). | `metrics._read_ages`; 1 test file | `find_sets.SetInfo`, `find_sets.newest_complete_set` |
| `age_hours` | Return the hours from the set's creation to `now`, or -1.0 when there is no set. | `local_status_rows`, `offsite_status_rows`, `metrics._read_ages`; 1 test file | `find_sets.SetInfo` |
| `DrillInfo` (class) | The newest restore drill report under one backup root. | `drill_reports` | — |
| `_verdict` | Return the verdict of one drill report. | `drill_reports` | — |
| `drill_reports` | Return every drill report in `root/drills`, the oldest first. | `drill_line`; 1 test file | `DrillInfo`, `_verdict`, `find_sets.parse_set_id` |
| `drill_line` | Return the status line of the newest drill under `root`. | `print_local_status`, `print_offsite_status`; 1 test file | `drill_reports` |
| `local_status_rows` | Return the newest complete set of each store, as plain data. | `print_local_status` | `age_hours`, `common.iso_utc`, `find_sets.complete_sets` |
| `print_local_status` | Print the newest set of every store, as text or as JSON. | `duckdb_bundle_backup.main` | `drill_line`, `local_status_rows`, `common.human_bytes` |
| `offsite_status_rows` | Return, per store, the newest local set, the newest off-site set, and whether it is mirrored. | `print_offsite_status`; 1 test file | `age_hours`, `common.iso_utc`, `find_sets.complete_sets`, `find_sets.is_mirrored`, `find_sets.newest_complete_set` |
| `print_offsite_status` | Print the status rows as text or as JSON. | `copy_offsite.main` | `drill_line`, `offsite_status_rows`, `common.human_bytes` |

## `operations/backup/restore_set.py`

[Source](../../../operations/backup/restore_set.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `restore_duckdb` | Put a DuckDB set back onto the live path with `os.replace`. | `duckdb_bundle_backup.main` | `common.BackupError`, `common.copy_file_synced`, `common.fsync_path`, `common.log_data`, `find_sets.find_set`, `find_sets.read_manifest`, `verify_set.check_hashes` |
| `restore_bundle` | Copy a bundle set back as a version and publish it. | `duckdb_bundle_backup.main` | `find_version.bundle_link`, `find_version.versions_root`, `publish_version.publish_bundle_version`, `common.BackupError`, `common.log_data`, `find_sets.find_set`, `find_sets.read_manifest`, `verify_set.check_hashes` |

## `operations/backup/schedule_drill.py`

[Source](../../../operations/backup/schedule_drill.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `DrillTask` (class) | One scheduled drill: its task name, its day of the month and its folder. | `schedule_drill` (module level), `task_xml`; 1 test file | — |
| `_run` | Run one command with no shell. | `register`, `remove` | — |
| `_ps_quote` | Return `text` as a single-quoted PowerShell string. | `drill_command` | — |
| `drill_command` | Return the PowerShell command a task runs. | `task_xml`; 1 test file | `_ps_quote` |
| `task_xml` | Return the Task Scheduler definition of one drill task. | `main`, `register`; 1 test file | `DrillTask`, `drill_command` |
| `current_user` | Return this Windows user as DOMAIN\name, or "" when the environment has no name. | `main`; 1 test file | — |
| `in_worktree` | Return True when `repo` is a git worktree under `.claude/worktrees`. | `register`; 1 test file | — |
| `register` | Register (or replace) both tasks. | `main`; 1 test file | `_run`, `in_worktree`, `task_xml` |
| `remove` | Delete both tasks. | `main` | `_run` |
| `main` | Run the command line. | `schedule_drill` (module level); 1 test file | `current_user`, `register`, `remove`, `task_xml` |

## `operations/backup/seal_set.py`

[Source](../../../operations/backup/seal_set.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `files_under` | Return every file under `base` except its manifest, sorted. | `seal_set`, `copy_stores.backup_bundle` | — |
| `seal_set` | Hash every file, write the manifest last, flush, then rename the set. | `copy_stores.backup_bundle`, `copy_stores.backup_duckdb` | `files_under`, `common.fsync_path`, `common.iso_utc`, `common.sha256_file` |
| `write_manifest` | Write the source manifest's bytes unchanged as `dest/manifest.json`. | `copy_to_offsite.copy_set`; 1 test file | `common.OffsiteError`, `common.fsync_fd`, `common.fsync_path`, `common.log_offsite`, `common.unlink_quiet` |

## `operations/backup/verify_set.py`

[Source](../../../operations/backup/verify_set.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `table_counts` | Return the row count of every table, keyed `schema.table`. | `count_copy`, `copy_stores.backup_duckdb` | — |
| `count_copy` | Return the table counts of a DuckDB copy, opened read-only. | `verify_duckdb_set`, `copy_stores.backup_duckdb`; 1 test file | `table_counts` |
| `count_diff` | Return the tables whose counts differ, as one line of text. | `verify_duckdb_set`, `copy_stores.backup_duckdb` | — |
| `check_hashes` | Check each listed file (or each in `only`) by size and sha256. | `verify_bundle_set`, `verify_duckdb_set`, `restore_set.restore_bundle`, `restore_set.restore_duckdb` | `common.sha256_file`, `find_sets.SetInfo` |
| `load_bundle` | Load a bundle copy with the engine-artifact loader. | `verify_bundle_set` | `load_bundle.EngineArtifacts.load` |
| `verify_duckdb_set` | Check a DuckDB set: every hash, then the copy's counts. | `verify_set` | `check_hashes`, `count_copy`, `count_diff`, `find_sets.SetInfo`, `find_sets.read_manifest` |
| `verify_bundle_set` | Check a bundle set: every hash, then a load of the copy. | `verify_set` | `check_hashes`, `load_bundle`, `common.log_data`, `find_sets.SetInfo`, `find_sets.read_manifest` |
| `verify_set` | Verify the DuckDB and bundle sets `set_id` ('latest' is each store's newest). | `duckdb_bundle_backup.main` | `verify_bundle_set`, `verify_duckdb_set`, `common.human_bytes`, `common.log_data`, `find_sets.find_set` |
| `file_matches` | Return True when `path` has the entry's size and, with `use_hash`, its sha256. | `copy_to_offsite.copy_set` | `common.sha256_file`, `find_sets.FileEntry` |
| `check_source` | Refuse a local set whose files are missing or differ in size from its manifest. | `copy_to_offsite.copy_set` | `common.OffsiteError`, `find_sets.FileEntry`, `find_sets.SetInfo` |

## `operations/backup/wait_for_quiet.py`

[Source](../../../operations/backup/wait_for_quiet.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fresh_marks` | Return the jobs among `names` that run now. | `busy_reasons`, `wait_for_marks`; 1 test file | — |
| `wait_while_busy` | Wait while `busy(now)` names a running job. | `wait_for_marks`, `wait_until_quiet`; 1 test file | — |
| `wait_for_marks` | Wait while a job that writes the data stores runs. | `duckdb_bundle_backup.run_backup`; 2 test files | `fresh_marks`, `wait_while_busy`, `common.log_data` |
| `postgres_lock_epoch` | Return the start epoch in the Postgres backup's lock, or None when none is readable. | `busy_reasons` | — |
| `busy_reasons` | Return the backup jobs that run now. | `wait_until_quiet`, `copy_offsite.run_copy` | `fresh_marks`, `postgres_lock_epoch` |
| `wait_until_quiet` | Wait while a backup job runs. | `copy_offsite._copy_locked`; 2 test files | `busy_reasons`, `wait_while_busy`, `common.log_offsite` |
| `_pid_alive` | Return True when a process with this pid runs here. | `lock_holder` | — |
| `lock_holder` | Return who holds the copy lock, or None when no live run holds it. | `take_lock`, `copy_offsite.run_copy` | `_pid_alive` |
| `take_lock` | Take the copy lock. | `copy_offsite.run_copy` | `lock_holder`, `common.log_offsite`, `common.unlink_quiet` |
| `release_lock` | Delete the copy lock when this run still owns it. | `copy_offsite.run_copy` | `common.unlink_quiet` |

## `operations/backup/backup_drill.py`

[Source](../../../operations/backup/backup_drill.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `DrillError` (class) | A reason the drill refuses to start. | `leftovers`, `main`, `pick_data_set`, `pick_set`, `wait_for_a_free_moment`; 1 test file | — |
| `_sleep` | Sleep; the tests replace this function. | `wait_for_a_free_moment`, `wait_ready` | — |
| `_utcnow` | Return the time now in UTC; the tests replace this function. | `_run_drill`, `_scheduled_report`, `main`, `wait_for_a_free_moment` | — |
| `_run` | Run one command with no shell. | `_cleanup`, `_restore_postgres`, `_verify_data`, `docker_answers`, `leftovers`, `running_marks`, `wait_ready`; 1 test file | `_run_bounded` |
| `_kill_tree` | Kill a process and its children. | `_run_bounded` | — |
| `_run_bounded` | Run one command with its output in temporary files. | `_run` | `_kill_tree` |
| `log` | Print one stamped line. | `_cleanup`, `_restore_postgres`, `_run_drill`, `_verify_data`, `take_lock`, `wait_for_a_free_moment` | — |
| `read_env_file` | Return the KEY=VALUE lines of a dotenv file, each value without one pair of quotes. | `resolve_dir`; 1 test file | — |
| `resolve_dir` | Pick the backup folder, or with `offsite` the off-site folder. | `main`; 1 test file | `read_env_file` |
| `_manifest_reads` | True when the set's manifest parses as a JSON object. | `complete_sets` | — |
| `complete_sets` | Return the complete set names in a store folder, oldest first. | `pick_data_set`, `pick_set`; 2 test files | `_manifest_reads` |
| `pick_set` | Return the named complete set, or the newest one for 'latest'. | `main`; 1 test file | `DrillError`, `complete_sets` |
| `pick_data_set` | Return one set id that is complete in both the duckdb and the bundle store. | `main`; 1 test file | `DrillError`, `complete_sets` |
| `docker_run_argv` | Return the argv that starts the scratch cluster. | `_restore_postgres`; 1 test file | — |
| `restore_ok` | Return True on exit 0, no ignored errors and a last line that starts 'RESTORE OK'. | `_restore_postgres`; 1 test file | — |
| `leftovers` | Return every sim525_* container and volume that exists. | `main` | `DrillError`, `_run` |
| `ready_argv` | Return the pg_isready probe of the final server. | `wait_ready`; 1 test file | — |
| `wait_ready` | Poll pg_isready until the scratch cluster answers. | `_restore_postgres`; 1 test file | `_run`, `_sleep`, `ready_argv` |
| `take_lock` | Create the drill lock. | `main`, `wait_for_a_free_moment`; 1 test file | `log` |
| `release_lock` | Remove the drill lock. | `main`; 1 test file | — |
| `docker_answers` | Return True when the Docker engine answers within `DOCKER_PROBE_TIMEOUT_S`. | `busy_reason` | `_run` |
| `running_marks` | Return the names of the fresh running marks in the jobs container. | `busy_reason`; 1 test file | `_run` |
| `busy_reason` | Return why a scheduled drill must wait now, or None when it may start. | `wait_for_a_free_moment`; 1 test file | `docker_answers`, `running_marks` |
| `wait_for_a_free_moment` | Wait until `busy_reason` gives None and the drill takes the lock. | `main`; 1 test file | `DrillError`, `_sleep`, `_utcnow`, `busy_reason`, `log`, `take_lock` |
| `write_report` | Write one report to `<backup dir>/drills/<drill id>.json`. | `_run_drill`, `_scheduled_report` | — |
| `_scheduled_report` | Write the report of a scheduled run that refused or crashed, when the folder exists. | `main` | `_utcnow`, `write_report` |
| `_step` | Return one step's part of the report, with the output's last lines. | `_restore_postgres`, `_verify_data`; 1 test file | — |
| `_restore_postgres` | Start the scratch cluster and restore the Postgres set into it. | `_run_drill` | `_run`, `_step`, `docker_run_argv`, `log`, `restore_ok`, `wait_ready` |
| `verify_argv` | Return the argv of the data verify in the jobs container. | `_verify_data`; 1 test file | — |
| `_verify_data` | Verify the DuckDB and bundle copies in the jobs container. | `_run_drill` | `_run`, `_step`, `log`, `verify_argv` |
| `_cleanup` | Remove the scratch container and its volume. | `_run_drill` | `_run`, `log` |
| `_parse` | Return the parsed command line. | `main` | — |
| `main` | Run the drill. | `backup_drill` (module level); 1 test file | `DrillError`, `_parse`, `_run_drill`, `_scheduled_report`, `_utcnow`, `leftovers`, `pick_data_set`, `pick_set`, +4 more |
| `_run_drill` | Restore the Postgres set, verify the data set, clean up and report. | `main` | `_cleanup`, `_restore_postgres`, `_utcnow`, `_verify_data`, `log`, `write_report` |

## `operations/gen_secrets.py`

[Source](../../../operations/gen_secrets.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `new_secret` | Return one new secret value. | `append_secrets`, `main` | — |
| `_clean_value` | Return a dotenv value without its quotes or its trailing comment. | `append_secrets`, `read_env` | — |
| `read_env` | Return `{key: value}` for every assignment line of a dotenv text. | `append_secrets`, `missing_keys`; 1 test file | `_clean_value` |
| `missing_keys` | Return the secret keys that are absent or blank in a dotenv text. | `main` | `read_env` |
| `append_secrets` | Add the missing secrets to the dotenv file at `path`. | `main` | `_clean_value`, `new_secret`, `read_env` |
| `_parse_args` | *(no docstring)* | `main` | — |
| `main` | Run the command line. | `gen_secrets` (module level); 1 test file | `_parse_args`, `append_secrets`, `missing_keys`, `new_secret` |
