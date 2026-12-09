"""Find the bundle: the version link, the version folders and the in-use marks.

The bundle link (``$BASEBALL_PLAY_POOL_DIR/engine_artifacts``) points at one folder of
``engine_artifacts.versions/``. The build steps and the app's boot read this module. At
boot the app marks the version it pins as in use (``api/app/bundle_watch.py``), so build
step 4 keeps it.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

log = logging.getLogger("bundle_versions")


#: The suffix of the folder that holds the versions, next to the link.
VERSIONS_SUFFIX = ".versions"


#: The prefix of an in-use marker inside a version folder.
IN_USE_PREFIX = ".in_use."


#: The prefix of a converted legacy folder. It sorts as the oldest version.
LEGACY_PREFIX = "legacy-"


#: The file build step 3 (:func:`bundle.publish_version.publish_bundle_version`) writes
#: into the version it publishes.
#: A folder without it is a build that never published: one in progress, or one
#: whose process died (a segfault skips the clean-up).
PUBLISHED_MARKER = ".published"


def bundle_link(pool_dir: str | os.PathLike[str] | None = None) -> str:
    """The published bundle link ``<pool_dir>/engine_artifacts``.

    ``pool_dir`` defaults to ``$BASEBALL_PLAY_POOL_DIR``, else ``/data/play_pool``.
    """
    if pool_dir is None:
        pool_dir = os.environ.get("BASEBALL_PLAY_POOL_DIR", "/data/play_pool")
    return os.path.join(pool_dir, "engine_artifacts")


def versions_root(link: str) -> str:
    """The folder that holds the versions of ``link``."""
    return os.path.normpath(link) + VERSIONS_SUFFIX


def resolve_bundle_dir(link: str) -> str:
    """The real folder ``link`` points to (``link`` itself for a legacy folder)."""
    return os.path.realpath(link)


def mark_in_use(version_dir: str, tag: str) -> str | None:
    """Write the in-use marker ``tag`` into a version. Returns its path, or None."""
    path = os.path.join(version_dir, IN_USE_PREFIX + tag)
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(datetime.now(UTC).isoformat())
    except OSError as exc:
        log.warning("SIM-563: cannot mark %s in use (%s)", version_dir, exc)
        return None
    return path


def unmark_in_use(marker: str | None) -> None:
    """Remove an in-use marker :func:`mark_in_use` wrote."""
    if marker:
        try:
            os.remove(marker)
        except OSError:
            pass
