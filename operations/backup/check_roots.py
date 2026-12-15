"""operations/backup/check_roots.py — step 1: refuse before any write.

The data backup refuses a backup root that is missing or read-only, and a disk
that is short of space after it deletes old sets. The off-site copy refuses a
missing root, an off-site root it cannot write, two roots that are one folder,
and a disk short of space for the copies.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from operations.backup.common import GIB, human_bytes, log_data, log_offsite, unlink_quiet
from operations.backup.find_sets import complete_sets

# --- The data backup (10:00 UTC) --------------------------------------------------------------


def check_backup_root(root: Path) -> str | None:
    """Return None when the data backup may write under ``root``, else the reason it refuses."""
    if not root.is_dir() or not os.access(root, os.W_OK):
        return f"the backup root {root} is missing or cannot be written"
    return None


def free_space_for_set(
    root: Path,
    store: str,
    *,
    min_free_gb: float = 10.0,
    factor: float = 1.5,
) -> bool:
    """Return True when the backup disk has room for a new set of ``store``.

    The room needed is the larger of ``min_free_gb`` GiB and ``factor`` times
    the newest set. When the disk is short, the guard deletes the oldest set
    while more than two remain, and checks again.
    """
    while True:
        sets = complete_sets(root, store)
        newest = sets[-1].bytes if sets else 0
        needed = max(min_free_gb * GIB, factor * newest)
        free = shutil.disk_usage(root).free
        if free >= needed:
            return True
        if len(sets) <= 2:
            log_data(
                f"refused: {store} needs {human_bytes(int(needed))} free on {root}, "
                f"{human_bytes(free)} is free, and only {len(sets)} sets remain"
            )
            return False
        oldest = sets[0]
        log_data(f"short of space: deleting the oldest {store} set {oldest.set_id}")
        shutil.rmtree(oldest.path, ignore_errors=True)


# --- The off-site copy (10:30 UTC) ------------------------------------------------------------


#: The probe file that tells whether the two roots are one folder.
#: It has no leading dot, because OneDrive refuses some dot names.
PROBE_PREFIX = "offsite-probe-"


def _same_by_realpath(a: Path, b: Path) -> bool:
    """Return True when two paths resolve to one folder."""
    return os.path.realpath(a) == os.path.realpath(b)


def check_offsite_roots(
    backups_root: Path, offsite_root: Path, *, dry_run: bool = False
) -> str | None:
    """Return None when the run may go on, else the reason it refuses.

    Two mounts of one folder have different paths, so the check writes a probe
    file off-site and looks for it under the backup root. A dry run writes
    nothing and compares the real paths only.
    """
    if not backups_root.is_dir():
        return f"the backup root {backups_root} is missing"
    if not offsite_root.is_dir():
        return f"the off-site root {offsite_root} is missing"
    if _same_by_realpath(backups_root, offsite_root):
        return f"the two roots are one folder ({backups_root})"
    if dry_run:
        return None
    if not os.access(offsite_root, os.W_OK):
        return f"the off-site root {offsite_root} cannot be written"
    probe = offsite_root / f"{PROBE_PREFIX}{os.getpid()}.tmp"
    try:
        probe.write_bytes(b"")
    except OSError as exc:
        return f"the off-site root {offsite_root} cannot be written ({exc})"
    try:
        if (backups_root / probe.name).exists():
            return (
                f"the two roots are one folder (the probe {probe.name} shows under {backups_root})"
            )
    finally:
        unlink_quiet(probe)
    return None


def free_space_for_copies(
    offsite_root: Path, needed_bytes: int, *, min_free_gb: float, factor: float
) -> bool:
    """Return True when the off-site disk has room for ``needed_bytes``.

    The room needed is the larger of ``min_free_gb`` GiB and ``factor`` times
    the bytes. The check reads the local disk, because the container cannot
    see the OneDrive quota.
    """
    needed = max(min_free_gb * GIB, factor * needed_bytes)
    free = shutil.disk_usage(offsite_root).free
    log_offsite(
        f"the copy needs {human_bytes(int(needed))} free and {human_bytes(free)} is free "
        f"under {offsite_root} (the local disk, not the OneDrive quota)"
    )
    return free >= needed
