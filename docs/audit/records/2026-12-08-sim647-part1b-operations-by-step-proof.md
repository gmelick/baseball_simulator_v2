# `operations/` laid out by processing step: the proofs (SIM-647, part 1b)

The record behind part 1b of the code layout plan
(`docs/audit/2026-11-23-sim647-code-layout-plan.md`, section 10.5 item 4). The two backup jobs,
the 10:00 UTC data backup and the 10:30 UTC off-site copy, run the same eight steps. Each step
now has one file that holds both jobs' version side by side. The branch is
`sim647-part1b-operations-by-step`, stacked on part 2b. It is not merged.

| Step | File |
|---|---|
| 1. Refuse before any write | `operations/backup/check_roots.py` |
| 2. Wait for quiet: the copy lock, the running marks | `operations/backup/wait_for_quiet.py` |
| 3. Find the complete sets | `operations/backup/find_sets.py` |
| 4. Copy: DuckDB and the bundle into /backups; the sets into /offsite | `operations/backup/copy_stores.py`, `copy_to_offsite.py` |
| 5. Verify: counts, hashes, a bundle that loads | `operations/backup/verify_set.py` |
| 6. Seal: manifest last, flush, rename | `operations/backup/seal_set.py` |
| 7. Prune: dead folders first, old sets last | `operations/backup/prune_sets.py` |
| 8. Report each store's newest set and the drills | `operations/backup/report_status.py` |
| Repair: put a set back | `operations/backup/restore_set.py` |

The two run files keep the recipe and the command: `duckdb_bundle_backup.py` and
`copy_offsite.py`. `backup_sets.py` is gone. The commands keep their names, so the scheduler,
the Makefile, the job scripts, the compose file and the Dockerfile need no edit.

## Step A: the move changes no code

A script compared every piece of the old tree (d2f9b58) with the new tree, docstrings removed.
213 of the 214 old pieces have an identical new piece. Five names clashed when both jobs came
to share a file (`log`, `DEFAULTS`, `free_space_ok`, `status_rows`, `print_status`); the script
renamed them in the old piece first. The one other piece is `count_copy`: it imports DuckDB
inside the function, because the off-site copy imports `verify_set.py` and must never load
DuckDB.

## Step B: the same backups, folder for folder

The old code and the new code ran in separate processes on the same synthetic stores: a small
real DuckDB file, a bundle with its versions and its link, Postgres sets (one with a broken
manifest), older sets, running marks, drill reports, an off-site folder and a scratch folder to
restore into. The driver froze the clock, the sleep, the host name, the process id and the free
space. 40 command steps covered the backup, a rerun, the verify, the writer wait, the keep
rule, a full disk, the restore, the dry run, the copy, a held and a stale lock, the waits, the
refusals and both forms of the status.

**The result: no difference** in the exit codes, the output lines, the folder trees (name, size
and SHA-256 of every file) or the manifests. It still reads no difference after Step C and
after the docs.

The two tickets change behaviour only for a damaged manifest. They ran apart:

| Ticket | Old code | New code |
|---|---|---|
| SIM-663: a DuckDB set whose manifest lists `../../escape.bin` | The verify printed `VERIFY OK`: it read a file outside the set. The restore went ahead. | The verify and the restore fail: "lists a path outside the set", exit 1. |
| SIM-662: `pg_backup.sh`, the newest set's manifest broken (Git Bash, fake binaries) | A normal run leaves 2 good sets; a full disk leaves 1. | A normal run leaves 3 good sets; a full disk leaves 2. |

The broken set stays in all four runs. The shell reader of a manifest and Python's rule (the
file reads as one JSON object) agree on 1,552 generated cases: cut files, zeroed bytes, flipped
bits, invalid UTF-8 and grammar edges (GNU awk 5.4).

## Step C

The code commit: 214 pieces identical in place, `start_set` identical in its new file,
`newest_drill` deleted (only the tests called it). The comment commit: the syntax trees of the
10 changed files are equal, docstrings removed. The page `docs/technical/operations.md`: all 107
links and anchors resolve.

## The checks

ruff, the format check and mypy pass at every commit. On the host: `tests/unit/operations/`
reads 265 passed and 62 skipped (243 and 60 before); the 17 test files that name `operations`
or the metrics route read 356 passed. The Windows host skips the whole-script tests of
`pg_backup.sh`, which need a POSIX shell. The container lane did not run: the Docker engine
stopped at 07:01 UTC and did not come back overnight.

**Before the first night after the merge**, run the Postgres set lister in the `db` container,
because its awk was tested under GNU awk only. From cmd.exe on the main checkout:

    docker compose exec -T db sh -c "sed -n '/^# --- The set lister/,/^# --- end of the set lister/p' /opt/baseball/backup/pg_backup.sh > /tmp/lister.sh && store=/backups/postgres && . /tmp/lister.sh && echo complete: && complete_sets && echo broken: && broken_sets"

Every real set must appear under `complete:` and none under `broken:`. If BusyBox awk refused
the reader, every set would read as broken: nothing would be deleted, but the retention would
stop.
