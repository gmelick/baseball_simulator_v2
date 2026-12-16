"""The measuring tools read the pool window from the pool, so they follow the year turn (SIM-693).

The pool window has one definition, ``pools.choose_seasons.last_n_seasons``: the four
newest seasons in ``sim.pitch_pool``, the seasons the bundle exports. Three measuring
tools must read the same seasons:

  * ``validation/balanced_game_set.py``, the balanced certifying game set;
  * ``validation/pool_window_census.py``, the census whose window W1 sets the band centres;
  * ``validation/fence_check.py``, when the park geometry names no seasons.

The window rolls with the pool, not with the clock. From 1 January to the first game of
2027 the pool holds no 2027 row, and the tools and the bundle both stay on 2023-2026. The
first 2027 row moves them all to 2024-2027. Every test builds a small in-memory pool; none
reads a live store.
"""

from __future__ import annotations

import json
from datetime import date

import duckdb
import pytest

from pools.choose_seasons import last_n_seasons
from validation import balanced_game_set as bgs
from validation import fence_check as fc
from validation import pool_window_census as census

#: The pool before the first 2027 game, and after it.
BEFORE_THE_TURN = list(range(2017, 2027))
AFTER_THE_TURN = list(range(2017, 2028))
THE_TURN = [
    pytest.param(BEFORE_THE_TURN, [2023, 2024, 2025, 2026], id="no-2027-game-yet"),
    pytest.param(AFTER_THE_TURN, [2024, 2025, 2026, 2027], id="first-2027-game"),
]


class _Stop(Exception):
    """Raised by a stand-in once it has seen what the test asks about."""


#: How a plate appearance ends (class, balls, strikes), and the batted balls: one of each a season.
PA_ENDS = [("swinging_strike", 0, 2), ("ball", 3, 0), ("hit_by_pitch", 0, 0), ("in_play", 0, 0)]
BATTED_BALLS = ["single", "double", "triple", "home_run", "field_error"]


def _pool(seasons: list[int]) -> duckdb.DuckDBPyConnection:
    """A pool with one of each event per season for one pitcher and one batter, and one park.

    A season outside the window on both sides of the turn (2022 and before) holds 100
    strikeouts more, so a strikeout rate that reads it moves off one quarter. Each row weighs
    100, so the two actors pass the tools' minimum samples.
    """
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA sim")
    con.execute("CREATE SCHEMA derived")
    con.execute(
        "CREATE TABLE sim.pitch_pool (season SMALLINT, game_date DATE, pitcher_id INTEGER, "
        "batter_id INTEGER, outcome_type VARCHAR, count_balls SMALLINT, "
        "count_strikes SMALLINT, recency_weight DOUBLE)"
    )
    con.execute(
        "CREATE TABLE sim.outcome_pool (season SMALLINT, game_date DATE, pitcher_id INTEGER, "
        "batter_id INTEGER, events VARCHAR, recency_weight DOUBLE)"
    )
    con.execute(
        "CREATE TABLE derived.park_factors (venue_id INTEGER, season SMALLINT, "
        "factor_type VARCHAR, regressed_factor DOUBLE)"
    )
    for s in seasons:
        # A season's last game is in late October; 2027 has its first game only.
        day = date(s, 4, 1) if s == 2027 else date(s, 10, 28)
        ends = PA_ENDS + PA_ENDS[:1] * (100 if s < 2023 else 0)
        con.executemany(
            "INSERT INTO sim.pitch_pool VALUES (?, ?, 1, 2, ?, ?, ?, 100.0)",
            [[s, day, *end] for end in ends],
        )
        con.executemany(
            "INSERT INTO sim.outcome_pool VALUES (?, ?, 1, 2, ?, 100.0)",
            [[s, day, event] for event in BATTED_BALLS],
        )
        con.execute("INSERT INTO derived.park_factors VALUES (3, ?, 'R', 1.0)", [s])
    return con


