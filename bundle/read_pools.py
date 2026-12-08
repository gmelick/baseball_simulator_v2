"""Load step 2: read the five pools of the bundle into the worker's pool objects."""

from __future__ import annotations

import os

import duckdb
import numpy as np

from bundle.take_shared_views import (
    game_ymd_column,
    meta_column,
    optional_meta_column,
    recency_column,
    take_view,
)
from bundle.worker_pools import (
    AdvancementPool,
    BattedBallPool,
    ChangePool,
    HandPool,
    StealPool,
    steal_pitch_class_codes,
)


def load_pitch_pools(
    con: duckdb.DuckDBPyConnection, art_dir: str, views: dict[str, np.ndarray]
) -> dict[str, HandPool]:
    """Load both hands' pitch pools; each array comes from ``views`` when the parent shared it."""
    pool_dir = os.path.join(art_dir, "pitch_pool")
    pools: dict[str, HandPool] = {}
    for hand in ("L", "R"):
        geom = take_view(views, f"pool.{hand}.geom", os.path.join(pool_dir, f"{hand}.geom.npy"))
        sit = take_view(views, f"pool.{hand}.sit", os.path.join(pool_dir, f"{hand}.sit.npy"))
        # The worker always reads the metadata parquet: outcome_type is an object
        # array, which shared memory cannot hold.
        meta_path = os.path.join(pool_dir, f"{hand}.meta.parquet")
        # Probe the parquet's schema and select only the columns it holds, so an
        # older bundle still loads.
        pp_avail = {
            r[0] for r in con.execute(f"SELECT name FROM parquet_schema('{meta_path}')").fetchall()
        }
        receiving_sel = ", catcher_id, got_away" if "catcher_id" in pp_avail else ""
        conditioning_sel = "".join(
            f", {c}"
            for c in ("bat_home", "pitcher_pitch_count", "times_through_order", "zone")
            if c in pp_avail
        )
        ymd_sel = ", game_ymd" if "game_ymd" in pp_avail else ""
        m = con.execute(
            "SELECT pitcher_id, batter_id, season, outcome_type, recency_weight"
            f"{receiving_sel}{conditioning_sel}{ymd_sel} "
            f"FROM read_parquet('{meta_path}')"
        ).fetchnumpy()
        # A column's shared view, when present, holds the same values as the parquet.
        p = f"pool.{hand}"
        pools[hand] = HandPool(
            geom=geom,
            sit=sit,
            pitcher_id=meta_column(views, f"{p}.pitcher_id", m, "pitcher_id", np.int64),
            batter_id=meta_column(views, f"{p}.batter_id", m, "batter_id", np.int64),
            season=meta_column(views, f"{p}.season", m, "season", np.int64),
            outcome_type=np.asarray(m["outcome_type"], dtype=object),
            game_ymd=game_ymd_column(m),
            recency=recency_column(views, f"{p}.recency", m),
            catcher_id=optional_meta_column(views, f"{p}.catcher_id", m, "catcher_id", np.int64),
            got_away=optional_meta_column(views, f"{p}.got_away", m, "got_away", np.int8),
            # The draw-conditioning columns (unknown = -1 / -1 / 0).
            bat_home=optional_meta_column(views, f"{p}.bat_home", m, "bat_home", np.int8, -1),
            pitch_count=optional_meta_column(
                views, f"{p}.pitch_count", m, "pitcher_pitch_count", np.int16, -1
            ),
            tto=optional_meta_column(views, f"{p}.tto", m, "times_through_order", np.int8),
            zone=optional_meta_column(views, f"{p}.zone", m, "zone", np.int8),
            # The row of each pitch's batted ball in the batted-ball pool (the
            # pitch-id join); None on an older bundle.
            bb_row=(
                views.get(f"pool.{hand}.bb_row")
                if isinstance(views.get(f"pool.{hand}.bb_row"), np.ndarray)
                else (
                    np.load(os.path.join(pool_dir, f"{hand}.bb_row.npy"), allow_pickle=False)
                    if os.path.exists(os.path.join(pool_dir, f"{hand}.bb_row.npy"))
                    else None
                )
            ),
        )
    return pools


