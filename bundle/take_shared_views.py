"""Load step 1: take each array from the shared view the parent published, else from the file.

The parent process places the large read-only arrays in shared memory once. Each
worker takes them from there, and reads a file only when no view exists.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np


def take_shared(views: dict[str, np.ndarray], key: str, read: Callable[[], Any]) -> Any:
    """The shared view ``key`` when the parent published one, else ``read()``.

    This is the load side's one rule: a published view wins, and the reader touches the
    disk only without one. ``read_scores`` and a few readers of ``read_pools`` apply the
    same rule inline.
    """
    v = views.get(key)
    if isinstance(v, np.ndarray):
        return v
    return read()


def take_view(views: dict[str, np.ndarray], key: str, disk_path: str) -> np.ndarray:
    """The shared view ``key`` when the parent published one, else the array at ``disk_path``."""
    return take_shared(views, key, lambda: np.load(disk_path, allow_pickle=False))


def meta_column(
    views: dict[str, np.ndarray], key: str, meta: dict, col: str, dtype: type, fill: float = 0
) -> np.ndarray:
    """The shared view ``key``, else the metadata column ``col`` as ``dtype``.

    A NULL reads as ``fill``.
    """
    return take_shared(views, key, lambda: np.asarray(np.ma.filled(meta[col], fill), dtype=dtype))


def optional_meta_column(
    views: dict[str, np.ndarray], key: str, meta: dict, col: str, dtype: type, fill: float = 0
) -> np.ndarray | None:
    """As :func:`meta_column`, but None when an older bundle lacks the column."""
    return take_shared(
        views,
        key,
        lambda: None if col not in meta else np.asarray(np.ma.filled(meta[col], fill), dtype=dtype),
    )


def recency_column(views: dict[str, np.ndarray], key: str, meta: dict) -> np.ndarray:
    """The shared view ``key``, else the ``recency_weight`` column as float32.

    A NULL or NaN weight reads as 1.0.
    """
    return take_shared(
        views,
        key,
        lambda: np.nan_to_num(
            np.ma.filled(meta["recency_weight"], 1.0).astype(np.float32), nan=1.0
        ),
    )


def game_ymd_column(meta: dict) -> np.ndarray | None:
    """The ``game_ymd`` column as int32, with NULL read as 0.

    Returns None for a bundle exported before the column existed.
    """
    if "game_ymd" not in meta:
        return None
    return np.asarray(np.ma.filled(meta["game_ymd"], 0), dtype=np.int32)
