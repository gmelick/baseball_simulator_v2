"""The nightly Savant load: what it finds missing, and how it survives a failure.

The find step (``ingest/savant/find_missing_savant.py``) reads a fake database.
The run (``ingest/savant/load_nightly.py``) gets stand-ins for its three loaders,
so no test opens a page or a connection.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

import pytest

from ingest.savant import find_missing_savant as find
from ingest.savant import load_nightly, load_pitch_tracking, write_savant_rows
from ingest.savant.board_registry import BOARDS

D = dt.date


class _Cursor:
    def __init__(self, conn: _Db) -> None:
        self._conn = conn
        self._rows: list[tuple] = []

    def __enter__(self) -> _Cursor:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def execute(self, sql: str, params: Any = None) -> None:
        self._conn.executed.append(sql)
        table = re.search(r"FROM (raw\.\w+)", sql).group(1)  # type: ignore[union-attr]
        if table == "raw.games":
            assert "game_type = 'R'" in sql and "status = 'Final'" in sql
            self._rows = [(d,) for d in sorted(self._conn.games.get(params[0], ()))]
        elif table == "raw.savant_pitch_tracking":
            self._rows = [(d,) for d in self._conn.tracked.get(params[0], ())]
        else:
            pulls = self._conn.pulls.get(table, {})
            self._rows = [(s, d) for s, d in pulls.items() if s in params[0]]

    def fetchall(self) -> list[tuple]:
        return self._rows


class _Db:
    """The game days, the tracked days and each table's newest pull, per season."""

    def __init__(self, games=None, tracked=None, pulls=None) -> None:
        self.games: dict[int, list[D]] = games or {}
        self.tracked: dict[int, list[D]] = tracked or {}
        self.pulls: dict[str, dict[int, D]] = pulls or {}
        self.executed: list[str] = []
        self.events: list[str] = []

    def cursor(self) -> _Cursor:
        return _Cursor(self)

    def commit(self) -> None:
        self.events.append("commit")

    def rollback(self) -> None:
        self.events.append("rollback")

    def close(self) -> None:
        self.events.append("close")


def _all_pulled(season: int, day: D) -> dict[str, dict[int, D]]:
    """Every board and the sprint speeds, last pulled on ``day``."""
    return {t: {season: day} for t in [*(b.table for b in BOARDS.values()), "raw.sprint_speed"]}


# ---------------------------------------------------------------------------
# Find: the pitch tracking
# ---------------------------------------------------------------------------


def test_a_game_day_with_no_rows_is_loaded_whatever_its_age() -> None:
    db = _Db(
        games={2026: [D(2026, 8, 28), D(2026, 8, 29), D(2026, 8, 30)]},
        tracked={2026: [D(2026, 8, 28), D(2026, 8, 29)]},
    )
    assert find.tracking_days_to_load(db, [2025, 2026], D(2026, 12, 16)) == [D(2026, 8, 30)]


def test_the_last_three_days_load_again_and_a_day_with_no_game_never_does() -> None:
    days = [D(2026, 5, d) for d in (1, 2, 4, 5)]  # no game on the 3rd
    db = _Db(games={2026: days}, tracked={2026: days})
    assert find.tracking_days_to_load(db, [2026], D(2026, 5, 6)) == [D(2026, 5, 4), D(2026, 5, 5)]
    assert find.tracking_days_to_load(db, [2026], D(2026, 5, 9)) == []


def test_the_hand_run_asks_for_regular_season_days_only() -> None:
    """The export holds the regular season only, so a postseason day is a wasted read."""
    db = _Db(games={2026: [D(2026, 9, 27)]})
    assert load_pitch_tracking.season_days(2026, db) == [D(2026, 9, 27)]
    assert "raw.pitches" not in " ".join(db.executed)


# ---------------------------------------------------------------------------
# Find: the season boards
# ---------------------------------------------------------------------------

_LAST = {2026: D(2026, 9, 27)}


@pytest.mark.parametrize(
    ("pulled", "due"),
    [
        (None, True),  # never pulled
        (D(2026, 9, 17), True),  # pulled before the season ended: the gap this job closes
        (D(2026, 9, 28), True),  # the next morning can come before Savant's own update
        (D(2026, 9, 29), False),
        (D(2026, 12, 16), False),
    ],
)
def test_a_board_is_pulled_until_two_days_after_the_last_game(pulled: D | None, due: bool) -> None:
    db = _Db(pulls={"raw.sprint_speed": {2026: pulled} if pulled else {}})
    assert find.seasons_to_pull(db, "raw.sprint_speed", _LAST) == ([2026] if due else [])


def test_a_board_in_season_is_due_every_morning() -> None:
    db = _Db(pulls={"raw.sprint_speed": {2026: D(2026, 6, 10)}})
    assert find.seasons_to_pull(db, "raw.sprint_speed", {2026: D(2026, 6, 10)}) == [2026]


