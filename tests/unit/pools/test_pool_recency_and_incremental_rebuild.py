"""
test_pool_recency_and_incremental_rebuild.py
===================================
Unit tests for SIM-076 (recency_weight + pool_build_metadata) and
SIM-095 (incremental pool rebuild) helpers.

Covered:
  * recency_weight()         — pure-Python recency formula
  * _recency_weight_sql()    — SQL parity with the Python formula (run in DuckDB)
  * _seasons_needing_rebuild — incremental staleness selection (SIM-095)
  * _record_pool_build       — per-(pool,season) watermark upsert (SIM-076)
  * _seasons_to_build        — the year turn: the rows of the seasons a run does
                               not rebuild take the new reference season's weights
  * DuckDB migration 0004    — adds recency_weight + sim.pool_build_metadata

Run:
    pytest tests/unit/pools/test_pool_recency_and_incremental_rebuild.py -v
"""

from __future__ import annotations

import datetime as dt
import os
import unittest

import duckdb

from pools.choose_seasons import _seasons_needing_rebuild, _seasons_to_build
from pools.record_builds import POOL_BUILDER_VERSION, _record_pool_build
from pools.weight_by_recency import (
    RECENCY_FLOOR,
    _recency_weight_sql,
    _reweight_to_reference,
    recency_weight,
)

MIGRATION_0004 = os.path.join(
    os.path.dirname(__file__),
    "..",
    "..",
    "..",
    "db",
    "migrations",
    "duckdb",
    "0004_sim076_recency_weight.sql",
)


def _conn_with_pg():
    """A DuckDB conn with an attached `pg` catalog emulating pg.raw.pitches."""
    c = duckdb.connect(":memory:")
    c.execute("ATTACH ':memory:' AS pg")
    c.execute("CREATE SCHEMA pg.raw")
    c.execute(
        "CREATE TABLE pg.raw.pitches (season SMALLINT, game_date DATE, data_quality_flag BOOLEAN)"
    )
    c.execute("CREATE SCHEMA sim")
    c.execute(
        "CREATE TABLE sim.pitch_pool (pitch_id BIGINT, season SMALLINT, recency_weight FLOAT)"
    )
    c.execute(
        "CREATE TABLE sim.pool_build_metadata ("
        "pool_name VARCHAR, season SMALLINT, row_count BIGINT, "
        "source_max_game_date DATE, source_row_count BIGINT, "
        "recency_ref_season SMALLINT, "
        "builder_version VARCHAR, built_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, "
        "PRIMARY KEY (pool_name, season))"
    )
    return c


class TestRecencyWeightFormula(unittest.TestCase):
    def test_recent_two_seasons_peak(self):
        self.assertEqual(recency_weight(2025, 2025), 2.0)
        self.assertEqual(recency_weight(2024, 2025), 2.0)

    def test_geometric_decay(self):
        self.assertAlmostEqual(recency_weight(2023, 2025), 1.5, places=6)  # 2*0.75^1
        self.assertAlmostEqual(recency_weight(2022, 2025), 1.125, places=6)  # 2*0.75^2

    def test_floor(self):
        self.assertEqual(recency_weight(2005, 2025), RECENCY_FLOOR)

    def test_monotonic_non_increasing(self):
        ws = [recency_weight(s, 2025) for s in range(2025, 2010, -1)]
        self.assertEqual(ws, sorted(ws, reverse=True))


class TestRecencySqlParity(unittest.TestCase):
    def test_sql_matches_python(self):
        c = duckdb.connect(":memory:")
        c.execute("CREATE TABLE t (season SMALLINT)")
        seasons = list(range(2010, 2026))
        c.executemany("INSERT INTO t VALUES (?)", [[s] for s in seasons])
        ref = 2025
        expr = _recency_weight_sql("season", ref)
        rows = c.execute(f"SELECT season, {expr} AS w FROM t ORDER BY season").fetchall()
        for season, w in rows:
            self.assertAlmostEqual(w, recency_weight(season, ref), places=5)


