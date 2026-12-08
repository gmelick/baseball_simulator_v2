"""The betting routes under ``/api/betting``.

The routes give the edges and the +EV bet signals. /edges and /signals live in
api/routes/betting.py.

ISOLATION STRATEGY (as in test_api_games.py)
--------------------------------------------
These tests build a small FastAPI app with only the betting router, not
``api.app.main.create_app()``. So the similarity-engine lifespan and the live ingestion
pipeline never start. The router reads ``app.state.pg_pool`` and the games
router's simulation seam (``sim_factory_ref``). The tests attach both directly:

  * ``pg_pool`` -- a fake asyncpg pool and connection. For /edges and /signals, the
    route hands it to a monkeypatched ``resolve_game_state``, so the simulation
    runs with no live Postgres or DuckDB.
  * ``sim_factory_ref`` -- the no-DB factory, so the BatchRunner runs a real, fast,
    in-process batch over the in-memory synthetic bundle.

So /edges and /signals run the real simulation loop, the real betting math and the
real serializers. The prices come from the injected query parameters; the fake
pool holds no stored line, so a market with no injected price has no price at all
(``odds_source`` "none", no report). No test invents a stored price.
"""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import simulation.simulate_matchup as matchup_mod
from api.routes.betting import router as betting_router
from simulation.game_state import GameState

# The no-DB, picklable factory. The app's factory ref points here, so /edges and
# /signals run a real batch over the in-memory synthetic bundle, with no DuckDB.
NO_DB_FACTORY_REF = "simulation.run_batch:rng_driven_machine_factory"


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class _FakePool:
    """A fake asyncpg pool/connection.

    Exposes ``fetch`` returning canned rows. /edges + /signals do not depend on
    them (resolve_game_state is monkeypatched), but the pool must be present so
    the route's ``_get_pool`` does not 503.
    """

    def __init__(self, rows=None):
        self._rows = rows if rows is not None else []
        self.fetch_calls: list = []

    async def fetch(self, sql, *args):
        self.fetch_calls.append((sql, args))
        return self._rows

    async def fetchrow(self, sql, *args):  # pragma: no cover -- not used here
        return self._rows[0] if self._rows else None


def _small_game_state() -> GameState:
    """A minimal but valid GameState the monkeypatched resolver returns."""
    state = GameState(pitcher_id=600001, bat_hand="R", season=2024)
    state.away_lineup = [101, 102, 103, 104, 105, 106, 107, 108, 109]
    state.home_lineup = [201, 202, 203, 204, 205, 206, 207, 208, 209]
    state.away_lineup_slot = 0
    state.home_lineup_slot = 0
    state.batter_id = 101
    state.throw_hand = "R"
    return state


# ---------------------------------------------------------------------------
# App builders
# ---------------------------------------------------------------------------


def _build_app(*, pool, factory_ref=NO_DB_FACTORY_REF) -> FastAPI:
    """A small app with only the betting router and the app.state the routes read."""
    app = FastAPI()
    app.include_router(betting_router)
    app.state.pg_pool = pool
    app.state.sim_cache = None  # BatchRunner picks its own backend
    app.state.sim_factory_ref = factory_ref  # the testability seam
    return app


@pytest.fixture
def patch_resolver(monkeypatch):
    """Monkeypatch resolve_game_state (as imported into simulation.simulate_matchup) so the
    betting router's reused sim seam runs without a live Postgres/DuckDB."""

    async def _fake_resolve_game_state(conn, game_pk, **kwargs):
        return _small_game_state()

    monkeypatch.setattr(matchup_mod, "resolve_game_state", _fake_resolve_game_state)
    return _fake_resolve_game_state


# ===========================================================================
# GET /api/betting/games/{game_pk}/edges
# ===========================================================================


