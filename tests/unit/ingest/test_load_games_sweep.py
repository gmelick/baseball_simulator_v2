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
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from ingest.games import find_missing_games, record_outcome
from ingest.games import load_games as mod
from ingest.games.connection import Connections
from ingest.games.record_outcome import CONSECUTIVE_FAILURE_LIMIT, GIVE_UP_AFTER, FailureStreak

REPO = Path(__file__).resolve().parents[3]
SWEEP_COMMAND = "python -m ingest.games.load_games"


def _final(game_pk: int) -> dict:
    return {"gamePk": game_pk, "status": {"abstractGameState": "Final"}}


def _schedule(*game_pks: int) -> dict:
    return {"dates": [{"date": "2026-08-15", "games": [_final(pk) for pk in game_pks]}]}


def _cursor_db() -> tuple[Connections, MagicMock, MagicMock]:
    """The connections of a run whose pooled connection hands out one recording cursor."""
    cur = MagicMock()
    cur.__enter__.return_value = cur
    cur.__exit__.return_value = False
    conn = MagicMock()
    conn.cursor.return_value = cur
    pool = MagicMock()
    pool.getconn.return_value = conn
    return Connections(dsn="postgresql://test/db", pool=pool), conn, cur


# ---------------------------------------------------------------- the command


def test_the_default_seasons_are_last_season_and_this_season() -> None:
    assert find_missing_games.default_seasons(date(2026, 11, 29)) == [2025, 2026]
    assert find_missing_games.default_seasons(date(2027, 1, 1)) == [2026, 2027]


class _FakeSweep:
    """Stands in for the three functions that main() calls; records each sweep.

    ``opened`` and ``closed`` hold the connections that main() opened and closed.
    ``calls`` holds each season's sweep, and ``streaks`` the failure streak that
    main() passed to it.
    """

    def __init__(self, failed_in: tuple[int, ...] = ()) -> None:
        self.opened: list[Connections] = []
        self.closed: list[Connections] = []
        self.calls: list[tuple[int, int, bool]] = []
        self.streaks: list[FailureStreak] = []
        self.failed_in = failed_in

    def install(self, monkeypatch) -> _FakeSweep:
        """Put the three fakes in place of the names that main() looks up."""
        for name in ("open_connections", "refresh_seasons", "close_connections"):
            monkeypatch.setattr(mod, name, getattr(self, name))
        return self

    def open_connections(self, dsn=None) -> Connections:
        db = Connections(dsn="postgresql://test/db")
        self.opened.append(db)
        return db

    def refresh_seasons(
        self, db, start_year, end_year=None, *, reload=False, retry_failed=False, streak=None
    ):
        assert reload is False
        assert db is self.opened[-1]
        self.calls.append((start_year, end_year, retry_failed))
        self.streaks.append(streak)
        summary = record_outcome.empty_summary()
        summary["skipped"] = 10
        summary["failed"] = 1 if start_year in self.failed_in else 0
        return summary

    def close_connections(self, db) -> None:
        self.closed.append(db)


@pytest.fixture
def fake_sweep(monkeypatch) -> _FakeSweep:
    return _FakeSweep().install(monkeypatch)


def test_main_sweeps_last_season_and_this_season(fake_sweep) -> None:
    assert mod.main([], today=date(2026, 11, 29)) == 0
    (db,) = fake_sweep.opened
    assert fake_sweep.calls == [(2025, 2025, False), (2026, 2026, False)]
    assert fake_sweep.closed == [db]
    # One failure streak serves every season of the run.
    first, second = fake_sweep.streaks
    assert isinstance(first, FailureStreak)
    assert second is first


def test_main_sweeps_the_named_seasons_in_order(fake_sweep) -> None:
    assert mod.main(["--seasons", "2023", "2021", "2023"], today=date(2026, 11, 29)) == 0
    assert fake_sweep.calls == [(2021, 2021, False), (2023, 2023, False)]


def test_main_passes_retry_failed(fake_sweep) -> None:
    mod.main(["--retry-failed"], today=date(2026, 11, 29))
    assert all(call[2] for call in fake_sweep.calls)


def test_main_exits_1_when_a_game_failed(monkeypatch) -> None:
    sweep = _FakeSweep(failed_in=(2026,)).install(monkeypatch)
    assert mod.main([], today=date(2026, 11, 29)) == 1
    (db,) = sweep.opened
    assert sweep.closed == [db]


