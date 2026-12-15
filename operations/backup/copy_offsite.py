"""operations/backup/copy_offsite.py — the off-site copy (10:30 UTC): the recipe and the command.

Run it in the jobs container as ``appuser``:

    python -m operations.backup.copy_offsite              # copy the newest sets off-site
    python -m operations.backup.copy_offsite --status     # the newest local and off-site sets
    python -m operations.backup.copy_offsite --dry-run    # what a run would copy and prune

The off-site root (``/offsite``) is the owner's OneDrive folder. The OneDrive
client uploads what lands there; this module cannot see the upload.

A run calls the steps in this order:

1. ``check_roots.py``: refuses when a root is missing, the off-site root is
   read-only, or the two roots are one folder.
2. ``wait_for_quiet.py``: takes the copy lock (``offsite-copy.lock`` in the mark
   folder), so only one copy run writes the off-site sets at a time. Then it
   waits while the data backup (its ``nightly-backup.running`` mark) or the
   Postgres backup (its ``postgres/.lock/owner``) runs. After ``--wait-s`` it
   copies anyway: a complete set is always safe to copy.
3. ``find_sets.py``: takes each store's newest ``keep`` complete local sets
   (the wanted sets) and finds the ones not yet mirrored. ``check_roots.py``
   then checks the free space once for all the copies.
4. Per store, ``prune_sets.py`` deletes the dead off-site folders. Then
   ``copy_to_offsite.py`` copies each wanted set that is not mirrored, the
   oldest first, file by file, with no ``.partial`` folder and no rename:
   OneDrive holds new files open, and a Windows rename then fails. It reads
   each copy back and compares the hash.
5. ``verify_set.py``: before the copy, each local file must have its manifest
   size; a rerun keeps each destination file that already matches.
6. ``seal_set.py``: the manifest goes last, so a folder without one reads as
   incomplete.
7. ``prune_sets.py``: after a clean store copy, keeps the newest ``keep``
   off-site sets and never prunes a wanted set. A pruned set loses its
   manifest first.

``--status`` runs step 8, ``report_status.py``.

A set is mirrored when its off-site manifest equals the local one byte for
byte and every listed file has its size.

The off-site copy never imports duckdb.

Exit codes: 0 every store copied or already in sync; 1 a store failed (the
job still tried the others); 2 a refusal before any write.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from operations.backup.check_roots import check_offsite_roots, free_space_for_copies
from operations.backup.common import (
    OFFSITE_DEFAULTS,
    STORES,
    Clock,
    Sleep,
    env_float,
    human_bytes,
    log_offsite,
    root_path,
)
from operations.backup.copy_to_offsite import copy_set
from operations.backup.find_sets import StorePlan, complete_sets, plan_store
from operations.backup.prune_sets import (
    clean_dead_folders,
    dead_folders,
    prune_offsite,
    prune_victims,
)
from operations.backup.report_status import print_offsite_status
from operations.backup.wait_for_quiet import (
    COPY_LOCK,
    busy_reasons,
    lock_holder,
    release_lock,
    take_lock,
    wait_until_quiet,
)

#: The off-site sets kept per store when no flag or variable says otherwise.
DEFAULT_KEEP = 3


def resolve_keep(flag: int | None) -> int:
    """Return the off-site sets kept per store: ``--keep``, else OFFSITE_KEEP, else BACKUP_KEEP, else 3.

    A value under 1 reads as 1, so the copy always keeps the newest set.
    """
    value = flag
    if value is None:
        for name in ("OFFSITE_KEEP", "BACKUP_KEEP"):
            raw = os.environ.get(name, "").strip()
            if not raw:
                continue
            try:
                value = int(float(raw))
            except ValueError:
                log_offsite(f"ignored {name}={raw!r}: not a number")
                continue
            break
    if value is None:
        value = DEFAULT_KEEP
    return max(1, value)


def mirror_store(
    plan: StorePlan, offsite_root: Path, keep: int, *, use_hash: bool, sleep: Sleep
) -> list[str]:
    """Copy the store's work list, the oldest first, then prune. Return the copied ids."""
    wanted_ids = {i.set_id for i in plan.wanted}
    work_ids = {i.set_id for i in plan.work}
    clean_dead_folders(offsite_root, plan.store, wanted_ids)
    if not plan.wanted:
        log_offsite(f"no complete local {plan.store} set; nothing to copy")
    copied: list[str] = []
    for info in plan.wanted:
        if info.set_id not in work_ids:
            print(f"COPY SKIP {plan.store} {info.set_id} (already off-site)", flush=True)
            continue
        result = copy_set(info, offsite_root, use_hash=use_hash, sleep=sleep)
        print(
            f"COPY OK {plan.store} {info.set_id} {result.size} bytes {result.seconds} s",
            flush=True,
        )
        copied.append(info.set_id)
    # Protect every wanted set, not only the ones copied now: an off-site set
    # newer than any local one would otherwise push a wanted set out.
    prune_offsite(offsite_root, plan.store, keep, protect=wanted_ids)
    return copied