def test_edges_returns_numpy_free_reports_incl_run_line(patch_resolver):
    app = _build_app(pool=_FakePool())
    client = TestClient(app)

    # The case injects every price of the three full-game markets, with a
    # total_line and a run_line inside the simulated distribution. A line outside
    # it puts every iteration on one side: a 0/1 sim prob carries no priceable
    # edge, and the route skips it. The default request prices all fifteen game
    # markets (test_segment_edges.py covers them), so this case names three.
    resp = client.get(
        "/api/betting/games/745001/edges?n_iterations=120&base_seed=7"
        "&home_ml=-120&away_ml=105"
        "&over_ml=-110&under_ml=-110&total_line=1.5"
        "&home_rl_ml=-115&away_rl_ml=-105&run_line=-0.5"
        "&markets=moneyline,total,runline"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["game_pk"] == 745001
    # The three full-game markets -> 6 reports (both sides each).
    labels = {e["label"] for e in body["edges"]}
    assert labels == {"moneyline", "total", "run_line"}
    assert len(body["edges"]) == 6

    # Each report is the EdgeReportModel shape (numpy-free).
    for e in body["edges"]:
        for key in ("sim_prob", "market_fair_prob", "edge", "ev", "offered_american"):
            assert isinstance(e[key], int | float)
        assert isinstance(e["positive_edge"], bool)
        assert e["side"] in ("home", "away", "over", "under")

    assert body["odds_source"] == {
        "moneyline": "injected",
        "total": "injected",
        "runline": "injected",
    }
    # Full round-trip proves numpy-free.
    json.dumps(body)


def test_edges_respects_injected_odds_and_market_filter(patch_resolver):
    app = _build_app(pool=_FakePool())
    client = TestClient(app)

    # Only the run-line market, with injected prices + line.
    resp = client.get(
        "/api/betting/games/745001/edges"
        "?n_iterations=30&base_seed=3&markets=runline"
        "&home_rl_ml=-110&away_rl_ml=-110&run_line=-1.5"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["markets"] == ["runline"]
    assert body["odds_source"]["runline"] == "injected"
    assert {e["label"] for e in body["edges"]} == {"run_line"}
    # The injected price is reflected on the offered side.
    for e in body["edges"]:
        assert e["offered_american"] == -110.0
    # Each side carries its own spread: home -1.5, away +1.5 (the run lines
    # scored by shape, SIM-549).
    assert {e["side"]: e["line"] for e in body["edges"]} == {"home": -1.5, "away": 1.5}
    assert body["run_line_pricing"] == {
        "shape": "pair",
        "home_line": -1.5,
        "away_line": 1.5,
        "reference_margin": None,
        "reference_source": None,
    }


def test_a_market_with_no_price_gets_no_report_and_source_none(patch_resolver):
    """No injected price and no stored row: the market is not priced at all."""
    app = _build_app(pool=_FakePool())
    client = TestClient(app)
    resp = client.get(
        "/api/betting/games/745001/edges?n_iterations=120&base_seed=7"
        "&markets=moneyline,total,runline&over_ml=-110&under_ml=-110&total_line=1.5"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["odds_source"] == {"moneyline": "none", "total": "injected", "runline": "none"}
    assert {e["label"] for e in body["edges"]} == {"total"}


def test_edges_with_no_price_anywhere_is_an_empty_report_list(patch_resolver):
    app = _build_app(pool=_FakePool())
    client = TestClient(app)
    resp = client.get(
        "/api/betting/games/745001/edges?n_iterations=20&base_seed=3"
        "&markets=moneyline,total,runline"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["edges"] == []
    assert set(body["odds_source"].values()) == {"none"}


@pytest.mark.parametrize(
    ("query", "market", "missing"),
    [
        ("markets=moneyline&home_ml=-120", "moneyline", "away_ml"),
        ("markets=total&over_ml=-110&under_ml=-110", "total", "total_line"),
        ("markets=total&total_line=8.5", "total", "over_ml"),
        ("markets=runline&run_line=-1.5", "runline", "home_rl_ml"),
        ("markets=runline&away_run_line=1.5", "runline", "home_rl_ml"),
    ],
)
def test_a_part_of_a_full_game_markets_prices_is_422(patch_resolver, query, market, missing):
    """A full-game market prices from injected params only when all are given."""
    app = _build_app(pool=_FakePool())
    client = TestClient(app)
    resp = client.get(f"/api/betting/games/745001/edges?n_iterations=5&{query}")
    assert resp.status_code == 422, resp.text
    detail = resp.json()["detail"]
    assert detail.startswith(f"{market}:")
    assert missing in detail


def test_an_injected_away_run_line_with_the_rest_is_priced(patch_resolver):
    """Two separate run-line bets with no injected reference prices: the flat 1.05."""
    app = _build_app(pool=_FakePool())
    client = TestClient(app)
    resp = client.get(
        "/api/betting/games/745001/edges?n_iterations=30&base_seed=3&markets=runline"
        "&home_rl_ml=-110&away_rl_ml=-110&run_line=-1.5&away_run_line=-1.5"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["odds_source"]["runline"] == "injected"
    assert body["run_line_pricing"]["shape"] != "pair"
    assert body["run_line_pricing"]["reference_margin"] == pytest.approx(1.05)


def test_edges_bad_market_is_422(patch_resolver):
    app = _build_app(pool=_FakePool())
    client = TestClient(app)
    resp = client.get("/api/betting/games/745001/edges?markets=spread")
    assert resp.status_code == 422


def test_edges_no_pool_is_503():
    app = FastAPI()
    app.include_router(betting_router)
    app.state.pg_pool = None
    app.state.sim_cache = None
    client = TestClient(app)
    resp = client.get("/api/betting/games/745001/edges")
    assert resp.status_code == 503


def test_edges_unknown_game_is_404(monkeypatch):
    from simulation.setup.resolve_lineup import LineupResolutionError

    async def _raise(conn, game_pk, **kwargs):
        raise LineupResolutionError(f"game_pk={game_pk} not found")

    monkeypatch.setattr(matchup_mod, "resolve_game_state", _raise)
    app = _build_app(pool=_FakePool())
    client = TestClient(app)
    resp = client.get("/api/betting/games/999999/edges?n_iterations=5")
    assert resp.status_code == 404


# ===========================================================================
# GET /api/betting/games/{game_pk}/signals
# ===========================================================================


def test_signals_returns_ranked_positive_ev_only(patch_resolver):
    app = _build_app(pool=_FakePool())
    client = TestClient(app)

    # A permissive gate so we surface signals; inject lopsided odds (a big
    # underdog price on a side the sim likes) to guarantee at least one +EV bet.
    resp = client.get(
        "/api/betting/games/745001/signals"
        "?n_iterations=60&base_seed=11&markets=moneyline"
        "&home_ml=400&away_ml=-600&min_edge=0.0"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["game_pk"] == 745001
    sigs = body["signals"]
    # Every emitted signal is strictly +EV with a positive edge, and ranked by EV.
    evs = [s["ev"] for s in sigs]
    assert evs == sorted(evs, reverse=True)  # EV descending
    for i, s in enumerate(sigs):
        assert s["rank"] == i
        assert s["ev"] > 0.0
        assert s["edge"] > 0.0
        assert 0.0 <= s["stake_fraction"] <= body["config"]["max_stake_fraction"]
        # The full source EdgeReport is nested.
        assert "report" in s and "sim_prob" in s["report"]
    # config echo carries the gate that produced them.
    assert body["config"]["kelly_fraction"] == 0.25
    json.dumps(body)  # numpy-free


def test_signals_gate_excludes_non_positive_ev(patch_resolver):
    """A high min_edge gate yields an empty (but valid) signal list."""
    app = _build_app(pool=_FakePool())
    client = TestClient(app)
    resp = client.get(
        "/api/betting/games/745001/signals"
        "?n_iterations=40&base_seed=5&markets=moneyline&home_ml=-120&away_ml=105"
        "&min_edge=0.99"
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["signals"] == []


def test_signals_with_no_price_emit_nothing(patch_resolver):
    """A market with no price gives no report, so no signal."""
    app = _build_app(pool=_FakePool())
    client = TestClient(app)
    resp = client.get(
        "/api/betting/games/745001/signals"
        "?n_iterations=20&base_seed=5&markets=moneyline&min_edge=0.0"
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["signals"] == []


def test_signals_no_pool_is_503():
    app = FastAPI()
    app.include_router(betting_router)
    app.state.pg_pool = None
    app.state.sim_cache = None
    client = TestClient(app)
    resp = client.get("/api/betting/games/745001/signals")
    assert resp.status_code == 503


# ===========================================================================
# The retired line-movement and CLV routes (SIM-642)
# ===========================================================================


@pytest.mark.parametrize("path", ["line-movement", "clv"])
def test_the_retired_line_routes_are_gone(path):
    app = _build_app(pool=_FakePool(rows=[]))
    client = TestClient(app)
    resp = client.get(f"/api/betting/games/745001/{path}?market_type=moneyline")
    assert resp.status_code == 404


# ===========================================================================
# The calibration wiring in /edges
# ===========================================================================


def test_edges_uses_calibration_map_from_app_state(patch_resolver):
    """The route passes app.state.calibration_map to win_probability.

    Strategy: attach a calibration map that always returns 0.1 (strongly
    away-biased) and verify the moneyline HOME sim_prob is ~0.1 — far from the
    ~0.5 the identity map would give.  Uses a fixed base_seed for
    determinism and requests moneyline-only so the home sim_prob is unambiguous.
    """
    from simulation.outputs.win_probability import CalibrationMap

    # A map that clamps all sim probabilities to 0.1 regardless of the raw value.
    biased_map = CalibrationMap(fn=lambda _p: 0.1, name="away-bias-test")

    app = _build_app(pool=_FakePool())
    app.state.calibration_map = biased_map
    client = TestClient(app)

    resp = client.get(
        "/api/betting/games/745001/edges?n_iterations=120&base_seed=42&markets=moneyline"
        "&home_ml=-110&away_ml=-110"
    )
    assert resp.status_code == 200, resp.text
    edges = resp.json()["edges"]

    # Home side: calibrated sim_prob should be ~0.1 (the biased map output).
    home_edges = [e for e in edges if e["side"] == "home" and e["label"] == "moneyline"]
    assert home_edges, "expected a moneyline home edge in the response"
    assert home_edges[0]["sim_prob"] == pytest.approx(0.1, abs=0.01), (
        f"calibration map was not applied: got {home_edges[0]['sim_prob']!r}, expected ~0.1"
    )


def test_edges_falls_back_to_identity_when_no_calibration_map(patch_resolver):
    """With no calibration_map on app.state, the route still works.

    The route falls back to IDENTITY_CALIBRATION, with no AttributeError."""
    app = _build_app(pool=_FakePool())
    # Deliberately do NOT set app.state.calibration_map.
    client = TestClient(app)

    resp = client.get(
        "/api/betting/games/745001/edges?n_iterations=40&base_seed=7&markets=moneyline"
        "&home_ml=-110&away_ml=-110"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["game_pk"] == 745001
    # Some edges should be present; no crash.
    assert isinstance(body["edges"], list)
