"""
test_bullpen_availability.py
===================================
SIM-433 — per-game bullpen availability + IL ingestion.

Three units under test, all without a live DB / network / docker:

  1. The Alembic migration 0015 chains off 0014 and creates
     raw.game_bullpen_availability with the documented shape.
  2. compute_bullpen_workload — the raw.pitches-derived rest/recent-workload
     half, against a mocked DuckDB connection (the SQL is issued + the returned
     DataFrame is surfaced).
  3. The bullpen load's functions — the MLB-API roster/IL PARSE (fetch_rosters) +
     the availability decision + the workload↔roster merge (decide_availability)
     + the run (load_bullpen_availability), with the network seam (_mlb_get) wired
     to a captured roster fixture and the DB seam (_persist) captured in-memory.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest

from ingest.bullpens import compute_workload, fetch_rosters, load_bullpen_availability
from ingest.bullpens.compute_workload import _as_date, _rest_as_of, compute_bullpen_workload
from ingest.bullpens.decide_availability import (
    REST_PITCHES_3D,
    AvailabilityRow,
    build_rows,
    decide,
)
from ingest.bullpens.fetch_rosters import (
    PitcherStatus,
    _is_il_status,
    _resolve_game_meta,
    parse_roster,
)
from ingest.bullpens.load_bullpen_availability import (
    _persist,
    load_availability,
    load_game_availability,
)
from ingest.convert_values import int_or_none

REPO_ROOT = Path(__file__).resolve().parents[3]
_FIX = REPO_ROOT / "tests" / "fixtures" / "bullpen"


def _load_roster(name: str) -> dict:
    import json

    return json.loads((_FIX / name).read_text(encoding="utf-8"))


# ===========================================================================
# 1. Alembic migration 0015
# ===========================================================================


class TestMigration0015:
    PATH = REPO_ROOT / "db" / "migrations" / "versions" / "0015_sim433_game_bullpen_availability.py"

    def test_migration_file_exists(self):
        assert self.PATH.exists()

    def test_revises_0014(self):
        text = self.PATH.read_text(encoding="utf-8")
        assert 'revision = "0015"' in text
        assert 'down_revision = "0014"' in text

    def test_upgrade_creates_table_and_indexes(self):
        text = self.PATH.read_text(encoding="utf-8")
        assert "CREATE TABLE IF NOT EXISTS raw.game_bullpen_availability" in text
        # PK + the two read-path indexes are present and IF NOT EXISTS (idempotent).
        assert "PRIMARY KEY (game_pk, team_id, pitcher_id)" in text
        assert "idx_gba_game_team" in text
        assert "idx_gba_pitcher" in text
        assert "CREATE INDEX IF NOT EXISTS" in text

    def test_reason_check_constraint_values(self):
        text = self.PATH.read_text(encoding="utf-8")
        for reason in ("active", "IL", "rest", "recent_use"):
            assert f"'{reason}'" in text

    def test_downgrade_drops_table_and_indexes(self):
        text = self.PATH.read_text(encoding="utf-8")
        assert "DROP TABLE IF EXISTS raw.game_bullpen_availability" in text
        assert "DROP INDEX IF EXISTS raw.idx_gba_game_team" in text
        assert "DROP INDEX IF EXISTS raw.idx_gba_pitcher" in text


# ===========================================================================
# 2. compute_bullpen_workload
# ===========================================================================


def _workload_df() -> pd.DataFrame:
    """A representative workload result (the DataFrame DuckDB would return)."""
    return pd.DataFrame(
        [
            # An arm pitching today after 1 day off → back_to_back True.
            {
                "game_pk": 746437,
                "team_id": 116,
                "pitcher_id": 622663,
                "season": 2024,
                "game_date": "2024-08-15",
                "pitches_in_game": 18,
                "days_rest": 1,
                "back_to_back": True,
                "pitches_last_3d": 30,
            },
            # A well-rested arm.
            {
                "game_pk": 746437,
                "team_id": 116,
                "pitcher_id": 643410,
                "season": 2024,
                "game_date": "2024-08-15",
                "pitches_in_game": 15,
                "days_rest": 4,
                "back_to_back": False,
                "pitches_last_3d": 0,
            },
        ]
    )


def _conn_with_df(df: pd.DataFrame) -> MagicMock:
    conn = MagicMock()
    result = MagicMock()
    result.fetchdf.return_value = df
    conn.execute.return_value = result
    return conn


class TestComputeBullpenWorkload:
    def test_returns_dataframe_from_duckdb(self):
        conn = _conn_with_df(_workload_df())
        out = compute_bullpen_workload(conn, [2024])
        assert isinstance(out, pd.DataFrame)
        assert len(out) == 2
        assert set(out["pitcher_id"]) == {622663, 643410}

    def test_sql_reads_raw_pitches_with_quality_filter_and_season(self):
        conn = _conn_with_df(_workload_df())
        compute_bullpen_workload(conn, [2024, 2025])
        sql = conn.execute.call_args_list[-1].args[0]
        assert "pg.raw.pitches" in sql
        assert "data_quality_flag = FALSE" in sql
        assert "2024, 2025" in sql

    def test_sql_derives_fielding_team_from_half_inning(self):
        # Home fields the Top, away the Bottom — the team_id derivation.
        conn = _conn_with_df(_workload_df())
        compute_bullpen_workload(conn, [2024])
        sql = conn.execute.call_args_list[-1].args[0]
        assert "inning_topbot = 'Top'" in sql
        assert "home_id" in sql and "away_id" in sql

    def test_sql_computes_rest_and_3day_workload(self):
        conn = _conn_with_df(_workload_df())
        compute_bullpen_workload(conn, [2024])
        sql = conn.execute.call_args_list[-1].args[0]
        assert "days_rest" in sql
        assert "back_to_back" in sql
        assert "pitches_last_3d" in sql
        assert "LAG(" in sql  # previous-appearance lookup
        assert "INTERVAL 3 DAY" in sql  # 3-day window

    def test_empty_result_returns_empty_frame(self):
        conn = _conn_with_df(pd.DataFrame())
        out = compute_bullpen_workload(conn, [2024])
        assert out.empty

    def test_does_not_write_to_postgres(self):
        # Postgres is attached READ_ONLY — the method must only SELECT, never INSERT.
        conn = _conn_with_df(_workload_df())
        compute_bullpen_workload(conn, [2024])
        sql = conn.execute.call_args_list[-1].args[0]
        assert "INSERT" not in sql.upper()


# ===========================================================================
# 3. The bullpen load — parse / decision / merge / run
# ===========================================================================


#: The away team's active roster: one pitcher who does not pitch in the game.
_AWAY_ARM = 900136
_AWAY_ROSTER = {
    "roster": [
        {"person": {"id": _AWAY_ARM}, "position": {"code": "1"}, "status": {"code": "A"}},
    ]
}


class _Seams:
    """What the stubbed network and DB seams saw."""

    def __init__(self) -> None:
        self.persisted: list[AvailabilityRow] = []
        self.roster_calls: list[tuple[int, str]] = []


@pytest.fixture
def seams(monkeypatch) -> _Seams:
    """The load with the network + DB seams wired for tests."""
    seen = _Seams()

    def _mlb_get(path, params, timeout=None):
        if path == "schedule":
            return _load_roster_schedule()
        if path.endswith("/roster"):
            team_id = int(path.split("/")[1])
            seen.roster_calls.append((team_id, params.get("date", "")))
            if params.get("rosterType") == "active":
                if team_id == 116:
                    return _load_roster("mlb_roster_active_116.json")
                return _AWAY_ROSTER
            return {"roster": []}  # the full-season read adds no injured arm
        raise AssertionError(f"unexpected MLB path {path}")

    def _capture(rows, pg_dsn):
        seen.persisted.extend(rows)

    monkeypatch.setattr(fetch_rosters, "_mlb_get", _mlb_get)
    monkeypatch.setattr(load_bullpen_availability, "_persist", _capture)
    return seen


def _load_roster_schedule() -> dict:
    # Reuse the bettingpros schedule fixture shape: game_pk 746437, home 116, away 136.
    return {
        "dates": [
            {
                "games": [
                    {
                        "gamePk": 746437,
                        "gameDate": "2024-08-15T17:10:00Z",
                        "officialDate": "2024-08-15",
                        "teams": {
                            "home": {"team": {"id": 116, "name": "Detroit Tigers"}},
                            "away": {"team": {"id": 136, "name": "Seattle Mariners"}},
                        },
                    }
                ]
            }
        ]
    }


class TestParseRoster:
    def test_keeps_only_pitchers(self):
        statuses = parse_roster(_load_roster("mlb_roster_active_116.json"))
        # 4 pitchers in the fixture; the 1B (596059) is excluded.
        assert 596059 not in statuses
        assert set(statuses) == {669373, 622663, 643410, 656298}

    def test_active_status_flags(self):
        statuses = parse_roster(_load_roster("mlb_roster_active_116.json"))
        assert statuses[669373].on_active_roster is True
        assert statuses[669373].on_il is False

    def test_il_status_detected(self):
        statuses = parse_roster(_load_roster("mlb_roster_active_116.json"))
        # 656298 has status code 'D60' → injured list, not on the active roster.
        assert statuses[656298].on_il is True
        assert statuses[656298].on_active_roster is False

    def test_empty_payload_is_empty(self):
        assert parse_roster({}) == {}
        assert parse_roster({"roster": []}) == {}

    def test_missing_status_block_treated_as_unavailable(self):
        payload = {
            "roster": [
                {
                    "person": {"id": 1},
                    "position": {"code": "1", "type": "Pitcher"},
                    # no "status" block
                }
            ]
        }
        statuses = parse_roster(payload)
        assert statuses[1].on_active_roster is False
        assert statuses[1].on_il is False

    def test_il_prefix_variants(self):
        for code in ("D10", "D15", "D60", "IL10", "IL60"):
            assert _is_il_status(code) is True
        for code in ("A", "RM", "DES", ""):
            assert _is_il_status(code) is False


class TestDecide:
    def setup_method(self):
        self.active = PitcherStatus(pitcher_id=1, on_active_roster=True, on_il=False)

    def test_il_takes_precedence(self):
        il = PitcherStatus(pitcher_id=1, on_active_roster=False, on_il=True)
        avail, reason = decide(status=il, pitches_last_3d=0, back_to_back=False)
        assert avail is False
        assert reason == "IL"

    def test_off_roster_is_il_reason(self):
        off = PitcherStatus(pitcher_id=1, on_active_roster=False, on_il=False)
        avail, reason = decide(status=off, pitches_last_3d=0, back_to_back=False)
        assert avail is False
        assert reason == "IL"

    def test_none_status_unavailable(self):
        avail, reason = decide(status=None, pitches_last_3d=0, back_to_back=False)
        assert avail is False
        assert reason == "IL"

    def test_back_to_back_blocks_rest(self):
        avail, reason = decide(status=self.active, pitches_last_3d=10, back_to_back=True)
        assert avail is False
        assert reason == "rest"

    def test_heavy_recent_workload_blocks(self):
        avail, reason = decide(
            status=self.active,
            pitches_last_3d=REST_PITCHES_3D + 5,
            back_to_back=False,
        )
        assert avail is False
        assert reason == "recent_use"

    def test_rested_arm_available(self):
        avail, reason = decide(status=self.active, pitches_last_3d=0, back_to_back=False)
        assert avail is True
        assert reason == "active"

    def test_threshold_is_inclusive(self):
        avail, reason = decide(
            status=self.active,
            pitches_last_3d=REST_PITCHES_3D,
            back_to_back=False,
        )
        assert avail is False
        assert reason == "recent_use"

    def test_custom_threshold(self):
        avail, reason = decide(
            status=self.active, pitches_last_3d=25, back_to_back=False, rest_pitches_3d=20
        )
        assert avail is False
        assert reason == "recent_use"


class TestBuildRows:
    def test_merges_workload_and_roster(self):
        roster = {116: parse_roster(_load_roster("mlb_roster_active_116.json"))}
        workload = _workload_df().to_dict("records")
        rows = build_rows(746437, workload, roster)
        by_pid = {r.pitcher_id: r for r in rows}
        # 622663 pitched back-to-back → rest-blocked.
        assert by_pid[622663].available is False
        assert by_pid[622663].reason == "rest"
        # 643410 well-rested + active → available.
        assert by_pid[643410].available is True
        assert by_pid[643410].reason == "active"
        # SIM-433-v2: the FULL roster is emitted, including arms that did NOT pitch.
        # 669373 is active + absent from the workload → available-but-UNUSED (the
        # signal v1 missed entirely).
        assert by_pid[669373].available is True
        assert by_pid[669373].reason == "active"
        # 656298 is on the IL (D60) and did not pitch → unavailable.
        assert by_pid[656298].available is False
        assert by_pid[656298].reason == "IL"
        # All 4 roster pitchers are emitted (v1 emitted only the 2 that pitched).
        assert len(rows) == 4

    def test_arm_absent_from_roster_but_pitched_is_available(self):
        # An arm that pitched in the game (in workload) but missing from the
        # roster fetch is still emitted available (it demonstrably pitched).
        workload = [
            {
                "game_pk": 1,
                "team_id": 999,
                "pitcher_id": 555,
                "days_rest": 3,
                "pitches_last_3d": 0,
                "back_to_back": False,
            }
        ]
        rows = build_rows(1, workload, roster_by_team={})
        assert rows[0].available is True
        assert rows[0].reason == "active"

    def test_il_arm_in_workload_still_marked_il(self):
        # Edge: an arm flagged IL by the roster but present in workload → IL wins.
        roster = {116: parse_roster(_load_roster("mlb_roster_active_116.json"))}
        workload = [
            {
                "game_pk": 746437,
                "team_id": 116,
                "pitcher_id": 656298,  # the D60 arm
                "days_rest": 5,
                "pitches_last_3d": 0,
                "back_to_back": False,
            }
        ]
        rows = build_rows(746437, workload, roster)
        # v2 emits the full roster; find the IL arm by id (IL wins over the workload).
        by_pid = {r.pitcher_id: r for r in rows}
        assert by_pid[656298].available is False
        assert by_pid[656298].reason == "IL"

    def test_nan_days_rest_becomes_none(self):
        workload = [
            {
                "game_pk": 1,
                "team_id": 1,
                "pitcher_id": 1,
                "days_rest": float("nan"),  # first appearance — DuckDB NULL → NaN
                "pitches_last_3d": 0,
                "back_to_back": False,
            }
        ]
        rows = build_rows(1, workload, roster_by_team={})
        assert rows[0].days_rest is None


class TestIngestGame:
    def test_ingest_game_resolves_persists_and_returns_rows(self, seams):
        workload = _workload_df().to_dict("records")
        rows = load_game_availability(746437, workload)
        by_pid = {r.pitcher_id: r for r in rows}
        # v2: the FULL team-116 roster (4 pitchers) — incl. the unused arm 669373 —
        # not just the 2 that pitched, and the away team's one arm.
        assert len(rows) == 5
        assert by_pid[669373].available is True and by_pid[669373].reason == "active"
        # Persisted exactly the rows it returned.
        assert seams.persisted == rows
        # Resolved the roster for team 116 on the game's date.
        assert (116, "2024-08-15") in seams.roster_calls

    def test_ingest_empty_workload_noops(self, seams):
        assert load_game_availability(746437, []) == []
        assert seams.persisted == []

    def test_resolve_game_meta_uses_official_date_not_utc_rollover_date(self, monkeypatch):
        """SIM-536: a West-Coast night game's UTC `gameDate` has already rolled
        into the next day while `officialDate` correctly stays put — the
        roster-lookup date (and the persisted record's game_date) must come
        from `officialDate`, or the wrong day's roster gets fetched."""

        def _rollover_schedule(path, params, timeout=None):
            if path == "schedule":
                return {
                    "dates": [
                        {
                            "games": [
                                {
                                    "gamePk": 999005,
                                    "gameDate": "2026-09-09T01:40:00Z",  # UTC: the 9th
                                    "officialDate": "2026-09-08",  # played: the 8th
                                    "teams": {
                                        "home": {"team": {"id": 135, "name": "San Diego Padres"}},
                                        "away": {
                                            "team": {"id": 120, "name": "Washington Nationals"}
                                        },
                                    },
                                }
                            ]
                        }
                    ]
                }
            raise AssertionError(f"unexpected MLB path {path}")

        monkeypatch.setattr(fetch_rosters, "_mlb_get", _rollover_schedule)
        meta = _resolve_game_meta(999005, {})
        assert meta is not None
        assert meta.date == "2026-09-08"  # NOT "2026-09-09"

    def test_a_made_up_game_reads_the_played_entry(self, monkeypatch):
        """A made-up game lists its postponed entry first. The roster date must
        be the day the game was played, not the rained-out day."""
        teams = {"home": {"team": {"id": 135}}, "away": {"team": {"id": 120}}}
        postponed = {
            "officialDate": "2026-05-01",
            "teams": teams,
            "status": {"codedGameState": "D"},
        }
        played = {"officialDate": "2026-05-02", "teams": teams, "status": {"codedGameState": "F"}}
        monkeypatch.setattr(
            fetch_rosters,
            "_mlb_get",
            lambda path, params, timeout=None: {
                "dates": [{"games": [postponed]}, {"games": [played]}]
            },
        )
        meta = _resolve_game_meta(999006, {})
        assert meta is not None and meta.date == "2026-05-02"

    def test_ingest_unresolvable_game_skipped(self, seams, monkeypatch):
        def _no_game(path, params, timeout=None):
            if path == "schedule":
                return {"dates": []}
            raise AssertionError("should not fetch roster for an unresolved game")

        monkeypatch.setattr(fetch_rosters, "_mlb_get", _no_game)
        workload = _workload_df().to_dict("records")
        assert load_game_availability(746437, workload) == []

    def test_ingest_groups_by_game(self, seams):
        records = _workload_df().to_dict("records")
        counts = load_availability(records)
        # v2: the full team-116 roster (4 pitchers) for the single game, not just
        # the 2 that pitched, and the away team's one arm.
        assert counts == (5, ())
        assert len(seams.persisted) == 5

    def test_ingest_per_game_failure_isolated(self, seams, monkeypatch):
        # Make the per-game load raise for one game; the run must continue.
        def _boom(game_pk, workload, timeline=None, **kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr(load_bullpen_availability, "load_game_availability", _boom)
        records = _workload_df().to_dict("records")
        # The run swallows the per-game error, stores nothing and names the game.
        assert load_availability(records) == (0, (746437,))

    def test_a_game_the_schedule_does_not_know_is_a_failed_game(self, seams, monkeypatch):
        monkeypatch.setattr(
            fetch_rosters, "_mlb_get", lambda path, params, timeout=None: {"dates": []}
        )
        records = _workload_df().to_dict("records")
        assert load_availability(records) == (0, (746437,))

    @pytest.mark.parametrize("roster_type", ["active", "fullSeason"])
    def test_a_failed_roster_read_stores_nothing(self, seams, monkeypatch, roster_type):
        """A part of a staff, once stored, reads as a whole one, and no run loads it again."""
        answer = fetch_rosters._mlb_get

        def _fails(path, params, timeout=None):
            if params.get("rosterType") == roster_type and path.startswith("teams/136/"):
                raise ValueError("bad body")
            return answer(path, params, timeout)

        monkeypatch.setattr(fetch_rosters, "_mlb_get", _fails)
        records = _workload_df().to_dict("records")
        assert load_availability(records) == (0, (746437,))
        assert seams.persisted == []

    def test_an_active_roster_with_no_pitcher_is_a_failed_read(self, monkeypatch):
        monkeypatch.setattr(
            fetch_rosters, "_mlb_get", lambda path, params, timeout=None: {"roster": []}
        )
        with pytest.raises(RuntimeError, match="names no pitcher"):
            fetch_rosters._fetch_team_pitchers(116, "2024-08-15")

    def test_an_outage_stops_the_run(self, monkeypatch):
        tried: list[int] = []

        def _times_out(game_pk, workload, timeline=None, **kwargs):
            tried.append(game_pk)
            raise TimeoutError("timed out")

        monkeypatch.setattr(load_bullpen_availability, "load_game_availability", _times_out)
        records = [{"game_pk": pk, "team_id": 1, "pitcher_id": 1} for pk in range(1, 20)]
        assert load_availability(records) == (0, (1, 2, 3, 4, 5))
        assert tried == [1, 2, 3, 4, 5]


class TestMissingGames:
    """``--missing``: the job's mode."""

    _YESTERDAY = {"team_id": 116, "pitcher_id": 669373, "game_date": "2024-08-14"}

    def test_a_stored_game_is_skipped_and_still_counts_toward_rest(self, seams):
        """The arm threw 40 pitches in the stored game the day before: he reads unavailable."""
        stored_game = {**self._YESTERDAY, "game_pk": 746400, "pitches_in_game": 40}
        records = [stored_game, *_workload_df().to_dict("records")]
        counts = load_availability(records, stored_games={746400})
        assert counts == (5, ())
        assert {r.game_pk for r in seams.persisted} == {746437}
        arm = next(r for r in seams.persisted if r.pitcher_id == 669373)
        assert (arm.available, arm.reason, arm.pitches_last_3d) == (False, "rest", 40)

    def test_a_game_loaded_late_rebuilds_the_stored_games_after_it(self):
        """The June 1 game loads last. Its arms' rest was wrong in the next three days' rows."""

        def game(day: int, *teams: int) -> list[dict]:
            return [{"team_id": t, "game_date": f"2026-06-{day:02d}"} for t in teams]

        by_game = {
            1: game(1, 10, 20),  # loaded late
            2: game(2, 10, 30),  # the next day, one of its teams
            3: game(4, 20, 40),  # three days after, the other team
            4: game(5, 10, 20),  # four days after: outside the rest window
            5: game(2, 50, 60),  # the next day, two other teams
            6: game(1, 10, 20),  # the same day
        }
        stored = {2, 3, 4, 5, 6}
        assert load_bullpen_availability._games_to_load(by_game, stored) == [1, 2, 3]
        assert load_bullpen_availability._games_to_load(by_game, stored | {1}) == []

    @pytest.fixture
    def command(self, monkeypatch):
        """The command with its database reads and its load stubbed; returns what they saw."""
        seen: dict = {"counts": load_bullpen_availability.LoadCounts(3, ())}
        monkeypatch.setenv("BASEBALL_DB_DSN", "postgresql://u@h/d")
        monkeypatch.setattr(
            load_bullpen_availability,
            "_games_with_rows",
            lambda dsn, seasons: seen.update(stored_seasons=seasons) or {7},
        )
        monkeypatch.setattr(
            load_bullpen_availability,
            "_load_workload_records",
            lambda dsn, seasons: seen.update(seasons=seasons) or [],
        )

        def _load(records, **kwargs):
            seen.update(kwargs)
            return seen["counts"]

        monkeypatch.setattr(load_bullpen_availability, "load_availability", _load)
        return seen

    def test_missing_takes_last_season_and_this_one(self, command):
        assert load_bullpen_availability.main(["--missing"]) == 0
        assert command["seasons"] == command["stored_seasons"]
        assert command["seasons"][1] - command["seasons"][0] == 1
        assert command["stored_games"] == {7}

    def test_a_named_season_loads_every_game(self, command):
        assert load_bullpen_availability.main(["--seasons", "2024"]) == 0
        assert command["seasons"] == [2024]
        assert command["stored_games"] == set()

    def test_the_command_needs_a_season_or_missing(self, command):
        with pytest.raises(SystemExit):
            load_bullpen_availability.main([])

    def test_a_failed_game_exits_1(self, command):
        command["counts"] = load_bullpen_availability.LoadCounts(3, (9,))
        assert load_bullpen_availability.main(["--missing"]) == 1


class TestWorkloadConnection:
    def test_the_workload_query_opens_no_duckdb_file(self, monkeypatch):
        """A second DuckDB writer would fight the 08:00 rebuild for the file (SIM-668)."""
        opened: list[tuple] = []
        conn = _conn_with_df(_workload_df())
        monkeypatch.setattr(
            compute_workload.duckdb, "connect", lambda *a, **k: opened.append((a, k)) or conn
        )
        monkeypatch.setattr(compute_workload, "attach_pg", lambda c, dsn: None)
        records = compute_workload._load_workload_records("postgresql://u@h/d", [2024])
        assert opened == [((), {})]
        assert len(records) == 2
        conn.close.assert_called_once_with()

    def test_the_load_imports_nothing_from_the_next_step(self):
        for path in (REPO_ROOT / "ingest" / "bullpens").glob("*.py"):
            assert "profiles" not in re.findall(
                r"^\s*(?:from|import) (\w+)", path.read_text(encoding="utf-8"), re.MULTILINE
            ), path.name


class TestScheduleCache:
    """One schedule read per game."""

    def test_resolve_game_meta_reads_a_game_once(self, monkeypatch):
        """The cache holds each answer, so a second call for the game reads no network."""
        calls: list[str] = []

        def _counted(path, params, timeout=None):
            calls.append(path)
            return _load_roster_schedule()

        monkeypatch.setattr(fetch_rosters, "_mlb_get", _counted)
        cache: dict = {}
        first = _resolve_game_meta(746437, cache)
        assert _resolve_game_meta(746437, cache) is first
        assert calls == ["schedule"]
        assert cache == {746437: first}


class TestAvailabilityRow:
    def test_as_tuple_matches_insert_column_order(self):
        row = AvailabilityRow(
            game_pk=1,
            team_id=2,
            pitcher_id=3,
            available=True,
            reason="active",
            days_rest=4,
            pitches_last_3d=5,
            back_to_back=False,
            is_starter=False,
            source="mlb_api",
        )
        assert row.as_tuple() == (1, 2, 3, True, "active", 4, 5, False, False, "mlb_api")

    def test_persist_without_dsn_raises(self):
        row = AvailabilityRow(
            game_pk=1,
            team_id=2,
            pitcher_id=3,
            available=True,
            reason="active",
            days_rest=4,
            pitches_last_3d=5,
            back_to_back=False,
        )
        with pytest.raises(RuntimeError, match="pg_dsn"):
            _persist([row], None)

    def test_persist_empty_rows_noop(self):
        # Empty list must not require a DSN or touch the DB.
        _persist([], None)  # no raise


class TestIntOrNone:
    """The converter of a workload row's ``days_rest``."""

    def test_none(self):
        assert int_or_none(None) is None

    def test_nan(self):
        assert int_or_none(float("nan")) is None

    def test_float_to_int(self):
        assert int_or_none(3.0) == 3

    def test_garbage(self):
        assert int_or_none("not-a-number") is None


# ===========================================================================
# 4. SIM-433-v2 — full-roster capture + timeline rest for unused arms
# ===========================================================================


class TestRestAsOf:
    def test_no_prior_appearance_is_fully_rested(self):
        from datetime import date

        assert _rest_as_of([], date(2024, 8, 15)) == (None, 0, False)

    def test_back_to_back_from_timeline(self):
        from datetime import date

        # threw yesterday (35 pitches) → days_rest 1, back_to_back, 35 in last 3d.
        tl = [(date(2024, 8, 14), 35)]
        days_rest, p3, b2b = _rest_as_of(tl, date(2024, 8, 15))
        assert (days_rest, p3, b2b) == (1, 35, True)

    def test_three_day_window_excludes_current_and_older(self):
        from datetime import date

        tl = [
            (date(2024, 8, 11), 20),  # 4 days before → excluded
            (date(2024, 8, 13), 15),  # 2 days before → included
            (date(2024, 8, 15), 99),  # the game day → excluded (< game_date only)
        ]
        days_rest, p3, b2b = _rest_as_of(tl, date(2024, 8, 15))
        assert days_rest == 2  # since 08-13
        assert p3 == 15  # only the 08-13 appearance is in the 1..3-day window
        assert b2b is False

    def test_as_date_coerces_str_and_datetime(self):
        from datetime import date, datetime

        assert _as_date("2024-08-15") == date(2024, 8, 15)
        assert _as_date(datetime(2024, 8, 15, 17, 10)) == date(2024, 8, 15)
        assert _as_date(date(2024, 8, 15)) == date(2024, 8, 15)
        assert _as_date(None) is None


class TestV2UnusedArmRest:
    def test_unused_arm_with_recent_workload_is_rest_blocked(self):
        # SIM-433-v2: an arm on the roster that did NOT pitch in this game but threw
        # yesterday must be 'rest'-unavailable (from the timeline), not falsely
        # 'active'. Without the timeline it would look available.
        from datetime import date

        roster = {116: parse_roster(_load_roster("mlb_roster_active_116.json"))}
        # 669373 is active + absent from the workload; give it a back-to-back timeline.
        timeline = {669373: [(date(2024, 8, 14), 30)]}
        rows = build_rows(
            746437,
            workload=[],
            roster_by_team=roster,
            timeline=timeline,
            game_date=date(2024, 8, 15),
        )
        by_pid = {r.pitcher_id: r for r in rows}
        assert by_pid[669373].available is False
        assert by_pid[669373].reason == "rest"
        assert by_pid[669373].back_to_back is True
        # A different active arm with no timeline → fully rested / available.
        assert by_pid[643410].available is True
        assert by_pid[643410].reason == "active"
