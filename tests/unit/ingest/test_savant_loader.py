"""
SIM-528 — the shared Baseball Savant loader.

The tests that matter here are the season guards. Savant answers an
unrecognised season parameter with HTTP 200 and the CURRENT season's rows, so
the failure mode is not an exception — it is a well-formed CSV holding the wrong
year. Nothing downstream would notice. Every other test in this file is
ordinary coercion cover; the season tests are the ones protecting the data.

The three loaders (the leaderboards, the per-pitch tracking, the sprint speeds)
share one fetch step, one check step and one write step. The tests of the
shared functions sit beside the tests of the step they belong to.

No test here touches the network.
"""

from __future__ import annotations

import datetime as dt
import io
import urllib.error
from collections.abc import Callable
from typing import Any

import pytest

from ingest.mlb import client as mlb_client
from ingest.mlb.client import Response, RetryPolicy
from ingest.savant import check_savant_rows, fetch_savant, write_savant_rows
from ingest.savant import load_leaderboards as sl
from ingest.savant import load_pitch_tracking as ptl
from ingest.savant import load_sprint_speed as sprint
from ingest.savant.board_registry import BOARDS, PROBE_SEASON, SavantBoard

# ---------------------------------------------------------------------------
# The season parameter
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("board_name", "expected"),
    [
        ("arm_strength", "year=2024"),
        ("bat_tracking", "seasonStart=2024"),
        ("baserunning", "season_start=2024"),
        ("first_base_receiving", "season%5B%5D=2024"),
        # SIM-532: the fifth style, the outs-above-average board.
        ("outs_above_average", "startYear=2024&endYear=2024"),
    ],
)
def test_each_season_style_reaches_the_query_string(board_name: str, expected: str) -> None:
    url = fetch_savant.build_board_url(BOARDS[board_name], 2024)
    assert expected in url
    assert "csv=true" in url


def test_camel_style_sends_both_ends_of_the_range() -> None:
    url = fetch_savant.build_board_url(BOARDS["bat_tracking"], 2024)
    assert "seasonStart=2024" in url
    assert "seasonEnd=2024" in url


def test_snake_style_sends_both_ends_of_the_range() -> None:
    url = fetch_savant.build_board_url(BOARDS["baserunning"], 2024)
    assert "season_start=2024" in url
    assert "season_end=2024" in url


def test_the_bracket_style_is_url_encoded() -> None:
    """First base receiving is the only board on this style. It accepts every
    other spelling without complaint and returns the current season, so the
    encoding here is the difference between 2024 data and 2026 data."""
    assert BOARDS["first_base_receiving"].season_params(2024) == {"season[]": "2024"}
    assert "season%5B%5D=2024" in fetch_savant.build_board_url(BOARDS["first_base_receiving"], 2024)


def test_unknown_season_style_raises() -> None:
    bad = SavantBoard(
        name="bad",
        url="https://example.invalid/x",
        season_style="roman-numerals",
        table="raw.x",
        player_column="id",
        columns=(),
    )
    with pytest.raises(ValueError, match="unknown season style"):
        bad.season_params(2024)


def test_the_probe_passes_when_the_impossible_season_is_empty() -> None:
    fetch_savant.probe_season_param(BOARDS["bat_tracking"], fetcher=lambda url: "id,name\n")


def test_the_probe_raises_when_the_season_parameter_is_ignored() -> None:
    """The whole point of the probe: rows for 1990 mean the parameter was dropped."""

    def fetcher(url: str) -> str:
        return "id,name\n12345,Someone\n"

    with pytest.raises(fetch_savant.SeasonParamError, match="being ignored"):
        fetch_savant.probe_season_param(BOARDS["bat_tracking"], fetcher=fetcher)


def test_the_probe_asks_for_a_season_with_no_statcast_data() -> None:
    seen: list[str] = []
    fetch_savant.probe_season_param(
        BOARDS["poptime"], fetcher=lambda url: seen.append(url) or "a\n"
    )
    assert f"year={PROBE_SEASON}" in seen[0]


def test_a_row_carrying_the_wrong_season_raises() -> None:
    board = BOARDS["baserunning"]
    rows = [{"entity_id": "1", "year": "2026"}, {"entity_id": "2", "year": "2024"}]
    with pytest.raises(fetch_savant.SeasonParamError, match="2026"):
        check_savant_rows.check_row_seasons(board, rows, 2024)


