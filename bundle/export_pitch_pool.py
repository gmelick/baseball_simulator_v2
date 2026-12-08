"""Build step 2: export the pitch pool, one file set per batter hand.

The export writes ``pitch_pool/{L,R}.geom.npy`` (the pitch geometry), ``{L,R}.sit.npy``
(the game situation), ``{L,R}.meta.parquet`` (the ids and the draw columns) and
``manifest.json``. The batted-ball export then adds ``{L,R}.bb_row.npy``. The arrays and
the parquet come from two reads with no ORDER BY, so their rows line up only through
DuckDB's stored order. ``bundle.read_pools.load_pitch_pools`` reads the files.
"""

from __future__ import annotations

import logging
import os

import duckdb
import numpy as np

from bundle.select_columns import GEOM_COLS, SIT_COLS, float_columns, ymd_select
from bundle.write_files import write_json
from db.introspect import duck_columns
from profiles.sql import sql_seasons

log = logging.getLogger("engine_artifacts")


def build_pitch_pool_artifact(
    con: duckdb.DuckDBPyConnection, out_dir: str, seasons: list[int]
) -> dict[str, int]:
    """Write both hands' pitch pools over ``seasons`` and the manifest.

    Returns the row count per hand.
    """
    pool_dir = os.path.join(out_dir, "pitch_pool")
    os.makedirs(pool_dir, exist_ok=True)
    season_list = sql_seasons(seasons)
    counts: dict[str, int] = {}
    for hand in ("L", "R"):
        cols = ", ".join(GEOM_COLS + SIT_COLS)
        d = con.execute(
            f"SELECT {cols}, pitch_id "
            f"FROM sim.pitch_pool WHERE stand='{hand}' AND season IN ({season_list})"
        ).fetchnumpy()
        # Probe the optional columns, so an older sim database without them still
        # exports. The loader treats them as optional too.
        pp_cols = duck_columns(con, "sim", "pitch_pool")
        has_catcher = "catcher_id" in pp_cols
        has_conditioning = pp_cols >= _PP_CONDITIONING_COLS
        # The zone, for the receiving ratio's zone groups.
        zone_select = ", COALESCE(zone, 0) AS zone" if "zone" in pp_cols else ""
        n = len(d["pitch_id"])
        geom = float_columns(d, GEOM_COLS)
        sit = float_columns(d, SIT_COLS)
        np.save(os.path.join(pool_dir, f"{hand}.geom.npy"), geom)
        np.save(os.path.join(pool_dir, f"{hand}.sit.npy"), sit)
        # DuckDB's COPY writes the metadata parquet, so the export needs no pandas.
        receiving = (
            ", COALESCE(catcher_id, 0) AS catcher_id, "
            "CAST(COALESCE(got_away, FALSE) AS TINYINT) AS got_away"
            if has_catcher
            else ""
        )
        # A NULL draw-conditioning value (a row the pool rebuild has not filled)
        # exports as unknown: bat_home -1, pitch count -1, times through the order 0.
        # Every reader treats an unknown row as neutral.
        conditioning = (
            ", CASE WHEN bat_home IS NULL THEN -1 WHEN bat_home THEN 1 ELSE 0 END AS bat_home, "
            "COALESCE(pitcher_pitch_count, -1) AS pitcher_pitch_count, "
            "COALESCE(times_through_order, 0) AS times_through_order"
            if has_conditioning
            else ""
        )
        con.execute(
            f"COPY (SELECT pitch_id, pitcher_id, batter_id, season, outcome_type, recency_weight"
            f"{receiving}{conditioning}{zone_select} "
            f"{ymd_select(con, 'sim.pitch_pool')}"
            f"FROM sim.pitch_pool WHERE stand='{hand}' AND season IN ({season_list})) "
            f"TO '{os.path.join(pool_dir, f'{hand}.meta.parquet')}' (FORMAT parquet)"
        )
        counts[hand] = int(n)
        log.info("pitch_pool[%s]: %d rows (seasons %s)", hand, n, seasons)
    write_json(
        os.path.join(pool_dir, "manifest.json"),
        {
            "seasons": seasons,
            "counts": counts,
            "geom_cols": GEOM_COLS,
            "sit_cols": SIT_COLS,
            "conditioning": has_conditioning,
        },
    )
    return counts


#: The pitch pool's draw-conditioning columns. The export writes them only when all
#: three exist, and then writes them together.
_PP_CONDITIONING_COLS = frozenset({"bat_home", "pitcher_pitch_count", "times_through_order"})
