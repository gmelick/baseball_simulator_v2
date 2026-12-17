"""
Integration test: the Alembic schema migrations
===============================================
Verifies that ``alembic upgrade head`` produces the complete production schema
in a fresh PostgreSQL 15 database.

What it checks:
  - The raw.* and sim.* base tables match the canonical set exactly.
  - The unique partial index the lineup_state upsert needs exists.
  - Alembic's ``alembic_version`` table records the head revision.

The table lists below are the *canonical* set produced by the migration chain
in ``db/migrations/versions/`` and are asserted for exact equality, so the test
guards drift in both directions: a table silently dropped by a migration fails,
and a table added without updating this list fails too (update the list in the
same commit as the migration that adds it).

Note that ``sim.live_games`` is a VIEW, not a base table, so it is deliberately
absent from ``_SIM_TABLES`` — the queries below filter on
``table_type = 'BASE TABLE'``.

Two tests also read the CHECK constraints that migrations 0022 and 0024 widen
(the fifteen prop markets and the fifteen game markets).  They compare the
applied constraint to the vocabulary in ``betting/markets.py``.

These tests run against the session-scoped testcontainers PostgreSQL instance
spun up in conftest.py — migrations are applied once per session before any
test in this suite runs.

Run:
    pytest tests/integration/test_schema_migrations.py -v -m integration
"""

import re
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from betting.load_odds_to_db import _odds_hash, _prop_odds_hash
from betting.markets import GAME_MARKET_TYPES, PROP_STATS
from ingest.savant.board_registry import BOARDS
from ingest.savant.write_savant_rows import (
    PITCH_TRACKING_UPSERT_SQL,
    SPRINT_SPEED_UPSERT_SQL,
    upsert_sql,
)
from tests.integration.conftest import assert_table_exists

pytestmark = pytest.mark.integration


_REPO_ROOT = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------------------
# Expected tables — the canonical set after `alembic upgrade head`
# Each entry is annotated with the migration that creates it.
# ---------------------------------------------------------------------------

_RAW_TABLES = {
    "venues",  # 0001
    "teams",  # 0001
    "players",  # 0001
    "managers",  # 0001
    "games",  # 0001
    "game_lineups",  # 0001
    "sprint_speed",  # 0001
    "pitches",  # 0001 — the pitch-level Statcast table
    "etl_data_freshness",  # 0003
    "game_odds",  # 0003
    "prop_odds",  # 0003, renamed column in 0004
    "pipeline_run_log",  # 0003
    "etl_errors",  # 0011
    "game_bullpen_availability",  # 0015
    "etl_game_ingest",  # 0017
    "play_events",  # 0018 — non-pitch play events
    "savant_bat_tracking",  # 0019 — asof_date + PK rebuilt in 0021
    "savant_swing_path",  # 0019 — asof_date + PK rebuilt in 0021
    "savant_batting_stance",  # 0019 — asof_date + PK rebuilt in 0020
    "savant_arm_strength",  # 0019
    "savant_baserunning",  # 0019
    "savant_poptime",  # 0019
    "savant_catcher_throwing",  # 0019
    "savant_first_base_receiving",  # 0019
    "savant_pitch_tracking",  # 0020 — per-pitch batter measurements
    "game_player_stats",  # 0023 — the official per-player box score
    "game_bullpen",  # 0025 — the MLB box's per-game bullpen listing
    "savant_basestealing",  # 0026
    "savant_pitcher_running_game",  # 0026
    "savant_outs_above_average",  # 0027
    "savant_outfield_jump",  # 0027
    "game_odds_archive",  # 0028 — the retired consensus game-odds rows
    "prop_odds_archive",  # 0028 — the retired consensus prop-odds rows
}

_SIM_TABLES = {
    "lineup_state",  # 0001 (unique partial index in 0002)
    "sim_runs",  # 0014
}

#: Views are tracked separately — information_schema.tables lists them too, so
#: the base-table assertions must filter them out to stay meaningful.
_SIM_VIEWS = {"live_games"}  # 0001


