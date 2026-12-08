"""Replace a pool's rows: delete its seasons and insert them again, in one transaction.

Every pool builder calls :func:`replace_pool_rows`. One transaction holds both statements
(the pools' transaction, SIM-661), so a failed insert, or a crash between the two, leaves
the old rows in place. A caller that keeps its own undo (the two pool rebuild scripts)
passes ``own_transaction=False``. The caller's transaction, or the pitch pool script's
snapshot under ``--no-transaction``, then covers both statements.

DuckDB 1.1 (the host's) refuses a delete and an insert of the same primary key in one
transaction ("Duplicate key"). DuckDB 1.4 and later accept it; the container runs 1.5.
"""

from __future__ import annotations

import duckdb

from profiles.sql import sql_seasons


def replace_pool_rows(
    conn: duckdb.DuckDBPyConnection,
    pool: str,
    insert_sql: str,
    seasons: list[int] | None = None,
    *,
    own_transaction: bool = True,
) -> None:
    """Delete the rows of ``seasons`` from ``sim.<pool>`` and run ``insert_sql``, as one unit.

    ``seasons`` None deletes every row (the intentional-walk rates have no season). With
    ``own_transaction`` the function opens a transaction, commits it when both statements
    succeed, and rolls it back when either raises. Without it, the function runs the two
    statements bare. A caller inside its own transaction must pass ``own_transaction=False``:
    DuckDB refuses a nested BEGIN.
    """
    if seasons is None:
        delete_sql = f"DELETE FROM sim.{pool}"
    else:
        delete_sql = f"DELETE FROM sim.{pool} WHERE season IN ({sql_seasons(seasons)})"
    if not own_transaction:
        conn.execute(delete_sql)
        conn.execute(insert_sql)
        return
    conn.execute("BEGIN TRANSACTION")
    try:
        conn.execute(delete_sql)
        conn.execute(insert_sql)
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
