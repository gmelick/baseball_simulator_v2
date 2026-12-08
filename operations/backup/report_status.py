"""operations/backup/report_status.py — step 8: each store's newest set, its age, and the drills.

The API's backup-age gauges import this module, so it is pure standard
library and never imports duckdb.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from operations.backup.common import STORES, human_bytes, iso_utc
from operations.backup.find_sets import (
    SetInfo,
    complete_sets,
    is_mirrored,
    newest_complete_set,
    parse_set_id,
)

# --- Both jobs ---------------------------------------------------------------------------------


#: The folder under a backup root that holds the restore drill's reports.
DRILLS = "drills"

#: A folder with no passed drill in this many days is overdue: the schedule
#: drills each folder once a month.
DRILL_DUE_DAYS = 35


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


# --- The data backup (10:00 UTC) --------------------------------------------------------------


def local_status_rows(root: Path, now: datetime | None = None) -> dict[str, dict[str, Any] | None]:
    """Return the newest complete set of each store, as plain data."""
    now = now or datetime.now(UTC)
    rows: dict[str, dict[str, Any] | None] = {}
    for store in STORES:
        sets = complete_sets(root, store)
        if not sets:
            rows[store] = None
            continue
        info = sets[-1]
        rows[store] = {
            "set": info.set_id,
            "created_at": iso_utc(info.created_at),
            "age_hours": round(age_hours(info, now), 2),
            "bytes": info.bytes,
            "sets": len(sets),
        }
    return rows


def print_local_status(root: Path, as_json: bool) -> None:
    """Print the newest set of every store, as text or as JSON."""
    rows = local_status_rows(root)
    if as_json:
        print(json.dumps(rows, indent=2, sort_keys=True))
        return
    print(f"backups under {root}")
    for store, row in rows.items():
        if row is None:
            print(f"  {store:<8} none")
            continue
        print(
            f"  {store:<8} {row['set']}  created {row['created_at']}  "
            f"age {row['age_hours']:.1f} h  {human_bytes(row['bytes'])}  ({row['sets']} sets)"
        )
    print(drill_line(root, datetime.now(UTC)))


# --- The off-site copy (10:30 UTC) ------------------------------------------------------------


def offsite_status_rows(
    backups_root: Path, offsite_root: Path, now: datetime | None = None
) -> dict[str, dict[str, Any]]:
    """Return, per store, the newest local set, the newest off-site set, and whether it is mirrored."""
    now = now or datetime.now(UTC)
    rows: dict[str, dict[str, Any]] = {}
    for store in STORES:
        local = newest_complete_set(backups_root, store)
        off_sets = complete_sets(offsite_root, store)
        newest = off_sets[-1] if off_sets else None
        mirrored = local is not None and is_mirrored(local, offsite_root / store / local.set_id)
        rows[store] = {
            "local": None
            if local is None
            else {"set": local.set_id, "created_at": iso_utc(local.created_at)},
            "offsite": None
            if newest is None
            else {
                "set": newest.set_id,
                "created_at": iso_utc(newest.created_at),
                "age_hours": round(age_hours(newest, now), 2),
                "bytes": newest.bytes,
                "sets": len(off_sets),
            },
            "mirrored": mirrored,
        }
    return rows


def print_offsite_status(backups_root: Path, offsite_root: Path, as_json: bool) -> None:
    """Print the status rows as text or as JSON."""
    rows = offsite_status_rows(backups_root, offsite_root)
    if as_json:
        print(json.dumps(rows, indent=2, sort_keys=True))
        return
    print(f"off-site copies under {offsite_root} (local sets under {backups_root})")
    for store, row in rows.items():
        local, off = row["local"], row["offsite"]
        local_text = local["set"] if local else "-"
        off_text = (
            f"{off['set']}  age {off['age_hours']:.1f} h  {human_bytes(off['bytes'])}  "
            f"({off['sets']} sets)"
            if off
            else "-"
        )
        verdict = "none" if local is None else ("MIRRORED" if row["mirrored"] else "BEHIND")
        print(f"  {store:<8} local {local_text}  off-site {off_text}  {verdict}")
    print(drill_line(offsite_root, datetime.now(UTC)))
