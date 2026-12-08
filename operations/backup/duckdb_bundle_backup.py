"""operations/backup/duckdb_bundle_backup.py — the data backup (10:00 UTC): the recipe and the command.

The job backs up, verifies and restores the DuckDB file and the bundle. Run it
in the jobs container as ``appuser``:

    python -m operations.backup.duckdb_bundle_backup                 # back up both stores
    python -m operations.backup.duckdb_bundle_backup --status        # the newest set of each store
    python -m operations.backup.duckdb_bundle_backup --verify-set latest
    python -m operations.backup.duckdb_bundle_backup --restore-duckdb <set> --yes
    python -m operations.backup.duckdb_bundle_backup --restore-bundle <set> --yes

A backup run calls the steps in this order:

1. ``check_roots.py``: refuses when the backup root is missing or read-only.
2. ``prune_sets.py``: deletes the dead ``*.partial`` sets of the two stores.
3. ``find_sets.py``: on a crash rerun, skips a store whose newest set is under
   an hour old and reuses its set id, so the two stores share one id per night.
   ``--new-set`` turns this off.
4. ``check_roots.py``: refuses when the disk is short of space after it deletes
   the oldest sets.
5. ``wait_for_quiet.py``: waits while the rebuild or the finals load runs. A
   rebuild writes the DuckDB file, and our read-only handle would make its
   connect fail.
6. ``copy_stores.py``: copies the DuckDB file and its ``.wal`` while it holds a
   read-only handle, with the small data files; copies the published bundle
   version, without the app's in-use markers. Each set starts as
   ``<set>.partial``.
7. ``verify_set.py``: the DuckDB copy's table counts must equal the source's.
8. ``seal_set.py``: hashes every file, writes the manifest last, flushes, then
   renames the folder.
9. ``prune_sets.py``: when every store succeeded, each store keeps its newest
   ``BACKUP_KEEP`` sets.

``--verify-set`` runs ``verify_set.py`` on stored sets. ``--status`` runs
``report_status.py``. ``--restore-duckdb`` and ``--restore-bundle`` run
``restore_set.py``.

Exit codes: 0 every store succeeded; 1 a store failed (the job still tried
the other); 2 a refusal before any write.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from operations.backup.check_roots import check_backup_root, free_space_for_set
from operations.backup.common import (
    DATA_DEFAULTS,
    SET_ID_FORMAT,
    BackupError,
    Clock,
    Sleep,
    env_float,
    log_data,
    root_path,
)
from operations.backup.copy_stores import Opener, backup_bundle, backup_duckdb
from operations.backup.find_sets import recent_sets
from operations.backup.prune_sets import clear_partials, prune_sets
from operations.backup.report_status import print_local_status
from operations.backup.restore_set import restore_bundle, restore_duckdb
from operations.backup.verify_set import verify_set
from operations.backup.wait_for_quiet import wait_for_marks

#: The stores this module backs up. The db container backs up Postgres.
DATA_STORES = ("duckdb", "bundle")


def _parser() -> argparse.ArgumentParser:
    """Return the command-line parser."""
    p = argparse.ArgumentParser(
        prog="python -m operations.backup.duckdb_bundle_backup",
        description="Back up, verify and restore the DuckDB file and the engine bundle.",
    )
    p.add_argument("--only", action="append", choices=DATA_STORES, help="back up this store only")
    p.add_argument("--backups-root", type=Path, default=None)
    p.add_argument(
        "--data-root",
        type=Path,
        default=None,
        help="the data folder; given, it beats the path variables (default /data)",
    )
    for name, default in DATA_DEFAULTS.items():
        p.add_argument("--" + name.replace("_", "-"), type=float, default=default)
    p.add_argument("--keep", type=int, default=None)
    p.add_argument(
        "--new-set",
        action="store_true",
        help="back up every store even when a recent run already made its set",
    )
    action = p.add_mutually_exclusive_group()
    action.add_argument("--status", action="store_true")
    action.add_argument("--verify-set", metavar="SET")
    action.add_argument("--restore-duckdb", metavar="SET")
    action.add_argument("--restore-bundle", metavar="SET")
    p.add_argument("--json", action="store_true", help="with --status: print JSON")
    p.add_argument("--yes", action="store_true", help="confirm a restore")
    p.add_argument("--force", action="store_true", help="--restore-bundle: copy over a version")
    return p


def _paths(data_root: Path | None) -> dict[str, Path]:
    """Return the data paths. A ``--data-root`` flag beats the variables, which beat /data."""
    data = data_root or Path("/data")

    def env_path(name: str, default: Path) -> Path:
        value = None if data_root is not None else os.environ.get(name)
        return Path(value) if value else default

    return {
        "duckdb": env_path("BASEBALL_DUCKDB_PATH", data / "baseball_sim.duckdb"),
        "play_pool": env_path("BASEBALL_PLAY_POOL_DIR", data / "play_pool"),
        "marks": env_path("INGEST_MARK_DIR", data / "ingest_marks"),
        "calibration": env_path("CALIBRATION_REPORT_PATH", data / "calibration.json"),
        "prop_validation": env_path("PROP_VALIDATION_PATH", data / "prop_validation.json"),
    }


def run_backup(
    root: Path,
    stores: Sequence[str],
    paths: dict[str, Path],
    args: argparse.Namespace,
    *,
    clock: Clock = time.time,
    sleep: Sleep = time.sleep,
    opener: Opener = duckdb.connect,
) -> int:
    """Back up the stores. Return the exit code (0, 1 or 2)."""
    reason = check_backup_root(root)
    if reason is not None:
        log_data(f"refused: {reason}")
        return 2
    keep = args.keep if args.keep is not None else int(env_float("BACKUP_KEEP", 3))
    min_free_gb = env_float("BACKUP_MIN_FREE_GB", 10.0)
    factor = env_float("BACKUP_FREE_FACTOR", 1.5)
    clear_partials(root, stores)
    window = 0.0 if getattr(args, "new_set", False) else float(args.rerun_window_s)
    done = recent_sets(root, stores, window_s=window, now=clock())
    for store, done_id in done.items():
        log_data(
            f"the {store} set {done_id} is under {window:.0f} s old; the rerun skips the store"
        )
    stores = [s for s in stores if s not in done]
    if not stores:
        log_data("every store already has its set from this run; nothing to do")
        return 0
    for store in stores:
        if not free_space_for_set(root, store, min_free_gb=min_free_gb, factor=factor):
            return 2
    if done:
        set_id = max(done.values())  # the rerun keeps the first attempt's set id
    else:
        set_id = datetime.fromtimestamp(clock(), UTC).strftime(SET_ID_FORMAT)
    log_data(f"backup run {set_id}: {', '.join(stores)} into {root}")
    failed: list[str] = []
    if "duckdb" in stores:
        if not wait_for_marks(
            paths["marks"],
            grace_s=args.grace_s,
            wait_s=args.wait_s,
            poll_s=args.poll_s,
            stale_s=args.stale_s,
            clock=clock,
            sleep=sleep,
        ):
            log_data("FAIL duckdb: a writer job still runs; the DuckDB store is skipped")
            failed.append("duckdb")
        else:
            try:
                backup_duckdb(
                    root,
                    set_id,
                    duckdb_path=paths["duckdb"],
                    calibration=paths["calibration"],
                    prop_validation=paths["prop_validation"],
                    mark_dir=paths["marks"],
                    lock_wait_s=args.lock_wait_s,
                    lock_poll_s=args.lock_poll_s,
                    opener=opener,
                    clock=clock,
                    sleep=sleep,
                )
            except Exception as exc:  # one store's failure must not stop the other
                log_data(f"FAIL duckdb: {type(exc).__name__}: {exc}")
                failed.append("duckdb")
    if "bundle" in stores:
        try:
            backup_bundle(root, set_id, play_pool_dir=paths["play_pool"])
        except Exception as exc:  # one store's failure must not stop the other
            log_data(f"FAIL bundle: {type(exc).__name__}: {exc}")
            failed.append("bundle")
    if failed:
        log_data(f"the run failed ({', '.join(failed)}); nothing is pruned")
        return 1
    for store in stores:
        prune_sets(root, store, keep, current=set_id)
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    clock: Clock = time.time,
    sleep: Sleep = time.sleep,
    opener: Opener = duckdb.connect,
) -> int:
    """Run the command line. Return the exit code.

    The tests pass ``clock``, ``sleep`` and ``opener`` to run the waits instantly.
    """
    args = _parser().parse_args(argv)
    root = root_path(args.backups_root, "BACKUP_ROOT", "/backups")
    paths = _paths(args.data_root)
    if args.status:
        print_local_status(root, args.json)
        return 0
    try:
        if args.verify_set:
            return 0 if verify_set(root, args.verify_set) else 1
        if args.restore_duckdb or args.restore_bundle:
            if not args.yes:
                log_data("refused: a restore replaces live data; pass --yes")
                return 2
            if args.restore_duckdb:
                restore_duckdb(root, args.restore_duckdb, duckdb_path=paths["duckdb"])
            else:
                restore_bundle(
                    root, args.restore_bundle, play_pool_dir=paths["play_pool"], force=args.force
                )
            return 0
    except BackupError as exc:
        log_data(f"FAIL: {exc}")
        return 1
    stores = [s for s in DATA_STORES if not args.only or s in args.only]
    return run_backup(root, stores, paths, args, clock=clock, sleep=sleep, opener=opener)


if __name__ == "__main__":
    sys.exit(main())
