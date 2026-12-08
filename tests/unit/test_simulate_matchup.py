"""The one way in (``simulation/simulate_matchup.py``): a game id to a finished batch.

The tests run with no database: the lineup resolver is replaced by a fake that
returns a small state, and the machine factory is the no-database factory over
the in-memory bundle. The runner runs the games in this process.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import simulation.simulate_matchup as matchup
from simulation.game_state import GameState
from simulation.run_batch import BatchRunner, GameSpec, InMemoryCache
from simulation.setup.build_game_inputs import park_factor_is_resolved

NO_DB_FACTORY_REF = "simulation.run_batch:rng_driven_machine_factory"
GAME_PK = 745001


def _small_state() -> GameState:
    state = GameState(pitcher_id=600001, bat_hand="R", season=2024)
    state.away_lineup = [101, 102, 103, 104, 105, 106, 107, 108, 109]
    state.home_lineup = [201, 202, 203, 204, 205, 206, 207, 208, 209]
    state.away_lineup_slot = 0
    state.home_lineup_slot = 0
    state.batter_id = 101
    state.throw_hand = "R"
    return state


class _Conn:
    """A connection: the resolver fake reads nothing from it."""


class _AcquirePool:
    """An asyncpg-like pool: ``acquire`` hands out one connection."""

    def __init__(self) -> None:
        self.conn = _Conn()
        self.acquired = 0

    def acquire(self):
        pool = self

        class _Ctx:
            async def __aenter__(self):
                pool.acquired += 1
                return pool.conn

            async def __aexit__(self, *exc):
                return False

        return _Ctx()


@pytest.fixture
def fake_resolver(monkeypatch):
    """Replace the lineup resolver where the set-up step calls it."""
    calls: list[tuple] = []

    async def _fake(conn, game_pk, **kwargs):
        calls.append((conn, game_pk, kwargs))
        return _small_state()

    monkeypatch.setattr(matchup, "resolve_game_state", _fake)
    return calls


# ---------------------------------------------------------------------------
# The machine factory
# ---------------------------------------------------------------------------


def test_the_factory_ref_takes_the_override_then_the_environment_then_production(monkeypatch):
    monkeypatch.setenv("SIM_MACHINE_FACTORY_REF", "d.e:f")
    assert matchup.machine_factory_ref("a.b:c") == "a.b:c"
    assert matchup.machine_factory_ref(None) == "d.e:f"
    assert matchup.machine_factory_ref("") == "d.e:f"
    monkeypatch.delenv("SIM_MACHINE_FACTORY_REF", raising=False)
    assert matchup.machine_factory_ref() == matchup.PRODUCTION_FACTORY_REF
    assert matchup.PRODUCTION_FACTORY_REF == "simulation.make_workers:production_machine_factory"


def test_the_production_ref_names_a_callable_that_exists():
    import importlib

    module, name = matchup.PRODUCTION_FACTORY_REF.split(":")
    assert callable(getattr(importlib.import_module(module), name))


# ---------------------------------------------------------------------------
# Step 1: set up the matchup
# ---------------------------------------------------------------------------


async def test_the_state_comes_back_marked_unresolved(fake_resolver):
    pool = _AcquirePool()
    state = await matchup.resolve_matchup_state(pool, GAME_PK)
    assert park_factor_is_resolved(state) is False
    # The pool's connection reached the resolver, with no fallback rows.
    assert pool.acquired == 1
    assert fake_resolver == [(pool.conn, GAME_PK, {"fallback_rows": None})]


async def test_a_pool_that_is_a_connection_is_used_directly(fake_resolver):
    conn = _Conn()
    rows = [{"player_id": 1}]
    await matchup.resolve_matchup_state(conn, GAME_PK, fallback_rows=rows)
    assert fake_resolver == [(conn, GAME_PK, {"fallback_rows": rows})]


async def test_the_resolver_errors_pass_through(monkeypatch):
    from simulation.setup.resolve_lineup import LineupIncompleteError

    async def _raise(conn, game_pk, **kwargs):
        raise LineupIncompleteError("empty batting order")

    monkeypatch.setattr(matchup, "resolve_game_state", _raise)
    with pytest.raises(LineupIncompleteError, match="empty batting order"):
        await matchup.resolve_matchup_state(_Conn(), GAME_PK)


async def test_the_inputs_come_from_the_shared_builder(monkeypatch):
    seen: list[tuple] = []

    async def _builder(state, *, pool, con, game_pk):
        seen.append((state, pool, con, game_pk))
        return {"built": True}

    monkeypatch.setattr(matchup, "build_sim_kwargs", _builder)
    state, pool, con = object(), object(), object()
    assert await matchup.build_matchup_inputs(state, pool, "777", con=con) == {"built": True}
    assert seen == [(state, pool, con, 777)]


def test_the_roster_override_applies_lineups_then_substitutions_then_the_pitcher():
    base = {
        "home_lineup": [1, 2, 3],
        "away_lineup": [4, 5, 6],
        "pitcher_id": 9,
        "bat_hand": "R",
        "season": 2024,
    }
    sub = SimpleNamespace
    override = sub(
        home_lineup=[11, 12, 13],
        away_lineup=None,
        substitutions=[
            sub(side="home", batting_order=2, player_id=99),
            sub(side="away", batting_order=7, player_id=98),  # outside the lineup: skipped
            sub(side="away", batting_order=1, player_id=97),
        ],
        pitcher_id=55,
        bat_hand=None,
    )
    out = matchup.apply_roster_override(base, override)
    assert out == {
        "home_lineup": [11, 99, 13],
        "away_lineup": [97, 5, 6],
        "pitcher_id": 55,
        "bat_hand": "R",
        "season": 2024,
    }
    assert base["home_lineup"] == [1, 2, 3], "the baseline kwargs must not change"


def test_an_empty_override_changes_nothing():
    base = {"home_lineup": [1], "away_lineup": [2], "pitcher_id": 3, "bat_hand": "L"}
    override = SimpleNamespace(
        home_lineup=None, away_lineup=None, substitutions=[], pitcher_id=None, bat_hand=None
    )
    assert matchup.apply_roster_override(base, override) == base


# ---------------------------------------------------------------------------
# Steps 2 and 3, and the whole way in
# ---------------------------------------------------------------------------


async def test_simulate_matchup_equals_the_steps_called_by_hand(fake_resolver, monkeypatch):
    async def _builder(state, *, pool, con, game_pk):
        return {
            "away_lineup": list(state.away_lineup),
            "home_lineup": list(state.home_lineup),
            "pitcher_id": state.pitcher_id,
            "bat_hand": "R",
            "season": 2024,
        }

    monkeypatch.setattr(matchup, "build_sim_kwargs", _builder)
    runner = BatchRunner(cache=InMemoryCache(), max_workers=1)
    run = await matchup.simulate_matchup(
        _Conn(),
        GAME_PK,
        runner=runner,
        factory_ref=NO_DB_FACTORY_REF,
        n_iterations=4,
        base_seed=11,
        use_cache=False,
    )
    assert run.spec.machine_factory == NO_DB_FACTORY_REF
    assert park_factor_is_resolved(run.state) is False
    assert run.batch.n_iterations == 4
    assert run.batch_seconds >= 0.0

    by_hand = matchup.run_matchup(
        BatchRunner(cache=InMemoryCache(), max_workers=1),
        GameSpec(machine_factory=NO_DB_FACTORY_REF, sim_kwargs=dict(run.spec.sim_kwargs)),
        n_iterations=4,
        base_seed=11,
        use_cache=False,
    )
    # Every value but the wall-clock stamp of the run.
    got, want = run.batch.summary.to_json(), by_hand.summary.to_json()
    got.pop("simulated_at")
    want.pop("simulated_at")
    assert got == want


def test_run_matchup_props_reads_the_runners_prop_set():
    calls: list[tuple] = []

    class _Runner:
        def run_prop_set(self, spec, *, n_iterations, base_seed):
            calls.append((spec, n_iterations, base_seed))
            return "the set"

    spec = GameSpec(machine_factory=NO_DB_FACTORY_REF, sim_kwargs={})
    assert (
        matchup.run_matchup_props(runner=_Runner(), spec=spec, n_iterations=7, base_seed=3)
        == "the set"
    )
    assert calls == [(spec, 7, 3)]