def test_matching_rows_pass_the_season_check() -> None:
    board = BOARDS["baserunning"]
    check_savant_rows.check_row_seasons(board, [{"entity_id": "1", "year": "2024"}], 2024)


def test_a_board_without_a_season_column_skips_the_row_check() -> None:
    # bat_tracking returns no season column at all; the probe is its only guard.
    assert BOARDS["bat_tracking"].season_column is None
    check_savant_rows.check_row_seasons(BOARDS["bat_tracking"], [{"id": "1"}], 2024)


# ---------------------------------------------------------------------------
# Coercion
# ---------------------------------------------------------------------------


def test_numeric_and_integer_columns_are_coerced_by_target() -> None:
    row = {
        "id": "665742",
        "avg_bat_speed": "74.3",
        "swing_length": "7.1",
        "swings_competitive": "412",
    }
    out = check_savant_rows.coerce_board_row(BOARDS["bat_tracking"], row, 2024, "all")
    assert out == {
        "asof_date": dt.date(2024, 12, 31),  # a completed season runs to its last day
        "player_id": 665742,
        "season": 2024,
        "split": "all",
        "avg_bat_speed": 74.3,
        "swing_length": 7.1,
        "competitive_swings": 412,
    }


def test_a_blank_measurement_becomes_none_not_zero() -> None:
    """A zero would read as the slowest swing in the league, not as absent."""
    row = {"id": "1", "avg_bat_speed": "", "swing_length": None, "swings_competitive": ""}
    out = check_savant_rows.coerce_board_row(BOARDS["bat_tracking"], row, 2024, "all")
    assert out is not None
    assert out["avg_bat_speed"] is None
    assert out["swing_length"] is None
    assert out["competitive_swings"] is None


def test_a_row_without_a_player_id_is_dropped() -> None:
    assert (
        check_savant_rows.coerce_board_row(BOARDS["bat_tracking"], {"id": ""}, 2024, "all") is None
    )


def test_the_stance_board_takes_its_side_from_the_csv() -> None:
    """Savant emits the side itself here, so the loader must not overwrite it."""
    row = {"id": "596019", "bat_side": "L", "avg_foot_sep": "27.0", "avg_stance_angle": "-7.3"}
    out = check_savant_rows.coerce_board_row(BOARDS["batting_stance"], row, 2024, None)
    assert out is not None
    assert out["bat_side"] == "L"
    assert out["foot_sep"] == 27.0


def test_a_hand_split_board_takes_its_label_from_the_query() -> None:
    out = check_savant_rows.coerce_board_row(
        BOARDS["swing_path"], {"id": "1", "side": "R"}, 2024, "vs_l"
    )
    assert out is not None
    assert out["split"] == "vs_l"
    assert out["bat_side"] == "R"  # Savant's own label survives alongside it


# ---------------------------------------------------------------------------
# The sprint-speed checks
# ---------------------------------------------------------------------------


def test_a_sprint_header_with_every_required_column_passes() -> None:
    header = ["last_name", "player_id", "sprint_speed", "competitive_runs", "bolts"]
    check_savant_rows.check_sprint_speed_columns(header, 2024)


def test_a_sprint_header_without_a_required_column_raises() -> None:
    with pytest.raises(ValueError) as err:
        check_savant_rows.check_sprint_speed_columns(["player_id", "sprint_speed"], 2024)
    assert str(err.value) == (
        "Savant CSV for 2024 missing columns: ['competitive_runs']. "
        "Got: ['player_id', 'sprint_speed']"
    )


def test_a_sprint_body_with_no_header_names_every_required_column() -> None:
    """The reader gives None as the header of a body with no line."""
    with pytest.raises(ValueError) as err:
        check_savant_rows.check_sprint_speed_columns(None, 2023)
    assert str(err.value) == (
        "Savant CSV for 2023 missing columns: "
        "['competitive_runs', 'player_id', 'sprint_speed']. Got: None"
    )


