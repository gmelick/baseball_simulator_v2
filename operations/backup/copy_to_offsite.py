"""operations/backup/copy_to_offsite.py — step 4 of the off-site copy: one set into /offsite, file by file."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path

from operations.backup.common import (
    CHUNK,
    MANIFEST,
    OffsiteError,
    Sleep,
    fsync_fd,
    fsync_path,
    sha256_file,
)
from operations.backup.find_sets import SetInfo, read_manifest_bytes
from operations.backup.seal_set import write_manifest
from operations.backup.verify_set import _file_matches, check_source


@dataclass(frozen=True)
class CopyResult:
    """What one set copy did: files copied, files kept, bytes and seconds."""

    copied: int
    kept: int
    size: int
    seconds: float


def copy_and_hash(src: Path, dest: Path) -> str:
    """Copy ``src`` to ``dest`` and flush it. Return the sha256 of the bytes read.

    The source is read once. The copy uses plain reads and writes, because
    ``shutil.copyfile`` uses ``sendfile``, which is unpredictable over the
    Docker Desktop bind mount.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with open(src, "rb") as fin, open(dest, "wb") as fout:
        while chunk := fin.read(CHUNK):
            digest.update(chunk)
            fout.write(chunk)
        fout.flush()
        fsync_fd(fout.fileno())
    return digest.hexdigest()


def copy_set(
    info: SetInfo,
    offsite_root: Path,
    *,
    use_hash: bool = True,
    sleep: Sleep = time.sleep,
) -> CopyResult:
    """Copy one local set into ``offsite_root/<store>/<set id>``, the manifest last.

    Only the files the manifest lists are copied. A destination file that
    already matches is kept, so a rerun resumes a crashed copy.
    """
    started = time.monotonic()
    manifest_bytes, entries = read_manifest_bytes(info.path)
    check_source(info, entries)
    dest = offsite_root / info.store / info.set_id
    dest.mkdir(parents=True, exist_ok=True)
    # Delete an older manifest, so the folder reads as incomplete during the copy.
    (dest / MANIFEST).unlink(missing_ok=True)
    copied = kept = 0
    for entry in entries:
        name = f"{info.store}/{info.set_id}/{entry.rel}"
        target = dest / entry.rel
        if _file_matches(target, entry, use_hash):
            kept += 1
            continue
        digest = copy_and_hash(info.path / entry.rel, target)
        if entry.sha256 is not None and digest != entry.sha256:
            raise OffsiteError(
                f"the local set is damaged: {name} does not match its manifest sha256"
            )
        if use_hash and sha256_file(target) != digest:
            raise OffsiteError(f"the read-back of {name} does not match the source")
        copied += 1
    for folder in sorted({(dest / e.rel).parent for e in entries}):
        fsync_path(folder)
    write_manifest(manifest_bytes, dest, sleep=sleep)
    return CopyResult(
        copied=copied, kept=kept, size=info.bytes, seconds=round(time.monotonic() - started, 3)
    )
