"""Build step 1: copy the current version into a new folder to build into, or discard it."""

from __future__ import annotations

import logging
import os
import shutil
from datetime import UTC, datetime

from bundle.find_version import IN_USE_PREFIX, PUBLISHED_MARKER, resolve_bundle_dir, versions_root

log = logging.getLogger("bundle_versions")


def _build_id(now: datetime | None = None) -> str:
    """The build id: the UTC time as ``YYYYMMDDTHHMMSSZ``."""
    return (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")


def _unique_dir(root: str, name: str) -> str:
    """``root/name``, or ``root/name-N`` with the first free N from 2."""
    path = os.path.join(root, name)
    n = 1
    while os.path.lexists(path):
        n += 1
        path = os.path.join(root, f"{name}-{n}")
    return path


def _ignore_markers(_dir: str, names: list[str]) -> set[str]:
    """The names a staged copy leaves out: the in-use markers, ``tmp_*`` and the published marker.

    A copied marker would make the new version look in use or published.
    """
    return {
        n
        for n in names
        if n.startswith(IN_USE_PREFIX) or n.startswith("tmp_") or n == PUBLISHED_MARKER
    }


def stage_bundle_version(link: str, *, now: datetime | None = None) -> str:
    """Create a new version folder, seeded with a copy of the current version.

    Returns the new folder. A reader sees no change until :func:`publish_bundle_version`.
    With no current bundle, the folder starts empty.
    """
    root = versions_root(link)
    os.makedirs(root, exist_ok=True)
    dest = _unique_dir(root, _build_id(now))
    if os.path.isdir(link):
        shutil.copytree(resolve_bundle_dir(link), dest, ignore=_ignore_markers)
    else:
        os.makedirs(dest)
    log.info("SIM-563: staged bundle version %s", dest)
    return dest


def discard_bundle_version(version_dir: str) -> None:
    """Delete a staged version that failed to build. The link never pointed at it."""
    shutil.rmtree(version_dir, ignore_errors=True)
    log.warning("SIM-563: discarded the failed bundle version %s", version_dir)
