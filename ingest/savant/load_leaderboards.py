"""Run by hand: load the Baseball Savant leaderboards of the registry into their raw tables.

The nightly load (``load_nightly.py``) calls :func:`load_board_season` for the
boards of the season in play; this command loads the boards it is told to.

For each board and season, this file calls the steps in order. The loader
fetches the CSV (``fetch_savant.py``). It checks the columns and the season, types each row and
drops the rows of players the database has never seen
(``check_savant_rows.py``). It upserts the rest (``write_savant_rows.py``).

THE SEASON GUARDS
-----------------
Savant answers an unknown season parameter with HTTP 200 and the CURRENT
season's rows. With no guard, a typo writes the current season's numbers into a
2023 row, and nothing downstream notices. Two guards stop that:

  1. **The probe.** Once per board per run, the loader asks for
     ``PROBE_SEASON``, a year with no Statcast data. An honoured parameter
     returns no rows. Any row raises ``SeasonParamError``.
  2. **The per-row check.** On a board with a season column, every row must
     carry the season the loader asked for, or the load raises.

USAGE
-----
    python -m ingest.savant.load_leaderboards --boards all --seasons 2023 2024 2025 2026
    python -m ingest.savant.load_leaderboards --boards batter --seasons 2024
    python -m ingest.savant.load_leaderboards --boards bat_tracking swing_path --seasons 2024

``--boards`` takes board names or the groups ``batter``, ``fielding`` and
``running``. ``--dry-run`` fetches and reports row counts without writing.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import date

import psycopg2

from db.dsn import require_dsn
from ingest.command_log import set_up_command_log
from ingest.savant.board_registry import (
    BATTER_BOARDS,
    BOARDS,
    FIELDING_BOARDS,
    RUNNING_BOARDS,
    SavantBoard,
)
from ingest.savant.check_savant_rows import (
    check_board_columns,
    check_row_seasons,
    coerce_board_row,
    filter_to_known_players,
)
from ingest.savant.fetch_savant import (
    PAUSE_BETWEEN_FETCHES_S,
    build_board_url,
    fetch_csv,
    parse_rows,
    probe_season_param,
)
from ingest.savant.write_savant_rows import upsert_rows, upsert_sql

log = logging.getLogger(__name__)


def load_board_season(
    conn,
    board: SavantBoard,
    season: int,
    *,
    dry_run: bool = False,
    fetcher=fetch_csv,
    asof: date | None = None,
) -> int:
    """Fetch and upsert one board for one season. Return the number of rows written.

    A split board takes one pull per (label, value) pair. A dry run writes
    nothing and returns the number of rows fetched.
    """
    pulls: list[tuple[str | None, str]] = (
        [(label, value) for label, value in board.splits] if board.splits else [(None, "")]
    )

    payload: list[dict] = []
    for label, value in pulls:
        body = fetcher(build_board_url(board, season, value, asof))
        rows = parse_rows(body)
        check_board_columns(board, rows)
        check_row_seasons(board, rows, season)
        log.info(
            "%s %d%s: %d rows returned.",
            board.name,
            season,
            f" [{label}]" if label else "",
            len(rows),
        )
        for row in rows:
            coerced = coerce_board_row(board, row, season, label, asof)
            if coerced is not None:
                payload.append(coerced)
        if len(pulls) > 1:
            time.sleep(PAUSE_BETWEEN_FETCHES_S)

    if not payload:
        log.warning("%s %d: no usable rows.", board.name, season)
        return 0

    if dry_run:
        log.info("%s %d: %d rows (dry run, nothing written).", board.name, season, len(payload))
        return len(payload)

    valid = filter_to_known_players(conn, payload)
    dropped = len(payload) - len(valid)
    if dropped:
        log.warning(
            "%s %d: %d rows dropped (player not in raw.players).", board.name, season, dropped
        )
    if not valid:
        return 0

    upsert_rows(conn, upsert_sql(board), valid, page_size=200)
    log.info("%s %d: upserted %d rows.", board.name, season, len(valid))
    return len(valid)


def resolve_boards(names: list[str]) -> list[SavantBoard]:
    """Return the named boards in order, each once.

    ``all`` (or no name) is every board. ``batter``, ``fielding`` and
    ``running`` are the groups. An unknown name exits the program.
    """
    if not names or names == ["all"]:
        return list(BOARDS.values())
    picked: list[str] = []
    for n in names:
        if n == "batter":
            picked += list(BATTER_BOARDS)
        elif n == "fielding":
            picked += list(FIELDING_BOARDS)
        elif n == "running":
            picked += list(RUNNING_BOARDS)
        elif n in BOARDS:
            picked.append(n)
        else:
            raise SystemExit(f"unknown board {n!r}; known: {', '.join(sorted(BOARDS))}")
    seen: dict[str, None] = {}
    for n in picked:
        seen.setdefault(n, None)
    return [BOARDS[n] for n in seen]


def main(argv: list[str] | None = None) -> int:
    """Load the boards and seasons the command line names, in one transaction."""
    set_up_command_log()
    ap = argparse.ArgumentParser(description="Load Baseball Savant leaderboards (SIM-528).")
    ap.add_argument(
        "--boards",
        nargs="+",
        default=["all"],
        help="board names, or 'all' / 'batter' / 'fielding' / 'running'",
    )
    ap.add_argument("--seasons", nargs="+", type=int, required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--asof",
        type=date.fromisoformat,
        help="point-in-time pull: keep only games up to this date (date-capable boards only)",
    )
    ap.add_argument("--skip-probe", action="store_true", help="skip the season-parameter probe")
    args = ap.parse_args(argv)

    boards = resolve_boards(args.boards)
    dsn = None if args.dry_run else require_dsn()
    conn = None if dsn is None else psycopg2.connect(dsn)
    total = 0
    try:
        for board in boards:
            if not args.skip_probe:
                probe_season_param(board)
                time.sleep(PAUSE_BETWEEN_FETCHES_S)
            for season in args.seasons:
                total += load_board_season(
                    conn, board, season, dry_run=args.dry_run, asof=args.asof
                )
                time.sleep(PAUSE_BETWEEN_FETCHES_S)
        if conn is not None:
            conn.commit()
    except Exception:
        if conn is not None:
            conn.rollback()
        raise
    finally:
        if conn is not None:
            conn.close()

    log.info("Savant load complete: %d rows across %d boards.", total, len(boards))
    return 0


if __name__ == "__main__":
    sys.exit(main())
