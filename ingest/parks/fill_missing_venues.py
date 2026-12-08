"""Run: fill the NULL ``venue_id`` of ``raw.games`` rows from the MLB schedule.

The live ingestion pipeline (``LiveIngestionPipeline._upsert_game_record``)
inserts a ``raw.games`` row as soon as a game appears on the schedule. Some
early entries (international and spring-training games) have no venue yet. The
pipeline writes NULL, so the foreign key on ``raw.venues`` does not drop the
row. This run fills the venue once the MLB Stats API publishes it.

The steps of :func:`fill_missing_venues`, in order:

1. Record: open the run's row in ``raw.pipeline_run_log`` (:func:`_start_log_row`).
2. Find: the games with a NULL ``venue_id`` (:func:`_fetch_null_venue_games`).
3. Fetch and parse: each game's venue, from the schedule with ``hydrate=venue``
   (:func:`_fetch_venue_id`).
4. Check and write: write the venue when ``raw.venues`` holds it
   (:func:`_update_venue`).
5. Record: close the run's row with the counts (:func:`_finish_log_row`).

A second run changes nothing for a game already filled. A dry run writes
nothing. The command::

    python -m ingest.parks.fill_missing_venues [--dsn DSN] [--dry-run]

``schedule_venue_backfill_job`` registers the run with an APScheduler instance.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import date
from typing import Any

import asyncpg

from ingest.mlb import client as mlb_client
from ingest.mlb.client import LeagueFeed

log = logging.getLogger(__name__)

JOB_NAME = "venue_backfill_job"
DEFAULT_INTERVAL_HOURS = 6


async def fill_missing_venues(
    dsn: str,
    dry_run: bool = False,
    http_timeout: float = 10.0,
) -> dict[str, int]:
    """Run one backfill pass. Return its counts, which also go to ``raw.pipeline_run_log``.

    The counts are the games processed, the venues filled, the venues still
    unknown and the HTTP errors. A dry run writes no log row.
    """
    db = await asyncpg.create_pool(dsn, min_size=1, max_size=4)
    summary = {
        "games_processed": 0,
        "venues_filled": 0,
        "still_unknown": 0,
        "http_errors": 0,
    }
    run_id: int | None = None
    try:
        run_id = await _start_log_row(db, dry_run)
        rows = await _fetch_null_venue_games(db)
        log.info("Found %d games with NULL venue_id.", len(rows))

        if not rows:
            return summary

        feed = LeagueFeed(timeout_s=http_timeout)
        try:
            for r in rows:
                summary["games_processed"] += 1
                game_pk = r["game_pk"]
                game_date = r["game_date"]
                try:
                    venue_id = await _fetch_venue_id(feed, game_pk=game_pk, game_date=game_date)
                except Exception as exc:
                    summary["http_errors"] += 1
                    log.warning("game_pk=%s: HTTP error fetching venue: %s", game_pk, exc)
                    continue

                if venue_id is None:
                    summary["still_unknown"] += 1
                    log.debug("game_pk=%s: venue still not assigned", game_pk)
                    continue

                if dry_run:
                    log.info("[dry-run] would fill game_pk=%s with venue_id=%s", game_pk, venue_id)
                    summary["venues_filled"] += 1
                    continue

                await _update_venue(db, game_pk, venue_id)
                summary["venues_filled"] += 1
                log.info("game_pk=%s: backfilled venue_id=%s", game_pk, venue_id)

        finally:
            await feed.close()

        return summary

    finally:
        if run_id is not None:
            await _finish_log_row(db, run_id, summary, dry_run)
        await db.close()


async def _fetch_null_venue_games(db: asyncpg.Pool) -> list[asyncpg.Record]:
    """Find step: return the games with no venue, newest first."""
    return await db.fetch(
        """
            SELECT game_pk, game_date
            FROM   raw.games
            WHERE  venue_id IS NULL
            ORDER  BY game_date DESC
            """,
    )


async def _fetch_venue_id(
    feed: LeagueFeed,
    *,
    game_pk: int,
    game_date: date,
) -> int | None:
    """Fetch step: the venue id the schedule gives ``game_pk``, or None when it has none yet."""
    params = {
        "gamePk": str(game_pk),
        "sportId": "1",
        "date": game_date.isoformat(),
        "hydrate": "venue",
    }
    payload = await feed.get_json(mlb_client.SCHEDULE_URL, params)

    for date_block in payload.get("dates", []):
        for game in date_block.get("games", []):
            if int(game.get("gamePk", 0)) != game_pk:
                continue
            venue = game.get("venue") or {}
            vid = venue.get("id")
            if vid:
                return int(vid)
    return None


async def _update_venue(db: asyncpg.Pool, game_pk: int, venue_id: int) -> None:
    """Check and write step: write the venue onto the game.

    A venue absent from ``raw.venues`` gets a warning and no write: the
    warning tells the operator more than a ``ForeignKeyViolationError``.
    Load ``raw.venues`` first.
    """
    venue_exists = await db.fetchval(
        """
            SELECT EXISTS (
                SELECT 1 FROM raw.venues v
                WHERE v.venue_id = $1
            )
            """,
        venue_id,
    )
    if not venue_exists:
        log.warning(
            "game_pk=%s: venue_id=%s not present in raw.venues — skipping update. "
            "Seed raw.venues then re-run.",
            game_pk,
            venue_id,
        )
        return

    await db.execute(
        """
            UPDATE raw.games
            SET    venue_id = $2,
                   updated_at = NOW()
            WHERE  game_pk  = $1
              AND  venue_id IS NULL
            """,
        game_pk,
        venue_id,
    )


async def _start_log_row(db: asyncpg.Pool, dry_run: bool = False) -> int | None:
    """Record step: insert the run's ``running`` log row. Return its id, or None on a dry run."""
    if dry_run:
        return None
    row = await db.fetchrow(
        """
            INSERT INTO raw.pipeline_run_log (job_name, status)
            VALUES ($1, 'running')
            RETURNING id
            """,
        JOB_NAME,
    )
    return row["id"] if row else None


