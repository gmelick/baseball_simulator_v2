"""The Postgres connections of one load run, and what the run learned about the schema."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import psycopg2
import psycopg2.pool

from db.dsn import require_dsn
from db.introspect import pg_column_exists, pg_relation_exists

log = logging.getLogger(__name__)

# A backfill makes many short database round trips per game, so the loader
# borrows its connections from a pool. The environment sets the pool's bounds.
ETL_DB_POOL_MIN = int(os.environ.get("ETL_DB_POOL_MIN", "1"))
ETL_DB_POOL_MAX = int(os.environ.get("ETL_DB_POOL_MAX", "8"))


@dataclass
class Connections:
    """What one load run holds between games: the DSN, the pool and the catalogue's answers.

    :func:`ensure_pool` creates ``pool`` on the first database use. ``exists``
    holds the answer of each table or column probe (:func:`exists_once`). The
    DSN holds the password, so the record's text form leaves it out.
    """

    dsn: str = field(repr=False)
    pool: psycopg2.pool.ThreadedConnectionPool | None = None
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    exists: dict[str, bool] = field(default_factory=dict)


def open_connections(dsn: str | None = None) -> Connections:
    """Return the connections of a new load run. It opens no socket yet.

    An explicit DSN overrides ``BASEBALL_DB_DSN`` (the tests, a backfill by
    hand). ``require_dsn`` raises a clear error when neither is set, before any
    read.
    """
    return Connections(dsn=dsn or require_dsn())


def ensure_pool(db: Connections) -> psycopg2.pool.ThreadedConnectionPool:
    """Create the pool once, on the first database access, and return it.

    The pool is a ``ThreadedConnectionPool``, so a caller may load games on
    several threads. ``ETL_DB_POOL_MIN`` and ``ETL_DB_POOL_MAX`` set its bounds
    when the module loads.
    """
    # Double-checked locking. Without the lock, two threads can each build a
    # pool, and the connections of the pool that loses leak:
    # close_connections() sees only the pool it holds.
    if db.pool is None:
        with db.lock:
            if db.pool is None:
                db.pool = psycopg2.pool.ThreadedConnectionPool(
                    minconn=ETL_DB_POOL_MIN,
                    maxconn=ETL_DB_POOL_MAX,
                    dsn=db.dsn,
                )
    return db.pool


@contextmanager
def get_conn(db: Connections) -> Iterator[Any]:
    """Yield a pooled connection, and return it to the pool when the block ends.

    The connection goes back to the pool open, so the next round trip reuses
    its socket. The caller owns the commit and the rollback.
    """
    pool = ensure_pool(db)
    conn = pool.getconn()
    try:
        yield conn
    finally:
        pool.putconn(conn)


def exists_once(
    db: Connections,
    cur: Any,
    relation: str,
    *,
    column: str | None = None,
    absent_message: str | None = None,
    level: int = logging.WARNING,
) -> bool:
    """Return whether ``relation`` (``schema.table``), or its ``column``, exists.

    The run asks the catalogue once and keeps the answer in ``db.exists``. A
    sweep of thousands of games then runs one lookup, not one per game. The
    answer assumes that no migration runs during a sweep. When the table or
    column is absent, the function logs ``absent_message`` (if given) at
    ``level``, once.
    """
    key = relation if column is None else f"{relation}.{column}"
    cached = db.exists.get(key)
    if cached is None:
        if column is None:
            cached = pg_relation_exists(cur, relation)
        else:
            schema, table = relation.split(".", 1)
            cached = pg_column_exists(cur, schema, table, column)
        db.exists[key] = cached
        if not cached and absent_message:
            log.log(level, absent_message)
    return bool(cached)


def close_connections(db: Connections) -> None:
    """Close every pooled connection and drop the pool.

    Call it when a load run ends, so the run holds no open sockets. A second
    call, or a call on a run that never used the database, does nothing.
    """
    if db.pool is not None:
        db.pool.closeall()
        db.pool = None