def test_main_closes_the_connections_when_the_sweep_stops(monkeypatch) -> None:
    class _Stops(_FakeSweep):
        def refresh_seasons(self, *args, **kwargs):
            raise RuntimeError("aborting: 5 consecutive game failures")

    sweep = _Stops().install(monkeypatch)
    with pytest.raises(RuntimeError, match="consecutive"):
        mod.main([], today=date(2026, 11, 29))
    (db,) = sweep.opened
    assert sweep.closed == [db]


def test_main_stops_without_the_dsn_before_any_read(monkeypatch) -> None:
    monkeypatch.delenv("BASEBALL_DB_DSN", raising=False)
    with (
        patch("ingest.games.fetch_game._get_json") as connect,
        pytest.raises(RuntimeError, match="BASEBALL_DB_DSN"),
    ):
        mod.main([], today=date(2026, 11, 29))
    connect.assert_not_called()


# ---------------------------------------------------------------- the failure record


def test_a_failed_load_writes_a_failed_record_when_its_streak_ends() -> None:
    db, conn, cur = _cursor_db()
    cur.fetchone.return_value = (1,)
    streak = FailureStreak()
    summary = record_outcome.empty_summary()

    with (
        patch.object(mod, "game_already_loaded", return_value=False),
        patch.object(mod, "load_game", side_effect=ValueError("feed has no gameData")),
    ):
        mod._dispatch_game(db, streak, 745001, 2026, {}, reload=False, summary=summary)
    assert summary["failed"] == 1
    cur.execute.assert_not_called()  # held until the streak ends
    record_outcome.record_pending_failures(db, streak)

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
    db, _conn, cur = _cursor_db()
    streak = FailureStreak()
    summary = record_outcome.empty_summary()

    with patch.object(mod, "reload_game", side_effect=ValueError("bad feed")):
        mod._dispatch_game(db, streak, 745001, 2026, {}, reload=True, summary=summary)
    # The end of the streak finds no failed load to record.
    record_outcome.record_pending_failures(db, streak)

    assert summary["failed"] == 1
    cur.execute.assert_not_called()


def test_the_record_counts_one_try_per_utc_day() -> None:
    """A crash rerun or a run by hand on the same day adds no count."""
    db, _conn, cur = _cursor_db()
    cur.fetchone.return_value = (1,)
    record_outcome.record_failed_load(db, 745001, 2026, ValueError("bad feed"))
    sql, _params = cur.execute.call_args.args
    flat = " ".join(sql.split())
    assert (
        "attempts = raw.etl_game_ingest.attempts + CASE WHEN "
        "(raw.etl_game_ingest.updated_at AT TIME ZONE 'UTC')::date "
        "< (NOW() AT TIME ZONE 'UTC')::date THEN 1 ELSE 0 END"
    ) in flat


def test_a_record_that_cannot_be_written_does_not_stop_the_run() -> None:
    db, conn, cur = _cursor_db()
    cur.execute.side_effect = RuntimeError("database is down")
    streak = FailureStreak()
    summary = record_outcome.empty_summary()

    with (
        patch.object(mod, "game_already_loaded", return_value=False),
        patch.object(mod, "load_game", side_effect=ValueError("bad feed")),
    ):
        mod._dispatch_game(db, streak, 745001, 2026, {}, reload=False, summary=summary)
    record_outcome.record_pending_failures(db, streak)

    assert summary["failed"] == 1
    conn.rollback.assert_called_once()


def test_the_error_text_is_cut_to_a_bounded_length() -> None:
    db, _conn, cur = _cursor_db()
    cur.fetchone.return_value = (1,)
    record_outcome.record_failed_load(db, 745001, 2026, ValueError("x" * 50_000))
    _sql, params = cur.execute.call_args.args
    assert len(params[2]) <= 2000


def test_a_game_that_reaches_the_limit_logs_an_error(caplog) -> None:
    db, _conn, cur = _cursor_db()
    cur.fetchone.return_value = (GIVE_UP_AFTER,)
    with caplog.at_level("ERROR", logger="ingest.games.record_outcome"):
        record_outcome.record_failed_load(db, 745001, 2026, ValueError("bad feed"))
    assert any("745001" in r.getMessage() and r.levelname == "ERROR" for r in caplog.records)