class TestSeasonsNeedingRebuild(unittest.TestCase):
    def test_skips_fresh_rebuilds_stale_and_missing(self):
        c = _conn_with_pg()
        # source data: 2023 latest game 2023-09-01, 2024 latest 2024-09-15
        c.executemany(
            "INSERT INTO pg.raw.pitches VALUES (?, ?, FALSE)",
            [[2023, dt.date(2023, 9, 1)], [2024, dt.date(2024, 9, 15)]],
        )
        # metadata: 2023 built up to its latest date AND row count (fresh);
        # 2024 built to an older date (stale). SIM-345: source_row_count must
        # match the live source count for a season to count as fresh — 2023 has
        # exactly 1 source row, recorded here as 1. SIM-501a: a fresh season
        # must ALSO carry the running POOL_BUILDER_VERSION.
        c.execute(
            "INSERT INTO sim.pool_build_metadata "
            "(pool_name, season, row_count, source_max_game_date, source_row_count, recency_ref_season, builder_version) "
            f"VALUES ('pitch_pool', 2023, 10, DATE '2023-09-01', 1, 2024, '{POOL_BUILDER_VERSION}'), "
            f"('pitch_pool', 2024, 10, DATE '2024-08-01', 1, 2024, '{POOL_BUILDER_VERSION}')"
        )
        stale = _seasons_needing_rebuild(c, "pitch_pool", [2023, 2024, 2025])
        self.assertNotIn(2023, stale)  # fresh
        self.assertIn(2024, stale)  # source advanced
        self.assertIn(2025, stale)  # never built

    def test_builder_version_change_rebuilds_unchanged_source(self):
        """SIM-501a: a FORMULA change (new POOL_BUILDER_VERSION) makes a season
        stale even when its source watermark and row count are unchanged.
        Without this, the events-derived result_outs fix could never land on
        the default incremental path."""
        c = _conn_with_pg()
        c.executemany(
            "INSERT INTO pg.raw.pitches VALUES (?, ?, FALSE)",
            [[2023, dt.date(2023, 9, 1)]],
        )
        c.execute(
            "INSERT INTO sim.pool_build_metadata "
            "(pool_name, season, row_count, source_max_game_date, source_row_count, recency_ref_season, builder_version) "
            "VALUES ('pitch_pool', 2023, 10, DATE '2023-09-01', 1, 2024, 'sim076.1')"
        )
        stale = _seasons_needing_rebuild(c, "pitch_pool", [2023])
        self.assertIn(2023, stale)  # built by an older builder → rebuild

    def test_missing_metadata_table_rebuilds_all(self):
        c = duckdb.connect(":memory:")  # no sim.pool_build_metadata
        self.assertEqual(_seasons_needing_rebuild(c, "pitch_pool", [2024, 2025]), [2024, 2025])


class TestRecordPoolBuild(unittest.TestCase):
    def test_upserts_watermark_and_counts(self):
        c = _conn_with_pg()
        c.executemany(
            "INSERT INTO pg.raw.pitches VALUES (?, ?, FALSE)",
            [[2024, dt.date(2024, 9, 1)], [2024, dt.date(2024, 9, 30)]],
        )
        c.executemany("INSERT INTO sim.pitch_pool VALUES (?, 2024, 2.0)", [[1], [2], [3]])
        _record_pool_build(c, "pitch_pool", [2024], ref_season=2024)
        row = c.execute(
            "SELECT row_count, source_max_game_date, recency_ref_season, builder_version "
            "FROM sim.pool_build_metadata WHERE pool_name='pitch_pool' AND season=2024"
        ).fetchone()
        self.assertEqual(row[0], 3)  # row_count
        self.assertEqual(row[1], dt.date(2024, 9, 30))  # watermark = max source game_date
        self.assertEqual(row[2], 2024)  # recency ref
        self.assertEqual(row[3], POOL_BUILDER_VERSION)

    def test_idempotent_reupsert(self):
        c = _conn_with_pg()
        c.execute("INSERT INTO pg.raw.pitches VALUES (2024, DATE '2024-09-01', FALSE)")
        c.execute("INSERT INTO sim.pitch_pool VALUES (1, 2024, 2.0)")
        _record_pool_build(c, "pitch_pool", [2024], 2024)
        _record_pool_build(c, "pitch_pool", [2024], 2024)
        n = c.execute(
            "SELECT COUNT(*) FROM sim.pool_build_metadata WHERE pool_name='pitch_pool'"
        ).fetchone()[0]
        self.assertEqual(n, 1)