def _check_values(conn: sa.Connection, table: str, constraint: str) -> set[str]:
    """Return the quoted values of the applied CHECK ``constraint`` on ``raw.table``.

    Postgres renders an ``IN`` list as ``= ANY (ARRAY['a'::character varying, ...])``.
    The quoted strings are the vocabulary the database enforces today.
    """
    row = conn.execute(
        text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = :c AND conrelid = CAST(:t AS regclass)"
        ),
        {"c": constraint, "t": f"raw.{table}"},
    ).fetchone()
    assert row is not None, f"CHECK constraint {constraint} is missing on raw.{table}"
    return set(re.findall(r"'([^']+)'", row[0]))


def _base_tables(conn: sa.Connection, schema: str) -> set[str]:
    rows = conn.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = :s AND table_type = 'BASE TABLE'"
        ),
        {"s": schema},
    ).fetchall()
    return {r[0] for r in rows}


class TestSchemaMigrations:
    """All Alembic migrations apply cleanly to a fresh database."""

    def test_raw_schema_tables_exist(self, pg_connection: sa.Connection) -> None:
        """The raw.* base tables must match the canonical set exactly."""
        for table in sorted(_RAW_TABLES):
            assert_table_exists(pg_connection, "raw", table)

        found = _base_tables(pg_connection, "raw")
        assert found == _RAW_TABLES, (
            f"raw.* schema drift — missing: {sorted(_RAW_TABLES - found)}, "
            f"unexpected: {sorted(found - _RAW_TABLES)}. "
            "If a migration intentionally added or removed a table, update "
            "_RAW_TABLES in this file in the same commit."
        )

    def test_sim_schema_tables_exist(self, pg_connection: sa.Connection) -> None:
        """The sim.* base tables must match the canonical set exactly."""
        for table in sorted(_SIM_TABLES):
            assert_table_exists(pg_connection, "sim", table)

        found = _base_tables(pg_connection, "sim")
        assert found == _SIM_TABLES, (
            f"sim.* schema drift — missing: {sorted(_SIM_TABLES - found)}, "
            f"unexpected: {sorted(found - _SIM_TABLES)}. "
            "If a migration intentionally added or removed a table, update "
            "_SIM_TABLES in this file in the same commit."
        )

        # sim.live_games is a view over raw.games + sim.lineup_state; it is not a
        # base table but the API's live-slate read path depends on it existing.
        view_rows = pg_connection.execute(
            text("SELECT table_name FROM information_schema.views WHERE table_schema = 'sim'")
        ).fetchall()
        assert {r[0] for r in view_rows} == _SIM_VIEWS

    def test_alembic_version_is_head(self, pg_connection: sa.Connection) -> None:
        """alembic_version must record the head revision of the migration chain.

        The expected head is read from ``db/migrations/versions/`` via Alembic's
        own ScriptDirectory rather than hard-coded, so this test keeps passing as
        migrations are added — but still fails if the container was migrated to
        something other than head (a broken or branched chain).
        """
        row = pg_connection.execute(text("SELECT version_num FROM alembic_version")).fetchone()
        assert row is not None, "alembic_version table is empty — did migrations run?"

        expected_head = ScriptDirectory.from_config(
            Config(str(_REPO_ROOT / "alembic.ini"))
        ).get_current_head()
        assert row[0] == expected_head, (
            f"Database is at revision '{row[0]}' but the migration chain head is "
            f"'{expected_head}' — `alembic upgrade head` did not fully apply."
        )

    def test_sim082_unique_partial_index_exists(self, pg_connection: sa.Connection) -> None:
        """The unique partial index on sim.lineup_state must exist.

        Without this index, ON CONFLICT (game_pk) WHERE is_live_game=TRUE silently
        fails or raises an error.  This test is the e2e verification for migration 0002.
        """
        row = pg_connection.execute(
            text("""
                SELECT 1
                FROM   pg_indexes
                WHERE  schemaname = 'sim'
                AND    tablename  = 'lineup_state'
                AND    indexname  = 'idx_lineup_state_live_game'
            """)
        ).fetchone()
        assert row is not None, (
            "idx_lineup_state_live_game not found on sim.lineup_state.  "
            "Migration 0002 (SIM-082) may not have been applied."
        )

    def test_sim083_game_odds_has_clv_columns(self, pg_connection: sa.Connection) -> None:
        """raw.game_odds must have the four CLV-related columns.

        These columns (book, line_type, market_type, is_sharp_book) are required
        to compute Closing Line Value.  Their absence would silently corrupt all
        betting analytics.
        """
        rows = pg_connection.execute(
            text("""
                SELECT column_name
                FROM   information_schema.columns
                WHERE  table_schema = 'raw'
                AND    table_name   = 'game_odds'
                AND    column_name  IN ('book','line_type','market_type','is_sharp_book')
                ORDER  BY column_name
            """)
        ).fetchall()
        found = {r[0] for r in rows}
        expected = {"book", "line_type", "market_type", "is_sharp_book"}
        missing = expected - found
        assert not missing, (
            f"raw.game_odds is missing CLV columns: {missing}. "
            "Migrations 0003 (SIM-083 / SIM-133) may not have been applied."
        )

    # -- migration 0017 -----------------------------------------------------
    #
    # The exact-set table guard above sees only the new TABLE of migration 0017.
    # The tests below cover the column, index and constraint changes in the same
    # migration, because a column-level drift passes the table guard.

    def test_sim441_etl_game_ingest_records_terminal_outcomes(
        self, pg_connection: sa.Connection
    ) -> None:
        """0017: raw.etl_game_ingest must accept exactly the three outcomes.

        This table is what lets the loader tell "never loaded" apart from "loaded
        and legitimately produced zero pitches" — the distinction that stops a
        cancelled game being re-fetched every night forever. A widened or missing
        CHECK would let a typo'd outcome through and silently break that.
        """
        trans = pg_connection.begin_nested()
        try:
            for i, outcome in enumerate(("loaded", "empty", "failed")):
                pg_connection.execute(
                    text(
                        "INSERT INTO raw.etl_game_ingest (game_pk, season, outcome) "
                        "VALUES (:pk, 2024, :o)"
                    ),
                    {"pk": -1000 - i, "o": outcome},
                )
            with pytest.raises(sa.exc.IntegrityError):
                pg_connection.execute(
                    text(
                        "INSERT INTO raw.etl_game_ingest (game_pk, season, outcome) "
                        "VALUES (-1099, 2024, 'partially_loaded')"
                    )
                )
        finally:
            trans.rollback()

    def test_sim441_pitches_has_fielding_overflow_flag(self, pg_connection: sa.Connection) -> None:
        """0017: raw.pitches.field_assist_6_plus marks pitches whose fielding
        credits overflowed the fixed assist/putout slots. Without it, a
        multi-runner rundown looks identical to a clean play."""
        row = pg_connection.execute(
            text("""
                SELECT is_nullable, column_default
                FROM   information_schema.columns
                WHERE  table_schema = 'raw' AND table_name = 'pitches'
                AND    column_name  = 'field_assist_6_plus'
            """)
        ).fetchone()
        assert row is not None, "raw.pitches.field_assist_6_plus is missing (migration 0017)"
        is_nullable, default = row
        assert is_nullable == "NO", "the flag must be NOT NULL — NULL is not 'no overflow'"
        assert default is not None and "false" in default.lower()

    def test_sim441_players_active_column_is_gone(self, pg_connection: sa.Connection) -> None:
        """raw.players.active must not exist (migration 0017 drops it). Nothing
        writes or reads it, and a column that always says TRUE invites trust."""
        row = pg_connection.execute(
            text("""
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'raw' AND table_name = 'players' AND column_name = 'active'
            """)
        ).fetchone()
        assert row is None, "raw.players.active should have been dropped by migration 0017"

        idx = pg_connection.execute(
            text(
                "SELECT 1 FROM pg_indexes WHERE schemaname='raw' AND indexname='idx_players_active'"
            )
        ).fetchone()
        assert idx is None, "idx_players_active should have been dropped with its column"

    def test_sim441_etl_errors_natural_key_rejects_duplicates(
        self, pg_connection: sa.Connection
    ) -> None:
        """0017: the error ledger must be idempotent.

        Without the natural key, re-running a game appends a fresh copy of every
        error it hits, so the ledger inflates on each retry and cannot be
        counted. Asserted BEHAVIOURALLY — a catalogue check would pass on a
        non-unique index.
        """
        trans = pg_connection.begin_nested()
        try:
            # error_messages is a TEXT[] — one row can carry several messages for
            # the same pitch, which is precisely why the natural key excludes it.
            insert = text(
                "INSERT INTO raw.etl_errors "
                "(game_pk, at_bat_number, pitch_number, error_type, error_messages) "
                "VALUES (-1001, 1, 1, 'HARD', :m)"
            )
            pg_connection.execute(insert, {"m": ["first"]})
            with pytest.raises(sa.exc.IntegrityError):
                pg_connection.execute(insert, {"m": ["different message, same natural key"]})
        finally:
            trans.rollback()

    def test_manager_ids_are_nullable(self, pg_connection: sa.Connection) -> None:
        """raw.pitches.{home,away}_manager_id must accept NULL.

        The loader leaves the manager NULL when the feed has none. It does not
        guess ``coaches[0]``, which is whoever the API happens to list first.
        NOT NULL here would force that guess.

        ⚠ This is an INVARIANT, not migration-0017 coverage. 0017 contains
        ``ALTER COLUMN ... DROP NOT NULL`` for both columns, but they were already
        nullable at 0015, so those two statements are no-ops — verified by
        migrating a throwaway database to 0015/0016/head and diffing
        ``is_nullable`` (YES at every revision). Do not cite this test as evidence
        that 0017 applied; the four tests above are.
        """
        rows = pg_connection.execute(
            text("""
                SELECT column_name, is_nullable
                FROM   information_schema.columns
                WHERE  table_schema = 'raw' AND table_name = 'pitches'
                AND    column_name IN ('home_manager_id', 'away_manager_id')
                ORDER  BY column_name
            """)
        ).fetchall()
        assert len(rows) == 2, "manager id columns missing from raw.pitches"
        for column_name, is_nullable in rows:
            assert is_nullable == "YES", (
                f"raw.pitches.{column_name} is still NOT NULL — migration 0017 did not apply"
            )

    # -- migrations 0022 + 0024 (the fifteen-market odds vocabulary, SIM-421) --
    #
    # The unit tests that pin these two CHECK constraints read the migration
    # file's TEXT.  A constraint that fails to apply, or drifts from the code's
    # vocabulary, passes them.  The two tests below read the constraint the
    # database enforces.  They compare it to the one source of the vocabulary,
    # ``betting/markets.py``.

    def test_sim421_prop_odds_check_matches_the_code_vocabulary(
        self, pg_connection: sa.Connection
    ) -> None:
        """0022: raw.prop_odds accepts exactly the fifteen prop markets the code prices.

        A narrower constraint rejects a priced market at load time. A wider one
        lets a typo'd market into the table, where no pricer reads it.
        """
        found = _check_values(pg_connection, "prop_odds", "ck_prop_odds_prop_stat")
        assert found == set(PROP_STATS), (
            f"raw.prop_odds.prop_stat CHECK drift — missing: {sorted(set(PROP_STATS) - found)}, "
            f"unexpected: {sorted(found - set(PROP_STATS))}. Migration 0022 and "
            "PROP_STATS in betting/markets.py must list the same markets."
        )

    def test_sim421_game_odds_check_matches_the_code_vocabulary(
        self, pg_connection: sa.Connection
    ) -> None:
        """0024: raw.game_odds accepts exactly the fifteen game markets the code prices.

        The same migration adds ``draw_ml``, the tie price of a three-way segment
        moneyline. It must be nullable: every two-way market leaves it NULL.
        """
        found = _check_values(pg_connection, "game_odds", "game_odds_market_type_check")
        assert found == set(GAME_MARKET_TYPES), (
            "raw.game_odds.market_type CHECK drift — missing: "
            f"{sorted(set(GAME_MARKET_TYPES) - found)}, "
            f"unexpected: {sorted(found - set(GAME_MARKET_TYPES))}. Migration 0024 and "
            "GAME_MARKET_TYPES in betting/markets.py must list the same markets."
        )

        row = pg_connection.execute(
            text("""
                SELECT is_nullable, data_type
                FROM   information_schema.columns
                WHERE  table_schema = 'raw' AND table_name = 'game_odds'
                AND    column_name  = 'draw_ml'
            """)
        ).fetchone()
        assert row is not None, "raw.game_odds.draw_ml is missing (migration 0024)"
        is_nullable, data_type = row
        assert is_nullable == "YES", "draw_ml must accept NULL — two-way markets have no tie price"
        assert data_type == "integer", f"draw_ml must be an integer American price, got {data_type}"

    def test_sim555_stamp_indexes_and_archives(self, pg_connection: sa.Connection) -> None:
        """0028: the two stamp columns, the two by-book indexes and the two archives.

        The table-name list above sees only that the archives exist. This test
        reads what the migration's SQL built: ``book_line_at`` is a nullable
        TIMESTAMPTZ on both odds tables (a row stored with no book stamp holds NULL); each
        index covers the columns the graded-row read sorts on; each archive has
        the live table's columns in the same order; and
        an archive's ``id`` has no default, so it never draws from the live
        table's sequence. Migration 0031 gives the archives the ``last_seen_at``
        that 0029 gave the live tables.
        """
        for table in ("game_odds", "prop_odds"):
            row = pg_connection.execute(
                text("""
                    SELECT is_nullable, data_type
                    FROM   information_schema.columns
                    WHERE  table_schema = 'raw' AND table_name = :t
                    AND    column_name  = 'book_line_at'
                """),
                {"t": table},
            ).fetchone()
            assert row is not None, f"raw.{table}.book_line_at is missing (migration 0028)"
            assert row[0] == "YES", f"raw.{table}.book_line_at must accept NULL (the old rows)"
            assert row[1] == "timestamp with time zone", f"raw.{table}.book_line_at is {row[1]}"

        for index, table, columns in (
            ("idx_game_odds_market_book", "game_odds", "game_pk, market_type, line_type, book"),
            (
                "idx_prop_odds_market_book",
                "prop_odds",
                "game_pk, player_id, prop_stat, line_type, book",
            ),
        ):
            row = pg_connection.execute(
                text(
                    "SELECT tablename, indexdef FROM pg_indexes "
                    "WHERE schemaname = 'raw' AND indexname = :i"
                ),
                {"i": index},
            ).fetchone()
            assert row is not None, f"index {index} is missing (migration 0028)"
            assert row[0] == table, f"{index} is on raw.{row[0]}, not raw.{table}"
            assert f"({columns})" in row[1], f"{index} covers the wrong columns: {row[1]}"

        def columns_of(table: str) -> list[tuple[str, str, str | None]]:
            return [
                (r[0], r[1], r[2])
                for r in pg_connection.execute(
                    text("""
                        SELECT column_name, data_type, column_default
                        FROM   information_schema.columns
                        WHERE  table_schema = 'raw' AND table_name = :t
                        ORDER  BY ordinal_position
                    """),
                    {"t": table},
                ).fetchall()
            ]

        for table in ("game_odds", "prop_odds"):
            live, archive = columns_of(table), columns_of(f"{table}_archive")
            assert [(c, t) for c, t, _ in archive] == [(c, t) for c, t, _ in live], (
                f"raw.{table}_archive does not copy raw.{table}'s columns in order"
            )
            defaults = {c: d for c, _, d in archive}
            assert defaults["id"] is None, (
                f"raw.{table}_archive.id still has a default ({defaults['id']}): an "
                "archive must never draw from the live table's id sequence"
            )
            live_id_default = next(d for c, _, d in live if c == "id")
            assert live_id_default is not None and "nextval" in live_id_default, (
                f"raw.{table}.id lost its sequence default: {live_id_default}"
            )
            # The other defaults are copied (LIKE ... INCLUDING DEFAULTS).
            assert defaults["fetched_at"] is not None, f"raw.{table}_archive lost its defaults"

    def test_sim582_archives_carry_last_seen_at(self, pg_connection: sa.Connection) -> None:
        """0031: each archive's ``last_seen_at`` is a nullable TIMESTAMPTZ with no default.

        It is the last column, as in the live table (0029 appended it there). A
        row archived before 0031 holds NULL. A copy of a live row carries the
        row's own value, so the archive needs no default.
        """
        for table in ("game_odds_archive", "prop_odds_archive"):
            rows = pg_connection.execute(
                text("""
                    SELECT column_name, data_type, is_nullable, column_default
                    FROM   information_schema.columns
                    WHERE  table_schema = 'raw' AND table_name = :t
                    ORDER  BY ordinal_position
                """),
                {"t": table},
            ).fetchall()
            assert rows, f"raw.{table} is missing (migration 0028)"
            name, data_type, is_nullable, default = rows[-1]
            assert name == "last_seen_at", f"raw.{table}'s last column is {name} (migration 0031)"
            assert data_type == "timestamp with time zone", (
                f"raw.{table}.last_seen_at is {data_type}"
            )
            assert is_nullable == "YES", f"raw.{table}.last_seen_at must accept NULL (the old rows)"
            assert default is None, f"raw.{table}.last_seen_at has a default ({default})"

    def test_every_savant_upsert_matches_its_tables_key(self, pg_connection: sa.Connection) -> None:
        """Postgres refuses an ``ON CONFLICT`` that names no unique key of the table.

        Migration 0021 added ``asof_date`` to two keys and the board registry did
        not follow, so the next load of those boards would have failed (SIM-702).
        The database plans each statement and writes nothing.
        """
        statements = {board.name: upsert_sql(board) for board in BOARDS.values()}
        statements["pitch_tracking"] = PITCH_TRACKING_UPSERT_SQL
        statements["sprint_speed"] = SPRINT_SPEED_UPSERT_SQL
        refused: dict[str, str] = {}
        for name, sql in statements.items():
            planned = "EXPLAIN " + re.sub(r"%\(\w+\)s", "NULL", sql)
            try:
                with pg_connection.begin_nested():
                    pg_connection.execute(text(planned))
            except sa.exc.DBAPIError as exc:
                refused[name] = str(exc.orig).splitlines()[0]
        assert refused == {}

    def test_the_book_rename_computes_the_loaders_hash(self, pg_connection: sa.Connection) -> None:
        """Migration 0032 rewrites ``odds_hash`` in SQL; the loader computes it in Python.

        Where the two differ, the next load stores every price a second time.
        """
        config = Config()
        config.set_main_option("script_location", str(_REPO_ROOT / "db" / "migrations"))
        hash_sql = ScriptDirectory.from_config(config).get_revision("0032").module.hash_sql
        columns = "book, line_type, is_sharp_book, over_ml, under_ml, "
        game_columns = columns + (
            "market_type, home_ml, away_ml, draw_ml, "
            "home_spread, home_spread_ml, away_spread, away_spread_ml, total_line"
        )
        rows = {
            # A price is an integer column and a line a float column, as in the tables.
            "game_odds": (
                game_columns,
                "('draftkings', 'closing', false, NULL::int, NULL::int, 'f5_moneyline', "
                "-110, 125, 550, NULL::float8, NULL::int, NULL::float8, NULL::int, NULL::float8)",
                "('caesars', 'current', true, -105, -115, 'total', "
                "NULL, NULL, NULL, -1.5, NULL, 1.5, NULL, 8)",
            ),
            "prop_odds": (
                columns + "player_id, prop_stat, line",
                "('betmgm', 'current', false, 100, NULL::int, 660271, 'strikeouts', 6.5::float8)",
            ),
        }
        for table, (names, *values) in rows.items():
            hasher = _prop_odds_hash if table == "prop_odds" else _odds_hash
            stored = pg_connection.execute(
                text(
                    f"SELECT t.*, {hash_sql(table, 't.book')} AS rebuilt "
                    f"FROM (VALUES {', '.join(values)}) AS t({names})"
                )
            ).mappings()
            for row in stored:
                # The loader hashes every price and line as a float.
                typed = {
                    k: float(v) if type(v) in (int, float) and k != "player_id" else v
                    for k, v in row.items()
                }
                assert row["rebuilt"] == hasher(typed), row["book"]

    def test_raw_etl_freshness_table_exists(self, pg_connection: sa.Connection) -> None:
        """raw.etl_data_freshness must exist. Migration 0003 creates it."""
        assert_table_exists(pg_connection, "raw", "etl_data_freshness")

    def test_schemas_are_created(self, pg_connection: sa.Connection) -> None:
        """Both 'raw' and 'sim' schemas must exist."""
        for schema in ("raw", "sim"):
            row = pg_connection.execute(
                text("SELECT 1 FROM information_schema.schemata WHERE schema_name = :s"),
                {"s": schema},
            ).fetchone()
            assert row is not None, f"Schema '{schema}' does not exist after migration"
