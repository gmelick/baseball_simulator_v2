"""Build step 3: point the bundle link at a finished version in one step."""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

from bundle.find_version import LEGACY_PREFIX, PUBLISHED_MARKER, versions_root
from bundle.stage_version import _build_id, _unique_dir

log = logging.getLogger("bundle_versions")


def convert_legacy_bundle(link: str, *, now: datetime | None = None) -> None:
    """Move a legacy real folder under the versions folder and link to it.

    The app calls this at boot, before it pins a version, so the pin always names
    a version folder; :func:`publish_bundle_version` calls it too.
    """
    if os.path.islink(link) or not os.path.isdir(link):
        return
    root = versions_root(link)
    os.makedirs(root, exist_ok=True)
    dest = _unique_dir(root, LEGACY_PREFIX + _build_id(now))
    os.rename(link, dest)
    os.symlink(os.path.relpath(dest, os.path.dirname(os.path.abspath(link))), link)
    log.info("SIM-563: converted the legacy bundle folder to version %s", dest)


def publish_bundle_version(link: str, version_dir: str) -> None:
    """Point ``link`` at ``version_dir`` in one atomic step."""
    convert_legacy_bundle(link)
    parent = os.path.dirname(os.path.abspath(link))
    tmp = os.path.abspath(link) + ".tmp-link"
    if os.path.lexists(tmp):
        os.remove(tmp)
    os.symlink(os.path.relpath(os.path.abspath(version_dir), parent), tmp)
    with open(os.path.join(version_dir, PUBLISHED_MARKER), "w", encoding="utf-8") as fh:
        fh.write(datetime.now(UTC).isoformat())
    os.replace(tmp, os.path.abspath(link))
    log.info("SIM-563: published bundle version %s", version_dir)
