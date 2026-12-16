"""Build the actor score matrices that the draws look up.

An actor score matrix holds one engine's 0-to-1 similarity between every two player-seasons
of one role, for example two catcher-seasons. The nightly bundle build writes each matrix to
``<out_dir>/actor_sim/<name>.npz``, with a ``manifest.json`` and a ``concentration.json``
(``similarity/check_concentration.py``).
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

import numpy as np

from bundle.write_files import _savez_plain
from similarity.check_concentration import (
    CONCENTRATION_MAX_RATIO,
    FIELDER_POSITION_NAMES,
    concentration_report,
)

log = logging.getLogger("engine_artifacts")


#: The engine class of each role, as (module, class). The table lives here, not in
#: api.app.state's registry, so this build never imports the API layer.
_ACTOR_SIM_ENGINES: dict[str, tuple[str, str]] = {
    "batter": ("similarity.engines.batter", "BatterSimilarityEngine"),
    "catcher": ("similarity.engines.catcher", "CatcherSimilarityEngine"),
    "fielder": ("similarity.engines.fielder", "FielderSimilarityEngine"),
    "baserunner_steal": (
        "similarity.engines.baserunner_steal",
        "BaserunnerStealSimilarityEngine",
    ),
    "baserunner": ("similarity.engines.baserunner", "BaserunnerSimilarityEngine"),
    "pitcher_steal": (
        "similarity.engines.pitcher_steal",
        "PitcherStealSimilarityEngine",
    ),
    # The manager (the usage sub-score weights the pitching-change draw).
    "manager": ("similarity.engines.manager", "ManagerSimilarityEngine"),
}


#: The matrices by name. Each spec names the engine, the score attribute of the
#: engine's SimilarityResult, and the result's key attributes. The keys join into
#: the matrix index's "a:b[:c]" string.
_ACTOR_SIM_SPECS: dict[str, dict] = {
    # The manager's USAGE similarity weights the pitching-change draw. It reads
    # the starters' pitch counts, the pulls before 100 pitches, the closer's
    # entry leverage, the high-leverage reliever share, the opener and bulk
    # rates, and the use of the available relievers. The concentration check
    # skips it by design: the live manager's own rows should carry more weight.
    # The fit's floor on the effective sample size guards it instead.
    "manager_usage": {
        "engine": "manager",
        "score": "usage_score",
        "keys": ("manager_id", "season"),
    },
    "batter": {"engine": "batter", "score": "score", "keys": ("batter_id", "season")},
    "catcher": {"engine": "catcher", "score": "score", "keys": ("catcher_id", "season")},
    "catcher_throwing": {
        "engine": "catcher",
        "score": "throwing_score",
        "keys": ("catcher_id", "season"),
    },
    "runner_steal": {
        "engine": "baserunner_steal",
        "score": "score",
        "keys": ("player_id", "season"),
    },
    "runner_adv": {"engine": "baserunner", "score": "score", "keys": ("player_id", "season")},
    "pitcher_steal": {
        "engine": "pitcher_steal",
        "score": "score",
        "keys": ("pitcher_id", "season"),
    },
}


#: The engines that also score their THIN profiles (the ones below the engine's
#: sample minimum), so the matrices cover every runner-season the pools hold.
#: Without them, about two thirds of the steal rows and half of the advancement
#: rows have no score.
_THIN_PROFILE_ENGINES = frozenset({"baserunner", "baserunner_steal"})


def _default_actor_engine_loader(module_path: str, class_name: str):
    """Import ``module_path`` and return its class ``class_name``."""
    import importlib

    return getattr(importlib.import_module(module_path), class_name)


# A test swaps this loader for one that returns a fake engine.
_ENGINE_LOADER = _default_actor_engine_loader


def _key_of(result, key_attrs: tuple[str, ...]) -> str:
    """The matrix index key of one query result: its key attributes joined by ``:``."""
    # A list comprehension, not ``str.join(<generator>)``: the generator form
    # segfaulted in this hot loop, and this form ran clean. The crash is
    # stochastic (CLAUDE.md §2a), so this form is a precaution, not a proven fix.
    return ":".join([str(getattr(result, a)) for a in key_attrs])


def _matrix_from_queries(
    profile_keys: list[tuple], query_fn, key_attrs: tuple[str, ...], score_attr: str
) -> tuple[dict[str, int], np.ndarray]:
    """Score each profile against the others with the engine's own query.

    Returns ``(index, matrix)``: the key-to-row index and a dense float32
    matrix, with 1.0 on the diagonal and NaN for a pair the query does not score.
    """
    index = {":".join(str(x) for x in k): i for i, k in enumerate(profile_keys)}
    n = len(index)
    mat = np.full((n, n), np.nan, dtype=np.float32)
    for i, k in enumerate(profile_keys):
        mat[i, i] = 1.0
        for r in query_fn(*k):
            j = index.get(_key_of(r, key_attrs))
            if j is not None:
                mat[i, j] = float(getattr(r, score_attr))
    return index, mat


def _write_actor_sim(out_dir: str, name: str, index: dict[str, int], mat: np.ndarray) -> None:
    """Save one matrix and its key index as ``<out_dir>/<name>.npz``."""
    _savez_plain(os.path.join(out_dir, f"{name}.npz"), index=json.dumps(index), matrix=mat)


def build_actor_sim_matrices(
    duckdb_path: str,
    out_dir: str,
    seasons: list[int],
    *,
    limit: int | None = None,
    strict: bool = False,
    only: set[str] | None = None,
) -> dict[str, int]:
    """Write the actor score matrices of ``seasons`` to ``<out_dir>/actor_sim/``.

    The build writes one ``.npz`` file per matrix, the ``manifest.json`` and
    the concentration report (``concentration.json``). Returns the matrix sizes
    by name. ``limit`` scores only the first N profiles of each matrix, for a
    quick check. When the worst p90 own-staff ratio exceeds
    :data:`CONCENTRATION_MAX_RATIO`, ``strict`` raises ``RuntimeError``;
    otherwise the build logs a warning.

    ``only`` (matrix names, for example ``{"manager_usage"}``) rebuilds those
    matrices alone and MERGES their sizes into the existing manifest. It
    rebuilds one matrix without paying for the others, which helps when a
    full build segfaults (CLAUDE.md §2a). That mode skips the concentration
    report.
    """
    sim_dir = os.path.join(out_dir, "actor_sim")
    os.makedirs(sim_dir, exist_ok=True)
    season_set = {int(s) for s in seasons}
    sizes: dict[str, int] = {}
    if only:
        manifest_path = os.path.join(sim_dir, "manifest.json")
        if os.path.exists(manifest_path):
            with open(manifest_path, encoding="utf-8") as fh:
                sizes = dict(json.load(fh).get("sizes", {}))
    engines: dict[str, Any] = {}

    def _engine(name: str):
        eng = engines.get(name)
        if eng is None:
            module, cls = _ACTOR_SIM_ENGINES[name]
            eng = _ENGINE_LOADER(module, cls)(duckdb_path=duckdb_path)
            if name in _THIN_PROFILE_ENGINES:
                eng.build(seasons=sorted(season_set), include_below_minimum=True)
            else:
                eng.build(seasons=sorted(season_set))
            engines[name] = eng
        return eng

    for name, spec in _ACTOR_SIM_SPECS.items():
        if only and name not in only:
            continue
        eng = _engine(spec["engine"])
        keys = sorted(k for k in eng._profiles if int(k[-1]) in season_set)
        if limit is not None:
            keys = keys[:limit]
        index, mat = _matrix_from_queries(keys, eng.query, spec["keys"], spec["score"])
        _write_actor_sim(sim_dir, name, index, mat)
        sizes[name] = len(index)
        log.info("actor_sim[%s]: %d x %d", name, len(index), len(index))
    if not only or any(n.startswith("fielder_") for n in only):
        feng = _engine("fielder")
        for pos in FIELDER_POSITION_NAMES.values():
            if only and f"fielder_{pos}" not in only:
                continue
            keys = sorted(k for k in feng._profiles if k[1] == pos and int(k[2]) in season_set)
            if limit is not None:
                keys = keys[:limit]
            index, mat = _matrix_from_queries(
                keys, feng.query, ("player_id", "position", "season"), "score"
            )
            _write_actor_sim(sim_dir, f"fielder_{pos}", index, mat)
            sizes[f"fielder_{pos}"] = len(index)
            log.info("actor_sim[fielder_%s]: %d x %d", pos, len(index), len(index))
    with open(os.path.join(sim_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"seasons": sorted(season_set), "sizes": sizes}, fh, indent=2)
    if only:
        return sizes

    report = concentration_report(duckdb_path, sim_dir, sorted(season_set))
    with open(os.path.join(sim_dir, "concentration.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    worst = max((v.get("ratio_p90", 0.0) for v in report.values()), default=0.0)
    if worst > CONCENTRATION_MAX_RATIO:
        msg = (
            f"actor_sim concentration: a matrix's p90 own-staff ratio is {worst:.2f} "
            f"(> {CONCENTRATION_MAX_RATIO}); the draw would lean on the live player's team"
        )
        if strict:
            raise RuntimeError(msg)
        log.warning(msg)
    return sizes
