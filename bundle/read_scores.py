"""Load step 2: read the score matrices and the actor embeddings of the bundle."""

from __future__ import annotations

import json
import os

import numpy as np

from bundle.read_documents import (
    read_json,
)


def load_pitcher_sim(
    art_dir: str, views: dict[str, np.ndarray]
) -> tuple[dict[str, int], np.ndarray | None]:
    """Load the pitcher similarity index and its dense matrix.

    Returns ({}, None) when the bundle has no file. The matrix is None for an npz
    without it.
    """
    ps_index: dict[str, int] = {}
    ps_matrix: np.ndarray | None = None
    ps_path = os.path.join(art_dir, "pitcher_sim.npz")
    if os.path.exists(ps_path):
        # A worker takes the dense matrix from the shared view; the parent reads it from
        # the npz. Either way the loader reads only the small ``index`` from disk and
        # never parses the large ``sims`` JSON.
        mv = views.get("pitcher_sim.matrix")
        # The bundle never carries a pickle. Every load here refuses
        # one, and ``_savez_plain`` keeps the builder from writing one.
        z = np.load(ps_path, allow_pickle=False)
        ps_index = json.loads(str(z["index"]))
        if isinstance(mv, np.ndarray):
            ps_matrix = mv
        elif "pitcher_sim_matrix" in z.files:
            ps_matrix = z["pitcher_sim_matrix"]
    return ps_index, ps_matrix


def load_actor_sim(art_dir: str, views: dict[str, np.ndarray]) -> dict[str, dict]:
    """Load the actor score matrices, each from its shared view when one exists.

    Returns {role: {"index": {key: row}, "matrix": array}}, or {} when the bundle has none.
    """
    actor_sim: dict[str, dict] = {}
    sim_dir = os.path.join(art_dir, "actor_sim")
    sim_manifest = read_json(sim_dir, "manifest.json") or {}
    for name in sim_manifest.get("sizes", {}):
        p = os.path.join(sim_dir, f"{name}.npz")
        if not os.path.exists(p):
            continue
        z = np.load(p, allow_pickle=False)
        mv = views.get(f"actor_sim.{name}.matrix")
        actor_sim[name] = {
            "index": json.loads(str(z["index"])),
            "matrix": mv if isinstance(mv, np.ndarray) else z["matrix"],
        }
    return actor_sim


#: The actor tables whose (id, season) metrics vector ``export_actor_embeddings`` writes as
#: an embedding. The draws use each embedding's keys to find a pool row's actor in the
#: actor score matrices.
ACTOR_TABLES = {
    "batter": "batter_season_metrics",
    "catcher": "catcher_season_metrics",
    "fielder": "fielder_season_metrics",
    "baserunner": "baserunner_season_metrics",
    "manager": "manager_season_metrics",
    # The pitcher's outcomes against the run (sb_against_per_9, cs_rate_forced,
    # steal_attempt_rate_allowed) weight the steal draw. The id column resolves to
    # pitcher_id through the export's `endswith("_id")` rule.
    "pitcher_steal": "pitcher_steal_metrics",
}


def load_actor_embeddings(art_dir: str, views: dict[str, np.ndarray]) -> dict[str, dict]:
    """Load each actor's embedding; an actor without a file is absent."""
    actor_emb: dict[str, dict] = {}
    for actor in ACTOR_TABLES:
        p = os.path.join(art_dir, f"{actor}_emb.npz")
        if os.path.exists(p):
            # With all three arrays in views, the loader reads only the small JSON
            # members from the npz: np.load reads a member only on access.
            shared = [views.get(f"actor_emb.{actor}.{a}") for a in ("vecs", "mean", "std")]
            use_views = all(isinstance(v, np.ndarray) for v in shared)
            z = np.load(p, allow_pickle=False)
            keys = json.loads(str(z["keys"]))
            if use_views:
                vecs, mean, std = shared
            else:
                vecs, mean, std = z["vecs"], z["mean"], z["std"]
            actor_emb[actor] = {
                "key_index": {k: i for i, k in enumerate(keys)},
                "vecs": vecs,
                "mean": mean,
                "std": std,
                "features": json.loads(str(z["features"])),
            }
    return actor_emb