def _bb_fielders(views: dict[str, np.ndarray], hand: str, meta: dict) -> np.ndarray | None:
    """The (N, 8) fielder ids at positions 2 to 9: the shared view, else the parquet columns.

    Returns None when the bundle lacks them.
    """
    v = views.get(f"bb_pool.{hand}.fielders")
    if isinstance(v, np.ndarray):
        return v
    if "fielder_2" not in meta:
        return None
    return np.column_stack(
        [np.asarray(np.ma.filled(meta[f"fielder_{k}"], 0), dtype=np.int64) for k in range(2, 10)]
    ).astype(np.int64)


def load_battedball_pools(
    con: duckdb.DuckDBPyConnection, art_dir: str, views: dict[str, np.ndarray]
) -> dict[str, BattedBallPool]:
    """Load both hands' batted-ball pools; {} when the bundle has none."""
    bb_pools: dict[str, BattedBallPool] = {}
    bb_dir = os.path.join(art_dir, "battedball_pool")
    if os.path.exists(os.path.join(bb_dir, "manifest.json")):
        for hand in ("L", "R"):
            meta_path = os.path.join(bb_dir, f"{hand}.meta.parquet")
            # Select only the optional columns the parquet holds, so an older bundle
            # still loads.
            avail = {
                str(d[0])
                for d in con.execute(
                    f"SELECT * FROM read_parquet('{meta_path}') LIMIT 0"
                ).description
            }
            base_cols = [
                "batter_id",
                "season",
                "events",
                "result_hits",
                "result_outs",
                "recency_weight",
            ]
            opt_cols = [
                c
                for c in (
                    "p_throws",
                    "venue_id",
                    "fielded_by_position",
                    "fielder_player_id",
                    # The runner transitions.
                    "runner_1b_dest",
                    "runner_2b_dest",
                    "runner_3b_dest",
                    "batter_dest",
                    "dest_ok",
                    # The thrown-out-advancing flags and the raw geometry.
                    "r1_adv_out",
                    "r2_adv_out",
                    "r3_adv_out",
                    "is_air",
                    "spray_raw",
                    "hit_dist",
                    "bat_home",
                    # The pitcher of the pitch that produced the ball.
                    "pitcher_id",
                    "bb_class",
                    # The fielders and the fielding chain.
                    "fielder_2",
                    "fielder_3",
                    "fielder_4",
                    "fielder_5",
                    "fielder_6",
                    "fielder_7",
                    "fielder_8",
                    "fielder_9",
                    "putout_pos_mask",
                    "assist_pos_mask",
                    # The game date, for the draw-time cutoff.
                    "game_ymd",
                )
                if c in avail
            ]
            # The producing pitch's geometry; an older bundle has no file.
            pgeom_path = os.path.join(bb_dir, f"{hand}.pgeom.npy")
            pgeom_view = views.get(f"bb_pool.{hand}.pgeom")
            m = con.execute(
                f"SELECT {', '.join(base_cols + opt_cols)} FROM read_parquet('{meta_path}')"
            ).fetchnumpy()
            p = f"bb_pool.{hand}"
            bb_pools[hand] = BattedBallPool(
                game_ymd=game_ymd_column(m),
                geom=take_view(
                    views, f"bb_pool.{hand}.geom", os.path.join(bb_dir, f"{hand}.geom.npy")
                ),
                sit=take_view(
                    views, f"bb_pool.{hand}.sit", os.path.join(bb_dir, f"{hand}.sit.npy")
                ),
                batter_id=meta_column(views, f"{p}.batter_id", m, "batter_id", np.int64),
                season=meta_column(views, f"{p}.season", m, "season", np.int64),
                event=np.asarray(m["events"], dtype=object),
                result_hits=meta_column(views, f"{p}.result_hits", m, "result_hits", np.int8),
                result_outs=meta_column(views, f"{p}.result_outs", m, "result_outs", np.int8),
                recency=recency_column(views, f"{p}.recency", m),
                # The pitcher's hand, 'L' or 'R': an object array, so never shared.
                # None on an older bundle.
                p_throws=(np.asarray(m["p_throws"], dtype=object) if "p_throws" in m else None),
                venue_id=optional_meta_column(views, f"{p}.venue_id", m, "venue_id", np.int64),
                fielder_pos=optional_meta_column(
                    views, f"{p}.fielder_pos", m, "fielded_by_position", np.int8
                ),
                fielder_id=optional_meta_column(
                    views, f"{p}.fielder_id", m, "fielder_player_id", np.int64
                ),
                # The runner destinations; -1 means no runner on that base before the pitch.
                r1_dest=optional_meta_column(
                    views, f"{p}.r1_dest", m, "runner_1b_dest", np.int8, -1
                ),
                r2_dest=optional_meta_column(
                    views, f"{p}.r2_dest", m, "runner_2b_dest", np.int8, -1
                ),
                r3_dest=optional_meta_column(
                    views, f"{p}.r3_dest", m, "runner_3b_dest", np.int8, -1
                ),
                batter_dest=optional_meta_column(
                    views, f"{p}.batter_dest", m, "batter_dest", np.int8, -1
                ),
                dest_ok=optional_meta_column(views, f"{p}.dest_ok", m, "dest_ok", np.int8),
                # The thrown-out-advancing flags and the raw geometry.
                r1_adv_out=optional_meta_column(views, f"{p}.r1_adv_out", m, "r1_adv_out", np.int8),
                r2_adv_out=optional_meta_column(views, f"{p}.r2_adv_out", m, "r2_adv_out", np.int8),
                r3_adv_out=optional_meta_column(views, f"{p}.r3_adv_out", m, "r3_adv_out", np.int8),
                is_air=optional_meta_column(views, f"{p}.is_air", m, "is_air", np.int8),
                spray_raw=optional_meta_column(views, f"{p}.spray_raw", m, "spray_raw", np.float32),
                hit_dist=optional_meta_column(views, f"{p}.hit_dist", m, "hit_dist", np.float32),
                bat_home=optional_meta_column(views, f"{p}.bat_home", m, "bat_home", np.int8),
                fielders=_bb_fielders(views, hand, m),
                putout_mask=optional_meta_column(
                    views, f"{p}.putout_mask", m, "putout_pos_mask", np.int16
                ),
                assist_mask=optional_meta_column(
                    views, f"{p}.assist_mask", m, "assist_pos_mask", np.int16
                ),
                # The producing pitch's geometry: the shared view, else the file, else None.
                pgeom=(
                    pgeom_view
                    if isinstance(pgeom_view, np.ndarray)
                    else (
                        np.load(pgeom_path, allow_pickle=False)
                        if os.path.exists(pgeom_path)
                        else None
                    )
                ),
                pitcher_id=optional_meta_column(
                    views, f"{p}.pitcher_id", m, "pitcher_id", np.int64
                ),
                bb_class=optional_meta_column(views, f"{p}.bb_class", m, "bb_class", np.int8),
            )
    return bb_pools


