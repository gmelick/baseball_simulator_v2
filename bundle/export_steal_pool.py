"""Build step 2: export the steal opportunity pools, one per target base.

The export writes ``steal_pool/{2,3}.sit.npy`` (the situation), ``{2,3}.meta.parquet``
(the actors, the outcome and the pitch's class) and ``manifest.json``. Target "2" is the
steal of second base; target "3" is the steal of third. ``bundle.read_pools.load_steal_pools``
reads the files.
"""

from __future__ import annotations

import logging
import os

import duckdb
import numpy as np

from bundle.select_columns import float_columns, ymd_select
from bundle.write_files import write_json
from db.introspect import duck_columns
from profiles.sql import sql_seasons

log = logging.getLogger("engine_artifacts")


#: The steal draw's situation columns. The outs and the count form the hard-filter cell.
#: The similarity kernel weights score_diff instead of filtering on it. The pool leaves
#: out the inning on purpose: the manager weight carries the game's leverage.
_STEAL_SIT_COLS = ["count_balls", "count_strikes", "outs", "score_diff"]


def build_steal_pool_artifact(
    con: duckdb.DuckDBPyConnection, out_dir: str, seasons: list[int]
) -> dict[str, int]:
    """Write the steal opportunity pools, one per target base, and the manifest.

    A row is a pitch where a steal was possible, attempted or not; the pickoff rows sit in
    the same pool. The ``attempted`` flag gives the draw its denominator, so one draw
    answers both "does the runner go" and "safe or caught".

    The meta parquet carries ``pitch_id``, the pitch's class (``pitch_class``; '' on a
    pickoff row) and ``is_pickoff_row``. The reader maps the class to the codes of
    ``bundle.worker_pools.STEAL_PITCH_CLASS_CODE``.

    Raises RuntimeError, before it writes a file, when the table lacks the columns of
    DuckDB migration 0031. A bundle without the classes runs the loop's single pre-pitch
    steal draw, with no warning. The export writes each target's files under temporary
    names and moves them into place only when both targets succeed, the manifest last. A
    failed export leaves the old pool whole. Returns the row count per target.
    """
    have = duck_columns(con, "sim", "steal_opportunity_pool", this_file_only=True)
    missing = [c for c in ("pitch_class", "is_pickoff_row") if c not in have]
    if missing:
        raise RuntimeError(
            f"sim.steal_opportunity_pool has no {', '.join(missing)} column: apply "
            "db/migrations/duckdb/0031_sim554_steal_pool_pitch_class.sql before the "
            "export (SIM-554). No file was written."
        )
    pool_dir = os.path.join(out_dir, "steal_pool")
    os.makedirs(pool_dir, exist_ok=True)
    season_list = sql_seasons(seasons)
    counts: dict[str, int] = {}
    # (temporary path, final path) of every file written, moved into place last.
    staged: list[tuple[str, str]] = []
    try:
        _write_steal_pool_targets(con, pool_dir, season_list, seasons, counts, staged)
        for tmp, final in staged:
            os.replace(tmp, final)
    finally:
        for tmp, _final in staged:
            if os.path.exists(tmp):
                os.remove(tmp)
    write_json(
        os.path.join(pool_dir, "manifest.json"),
        {"seasons": seasons, "counts": counts, "sit_cols": _STEAL_SIT_COLS},
    )
    return counts


def _write_steal_pool_targets(
    con: duckdb.DuckDBPyConnection,
    pool_dir: str,
    season_list: str,
    seasons: list[int],
    counts: dict[str, int],
    staged: list[tuple[str, str]],
) -> None:
    """Write each target's sit and meta files under temporary names (``tmp_<target>.*``).

    The function records each file in ``staged``; the caller moves them into place once
    every target succeeds.
    """
    for target in ("2", "3"):
        w = f"target_base = {target} AND season IN ({season_list})"
        # Two queries write the sit rows and the meta rows, and row i of one must be
        # row i of the other. Both sort by pitch_id for that reason.
        d = con.execute(
            f"SELECT {', '.join(_STEAL_SIT_COLS)} FROM sim.steal_opportunity_pool "
            f"WHERE {w} ORDER BY pitch_id"
        ).fetchnumpy()
        n = len(d[_STEAL_SIT_COLS[0]])
        sit = float_columns(d, _STEAL_SIT_COLS)
        sit_tmp = os.path.join(pool_dir, f"tmp_{target}.sit.npy")
        meta_tmp = os.path.join(pool_dir, f"tmp_{target}.meta.parquet")
        staged.append((sit_tmp, os.path.join(pool_dir, f"{target}.sit.npy")))
        staged.append((meta_tmp, os.path.join(pool_dir, f"{target}.meta.parquet")))
        np.save(sit_tmp, sit)
        con.execute(
            "COPY (SELECT runner_id, pitcher_id, catcher_id, season, "
            "attempted, success, recency_weight, "
            # A NULL pickoff flag (a row an old builder wrote) reads as FALSE: a plain
            # row with no pickoff outcome.
            "COALESCE(pickoff_out, FALSE) AS pickoff_out, "
            "COALESCE(pickoff_advancing, FALSE) AS pickoff_advancing, "
            "COALESCE(pickoff_error, FALSE) AS pickoff_error, "
            # The caller refused a table without these two columns. A NULL class (a
            # pickoff row, or a pitch row an old builder wrote) exports as '', and the
            # loader reads '' as 0. is_pickoff_row tells the two apart.
            "pitch_id, COALESCE(pitch_class, '') AS pitch_class, "
            "COALESCE(is_pickoff_row, FALSE) AS is_pickoff_row "
            f"{ymd_select(con, 'sim.steal_opportunity_pool')}"
            f"FROM sim.steal_opportunity_pool WHERE {w} ORDER BY pitch_id) "
            f"TO '{meta_tmp}' (FORMAT parquet)"
        )
        counts[target] = int(n)
        log.info("steal_pool[%s]: %d rows (seasons %s)", target, n, seasons)
        # A pitch row with no class comes from a season no builder has rebuilt since
        # migration 0031. The sampler then runs the single pre-pitch draw for the whole
        # bundle. The export goes on, and warns here.
        unclassed = con.execute(
            "SELECT COUNT(*) FROM sim.steal_opportunity_pool "
            f"WHERE {w} AND pitch_class IS NULL AND NOT COALESCE(is_pickoff_row, FALSE)"
        ).fetchone()
        if unclassed and unclassed[0]:
            log.warning(
                "steal_pool[%s]: %d pitch rows have no pitch class, so this bundle "
                "runs the single pre-pitch steal draw, not the running game on the "
                "pitch. Rebuild those seasons with builder sim554.1 or later "
                "(SIM-554) before the bundle reaches production.",
                target,
                unclassed[0],
            )