def print_dry_run(offsite_root: Path, plans: list[StorePlan], keep: int) -> None:
    """Print the folders a run would delete and the sets it would copy and prune."""
    for plan in plans:
        wanted_ids = {i.set_id for i in plan.wanted}
        work_ids = {i.set_id for i in plan.work}
        for entry in dead_folders(offsite_root, plan.store, wanted_ids):
            print(f"WOULD DELETE {plan.store} {entry.name} (dead folder)")
        for info in plan.wanted:
            if info.set_id in work_ids:
                print(f"WOULD COPY {plan.store} {info.set_id} {info.bytes} bytes")
            else:
                print(f"WOULD SKIP {plan.store} {info.set_id} (already off-site)")
        existing = [
            (s.created_at, s.set_id)
            for s in complete_sets(offsite_root, plan.store)
            if s.set_id not in work_ids
        ]
        future = existing + [(i.created_at, i.set_id) for i in plan.work]
        for set_id in prune_victims(future, keep, wanted_ids):
            print(f"WOULD PRUNE {plan.store} {set_id}")


def _plans_with_room(
    backups_root: Path, offsite_root: Path, stores: list[str], keep: int
) -> list[StorePlan] | None:
    """Return the store plans, or None when the free-space guard refuses them."""
    plans = [plan_store(backups_root, offsite_root, store, keep) for store in stores]
    needed = sum(info.bytes for plan in plans for info in plan.work)
    if needed > 0 and not free_space_for_copies(
        offsite_root,
        needed,
        min_free_gb=env_float("BACKUP_MIN_FREE_GB", 10.0),
        factor=env_float("BACKUP_FREE_FACTOR", 1.5),
    ):
        log_offsite(f"refused: the off-site disk is short of space for {human_bytes(needed)}")
        return None
    return plans


def run_copy(
    backups_root: Path,
    offsite_root: Path,
    mark_dir: Path,
    stores: list[str],
    keep: int,
    args: argparse.Namespace,
    *,
    clock: Clock = time.time,
    sleep: Sleep = time.sleep,
) -> int:
    """Copy the stores off-site. Return the exit code (0, 1 or 2)."""
    reason = check_offsite_roots(backups_root, offsite_root, dry_run=args.dry_run)
    if reason is not None:
        log_offsite(f"refused: {reason}")
        return 2
    waits = {name: float(getattr(args, name)) for name in OFFSITE_DEFAULTS}
    if args.dry_run:
        # A dry run writes nothing, so it takes no lock and does not wait.
        now = clock()
        busy = busy_reasons(
            backups_root,
            mark_dir,
            stale_s=waits["stale_s"],
            lock_stale_s=waits["lock_stale_s"],
            now=now,
        )
        if busy:
            log_offsite(f"{', '.join(busy)} runs; a real run would wait")
        holder = lock_holder(mark_dir / COPY_LOCK, lock_stale_s=waits["lock_stale_s"], now=now)
        if holder is not None:
            log_offsite(
                f"another off-site copy run holds the lock ({holder}); a real run would refuse"
            )
        plans = _plans_with_room(backups_root, offsite_root, stores, keep)
        if plans is None:
            return 2
        print_dry_run(offsite_root, plans, keep)
        return 0
    # The lock spans the wait and the copy.
    lock, refusal = take_lock(mark_dir, lock_stale_s=waits["lock_stale_s"], now=clock())
    if refusal is not None:
        log_offsite(f"refused: {refusal}")
        return 2
    try:
        return _copy_locked(
            backups_root, offsite_root, mark_dir, stores, keep, args, waits, clock, sleep
        )
    finally:
        if lock is not None:
            release_lock(lock)


