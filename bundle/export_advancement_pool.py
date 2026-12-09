"""Build step 2: export the advancement opportunity pools, one per runner decision.

The export writes ``advancement_pool/{key}.feat.npy`` (the kernel features) and
``{key}.meta.parquet`` (the actors and the outcome) for each key of
``bundle.read_pools.ADV_KEYS``, then ``manifest.json``. The features and the parquet come
from two reads with no ORDER BY, so their rows line up only through DuckDB's stored order.
``bundle.read_pools.load_advancement_pools`` reads the files.
"""

from __future__ import annotations

import logging
import os

import duckdb
import numpy as np

from bundle.read_pools import ADV_KEYS
from bundle.select_columns import float_columns, ymd_select
from bundle.write_files import write_json
from db.introspect import duck_table_exists
from profiles.sql import sql_seasons

log = logging.getLogger("engine_artifacts")


#: The advancement draw's kernel features: the batted ball's geometry (the throw's
#: context) and the outs before the pitch (with two outs, a runner goes harder on contact).
_ADV_FEAT_COLS = ["exit_velo", "launch_angle", "spray_angle", "hit_distance", "outs"]


def build_advancement_pool_artifact(
    con: duckdb.DuckDBPyConnection, out_dir: str, seasons: list[int]
) -> dict[str, int]:
    """Write the advancement opportunity pools, one per decision, and the manifest.

    A row is a runner's chance to take an extra base, taken or not; the rows not taken
    give the draw its denominator. Each (scenario, from_base, target_base) is its own
    pool, because each decision has its own rates. Returns the row count per decision, or
    {} when the database has no advancement pool.
    """
    if not duck_table_exists(con, "sim", "advancement_opportunity_pool"):
        log.warning(
            "advancement_pool: sim.advancement_opportunity_pool absent "
            "(pre-0018 DB) — skipping the export."
        )
        return {}
    pool_dir = os.path.join(out_dir, "advancement_pool")
    os.makedirs(pool_dir, exist_ok=True)
    season_list = sql_seasons(seasons)
    counts: dict[str, int] = {}
    for key in ADV_KEYS:
        scen, frm, tgt = (int(x) for x in key.split("_"))
        w = (
            f"scenario = {scen} AND from_base = {frm} AND target_base = {tgt} "
            f"AND season IN ({season_list})"
        )
        d = con.execute(
            f"SELECT {', '.join(_ADV_FEAT_COLS)} FROM sim.advancement_opportunity_pool WHERE {w}"
        ).fetchnumpy()
        n = len(d[_ADV_FEAT_COLS[0]])
        feat = float_columns(d, _ADV_FEAT_COLS)
        np.save(os.path.join(pool_dir, f"{key}.feat.npy"), feat)
        con.execute(
            "COPY (SELECT runner_id, fielder_id, fielder_pos, season, "
            "attempted, safe, error_extra, recency_weight "
            f"{ymd_select(con, 'sim.advancement_opportunity_pool')}"
            f"FROM sim.advancement_opportunity_pool WHERE {w}) "
            f"TO '{os.path.join(pool_dir, f'{key}.meta.parquet')}' (FORMAT parquet)"
        )
        counts[key] = int(n)
        log.info("advancement_pool[%s]: %d rows (seasons %s)", key, n, seasons)
    write_json(
        os.path.join(pool_dir, "manifest.json"),
        {"seasons": seasons, "counts": counts, "feat_cols": _ADV_FEAT_COLS},
    )
    return counts
