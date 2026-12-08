"""The nightly sweep of the finished games (SIM-659).

``python -m ingest.games.load_games`` sweeps last season and this season and
loads only the finished games that are missing. A failed load writes a
``failed`` record with its try count; after ``GIVE_UP_AFTER`` failed tries the
sweep skips the game until ``--retry-failed`` asks for it. A failure is
recorded when its streak ends; a streak that stops the run records nothing.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ingest.games import find_missing_games, record_outcome
from ingest.games import load_games as mod
from ingest.games.load_games import HistoricalDataLoader
from ingest.games.record_outcome import GIVE_UP_AFTER

REPO = Path(__file__).resolve().parents[3]
SWEEP_COMMAND = "python -m ingest.games.load_games"


def _final(game_pk: int) -> dict:
    return {"gamePk": game_pk, "status": {"abstractGameState": "Final"}}


def _schedule(*game_pks: int) -> dict:
    return {"dates": [{"date": "2026-08-15", "games": [_final(pk) for pk in game_pks]}]}


def _cursor_loader() -> tuple[HistoricalDataLoader, MagicMock, MagicMock]:
    """A loader whose pooled connection hands out one recording cursor."""
    loader = HistoricalDataLoader(dsn="postgresql://test/db")
    cur = MagicMock()
    cur.__enter__.return_value = cur
    cur.__exit__.return_value = False
    conn = MagicMock()
    conn.cursor.return_value = cur
    ctx = MagicMock()
    ctx.__enter__.return_value = conn
    ctx.__exit__.return_value = False
    loader._get_conn = MagicMock(return_value=ctx)
    return loader, conn, cur


# ---------------------------------------------------------------- the command


def test_the_default_seasons_are_last_season_and_this_season() -> None:
    assert find_missing_games._default_seasons(date(2026, 11, 29)) == [2025, 2026]
    assert find_missing_games._default_seasons(date(2027, 1, 1)) == [2026, 2027]


class _FakeLoader:
    """Stands in for HistoricalDataLoader in main(); records each sweep."""

    instances: list[_FakeLoader] = []

    def __init__(self, failed_in: tuple[int, ...] = ()) -> None:
        self.calls: list[tuple[int, int, bool]] = []
        self.closed = False
        self.failed_in = failed_in
        _FakeLoader.instances.append(self)

    def refresh_seasons(self, start_year, end_year=None, *, reload=False, retry_failed=False):
        assert reload is False
        self.calls.append((start_year, end_year, retry_failed))
        summary = record_outcome._empty_summary()
        summary["skipped"] = 10
        summary["failed"] = 1 if start_year in self.failed_in else 0
        return summary

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake_loader(monkeypatch):
    _FakeLoader.instances = []
    monkeypatch.setattr(mod, "HistoricalDataLoader", _FakeLoader)
    return _FakeLoader


def test_main_sweeps_last_season_and_this_season(fake_loader) -> None:
    assert mod.main([], today=date(2026, 11, 29)) == 0
    (loader,) = fake_loader.instances
    assert loader.calls == [(2025, 2025, False), (2026, 2026, False)]
    assert loader.closed


def test_main_sweeps_the_named_seasons_in_order(fake_loader) -> None:
    assert mod.main(["--seasons", "2023", "2021", "2023"], today=date(2026, 11, 29)) == 0
    assert fake_loader.instances[0].calls == [(2021, 2021, False), (2023, 2023, False)]


def test_main_passes_retry_failed(fake_loader) -> None:
    mod.main(["--retry-failed"], today=date(2026, 11, 29))
    assert all(call[2] for call in fake_loader.instances[0].calls)


def test_main_exits_1_when_a_game_failed(monkeypatch) -> None:
    _FakeLoader.instances = []
    monkeypatch.setattr(mod, "HistoricalDataLoader", lambda: _FakeLoader(failed_in=(2026,)))
    assert mod.main([], today=date(2026, 11, 29)) == 1
    assert _FakeLoader.instances[0].closed


def test_main_closes_the_loader_when_the_sweep_stops(monkeypatch) -> None:
    class _Stops(_FakeLoader):
        def refresh_seasons(self, *args, **kwargs):
            raise RuntimeError("aborting: 5 consecutive game failures")

    _FakeLoader.instances = []
    monkeypatch.setattr(mod, "HistoricalDataLoader", _Stops)
    with pytest.raises(RuntimeError, match="consecutive"):
        mod.main([], today=date(2026, 11, 29))
    assert _FakeLoader.instances[0].closed


def test_main_stops_without_the_dsn_before_any_read(monkeypatch) -> None:
    monkeypatch.delenv("BASEBALL_DB_DSN", raising=False)
    with (
        patch("ingest.games.fetch_game._connect") as connect,
        pytest.raises(RuntimeError, match="BASEBALL_DB_DSN"),
    ):
        mod.main([], today=date(2026, 11, 29))
    connect.assert_not_called()


# ---------------------------------------------------------------- the failure record


def test_a_failed_load_writes_a_failed_record_when_its_streak_ends() -> None:
    loader, conn, cur = _cursor_loader()
    cur.fetchone.return_value = (1,)
    loader._game_already_loaded = MagicMock(return_value=False)
    loader.load_game = MagicMock(side_effect=ValueError("feed has no gameData"))
    summary = record_outcome._empty_summary()

    loader._dispatch_game(745001, 2026, {}, reload=False, summary=summary)
    assert summary["failed"] == 1
    cur.execute.assert_not_called()  # held until the streak ends
    loader._record_pending_failures()

    sql, params = cur.execute.call_args.args
    assert "INSERT INTO raw.etl_game_ingest" in sql
    assert "'failed'" in sql
    # A failure never downgrades a loaded or empty record.
    assert "WHERE raw.etl_game_ingest.outcome = 'failed'" in sql
    assert "RETURNING attempts" in sql
    assert params[0] == 745001 and params[1] == 2026
    assert "feed has no gameData" in params[2]
    conn.commit.assert_called_once()


def test_a_failed_reload_writes_no_record() -> None:
    loader, _conn, cur = _cursor_loader()
    loader.reload_game = MagicMock(side_effect=ValueError("bad feed"))
    summary = record_outcome._empty_summary()

    loader._dispatch_game(745001, 2026, {}, reload=True, summary=summary)

    assert summary["failed"] == 1
    cur.execute.assert_not_called()


def test_the_record_counts_one_try_per_utc_day() -> None:
    """A crash rerun or a run by hand on the same day adds no count."""
    loader, _conn, cur = _cursor_loader()
    cur.fetchone.return_value = (1,)
    loader._record_failed_load(745001, 2026, ValueError("bad feed"))
    sql, _params = cur.execute.call_args.args
    flat = " ".join(sql.split())
    assert (
        "attempts = raw.etl_game_ingest.attempts + CASE WHEN "
        "(raw.etl_game_ingest.updated_at AT TIME ZONE 'UTC')::date "
        "< (NOW() AT TIME ZONE 'UTC')::date THEN 1 ELSE 0 END"
    ) in flat


def test_a_record_that_cannot_be_written_does_not_stop_the_run() -> None:
    loader, conn, cur = _cursor_loader()
    cur.execute.side_effect = RuntimeError("database is down")
    loader._game_already_loaded = MagicMock(return_value=False)
    loader.load_game = MagicMock(side_effect=ValueError("bad feed"))
    summary = record_outcome._empty_summary()

    loader._dispatch_game(745001, 2026, {}, reload=False, summary=summary)
    loader._record_pending_failures()

    assert summary["failed"] == 1
    conn.rollback.assert_called_once()


def test_the_error_text_is_cut_to_a_bounded_length() -> None:
    loader, _conn, cur = _cursor_loader()
    cur.fetchone.return_value = (1,)
    loader._record_failed_load(745001, 2026, ValueError("x" * 50_000))
    _sql, params = cur.execute.call_args.args
    assert len(params[2]) <= 2000


def test_a_game_that_reaches_the_limit_logs_an_error(caplog) -> None:
    loader, _conn, cur = _cursor_loader()
    cur.fetchone.return_value = (GIVE_UP_AFTER,)
    with caplog.at_level("ERROR", logger="ingest.games.record_outcome"):
        loader._record_failed_load(745001, 2026, ValueError("bad feed"))
    assert any("745001" in r.getMessage() and r.levelname == "ERROR" for r in caplog.records)


def test_a_game_below_the_limit_logs_no_error(caplog) -> None:
    loader, _conn, cur = _cursor_loader()
    cur.fetchone.return_value = (GIVE_UP_AFTER - 1,)
    with caplog.at_level("ERROR", logger="ingest.games.record_outcome"):
        loader._record_failed_load(745001, 2026, ValueError("bad feed"))
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


# ---------------------------------------------------------------- the failure streak


def _sweep_loader(outcomes: list) -> HistoricalDataLoader:
    """A loader whose loads follow ``outcomes`` (an exception raises, else returns)."""
    loader = HistoricalDataLoader(dsn="postgresql://test/db")
    loader._given_up_games = MagicMock(return_value=frozenset())
    loader._game_already_loaded = MagicMock(return_value=False)
    loader._record_failed_load = MagicMock()
    loader.load_game = MagicMock(side_effect=outcomes)
    return loader


def test_a_streak_that_stops_the_run_records_nothing() -> None:
    from ingest.games.find_missing_games import _CONSECUTIVE_FAILURE_LIMIT

    loader = _sweep_loader([RuntimeError("MLB API down")] * 20)
    pks = list(range(745001, 745021))
    with (
        patch("ingest.games.fetch_game._connect", return_value=_schedule(*pks)),
        pytest.raises(RuntimeError, match="consecutive game failures"),
    ):
        loader.refresh_seasons(2026, 2026)
    assert loader.load_game.call_count == _CONSECUTIVE_FAILURE_LIMIT
    loader._record_failed_load.assert_not_called()
    assert loader._pending_failures == ()


def test_a_streak_that_a_load_ends_is_recorded() -> None:
    ok = {"inserted": 1}
    loader = _sweep_loader([KeyError("a"), KeyError("b"), ok])
    with patch("ingest.games.fetch_game._connect", return_value=_schedule(745001, 745002, 745003)):
        summary = loader.refresh_seasons(2026, 2026)
    assert summary["failed"] == 2
    assert [c.args[0] for c in loader._record_failed_load.call_args_list] == [745001, 745002]


def test_a_streak_at_the_end_of_the_schedule_is_recorded() -> None:
    loader = _sweep_loader([{"inserted": 1}, KeyError("a")])
    with patch("ingest.games.fetch_game._connect", return_value=_schedule(745001, 745002)):
        loader.refresh_seasons(2026, 2026)
    assert [c.args[0] for c in loader._record_failed_load.call_args_list] == [745002]


def test_a_skipped_game_ends_a_streak() -> None:
    loader = _sweep_loader([KeyError("a")])
    loader._game_already_loaded = MagicMock(side_effect=[False, True])
    with patch("ingest.games.fetch_game._connect", return_value=_schedule(745001, 745002)):
        loader.refresh_seasons(2026, 2026)
    assert [c.args[0] for c in loader._record_failed_load.call_args_list] == [745001]


def test_the_give_up_list_is_cleared_when_the_run_stops() -> None:
    loader = _sweep_loader([RuntimeError("MLB API down")] * 20)
    loader._given_up_games = MagicMock(return_value=frozenset({745099}))
    pks = list(range(745001, 745021))
    with (
        patch("ingest.games.fetch_game._connect", return_value=_schedule(*pks)),
        pytest.raises(RuntimeError),
    ):
        loader.refresh_seasons(2026, 2026)
    assert loader._given_up == frozenset()


# ---------------------------------------------------------------- the give-up rule


def test_the_given_up_query_reads_failed_games_past_the_limit() -> None:
    loader, _conn, cur = _cursor_loader()
    cur.fetchall.return_value = [(745002,), (745009,)]

    assert loader._given_up_games(2026) == frozenset({745002, 745009})

    sql, params = cur.execute.call_args.args
    assert "outcome = 'failed'" in sql
    assert "attempts >= %s" in sql
    assert "season = %s" in sql
    assert params == (GIVE_UP_AFTER, 2026)


def test_the_sweep_skips_a_given_up_game() -> None:
    loader = HistoricalDataLoader(dsn="postgresql://test/db")
    loader._given_up_games = MagicMock(return_value=frozenset({745002}))
    loader._game_already_loaded = MagicMock(return_value=False)
    loader.load_game = MagicMock(return_value={"inserted": 3})

    with patch("ingest.games.fetch_game._connect", return_value=_schedule(745001, 745002)):
        summary = loader.refresh_seasons(2026, 2026)

    assert [c.args[0] for c in loader.load_game.call_args_list] == [745001]
    assert summary["given_up"] == 1
    assert summary["attempted"] == 1
    assert summary["loaded"] == 1


def test_retry_failed_tries_a_given_up_game() -> None:
    loader = HistoricalDataLoader(dsn="postgresql://test/db")
    loader._given_up_games = MagicMock(return_value=frozenset({745002}))
    loader._game_already_loaded = MagicMock(return_value=False)
    loader.load_game = MagicMock(return_value={"inserted": 3})

    with patch("ingest.games.fetch_game._connect", return_value=_schedule(745001, 745002)):
        summary = loader.refresh_seasons(2026, 2026, retry_failed=True)

    loader._given_up_games.assert_not_called()
    assert loader.load_game.call_count == 2
    assert summary["given_up"] == 0


def test_a_reload_ignores_the_give_up_rule() -> None:
    loader = HistoricalDataLoader(dsn="postgresql://test/db")
    loader._given_up_games = MagicMock(return_value=frozenset({745002}))
    loader.reload_game = MagicMock(return_value={"inserted": 3})

    with patch("ingest.games.fetch_game._connect", return_value=_schedule(745001, 745002)):
        loader.refresh_seasons(2026, 2026, reload=True)

    loader._given_up_games.assert_not_called()
    assert loader.reload_game.call_count == 2


def test_the_give_up_list_does_not_outlive_its_sweep() -> None:
    loader = HistoricalDataLoader(dsn="postgresql://test/db")
    loader._given_up_games = MagicMock(return_value=frozenset({745002}))
    loader._game_already_loaded = MagicMock(return_value=False)
    loader.load_game = MagicMock(return_value={"inserted": 3})
    with patch("ingest.games.fetch_game._connect", return_value=_schedule(745002)):
        loader.refresh_seasons(2026, 2026)
        loader.load_date_range(date(2026, 8, 15), date(2026, 8, 15))
    # The date-range load knows no give-up list: it tries the game.
    assert [c.args[0] for c in loader.load_game.call_args_list] == [745002]


# ---------------------------------------------------------------- the wiring


def _section(text: str, name: str) -> str:
    return text.split(f'[job-exec "{name}"]', 1)[1].split("\n[", 1)[0]


def test_the_scheduler_runs_the_sweep_at_07_00() -> None:
    text = (REPO / "deploy" / "ofelia" / "config.ini").read_text(encoding="utf-8")
    section = _section(text, "nightly-finals")
    assert "schedule = 0 0 7 * * *" in section
    command = re.search(r"^command = (.*)$", section, re.MULTILINE)
    assert command is not None
    assert command.group(1) == (
        "sh /app/operations/jobs/with_mark.sh nightly-finals "
        f"sh /app/operations/jobs/with_retry.sh 6 {SWEEP_COMMAND}"
    )
    assert '[job-exec "weekly-refresh"]' not in text


def test_the_rebuild_runs_the_same_sweep_when_the_finals_load_did_not_run() -> None:
    text = (REPO / "operations" / "jobs" / "wait_for_ingest.sh").read_text(encoding="utf-8")
    assert f"with_retry.sh 6 {SWEEP_COMMAND}" in text


def test_make_ingest_catch_up_runs_the_sweep() -> None:
    text = (REPO / "Makefile").read_text(encoding="utf-8")
    body = text.split("\ningest-catch-up:", 1)[1].split("\n\n", 1)[0]
    assert SWEEP_COMMAND in body
    assert "with_mark.sh nightly-finals" in body
    assert "DAYS" not in body


def test_the_weekly_sweep_is_gone() -> None:
    jobs = REPO / "operations" / "jobs"
    assert not (jobs / "weekly_refresh.sh").exists()
    assert not (jobs / "nightly_finals.sh").exists()
    for path in (
        jobs / "wait_for_ingest.sh",
        REPO / "operations" / "backup" / "duckdb_bundle_backup.py",
        REPO / "deploy" / "ofelia" / "config.ini",
        REPO / "Makefile",
        REPO / "docker-compose.yml",
        REPO / ".env.example",
    ):
        text = path.read_text(encoding="utf-8")
        for name in ("weekly-refresh", "weekly_refresh", "nightly_finals", "Sunday"):
            assert name not in text, (path, name)


# ---------------------------------------------------------------- the repair tool


def test_the_repair_tool_reloads_every_failed_record() -> None:
    """A failed load may have written no raw.games row, so its status is unknown."""
    from ingest.games import repair_games as reload_games

    failed = " ".join(reload_games._Q_FAILED.split())
    not_played = " ".join(reload_games._Q_NOT_PLAYED.split())
    assert "WHERE e.outcome = 'failed' OR" in failed
    assert "WHERE e.outcome = 'empty' AND" in not_played
