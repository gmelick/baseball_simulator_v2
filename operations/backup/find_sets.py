"""operations/backup/find_sets.py — step 3: the complete sets, and the work to do.

The backup root holds one folder per store (``postgres``, ``duckdb``,
``bundle``). Each store holds one folder per set, named by the run's UTC start
time. A set is complete only when its ``manifest.json`` reads as a JSON
object; the writer writes it last. A ``.partial`` folder is a set in progress
or one a dead run left. A set whose manifest does not read is broken: no
lister counts it, and no prune deletes it.

Each job reads a manifest its own way: ``read_manifest`` for the data backup,
``read_manifest_bytes`` for the off-site copy. Both refuse a file path outside
the set through ``outside_set``.

The API's backup-age gauge imports this module through ``report_status``, so
it is pure standard library and never imports duckdb.
"""

from __future__ import annotations

import json
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from operations.backup.common import (
    MANIFEST,
    MANIFEST_TMP,
    PARTIAL_SUFFIX,
    SET_ID_FORMAT,
    BackupError,
    OffsiteError,
)

# --- Both jobs ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class SetInfo:
    """One complete backup set of one store."""

    store: str
    set_id: str
    path: Path
    created_at: datetime
    bytes: int


def parse_set_id(set_id: str) -> datetime | None:
    """Return the UTC time a set id names, or None when the name is not a set id."""
    try:
        return datetime.strptime(set_id, SET_ID_FORMAT).replace(tzinfo=UTC)
    except ValueError:
        return None


