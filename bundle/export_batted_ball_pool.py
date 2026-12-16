"""Build step 2: export the batted-ball pool the fielding draw reads, one file set per hand.

The export writes ``battedball_pool/{L,R}.geom.npy`` (exit velocity, launch angle and
pull-relative spray), ``{L,R}.sit.npy`` (the game situation), ``{L,R}.pgeom.npy`` (the
geometry of the pitch that produced the ball), ``{L,R}.pitch_id.npy``,
``{L,R}.meta.parquet`` and ``manifest.json``. When the pitch pool's export ran first, this
export also writes the pitch-id join ``pitch_pool/{L,R}.bb_row.npy``.
``bundle.read_pools.load_battedball_pools`` reads the files.
"""

from __future__ import annotations

import logging
import os

import duckdb
import numpy as np

from bundle.select_columns import GEOM_COLS, SIT_COLS, float_columns, join_rows, ymd_select
from bundle.write_files import write_json
from profiles.sql import sql_seasons

log = logging.getLogger("engine_artifacts")


#: The batted ball's geometry: the columns of the ``geom`` array.
_BB_GEOM_COLS = ["exit_velo", "launch_angle", "pull_relative_spray_angle"]


#: The batted-ball CLASS vocabulary (``BattedBallPool.bb_class``).
#: 0 = unknown. The three bunt types share one class.
BB_CLASS: dict[str, int] = {
    "ground_ball": 1,
    "line_drive": 2,
    "fly_ball": 3,
    "popup": 4,
    "bunt_grounder": 5,
    "bunt_popup": 5,
    "bunt_line_drive": 5,
}


_BB_CLASS_SELECT = (
    ", CASE bb_type "
    + " ".join(f"WHEN '{k}' THEN {v}" for k, v in BB_CLASS.items())
    + " ELSE 0 END AS bb_class"
)