def load_steal_pools(
    con: duckdb.DuckDBPyConnection, art_dir: str, views: dict[str, np.ndarray]
) -> dict[str, StealPool]:
    """Load the steal pools by target base; {} when the bundle has none.

    With no steal pool, the sampler stages no steals. Raises ValueError when a target's
    two files hold different row counts.
    """
    steal_pools: dict[str, StealPool] = {}
    sp_dir = os.path.join(art_dir, "steal_pool")
    if os.path.exists(os.path.join(sp_dir, "manifest.json")):
        for target in ("2", "3"):
            meta_path = os.path.join(sp_dir, f"{target}.meta.parquet")
            m = con.execute(f"SELECT * FROM read_parquet('{meta_path}')").fetchnumpy()
            p = f"steal_pool.{target}"
            # The class of each row's pitch. With no column the classes are None, and the
            # loop then runs the single pre-pitch draw.
            pc_view = views.get(f"{p}.pitch_class")
            if isinstance(pc_view, np.ndarray):
                pitch_class: np.ndarray | None = pc_view
            elif "pitch_class" in m:
                pitch_class = steal_pitch_class_codes(
                    m["pitch_class"], where=f"steal_pool[{target}]"
                )
            else:
                pitch_class = None

            steal_pools[target] = StealPool(
                # The game date, for the draw-time cutoff.
                game_ymd=game_ymd_column(m),
                sit=take_view(
                    views,
                    f"steal_pool.{target}.sit",
                    os.path.join(sp_dir, f"{target}.sit.npy"),
                ),
                runner_id=meta_column(views, f"{p}.runner_id", m, "runner_id", np.int64),
                pitcher_id=meta_column(views, f"{p}.pitcher_id", m, "pitcher_id", np.int64),
                catcher_id=meta_column(views, f"{p}.catcher_id", m, "catcher_id", np.int64),
                season=meta_column(views, f"{p}.season", m, "season", np.int64),
                attempted=meta_column(views, f"{p}.attempted", m, "attempted", np.int8),
                success=meta_column(views, f"{p}.success", m, "success", np.int8),
                recency=recency_column(views, f"{p}.recency", m),
                pickoff_out=optional_meta_column(
                    views, f"{p}.pickoff_out", m, "pickoff_out", np.int8
                ),
                pickoff_advancing=optional_meta_column(
                    views, f"{p}.pickoff_advancing", m, "pickoff_advancing", np.int8
                ),
                pickoff_error=optional_meta_column(
                    views, f"{p}.pickoff_error", m, "pickoff_error", np.int8
                ),
                pitch_class=pitch_class,
                is_pickoff_row=optional_meta_column(
                    views, f"{p}.is_pickoff_row", m, "is_pickoff_row", np.int8, False
                ),
            )
            # A target's two files come from two writes. Refuse a pair whose row counts
            # differ: a half-finished export.
            n_meta = len(m["runner_id"])
            if steal_pools[target].n != n_meta:
                raise ValueError(
                    f"steal_pool[{target}]: {target}.sit.npy holds "
                    f"{steal_pools[target].n} rows but {target}.meta.parquet "
                    f"holds {n_meta}; re-export the steal pool (SIM-554)."
                )
    return steal_pools


