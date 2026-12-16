"""The one way in: a game id to a finished batch of simulated games.

:func:`simulate_matchup` calls the three steps of a simulation in order:

1. **Set up the matchup** (:mod:`simulation.setup`). :func:`resolve_matchup_state`
   turns the game's stored lineup into a ``GameState``.
   :func:`build_matchup_inputs` looks up the park factor and both managers'
   profiles, then builds the game's inputs (the sim kwargs).
2. **Play the games** (:mod:`simulation.run_batch`). :func:`run_matchup` runs N
   games on the batch runner's worker pool.
3. **Summarize the runs** (:mod:`simulation.outputs`). The runner folds the N
   games into a summary. :func:`run_matchup_props` folds them into every
   player's prop distributions instead.

The API's game routes call these functions. A route keeps the request (the
app's database pool, its runner and its overrides) and the response.

The machine factory
-------------------
A simulated game needs a ``StateMachine`` factory, named by a dotted ref
(``"module:callable"``). :func:`machine_factory_ref` picks it in this order:

1. the caller's override (the API passes ``app.state.sim_factory_ref``);
2. ``$SIM_MACHINE_FACTORY_REF``;
3. :data:`PRODUCTION_FACTORY_REF`, the production factory.

A unit test has no engine-artifact bundle, so it names the no-database factory
``simulation.run_batch:rng_driven_machine_factory`` instead.

The park factor
---------------
:func:`resolve_matchup_state` marks the park factor of every state it returns
as unresolved. :func:`build_matchup_inputs` looks the venue's factor up before
it builds the inputs. A caller that builds the inputs without the lookup gets
``UnresolvedParkFactorError``, not a park-blind simulation (the park-factor
resolution, SIM-452).
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

from simulation.flags import read_str
from simulation.outputs.prop_distributions import PropDistributionSet
from simulation.run_batch import BatchResult, BatchRunner, GameSpec
from simulation.setup.build_game_inputs import build_sim_kwargs, mark_park_factor_unresolved
from simulation.setup.resolve_lineup import resolve_game_state

#: The production machine factory's dotted ref. It builds a sampler over the
#: engine-artifact bundle. The string is part of the result and prop-set cache
#: keys.
PRODUCTION_FACTORY_REF = "simulation.make_workers:production_machine_factory"


def machine_factory_ref(override: str | None = None) -> str:
    """The machine factory's dotted ref.

    The order: ``override``, then ``$SIM_MACHINE_FACTORY_REF``, then
    :data:`PRODUCTION_FACTORY_REF`.
    """
    if override:
        return str(override)
    env_ref = read_str("SIM_MACHINE_FACTORY_REF")
    if env_ref:
        return env_ref
    return PRODUCTION_FACTORY_REF


# ---------------------------------------------------------------------------
# Step 1: set up the matchup
# ---------------------------------------------------------------------------


async def resolve_matchup_state(
    pool: Any, game_pk: int, *, fallback_rows: list[dict[str, Any]] | None = None
) -> Any:
    """Resolve a game's ``GameState`` from its stored lineup.

    The function acquires a connection from the pool (asyncpg's ``async with
    pool.acquire()``). A pool that IS a connection (the mock-pool test idiom) is
    used directly. ``fallback_rows`` are lineup rows to use when the table has
    none (the what-if builds them from the league feed).

    The state comes back with its park factor marked unresolved. It raises the
    resolver's errors: ``LineupNotIngestedError`` (the lineup is not published
    yet), ``LineupIncompleteError`` (the rows do not make a playable game) and
    ``LineupResolutionError`` (the game is not in ``raw.games``).
    """
    acquire = getattr(pool, "acquire", None)
    if acquire is not None:
        async with pool.acquire() as conn:
            state = await resolve_game_state(conn, game_pk, fallback_rows=fallback_rows)
    else:
        # The pool itself exposes fetch / fetchrow (a mock pool or a connection).
        state = await resolve_game_state(pool, game_pk, fallback_rows=fallback_rows)
    mark_park_factor_unresolved(state)
    return state


async def build_matchup_inputs(
    state: Any, pool: Any, game_pk: int, *, con: Any = None
) -> dict[str, Any]:
    """Look up the park factor and both managers' profiles, then build the sim kwargs.

    ``con`` is an analytics DuckDB connection. With None, the lookups read the
    snapshot that the app primed at boot (``prime_park_factor_source``); with
    neither, the park factor stays at the unresolved mark (it equals 1.0), the
    manager profiles stay empty, and the build logs a WARNING.
    """
    return await build_sim_kwargs(state, pool=pool, con=con, game_pk=int(game_pk))


def apply_roster_override(base_kwargs: dict[str, Any], override: Any) -> dict[str, Any]:
    """Return a copy of ``base_kwargs`` with the override's set fields applied.

    ``override`` carries ``home_lineup``, ``away_lineup``, ``substitutions``
    (each with ``side``, ``batting_order`` and ``player_id``), ``pitcher_id`` and
    ``bat_hand``. The order:

    1. A full lineup (``home_lineup`` / ``away_lineup``) replaces that side's
       batting order.
    2. The ``substitutions`` apply left to right to the lineup that step 1
       left. A ``batting_order`` outside the lineup is skipped, so one bad slot
       does not stop the rest of the override.
    3. The pitcher and the bat hand apply last.

    Only a field the caller set (not None) replaces the baseline value, so an
    override of the pitcher alone leaves both lineups as they were.
    """
    kw = dict(base_kwargs)

    # Step 1: full-lineup replacements.
    if override.home_lineup is not None:
        kw["home_lineup"] = [int(x) for x in override.home_lineup]
    if override.away_lineup is not None:
        kw["away_lineup"] = [int(x) for x in override.away_lineup]

    # Step 2: the single-player substitutions.
    if override.substitutions:
        home_lineup = list(kw.get("home_lineup") or [])
        away_lineup = list(kw.get("away_lineup") or [])
        for sub in override.substitutions:
            slot = int(sub.batting_order) - 1  # 1-indexed → 0-indexed
            if sub.side == "home" and 0 <= slot < len(home_lineup):
                home_lineup[slot] = int(sub.player_id)
            elif sub.side == "away" and 0 <= slot < len(away_lineup):
                away_lineup[slot] = int(sub.player_id)
            # A slot outside the lineup is skipped.
        kw["home_lineup"] = home_lineup
        kw["away_lineup"] = away_lineup

    # Step 3: the pitcher and the bat hand.
    if override.pitcher_id is not None:
        kw["pitcher_id"] = int(override.pitcher_id)
    if override.bat_hand is not None:
        kw["bat_hand"] = str(override.bat_hand)
    return kw


# ---------------------------------------------------------------------------
# Steps 2 and 3: play the games and summarize the runs
# ---------------------------------------------------------------------------


def run_matchup(
    runner: BatchRunner,
    spec: GameSpec,
    *,
    n_iterations: int,
    base_seed: int | None,
    use_cache: bool,
) -> BatchResult:
    """Run N games and fold them into a summary (sync; CPU-bound).

    An async caller runs it in a worker thread (``asyncio.to_thread``), so its
    event loop stays free while the games run.
    """
    return runner.run(
        spec,
        n_iterations=n_iterations,
        base_seed=base_seed,
        use_cache=use_cache,
    )


def run_matchup_props(
    *,
    runner: BatchRunner,
    spec: GameSpec,
    n_iterations: int,
    base_seed: int | None,
) -> PropDistributionSet:
    """Run N games and fold them into every player's prop distributions (sync).

    The runner fans the N games out to its worker pool, the pool a summary
    uses, and caches a seeded set. So the projections card and every prop the
    user then clicks read one run (the projections on the worker pool,
    SIM-560). An async caller runs it in a worker thread.
    """
    return runner.run_prop_set(spec, n_iterations=n_iterations, base_seed=base_seed)


@dataclass(frozen=True)
class MatchupRun:
    """One finished batch: the resolved state, the spec it ran and the result.

    ``batch_seconds`` is the wall-clock time of the batch alone, without the
    set-up; the API's latency gauge reads it.
    """

    state: Any
    spec: GameSpec
    batch: BatchResult
    batch_seconds: float


async def simulate_matchup(
    pool: Any,
    game_pk: int,
    *,
    runner: BatchRunner,
    factory_ref: str,
    con: Any = None,
    n_iterations: int = 100,
    base_seed: int | None = None,
    use_cache: bool = True,
) -> MatchupRun:
    """A game id to a finished batch: set up the matchup, play N games, summarize them.

    The set-up reads Postgres through ``pool`` and the analytics DuckDB through
    ``con`` (None reads the snapshot the app primed). The batch runs in a worker
    thread on ``runner``. It raises the lineup resolver's errors
    (:func:`resolve_matchup_state`); the caller maps them to its own answer.
    """
    state = await resolve_matchup_state(pool, game_pk)
    spec = GameSpec(
        machine_factory=factory_ref,
        sim_kwargs=await build_matchup_inputs(state, pool, game_pk, con=con),
    )
    started = time.perf_counter()
    batch = await asyncio.to_thread(
        run_matchup,
        runner,
        spec,
        n_iterations=n_iterations,
        base_seed=base_seed,
        use_cache=use_cache,
    )
    return MatchupRun(
        state=state, spec=spec, batch=batch, batch_seconds=time.perf_counter() - started
    )


__all__ = [
    "PRODUCTION_FACTORY_REF",
    "MatchupRun",
    "apply_roster_override",
    "build_matchup_inputs",
    "machine_factory_ref",
    "resolve_matchup_state",
    "run_matchup",
    "run_matchup_props",
    "simulate_matchup",
]
