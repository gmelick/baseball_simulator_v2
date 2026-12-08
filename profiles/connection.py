"""Open the build's connection: the DuckDB file, with Postgres attached read-only as ``pg``."""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb

from db.dsn import attach_pg
from db.introspect import duck_relation_readable

log = logging.getLogger("player_profile_computor")


def open_connection(duckdb_path: str, pg_dsn: str) -> duckdb.DuckDBPyConnection:
    """Open the DuckDB file, attach Postgres as ``pg`` and apply the schema; return the connection.

    ``pg_dsn`` is the Postgres address, e.g.
    ``postgresql://user:pass@localhost:5432/baseball``. DuckDB creates the file at
    ``duckdb_path`` when it does not exist. The caller closes the connection.
    """
    log.info("Opening DuckDB at %s …", duckdb_path)
    conn = duckdb.connect(duckdb_path)
    attach_pg(conn, pg_dsn)
    log.info("PostgreSQL attached as 'pg'.")
    apply_schema(conn)
    return conn


def apply_schema(conn: duckdb.DuckDBPyConnection) -> None:
    """Create the DuckDB tables from ``db/schemas/02_duckdb_schema.sql`` when absent.

    The function skips the file when ``derived.pitcher_season_metrics`` is
    readable. The file is the one canonical schema: the derived, sim and
    per-play detail tables. Every statement is ``CREATE ... IF NOT EXISTS``,
    so a rerun is safe. The path is relative to the working directory, so
    run from the repository root. Without the file, the function creates
    only the two schemas, and the tables must already exist.
    """
    if duck_relation_readable(conn, "derived.pitcher_season_metrics"):
        log.info("DuckDB schema already present — skipping DDL.")
        return

    schema_file = Path.cwd() / "db" / "schemas" / "02_duckdb_schema.sql"
    if schema_file.exists():
        ddl = schema_file.read_text()
        conn.execute(ddl)
        log.info("Schema DDL applied from 02_duckdb_schema.sql.")
    else:
        conn.execute("CREATE SCHEMA IF NOT EXISTS derived;")
        conn.execute("CREATE SCHEMA IF NOT EXISTS sim;")
        log.warning("02_duckdb_schema.sql not found. Tables must already exist in DuckDB.")
