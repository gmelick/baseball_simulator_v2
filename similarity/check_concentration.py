"""Check that no actor score matrix favours the live player's own team.

The concentration check measures how much of a draw's weight a matrix puts on rows of the
live player's own staff (the pitchers he caught or fielded behind that season). No factor
may put more than its natural share of a draw on the live player's own team.
"""

from __future__ import annotations

import json
import os

import duckdb
import numpy as np

from profiles.sql import sql_seasons
from simulation.vocabulary import FIELD_POSITION_NAMES

#: The fielder matrices' positions: scorekeeping numbers 3 to 9 and their names.
_FIELDER_POSITION_NAMES: dict[int, str] = {
    num: name for num, name in FIELD_POSITION_NAMES.items() if num >= 3
}


#: The largest p90 own-staff ratio a matrix may reach. The ratio is the weighted
#: own-staff share over the unweighted share; p90 is its 90th percentile over the
#: live profiles. Above it, a strict build raises and any other build logs a warning.
CONCENTRATION_MAX_RATIO = 3.0


def concentration_share(
    matrix: np.ndarray,
    live_row: int,
    row_actor_col: np.ndarray,
    row_pitcher: np.ndarray,
    staff: set[int],
    power: float = 1.0,
) -> tuple[float, float, float]:
    """Return the three concentration shares of one live profile's matrix row.

    The shares are ``(weighted own-staff share, unweighted own-staff share,
    effective-sample share)``. The effective-sample share is the effective
    sample size, (sum of w)^2 / (sum of w^2), over the row count. The shares
    cover the pool rows whose actor has a matrix column (``row_actor_col >=
    0``). An unscored pair weighs 1.0. ``power`` is the fitted power the row
    is raised to; 1.0 keeps the raw score. All three shares are NaN when no
    row has a matrix column. The weighted and effective-sample shares are NaN
    when the weights sum to 0 or less.
    """
    valid = row_actor_col >= 0
    if not valid.any():
        return float("nan"), float("nan"), float("nan")
    w = matrix[live_row, row_actor_col[valid]].astype(np.float64)
    w = np.where(np.isfinite(w), w, 1.0)
    if power != 1.0:
        w = np.power(np.clip(w, 0.0, None), float(power))
    own = np.isin(row_pitcher[valid], list(staff))
    total = float(w.sum())
    if total <= 0.0:
        return float("nan"), float(own.mean()), float("nan")
    return float(w[own].sum() / total), float(own.mean()), float(total * total / (w @ w) / w.size)


def concentration_report(
    duckdb_path: str,
    sim_dir: str,
    seasons: list[int],
    powers: dict[str, float] | None = None,
) -> dict[str, dict]:
    """Run the concentration check on the matrices in ``sim_dir``.

    The check covers the two actors whose rows carry a pitching staff: the
    catchers over the pitch pool and the fielders over the batted-ball pool.
    Each matrix's entry summarizes, over its live profiles, the own-staff
    ratio (the weighted own-staff share over the unweighted share) and the
    effective-sample share (:func:`concentration_share`). ``powers`` maps a
    matrix name to its fitted power; the default 1.0 keeps the raw score.
    Returns the entries by matrix name; a matrix with no file has no entry.
    """
    pw = powers or {}
    season_list = sql_seasons(seasons)
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        pp = con.execute(
            "SELECT season, catcher_id, pitcher_id FROM sim.pitch_pool "
            f"WHERE season IN ({season_list}) AND catcher_id IS NOT NULL AND catcher_id > 0"
        ).fetchnumpy()
        bb = con.execute(
            "SELECT season, fielder_player_id, fielded_by_position, pitcher_id "
            f"FROM sim.outcome_pool WHERE season IN ({season_list}) "
            "AND fielder_player_id IS NOT NULL AND fielder_player_id > 0"
        ).fetchnumpy()
    finally:
        con.close()

    def _load(name: str):
        p = os.path.join(sim_dir, f"{name}.npz")
        if not os.path.exists(p):
            return None, None
        z = np.load(p, allow_pickle=False)
        return json.loads(str(z["index"])), z["matrix"]

    def _summarize(entries: list[tuple[float, float, float]]) -> dict:
        arr = np.asarray([e for e in entries if all(np.isfinite(e))], dtype=np.float64)
        if arr.size == 0:
            return {"profiles": 0}
        ratio = arr[:, 0] / np.maximum(arr[:, 1], 1e-9)
        return {
            "profiles": int(arr.shape[0]),
            "own_share_weighted_median": float(np.median(arr[:, 0])),
            "own_share_unweighted_median": float(np.median(arr[:, 1])),
            "ratio_median": float(np.median(ratio)),
            "ratio_p90": float(np.percentile(ratio, 90)),
            "ratio_max": float(ratio.max()),
            "ess_share_median": float(np.median(arr[:, 2])),
        }

    report: dict[str, dict] = {}
    # --- catchers over the pitch pool
    for name in ("catcher", "catcher_throwing"):
        index, mat = _load(name)
        if index is None:
            continue
        seasons_arr = np.ma.filled(pp["season"], 0).astype(np.int64)
        cid = np.ma.filled(pp["catcher_id"], 0).astype(np.int64)
        pid = np.ma.filled(pp["pitcher_id"], 0).astype(np.int64)
        col = np.fromiter(
            (index.get(f"{c}:{s}", -1) for c, s in zip(cid, seasons_arr, strict=False)),
            dtype=np.int64,
            count=cid.size,
        )
        entries = []
        for key, row in index.items():
            c, s = (int(x) for x in key.split(":"))
            in_season = seasons_arr == s
            staff = set(pid[in_season & (cid == c)].tolist())
            if not staff:
                continue
            entries.append(
                concentration_share(
                    mat, row, col[in_season], pid[in_season], staff, pw.get(name, 1.0)
                )
            )
        report[name] = _summarize(entries)
    # --- fielders over the batted-ball pool, per position
    seasons_arr = np.ma.filled(bb["season"], 0).astype(np.int64)
    fid = np.ma.filled(bb["fielder_player_id"], 0).astype(np.int64)
    fpos = np.ma.filled(bb["fielded_by_position"], 0).astype(np.int64)
    pid = np.ma.filled(bb["pitcher_id"], 0).astype(np.int64)
    for pnum, pos in _FIELDER_POSITION_NAMES.items():
        index, mat = _load(f"fielder_{pos}")
        if index is None:
            continue
        at_pos = fpos == pnum
        col = np.fromiter(
            (
                index.get(f"{f}:{pos}:{s}", -1) if ok else -1
                for f, s, ok in zip(fid, seasons_arr, at_pos, strict=False)
            ),
            dtype=np.int64,
            count=fid.size,
        )
        entries = []
        for key, row in index.items():
            f, _p, s = key.split(":")
            f, s = int(f), int(s)
            in_season = seasons_arr == s
            staff = set(pid[in_season & at_pos & (fid == f)].tolist())
            if not staff:
                continue
            entries.append(
                concentration_share(
                    mat,
                    row,
                    col[in_season],
                    pid[in_season],
                    staff,
                    pw.get(f"fielder_{pos}", pw.get("fielder", 1.0)),
                )
            )
        report[f"fielder_{pos}"] = _summarize(entries)
    return report