def _copy_locked(
    backups_root: Path,
    offsite_root: Path,
    mark_dir: Path,
    stores: list[str],
    keep: int,
    args: argparse.Namespace,
    waits: dict[str, float],
    clock: Clock,
    sleep: Sleep,
) -> int:
    """Wait, then copy, while this run holds the copy lock. Return the exit code."""
    if not wait_until_quiet(
        backups_root,
        mark_dir,
        grace_s=waits["grace_s"],
        wait_s=waits["wait_s"],
        poll_s=waits["poll_s"],
        stale_s=waits["stale_s"],
        lock_stale_s=waits["lock_stale_s"],
        clock=clock,
        sleep=sleep,
    ):
        log_offsite(
            "the copy goes on: a complete set is always safe to copy; --status shows BEHIND"
        )
    plans = _plans_with_room(backups_root, offsite_root, stores, keep)
    if plans is None:
        return 2
    log_offsite(
        f"off-site copy of {', '.join(stores)} from {backups_root} to {offsite_root}, keep {keep}"
    )
    failed: list[str] = []
    for plan in plans:
        try:
            mirror_store(plan, offsite_root, keep, use_hash=not args.no_hash, sleep=sleep)
        except Exception as exc:  # one store's failure must not stop the others
            log_offsite(f"FAIL {plan.store}: {type(exc).__name__}: {exc}")
            failed.append(plan.store)
    if failed:
        log_offsite(f"the run failed ({', '.join(failed)}); a failed store prunes nothing")
        return 1
    return 0


def _parser() -> argparse.ArgumentParser:
    """Return the command-line parser."""
    p = argparse.ArgumentParser(
        prog="python -m operations.backup.copy_offsite",
        description="Copy the newest complete backup sets to the off-site folder (OneDrive).",
    )
    p.add_argument(
        "--backups-root", type=Path, default=None, help="default $BACKUP_ROOT or /backups"
    )
    p.add_argument(
        "--offsite-root", type=Path, default=None, help="default $OFFSITE_ROOT or /offsite"
    )
    p.add_argument(
        "--mark-dir", type=Path, default=None, help="default $INGEST_MARK_DIR or /data/ingest_marks"
    )
    p.add_argument("--only", action="append", choices=STORES, help="copy this store only")
    p.add_argument(
        "--keep", type=int, default=None, help="sets kept per store (OFFSITE_KEEP, BACKUP_KEEP, 3)"
    )
    p.add_argument("--no-hash", action="store_true", help="skip the sha256 read-back of each copy")
    p.add_argument(
        "--dry-run", action="store_true", help="print what a run would do; write nothing"
    )
    p.add_argument("--status", action="store_true", help="the newest local and off-site sets")
    p.add_argument("--json", action="store_true", help="with --status: print JSON")
    for name, default in OFFSITE_DEFAULTS.items():
        p.add_argument("--" + name.replace("_", "-"), type=float, default=default)
    return p


def main(
    argv: list[str] | None = None,
    *,
    clock: Clock = time.time,
    sleep: Sleep = time.sleep,
) -> int:
    """Run the command line. Return the exit code.

    The tests pass ``clock`` and ``sleep`` to run the waits instantly.
    """
    args = _parser().parse_args(argv)
    backups_root = root_path(args.backups_root, "BACKUP_ROOT", "/backups")
    offsite_root = root_path(args.offsite_root, "OFFSITE_ROOT", "/offsite")
    mark_dir = root_path(args.mark_dir, "INGEST_MARK_DIR", "/data/ingest_marks")
    if args.status:
        print_offsite_status(backups_root, offsite_root, args.json)
        return 0
    stores = [s for s in STORES if not args.only or s in args.only]
    keep = resolve_keep(args.keep)
    return run_copy(
        backups_root, offsite_root, mark_dir, stores, keep, args, clock=clock, sleep=sleep
    )


if __name__ == "__main__":
    sys.exit(main())
