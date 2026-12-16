"""Run by hand: load Savant's sprint speed leaderboard into ``raw.sprint_speed``.

The nightly load (``load_nightly.py``) calls :func:`load_season` for the season in
play; this command loads the seasons it is told to.

The table holds one row per player-season. For each season, this file calls the
steps in order: the fetch (``fetch_savant.py``), the header check and the typed
rows (``check_savant_rows.py``), and the upsert (``write_savant_rows.py``).

The loader keeps these CSV columns and ignores the name, team, age and rank:

    player_id          the MLBAM id, as in raw.players.player_id
    sprint_speed       feet per second, Savant's average of the runner's top runs
    competitive_runs   the number of runs in Savant's sample
    bolts              the runs at 30 feet per second or faster
    hp_to_1b           the average time from home to first, in seconds

Savant updates the board daily in season. A pull after the last regular-season
day gives the final numbers.

USAGE
-----
    python -m ingest.savant.load_sprint_speed --seasons 2023 2024 2025
"""

from __future__ import annotations

import argparse
import logging
import sys

import psycopg2

from db.dsn import require_dsn
from ingest.command_log import set_up_command_log
from ingest.savant.check_savant_rows import (
    check_sprint_speed_columns,
    coerce_sprint_speed_row,
    filter_to_known_players,
)
from ingest.savant.fetch_savant import fetch_sprint_speed_csv, open_csv
from ingest.savant.write_savant_rows import SPRINT_SPEED_UPSERT_SQL, upsert_rows

log = logging.getLogger(__name__)


def load_season(conn: psycopg2.extensions.connection, season: int) -> int:
    """Fetch and upsert one season. Return the number of rows upserted."""
    log.info("Fetching Savant sprint_speed CSV for season %d …", season)
    reader = open_csv(fetch_sprint_speed_csv(season))
    check_sprint_speed_columns(reader.fieldnames, season)
    rows = [p for p in (coerce_sprint_speed_row(raw, season) for raw in reader) if p is not None]

    if not rows:
        log.warning("Season %d returned zero rows — skipping.", season)
        return 0

    valid_rows = filter_to_known_players(conn, rows)
    n_skipped = len(rows) - len(valid_rows)
    if n_skipped > 0:
        log.warning(
            "Season %d: %d rows skipped (player_id not in raw.players).",
            season,
            n_skipped,
        )

    if not valid_rows:
        return 0

    upsert_rows(conn, SPRINT_SPEED_UPSERT_SQL, valid_rows, page_size=200)

    log.info("Season %d: upserted %d sprint_speed rows.", season, len(valid_rows))
    return len(valid_rows)


def load_seasons(dsn: str, seasons: list[int]) -> dict[int, int]:
    """Load each season in one transaction. Return the rows upserted per season."""
    results: dict[int, int] = {}
    conn = psycopg2.connect(dsn)
    try:
        for season in seasons:
            n = load_season(conn, season)
            results[season] = n
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return results


def main(argv: list[str] | None = None) -> int:
    """Load the seasons the command line names, and log the rows of each."""
    set_up_command_log()
    parser = argparse.ArgumentParser(
        description="Load Baseball Savant sprint speed data into raw.sprint_speed."
    )
    parser.add_argument(
        "--seasons",
        type=int,
        nargs="+",
        required=True,
        help="One or more seasons to refresh, e.g. --seasons 2023 2024 2025",
    )
    parser.add_argument(
        "--dsn",
        default=None,
        help="Postgres DSN. Defaults to the BASEBALL_DB_DSN environment variable.",
    )
    args = parser.parse_args(argv)

    results = load_seasons(args.dsn or require_dsn(), args.seasons)
    for season, n in sorted(results.items()):
        log.info("  season %d → %d rows", season, n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