#: The eight advancement decisions, keyed "{scenario}_{from_base}_{target_base}".
#: The header of DuckDB migration 0018 names the scenarios.
_ADV_KEYS = ("1_1_3", "2_2_4", "3_1_4", "4_1_2", "4_2_3", "4_3_4", "5_0_2", "5_0_3")


def load_advancement_pools(
    con: duckdb.DuckDBPyConnection, art_dir: str, views: dict[str, np.ndarray]
) -> dict[str, AdvancementPool]:
    """Load the advancement pools by decision key; {} when the bundle has none.

    With no advancement pool, the advancement draw stages no extra-base try.
    """
    adv_pools: dict[str, AdvancementPool] = {}
    ap_dir = os.path.join(art_dir, "advancement_pool")
    if os.path.exists(os.path.join(ap_dir, "manifest.json")):
        for key in _ADV_KEYS:
            meta_path = os.path.join(ap_dir, f"{key}.meta.parquet")
            if not os.path.exists(meta_path):
                continue
            m = con.execute(f"SELECT * FROM read_parquet('{meta_path}')").fetchnumpy()
            p = f"adv_pool.{key}"
            adv_pools[key] = AdvancementPool(
                # None on a bundle exported before the date existed. The sampler then
                # reports it rather than draw from the future.
                game_ymd=game_ymd_column(m),
                feat=take_view(
                    views, f"adv_pool.{key}.feat", os.path.join(ap_dir, f"{key}.feat.npy")
                ),
                runner_id=meta_column(views, f"{p}.runner_id", m, "runner_id", np.int64),
                fielder_id=meta_column(views, f"{p}.fielder_id", m, "fielder_id", np.int64),
                fielder_pos=meta_column(views, f"{p}.fielder_pos", m, "fielder_pos", np.int8),
                season=meta_column(views, f"{p}.season", m, "season", np.int64),
                attempted=meta_column(views, f"{p}.attempted", m, "attempted", np.int8),
                safe=meta_column(views, f"{p}.safe", m, "safe", np.int8),
                error_extra=meta_column(views, f"{p}.error_extra", m, "error_extra", np.int8),
                recency=recency_column(views, f"{p}.recency", m),
            )
    return adv_pools


