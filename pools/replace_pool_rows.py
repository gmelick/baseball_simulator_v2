"""Steps 3 to 5: replace a pool's rows, the delete and the insert in one transaction.

A pool build deletes the seasons it rebuilds, then inserts them again. Both statements run
in one transaction: a failed insert, or a crash between the two, leaves the old rows in
place (SIM-661). A caller that already holds a transaction (the two pool rebuild scripts)
passes ``own_transaction=False``; its own COMMIT or ROLLBACK then covers both statements.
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
    succeed, and rolls it back when either raises. Without it, the caller's transaction
    covers the two statements.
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
