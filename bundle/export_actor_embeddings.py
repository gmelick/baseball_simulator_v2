"""Build step 2: export the actor embeddings, each player-season's metrics vector.

The export writes one ``{actor}_emb.npz`` per actor of ``bundle.read_scores.ACTOR_TABLES``:
the keys and the feature names as JSON strings, the vectors, and each feature's mean and
standard deviation. ``bundle.read_scores.load_actor_embeddings`` reads the files.
"""

from __future__ import annotations

import json
import logging
import os

import duckdb
import numpy as np

from bundle.read_scores import ACTOR_TABLES
from bundle.write_files import _savez_plain

log = logging.getLogger("engine_artifacts")


_NUMERIC_TYPES = {"DOUBLE", "FLOAT", "REAL", "INTEGER", "BIGINT", "SMALLINT", "DECIMAL"}


#: The catcher's got-away columns stay out of the catcher's embedding. As a similarity
#: feature, a catcher's got-away rate measures his staff's wildness, not his blocking.
#: The receiving ratio reads the got-aways from the pool instead, as a draw WEIGHT on
#: the got-away row.
_EMBEDDING_EXCLUDE: dict[str, frozenset[str]] = {
    "catcher": frozenset(
        {
            "expected_pbwp",
            "actual_pbwp",
            "blocks_above_average",
            "blocking_runs",
            "blocks_aa_bounced",
            "blocks_aa_high",
            "blocks_aa_lateral",
            "sample_uncaught_k3",
            "uncaught_k3_rate_eb",
        }
    ),
}


def build_actor_embeddings(con: duckdb.DuckDBPyConnection, out_dir: str) -> dict[str, int]:
    """Write one embedding file per actor engine. Returns the row count per actor.

    Each file holds every (id, season) vector, the feature means and standard
    deviations, and the feature names. At draw time the sampler uses the file's keys to
    find each pool row's actor in the actor score matrices; the score comes from the
    matrix. The features leave out the ``sample_*`` columns and the columns of
    ``_EMBEDDING_EXCLUDE``.
    """
    os.makedirs(out_dir, exist_ok=True)
    counts: dict[str, int] = {}
    for actor, table in ACTOR_TABLES.items():
        schema = con.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            f"WHERE table_schema='derived' AND table_name='{table}' ORDER BY ordinal_position"
        ).fetchall()
        id_col = next(c for c, _ in schema if c.endswith("_id") or c == "player_id")
        feats = [
            c
            for c, dt in schema
            if dt.upper() in _NUMERIC_TYPES
            and c not in (id_col, "season")
            and not c.startswith("sample_")
            and c not in _EMBEDDING_EXCLUDE.get(actor, frozenset())
        ]
        # The fielder table holds one row per player, position and season. A
        # player_id:season key would merge a player's positions, so the fielder key is
        # player_id:position:season. Every other actor keeps the player_id:season key
        # the sampler looks up.
        use_position = actor == "fielder" and any(c == "position" for c, _ in schema)
        select = [id_col, "season"] + (["position"] if use_position else []) + feats
        d = con.execute(f"SELECT {', '.join(select)} FROM derived.{table}").fetchnumpy()
        ids = np.ma.filled(d[id_col], 0).astype(np.int64)
        seasons = np.ma.filled(d["season"], 0).astype(np.int64)
        if use_position:
            positions = np.asarray(d["position"], dtype=object)
            keys = [
                f"{int(i)}:{p}:{int(s)}" for i, p, s in zip(ids, positions, seasons, strict=False)
            ]
        else:
            keys = [f"{int(i)}:{int(s)}" for i, s in zip(ids, seasons, strict=False)]
        mat = np.stack(
            [np.ma.filled(np.ma.asarray(d[f]).astype(np.float32), np.nan) for f in feats],
            axis=1,
        )
        mean = np.nan_to_num(np.nanmean(mat, axis=0)).astype(np.float32)
        std = np.nan_to_num(np.nanstd(mat, axis=0), nan=1.0).astype(np.float32)
        std[std == 0.0] = 1.0
        _savez_plain(
            os.path.join(out_dir, f"{actor}_emb.npz"),
            keys=json.dumps(keys),
            vecs=np.nan_to_num(mat).astype(np.float32),
            mean=mean,
            std=std,
            features=json.dumps(feats),
        )
        counts[actor] = len(keys)
        log.info("%s_emb: %d (id,season) rows × %d features", actor, len(keys), len(feats))
    return counts