def load_change_pool(
    con: duckdb.DuckDBPyConnection, art_dir: str, views: dict[str, np.ndarray]
) -> tuple[ChangePool | None, dict[str, tuple[int, float, float]] | None]:
    """Load the change pool and the reliever role table; (None, None) with no manager pool.

    The role table maps ``"pitcher_id:season"`` to (entries, high-leverage share, mean
    entry inning); it is None when the bundle has no ``roles.parquet``.
    """
    change_pool: ChangePool | None = None
    change_roles: dict[str, tuple[int, float, float]] | None = None
    mp_dir = os.path.join(art_dir, "manager_pool")
    if os.path.exists(os.path.join(mp_dir, "manifest.json")):
        cm = con.execute(
            f"SELECT * FROM read_parquet('{os.path.join(mp_dir, 'change.meta.parquet')}')"
        ).fetchnumpy()

        change_pool = ChangePool(
            sit=take_view(views, "change_pool.sit", os.path.join(mp_dir, "change.sit.npy")),
            pitcher_id=meta_column(views, "change_pool.pitcher_id", cm, "pitcher_id", np.int64),
            incoming_id=meta_column(views, "change_pool.incoming_id", cm, "incoming_id", np.int64),
            season=meta_column(views, "change_pool.season", cm, "season", np.int64),
            is_starter=meta_column(views, "change_pool.is_starter", cm, "is_starter", np.int8),
            new_half=meta_column(views, "change_pool.new_half", cm, "new_half", np.int8),
            changed=meta_column(views, "change_pool.changed", cm, "changed", np.int8),
            recency=recency_column(views, "change_pool.recency", cm),
            # A column an older bundle lacks stays None.
            manager_id=optional_meta_column(
                views, "change_pool.manager_id", cm, "manager_id", np.int64, -1
            ),
            in_days_rest=optional_meta_column(
                views, "change_pool.in_days_rest", cm, "in_days_rest", np.int8, -1
            ),
            in_pitched_2d=optional_meta_column(
                views, "change_pool.in_pitched_2d", cm, "in_pitched_2d", np.int8, -1
            ),
            in_pitches_3d=optional_meta_column(
                views, "change_pool.in_pitches_3d", cm, "in_pitches_3d", np.int16, -1
            ),
            in_throws=optional_meta_column(
                views, "change_pool.in_throws", cm, "in_throws", np.int8, -1
            ),
            game_ymd=optional_meta_column(
                views, "change_pool.game_ymd", cm, "game_ymd", np.int32, -1
            ),
        )
        # A date column that is NULL on every row (a pitch pool without dates) must read
        # as ABSENT, so a cutoff refuses instead of admitting every row through the -1 fill.
        if change_pool.game_ymd is not None and not (change_pool.game_ymd > 0).any():
            change_pool.game_ymd = None
        roles_path = os.path.join(mp_dir, "roles.parquet")
        if os.path.exists(roles_path):
            rr = con.execute(
                f"SELECT pitcher_id, season, n_entries, hi_lev_share, mean_entry_inning "
                f"FROM read_parquet('{roles_path}')"
            ).fetchall()
            change_roles = {
                f"{int(pid)}:{int(se)}": (int(ne), float(hs), float(mi))
                for pid, se, ne, hs, mi in rr
            }
    return change_pool, change_roles