def test_a_sprint_row_is_typed_by_column() -> None:
    row = {
        "last_name, first_name": "Witt Jr., Bobby",
        "player_id": "677951",
        "sprint_speed": "30.5",
        "competitive_runs": "212.0",
        "bolts": "80",
        "hp_to_1b": "4.11",
    }
    assert check_savant_rows.coerce_sprint_speed_row(row, 2024) == {
        "player_id": 677951,
        "season": 2024,
        "sprint_speed": 30.5,
        "competitive_runs": 212,
        "bolts": 80,
        "hp_to_1b": 4.11,
    }


def test_a_sprint_row_keeps_a_blank_optional_column_as_none() -> None:
    row = {"player_id": "1", "sprint_speed": "27.0", "competitive_runs": "9", "bolts": ""}
    out = check_savant_rows.coerce_sprint_speed_row(row, 2024)
    assert out is not None
    assert out["bolts"] is None
    assert out["hp_to_1b"] is None


@pytest.mark.parametrize("blank", ["player_id", "sprint_speed", "competitive_runs"])
def test_a_sprint_row_without_a_required_value_is_dropped(blank: str) -> None:
    row = {"player_id": "1", "sprint_speed": "27.0", "competitive_runs": "9"}
    row[blank] = ""
    assert check_savant_rows.coerce_sprint_speed_row(row, 2024) is None


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------


class _FakeCursor:
    """A cursor that records each statement and answers the known-player query."""

    def __init__(self, conn: _FakeConn) -> None:
        self._conn = conn

    def __enter__(self) -> _FakeCursor:
        self._conn.events.append("cursor open")
        return self

    def __exit__(self, *exc: object) -> bool:
        self._conn.events.append("cursor closed")
        return False

    def execute(self, sql: str, params: Any = None) -> None:
        self._conn.executed.append((sql, params))

    def fetchall(self) -> list[tuple[int]]:
        return [(player_id,) for player_id in sorted(self._conn.known)]


class _FakeConn:
    """A connection that knows some players and records what a loader does to it."""

    def __init__(self, known: tuple[int, ...] = ()) -> None:
        self.known = set(known)
        self.executed: list[tuple[str, Any]] = []
        self.events: list[str] = []

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)

    def commit(self) -> None:
        self.events.append("commit")

    def rollback(self) -> None:
        self.events.append("rollback")

    def close(self) -> None:
        self.events.append("close")


@pytest.fixture
def batches(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, list[dict], int]]:
    """Every (statement, rows, page size) the one batch write sends."""
    sent: list[tuple[str, list[dict], int]] = []

    def execute_batch(cur: Any, sql: str, rows: Any, page_size: int = 100) -> None:
        sent.append((sql, list(rows), page_size))

    monkeypatch.setattr(write_savant_rows, "execute_batch", execute_batch)
    return sent


def test_upsert_rows_sends_one_batch_through_one_cursor(
    batches: list[tuple[str, list[dict], int]],
) -> None:
    conn = _FakeConn()
    rows = [{"a": 1}, {"a": 2}]
    write_savant_rows.upsert_rows(conn, "INSERT 1;", rows, page_size=7)
    assert batches == [("INSERT 1;", rows, 7)]
    assert conn.events == ["cursor open", "cursor closed"]  # the caller commits


def test_the_upsert_keys_on_the_split_when_the_board_has_one() -> None:
    sql = write_savant_rows.upsert_sql(BOARDS["batting_stance"])
    # SIM-534 added the cutoff to the key: two cutoffs for one player-season are
    # two rows, not an overwrite.
    assert "ON CONFLICT (player_id, season, bat_side, asof_date)" in sql
    assert "bat_side = EXCLUDED.bat_side" not in sql  # a key is not an update target
    assert "asof_date = EXCLUDED.asof_date" not in sql
    assert "scraped_at = EXCLUDED.scraped_at" in sql


def test_the_upsert_keys_on_player_and_season_without_a_split() -> None:
    sql = write_savant_rows.upsert_sql(BOARDS["arm_strength"])
    assert "ON CONFLICT (player_id, season)" in sql
    assert "arm_overall = EXCLUDED.arm_overall" in sql


def test_every_target_column_appears_exactly_once_in_the_insert() -> None:
    for board in BOARDS.values():
        cols = board.target_columns
        assert len(cols) == len(set(cols)), f"{board.name} repeats a target column"