def _parse_created_at(value: object) -> datetime | None:
    """Return a manifest's ``created_at`` as a UTC time, or None when it does not parse."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def read_manifest_file(path: Path) -> dict[str, object] | None:
    """Return the manifest in the set folder ``path``, or None when it is missing or does not read.

    A manifest reads when it parses as a JSON object.
    """
    try:
        loaded = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return loaded if isinstance(loaded, dict) else None


def outside_set(rel: str) -> bool:
    """Return True when a manifest's file path leaves its set folder or names the manifest.

    The rule refuses an absolute path, a path with ``..``, and the manifest's own
    name or its temporary name. It reads the path as a POSIX path, as the jobs
    write it. Both jobs' manifest readers call it (SIM-663).
    """
    pure = PurePosixPath(rel)
    return pure.is_absolute() or ".." in pure.parts or rel in (MANIFEST, MANIFEST_TMP)


def _read_set(store: str, path: Path) -> SetInfo | None:
    """Return the set in ``path``, or None when it is not a complete set."""
    manifest = read_manifest_file(path)
    if manifest is None:
        return None
    created_at = _parse_created_at(manifest.get("created_at")) or parse_set_id(path.name)
    if created_at is None:
        return None
    size = manifest.get("bytes")
    return SetInfo(
        store=store,
        set_id=path.name,
        path=path,
        created_at=created_at,
        bytes=int(size) if isinstance(size, int | float) else 0,
    )


def broken_sets(root: Path, store: str) -> list[Path]:
    """Return the set folders of ``store`` whose manifest exists but does not read."""
    try:
        entries = sorted((Path(root) / store).iterdir())
    except OSError:
        return []
    return [
        entry
        for entry in entries
        if entry.is_dir()
        and not entry.name.endswith(PARTIAL_SUFFIX)
        and (entry / MANIFEST).is_file()
        and read_manifest_file(entry) is None
    ]


def complete_sets(root: Path, store: str) -> list[SetInfo]:
    """Return every complete set of ``store`` under ``root``, the oldest first."""
    store_dir = Path(root) / store
    try:
        entries = list(store_dir.iterdir())
    except OSError:
        return []
    sets: list[SetInfo] = []
    for entry in entries:
        if entry.name.endswith(PARTIAL_SUFFIX) or not entry.is_dir():
            continue
        info = _read_set(store, entry)
        if info is not None:
            sets.append(info)
    sets.sort(key=lambda s: (s.created_at, s.set_id))
    return sets


def newest_complete_set(root: Path, store: str) -> SetInfo | None:
    """Return the newest complete set of ``store``, or None when there is none."""
    sets = complete_sets(root, store)
    return sets[-1] if sets else None


# --- The data backup (10:00 UTC) --------------------------------------------------------------


def find_set(root: Path, store: str, set_id: str) -> SetInfo | None:
    """Return the complete set ``set_id`` of ``store`` ('latest' is the newest), or None."""
    if set_id == "latest":
        return newest_complete_set(root, store)
    for info in complete_sets(root, store):
        if info.set_id == set_id:
            return info
    return None


def read_manifest(info: SetInfo) -> dict[str, Any]:
    """Return the manifest of a complete set. Raise BackupError when it does not read.

    Every file entry must name a path inside the set (``outside_set``), so the
    checks that follow never meet a malformed entry or read a file outside the set.
    """
    name = f"{info.store}/{info.set_id}"
    loaded = read_manifest_file(info.path)
    if loaded is None:
        raise BackupError(f"the manifest of {name} does not read")
    files = loaded.get("files", [])
    if not isinstance(files, list) or not all(
        isinstance(e, dict) and isinstance(e.get("path"), str) and e["path"] for e in files
    ):
        raise BackupError(f"the manifest of {name} has a bad file list")
    for entry in files:
        if outside_set(entry["path"]):
            raise BackupError(
                f"the manifest of {name} lists a path outside the set: {entry['path']}"
            )
    counts = loaded.get("counts", {})
    if not isinstance(counts, dict):
        raise BackupError(f"the manifest of {name} has bad table counts")
    return loaded


def recent_sets(
    root: Path, stores: Sequence[str], *, window_s: float, now: float
) -> dict[str, str]:
    """Return ``{store: set id}`` for each store whose newest set is under ``window_s`` old.

    A crash rerun skips those stores. A window of 0 or less turns the check off.
    """
    if window_s <= 0:
        return {}
    done: dict[str, str] = {}
    for store in stores:
        info = newest_complete_set(root, store)
        if info is None:
            continue
        # The set id is the run's start time, on the clock ``now`` reads.
        started = parse_set_id(info.set_id) or info.created_at
        if 0 <= now - started.timestamp() < window_s:
            done[store] = info.set_id
    return done


# --- The off-site copy (10:30 UTC) ------------------------------------------------------------


@dataclass(frozen=True)
class FileEntry:
    """One file of a set, as its manifest lists it."""

    rel: str
    size: int
    sha256: str | None


def read_manifest_bytes(set_dir: Path) -> tuple[bytes, list[FileEntry]]:
    """Return a set's manifest as its bytes and its file list.

    Raise OSError when the manifest cannot be read, and OffsiteError when it
    does not parse or lists a path outside the set.
    """
    raw = (set_dir / MANIFEST).read_bytes()
    try:
        loaded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise OffsiteError(f"the manifest of {set_dir} does not parse: {exc}") from exc
    if not isinstance(loaded, dict) or not isinstance(loaded.get("files"), list):
        raise OffsiteError(f"the manifest of {set_dir} has no file list")
    entries: list[FileEntry] = []
    for item in loaded["files"]:
        rel = item.get("path") if isinstance(item, dict) else None
        size = item.get("bytes") if isinstance(item, dict) else None
        if (
            not isinstance(rel, str)
            or not rel
            or isinstance(size, bool)
            or not isinstance(size, int)
        ):
            raise OffsiteError(f"the manifest of {set_dir} has a bad file entry: {item!r}")
        if outside_set(rel):
            raise OffsiteError(f"the manifest of {set_dir} lists a path outside the set: {rel}")
        sha = item.get("sha256")
        entries.append(FileEntry(rel=rel, size=size, sha256=sha if isinstance(sha, str) else None))
    return raw, entries


def is_mirrored(info: SetInfo, dest: Path) -> bool:
    """Return True when ``dest`` holds a complete copy of the local set ``info``.

    The check uses the manifest bytes and each file's size, never a hash: a
    stat does not download an online-only OneDrive file.
    """
    try:
        want, entries = read_manifest_bytes(info.path)
        got = (dest / MANIFEST).read_bytes()
    except (OSError, OffsiteError):
        return False
    if got != want:
        return False
    for entry in entries:
        try:
            st = (dest / entry.rel).stat()
        except OSError:
            return False
        if not stat.S_ISREG(st.st_mode) or st.st_size != entry.size:
            return False
    return True


@dataclass(frozen=True)
class StorePlan:
    """The wanted sets of one store, and the ones among them that need a copy."""

    store: str
    wanted: list[SetInfo]
    work: list[SetInfo]


def plan_store(backups_root: Path, offsite_root: Path, store: str, keep: int) -> StorePlan:
    """Return the newest ``keep`` local sets of ``store`` and the ones not yet mirrored."""
    wanted = complete_sets(backups_root, store)[-keep:]
    work = [i for i in wanted if not is_mirrored(i, offsite_root / store / i.set_id)]
    return StorePlan(store=store, wanted=wanted, work=work)
