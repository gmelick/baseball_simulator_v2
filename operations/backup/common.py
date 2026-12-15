"""operations/backup/common.py — what the two backup jobs share.

The layout of a backup root, each job's default waits, the two error types,
the clock, the two loggers and the file helpers. The module is pure standard
library: the off-site copy and the API import it, and neither may load duckdb.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

GIB = 1024**3
CHUNK = 8 * 1024 * 1024

#: A clock returns epoch seconds; a sleep waits. The tests pass fakes of both.
Clock = Callable[[], float]
Sleep = Callable[[float], object]


#: The three stores, in the order the reports list them.
STORES = ("postgres", "duckdb", "bundle")

#: The file that marks a set as complete.
MANIFEST = "manifest.json"


#: The manifest goes here first, then moves over ``manifest.json``.
MANIFEST_TMP = MANIFEST + ".tmp"


#: The suffix of a set in progress.
PARTIAL_SUFFIX = ".partial"

#: The format of a set id: the run's UTC start time.
SET_ID_FORMAT = "%Y%m%dT%H%M%SZ"


#: The DuckDB copy inside a set. DuckDB finds its WAL at ``<file>.wal``.
DUCKDB_COPY = "baseball_sim.duckdb"
WAL_SUFFIX = ".wal"


#: The data backup's default times, in seconds: its waits, its DuckDB lock wait and its
#: rerun window. Each one has a command-line flag.
DATA_DEFAULTS: dict[str, float] = {
    "grace_s": 60.0,
    "wait_s": 7200.0,
    "poll_s": 60.0,
    "stale_s": 21600.0,
    "lock_wait_s": 1800.0,
    "lock_poll_s": 60.0,
    "rerun_window_s": 3600.0,
}


#: The off-site copy's default waits, in seconds. Each one has a command-line flag.
#: ``lock_stale_s`` is the age at which a lock reads as stale.
OFFSITE_DEFAULTS: dict[str, float] = {
    "grace_s": 0.0,
    "wait_s": 7200.0,
    "poll_s": 60.0,
    "stale_s": 21600.0,
    "lock_stale_s": 21600.0,
}


class BackupError(RuntimeError):
    """A store's backup, verify or restore failed. The message says why."""


class OffsiteError(RuntimeError):
    """A store's off-site copy failed. The message says why."""


def iso_utc(dt: datetime) -> str:
    """Return a time as ``YYYY-MM-DDTHH:MM:SSZ`` in UTC."""
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def log_data(message: str) -> None:
    """Print one line of the data backup's log, with a UTC stamp."""
    print(f"[backup-data {iso_utc(datetime.now(UTC))}] {message}", flush=True)


def log_offsite(message: str) -> None:
    """Print one line of the off-site copy's log, with a UTC stamp."""
    print(f"[backup-offsite {iso_utc(datetime.now(UTC))}] {message}", flush=True)


def root_path(flag: Path | None, env: str, default: str) -> Path:
    """Return the flag's path, else the variable ``env``, else ``default``."""
    return flag or Path(os.environ.get(env) or default)


def env_float(name: str, default: float) -> float:
    """Return the variable ``name`` as a float, or ``default`` when unset or bad."""
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def human_bytes(n: int) -> str:
    """Return a size as text, in the largest unit up to GiB that keeps it at 1 or more."""
    size = float(n)
    if size < 1024:
        return f"{int(size)} B"
    for unit in ("KiB", "MiB", "GiB"):
        size /= 1024
        if size < 1024 or unit == "GiB":
            break
    return f"{size:.1f} {unit}"


def sha256_file(path: Path) -> str:
    """Return a file's sha256, read in chunks because the DuckDB file is gigabytes."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def fsync_fd(fd: int) -> None:
    """Flush an open file to the disk.

    A file system that cannot fsync must not stop a backup, so the error is
    ignored. The read-back hash checks the copy.
    """
    try:
        os.fsync(fd)
    except OSError:
        pass


def fsync_path(path: Path) -> None:
    """Flush a file, or a folder's entries, to the disk."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return  # Windows cannot open a folder; there is nothing to flush there
    try:
        fsync_fd(fd)
    finally:
        os.close(fd)


def copy_file_synced(src: Path, dest: Path) -> None:
    """Copy one file and flush the copy to the disk."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    fsync_path(dest)


def unlink_quiet(path: Path) -> None:
    """Delete a file; ignore an error."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