def test_the_shared_upsert_builder_updates_every_column_outside_the_key() -> None:
    """The boards, the per-pitch tracking and the sprint speeds share one builder."""
    assert write_savant_rows.upsert_sql_for("raw.t", ("a", "b", "c"), ("a",)) == (
        "INSERT INTO raw.t (a, b, c, scraped_at) VALUES (%(a)s, %(b)s, %(c)s, NOW()) "
        "ON CONFLICT (a) DO UPDATE SET b = EXCLUDED.b, c = EXCLUDED.c, "
        "scraped_at = EXCLUDED.scraped_at;"
    )
    assert "ON CONFLICT (player_id, season) DO UPDATE SET sprint_speed = EXCLUDED.sprint_speed" in (
        write_savant_rows.SPRINT_SPEED_UPSERT_SQL
    )


def test_the_sprint_upsert_is_the_statement_of_its_six_columns() -> None:
    assert write_savant_rows.SPRINT_SPEED_UPSERT_SQL == (
        "INSERT INTO raw.sprint_speed "
        "(player_id, season, sprint_speed, competitive_runs, bolts, hp_to_1b, scraped_at) "
        "VALUES (%(player_id)s, %(season)s, %(sprint_speed)s, %(competitive_runs)s, "
        "%(bolts)s, %(hp_to_1b)s, NOW()) "
        "ON CONFLICT (player_id, season) DO UPDATE SET sprint_speed = EXCLUDED.sprint_speed, "
        "competitive_runs = EXCLUDED.competitive_runs, bolts = EXCLUDED.bolts, "
        "hp_to_1b = EXCLUDED.hp_to_1b, scraped_at = EXCLUDED.scraped_at;"
    )


def test_the_pitch_upsert_keys_on_the_game_the_plate_appearance_and_the_pitch() -> None:
    sql = write_savant_rows.PITCH_TRACKING_UPSERT_SQL
    assert sql.startswith(
        "INSERT INTO raw.savant_pitch_tracking (game_pk, at_bat_number, pitch_number, "
        "game_date, season, batter, pitcher, bat_speed, swing_length, attack_angle, "
        "attack_direction, swing_path_tilt, intercept_x, intercept_y, arm_angle, hyper_speed, "
        "scraped_at) VALUES (%(game_pk)s, "
    )
    assert "ON CONFLICT (game_pk, at_bat_number, pitch_number) DO UPDATE SET " in sql
    assert "game_pk = EXCLUDED.game_pk" not in sql  # a key is not an update target
    assert "game_date = EXCLUDED.game_date" in sql
    assert sql.endswith("hyper_speed = EXCLUDED.hyper_speed, scraped_at = EXCLUDED.scraped_at;")


def test_the_pitch_upsert_names_every_column_of_a_typed_pitch_row() -> None:
    """The check step types the row and the write step names its columns: one list."""
    row = check_savant_rows.coerce_pitch_row(
        {"game_pk": "1", "at_bat_number": "2", "pitch_number": "3"}, dt.date(2024, 4, 1)
    )
    assert row is not None
    for column in row:
        assert f"%({column})s" in write_savant_rows.PITCH_TRACKING_UPSERT_SQL


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

_URL = "https://baseballsavant.mlb.com/leaderboard/poptime?year=2024&csv=true"


def _fake_get(body: str, seen: dict[str, Any]) -> Callable[..., Response]:
    """A stand-in for ``ingest.mlb.client.get`` that records its call."""

    def get(url: str, params: Any = None, **kwargs: Any) -> Response:
        seen["url"] = url
        seen.update(kwargs)
        return Response(200, {}, body, url)

    return get


def test_fetch_csv_strips_a_byte_order_mark(monkeypatch: pytest.MonkeyPatch) -> None:
    """A kept mark sticks to a quoted first header, so the column would not be ``id``."""
    monkeypatch.setattr(mlb_client, "get", _fake_get('﻿"id",name\n1,A\n', {}))
    body = fetch_savant.fetch_csv(_URL)
    assert body == '"id",name\n1,A\n'
    assert fetch_savant.parse_rows(body) == [{"id": "1", "name": "A"}]


def test_a_marked_html_page_still_trips_the_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mlb_client, "get", _fake_get("﻿<!DOCTYPE html><html></html>", {}))
    with pytest.raises(fetch_savant.SavantFetchError, match="HTML"):
        fetch_savant.parse_rows(fetch_savant.fetch_csv(_URL))


