"""The temp-table writer and the placeholders that the season aggregates read.

``write_temp_table`` is the one copy of the five register / CREATE TABLE AS / unregister
blocks of the catcher and fielder play scores.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import duckdb
import pandas as pd

from profiles.write_temp_tables import ensure_placeholder_tables, write_temp_table


def test_write_temp_table_replaces_the_table_with_the_frame():
    c = duckdb.connect(":memory:")
    c.execute("CREATE TABLE _tmp_x AS SELECT 99 AS old_column")
    write_temp_table(c, "_tmp_x", "x_frame", pd.DataFrame({"a": [1, 2], "b": ["p", "q"]}))
    assert c.execute("SELECT * FROM _tmp_x ORDER BY a").fetchall() == [(1, "p"), (2, "q")]


def test_write_temp_table_unregisters_the_frame():
    c = duckdb.connect(":memory:")
    write_temp_table(c, "_tmp_x", "x_frame", pd.DataFrame({"a": [1]}))
    names = {r[0] for r in c.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    views = {
        r[0]
        for r in c.execute("SELECT view_name FROM duckdb_views() WHERE NOT internal").fetchall()
    }
    assert "_tmp_x" in names and "x_frame" not in views


def test_write_temp_table_runs_the_same_statement_as_the_old_blocks():
    conn = MagicMock()
    frame = pd.DataFrame({"a": [1]})
    write_temp_table(conn, "_tmp_framing", "framing_agg", frame)
    conn.register.assert_called_once_with("framing_agg", frame)
    sql = conn.execute.call_args.args[0]
    assert sql == (
        "\n            DROP TABLE IF EXISTS _tmp_framing;"
        "\n            CREATE TABLE _tmp_framing AS SELECT * FROM framing_agg;"
        "\n        "
    )
    conn.unregister.assert_called_once_with("framing_agg")


def test_ensure_placeholder_tables_logs_a_failure_and_goes_on(caplog):
    c = duckdb.connect(":memory:")
    ensure_placeholder_tables(
        c,
        {
            "_tmp_bad": "CREATE TABLE IF NOT EXISTS no_such_schema._tmp_bad (a INTEGER)",
            "_tmp_good": "CREATE TABLE IF NOT EXISTS _tmp_good (a INTEGER)",
        },
    )
    assert c.execute("SELECT COUNT(*) FROM _tmp_good").fetchone()[0] == 0
    assert "Could not ensure placeholder _tmp_bad" in caplog.text
