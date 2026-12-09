"""operations/backup/restore_set.py — repair: put a DuckDB or bundle set back."""

from __future__ import annotations

import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

from bundle.find_version import bundle_link, versions_root
from bundle.publish_version import publish_bundle_version
from operations.backup.common import (
    DUCKDB_COPY,
    SET_ID_FORMAT,
    WAL_SUFFIX,
    BackupError,
    copy_file_synced,
    fsync_path,
    log_data,
)
from operations.backup.find_sets import find_set, read_manifest
from operations.backup.verify_set import check_hashes


def restore_duckdb(root: Path, set_id: str, *, duckdb_path: Path) -> None:
    """Put a DuckDB set back onto the live path with ``os.replace``.

    Stop every DuckDB reader first and restart the app after, because an open
    reader keeps reading the old file.
    """
    info = find_set(root, "duckdb", set_id)
    if info is None:
        raise BackupError(f"no complete DuckDB set {set_id}")
    manifest = read_manifest(info)
    src = info.path / DUCKDB_COPY
    src_wal = info.path / (DUCKDB_COPY + WAL_SUFFIX)
    names = {DUCKDB_COPY} | ({src_wal.name} if src_wal.is_file() else set())
    problems = check_hashes(info, manifest, only=names)
    if problems or not src.is_file():
        raise BackupError("the set fails its check: " + ("; ".join(problems) or "no copy"))
    live_wal = Path(str(duckdb_path) + WAL_SUFFIX)
    tmp = Path(str(duckdb_path) + ".restore-tmp")
    tmp_wal = Path(str(live_wal) + ".restore-tmp")
    copy_file_synced(src, tmp)
    if src_wal.is_file():
        copy_file_synced(src_wal, tmp_wal)
    if live_wal.exists():
        # The live WAL belongs to the old file; replayed onto the restored one, it corrupts it.
        aside = Path(f"{live_wal}.pre-restore-{datetime.now(UTC).strftime(SET_ID_FORMAT)}")
        os.replace(live_wal, aside)
        log_data(f"moved the live WAL aside to {aside}")
    os.replace(tmp, duckdb_path)
    if src_wal.is_file():
        os.replace(tmp_wal, live_wal)
    fsync_path(duckdb_path.parent)
    log_data(f"RESTORE OK duckdb {info.set_id} -> {duckdb_path}; restart the app now")


def restore_bundle(root: Path, set_id: str, *, play_pool_dir: Path, force: bool = False) -> Path:
    """Copy a bundle set back as a version and publish it. Return the version folder."""
    info = find_set(root, "bundle", set_id)
    if info is None:
        raise BackupError(f"no complete bundle set {set_id}")
    manifest = read_manifest(info)
    build_id = str(manifest.get("build_id") or "")
    src = info.path / build_id
    if not build_id or not src.is_dir():
        raise BackupError(f"the bundle set {info.set_id} has no build id folder")
    problems = check_hashes(info, manifest)
    if problems:
        raise BackupError("the set fails its check: " + "; ".join(problems))
    link = Path(bundle_link(play_pool_dir))
    dest = Path(versions_root(str(link))) / build_id
    if dest.exists() and not force:
        raise BackupError(f"{dest} exists; pass --force to copy over it")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest, dirs_exist_ok=True)
    publish_bundle_version(str(link), str(dest))
    log_data(f"RESTORE OK bundle {info.set_id} -> {dest} (published)")
    return dest
