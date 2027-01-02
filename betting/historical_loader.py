#!/usr/bin/env python
"""Load the closing odds of finished games: the nightly pass, the backfills and the repairs.

For each game the loader fetches every book's closing lines, checks them and writes them
(:mod:`betting.load_odds_to_db`): the game markets, then the props of every player in
``raw.game_lineups``. A price already stored is not added again.

Which games:

- By default, the Final games of ``--seasons`` that are missing odds
  (:func:`_missing_odds_sql`). A game with some rows counts as loaded.
- ``--reload``: every Final game of the seasons.
- ``--games``: the Final games you name. Use it to repair a game that loaded only in part.

Incomplete games. A game is incomplete when a vendor read, a fetch or a write failed. Its
rows so far stay written. The run goes on, and its last line prints the ``--games`` command
that loads the incomplete games again.

A long ``--reload`` can take ``--done-file``: the file lists each complete game, and a run
skips the games it lists. A run that a crash cut off therefore goes on where it stopped.

Exit codes: 0 when every game is complete; 1 when a game is incomplete, or on an uncaught
error; 2 on a usage error.

Usage (``ODDS_API_KEY`` and ``BASEBALL_DB_DSN`` come from ``.env``)::

    make load-historical-odds FLAGS="--seasons 2024 --max-games 200"
    # The nightly pass (operations/jobs/nightly_closing_lines.sh):
    python -m betting.historical_loader --seasons 2025 2026
    python -m betting.historical_loader --games 746437 746438
    python -m betting.historical_loader --seasons 2024 --no-game-odds --prop-stats singles doubles
    python -m betting.historical_loader --seasons 2024 --max-games 20 --book draftkings
    python -m betting.historical_loader --seasons 2024 --reload \
        --done-file results/odds_load/odds_load_2024.done
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import math
import os
from collections import Counter
from pathlib import Path
from typing import Any

import asyncpg

from betting.bettingpros.fetch_odds import BettingProsOddsProvider
from betting.find_prop_players import players_from_lineup
from betting.load_odds_to_db import game_offers, prop_offers, write_offers
from betting.markets import (
    BOOK_NAMES,
    GAME_MARKET_TYPES,
    PROP_STATS,
    book_display_name,
    resolve_book,
)
from betting.validate_odds import RefusalTally
from db.dsn import require_dsn

log = logging.getLogger("betting.historical_loader")

#: How long the provider keeps a market's offers. A finished game's lines do not move, so one
#: fetch per market serves every player of the game (the live service keeps them 30 s).
OFFERS_CACHE_TTL_S = 600.0

#: The run warns when the load guard refuses more than this share of the rows.
REFUSAL_WARN_SHARE = 0.05

#: The exit code of a run that left a game incomplete.
EXIT_INCOMPLETE = 1

#: A game counts as tried once one of its rows was fetched or seen again this many days after
#: the game date. A game that no book priced therefore gets two nightly tries, not one every night.
TRIED_AFTER_DAYS = 2


# ---------------------------------------------------------------------------
# The options
# ---------------------------------------------------------------------------


def _book(text: str) -> str:
    """The book that ``--book`` names; an unknown name is a usage error."""
    book = resolve_book(text)
    if book is None:
        known = ", ".join(sorted(BOOK_NAMES))
        raise argparse.ArgumentTypeError(f"unknown book {text!r}. Known names: {known}")
    return book


def _retries(text: str) -> int:
    """``--retries``: a whole number, 0 or more."""
    if not text.isdigit():
        raise argparse.ArgumentTypeError(f"must be a whole number, 0 or more, not {text!r}")
    return int(text)


def _seconds(text: str) -> float:
    """``--retry-wait``: a positive number of seconds."""
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise argparse.ArgumentTypeError(f"must be a positive number of seconds, not {text}")
    return value


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Load the closing odds of finished games.")
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--seasons", type=int, nargs="+", help="Load the games of these seasons.")
    which.add_argument(
        "--games",
        type=int,
        nargs="+",
        metavar="GAME_PK",
        help="Load these Final games again, whatever they already hold.",
    )
    p.add_argument(
        "--reload",
        action="store_true",
        help="Load every Final game of the seasons. Default: only the games missing odds.",
    )
    p.add_argument("--max-games", type=int, metavar="N", help="Stop after N games (a smoke run).")
    p.add_argument("--no-props", action="store_true", help="Load the game markets only.")
    p.add_argument("--no-game-odds", action="store_true", help="Load the props only.")
    p.add_argument(
        "--prop-stats",
        nargs="+",
        choices=PROP_STATS,
        default=PROP_STATS,
        metavar="PROP_STAT",
        help=f"Load only these prop markets: {', '.join(PROP_STATS)}. Default: all.",
    )
    p.add_argument(
        "--game-markets",
        nargs="+",
        choices=GAME_MARKET_TYPES,
        default=GAME_MARKET_TYPES,
        metavar="MARKET_TYPE",
        help=f"Load only these game markets: {', '.join(GAME_MARKET_TYPES)}. Default: all.",
    )
    p.add_argument(
        "--book",
        type=_book,
        metavar="NAME",
        help="Load only this book's rows (for example draftkings). Default: every book.",
    )
    p.add_argument(
        "--done-file",
        type=Path,
        metavar="PATH",
        help="Skip the games this file lists, and add each complete game to it.",
    )
    p.add_argument(
        "--retries",
        type=_retries,
        default=3,
        metavar="N",
        help="Retry a vendor read that fails for a passing reason (a time-out, HTTP 429 or "
        "5xx) up to N times. Default: %(default)s.",
    )
    p.add_argument(
        "--retry-wait",
        type=_seconds,
        default=5.0,
        metavar="SECONDS",
        help="The wait before the first retry; it doubles each time, up to 60 s. "
        "Default: %(default)s.",
    )
    args = p.parse_args(argv)
    if args.no_props and args.no_game_odds:
        p.error("--no-props with --no-game-odds leaves nothing to load")
    return args


# ---------------------------------------------------------------------------
# Which games
# ---------------------------------------------------------------------------


def _missing_odds_sql(args: argparse.Namespace, params: list[Any]) -> str:
    """The condition that keeps only the games missing odds; adds its values to ``params``.

    A game is missing odds when it has no closing row in a table the run writes, for the
    run's markets and book. Props count only for a game with lineup rows, because the loader
    finds the players there. A game the loader already tried is never missing
    (:data:`TRIED_AFTER_DAYS`; the live service's rows are all from game day).
    """

    def bind(value: Any) -> str:
        params.append(value)
        return f"${len(params)}"

    book = f" AND t.book = {bind(args.book)}" if args.book else ""
    missing: list[str] = []
    tried: list[str] = []

    def check(table: str, column: str, markets: list[str], only_if: str = "") -> None:
        rows = f"EXISTS (SELECT 1 FROM {table} t WHERE t.game_pk = g.game_pk{book}"
        missing.append(
            f"({only_if}NOT {rows} AND t.line_type = 'closing'"
            f" AND t.{column} = ANY({bind(list(markets))})))"
        )
        tried.append(
            f"{rows} AND COALESCE(t.last_seen_at, t.fetched_at) >= g.game_date + {TRIED_AFTER_DAYS})"
        )

    if not args.no_game_odds:
        check("raw.game_odds", "market_type", args.game_markets)
    if not args.no_props:
        has_lineup = "EXISTS (SELECT 1 FROM raw.game_lineups l WHERE l.game_pk = g.game_pk) AND "
        check("raw.prop_odds", "prop_stat", args.prop_stats, has_lineup)
    return f"({' OR '.join(missing)}) AND NOT ({' OR '.join(tried)})"


async def _find_games(conn: Any, args: argparse.Namespace) -> list[int]:
    """The game_pk of each Final game this run loads, in order. Final means both scores are in."""
    params: list[Any] = [args.games or args.seasons]
    where = f"{'g.game_pk' if args.games else 'g.season'} = ANY($1)"
    if not (args.games or args.reload):
        where += f" AND {_missing_odds_sql(args, params)}"
    rows = await conn.fetch(
        f"""
        SELECT g.game_pk
        FROM raw.games g
        WHERE g.status = 'Final'
          AND g.home_score_final IS NOT NULL AND g.away_score_final IS NOT NULL
          AND {where}
        ORDER BY g.game_pk
        """,
        *params,
    )
    games = [int(row["game_pk"]) for row in rows]
    unknown = sorted(set(args.games or ()) - set(games))
    if unknown:
        log.warning("not a Final game in raw.games, skipped: %s", _join(unknown))
    return games


def read_done_file(path: Path) -> set[int]:
    """The games a ``--done-file`` lists, one game_pk per line; empty when it does not exist.

    A line that is not a whole number is ignored: a crash can cut the last line short, and
    its game is then loaded again.
    """
    if not path.exists():
        return set()
    return {int(line) for line in path.read_text(encoding="utf-8").split() if line.isdigit()}


def append_done(path: Path, game_pk: int) -> None:
    """Add one complete game to the ``--done-file``, forced to disk before the next game."""
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"{game_pk}\n")
        fh.flush()
        os.fsync(fh.fileno())


# ---------------------------------------------------------------------------
# The load
# ---------------------------------------------------------------------------


async def _load_game(
    conn: Any,
    provider: BettingProsOddsProvider,
    game_pk: int,
    args: argparse.Namespace,
    *,
    tally: RefusalTally,
    written_by_book: Counter[str],
) -> tuple[int, int, str]:
    """Load one game; returns its game rows, its prop rows and what failed (``""`` = complete)."""
    # A stored failed lookup would hide a gap: this game would lose the player with no new
    # failure counted.
    provider.forget_failed_lookups()
    reads_failed_before = provider.read_failures
    failures: Counter[str] = Counter()

    async def write(offers: list[Any]) -> int:
        return await write_offers(
            conn,
            game_pk,
            offers,
            tally=tally,
            book=args.book,
            failures=failures,
            written_by_book=written_by_book,
        )

    game_rows = prop_rows = 0
    if not args.no_game_odds:
        game_rows = await write(
            game_offers(
                provider,
                game_pk,
                line_type="closing",
                game_markets=args.game_markets,
                failures=failures,
            )
        )
    if not args.no_props:
        players = await players_from_lineup(conn, game_pk)
        if not players:
            log.info("game %s has no lineup rows, so no props", game_pk)
        prop_rows = await write(
            prop_offers(
                provider,
                game_pk,
                players,
                line_type="closing",
                prop_stats=args.prop_stats,
                failures=failures,
            )
        )
    counts = {"vendor reads": provider.read_failures - reads_failed_before}
    counts |= {"fetches": failures["fetch"], "writes": failures["write"]}
    failed = "; ".join(f"failed {kind}: {n}" for kind, n in counts.items() if n)
    return game_rows, prop_rows, failed


def _join(games: list[int]) -> str:
    return " ".join(str(game_pk) for game_pk in games)


async def run(args: argparse.Namespace) -> int:
    """Load the games ``args`` picks and report; returns the exit code."""
    provider = BettingProsOddsProvider(
        offers_cache_ttl_s=OFFERS_CACHE_TTL_S,
        max_retries=args.retries,
        retry_wait_s=args.retry_wait,
    )
    log.info("options: %s", vars(args))
    tally = RefusalTally()
    written_by_book: Counter[str] = Counter()
    game_rows = prop_rows = 0
    incomplete: list[int] = []
    pool = await asyncpg.create_pool(require_dsn(), min_size=1, max_size=4)
    try:
        games = await _find_games(pool, args)
        if args.done_file:
            done = read_done_file(args.done_file)
            log.info("%s lists %d finished games", args.done_file, len(done))
            games = [game_pk for game_pk in games if game_pk not in done]
        games = games[: args.max_games]
        log.info("%d games to load", len(games))
        if not games:
            return 0
        for count, game_pk in enumerate(games, start=1):
            n_game, n_prop, failed = await _load_game(
                pool, provider, game_pk, args, tally=tally, written_by_book=written_by_book
            )
            game_rows += n_game
            prop_rows += n_prop
            if failed:
                incomplete.append(game_pk)
                log.warning("game %s is incomplete (%s)", game_pk, failed)
            elif args.done_file:
                append_done(args.done_file, game_pk)
            if count % 25 == 0:
                log.info(
                    "%d/%d games: %d game rows, %d prop rows, %d refused",
                    count,
                    len(games),
                    game_rows,
                    prop_rows,
                    tally.refused,
                )
    finally:
        await pool.close()

    log.info("loaded %d games: %d game rows, %d prop rows", len(games), game_rows, prop_rows)
    log.info("%s", tally.summary())
    by_book = (f"{book_display_name(book)} {n}" for book, n in written_by_book.most_common())
    log.info("rows by book: %s", ", ".join(by_book) or "none")
    tally.warn_if_share_above(REFUSAL_WARN_SHARE, log)
    if incomplete:
        log.warning(
            "%d incomplete games. To load them again: python -m betting.historical_loader --games %s",
            len(incomplete),
            _join(incomplete),
        )
        return EXIT_INCOMPLETE
    log.info("every game is complete")
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    return asyncio.run(run(parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