def test_a_season_with_no_game_yet_asks_for_nothing() -> None:
    db = _Db(games={2026: [D(2026, 9, 27)]})
    assert find.last_game_days(db, [2026, 2027]) == _LAST
    assert find.seasons_to_pull(db, "raw.sprint_speed", {}) == []


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _no_pause(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(load_nightly.time, "sleep", lambda s: None)


def test_a_winter_night_has_nothing_to_load() -> None:
    db = _Db(
        games={2026: [D(2026, 9, 27)]},
        tracked={2026: [D(2026, 9, 27)]},
        pulls=_all_pulled(2026, D(2026, 12, 16)),
    )
    assert load_nightly.find_parts(db, [2025, 2026], D(2026, 12, 20)) == []


def test_a_night_in_season_loads_the_days_then_every_board_then_the_sprint_speeds() -> None:
    day = D(2026, 6, 10)
    db = _Db(games={2026: [day]}, pulls=_all_pulled(2026, day))
    names = [name for name, _ in load_nightly.find_parts(db, [2025, 2026], D(2026, 6, 11))]
    assert names == [
        "pitch tracking 2026-06-10",
        *(f"board {name}" for name in BOARDS),
        "sprint speed 2026",
    ]
    assert len(BOARDS) == 12


def test_a_board_is_probed_once_before_its_seasons(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []
    monkeypatch.setattr(load_nightly, "probe_season_param", lambda b: calls.append("probe"))
    monkeypatch.setattr(load_nightly, "load_board_season", lambda c, b, s: calls.append(s))
    load_nightly.load_board(_Db(), BOARDS["poptime"], [2026, 2027])
    assert calls == ["probe", 2026, 2027]


def test_an_empty_recent_day_waits_and_an_empty_old_day_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(load_nightly, "load_day", lambda conn, day: 0)
    window_start = D(2026, 6, 8)
    load_nightly.load_tracking_day(_Db(), D(2026, 6, 8), window_start)  # no raise
    with pytest.raises(RuntimeError, match="no pitch"):
        load_nightly.load_tracking_day(_Db(), D(2026, 6, 7), window_start)


def _raiser(exc: Exception):
    def load() -> None:
        raise exc

    return load


def test_a_failed_part_rolls_back_and_the_others_still_commit() -> None:
    db = _Db()
    parts = [("a", lambda: None), ("b", _raiser(ValueError("bad row"))), ("c", lambda: None)]
    assert load_nightly.load_parts(db, parts) == ["b"]
    assert db.events == ["commit", "rollback", "commit"]


def test_an_outage_stops_the_run_after_three_parts_with_no_answer() -> None:
    db = _Db()
    tried: list[int] = []

    def load(number: int):
        def part() -> None:
            tried.append(number)
            raise TimeoutError("timed out")

        return part

    failed = load_nightly.load_parts(db, [(f"p{i}", load(i)) for i in range(10)])
    assert tried == [0, 1, 2]
    assert failed == ["p0", "p1", "p2"]


def test_parts_that_savant_answered_never_stop_the_run() -> None:
    """Bad days that come back every night must not block the boards behind them."""
    parts = [(f"bad {i}", _raiser(RuntimeError("rows carry other dates"))) for i in range(5)]
    done: list[str] = []
    failed = load_nightly.load_parts(_Db(), [*parts, ("board", lambda: done.append("board"))])
    assert len(failed) == 5
    assert done == ["board"]


@pytest.mark.parametrize(("failed", "code"), [([], 0), (["board poptime"], 1)])
def test_the_command_exits_1_when_a_part_failed(
    monkeypatch: pytest.MonkeyPatch, failed: list[str], code: int
) -> None:
    db = _Db()
    seen: dict[str, Any] = {}
    monkeypatch.setenv("BASEBALL_DB_DSN", "postgresql://u@h/d")
    monkeypatch.setattr(load_nightly.psycopg2, "connect", lambda dsn: db)
    monkeypatch.setattr(
        load_nightly, "find_parts", lambda c, seasons, today: seen.update(s=seasons, t=today) or []
    )
    monkeypatch.setattr(load_nightly, "load_parts", lambda c, parts: failed)
    assert load_nightly.main([]) == code
    assert seen["s"] == [seen["t"].year - 1, seen["t"].year]
    assert db.events == ["commit", "close"]


# ---------------------------------------------------------------------------
# The two swing boards
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["bat_tracking", "swing_path"])
def test_the_swing_boards_write_the_date_their_table_key_holds(name: str) -> None:
    """Migration 0021 put ``asof_date`` in both primary keys. An upsert without it is refused."""
    sql = write_savant_rows.upsert_sql(BOARDS[name])
    assert "ON CONFLICT (player_id, season, split, asof_date)" in sql
    assert "%(asof_date)s" in sql
    assert BOARDS[name].supports_date_range