def build_battedball_pool_artifact(
    con: duckdb.DuckDBPyConnection, out_dir: str, seasons: list[int]
) -> dict[str, int]:
    """Write both hands' batted-ball pools over ``seasons`` and the manifest.

    The export keeps only the rows with an exit velocity, a launch angle and a spray
    angle. Returns the row count per hand.
    """
    pool_dir = os.path.join(out_dir, "battedball_pool")
    os.makedirs(pool_dir, exist_ok=True)
    season_list = sql_seasons(seasons)
    where = (
        f"stand='%s' AND season IN ({season_list}) AND exit_velo IS NOT NULL "
        "AND launch_angle IS NOT NULL AND pull_relative_spray_angle IS NOT NULL"
    )
    counts: dict[str, int] = {}
    # Export the runner-transition columns when the pool has them; an older pool
    # exports without them. The export keeps EVERY row: the fielding draw's cell index
    # drops the ``dest_ok = 0`` rows.
    op_cols = {str(d[0]) for d in con.execute("SELECT * FROM sim.outcome_pool LIMIT 0").description}
    has_transition = op_cols >= _BB_TRANSITION_SOURCE_COLS
    # The same probe for the batting side.
    bat_home_select = ", bat_home" if "bat_home" in op_cols else ""
    transition_select = (
        ", runner_1b_dest, runner_2b_dest, runner_3b_dest, batter_dest, "
        "COALESCE(dest_outs_consistent, FALSE) AS dest_ok, "
        # The thrown-out-advancing flags separate a runner thrown out trying for a base
        # from a force out or a doubled-off out. is_air marks a tag-up ball, defined as
        # in the advancement pool's scenario 4. The advancement draw reads the raw spray
        # and distance, because the geometry array holds only the pull-relative spray.
        "COALESCE(runner_1b_out_advancing, FALSE) AS r1_adv_out, "
        "COALESCE(runner_2b_out_advancing, FALSE) AS r2_adv_out, "
        "COALESCE(runner_3b_out_advancing, FALSE) AS r3_adv_out, "
        "COALESCE(bb_type IN ('fly_ball', 'popup', 'line_drive'), FALSE) AS is_air, "
        "spray_angle AS spray_raw, hit_distance AS hit_dist"
        if has_transition
        else ""
    )
    if not has_transition:
        log.warning(
            "battedball_pool: sim.outcome_pool has no SIM-510 transition columns "
            "(pre-0018 DB) — exporting the legacy shape."
        )
    # The geometry of the pitch that produced each batted ball, and its pitcher. A
    # production pool always has them; a reduced test pool may not, hence the probe.
    # Without them the reader leaves ``pgeom`` and ``pitcher_id`` None, and the
    # pitch-similarity kernel stays neutral.
    has_pgeom = set(GEOM_COLS) <= op_cols
    pitcher_select = ", pitcher_id" if "pitcher_id" in op_cols else ""
    # The batted-ball class, read from bb_type: the fielding draw's hard filter after the
    # base-out cell.
    class_select = _BB_CLASS_SELECT if "bb_type" in op_cols else ""
    # The fielding chain: the fielder at each of the eight positions, and the positions
    # credited with a putout or an assist. An older pool lacks it.
    has_chain = "putout_pos_mask" in op_cols
    chain_select = (
        ", fielder_2, fielder_3, fielder_4, fielder_5, fielder_6, fielder_7, fielder_8, fielder_9, putout_pos_mask, assist_pos_mask"
        if has_chain
        else ""
    )
    pitch_join: dict[str, int] = {}
    for hand in ("L", "R"):
        w = where % hand
        # One query reads geom, sit and pgeom, so the three arrays share one row order.
        # The meta COPY below is a second read with no ORDER BY, so its rows line up
        # with them only through DuckDB's stored order.
        pgeom_cols = GEOM_COLS if has_pgeom else []
        d = con.execute(
            f"SELECT {', '.join(_BB_GEOM_COLS + SIT_COLS + pgeom_cols)}, pitch_id "
            f"FROM sim.outcome_pool WHERE {w}"
        ).fetchnumpy()
        n = len(d[_BB_GEOM_COLS[0]])
        geom = float_columns(d, _BB_GEOM_COLS)
        sit = float_columns(d, SIT_COLS)
        np.save(os.path.join(pool_dir, f"{hand}.geom.npy"), geom)
        np.save(os.path.join(pool_dir, f"{hand}.sit.npy"), sit)
        # The pitch-id join: for every row of the pitch pool's meta parquet, the row of
        # this pool that holds its batted ball, or -1. The pitch-result draw reads an
        # in-play pitch's own batted ball through it.
        bb_pid = np.asarray(np.ma.filled(d["pitch_id"], -1), dtype=np.int64)
        np.save(os.path.join(pool_dir, f"{hand}.pitch_id.npy"), bb_pid)
        pp_meta = os.path.join(out_dir, "pitch_pool", f"{hand}.meta.parquet")
        if os.path.exists(pp_meta):
            bb_row = pitch_join_rows(con, pp_meta, bb_pid)
            np.save(os.path.join(out_dir, "pitch_pool", f"{hand}.bb_row.npy"), bb_row)
            pitch_join[hand] = int((bb_row >= 0).sum())
            log.info(
                "battedball_pool[%s]: pitch join %d of %d pitch rows -> a batted ball",
                hand,
                pitch_join[hand],
                len(bb_row),
            )
        if has_pgeom:
            # Keep NaN here, unlike geom and sit. The kernel treats a missing value as
            # neutral; a 0.0 stand-in would be a wild outlier.
            pgeom = np.stack(
                [np.ma.filled(d[c], np.nan).astype(np.float32) for c in GEOM_COLS], axis=1
            ).astype(np.float32)
            np.save(os.path.join(pool_dir, f"{hand}.pgeom.npy"), pgeom)
        con.execute(
            "COPY (SELECT pitch_id, batter_id, season, events, result_hits, result_outs, "
            "result_runs, recency_weight, "
            # p_throws is the pitcher's hand and venue_id the park; the last two name the
            # fielder. The optional columns follow.
            "p_throws, venue_id, fielded_by_position, fielder_player_id"
            f"{transition_select}{bat_home_select}{pitcher_select}{class_select}"
            f"{chain_select} "
            f"{ymd_select(con, 'sim.outcome_pool')}"
            f"FROM sim.outcome_pool WHERE {w}) "
            f"TO '{os.path.join(pool_dir, f'{hand}.meta.parquet')}' (FORMAT parquet)"
        )
        counts[hand] = int(n)
        log.info("battedball_pool[%s]: %d rows (seasons %s)", hand, n, seasons)
    write_json(
        os.path.join(pool_dir, "manifest.json"),
        {
            "seasons": seasons,
            "counts": counts,
            "geom_cols": _BB_GEOM_COLS,
            "sit_cols": SIT_COLS,
            "transition": has_transition,
            # The pitch-geometry columns of {hand}.pgeom.npy.
            "pgeom_cols": GEOM_COLS if has_pgeom else [],
            # The pitch rows joined to a batted ball, per hand (the join file is
            # pitch_pool/{hand}.bb_row.npy).
            "pitch_join": pitch_join,
            # True when the parquet holds the fielding chain.
            "chain": has_chain,
        },
    )
    return counts


def pitch_join_rows(
    con: duckdb.DuckDBPyConnection, meta_path: str, bb_pid: np.ndarray
) -> np.ndarray:
    """For every row of the pitch pool's meta parquet, the batted-ball pool row of its ball.

    ``bb_pid`` holds the batted-ball pool's pitch ids. A pitch with no batted ball gets -1.
    """
    pp_pid = np.asarray(
        np.ma.filled(
            con.execute(f"SELECT pitch_id FROM read_parquet('{meta_path}')").fetchnumpy()[
                "pitch_id"
            ],
            -1,
        ),
        dtype=np.int64,
    )
    return join_rows(pp_pid, bb_pid)


#: The outcome-pool columns the transition export needs. The export writes the
#: transition columns only when all of them exist.
_BB_TRANSITION_SOURCE_COLS = frozenset(
    {
        "runner_1b_dest",
        "runner_2b_dest",
        "runner_3b_dest",
        "batter_dest",
        "dest_outs_consistent",
        "runner_1b_out_advancing",
        "runner_2b_out_advancing",
        "runner_3b_out_advancing",
    }
)
