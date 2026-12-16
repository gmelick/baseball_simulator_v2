"""The live service and the game loader share one copy of four steps (SIM-647 part 6).

- the address of a game's feed (``game_feed_url``);
- the rule that turns the league's status into ``raw.games.status`` (``_map_game_status``);
- the ``raw.games`` statement (one insert, two conflict rules);
- the ``raw.players`` row and its upsert (``player_row``, ``PLAYER_UPSERT_SQL_*``).
"""

from __future__ import annotations

import asyncio
import re
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from ingest.games import write_parent_rows as wpr
from ingest.games.parse_game_details import _map_game_status
from ingest.lineups import load_posted_lineups as lineups
from ingest.mlb.client import GAME_FEED_URL, game_feed_url

PERSON = {
    "id": 700001,
    "fullName": "Pat Rookie",
    "firstName": "Pat",
    "lastName": "Rookie",
    "birthDate": "2001-04-05",
    "mlbDebutDate": "2026-06-01",
    "batSide": {"code": "L"},
    "pitchHand": {"code": "R"},
    "primaryPosition": {"abbreviation": "SS"},
    "height": "6' 1\"",
    "weight": 190,
}


# ---------------------------------------------------------------------------
# The feed's address
# ---------------------------------------------------------------------------


def test_the_feed_address_with_and_without_the_fielders() -> None:
    assert game_feed_url(823570) == GAME_FEED_URL.format(game_pk=823570)
    assert game_feed_url(823570, alignment=True) == (
        "https://statsapi.mlb.com/api/v1.1/game/823570/feed/live?hydrate=alignment"
    )


# ---------------------------------------------------------------------------
# The status rule, on a schedule entry and on a feed
# ---------------------------------------------------------------------------


def test_a_postponed_entry_reads_postponed_not_final() -> None:
    # The league marks a postponed game Final in the abstract state, D in the coded one
    # (the recorded schedule entries of games 776691 and 824840).
    entry = {"status": {"abstractGameState": "Final", "codedGameState": "D"}}
    assert _map_game_status(entry) == "Postponed"
    assert _map_game_status({"status": {"abstractGameState": "Live", "codedGameState": "T"}}) == (
        "Suspended"
    )
    assert _map_game_status({"status": {"abstractGameState": "Final", "codedGameState": "C"}}) == (
        "Cancelled"
    )
    assert _map_game_status({"status": {"abstractGameState": "Live", "codedGameState": "P"}}) == (
        "Live"
    )
    assert _map_game_status({}) == "Preview"