def _built_under(c, ref: int, seasons=(2023, 2024, 2025, 2026)) -> None:
    """A pitch pool whose seasons were built and recorded under ``ref``; every season fresh."""
    for i, s in enumerate(seasons):
        c.execute("INSERT INTO pg.raw.pitches VALUES (?, ?, FALSE)", [s, dt.date(s, 9, 1)])
        c.executemany(
            "INSERT INTO sim.pitch_pool (pitch_id, season, recency_weight) VALUES (?, ?, ?)",
            [[10 * i + k, s, recency_weight(s, ref)] for k in range(3)],
        )
        _record_pool_build(c, "pitch_pool", [s], ref)


def _weights(c) -> dict[int, set[float]]:
    out: dict[int, set[float]] = {}
    for season, w in c.execute("SELECT season, recency_weight FROM sim.pitch_pool").fetchall():
        out.setdefault(season, set()).add(w)
    return out


def _recorded_refs(c, pool: str = "pitch_pool") -> dict[int, int]:
    rows = c.execute(
        "SELECT season, recency_ref_season FROM sim.pool_build_metadata WHERE pool_name = ?",
        [pool],
    ).fetchall()
    return dict(rows)


class TestYearTurnReweight(unittest.TestCase):
    """The first nightly of a new year moves the reference season; every row follows it."""

    def test_the_first_nightly_of_2027_reweights_every_older_season(self):
        c = _conn_with_pg()
        _built_under(c, 2026)
        plan = _seasons_to_build(c, "pitch_pool", [2027], incremental=True)
        self.assertEqual(plan, ([2027], 2027))
        self.assertEqual(
            _weights(c),
            {s: {recency_weight(s, 2027)} for s in (2023, 2024, 2025, 2026)},
        )
        self.assertEqual(_weights(c)[2025], {1.5})  # 2.0 under 2026
        self.assertEqual(_recorded_refs(c), dict.fromkeys((2023, 2024, 2025, 2026), 2027))

    def test_a_fresh_pool_still_takes_the_new_reference(self):
        # Another pool already moved the reference to 2027. This pool's seasons
        # are all fresh, so the gate skips the build; the weights move anyway.
        c = _conn_with_pg()
        _built_under(c, 2026)
        c.execute(
            "INSERT INTO sim.pool_build_metadata "
            "(pool_name, season, row_count, source_max_game_date, "
            " source_row_count, recency_ref_season, builder_version) "
            "VALUES ('outcome_pool', 2027, 0, NULL, 0, 2027, 'x')"
        )
        self.assertIsNone(_seasons_to_build(c, "pitch_pool", [2026], incremental=True))
        self.assertEqual(_weights(c)[2024], {recency_weight(2024, 2027)})
        self.assertEqual(_recorded_refs(c)[2024], 2027)

    def test_a_season_the_build_rewrites_is_left_to_the_build(self):
        c = _conn_with_pg()
        _built_under(c, 2026)
        c.execute("UPDATE sim.pitch_pool SET recency_weight = 9.0 WHERE season = 2026")
        c.execute("INSERT INTO pg.raw.pitches VALUES (2026, DATE '2026-09-30', FALSE)")  # stale
        plan = _seasons_to_build(c, "pitch_pool", [2026, 2027], incremental=True)
        self.assertEqual(plan, ([2026, 2027], 2027))
        self.assertEqual(_weights(c)[2026], {9.0})  # the build deletes and rewrites it
        self.assertEqual(_weights(c)[2025], {1.5})
        self.assertEqual(_recorded_refs(c)[2026], 2026)  # _record_pool_build writes it

    def test_no_move_changes_nothing(self):
        c = _conn_with_pg()
        _built_under(c, 2026)
        before = _weights(c)
        self.assertEqual(_reweight_to_reference(c, "pitch_pool", 2026, []), 0)  # no row written
        self.assertIsNone(_seasons_to_build(c, "pitch_pool", [2026], incremental=True))
        self.assertEqual(_weights(c), before)
        self.assertEqual(_recorded_refs(c), dict.fromkeys((2023, 2024, 2025, 2026), 2026))

    def test_the_weight_reads_the_build_s_season_expression(self):
        # The pitch pool weighs a row by its game date's year; the rewrite must too.
        c = _conn_with_pg()
        c.execute("ALTER TABLE sim.pitch_pool ADD COLUMN game_date DATE")
        _built_under(c, 2026, seasons=(2025,))
        c.execute("UPDATE sim.pitch_pool SET game_date = DATE '2024-10-01'")
        _seasons_to_build(
            c,
            "pitch_pool",
            [2027],
            incremental=True,
            season_expr="CAST(EXTRACT(year FROM game_date) AS SMALLINT)",
        )
        self.assertEqual(_weights(c)[2025], {recency_weight(2024, 2027)})

    def test_a_full_rebuild_reweights_nothing_it_rebuilds(self):
        c = _conn_with_pg()
        _built_under(c, 2026)
        c.execute("UPDATE sim.pitch_pool SET recency_weight = 9.0")
        plan = _seasons_to_build(c, "pitch_pool", [2023, 2024, 2025, 2026], incremental=False)
        self.assertEqual(plan, ([2023, 2024, 2025, 2026], 2026))
        self.assertEqual(_weights(c), {s: {9.0} for s in (2023, 2024, 2025, 2026)})