def test_fetch_csv_sends_the_headers_the_timeout_and_the_policy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(mlb_client, "get", _fake_get("id\n", seen))
    fetch_savant.fetch_csv(_URL)
    assert seen["url"] == _URL
    assert seen["headers"] == fetch_savant.HEADERS
    assert seen["timeout_s"] == 180
    assert seen["policy"] == RetryPolicy(retries=2, first_wait_s=2.0)


def _failing_urlopen(code: int, calls: list[str]) -> Callable[..., Any]:
    def urlopen(req: Any, timeout: float | None = None) -> Any:
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, code, "status", None, io.BytesIO())

    return urlopen


def test_fetch_csv_retries_a_server_error_twice_then_raises_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Three attempts, two and four seconds apart; the last error reaches the caller."""
    calls: list[str] = []
    waits: list[float] = []
    monkeypatch.setattr(mlb_client.urllib.request, "urlopen", _failing_urlopen(503, calls))
    monkeypatch.setattr(mlb_client.time, "sleep", waits.append)
    with pytest.raises(urllib.error.HTTPError) as err:
        fetch_savant.fetch_csv(_URL)
    assert err.value.code == 503
    assert len(calls) == 3
    assert waits == [2.0, 4.0]


def test_fetch_csv_raises_a_client_error_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    waits: list[float] = []
    monkeypatch.setattr(mlb_client.urllib.request, "urlopen", _failing_urlopen(404, calls))
    monkeypatch.setattr(mlb_client.time, "sleep", waits.append)
    with pytest.raises(urllib.error.HTTPError):
        fetch_savant.fetch_csv(_URL)
    assert len(calls) == 1
    assert waits == []


def test_the_sprint_fetch_raises_on_an_empty_body(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(mlb_client, "get", _fake_get(" \n", seen))
    with pytest.raises(ValueError, match="Empty response"):
        fetch_savant.fetch_sprint_speed_csv(2024)
    assert seen["url"].startswith("https://baseballsavant.mlb.com/leaderboard/sprint_speed?")
    assert "year=2024" in seen["url"] and "min=0" in seen["url"]
    assert seen["headers"] == fetch_savant.HEADERS


def test_the_sprint_fetch_returns_the_body_of_its_one_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(mlb_client, "get", _fake_get("player_id\n1\n", seen))
    assert fetch_savant.fetch_sprint_speed_csv(2023) == "player_id\n1\n"
    assert seen["url"] == fetch_savant.build_sprint_speed_url(2023)


def test_the_sprint_url_asks_for_every_runner_of_one_season() -> None:
    assert fetch_savant.build_sprint_speed_url(2024) == (
        "https://baseballsavant.mlb.com/leaderboard/sprint_speed"
        "?year=2024&position=&team=&min=0&csv=true"
    )


def test_the_pitch_search_url_asks_for_one_day() -> None:
    assert fetch_savant.build_pitch_search_url(dt.date(2024, 4, 1)) == (
        "https://baseballsavant.mlb.com/statcast_search/csv"
        "?all=true&hfSea=2024%7C&player_type=batter&game_date_gt=2024-04-01"
        "&game_date_lt=2024-04-01&hfGT=R%7C&type=details"
    )


def test_the_three_loaders_pause_the_same_time_between_two_fetches() -> None:
    assert fetch_savant.PAUSE_BETWEEN_FETCHES_S == 1.5
    assert sl.PAUSE_BETWEEN_FETCHES_S == fetch_savant.PAUSE_BETWEEN_FETCHES_S
    assert ptl.PAUSE_BETWEEN_FETCHES_S == fetch_savant.PAUSE_BETWEEN_FETCHES_S


def test_open_csv_gives_the_header_then_one_dict_per_row() -> None:
    reader = fetch_savant.open_csv("id,name\n1,A\n2,B\n")
    assert reader.fieldnames == ["id", "name"]
    assert list(reader) == [{"id": "1", "name": "A"}, {"id": "2", "name": "B"}]


def test_open_csv_gives_no_header_for_a_body_with_no_line() -> None:
    assert fetch_savant.open_csv("").fieldnames is None


def test_parse_rows_reads_through_the_one_csv_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    """The leaderboards and the pitch tracking parse with ``parse_rows``; the
    sprint speeds read the header first. All three open the body one way."""
    opened: list[str] = []
    real_open = fetch_savant.open_csv

    def open_csv(body: str) -> Any:
        opened.append(body)
        return real_open(body)

    monkeypatch.setattr(fetch_savant, "open_csv", open_csv)
    assert fetch_savant.parse_rows("id\n7\n") == [{"id": "7"}]
    assert opened == ["id\n7\n"]


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def test_a_hand_split_board_is_pulled_once_per_split() -> None:
    seen: list[str] = []

    def fetcher(url: str) -> str:
        seen.append(url)
        return "id,avg_bat_speed,swing_length,swings_competitive\n1,70.0,7.0,100\n"

    n = sl.load_board_season(None, BOARDS["bat_tracking"], 2024, dry_run=True, fetcher=fetcher)
    assert len(seen) == 3
    assert sum("pitchHand=L" in u for u in seen) == 1
    assert sum("pitchHand=R" in u for u in seen) == 1
    assert sum("pitchHand" not in u for u in seen) == 1
    assert n == 3  # one row per split


_POPTIME_HEADER = (
    "entity_id,maxeff_arm_2b_3b_sba,exchange_2b_3b_sba,pop_2b_sba,pop_2b_sba_count,pop_3b_sba"
)


@pytest.mark.parametrize("column", _POPTIME_HEADER.split(","))
def test_a_renamed_column_stops_the_board_before_the_write(
    batches: list[tuple[str, list[dict], int]], column: str
) -> None:
    """A renamed column reads as missing, and the upsert would write NULL over good numbers."""
    body = f"{_POPTIME_HEADER.replace(column, 'renamed', 1)}\n1,84.6,0.7,1.9,30,1.5\n"
    with pytest.raises(ValueError, match=f"poptime: the CSV lacks the columns .*{column}"):
        sl.load_board_season(
            _FakeConn(known=(1,)), BOARDS["poptime"], 2024, fetcher=lambda url: body
        )
    assert batches == []


def test_the_column_check_names_the_key_columns_the_csv_must_carry() -> None:
    stance = BOARDS["batting_stance"]
    row = dict.fromkeys(src for src, _ in stance.columns) | {"id": "1"}
    with pytest.raises(ValueError, match="bat_side"):
        check_savant_rows.check_board_columns(stance, [row])
    swing = BOARDS["bat_tracking"]  # its split comes from the query, not from the CSV
    row = dict.fromkeys(src for src, _ in swing.columns) | {"id": "1"}
    check_savant_rows.check_board_columns(swing, [row])
    check_savant_rows.check_board_columns(stance, [])


def test_a_single_pull_board_is_pulled_once() -> None:
    seen: list[str] = []

    def fetcher(url: str) -> str:
        seen.append(url)
        return f"{_POPTIME_HEADER}\n1,84.6,0.7,1.9,30,1.5\n"

    sl.load_board_season(None, BOARDS["poptime"], 2024, dry_run=True, fetcher=fetcher)
    assert len(seen) == 1
    assert "pitchHand" not in seen[0]


def test_html_instead_of_csv_is_a_failure_not_an_empty_load() -> None:
    with pytest.raises(fetch_savant.SavantFetchError, match="HTML"):
        sl.load_board_season(
            None,
            BOARDS["poptime"],
            2024,
            dry_run=True,
            fetcher=lambda url: "<!DOCTYPE html><html></html>",
        )


def test_the_board_run_drops_an_unknown_player_and_writes_the_rest(
    batches: list[tuple[str, list[dict], int]],
) -> None:
    board = BOARDS["poptime"]
    conn = _FakeConn(known=(1,))
    n = sl.load_board_season(
        conn,
        board,
        2024,
        fetcher=lambda url: f"{_POPTIME_HEADER}\n1,84.6,0.7,1.9,30,1.5\n2,80.1,0.8,2.0,9,1.6\n",
    )
    assert n == 1
    assert conn.executed == [
        ("SELECT player_id FROM raw.players WHERE player_id = ANY(%s)", ([1, 2],))
    ]
    (sql, rows, page_size) = batches[0]
    assert len(batches) == 1
    assert sql == write_savant_rows.upsert_sql(board)
    assert [r["player_id"] for r in rows] == [1]
    assert rows[0]["arm_strength"] == 84.6
    assert page_size == 200


_PITCH_CSV = (
    "game_pk,at_bat_number,pitch_number,game_date,batter,pitcher,bat_speed\n"
    "746000,12,3,2024-04-01,519317,592450,74.1\n"
    ",12,4,2024-04-01,519317,592450,70.0\n"
)


def test_the_pitch_run_writes_a_day_through_the_one_batch_write(
    monkeypatch: pytest.MonkeyPatch, batches: list[tuple[str, list[dict], int]]
) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(mlb_client, "get", _fake_get(_PITCH_CSV, seen))
    conn = _FakeConn()
    day = dt.date(2024, 4, 1)
    assert ptl.load_day(conn, day) == 1  # the row with no game is dropped
    assert seen["url"] == fetch_savant.build_pitch_search_url(day)
    (sql, rows, page_size) = batches[0]
    assert len(batches) == 1
    assert sql == write_savant_rows.PITCH_TRACKING_UPSERT_SQL
    assert rows == [check_savant_rows.coerce_pitch_row(fetch_savant.parse_rows(_PITCH_CSV)[0], day)]
    assert page_size == 500
    assert conn.executed == []  # a pitch row has no player key to check


def test_the_pitch_run_writes_nothing_on_a_dry_run_or_an_empty_day(
    monkeypatch: pytest.MonkeyPatch, batches: list[tuple[str, list[dict], int]]
) -> None:
    monkeypatch.setattr(mlb_client, "get", _fake_get(_PITCH_CSV, {}))
    assert ptl.load_day(None, dt.date(2024, 4, 1), dry_run=True) == 1
    monkeypatch.setattr(mlb_client, "get", _fake_get("game_pk,game_date\n", {}))
    assert ptl.load_day(None, dt.date(2024, 4, 2)) == 0
    assert batches == []


def test_the_pitch_run_refuses_a_row_of_another_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mlb_client, "get", _fake_get(_PITCH_CSV, {}))
    with pytest.raises(RuntimeError, match="other dates"):
        ptl.load_day(None, dt.date(2024, 4, 2), dry_run=True)


_SPRINT_CSV = (
    '"last_name, first_name",player_id,sprint_speed,competitive_runs,bolts,hp_to_1b\n'
    '"Witt Jr., Bobby",677951,30.5,212,80,4.11\n'
    '"Nobody, New",999999,28.0,40,0,\n'
    '"Blank, Speed",111111,,12,0,4.50\n'
)


def test_the_sprint_run_drops_an_unknown_player_and_writes_the_rest(
    monkeypatch: pytest.MonkeyPatch, batches: list[tuple[str, list[dict], int]]
) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(mlb_client, "get", _fake_get(_SPRINT_CSV, seen))
    conn = _FakeConn(known=(677951,))
    assert sprint.load_season(conn, 2024) == 1
    assert seen["url"] == fetch_savant.build_sprint_speed_url(2024)
    # The row with no speed never reaches the known-player query.
    assert conn.executed == [
        ("SELECT player_id FROM raw.players WHERE player_id = ANY(%s)", ([677951, 999999],))
    ]
    assert batches == [
        (
            write_savant_rows.SPRINT_SPEED_UPSERT_SQL,
            [
                {
                    "player_id": 677951,
                    "season": 2024,
                    "sprint_speed": 30.5,
                    "competitive_runs": 212,
                    "bolts": 80,
                    "hp_to_1b": 4.11,
                }
            ],
            200,
        )
    ]


def test_the_sprint_run_writes_nothing_for_a_season_with_no_usable_row(
    monkeypatch: pytest.MonkeyPatch, batches: list[tuple[str, list[dict], int]]
) -> None:
    monkeypatch.setattr(
        mlb_client, "get", _fake_get("player_id,sprint_speed,competitive_runs\n", {})
    )
    conn = _FakeConn()
    assert sprint.load_season(conn, 2024) == 0
    assert conn.executed == [] and batches == []


def test_the_sprint_run_refuses_a_csv_without_a_required_column(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An HTML page fails the same way: its first line names no required column."""
    monkeypatch.setattr(mlb_client, "get", _fake_get("<!DOCTYPE html><html></html>", {}))
    with pytest.raises(ValueError, match="Savant CSV for 2024 missing columns"):
        sprint.load_season(_FakeConn(), 2024)