def test_a_game_below_the_limit_logs_no_error(caplog) -> None:
    db, _conn, cur = _cursor_db()
    cur.fetchone.return_value = (GIVE_UP_AFTER - 1,)
    with caplog.at_level("ERROR", logger="ingest.games.record_outcome"):
        record_outcome.record_failed_load(db, 745001, 2026, ValueError("bad feed"))
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


# ---------------------------------------------------------------- the failure streak


def _sweep_fakes(monkeypatch, outcomes: list) -> SimpleNamespace:
    """Fake the sweep's database reads and its loads; return the fakes and ``db``.

    The loads follow ``outcomes`` (an exception raises, else returns). Each fake
    receives ``db`` as its first argument, so a game's id is ``call.args[1]``.
    """
    fakes = SimpleNamespace(
        db=Connections(dsn="postgresql://test/db"),
        given_up_games=MagicMock(return_value=frozenset()),
        game_already_loaded=MagicMock(return_value=False),
        record_failed_load=MagicMock(),
        load_game=MagicMock(side_effect=outcomes),
    )
    monkeypatch.setattr(mod, "given_up_games", fakes.given_up_games)
    monkeypatch.setattr(mod, "game_already_loaded", fakes.game_already_loaded)
    monkeypatch.setattr(record_outcome, "record_failed_load", fakes.record_failed_load)
    monkeypatch.setattr(mod, "load_game", fakes.load_game)
    return fakes


def test_a_streak_that_stops_the_run_records_nothing(monkeypatch) -> None:
    fakes = _sweep_fakes(monkeypatch, [RuntimeError("MLB API down")] * 20)
    streak = FailureStreak()
    pks = list(range(745001, 745021))
    with (
        patch("ingest.games.fetch_game._get_json", return_value=_schedule(*pks)),
        pytest.raises(RuntimeError, match="consecutive game failures"),
    ):
        mod.refresh_seasons(fakes.db, 2026, 2026, streak=streak)
    assert fakes.load_game.call_count == CONSECUTIVE_FAILURE_LIMIT
    fakes.record_failed_load.assert_not_called()
    assert streak.pending == ()


def test_a_streak_that_a_load_ends_is_recorded(monkeypatch) -> None:
    ok = {"inserted": 1}
    fakes = _sweep_fakes(monkeypatch, [KeyError("a"), KeyError("b"), ok])
    with patch("ingest.games.fetch_game._get_json", return_value=_schedule(745001, 745002, 745003)):
        summary = mod.refresh_seasons(fakes.db, 2026, 2026)
    assert summary["failed"] == 2
    assert [c.args[1] for c in fakes.record_failed_load.call_args_list] == [745001, 745002]


def test_a_streak_at_the_end_of_the_schedule_is_recorded(monkeypatch) -> None:
    fakes = _sweep_fakes(monkeypatch, [{"inserted": 1}, KeyError("a")])
    with patch("ingest.games.fetch_game._get_json", return_value=_schedule(745001, 745002)):
        mod.refresh_seasons(fakes.db, 2026, 2026)
    assert [c.args[1] for c in fakes.record_failed_load.call_args_list] == [745002]


def test_a_skipped_game_ends_a_streak(monkeypatch) -> None:
    fakes = _sweep_fakes(monkeypatch, [KeyError("a")])
    fakes.game_already_loaded.side_effect = [False, True]
    with patch("ingest.games.fetch_game._get_json", return_value=_schedule(745001, 745002)):
        mod.refresh_seasons(fakes.db, 2026, 2026)
    assert [c.args[1] for c in fakes.record_failed_load.call_args_list] == [745001]


def test_the_give_up_list_does_not_outlive_a_run_that_stops(monkeypatch) -> None:
    """A sweep's give-up list is an argument, so a stopped run leaves none behind."""
    fakes = _sweep_fakes(monkeypatch, [RuntimeError("MLB API down")] * 20)
    fakes.given_up_games.return_value = frozenset({745099})
    pks = [745099, *range(745001, 745021)]
    with (
        patch("ingest.games.fetch_game._get_json", return_value=_schedule(*pks)),
        pytest.raises(RuntimeError),
    ):
        mod.refresh_seasons(fakes.db, 2026, 2026)
    # The sweep that stopped skipped the given-up game.
    assert 745099 not in [c.args[1] for c in fakes.load_game.call_args_list]

    # The next load on the same connections has no give-up list: it loads the game.
    fakes.load_game.reset_mock(side_effect=True)
    fakes.load_game.return_value = {"inserted": 3}
    with patch("ingest.games.fetch_game._get_json", return_value=_schedule(745099)):
        summary = mod.load_date_range(fakes.db, date(2026, 8, 15), date(2026, 8, 15))
    assert [c.args[1] for c in fakes.load_game.call_args_list] == [745099]
    assert summary["given_up"] == 0
    assert summary["loaded"] == 1