async def _finish_log_row(
    db: asyncpg.Pool, run_id: int, summary: dict[str, int], dry_run: bool = False
) -> None:
    """Record step: close the run's log row, ``success`` or ``partial`` after an HTTP error."""
    if dry_run:
        return
    status = "success" if summary["http_errors"] == 0 else "partial"
    await db.execute(
        """
            UPDATE raw.pipeline_run_log
            SET    finished_at     = NOW(),
                   status          = $2,
                   games_processed = $3,
                   metadata        = $4::jsonb
            WHERE  id = $1
            """,
        run_id,
        status,
        summary["games_processed"],
        json.dumps(summary),
    )


def schedule_venue_backfill_job(
    *,
    dsn: str,
    scheduler: Any,
    interval_hours: int = DEFAULT_INTERVAL_HOURS,
) -> None:
    """Register the backfill run with an APScheduler instance, every ``interval_hours``.

    The default of six hours fills a venue within a quarter of a day of its
    publication, at a negligible load on the API.
    """

    async def _runner() -> None:
        await fill_missing_venues(dsn)

    scheduler.add_job(
        _runner,
        "interval",
        hours=interval_hours,
        id=JOB_NAME,
        replace_existing=True,
    )
    log.info("Registered %s with %dh cadence", JOB_NAME, interval_hours)


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Backfill NULL venue_id rows on raw.games")
    p.add_argument(
        "--dsn",
        default=os.environ.get("BASEBALL_DB_DSN"),
        help="asyncpg DSN; defaults to $BASEBALL_DB_DSN",
    )
    p.add_argument("--dry-run", action="store_true", help="Print would-be UPDATEs without writing")
    return p.parse_args()


async def _main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    args = _parse_args()
    if not args.dsn:
        log.error("No DSN provided. Set BASEBALL_DB_DSN or pass --dsn.")
        return 2

    summary = await fill_missing_venues(args.dsn, dry_run=args.dry_run)
    log.info("Done. summary=%s", summary)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main()))
