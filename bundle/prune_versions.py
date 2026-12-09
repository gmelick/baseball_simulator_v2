"""Build step 4: delete the old versions; keep the newest three and any version in use."""

from __future__ import annotations

import logging
import os
import shutil

from bundle.find_version import (
    IN_USE_PREFIX,
    LEGACY_PREFIX,
    PUBLISHED_MARKER,
    resolve_bundle_dir,
    versions_root,
)

log = logging.getLogger("bundle_versions")


#: The versions :func:`prune_bundle_versions` keeps; it keeps the marked versions too.
KEEP_VERSIONS = 3


def _version_order(name: str) -> tuple[int, str]:
    """The sort key of a version folder: legacy folders first, then by build id."""
    return (0 if name.startswith(LEGACY_PREFIX) else 1, name)


def _in_use(version_dir: str) -> bool:
    """True when the version holds an in-use marker."""
    try:
        return any(n.startswith(IN_USE_PREFIX) for n in os.listdir(version_dir))
    except OSError:
        return False


def _published(name: str, path: str) -> bool:
    """True for a legacy folder or a version that holds the published marker."""
    return name.startswith(LEGACY_PREFIX) or os.path.exists(os.path.join(path, PUBLISHED_MARKER))


def prune_bundle_versions(link: str, keep: int = KEEP_VERSIONS) -> list[str]:
    """Delete old versions and dead builds. Returns the deleted folders.

    * The prune keeps a PUBLISHED version that is among the newest ``keep``, is the
      current one, or carries an in-use marker.
    * An UNPUBLISHED folder older than the current version is a build whose process
      died before it published (a segfault skips the clean-up). The prune deletes it.
      An unpublished folder newer than the current one may be a build in progress, so
      it stays.
    """
    root = versions_root(link)
    if not os.path.isdir(root):
        return []
    current = resolve_bundle_dir(link)
    current_key = _version_order(os.path.basename(current))
    names = sorted(
        (n for n in os.listdir(root) if os.path.isdir(os.path.join(root, n))),
        key=_version_order,
    )
    published = [n for n in names if _published(n, os.path.join(root, n))]
    keep_names = set(published[-keep:]) if keep > 0 else set()
    removed: list[str] = []
    for name in names:
        path = os.path.join(root, name)
        if os.path.realpath(path) == current or _in_use(path) or name in keep_names:
            continue
        if name not in published and _version_order(name) > current_key:
            continue  # maybe a build in progress
        shutil.rmtree(path, ignore_errors=True)
        removed.append(path)
        log.info("SIM-563: pruned bundle version %s", path)
    return removed