def test_the_sprint_seasons_load_in_one_transaction(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _FakeConn()
    dsns: list[str] = []
    monkeypatch.setattr(sprint.psycopg2, "connect", lambda dsn: dsns.append(dsn) or conn)
    monkeypatch.setattr(sprint, "load_season", lambda c, season: season - 2000)
    assert sprint.load_seasons("postgresql://unused", [2023, 2024]) == {2023: 23, 2024: 24}
    assert dsns == ["postgresql://unused"]
    assert conn.events == ["commit", "close"]


def test_a_failed_sprint_season_rolls_the_transaction_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = _FakeConn()
    monkeypatch.setattr(sprint.psycopg2, "connect", lambda dsn: conn)

    def load_season(c: Any, season: int) -> int:
        raise ValueError("Empty response from Savant")

    monkeypatch.setattr(sprint, "load_season", load_season)
    with pytest.raises(ValueError, match="Empty response"):
        sprint.load_seasons("postgresql://unused", [2024])
    assert conn.events == ["rollback", "close"]


def test_the_sprint_command_loads_its_seasons_and_exits_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, list[int]]] = []

    def load_seasons(dsn: str, seasons: list[int]) -> dict[int, int]:
        calls.append((dsn, seasons))
        return dict.fromkeys(seasons, 5)

    monkeypatch.setattr(sprint, "load_seasons", load_seasons)
    assert sprint.main(["--seasons", "2023", "2024", "--dsn", "postgresql://given"]) == 0
    monkeypatch.setenv("BASEBALL_DB_DSN", "postgresql://from-env")
    assert sprint.main(["--seasons", "2025"]) == 0
    assert calls == [
        ("postgresql://given", [2023, 2024]),
        ("postgresql://from-env", [2025]),
    ]