class _Db:
    """An asyncpg pool stand-in that records each statement."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    async def execute(self, sql: str, *args: Any) -> str:
        self.calls.append((sql, args))
        return "INSERT 0 1"

    async def fetchval(self, sql: str, *args: Any) -> Any:
        return False  # no schedule columns: the schedule-field write stops there


def test_the_live_game_row_uses_the_status_rule_and_the_shared_statement() -> None:
    db = _Db()
    entry = {
        "gamePk": 776691,
        "officialDate": "2025-08-19",
        "season": "2025",
        "gameType": "R",
        "status": {"abstractGameState": "Final", "codedGameState": "D"},
        "venue": {"id": 2602},
        "teams": {"home": {"team": {"id": 113}}, "away": {"team": {"id": 120}}},
    }
    asyncio.run(wpr.write_live_game_row(db, entry, wpr.ScheduleColumns(exist=False)))
    sql, args = db.calls[0]
    assert sql == wpr.LIVE_GAME_ROW_SQL_ASYNCPG
    assert len(args) == 25
    assert args[:8] == (776691, 2025, date(2025, 8, 19), "R", "Postponed", 2602, 113, 120)
    assert args[8:] == (None,) * 17


def test_one_insert_two_conflict_rules() -> None:
    def columns(sql: str) -> list[str]:
        head = sql[sql.index("INSERT INTO raw.games (") : sql.index(") VALUES (")]
        return [c.strip() for c in head.split("(", 1)[1].replace("\n", " ").split(",") if c.strip()]

    assert columns(wpr.GAME_ROW_SQL_PSYCOPG2) == columns(wpr.LIVE_GAME_ROW_SQL_ASYNCPG)
    assert len(columns(wpr.GAME_ROW_SQL_PSYCOPG2)) == 25
    assert wpr.GAME_ROW_SQL_PSYCOPG2.count("%s") == 25
    assert re.findall(r"\$(\d+)", wpr.LIVE_GAME_ROW_SQL_ASYNCPG) == [str(i) for i in range(1, 26)]
    live_clause = wpr.LIVE_GAME_ROW_SQL_ASYNCPG.split("ON CONFLICT (game_pk) DO UPDATE SET")[1]
    assert re.findall(r"^\s*(\w+)\s*=", live_clause, re.M) == ["status", "updated_at"]
    loader_clause = wpr.GAME_ROW_SQL_PSYCOPG2.split("ON CONFLICT (game_pk) DO UPDATE SET")[1]
    assert "game_date          = EXCLUDED.game_date" in loader_clause


# ---------------------------------------------------------------------------
# The player row
# ---------------------------------------------------------------------------


def test_the_player_row_takes_the_primary_position_and_dates() -> None:
    row = wpr.player_row(700001, PERSON)
    assert row == (
        700001,
        "Pat Rookie",
        "Pat",
        "Rookie",
        date(2001, 4, 5),
        "L",
        "R",
        "SS",
        73,
        190,
        date(2026, 6, 1),
    )


def test_no_hand_no_row_and_bad_dates_read_none() -> None:
    assert wpr.player_row(1, {**PERSON, "batSide": {}}) is None
    assert wpr.player_row(1, {**PERSON, "pitchHand": None}) is None
    row = wpr.player_row(1, {**PERSON, "birthDate": "not a date", "mlbDebutDate": None})
    assert row is not None and row[4] is None and row[10] is None
    bare = wpr.player_row(1, {"batSide": {"code": "R"}, "pitchHand": {"code": "R"}})
    assert bare == (1, "", "", "", None, "R", "R", "UT", None, None, None)


def test_the_two_upserts_are_one_statement() -> None:
    a = re.sub(r"%s", "?", wpr.PLAYER_UPSERT_SQL_PSYCOPG2)
    b = re.sub(r"\$\d+", "?", wpr.PLAYER_UPSERT_SQL_ASYNCPG)
    assert a == b
    assert "ON CONFLICT (player_id) DO UPDATE SET" in a


def test_the_loader_writes_the_primary_position_not_the_box_position(monkeypatch) -> None:
    sent: list[list[tuple]] = []

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Conn:
        def cursor(self):
            return _Cur()

        def commit(self):
            pass

        def rollback(self):
            pass

    @__import__("contextlib").contextmanager
    def _get_conn(db):
        yield _Conn()

    monkeypatch.setattr(wpr, "get_conn", _get_conn)
    monkeypatch.setattr(
        wpr.psycopg2.extras, "execute_batch", lambda cur, sql, rows: sent.append((sql, rows))
    )
    feed = {
        "gameData": {"players": {"ID700001": PERSON}},
        "liveData": {
            "boxscore": {
                "teams": {
                    "home": {
                        "players": {
                            "ID700001": {
                                "person": {"id": 700001},
                                "position": {"abbreviation": "LF"},
                            }
                        }
                    },
                    "away": {"players": {}},
                }
            }
        },
    }
    wpr.ensure_players(object(), feed)
    ((sql, rows),) = sent
    assert sql == wpr.PLAYER_UPSERT_SQL_PSYCOPG2
    assert rows[0][7] == "SS"  # the box said LF: the position he ended the game at


def test_the_live_lineup_load_adds_a_new_player_with_date_values() -> None:
    executed: list[tuple[str, tuple]] = []

    class _Conn:
        async def fetch(self, sql, *args):
            return []  # nobody is known

        async def execute(self, sql, *args):
            executed.append((sql, args))

    class _Pool:
        @asynccontextmanager
        async def acquire(self):
            yield _Conn()

    async def get_json(url: str) -> Any:
        assert url.endswith("/people/700001")
        return {"people": [PERSON]}

    asyncio.run(lineups._ensure_players(_Pool(), get_json, {700001}))
    ((sql, args),) = executed
    assert sql == wpr.PLAYER_UPSERT_SQL_ASYNCPG
    assert args == wpr.player_row(700001, PERSON)
    assert isinstance(args[4], date) and isinstance(args[10], date)