class TestTheRealPoolTables(unittest.TestCase):
    """The rewrite binds against every pool's real DDL, and counts what it writes."""

    POOLS = (
        "pitch_pool",
        "outcome_pool",
        "stolen_base_pool",
        "steal_opportunity_pool",
        "advancement_opportunity_pool",
    )

    def _real_ddl(self, table: str) -> str:
        schema = open(
            os.path.join(
                os.path.dirname(__file__), "..", "..", "..", "db", "schemas", "02_duckdb_schema.sql"
            ),
            encoding="utf-8",
        ).read()
        start = schema.index(f"CREATE TABLE IF NOT EXISTS {table} (")
        return schema[start : schema.index("\n);", start) + 3]

    def test_every_pool_table_takes_the_rewrite(self):
        from pools.build_pitch_pool import SEASON_OF_ROW

        c = duckdb.connect(":memory:")
        c.execute("CREATE SCHEMA sim")
        c.execute(self._real_ddl("sim.pool_build_metadata"))
        for pool in self.POOLS:
            c.execute(self._real_ddl(f"sim.{pool}"))
            expr = SEASON_OF_ROW if pool == "pitch_pool" else "season"
            self.assertEqual(_reweight_to_reference(c, pool, 2027, [2027], expr), 0, pool)


class TestThePitchPoolSeasonExpression(unittest.TestCase):
    def test_the_builder_and_the_rewrite_share_one_expression(self):
        from unittest import mock

        import pools.build_pitch_pool as bpp

        comp = bpp.PitchPoolMixin.__new__(bpp.PitchPoolMixin)
        comp._conn = object()
        with mock.patch.object(bpp, "_seasons_to_build", return_value=None) as gate:
            comp._build_pitch_pool([2027], incremental=True)
        gate.assert_called_once_with(
            comp._conn, "pitch_pool", [2027], True, season_expr=bpp.SEASON_OF_ROW
        )
        self.assertEqual(bpp.SEASON_OF_ROW, "CAST(EXTRACT(year FROM game_date) AS SMALLINT)")


class TestMigration0004(unittest.TestCase):
    def test_migration_adds_column_and_table(self):
        c = duckdb.connect(":memory:")
        c.execute("CREATE SCHEMA sim")
        for tbl in ("pitch_pool", "outcome_pool", "stolen_base_pool"):
            c.execute(f"CREATE TABLE sim.{tbl} (pitch_id BIGINT, season SMALLINT)")
        c.execute(
            "CREATE TABLE migration_history (migration_id VARCHAR PRIMARY KEY, description VARCHAR)"
        )
        sql = open(MIGRATION_0004, encoding="utf-8").read()
        for stmt in sql.split(";"):
            s = stmt.strip()
            if s:
                c.execute(s)
        cols = [r[1] for r in c.execute("PRAGMA table_info('sim.pitch_pool')").fetchall()]
        self.assertIn("recency_weight", cols)
        # pool_build_metadata created
        self.assertEqual(
            c.execute(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema='sim' AND table_name='pool_build_metadata'"
            ).fetchone()[0],
            1,
        )
        self.assertEqual(
            c.execute(
                "SELECT COUNT(*) FROM migration_history WHERE migration_id='0004'"
            ).fetchone()[0],
            1,
        )


if __name__ == "__main__":
    unittest.main()
