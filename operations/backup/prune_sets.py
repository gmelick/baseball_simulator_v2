"""operations/backup/prune_sets.py — step 7: dead folders first, old sets last."""

from __future__ import annotations

import shutil
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from operations.backup.common import MANIFEST, PARTIAL_SUFFIX, log_data, log_offsite
from operations.backup.find_sets import broken_sets, complete_sets, read_manifest_file

# --- Both jobs ---------------------------------------------------------------------------------


def prune_victims(sets: list[tuple[datetime, str]], keep: int, protect: set[str]) -> list[str]:
    """Return the set ids to prune: all but the newest ``keep``, never one in ``protect``."""
    ordered = sorted(sets)
    keep_ids = {set_id for _, set_id in ordered[-keep:]} if keep > 0 else set()
    return [set_id for _, set_id in ordered if set_id not in keep_ids and set_id not in protect]


# --- The data backup (10:00 UTC) --------------------------------------------------------------


def clear_partials(root: Path, stores: Iterable[str]) -> list[Path]:
    """Delete every ``*.partial`` set of the stores. Return the deleted folders.

    The scheduler never overlaps two runs, so a partial set at the start of a
    run is always dead.
    """
    removed: list[Path] = []
    for store in stores:
        store_dir = root / store
        if not store_dir.is_dir():
            continue
        for entry in sorted(store_dir.iterdir()):
            if entry.name.endswith(PARTIAL_SUFFIX):
                shutil.rmtree(entry, ignore_errors=True)
                removed.append(entry)
                log_data(f"deleted the dead partial set {store}/{entry.name}")
    return removed


def prune_sets(root: Path, store: str, keep: int, current: str | None) -> list[str]:
    """Keep the newest ``keep`` sets of ``store``, and ``current`` always. Return the deleted ids.

    A broken set (its manifest does not read) is neither counted nor deleted; the
    run logs it for a person to check.
    """
    for path in broken_sets(root, store):
        log_data(f"the {store} set {path.name} has a manifest that does not read; prune leaves it")
    sets = complete_sets(root, store)
    by_id = {s.set_id: s for s in sets}
    protect = {current} if current is not None else set()
    removed = prune_victims([(s.created_at, s.set_id) for s in sets], keep, protect)
    for set_id in removed:
        shutil.rmtree(by_id[set_id].path, ignore_errors=True)
        log_data(f"pruned the {store} set {set_id}")
    return removed


# --- The off-site copy (10:30 UTC) ------------------------------------------------------------


def dead_folders(offsite_root: Path, store: str, wanted: set[str]) -> list[Path]:
    """Return the dead off-site folders of ``store`` that no wanted set needs.

    A folder is dead when it ends in ``.partial`` or has no manifest that reads.
    The local set is the truth, so a broken off-site copy is safe to delete. A
    wanted set's dead folder is left for the copy to resume.
    """
    try:
        entries = sorted((offsite_root / store).iterdir())
    except OSError:
        return []
    dead: list[Path] = []
    for entry in entries:
        if not entry.is_dir() or entry.name in wanted:
            continue
        if entry.name.endswith(PARTIAL_SUFFIX) or read_manifest_file(entry) is None:
            dead.append(entry)
    return dead


def clean_dead_folders(offsite_root: Path, store: str, wanted: set[str]) -> list[str]:
    """Delete the dead off-site folders of ``store``. Return their names."""
    removed: list[str] = []
    for entry in dead_folders(offsite_root, store, wanted):
        shutil.rmtree(entry, ignore_errors=True)
        removed.append(entry.name)
        if entry.exists():
            log_offsite(f"the dead off-site folder {store}/{entry.name} stays: a file is held")
        else:
            log_offsite(f"deleted the dead off-site folder {store}/{entry.name}")
    return removed


def prune_offsite(offsite_root: Path, store: str, keep: int, protect: set[str]) -> list[str]:
    """Keep the newest ``keep`` off-site sets of ``store``. Return the pruned ids.

    A set in ``protect`` is never pruned; otherwise the next night copies it
    back. The manifest goes first, so a half-deleted set never reads as
    complete. A file OneDrive still holds stays until the next dead-folder clean.
    """
    sets = complete_sets(offsite_root, store)
    by_id = {s.set_id: s for s in sets}
    removed: list[str] = []
    for set_id in prune_victims([(s.created_at, s.set_id) for s in sets], keep, protect):
        info = by_id[set_id]
        try:
            (info.path / MANIFEST).unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            log_offsite(
                f"could not prune the off-site {store} set {set_id} ({exc}); the next run retries"
            )
            continue
        shutil.rmtree(info.path, ignore_errors=True)
        removed.append(set_id)
        if info.path.exists():
            log_offsite(
                f"pruned the off-site {store} set {set_id}; a held file keeps its folder "
                "until the next run's dead-folder clean"
            )
        else:
            log_offsite(f"pruned the off-site {store} set {set_id}")
    return removed
