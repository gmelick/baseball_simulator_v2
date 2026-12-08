"""Run by hand: load the official box score of games already in ``raw.games``.

The game loader writes ``raw.game_player_stats`` and ``raw.game_bullpen`` for each
game it loads. This backfill fills the same two tables for older games. It reads
the box score (:class:`BoxscoreIngest`), parses it (``parse_box_score``) and
writes it (``write_box_score``).

    python -m ingest.games.backfill_box_scores --seasons 2024 --max-games 200
    python -m ingest.games.backfill_box_scores --game-pks 746437 746438
    python -m ingest.games.backfill_box_scores --seasons 2024 --no-only-missing   # refresh
    python -m ingest.games.backfill_box_scores --seasons 2024 --bullpen-only

The backfill sends one MLB request per game, ``--sleep`` seconds apart.
``--only-missing`` (the default) skips a game that has rows. The run logs and
counts a failed game; five failures in a row stop it
(``--max-consecutive-failures``, 0 = never). The exit code is 1 when the run
stops early, or when it writes nothing and a game fails.

:meth:`BoxscoreIngest._mlb_get` is the one network seam the tests stub.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from db.dsn import require_dsn
from ingest.games.parse_box_score import parse_boxscore, parse_bullpen_listing
from ingest.games.write_box_score import persist, persist_bullpen
from ingest.mlb import client as mlb_client
from ingest.mlb.client import RetryPolicy

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The fetch wrapper
# ---------------------------------------------------------------------------


@dataclass
class BoxscoreIngest:
    """Fetch the official box score of one game.

    ``timeout`` is the HTTP time-out in seconds per call. ``max_attempts``
    counts every attempt, the first included. A transient failure (a time-out,
    a 429 or a 5xx) retries by :class:`~ingest.mlb.client.RetryPolicy`; any
    other 4xx is the final answer for that game. ``backoff`` is the wait in
    seconds before the second attempt, and it doubles on each later attempt.
    """

    timeout: float = 15.0
    max_attempts: int = 4
    backoff: float = 1.0

    # ----------------------------------------------------------------- network
    def _mlb_get(self, path: str, params: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """GET an MLB Stats API endpoint (the network seam the tests stub)."""
        return mlb_client.get_json(
            f"{mlb_client.API_V1}/{path}",
            params,
            headers={"User-Agent": "baseball-sim/SIM-545"},
            timeout_s=self.timeout,
            policy=RetryPolicy(retries=self.max_attempts - 1, first_wait_s=self.backoff),
            logger=log,
            label="The box-score load",
        )

    def fetch_boxscore(self, game_pk: int) -> dict[str, Any]:
        """Fetch ``/game/{game_pk}/boxscore`` and return its ``teams`` dict.

        Raises ``ValueError`` when the response has no ``teams`` dict.
        """
        payload = self._mlb_get(f"game/{int(game_pk)}/boxscore")
        teams = payload.get("teams")
        if not isinstance(teams, dict):
            raise ValueError(f"boxscore for game {game_pk} carries no 'teams' block")
        return teams


__all__ = [
    "BoxscoreIngest",
]


# ===========================================================================
# The backfill (python -m ingest.games.backfill_box_scores; the module docstring has the usage)
# ===========================================================================

#: Blank when ``BASEBALL_DB_DSN`` is unset; :func:`main` then fails through
#: ``db.dsn.require_dsn``, which names the missing variable.
DEFAULT_DSN = os.environ.get("BASEBALL_DB_DSN", "")


#: Games between progress log lines.
PROGRESS_EVERY = 100


#: Failures in a row that stop the run. One bad game is survivable. A run of
#: failures means an API outage or a schema mismatch, and the run would
#: otherwise "succeed" with nothing loaded.
DEFAULT_MAX_CONSECUTIVE_FAILURES = 5


@dataclass(frozen=True, slots=True)
class GameRef:
    """What the parser needs from ``raw.games`` for one game."""

    game_pk: int
    season: int
    game_date: date
    home_team_id: int
    away_team_id: int


@dataclass(slots=True)
class RunSummary:
    """The closing counts of a backfill run."""

    games_fetched: int = 0
    rows_written: int = 0
    games_skipped: int = 0
    failures: int = 0
    #: True when the consecutive-failure limit stopped the run early.
    aborted: bool = False

    @property
    def failed(self) -> bool:
        """The run failed as a whole: it stopped early, or it wrote nothing and a game failed."""
        return self.aborted or (self.failures > 0 and self.rows_written == 0)


def final_games_sql(
    seasons: list[int],
    max_games: int | None,
    game_pks: list[int],
    only_missing: bool,
    *,
    missing_table: str = "raw.game_player_stats",
) -> str:
    """The query of the completed games: Final, scored, ordered by game_pk.

    ``game_pks`` names the games when given; else ``seasons`` selects them.
    ``only_missing`` skips a game that already has rows in ``missing_table``:
    the box rows by default, ``raw.game_bullpen`` for the bullpen pass.
    """
    where = ["status = 'Final'", "home_score_final IS NOT NULL", "away_score_final IS NOT NULL"]
    if game_pks:
        where.append("game_pk IN (" + ", ".join(str(int(g)) for g in game_pks) + ")")
    else:
        where.append("season IN (" + ", ".join(str(int(s)) for s in seasons) + ")")
    if only_missing:
        where.append(
            f"NOT EXISTS (SELECT 1 FROM {missing_table} s WHERE s.game_pk = raw.games.game_pk)"
        )
    limit = f"LIMIT {int(max_games)}" if max_games else ""
    return f"""
        SELECT game_pk, season, game_date, home_team_id, away_team_id
        FROM raw.games
        WHERE {" AND ".join(where)}
        ORDER BY game_pk
        {limit}
    """


async def _fetch_final_games(conn: Any, args: argparse.Namespace) -> list[GameRef]:
    """The games the run loads, from ``raw.games``."""
    rows = await conn.fetch(
        final_games_sql(
            sorted({int(s) for s in args.seasons}),
            args.max_games,
            sorted({int(g) for g in args.game_pks}),
            args.only_missing,
            missing_table=("raw.game_bullpen" if args.bullpen_only else "raw.game_player_stats"),
        )
    )
    return [
        GameRef(
            game_pk=int(r["game_pk"]),
            season=int(r["season"]),
            game_date=r["game_date"],
            home_team_id=int(r["home_team_id"]),
            away_team_id=int(r["away_team_id"]),
        )
        for r in rows
    ]


async def load_game(
    ingest: BoxscoreIngest, conn: Any, ref: GameRef, *, bullpen_only: bool = False
) -> int:
    """Fetch one game's box score and upsert its rows. Returns the player rows written.

    The same fetch writes the bullpen listing (``raw.game_bullpen``).
    ``bullpen_only`` skips the player rows, for the games whose box rows are
    already loaded, and returns the listing rows written instead.
    """
    teams = await asyncio.to_thread(ingest.fetch_boxscore, ref.game_pk)
    pen_rows = parse_bullpen_listing(
        teams,
        game_pk=ref.game_pk,
        home_team_id=ref.home_team_id,
        away_team_id=ref.away_team_id,
    )
    if bullpen_only:
        return await persist_bullpen(conn, pen_rows)
    rows = parse_boxscore(
        teams,
        game_pk=ref.game_pk,
        season=ref.season,
        game_date=ref.game_date,
        home_team_id=ref.home_team_id,
        away_team_id=ref.away_team_id,
    )
    # Return the player-row count: the run counts a game with 0 as an empty box.
    written = await persist(conn, rows)
    await persist_bullpen(conn, pen_rows)
    return written


async def run(args: argparse.Namespace) -> int:
    """Run the backfill. Returns the exit code: 0, 1 when the run fails, 2 with no games named."""
    if not args.game_pks and not args.seasons:
        log.error("pass --seasons or --game-pks")
        return 2

    import asyncpg

    ingest = BoxscoreIngest(timeout=args.timeout)
    summary = RunSummary()
    conn = await asyncpg.connect(args.dsn)
    try:
        games = await _fetch_final_games(conn, args)
        log.info(
            "SIM-545 box-score backfill — %d games (only_missing=%s, sleep=%.2fs)",
            len(games),
            args.only_missing,
            args.sleep,
        )
        if not games:
            log.warning("No games to load — nothing to backfill.")
            return 0
        consecutive_failures = 0
        for i, ref in enumerate(games, start=1):
            try:
                written = await load_game(ingest, conn, ref, bullpen_only=args.bullpen_only)
            except Exception as exc:  # noqa: BLE001 — one game must never end the run
                summary.failures += 1
                consecutive_failures += 1
                log.warning(
                    "game %s failed (%d consecutive): %s", ref.game_pk, consecutive_failures, exc
                )
                limit = args.max_consecutive_failures
                if limit > 0 and consecutive_failures >= limit:
                    summary.aborted = True
                    log.error(
                        "aborting: %d consecutive game failures (last was game %s). This is a "
                        "systemic failure — an API outage or a schema mismatch — not one bad "
                        "game. Fix the cause and re-run; --only-missing skips the games written.",
                        consecutive_failures,
                        ref.game_pk,
                    )
                    break
            else:
                consecutive_failures = 0
                if written == 0:
                    summary.games_skipped += 1
                    log.info("game %s: empty box score, nothing written", ref.game_pk)
                else:
                    summary.games_fetched += 1
                    summary.rows_written += written
            if i % PROGRESS_EVERY == 0:
                log.info(
                    "  %d/%d games (%d fetched, %d rows, %d skipped, %d failed) ...",
                    i,
                    len(games),
                    summary.games_fetched,
                    summary.rows_written,
                    summary.games_skipped,
                    summary.failures,
                )
            if args.sleep > 0 and i < len(games):
                await asyncio.sleep(args.sleep)
    finally:
        await conn.close()

    log.info(
        "SIM-545 backfill complete: %d games fetched, %d rows written, %d games skipped, "
        "%d failures (re-runs refresh via ON CONFLICT DO UPDATE).",
        summary.games_fetched,
        summary.rows_written,
        summary.games_skipped,
        summary.failures,
    )
    if summary.failed:
        log.error(
            "SIM-545 backfill FAILED: %s — exit code 1.",
            "stopped early on consecutive failures"
            if summary.aborted
            else "nothing was written and at least one game failed",
        )
        return 1
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Backfill the official per-player box score for completed games (SIM-545)."
    )
    p.add_argument("--dsn", default=DEFAULT_DSN, help="Postgres DSN (completed games + writes).")
    p.add_argument("--seasons", type=int, nargs="*", default=[], help="Seasons to backfill.")
    p.add_argument("--max-games", type=int, default=None, help="Cap games (a smoke run).")
    p.add_argument("--game-pks", type=int, nargs="*", default=[], help="Load these games only.")
    p.add_argument(
        "--only-missing",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Skip games that already have rows (default on; --no-only-missing refreshes).",
    )
    p.add_argument(
        "--bullpen-only",
        action="store_true",
        help=(
            "SIM-427: write only the per-game bullpen listing (raw.game_bullpen) from the "
            "box fetch, and select the games that lack listing rows under --only-missing — "
            "the backfill for games whose box rows are already loaded."
        ),
    )
    p.add_argument("--sleep", type=float, default=0.25, help="Seconds between MLB calls.")
    p.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout per call.")
    p.add_argument(
        "--max-consecutive-failures",
        type=int,
        default=DEFAULT_MAX_CONSECUTIVE_FAILURES,
        help="Failures in a row that stop the run with exit code 1 (0 = never stop).",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """The backfill's command-line entry point. Returns the exit code."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    args = parse_args(argv)
    args.dsn = args.dsn or require_dsn()  # raises with no DSN
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
