"""Record step: what happened to each game and to the run.

The ingest ledger (``raw.etl_game_ingest``), the failed-load record, the
freshness record and the run's counts.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

import psycopg2
import psycopg2.extras

from ingest.games.connection import Connections, get_conn

log = logging.getLogger(__name__)


#: After failed tries on this many different UTC days, the season sweep stops
#: retrying a game. A rerun on the same day (a crash rerun, a run by hand) adds
#: no count.
GIVE_UP_AFTER = 3


#: The longest error text a failed-load record keeps.
_FAILED_ERROR_CHARS = 2000


# How many games may fail in a row before a run stops. A run must survive one bad
# feed. It must not survive an API outage or a schema mismatch: such a run would
# otherwise "succeed" with almost nothing loaded.
CONSECUTIVE_FAILURE_LIMIT = int(os.environ.get("ETL_CONSECUTIVE_FAILURE_LIMIT", "5"))


@dataclass
class FailureStreak:
    """The failed loads of one run that came in a row.

    ``count`` is the number of games that failed in a row. ``pending`` holds the
    failed loads of the streak that have no ``failed`` record yet:
    ``(game_pk, season, error)``. The command keeps one streak for all its
    seasons. A caller of ``refresh_seasons`` or ``load_date_range`` passes its
    streak to carry the count from one call to the next; with none, each call
    starts a new count.
    """

    count: int = 0
    pending: tuple[tuple[int, int, BaseException], ...] = ()


def empty_summary() -> dict[str, int]:
    """The counts a range load returns, all zero.

    ``given_up`` counts the games the season sweep skipped because they failed on
    ``GIVE_UP_AFTER`` days.
    """
    return {
        "attempted": 0,
        "loaded": 0,
        "failed": 0,
        "skipped": 0,
        "given_up": 0,
        "rows_written": 0,
    }


def log_summary(label: str, summary: dict[str, int]) -> None:
    """Log a range load's closing counts under the caller's label."""
    log.info(
        "%s: %d attempted, %d loaded, %d already-loaded, %d failed, %d given up, "
        "%d pitch rows written",
        label,
        summary["attempted"],
        summary["loaded"],
        summary["skipped"],
        summary["failed"],
        summary["given_up"],
        summary["rows_written"],
    )


def write_ingest_outcome(
    cur,
    game_pk: int,
    season: int,
    *,
    pitch_rows: int,
    skipped_rows: int,
) -> None:
    """Record the game's terminal outcome in ``raw.etl_game_ingest``.

    ``outcome='empty'`` marks a game that loaded with zero pitch rows (every
    row failed validation, or the feed has no pitches). Pitch rows alone cannot
    tell that game from one never loaded, so without the record the nightly
    run re-fetches it forever. The reload path ignores this table, so a reload
    still reaches the game after a parser fix.
    """
    outcome = "loaded" if pitch_rows > 0 else "empty"
    cur.execute(
        """
        INSERT INTO raw.etl_game_ingest
            (game_pk, season, outcome, pitch_rows, skipped_rows)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (game_pk) DO UPDATE SET
            season       = EXCLUDED.season,
            outcome      = EXCLUDED.outcome,
            pitch_rows   = EXCLUDED.pitch_rows,
            skipped_rows = EXCLUDED.skipped_rows,
            attempts     = raw.etl_game_ingest.attempts + 1,
            last_error   = NULL,
            updated_at   = NOW()
        """,
        (game_pk, season, outcome, pitch_rows, skipped_rows),
    )


def record_failed_load(db: Connections, game_pk: int, season: int, exc: BaseException) -> None:
    """Record a failed load in ``raw.etl_game_ingest``, in a transaction of its own.

    The load's own transaction rolled back, so this write opens a new one. The
    record's ``attempts`` counts the UTC days with a failed try: a second
    failure on the same day keeps the count and updates the error. The record
    keeps the last error. It never downgrades a ``loaded`` or ``empty``
    record. A write that fails is logged and dropped, so the record never
    stops the run. When the count reaches ``GIVE_UP_AFTER``, an ERROR line
    names the game.
    """
    error = f"{type(exc).__name__}: {exc}"[:_FAILED_ERROR_CHARS]
    try:
        with get_conn(db) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO raw.etl_game_ingest
                            (game_pk, season, outcome, last_error)
                        VALUES (%s, %s, 'failed', %s)
                        ON CONFLICT (game_pk) DO UPDATE SET
                            attempts = raw.etl_game_ingest.attempts
                                + CASE WHEN (raw.etl_game_ingest.updated_at
                                             AT TIME ZONE 'UTC')::date
                                            < (NOW() AT TIME ZONE 'UTC')::date
                                       THEN 1 ELSE 0 END,
                            last_error = EXCLUDED.last_error,
                            updated_at = NOW()
                        WHERE raw.etl_game_ingest.outcome = 'failed'
                        RETURNING attempts
                        """,
                        (game_pk, season, error),
                    )
                    row = cur.fetchone()
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    except Exception as write_exc:  # noqa: BLE001 — the record must never stop the run
        log.warning("  the failed-load record of game %s was not written: %s", game_pk, write_exc)
        return
    attempts = row[0] if row else None
    if isinstance(attempts, int) and attempts >= GIVE_UP_AFTER:
        log.error(
            "  game %s has failed on %d days; the season sweep stops retrying it "
            "(--retry-failed retries it): %s",
            game_pk,
            attempts,
            error,
        )


def record_freshness(db: Connections, game_pk: int, rows: list[dict[str, Any]]) -> None:
    """Record each pitcher's and batter's last loaded game in ``raw.etl_data_freshness``.

    An older game never overwrites a newer one. The table's DDL lives in
    ``db/schemas/01_postgres_schema.sql``.
    """
    if not rows:
        return

    game_date = rows[0].get("game_date")
    pitcher_ids = {r["pitcher"] for r in rows if r.get("pitcher")}
    batter_ids = {r["batter"] for r in rows if r.get("batter")}

    upsert_sql = """
        INSERT INTO raw.etl_data_freshness (entity_type, entity_id, last_game_pk, last_date)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (entity_type, entity_id) DO UPDATE
            SET last_game_pk = EXCLUDED.last_game_pk,
                last_date    = EXCLUDED.last_date,
                updated_at   = NOW()
        WHERE EXCLUDED.last_date > raw.etl_data_freshness.last_date;
    """
    entries = [("pitcher", pid, game_pk, game_date) for pid in pitcher_ids] + [
        ("batter", bid, game_pk, game_date) for bid in batter_ids
    ]

    with get_conn(db) as conn:
        with conn.cursor() as cur:
            psycopg2.extras.execute_batch(cur, upsert_sql, entries)
        conn.commit()


def record_pending_failures(db: Connections, streak: FailureStreak) -> None:
    """Write the ``failed`` record of each failed load the streak held, then clear it."""
    pending, streak.pending = streak.pending, ()
    for game_pk, season, exc in pending:
        record_failed_load(db, game_pk, season, exc)