class _FakePostgres:
    """One full-day slate in every season asked for: fifteen games of the pool's two actors."""

    def __init__(self) -> None:
        self.slate_seasons: list[int] = []

    async def fetch(self, sql: str, keys: list[int]) -> list[dict]:
        if "raw.games" in sql:
            self.slate_seasons = list(keys)
            return [
                {
                    "game_date": date(s, 6, 1),
                    "season": s,
                    "game_pk": s * 100 + n,
                    "venue_id": 3,
                    "home_team_id": 2 * n,
                    "away_team_id": 2 * n + 1,
                }
                for s in keys
                for n in range(15)
            ]
        if "p_started" in sql:
            return [{"game_pk": pk, "player_id": 1} for pk in keys for _ in range(2)]
        return [
            {"game_pk": pk, "team_id": 0, "player_id": 2, "position_code": "SS", "batting_order": n}
            for pk in keys
            for n in range(18)
        ]

    async def close(self) -> None:
        return None


@pytest.fixture
def postgres(monkeypatch) -> _FakePostgres:
    """A stand-in for the Postgres connection the tools open."""
    fake = _FakePostgres()

    async def _connect(_dsn: str) -> _FakePostgres:
        return fake

    monkeypatch.setattr("asyncpg.connect", _connect)
    monkeypatch.setattr(bgs, "_dsn", lambda: "postgresql://unused")
    return fake


# ---------------------------------------------------------------------------
# The balanced game set
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("pool_seasons", "window"), THE_TURN)
def test_the_balanced_set_is_built_over_the_pool_window(
    pool_seasons, window, postgres, tmp_path, monkeypatch, capsys
):
    """The whole command, with one slate per season to choose four from."""
    con = _pool(pool_seasons)
    out = tmp_path / "set.json"
    monkeypatch.setattr(duckdb, "connect", lambda *_a, **_k: con)
    monkeypatch.setattr("sys.argv", ["balanced_game_set", "--slates", "4", "--json-out", str(out)])
    assert bgs.main() == 0
    assert postgres.slate_seasons == window
    assert f"({', '.join(f'{s}: 1' for s in window)})" in capsys.readouterr().out
    result = json.loads(out.read_text(encoding="utf-8"))
    # A season with no park factor or no actor rate would lose its slate.
    assert sorted({g["season"] for g in result["order"]}) == window
    # One strikeout in four plate appearances: no season outside the window is in the total.
    assert result["pool_totals"]["k_pa"] == 0.25
    assert result["worst_deviation"] == pytest.approx(0.0)


@pytest.mark.parametrize(("pool_seasons", "window"), THE_TURN)
def test_the_balanced_set_scores_actors_and_parks_in_the_window(pool_seasons, window):
    con = _pool(pool_seasons)
    seasons = last_n_seasons(con)
    rates = bgs.PoolRates(con, seasons)
    for actor in ("pitcher_id", "batter_id"):
        assert sorted(season for _, season in rates.pa[actor]) == window
        assert sorted(season for _, season in rates.bip[actor]) == window
    assert sorted(season for _, season in bgs._park_factors(con, seasons)) == window


# ---------------------------------------------------------------------------
# The pool-window census
# ---------------------------------------------------------------------------


def _seasons_of(con: duckdb.DuckDBPyConnection, pred: str) -> list[int]:
    return [
        int(r[0])
        for r in con.execute(
            f"SELECT DISTINCT season FROM sim.pitch_pool WHERE {pred} ORDER BY 1"
        ).fetchall()
    ]


@pytest.mark.parametrize(("pool_seasons", "window"), THE_TURN)
def test_the_census_windows_follow_the_pool(pool_seasons, window):
    con = _pool(pool_seasons)
    windows = census.pool_windows(con)
    assert tuple(windows) == census.WINDOW_KEYS == ("W1", "W2", "W3")
    label, pred = windows["W1"]
    assert label == f"W1 {window[0]}-{window[-1]}"
    assert _seasons_of(con, pred) == window
    # W2 is the same window without its oldest season.
    label, pred = windows["W2"]
    assert label == f"W2 {window[1]}-{window[-1]}"
    assert _seasons_of(con, pred) == window[1:]


