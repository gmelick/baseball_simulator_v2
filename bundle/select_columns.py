"""Build step 2: the column readers the exports share.

The pitch geometry and situation columns, the DuckDB path, the game-date column, the
float matrix of a query result and the row join between two pools.
"""

from __future__ import annotations

import os

import numpy as np

from db.introspect import duck_columns

#: The ten pitch geometry columns: the pitch pool's ``geom`` array.
_GEOM_COLS = [
    "velo",
    "ivb",
    "hb",
    "spin_rate",
    "spin_axis",
    "release_x",
    "release_z",
    "release_ext",
    "plate_x",
    "plate_z",
]


#: The game-situation columns: the ``sit`` array of each hand's pool.
_SIT_COLS = ["count_balls", "count_strikes", "outs", "runners_state", "inning", "score_diff"]


DEFAULT_DUCKDB_PATH = os.environ.get("BASEBALL_DUCKDB_PATH", "/data/baseball_sim.duckdb")


def ymd_select(con, table: str) -> str:
    """The SELECT fragment for the game-date column of ``table``, or a blank when it has none.

    The function probes the table, as the export does for every optional pool column, so
    an older or reduced ``sim.*`` table still exports. The loaders treat the column as
    optional too.
    """
    schema, _, name = table.partition(".")
    have = duck_columns(con, schema, name)
    return f", {GAME_YMD_SQL} " if "game_date" in have else " "


#: Every pool row's game date as a YYYYMMDD integer.
#:
#: The pools hold four seasons of plays, and the simulator draws from all of them. A
#: simulation of an April 2025 game must not draw a play from that September. That draw
#: is look-ahead: the future leaks into the simulation, as in a profile built past its
#: cutoff. The date on each row lets the sampler drop the future at draw time. That costs
#: one comparison per game instead of one bundle rebuild per date.
#:
#: An integer, not a date: it shares across worker processes, compares in one
#: instruction and sorts in calendar order.
GAME_YMD_SQL = "CAST(strftime(game_date, '%Y%m%d') AS INTEGER) AS game_ymd"


def join_rows(keys: np.ndarray, targets: np.ndarray) -> np.ndarray:
    """For each ``keys[i]``, the first index j with ``targets[j] == keys[i]``, else -1.

    A negative key never matches. Returns an int32 array as long as ``keys``.
    """
    keys = np.asarray(keys, dtype=np.int64)
    targets = np.asarray(targets, dtype=np.int64)
    out = np.full(len(keys), -1, dtype=np.int32)
    if len(targets) == 0 or len(keys) == 0:
        return out
    order = np.argsort(targets, kind="stable")
    st = targets[order]
    pos = np.clip(np.searchsorted(st, keys), 0, len(st) - 1)
    hit = (st[pos] == keys) & (keys >= 0)
    out[hit] = order[pos[hit]].astype(np.int32)
    return out


def float_columns(d: dict, cols: list[str]) -> np.ndarray:
    """The ``cols`` of a ``fetchnumpy`` result as one float32 matrix, NULL and NaN read as 0."""
    return np.nan_to_num(
        np.stack([np.ma.filled(d[c], np.nan).astype(np.float32) for c in cols], axis=1)
    ).astype(np.float32)
