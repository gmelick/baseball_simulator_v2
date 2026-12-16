"""The steps of the game loader as plain functions (SIM-647 part 2b).

The tests cover the functions that the class-to-functions change added or merged:
the one integer converter, the moved-entry rule of the schedule, the find step's
generators, the fetch step's reads, the connections record and the failure streak.
No network and no database: every read goes through a patched
``ingest.games.fetch_game._get_json`` or ``._http_get``.
"""

from __future__ import annotations

import logging
from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from ingest.command_log import set_up_command_log
from ingest.convert_values import int_or_none, int_or_zero, to_int
from ingest.games import fetch_game
from ingest.games.check_pitch_rows import check_rows
from ingest.games.connection import Connections, exists_once, open_connections
from ingest.games.find_missing_games import (
    GAME_TYPES,
    final_games,
    season_schedule,
    window_schedules,
)
from ingest.games.load_games import refresh_seasons
from ingest.games.record_outcome import (
    CONSECUTIVE_FAILURE_LIMIT,
    FailureStreak,
    record_pending_failures,
)
from ingest.mlb import client as mlb_client
from ingest.mlb.schedule import is_postponed, was_moved
from ingest.savant.fetch_savant import SavantScrapeError

# ---------------------------------------------------------------------------
# The one integer converter
# ---------------------------------------------------------------------------


def _old_box_int(value):
    """The box score's converter before the merge."""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _old_bullpen_opt_int(value):
    """The bullpen load's converter before the merge."""
    if value is None:
        return None
    try:
        if isinstance(value, float) and value != value:  # noqa: PLR0124 — NaN check
            return None
        return int(value)
    except (TypeError, ValueError):
        return None


_VALUES = [
    None, "", 0, 1, -3, 7.0, 7.9, -7.9, "12", " 12 ", "-4", "3.0", "3.7", "abc", "1e3",
    True, False, float("nan"), [], [1], {}, b"5", "0", 0.0, 10**12,
]  # fmt: skip


class TestIntegerConverters:
    @pytest.mark.parametrize("value", _VALUES, ids=repr)
    def test_int_or_none_equals_the_bullpen_converter(self, value) -> None:
        assert int_or_none(value) == _old_bullpen_opt_int(value)

    @pytest.mark.parametrize("value", _VALUES, ids=repr)
    def test_int_or_zero_equals_the_box_score_converter(self, value) -> None:
        assert int_or_zero(value) == _old_box_int(value)

    def test_the_two_families_differ_on_a_decimal_text(self) -> None:
        # to_int goes through float, for the CSV files; int_or_none takes a whole number only.
        assert to_int("3.0") == 3
        assert int_or_none("3.0") is None

    def test_an_infinite_float_raises_in_both_old_and_new(self) -> None:
        with pytest.raises(OverflowError):
            int_or_none(float("inf"))
        with pytest.raises(OverflowError):
            _old_bullpen_opt_int(float("inf"))


# ---------------------------------------------------------------------------
# The moved-entry rule
# ---------------------------------------------------------------------------


class TestWasMoved:
    def test_a_postponed_game_with_a_new_date_was_moved(self) -> None:
        assert was_moved({"gamePk": 1, "rescheduleGameDate": "2026-06-14"}) is True

    def test_a_suspended_game_was_moved(self) -> None:
        assert was_moved({"gamePk": 1, "resumeGameDate": "2026-06-14"}) is True

    def test_the_entry_the_game_moved_to_was_not_moved(self) -> None:
        assert was_moved({"gamePk": 1, "rescheduledFrom": "2026-06-12"}) is False
        assert was_moved({"gamePk": 1, "resumedFrom": "2026-06-12"}) is False

    def test_an_ordinary_entry_was_not_moved(self) -> None:
        assert was_moved({"gamePk": 1, "status": {"detailedState": "Final"}}) is False

    def test_a_postponed_entry_with_no_new_date_is_postponed_and_not_moved(self) -> None:
        entry = {"gamePk": 1, "status": {"detailedState": "Postponed", "codedGameState": "D"}}
        assert is_postponed(entry) is True
        assert was_moved(entry) is False


# ---------------------------------------------------------------------------
# Find: the schedule's Final games
# ---------------------------------------------------------------------------


def _entry(pk: int, state: str = "Final", **extra) -> dict:
    return {"gamePk": pk, "status": {"abstractGameState": state}, **extra}


