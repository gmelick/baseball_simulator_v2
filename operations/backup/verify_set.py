"""operations/backup/verify_set.py — step 5: check that a copy is right.

The data backup checks every file's size and sha256, the DuckDB copy's table
counts and a load of the bundle copy. The off-site copy checks the local set's
sizes before it copies, and keeps a destination file that already matches.
The module imports duckdb only inside ``count_copy``: the off-site copy
imports this file and must never load duckdb.
"""

from __future__ import annotations

import stat
import time
from pathlib import Path
from typing import Any

from operations.backup.common import DUCKDB_COPY, OffsiteError, human_bytes, log_data, sha256_file
from operations.backup.find_sets import FileEntry, SetInfo, find_set, read_manifest

# --- The data backup (10:00 UTC) --------------------------------------------------------------


def table_counts(con: Any) -> dict[str, int]:
    """Return the row count of every table, keyed ``schema.table``."""
    rows = con.execute(
        "SELECT schema_name, table_name FROM duckdb_tables() "
        "WHERE database_name = current_database() ORDER BY schema_name, table_name"
    ).fetchall()
    counts: dict[str, int] = {}
    for schema, table in rows:
        quoted = '"{}"."{}"'.format(schema.replace('"', '""'), table.replace('"', '""'))
        row = con.execute(f"SELECT count(*) FROM {quoted}").fetchone()
        counts[f"{schema}.{table}"] = int(row[0])
    return counts


def count_copy(path: Path) -> dict[str, int]:
    """Return the table counts of a DuckDB copy, opened read-only."""
    import duckdb  # here, not at the top: the off-site copy imports this file

    con = duckdb.connect(str(path), read_only=True)
    try:
        return table_counts(con)
    finally:
        con.close()


def _count_diff(want: dict[str, int], got: dict[str, int]) -> str:
    """Return the tables whose counts differ, as one line of text."""
    parts = []
    for key in sorted(set(want) | set(got)):
        if key not in got:
            parts.append(f"{key} missing table")
        elif key not in want:
            parts.append(f"{key} unexpected table")
        elif want[key] != got[key]:
            parts.append(f"{key} count {got[key]} != {want[key]}")
    return "; ".join(parts) or "none"


def check_hashes(
    info: SetInfo, manifest: dict[str, Any], only: set[str] | None = None
) -> list[str]:
    """Check each listed file (or each in ``only``) by size and sha256. Return the problems."""
    problems: list[str] = []
    for entry in manifest.get("files", []):
        rel = str(entry["path"])
        if only is not None and rel not in only:
            continue
        path = info.path / rel
        if not path.is_file():
            problems.append(f"{rel} is missing")
            continue
        size = path.stat().st_size
        if size != entry.get("bytes"):
            problems.append(f"{rel} size {size} != {entry.get('bytes')}")
            continue
        want = entry.get("sha256")
        if want is not None and sha256_file(path) != want:
            problems.append(f"{rel} sha256 mismatch")
    return problems


def load_bundle(path: Path) -> None:
    """Load a bundle copy with the engine-artifact loader.

    The import sits here so the backup run never loads the loader's heavy imports.
    """
    from bundle.load_bundle import EngineArtifacts

    EngineArtifacts.load(str(path))


def verify_duckdb_set(info: SetInfo) -> list[str]:
    """Check a DuckDB set: every hash, then the copy's counts. Return the problems."""
    manifest = read_manifest(info)
    problems = check_hashes(info, manifest)
    copy = info.path / DUCKDB_COPY
    if not copy.is_file():
        return [*problems, f"{DUCKDB_COPY} is missing"]
    try:
        got = count_copy(copy)
    except Exception as exc:  # a corrupt copy raises a DuckDB error of any kind
        return [*problems, f"the copy does not open: {exc}"]
    want = {str(k): int(v) for k, v in manifest.get("counts", {}).items()}
    if got != want:
        problems.append(f"table counts differ: {_count_diff(want, got)}")
    return problems


def verify_bundle_set(info: SetInfo) -> list[str]:
    """Check a bundle set: every hash, then a load of the copy. Return the problems."""
    manifest = read_manifest(info)
    problems = check_hashes(info, manifest)
    build_id = str(manifest.get("build_id") or "")
    build_dir = info.path / build_id
    if not build_id or not build_dir.is_dir():
        return [*problems, "the build id folder is missing"]
    started = time.monotonic()
    try:
        load_bundle(build_dir)
    except Exception as exc:  # the loader raises many kinds of error
        return [*problems, f"the bundle does not load: {type(exc).__name__}: {exc}"]
    log_data(f"the bundle copy {build_id} loaded in {time.monotonic() - started:.1f} s")
    return problems


def verify_set(root: Path, set_id: str) -> bool:
    """Verify the DuckDB and bundle sets ``set_id`` ('latest' is each store's newest).

    Return True when at least one set exists and every set found verifies.
    """
    checks = {"duckdb": verify_duckdb_set, "bundle": verify_bundle_set}
    found = 0
    ok = True
    for store, check in checks.items():
        info = find_set(root, store, set_id)
        if info is None:
            log_data(f"VERIFY {store}: no complete set {set_id}")
            continue
        found += 1
        problems = check(info)
        if problems:
            ok = False
            log_data(f"VERIFY FAIL {store} {info.set_id}: " + "; ".join(problems))
        else:
            log_data(f"VERIFY OK {store} {info.set_id} ({human_bytes(info.bytes)})")
    if found == 0:
        log_data(f"VERIFY FAIL: no DuckDB or bundle set {set_id}")
        return False
    return ok


# --- The off-site copy (10:30 UTC) ------------------------------------------------------------


def _file_matches(path: Path, entry: FileEntry, use_hash: bool) -> bool:
    """Return True when ``path`` has the entry's size and, with ``use_hash``, its sha256."""
    try:
        st = path.stat()
    except OSError:
        return False
    if not stat.S_ISREG(st.st_mode) or st.st_size != entry.size:
        return False
    if not use_hash or entry.sha256 is None:
        return True
    try:
        return sha256_file(path) == entry.sha256
    except OSError:
        return False


def check_source(info: SetInfo, entries: list[FileEntry]) -> None:
    """Refuse a local set whose files are missing or differ in size from its manifest."""
    for entry in entries:
        name = f"{info.store}/{info.set_id}/{entry.rel}"
        try:
            size = (info.path / entry.rel).stat().st_size
        except OSError as exc:
            raise OffsiteError(f"the local set is damaged: {name} cannot be read ({exc})") from exc
        if size != entry.size:
            raise OffsiteError(
                f"the local set is damaged: {name} has {size} bytes, its manifest says {entry.size}"
            )