def test_board_groups_resolve_to_the_right_files() -> None:
    assert {b.name for b in sl.resolve_boards(["batter"])} == {
        "bat_tracking",
        "swing_path",
        "batting_stance",
    }
    assert len(sl.resolve_boards(["all"])) == len(BOARDS)
    assert [b.name for b in sl.resolve_boards(["poptime", "poptime"])] == ["poptime"]


def test_an_unknown_board_name_fails_loudly() -> None:
    with pytest.raises(SystemExit, match="unknown board"):
        sl.resolve_boards(["not-a-board"])


# ---------------------------------------------------------------------------
# Registry sanity
# ---------------------------------------------------------------------------


def test_baserunning_lifts_its_minimum_and_pins_the_runner_view() -> None:
    """Baserunning ignores ``year=`` and ``min=``, but it honours ``n=`` (measured
    2026-09-16: n=1 widens 2024 from 305 to 623 runners) and ``type=``. The entry
    is the RUNNER view, pinned as type=Run; the fielder view is type=Fld
    (SIM-550). Nothing else may be added to it."""
    assert BOARDS["baserunning"].extra == {"n": "1", "type": "Run"}


def test_the_full_roster_minimum_is_set_on_every_board_that_takes_one() -> None:
    """Owner ruling 2026-09-16: every board is pulled at the smallest minimum its
    endpoint honours, never at the qualified default (215 vs 650 batters; 66 vs
    94 catchers; 42 vs 152 first basemen)."""
    assert BOARDS["bat_tracking"].extra["minSwings"] == "0"
    assert BOARDS["swing_path"].extra["minSwings"] == "0"
    assert BOARDS["batting_stance"].extra["minSwings"] == "0"
    assert BOARDS["arm_strength"].extra["minThrows"] == "0"
    assert BOARDS["poptime"].extra["min2b"] == "0"
    assert BOARDS["catcher_throwing"].extra["n"] == "1"
    assert BOARDS["first_base_receiving"].extra["min"] == "1"


def test_n_zero_is_never_sent_to_a_run_value_board() -> None:
    """``n=0`` reads as "not set" on the run-value boards and silently serves the
    qualified default (432 runners for n=0 and unset alike; 638 for n=1)."""
    for board in BOARDS.values():
        assert board.extra.get("n") != "0", board.name


def test_batting_stance_is_not_under_the_leaderboard_path() -> None:
    assert "/visuals/batting-stance" in BOARDS["batting_stance"].url
