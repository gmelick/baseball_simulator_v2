"""operations/backup/seal_set.py — step 6: hash every file, write the manifest last, flush, rename."""

from __future__ import annotations

import json
import os
import shutil
import socket
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from operations.backup.common import (
    MANIFEST,
    MANIFEST_TMP,
    PARTIAL_SUFFIX,
    BackupError,
    OffsiteError,
    Sleep,
    _unlink_quiet,
    fsync_fd,
    fsync_path,
    iso_utc,
    log_offsite,
    sha256_file,
)

# --- The data backup (10:00 UTC) --------------------------------------------------------------


TOOL = "operations.backup.duckdb_bundle_backup"


def _files_under(base: Path) -> list[Path]:
    """Return every file under ``base`` except its manifest, sorted."""
    return sorted(p for p in base.rglob("*") if p.is_file() and p != base / MANIFEST)


def _start_set(root: Path, store: str, set_id: str) -> Path:
    """Create an empty ``<set_id>.partial`` folder. Return its path."""
    if (root / store / set_id).exists():
        raise BackupError(f"the {store} set {set_id} already exists")
    partial = root / store / f"{set_id}{PARTIAL_SUFFIX}"
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    return partial


def _finish_set(
    root: Path,
    store: str,
    set_id: str,
    partial: Path,
    extra: dict[str, Any],
    started: float,
) -> tuple[Path, int, float]:
    """Hash every file, write the manifest last, flush, then rename the set.

    Return the final folder, its bytes and the run's seconds.
    """
    files = []
    total = 0
    paths = _files_under(partial)
    for path in paths:
        size = path.stat().st_size
        total += size
        files.append(
            {
                "path": path.relative_to(partial).as_posix(),
                "bytes": size,
                "sha256": sha256_file(path),
            }
        )
    seconds = round(time.monotonic() - started, 3)
    manifest: dict[str, Any] = {
        "store": store,
        "set": set_id,
        "created_at": iso_utc(datetime.now(UTC)),
        "seconds": seconds,
        "bytes": total,
        "host": socket.gethostname(),
        "tool": TOOL,
        "files": files,
    }
    manifest.update(extra)
    for folder in sorted({p.parent for p in paths}):
        fsync_path(folder)
    manifest_path = partial / MANIFEST
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    fsync_path(manifest_path)
    fsync_path(partial)
    final = root / store / set_id
    os.rename(partial, final)
    fsync_path(final.parent)
    return final, total, seconds


# --- The off-site copy (10:30 UTC) ------------------------------------------------------------


#: The manifest move retries while OneDrive holds the folder.
REPLACE_TRIES = 10
REPLACE_DELAY_S = 3.0


def write_manifest(
    manifest_bytes: bytes,
    dest: Path,
    *,
    tries: int = REPLACE_TRIES,
    delay_s: float = REPLACE_DELAY_S,
    sleep: Sleep = time.sleep,
) -> None:
    """Write the source manifest's bytes unchanged as ``dest/manifest.json``.

    The bytes go to ``manifest.json.tmp`` first, so a half-written manifest
    never reads as complete. The move retries on PermissionError, which
    OneDrive raises while it holds the folder. On give-up the ``.tmp`` is
    deleted and the set stays incomplete. The mirrored check compares the
    bytes, so they must not change.
    """
    tmp = dest / MANIFEST_TMP
    final = dest / MANIFEST
    try:
        with open(tmp, "wb") as fh:
            fh.write(manifest_bytes)
            fh.flush()
            fsync_fd(fh.fileno())
        for attempt in range(1, tries + 1):
            try:
                os.replace(tmp, final)
            except PermissionError as exc:
                if attempt >= tries:
                    raise OffsiteError(
                        f"the manifest move in {dest} failed {tries} times: {exc}"
                    ) from exc
                log_offsite(
                    f"the manifest move in {dest} failed ({exc}); retrying in {delay_s:.0f} s"
                )
                sleep(delay_s)
                continue
            fsync_path(dest)
            return
    except BaseException:
        _unlink_quiet(tmp)
        raise