class TestFinalGames:
    def test_it_yields_the_final_games_with_the_dates_year(self) -> None:
        schedule = [
            {"date": "2025-09-28", "games": [_entry(1), _entry(2, "Live"), _entry(3, "Preview")]},
            {"date": "2026-03-26", "games": [_entry(4)]},
        ]
        assert list(final_games(schedule, date_log="%s")) == [(1, 2025), (4, 2026)]

    def test_a_given_season_wins_over_the_dates_year(self) -> None:
        schedule = [{"date": "2026-03-26", "games": [_entry(4)]}]
        assert list(final_games(schedule, date_log="%s", season=2025)) == [(4, 2025)]

    def test_it_skips_the_first_entry_of_a_moved_game(self) -> None:
        schedule = [
            {
                "date": "2026-06-12",
                "games": [
                    _entry(1, rescheduleGameDate="2026-06-14"),
                    _entry(2, resumeGameDate="2026-06-13"),
                ],
            },
            {
                "date": "2026-06-14",
                "games": [_entry(1, rescheduledFrom="2026-06-12"), _entry(2, resumedFrom="x")],
            },
        ]
        assert list(final_games(schedule, date_log="%s")) == [(1, 2026), (2, 2026)]

    def test_it_logs_each_date_with_the_callers_line(self, caplog) -> None:
        schedule = [{"date": "2026-06-12", "games": []}, {"date": "2026-06-13", "games": []}]
        with caplog.at_level(logging.INFO, logger="ingest.games.find_missing_games"):
            assert list(final_games(schedule, date_log="day %s")) == []
        assert [r.getMessage() for r in caplog.records] == ["day 2026-06-12", "day 2026-06-13"]


