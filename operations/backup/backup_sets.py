"""operations/backup/backup_sets.py — which backup sets exist, and how old they are.

The backup root holds one folder per store (``postgres``, ``duckdb``,
``bundle``), and ``drills`` for the restore drill's reports. Each store holds
one folder per set, named by the run's UTC start time (``%Y%m%dT%H%M%SZ``). A
set is complete only when its ``manifest.json`` exists and reads as a JSON
object; the writer writes it last. A ``.partial`` folder is a set in progress
or one a dead run left. A set whose manifest does not read is broken: no
reader counts it, and no prune deletes it.

The API imports this module for its backup-age gauges, so it is pure standard
library and never imports duckdb.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

#: The three stores, in the order the reports list them.
STORES = ("postgres", "duckdb", "bundle")

#: The file that marks a set as complete.
MANIFEST = "manifest.json"

#: The suffix of a set in progress.
PARTIAL_SUFFIX = ".partial"

#: The format of a set id: the run's UTC start time.
SET_ID_FORMAT = "%Y%m%dT%H%M%SZ"

#: The folder under a backup root that holds the restore drill's reports.
DRILLS = "drills"

#: A folder with no passed drill in this many days is overdue: the schedule
#: drills each folder once a month.
DRILL_DUE_DAYS = 35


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


def newest_complete_sets(root: Path) -> dict[str, SetInfo | None]:
    """Return the newest complete set of each store (None for a store with none)."""
    return {store: newest_complete_set(root, store) for store in STORES}


def age_hours(info: SetInfo | None, now: datetime) -> float:
    """Return the hours from the set's creation to ``now``, or -1.0 when there is no set."""
    if info is None:
        return -1.0
    return (now - info.created_at).total_seconds() / 3600.0


@dataclass(frozen=True)
class DrillInfo:
    """The newest restore drill report under one backup root."""

    drill_id: str
    started_at: datetime
    #: PASS, FAIL, REFUSED, CRASHED, or UNREADABLE for a report that does not parse.
    verdict: str


def _verdict(path: Path) -> str:
    """Return the verdict of one drill report."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "UNREADABLE"
    if not isinstance(report, dict):
        return "UNREADABLE"
    if report.get("refused"):
        return "REFUSED"
    if report.get("crashed"):
        return "CRASHED"
    return "PASS" if report.get("ok") is True else "FAIL"


def drill_reports(root: Path) -> list[DrillInfo]:
    """Return every drill report in ``root/drills``, the oldest first.

    The drill names each report by its UTC start time.
    """
    dated = sorted(
        (started, path)
        for path in (Path(root) / DRILLS).glob("*.json")
        if (started := parse_set_id(path.stem)) is not None
    )
    return [DrillInfo(path.stem, started, _verdict(path)) for started, path in dated]


def newest_drill(root: Path) -> DrillInfo | None:
    """Return the newest drill report in ``root/drills``, or None when there is none."""
    reports = drill_reports(root)
    return reports[-1] if reports else None


def drill_line(root: Path, now: datetime) -> str:
    """Return the status line of the newest drill under ``root``.

    The line ends OVERDUE when no drill passed in the last ``DRILL_DUE_DAYS``,
    so a run of refusals still shows as overdue.
    """
    reports = drill_reports(root)
    if not reports:
        return "  drill    none"
    newest = reports[-1]
    days = (now - newest.started_at).total_seconds() / 86400.0
    passes = [r.started_at for r in reports if r.verdict == "PASS"]
    due = timedelta(days=DRILL_DUE_DAYS)
    late = (
        ""
        if passes and now - passes[-1] <= due
        else f"  OVERDUE (no pass in {DRILL_DUE_DAYS} days)"
    )
    return f"  drill    {newest.drill_id}  {newest.verdict}  age {days:.1f} d{late}"
