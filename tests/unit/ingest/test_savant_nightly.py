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
        if isinstance(params, dict):  # the short-game query
            season = params["season"]
            tracked = self._conn.tracked.get(season, ())
            short = {d for d in self._conn.games.get(season, ()) if d not in tracked}
            self._rows = [(d,) for d in short | set(self._conn.partial.get(season, ()))]
            return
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
    """Per season: the game days, the tracked days, the days with a half-tracked game.

    ``pulls`` holds each table's newest pull of a season.
    """

    def __init__(self, games=None, tracked=None, pulls=None, partial=None) -> None:
        self.partial: dict[int, list[D]] = partial or {}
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


def test_an_old_day_with_a_half_tracked_game_loads_again() -> None:
    """A suspended game finished weeks later: its day has the other games' rows."""
    day = D(2026, 6, 26)
    db = _Db(games={2026: [day]}, tracked={2026: [day]}, partial={2026: [day]})
    assert find.tracking_days_to_load(db, [2026], D(2026, 8, 27)) == [day]


def test_the_hand_run_asks_for_regular_season_days_only() -> None:
    """The export holds the regular season only, so a postseason day is a wasted read."""
    db = _Db(games={2026: [D(2026, 9, 27)]})
    assert load_pitch_tracking.season_days(2026, db) == [D(2026, 9, 27)]
    assert "raw.pitches" not in " ".join(db.executed)


# ---------------------------------------------------------------------------
# Find: the season boards
# ---------------------------------------------------------------------------

_SPAN = {2026: (D(2026, 3, 25), D(2026, 9, 27))}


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
    assert find.seasons_to_pull(db, "raw.sprint_speed", _SPAN) == ([2026] if due else [])


def test_a_board_in_season_is_due_every_morning() -> None:
    db = _Db(pulls={"raw.sprint_speed": {2026: D(2026, 6, 10)}})
    assert find.seasons_to_pull(
        db, "raw.sprint_speed", {2026: (D(2026, 3, 25), D(2026, 6, 10))}
    ) == [2026]


def test_a_season_with_no_game_yet_asks_for_nothing() -> None:
    db = _Db(games={2026: [D(2026, 3, 25), D(2026, 9, 27)]})
    assert find.season_spans(db, [2026, 2027]) == _SPAN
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
    names = [part.name for part in load_nightly.find_parts(db, [2025, 2026], D(2026, 6, 11))]
    assert names == [
        "pitch tracking 2026-06-10",
        *(f"board {name}" for name in BOARDS),
        "sprint speed 2026",
    ]
    assert len(BOARDS) == 12


_SEARCH, _BOARD = load_nightly.PITCH_SEARCH, load_nightly.LEADERBOARDS
Part = load_nightly.Part


def test_a_board_is_probed_once_and_each_season_commits(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _Db()
    monkeypatch.setattr(load_nightly, "probe_season_param", lambda b: db.events.append("probe"))
    monkeypatch.setattr(
        load_nightly, "load_board_season", lambda c, b, s: db.events.append(str(s)) or 5
    )
    load_nightly.load_board(db, BOARDS["poptime"], [2026, 2027], set())
    assert db.events == ["probe", "2026", "commit", "2027", "commit"]


def test_an_empty_board_fails_unless_its_season_is_new(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(load_nightly, "probe_season_param", lambda b: None)
    monkeypatch.setattr(load_nightly, "load_board_season", lambda c, b, s: 0)
    monkeypatch.setattr(load_nightly, "load_season", lambda c, s: 0)
    load_nightly.load_board(_Db(), BOARDS["arm_strength"], [2027], {2027})  # no raise
    with pytest.raises(RuntimeError, match="no usable row for 2027"):
        load_nightly.load_board(_Db(), BOARDS["arm_strength"], [2027], set())
    with pytest.raises(RuntimeError, match="no usable row for 2027"):
        load_nightly.load_sprint_speeds(_Db(), 2027, set())


@pytest.mark.parametrize(("today", "raises"), [(D(2027, 4, 20), False), (D(2027, 5, 1), True)])
def test_a_season_is_new_for_thirty_days(
    monkeypatch: pytest.MonkeyPatch, today: D, raises: bool
) -> None:
    monkeypatch.setattr(load_nightly, "load_season", lambda c, s: 0)
    db = _Db(games={2027: [D(2027, 4, 1), D(2027, 4, 19)]})
    sprint = load_nightly.find_parts(db, [2027], today)[-1]
    assert sprint.name == "sprint speed 2027"
    if raises:
        with pytest.raises(RuntimeError):
            sprint.load()
    else:
        sprint.load()


def _raiser(exc: Exception):
    def load() -> None:
        raise exc

    return load


def test_a_failed_part_rolls_back_and_the_others_still_commit() -> None:
    db = _Db()
    parts = [
        Part("a", _SEARCH, lambda: None),
        Part("b", _SEARCH, _raiser(ValueError("bad row"))),
        Part("c", _SEARCH, lambda: None),
    ]
    assert load_nightly.load_parts(db, parts) == ["b"]
    assert db.events == ["commit", "rollback", "commit"]


def test_an_outage_of_the_pitch_search_does_not_stop_the_boards() -> None:
    """The three recent days load every night, so they alone can reach the limit."""
    tried: list[str] = []

    def part(name: str, service: str, exc: Exception | None = None) -> Part:
        def load() -> None:
            tried.append(name)
            if exc:
                raise exc

        return Part(name, service, load)

    days = [part(f"day {i}", _SEARCH, TimeoutError("timed out")) for i in range(5)]
    not_loaded = load_nightly.load_parts(_Db(), [*days, part("board", _BOARD)])
    assert tried == ["day 0", "day 1", "day 2", "board"]
    assert not_loaded == [f"day {i}" for i in range(5)]


def test_parts_that_savant_answered_never_stop_a_service() -> None:
    """Bad days that come back every night must not block the days behind them."""
    done: list[str] = []
    bad = [Part(f"bad {i}", _SEARCH, _raiser(RuntimeError("other dates"))) for i in range(5)]
    good = Part("good", _SEARCH, lambda: done.append("good"))
    assert len(load_nightly.load_parts(_Db(), [*bad, good])) == 5
    assert done == ["good"]


@pytest.mark.parametrize(
    ("not_loaded", "short_day", "code"),
    [
        ([], None, 0),
        (["board poptime"], None, 1),
        ([], dt.timedelta(days=4), 1),  # an old day Savant still holds in part
        ([], dt.timedelta(days=3), 0),  # a recent one loads again tomorrow
    ],
)
def test_the_exit_code_says_whether_something_is_still_missing(
    monkeypatch: pytest.MonkeyPatch, not_loaded: list[str], short_day: Any, code: int
) -> None:
    today = dt.datetime.now(dt.UTC).date()
    day = today - short_day if short_day else None
    db = _Db(partial={today.year: [day]} if day else {})
    seen: list[list[int]] = []
    monkeypatch.setenv("BASEBALL_DB_DSN", "postgresql://u@h/d")
    monkeypatch.setattr(load_nightly.psycopg2, "connect", lambda dsn: db)
    monkeypatch.setattr(load_nightly, "find_parts", lambda c, s, t: seen.append(s) or [])
    monkeypatch.setattr(load_nightly, "load_parts", lambda c, parts: not_loaded)
    assert load_nightly.main([]) == code
    assert seen == [[today.year - 1, today.year]]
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
