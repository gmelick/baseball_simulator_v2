"""operations/backup/copy_stores.py — step 4 of the data backup: DuckDB and the bundle into /backups."""

from __future__ import annotations

import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb

from bundle.versions import (
    IN_USE_PREFIX,
    PUBLISHED_MARKER,
    bundle_link,
    resolve_bundle_dir,
)
from operations.backup.common import (
    DATA_DEFAULTS,
    DUCKDB_COPY,
    PARTIAL_SUFFIX,
    WAL_SUFFIX,
    BackupError,
    Clock,
    Sleep,
    copy_file_synced,
    fsync_path,
    log_data,
)
from operations.backup.seal_set import files_under, seal_set
from operations.backup.verify_set import count_copy, count_diff, table_counts

#: The folder of the small files inside a DuckDB set.
DATA_FILES_DIR = "data_files"


Opener = Callable[..., Any]


def is_lock_error(exc: BaseException) -> bool:
    """Return True for the error DuckDB raises while another process holds the file."""
    if type(exc).__name__ != "IOException":
        return False
    msg = str(exc).lower()
    return "lock" in msg or "already open" in msg


def open_read_only(
    path: Path,
    *,
    lock_wait_s: float = DATA_DEFAULTS["lock_wait_s"],
    lock_poll_s: float = DATA_DEFAULTS["lock_poll_s"],
    opener: Opener = duckdb.connect,
    clock: Clock = time.monotonic,
    sleep: Sleep = time.sleep,
) -> Any | None:
    """Open a DuckDB file read-only. Return None when a writer holds it past the wait.

    Any error other than the lock error rises at once.
    """
    started = clock()
    while True:
        try:
            return opener(str(path), read_only=True)
        except Exception as exc:
            if not is_lock_error(exc):
                raise
            if clock() - started >= lock_wait_s:
                log_data(f"a writer still holds {path} after {lock_wait_s:.0f} s ({exc})")
                return None
            log_data(f"a writer holds {path} ({exc}); retrying in {lock_poll_s:.0f} s")
            sleep(lock_poll_s)


def start_set(root: Path, store: str, set_id: str) -> Path:
    """Create an empty ``<set_id>.partial`` folder. Return its path."""
    if (root / store / set_id).exists():
        raise BackupError(f"the {store} set {set_id} already exists")
    partial = root / store / f"{set_id}{PARTIAL_SUFFIX}"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    return partial


def backup_small_files(
    set_dir: Path,
    *,
    calibration: Path,
    prop_validation: Path,
    mark_dir: Path,
) -> list[str]:
    """Copy the small data files into ``<set>/data_files``. Return their paths in the set.

    A missing file is skipped. The ``.running`` marks describe a job, not data,
    so only the ``.last`` marks go in.
    """
    dest_dir = set_dir / DATA_FILES_DIR
    sources = [(calibration, calibration.name), (prop_validation, prop_validation.name)]
    if mark_dir.is_dir():
        sources += [(p, f"ingest_marks/{p.name}") for p in sorted(mark_dir.glob("*.last"))]
    copied: list[str] = []
    for src, name in sources:
        if not src.is_file():
            log_data(f"no {src}; skipped")
            continue
        copy_file_synced(src, dest_dir / name)
        copied.append(f"{DATA_FILES_DIR}/{name}")
    return copied


def backup_duckdb(
    root: Path,
    set_id: str,
    *,
    duckdb_path: Path,
    calibration: Path,
    prop_validation: Path,
    mark_dir: Path,
    lock_wait_s: float = DATA_DEFAULTS["lock_wait_s"],
    lock_poll_s: float = DATA_DEFAULTS["lock_poll_s"],
    opener: Opener = duckdb.connect,
    clock: Clock = time.monotonic,
    sleep: Sleep = time.sleep,
) -> Path:
    """Back up the DuckDB file and the small files into ``duckdb/<set_id>``. Return the set.

    The read-only handle stops a writer from changing the file during the
    copy. The copy must then give the same table counts.
    """
    started = time.monotonic()
    if not duckdb_path.is_file():
        raise BackupError(f"no DuckDB file at {duckdb_path}")
    con = open_read_only(
        duckdb_path,
        lock_wait_s=lock_wait_s,
        lock_poll_s=lock_poll_s,
        opener=opener,
        clock=clock,
        sleep=sleep,
    )
    if con is None:
        raise BackupError("a writer held the DuckDB file for the whole lock wait")
    wal = Path(str(duckdb_path) + WAL_SUFFIX)
    try:
        partial = start_set(root, "duckdb", set_id)
        counts = table_counts(con)
        version = str(con.execute("SELECT version()").fetchone()[0])
        copy_file_synced(duckdb_path, partial / DUCKDB_COPY)
        wal_included = wal.is_file()
        if wal_included:
            copy_file_synced(wal, partial / (DUCKDB_COPY + WAL_SUFFIX))
    finally:
        con.close()
    copy_counts = count_copy(partial / DUCKDB_COPY)
    if copy_counts != counts:
        raise BackupError(
            f"the copy's table counts differ from the source's: {count_diff(counts, copy_counts)}"
        )
    data_files = backup_small_files(
        partial, calibration=calibration, prop_validation=prop_validation, mark_dir=mark_dir
    )
    final, total, seconds = seal_set(
        root,
        "duckdb",
        set_id,
        partial,
        {
            "duckdb_version": version,
            "source_path": str(duckdb_path),
            "wal_included": wal_included,
            "counts": counts,
            "data_files": data_files,
        },
        started,
    )
    print(f"BACKUP OK duckdb {set_id} {total} bytes {seconds} s", flush=True)
    return final


def _ignore_in_use(_dir: str, names: list[str]) -> set[str]:
    """Return the app's in-use markers among ``names``, for ``copytree`` to skip."""
    return {n for n in names if n.startswith(IN_USE_PREFIX)}


def backup_bundle(root: Path, set_id: str, *, play_pool_dir: Path) -> Path:
    """Copy the published bundle version into ``bundle/<set_id>/<build id>``. Return the set."""
    started = time.monotonic()
    link = Path(bundle_link(play_pool_dir))
    if not link.is_dir():
        raise BackupError(f"no published bundle at {link}")
    source = Path(resolve_bundle_dir(str(link)))
    build_id = source.name
    partial = start_set(root, "bundle", set_id)
    shutil.copytree(source, partial / build_id, ignore=_ignore_in_use)
    for path in files_under(partial):
        fsync_path(path)
    marker = source / PUBLISHED_MARKER
    published_at = marker.read_text(encoding="utf-8").strip() if marker.is_file() else None
    final, total, seconds = seal_set(
        root,
        "bundle",
        set_id,
        partial,
        {"build_id": build_id, "source_path": str(source), "published_at": published_at},
        started,
    )
    print(f"BACKUP OK bundle {set_id} {total} bytes {seconds} s", flush=True)
    return final