def test_the_rolling_census_window_ends_on_the_pools_newest_game():
    """W3 covers three years to the day: the read of 2026-08-20 ran from 2023-08-20."""
    con = _pool([2022, 2023])
    con.executemany(
        "INSERT INTO sim.pitch_pool VALUES (2026, ?, 1, 2, 'in_play', 0, 0, 1.0)",
        [[date(2026, 8, 19)]],
    )
    label, pred = census.pool_windows(con)["W3"]
    assert label == "W3 rolling 3y"
    assert pred == "game_date BETWEEN DATE '2023-08-20' AND DATE '2026-08-19'"


@pytest.mark.parametrize(("pool_seasons", "window"), THE_TURN)
def test_the_census_command_measures_the_live_window(pool_seasons, window, monkeypatch, capsys):
    con = _pool(pool_seasons)
    seen: list[str] = []

    def _no_postgres(_con) -> None:
        raise RuntimeError("no Postgres here")

    def _first_read(_con, pred: str, **_kwargs):
        seen.append(pred)
        raise _Stop

    monkeypatch.setattr(census, "open_sim_duckdb", lambda: con)
    monkeypatch.setattr(census, "attach_pg", _no_postgres)
    monkeypatch.setattr(census, "pool_count_matrix", _first_read)
    with pytest.raises(_Stop):
        census.main(["--windows", "W1", "--strict"])
    assert _seasons_of(con, seen[0]) == window
    assert f" W1 {window[0]}-{window[-1]} " in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The fence check
# ---------------------------------------------------------------------------


def _fence_seasons(con, doc: dict, argv: list[str], tmp_path, monkeypatch) -> list[int]:
    """The seasons ``fence_check.main`` loads the balls of."""
    geometry = tmp_path / "park_geometry.json"
    geometry.write_text(json.dumps(doc), encoding="utf-8")
    seen: list[list[int]] = []

    def _load(_con, seasons: list[int]):
        seen.append(seasons)
        raise _Stop

    monkeypatch.setattr(duckdb, "connect", lambda *_a, **_k: con)
    monkeypatch.setattr(fc, "load_check_balls", _load)
    with pytest.raises(_Stop):
        fc.main(["--geometry", str(geometry), *argv])
    return seen[0]


@pytest.mark.parametrize(("pool_seasons", "window"), THE_TURN)
def test_the_fence_check_falls_back_to_the_pool_window(pool_seasons, window, tmp_path, monkeypatch):
    con = _pool(pool_seasons)
    assert _fence_seasons(con, {"venues": {}}, [], tmp_path, monkeypatch) == window


def test_the_fence_check_keeps_the_document_and_the_override_first(tmp_path, monkeypatch):
    """``--seasons`` wins, then the seasons the geometry was built on, then the pool's."""
    doc = {"venues": {}, "seasons": [2023, 2024, 2025, 2026]}
    con = _pool(AFTER_THE_TURN)
    assert _fence_seasons(con, doc, [], tmp_path, monkeypatch) == [2023, 2024, 2025, 2026]
    argv = ["--seasons", "2025", "2026"]
    assert _fence_seasons(con, doc, argv, tmp_path, monkeypatch) == [2025, 2026]


@pytest.mark.parametrize(("pool_seasons", "window"), THE_TURN)
def test_the_lane_expectations_use_the_pool_window(pool_seasons, window, postgres, monkeypatch):
    """The per-park read (B2) scores a lane's games on the rates of the live window."""
    con = _pool(pool_seasons)
    seen: list[list[int]] = []
    real = bgs.PoolRates

    def _rates(con_, seasons):
        seen.append(list(seasons))
        return real(con_, seasons)

    monkeypatch.setattr(bgs, "PoolRates", _rates)
    # A lane game of the newest season gets its expectation: one batted ball in five.
    expected, _se = fc.lane_expectations(con, [{"game_pk": 7, "season": window[-1]}])
    assert seen == [window]
    assert expected == {7: pytest.approx(0.2)}