class TestScheduleReads:
    def test_the_season_read_asks_for_the_loaded_game_types(self) -> None:
        with patch("ingest.games.fetch_game._get_json", return_value={"dates": ["d"]}) as connect:
            assert season_schedule(2026) == ["d"]
        connect.assert_called_once_with(
            mlb_client.SCHEDULE_URL, {"sportId": 1, "gameTypes": GAME_TYPES, "season": 2026}
        )

    def test_a_window_wider_than_a_year_goes_out_in_slices(self) -> None:
        answers = [{"dates": [{"date": "2024-12-30"}]}, {"dates": [{"date": "2025-06-30"}]}]
        with patch("ingest.games.fetch_game._get_json", side_effect=answers) as connect:
            got = list(window_schedules(date(2024, 1, 1), date(2025, 6, 30)))
        assert got == [[{"date": "2024-12-30"}], [{"date": "2025-06-30"}]]
        first, second = (c.args[1] for c in connect.call_args_list)
        assert (first["startDate"], first["endDate"]) == ("2024-01-01", "2024-12-30")
        assert (second["startDate"], second["endDate"]) == ("2024-12-31", "2025-06-30")

    def test_the_next_slice_is_read_only_when_the_caller_asks_for_it(self) -> None:
        answers = [{"dates": []}, {"dates": []}]
        with patch("ingest.games.fetch_game._get_json", side_effect=answers) as connect:
            slices = window_schedules(date(2024, 1, 1), date(2025, 6, 30))
            next(slices)
            assert connect.call_count == 1

    def test_a_cut_short_answer_is_warned_about(self, caplog) -> None:
        answer = {"dates": [{"date": "2026-04-01"}, {"date": "2026-04-10"}]}
        with (
            patch("ingest.games.fetch_game._get_json", return_value=answer),
            caplog.at_level(logging.WARNING, logger="ingest.games.find_missing_games"),
        ):
            list(window_schedules(date(2026, 4, 1), date(2026, 9, 30)))
        assert any("truncated" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------------------
# Fetch: every read of one game
# ---------------------------------------------------------------------------


def _pitch(batter: int) -> dict:
    return {
        "isPitch": True,
        "offense": {"batter": {"id": batter, "link": f"/api/v1/people/{batter}"}},
    }


def _feed(plays: list[list[dict]]) -> dict:
    return {
        "gameData": {
            "datetime": {"officialDate": "2026-06-12"},
            "teams": {"home": {"id": 147}, "away": {"id": 111}},
        },
        "liveData": {"plays": {"allPlays": [{"playEvents": events} for events in plays]}},
    }


class TestFetchGame:
    def test_the_reads_go_out_in_order_and_each_batter_once(self) -> None:
        feed = _feed([[_pitch(10), {"isPitch": False}, _pitch(10)], [_pitch(20)], [_pitch(10)]])
        seen: list[str] = []

        def connect(url, params=None):
            seen.append(url)
            if "feed/live" in url:
                return feed
            if "coaches" in url:
                return {"roster": [{"job": url}]}
            return {"people": [{"batSide": {"code": "L" if url.endswith("/10") else "R"}}]}

        hands: dict[int, str] = {}
        with patch("ingest.games.fetch_game._get_json", side_effect=connect):
            got = fetch_game.fetch_game(777, hands)

        assert seen == [
            mlb_client.GAME_FEED_URL.format(game_pk=777) + "?hydrate=alignment",
            mlb_client.COACHES_URL.format(team_id=147) + "?date=2026-06-12",
            mlb_client.COACHES_URL.format(team_id=111) + "?date=2026-06-12",
            f"{mlb_client.MLB_BASE}/api/v1/people/10",
            f"{mlb_client.MLB_BASE}/api/v1/people/20",
        ]
        assert got.feed is feed
        assert got.home_coaches[0]["job"].endswith("147/coaches?date=2026-06-12")
        assert got.away_coaches[0]["job"].endswith("111/coaches?date=2026-06-12")
        assert hands == {10: "L", 20: "R"}

    def test_a_batter_in_the_cache_is_not_read_again(self) -> None:
        feed = _feed([[_pitch(10)], [_pitch(20)]])
        hands = {10: "S"}
        with patch(
            "ingest.games.fetch_game._get_json",
            return_value={"people": [{"batSide": {"code": "R"}}]},
        ) as connect:
            fetch_game.fetch_batter_hands(feed, hands)
        assert connect.call_count == 1
        assert hands == {10: "S", 20: "R"}

    def test_coaches_with_no_roster_read_as_an_empty_list(self) -> None:
        with patch("ingest.games.fetch_game._get_json", return_value={}):
            assert fetch_game.fetch_coaches(147, "2026-06-12") == []

    def test_a_person_with_no_people_reads_as_an_empty_list(self) -> None:
        with patch("ingest.games.fetch_game._get_json", return_value={}) as connect:
            assert fetch_game.fetch_person(660271) == []
        connect.assert_called_once_with(mlb_client.PEOPLE_URL.format(player_id=660271))

    def test_the_schedule_read_returns_the_date_entries(self) -> None:
        with patch("ingest.games.fetch_game._get_json", return_value={"dates": [1, 2]}) as connect:
            assert fetch_game.fetch_schedule({"season": 2026}) == [1, 2]
        connect.assert_called_once_with(mlb_client.SCHEDULE_URL, {"season": 2026})


def _page(text: str) -> MagicMock:
    resp = MagicMock()
    resp.text = text
    return resp


class TestFetchVenue:
    _VENUE = {"venues": [{"id": 3313, "name": "Yankee Stadium"}]}

    def test_the_seasons_page_lists_the_park(self) -> None:
        page = _page('x var data = [{"venue_id": 1, "a": 1}, {"venue_id": 3313, "lf": 318}]; y')
        with (
            patch("ingest.games.fetch_game._http_get", return_value=page) as http_get,
            patch("ingest.games.fetch_game._get_json", return_value=self._VENUE) as connect,
        ):
            dimensions, venue = fetch_game.fetch_venue(3313, 2026)
        assert dimensions == {"venue_id": 3313, "lf": 318}
        assert venue == {"id": 3313, "name": "Yankee Stadium"}
        assert http_get.call_count == 1
        assert "year=2026" in http_get.call_args.args[0]
        connect.assert_called_once_with(
            mlb_client.VENUE_URL.format(venue_id=3313),
            params={"hydrate": "location,fieldInfo,timezone"},
        )

    def test_the_parks_own_page_is_the_fallback(self) -> None:
        pages = [
            _page('var data = [{"venue_id": 1}];'),
            _page('var data = {"venues": [{"venue_id": 3313, "lf": 318}]};'),
        ]
        with (
            patch("ingest.games.fetch_game._http_get", side_effect=pages) as http_get,
            patch("ingest.games.fetch_game._get_json", return_value=self._VENUE),
        ):
            dimensions, _venue = fetch_game.fetch_venue(3313, 2026)
        assert dimensions == {"venue_id": 3313, "lf": 318}
        assert "venueId=3313" in http_get.call_args_list[1].args[0]

    def test_a_fallback_page_with_no_venue_raises(self) -> None:
        pages = [_page('var data = [{"venue_id": 1}];'), _page('var data = {"venues": []};')]
        with (
            patch("ingest.games.fetch_game._http_get", side_effect=pages),
            patch("ingest.games.fetch_game._get_json") as connect,
            pytest.raises(SavantScrapeError, match="no 'venues' entries"),
        ):
            fetch_game.fetch_venue(3313, 2026)
        connect.assert_not_called()


# ---------------------------------------------------------------------------
# The connections record and the failure streak
# ---------------------------------------------------------------------------


class TestConnections:
    def test_the_text_form_of_the_record_hides_the_dsn(self) -> None:
        # The DSN holds the password; a failing test or a debug line prints the record.
        db = open_connections("postgresql://user:SECRETPW@host/db")
        assert db.dsn == "postgresql://user:SECRETPW@host/db"
        assert "SECRETPW" not in repr(db)
        assert "postgresql" not in repr(db)


class TestExistsOnce:
    def test_a_table_is_asked_once_and_logged_once(self, caplog) -> None:
        db = Connections(dsn="postgresql://test/db")
        with (
            patch("ingest.games.connection.pg_relation_exists", return_value=False) as probe,
            caplog.at_level(logging.WARNING, logger="ingest.games.connection"),
        ):
            first = exists_once(db, MagicMock(), "raw.play_events", absent_message="absent")
            second = exists_once(db, MagicMock(), "raw.play_events", absent_message="absent")
        assert (first, second) == (False, False)
        assert probe.call_count == 1
        assert [r.getMessage() for r in caplog.records] == ["absent"]
        assert db.exists == {"raw.play_events": False}

    def test_a_column_has_its_own_answer(self) -> None:
        db = Connections(dsn="postgresql://test/db")
        with (
            patch("ingest.games.connection.pg_column_exists", return_value=True) as column_probe,
            patch("ingest.games.connection.pg_relation_exists", return_value=False),
        ):
            assert exists_once(db, MagicMock(), "raw.game_lineups", column="source") is True
            assert exists_once(db, MagicMock(), "raw.game_lineups") is False
        assert column_probe.call_args.args[1:] == ("raw", "game_lineups", "source")
        assert db.exists == {"raw.game_lineups.source": True, "raw.game_lineups": False}

    def test_a_stored_answer_asks_nothing(self) -> None:
        db = Connections(dsn="postgresql://test/db", exists={"raw.game_bullpen": True})
        with patch("ingest.games.connection.pg_relation_exists") as probe:
            assert exists_once(db, MagicMock(), "raw.game_bullpen") is True
        probe.assert_not_called()

    def test_two_runs_do_not_share_their_answers(self) -> None:
        a, b = Connections(dsn="x"), Connections(dsn="x")
        a.exists["raw.play_events"] = True
        assert b.exists == {}


class TestFailureStreak:
    def test_the_pending_loads_are_recorded_in_order_then_cleared(self) -> None:
        db = Connections(dsn="postgresql://test/db")
        first, second = ValueError("a"), KeyError("b")
        streak = FailureStreak(count=2, pending=((1, 2026, first), (2, 2026, second)))
        with patch("ingest.games.record_outcome.record_failed_load") as record:
            record_pending_failures(db, streak)
        assert [c.args for c in record.call_args_list] == [
            (db, 1, 2026, first),
            (db, 2, 2026, second),
        ]
        assert streak.pending == ()
        assert streak.count == 2  # the count of failures in a row is the caller's to reset

    def test_an_empty_streak_records_nothing(self) -> None:
        with patch("ingest.games.record_outcome.record_failed_load") as record:
            record_pending_failures(Connections(dsn="x"), FailureStreak())
        record.assert_not_called()


def _season_of_failures(n_games: int) -> dict:
    """One schedule answer: ``n_games`` Final games on one date."""
    games = [{"gamePk": 900 + i, "status": {"abstractGameState": "Final"}} for i in range(n_games)]
    return {"dates": [{"date": "2024-06-01", "games": games}]}


class TestTheStreakAcrossCalls:
    """The count of failures in a row belongs to the caller's streak, not to the connections."""

    def _sweep(self, db, streak, n_games):
        with (
            patch("ingest.games.load_games.given_up_games", return_value=frozenset()),
            patch("ingest.games.load_games.game_already_loaded", return_value=False),
            patch("ingest.games.load_games.load_game", side_effect=KeyError("bad feed")),
            patch("ingest.games.record_outcome.record_failed_load"),
            patch("ingest.games.fetch_game._get_json", return_value=_season_of_failures(n_games)),
        ):
            return refresh_seasons(db, 2024, 2024, streak=streak)

    def test_one_streak_carries_the_count_from_call_to_call(self) -> None:
        db = Connections(dsn="postgresql://test/db")
        streak = FailureStreak()
        self._sweep(db, streak, CONSECUTIVE_FAILURE_LIMIT - 2)
        assert streak.count == CONSECUTIVE_FAILURE_LIMIT - 2
        with pytest.raises(RuntimeError, match="consecutive game failures"):
            self._sweep(db, streak, 2)

    def test_a_call_with_no_streak_starts_a_new_count(self) -> None:
        db = Connections(dsn="postgresql://test/db")
        first = self._sweep(db, None, CONSECUTIVE_FAILURE_LIMIT - 2)
        second = self._sweep(db, None, 2)
        assert first["failed"] == CONSECUTIVE_FAILURE_LIMIT - 2
        assert second["failed"] == 2


# ---------------------------------------------------------------------------
# Check: every parsed pitch of a game
# ---------------------------------------------------------------------------


def _parsed_pitch(**changes) -> dict:
    """One pitch as the parser gives it, with every always-required value."""
    row = {
        "game_pk": 745001,
        "at_bat_number": 1,
        "pitch_number": 1,
        "venue_id": 17,
        "pitcher": 100001,
        "p_throws": "R",
        "batter": 200001,
        "stand": "R",
        "bat_hand": "R",
        "inning": 3,
        "top_bot": "top",
        "balls": 1,
        "strikes": 2,
        "outs": 1,
        "home_score": 1,
        "away_score": 2,
        "game_date": "2024-08-15",
        "pitch_code": "B",
    }
    row.update(changes)
    return row


class TestCheckRows:
    def test_a_good_row_is_kept_and_nothing_is_refused(self) -> None:
        rows, refused, flagged = check_rows([_parsed_pitch()], 745001, 2024)
        assert len(rows) == 1 and rows[0]["pitch_number"] == 1 and rows[0]["season"] == 2024
        assert refused == [] and flagged == 0

    def test_a_row_with_a_hard_error_is_refused_with_its_key(self, caplog) -> None:
        bad = _parsed_pitch(at_bat_number=7)
        del bad["pitch_number"]
        with caplog.at_level(logging.ERROR, logger="ingest.games.check_pitch_rows"):
            rows, refused, flagged = check_rows([_parsed_pitch(), bad], 745001, 2024)
        assert len(rows) == 1 and flagged == 0
        assert len(refused) == 1
        at_bat, pitch, errors = refused[0]
        assert (at_bat, pitch) == (7, None) and errors
        assert any("1 rows skipped" in r.getMessage() for r in caplog.records)

    def test_a_row_with_a_warning_is_kept_and_counted(self, caplog) -> None:
        # A ball in play with no launch speed: the row is written and flagged.
        warn = _parsed_pitch(pitch_number=2, pitch_code="X")
        with caplog.at_level(logging.WARNING, logger="ingest.games.check_pitch_rows"):
            rows, refused, flagged = check_rows([_parsed_pitch(), warn], 745001, 2024)
        assert len(rows) == 2 and refused == []
        assert flagged == 1
        assert any("ab=1 pitch=2" in r.getMessage() for r in caplog.records)

    def test_no_rows_give_three_empty_answers(self) -> None:
        assert check_rows([], 745001, 2024) == ([], [], 0)


# ---------------------------------------------------------------------------
# Record: the log format of the commands
# ---------------------------------------------------------------------------


class TestCommandLog:
    def test_the_commands_share_one_format(self) -> None:
        with patch("ingest.command_log.logging.basicConfig") as basic_config:
            set_up_command_log()
        basic_config.assert_called_once_with(
            level=logging.INFO,
            format="%(asctime)s  %(levelname)-8s  %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    def test_no_command_sets_the_format_itself(self) -> None:
        # The eight commands that share the format call the one function.
        import pathlib

        root = pathlib.Path(__file__).resolve().parents[3] / "ingest"
        for name in (
            "games/load_games.py",
            "games/backfill_box_scores.py",
            "games/reload_seasons.py",
            "bullpens/load_bullpen_availability.py",
            "savant/load_leaderboards.py",
            "savant/load_nightly.py",
            "savant/load_pitch_tracking.py",
            "savant/load_sprint_speed.py",
        ):
            source = (root / name).read_text(encoding="utf-8")
            assert "set_up_command_log()" in source, name
            assert "basicConfig" not in source, name
