"""SIM-661: each pool's season delete and insert run in one transaction.

A pool build deletes the seasons it rebuilds and inserts them again. Before SIM-661 the two
statements committed apart, so a failed insert left the seasons empty until the next night.
``replace_pool_rows`` runs both in one transaction. These tests make the insert fail and read
the old rows back, through the helper and through two real builders.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from pools.build_ibb_rates import build_ibb_rates
from pools.build_pitch_pool import build_pitch_pool
from pools.replace_pool_rows import replace_pool_rows

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_SQL = (REPO_ROOT / "db" / "schemas" / "02_duckdb_schema.sql").read_text(encoding="utf-8")

#: DuckDB before 1.2 refuses a DELETE and an INSERT of the same primary key in one
#: transaction. The container runs 1.5; the host may run 1.1.
SAME_KEY_IN_ONE_TRANSACTION = tuple(int(p) for p in duckdb.__version__.split(".")[:2]) >= (1, 2)


def _real_ddl(table: str) -> str:
    start = SCHEMA_SQL.index(f"CREATE TABLE IF NOT EXISTS {table} (")
    end = SCHEMA_SQL.index("\n);", start)
    return SCHEMA_SQL[start : end + 3]


def _pool() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect(":memory:")
    c.execute("CREATE SCHEMA sim")
    c.execute("CREATE TABLE sim.p (pitch_id BIGINT, season SMALLINT, v INTEGER)")
    c.execute("INSERT INTO sim.p VALUES (1, 2025, 10), (2, 2026, 20), (3, 2026, 30)")
    return c


def _rows(c) -> list[tuple]:
    return c.execute("SELECT * FROM sim.p ORDER BY pitch_id").fetchall()


class TestReplacePoolRows:
    def test_the_seasons_are_replaced(self):
        c = _pool()
        replace_pool_rows(c, "p", "INSERT INTO sim.p VALUES (4, 2026, 40)", [2026])
        assert _rows(c) == [(1, 2025, 10), (4, 2026, 40)]

    def test_a_failed_insert_leaves_the_old_rows(self):
        c = _pool()
        with pytest.raises(duckdb.Error):
            replace_pool_rows(c, "p", "INSERT INTO sim.p SELECT no_such_column FROM sim.p", [2026])
        assert _rows(c) == [(1, 2025, 10), (2, 2026, 20), (3, 2026, 30)]
        # The connection is usable: no transaction is left open.
        c.execute("BEGIN TRANSACTION")
        c.execute("ROLLBACK")

    def test_an_error_raised_mid_insert_leaves_the_old_rows(self):
        c = _pool()
        insert = "INSERT INTO sim.p SELECT 9, 2026, CAST(error('boom') AS INTEGER)"
        with pytest.raises(duckdb.Error, match="boom"):
            replace_pool_rows(c, "p", insert, [2026])
        assert _rows(c) == [(1, 2025, 10), (2, 2026, 20), (3, 2026, 30)]

    def test_no_seasons_replaces_every_row(self):
        c = _pool()
        replace_pool_rows(c, "p", "INSERT INTO sim.p VALUES (5, 2024, 50)")
        assert _rows(c) == [(5, 2024, 50)]

    def test_inside_the_callers_transaction_it_opens_none(self):
        c = _pool()
        c.execute("BEGIN TRANSACTION")
        replace_pool_rows(
            c, "p", "INSERT INTO sim.p VALUES (4, 2026, 40)", [2026], own_transaction=False
        )
        c.execute("ROLLBACK")
        assert _rows(c) == [(1, 2025, 10), (2, 2026, 20), (3, 2026, 30)]

    def test_with_its_own_transaction_inside_another_it_fails_before_deleting(self):
        c = _pool()
        c.execute("BEGIN TRANSACTION")
        with pytest.raises(duckdb.Error):
            replace_pool_rows(c, "p", "INSERT INTO sim.p VALUES (4, 2026, 40)", [2026])
        c.execute("ROLLBACK")
        assert _rows(c) == [(1, 2025, 10), (2, 2026, 20), (3, 2026, 30)]

    @pytest.mark.skipif(not SAME_KEY_IN_ONE_TRANSACTION, reason="DuckDB < 1.2 refuses the same key")
    def test_the_same_keys_go_back_in_one_transaction(self):
        c = duckdb.connect(":memory:")
        c.execute("CREATE SCHEMA sim")
        c.execute("CREATE TABLE sim.p (pitch_id BIGINT PRIMARY KEY, season SMALLINT, v INTEGER)")
        c.execute("INSERT INTO sim.p VALUES (1, 2025, 10), (2, 2026, 20)")
        replace_pool_rows(c, "p", "INSERT INTO sim.p VALUES (2, 2026, 21)", [2026])
        assert _rows(c) == [(1, 2025, 10), (2, 2026, 21)]


def _ibb_conn() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect(":memory:")
    c.execute("ATTACH ':memory:' AS pg")
    c.execute("CREATE SCHEMA pg.raw")
    c.execute(
        "CREATE TABLE pg.raw.pitches (game_pk INTEGER, at_bat_number INTEGER, "
        "pitch_number INTEGER, season SMALLINT, data_quality_flag BOOLEAN, on_1b INTEGER, "
        "on_2b INTEGER, on_3b INTEGER, outs SMALLINT, inning SMALLINT, bat_score SMALLINT, "
        "fld_score SMALLINT)"
    )
    c.execute(
        "CREATE TABLE pg.raw.play_events (game_pk INTEGER, at_bat_number INTEGER, "
        "season SMALLINT, event_type VARCHAR, runners_state SMALLINT, outs_before SMALLINT, "
        "inning SMALLINT, bat_score SMALLINT, fld_score SMALLINT)"
    )
    c.execute("CREATE SCHEMA sim")
    c.execute(_real_ddl("sim.ibb_rates"))
    c.execute("CREATE TABLE sim.pitch_pool (season SMALLINT)")
    c.execute("INSERT INTO sim.pitch_pool VALUES (2025)")
    return c


class TestTheBuildersKeepTheOldRows:
    def test_a_failed_intentional_walk_insert_keeps_the_old_rates(self):
        c = _ibb_conn()
        c.execute("INSERT INTO sim.ibb_rates VALUES (2, 0, TRUE, TRUE, 40, 4)")
        before = c.execute("SELECT * FROM sim.ibb_rates").fetchall()
        # The insert reads a column the source no longer has: it fails after the delete.
        c.execute("ALTER TABLE pg.raw.play_events DROP COLUMN outs_before")
        with pytest.raises(duckdb.Error):
            build_ibb_rates(c)
        assert c.execute("SELECT * FROM sim.ibb_rates").fetchall() == before

    def test_a_failed_pitch_pool_insert_keeps_the_seasons_rows(self):
        c = duckdb.connect(":memory:")
        c.execute("ATTACH ':memory:' AS pg")
        c.execute("CREATE SCHEMA pg.raw")
        # A source with too few columns: the pitch pool's INSERT cannot bind.
        c.execute(
            "CREATE TABLE pg.raw.pitches (season SMALLINT, game_date DATE, data_quality_flag BOOLEAN)"
        )
        c.execute("INSERT INTO pg.raw.pitches VALUES (2026, DATE '2026-06-01', FALSE)")
        c.execute("CREATE SCHEMA sim")
        c.execute(_real_ddl("sim.pitch_pool"))
        for pitch in (1, 2):
            c.execute(
                "INSERT INTO sim.pitch_pool (pitch_id, game_pk, at_bat_number, pitch_number, "
                "game_date, season, pitcher_id, p_throws, batter_id, stand, count_balls, "
                "count_strikes, outs, runners_state, inning, score_diff, outcome_type, "
                "recency_weight) VALUES (?, 1, 1, ?, DATE '2026-06-01', 2026, 7, 'R', 8, 'L', "
                "0, 0, 0, 0, 1, 0, 'ball', 2.0)",
                [pitch, pitch],
            )
        with pytest.raises(duckdb.Error):
            build_pitch_pool(c, [2026], incremental=False)
        assert c.execute("SELECT pitch_id, season FROM sim.pitch_pool ORDER BY 1").fetchall() == [
            (1, 2026),
            (2, 2026),
        ]