# ---------------------------------------------------------------- the give-up rule


def test_the_given_up_query_reads_failed_games_past_the_limit() -> None:
    db, _conn, cur = _cursor_db()
    cur.fetchall.return_value = [(745002,), (745009,)]

    assert find_missing_games.given_up_games(db, 2026) == frozenset({745002, 745009})

    sql, params = cur.execute.call_args.args
    assert "outcome = 'failed'" in sql
    assert "attempts >= %s" in sql
    assert "season = %s" in sql
    assert params == (GIVE_UP_AFTER, 2026)


def _give_up_fakes(monkeypatch, given_up: frozenset[int]) -> SimpleNamespace:
    """Fake the sweep's database reads and its loads; ``given_up`` is the give-up list.

    Every load and reload succeeds. Each fake receives ``db`` as its first
    argument, so a game's id is ``call.args[1]``.
    """
    fakes = SimpleNamespace(
        db=Connections(dsn="postgresql://test/db"),
        given_up_games=MagicMock(return_value=given_up),
        game_already_loaded=MagicMock(return_value=False),
        load_game=MagicMock(return_value={"inserted": 3}),
        reload_game=MagicMock(return_value={"inserted": 3}),
    )
    monkeypatch.setattr(mod, "given_up_games", fakes.given_up_games)
    monkeypatch.setattr(mod, "game_already_loaded", fakes.game_already_loaded)
    monkeypatch.setattr(mod, "load_game", fakes.load_game)
    monkeypatch.setattr(mod, "reload_game", fakes.reload_game)
    return fakes


def test_the_sweep_skips_a_given_up_game(monkeypatch) -> None:
    fakes = _give_up_fakes(monkeypatch, frozenset({745002}))

    with patch("ingest.games.fetch_game._get_json", return_value=_schedule(745001, 745002)):
        summary = mod.refresh_seasons(fakes.db, 2026, 2026)

    assert [c.args[1] for c in fakes.load_game.call_args_list] == [745001]
    assert summary["given_up"] == 1
    assert summary["attempted"] == 1
    assert summary["loaded"] == 1


def test_retry_failed_tries_a_given_up_game(monkeypatch) -> None:
    fakes = _give_up_fakes(monkeypatch, frozenset({745002}))

    with patch("ingest.games.fetch_game._get_json", return_value=_schedule(745001, 745002)):
        summary = mod.refresh_seasons(fakes.db, 2026, 2026, retry_failed=True)

    fakes.given_up_games.assert_not_called()
    assert fakes.load_game.call_count == 2
    assert summary["given_up"] == 0


def test_a_reload_ignores_the_give_up_rule(monkeypatch) -> None:
    fakes = _give_up_fakes(monkeypatch, frozenset({745002}))

    with patch("ingest.games.fetch_game._get_json", return_value=_schedule(745001, 745002)):
        mod.refresh_seasons(fakes.db, 2026, 2026, reload=True)

    fakes.given_up_games.assert_not_called()
    assert fakes.reload_game.call_count == 2
    # A reload asks no question of the database and never takes the load path.
    fakes.game_already_loaded.assert_not_called()
    fakes.load_game.assert_not_called()


def test_the_give_up_list_does_not_outlive_its_sweep(monkeypatch) -> None:
    fakes = _give_up_fakes(monkeypatch, frozenset({745002}))
    with patch("ingest.games.fetch_game._get_json", return_value=_schedule(745002)):
        mod.refresh_seasons(fakes.db, 2026, 2026)
        mod.load_date_range(fakes.db, date(2026, 8, 15), date(2026, 8, 15))
    # The date-range load knows no give-up list: it tries the game.
    assert [c.args[1] for c in fakes.load_game.call_args_list] == [745002]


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
