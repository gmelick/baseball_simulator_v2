"""Run: record which pitchers each team can use in each game, in ``raw.game_bullpen_availability``.

``raw.game_lineups`` records who played, not who could play. The manager usage
profile needs both: a reliever the manager held back differs from one who
could not pitch. The run writes one row for every pitcher on each team's
roster, used or not.

The steps, in the order the run calls them:

1. Parse (``compute_workload.py``): each pitcher's rest and recent pitches in
   each game he pitched, from ``raw.pitches``.
2. Find (:func:`_group_by_game`): the games of those workload records, and
   each pitcher's appearance timeline. An arm who did not pitch in a game
   takes his rest from the timeline, so an unused arm who threw yesterday
   still reads unavailable. With ``--missing``, :func:`_games_to_load` drops
   the games that already have rows; the timeline keeps them.
3. Fetch (``fetch_rosters.py``): each game's date and teams, then each team's
   active roster and injured list (IL) on that date.
4. Check (``decide_availability.py``): one row per pitcher, available or not,
   with the reason.
5. Write (:func:`_persist`): upsert the rows. A second run refreshes them.
6. Record: log the rows stored and the failed games. A failed game stores
   nothing, and the run goes on. ``MAX_OUTAGES_IN_A_ROW`` games in a row that
   get no answer stop the run. The command exits 1 when a game failed.

The ``nightly-bullpen`` scheduler job runs ``--missing`` at 07:30 UTC, all year
(``deploy/ofelia/config.ini``). A failed game has no rows, so the next night
loads it again.

The tests stub the network read (``fetch_rosters._mlb_get``) and the write
(:func:`_persist`). The address comes from ``BASEBALL_DB_DSN``, or ``--dsn``::

    # every game of last season and this one that has no rows
    python -m ingest.bullpens.load_bullpen_availability --missing
    # every game of a season, stored or not: five reads a game, so it is slow
    python -m ingest.bullpens.load_bullpen_availability --seasons 2024
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Iterable, Mapping, Set
from datetime import UTC, date, datetime
from typing import Any, NamedTuple

from db.dsn import require_dsn
from ingest.bullpens.compute_workload import _as_date, _load_workload_records
from ingest.bullpens.decide_availability import REST_PITCHES_3D, AvailabilityRow, build_rows
from ingest.bullpens.fetch_rosters import (
    MLB_TIMEOUT_S,
    PitcherStatus,
    _fetch_team_pitchers,
    _GameMeta,
    _resolve_game_meta,
)
from ingest.command_log import set_up_command_log
from ingest.games.find_missing_games import default_seasons
from ingest.mlb.client import is_transient

log = logging.getLogger(__name__)

#: The days before a game whose pitches decide an arm's availability
#: (``compute_workload.py``: the pitches of the last 3 days).
REST_WINDOW_DAYS = 3

#: One read takes at most about 70 seconds to fail: four tries of 15 seconds.
MAX_OUTAGES_IN_A_ROW = 5


class LoadCounts(NamedTuple):
    """What one run did: the rows stored and the games that failed."""

    rows: int
    failed_games: tuple[int, ...]


def _group_by_game(
    workload_records: Iterable[Mapping[str, Any]],
) -> tuple[dict[int, list[Mapping[str, Any]]], dict[int, list[tuple[date, int]]]]:
    """Find step: the workload records of each game, and each pitcher's appearance timeline.

    The timeline maps a pitcher id to his ``(date, pitches)`` appearances over
    all the records.
    """
    by_game: dict[int, list[Mapping[str, Any]]] = {}
    timeline: dict[int, list[tuple[date, int]]] = {}
    for rec in workload_records:
        pid = int(rec["pitcher_id"])
        d = _as_date(rec.get("game_date"))
        if d is not None:
            timeline.setdefault(pid, []).append((d, int(rec.get("pitches_in_game") or 0)))
        by_game.setdefault(int(rec["game_pk"]), []).append(rec)
    return by_game, timeline


def _games_with_rows(pg_dsn: str, seasons: list[int]) -> set[int]:
    """Find step: the games of ``seasons`` that already have availability rows."""
    import psycopg2

    conn = psycopg2.connect(pg_dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT a.game_pk FROM raw.game_bullpen_availability a "
                "JOIN raw.games g USING (game_pk) WHERE g.season = ANY(%s)",
                (seasons,),
            )
            return {int(r[0]) for r in cur.fetchall()}
    finally:
        conn.close()


def _games_to_load(by_game: Mapping[int, list[Mapping[str, Any]]], stored: Set[int]) -> list[int]:
    """Find step of ``--missing``: the games with no rows, and the stored games they change.

    A game loaded late (a suspended game, or one whose load had failed) changes
    the recent pitches of its arms. So each stored game of the same two teams in
    the next ``REST_WINDOW_DAYS`` days is built again.
    """
    played = {
        pk: (_as_date(recs[0].get("game_date")), {int(r["team_id"]) for r in recs})
        for pk, recs in by_game.items()
    }
    late = [played[pk] for pk in by_game if pk not in stored]

    def is_changed(pk: int) -> bool:
        day, teams = played[pk]
        return any(
            day is not None
            and late_day is not None
            and 0 < (day - late_day).days <= REST_WINDOW_DAYS
            and not teams.isdisjoint(late_teams)
            for late_day, late_teams in late
        )

    return [pk for pk in by_game if pk not in stored or is_changed(pk)]


def load_game_availability(
    game_pk: int,
    workload: Iterable[Mapping[str, Any]],
    timeline: Mapping[int, Iterable[tuple[date, int]]] | None = None,
    *,
    meta_cache: dict[int, _GameMeta | None] | None = None,
    pg_dsn: str | None = None,
    rest_pitches_3d: int = REST_PITCHES_3D,
    timeout: float = MLB_TIMEOUT_S,
) -> list[AvailabilityRow]:
    """Build and store the availability rows of one game. Returns the rows.

    The function reads the rosters of both teams of the schedule, not only of
    the teams that pitched. ``timeline`` maps a pitcher id to his
    ``(date, pitches)`` appearances. ``meta_cache`` holds the schedule answers
    of the run. A game with no workload rows, or whose schedule entry does not
    resolve, writes nothing. A failed read raises, and the game writes nothing.
    """
    records = list(workload)
    if not records:
        return []
    if meta_cache is None:
        meta_cache = {}
    meta = _resolve_game_meta(game_pk, meta_cache, timeout)
    if meta is None:
        log.warning("SIM-433: skipping game_pk %s — unresolved meta.", game_pk)
        return []
    # Both teams of the schedule, plus any workload team as a guard.
    team_ids = {meta.home_team_id, meta.away_team_id} | {int(r["team_id"]) for r in records}
    roster_by_team: dict[int, dict[int, PitcherStatus]] = {}
    for team_id in team_ids:
        roster_by_team[team_id] = _fetch_team_pitchers(team_id, meta.date, timeout)
    rows = build_rows(
        game_pk,
        records,
        roster_by_team,
        timeline=timeline,
        game_date=_as_date(meta.date),
        rest_pitches_3d=rest_pitches_3d,
    )
    _persist(rows, pg_dsn)
    return rows


def load_availability(
    workload_records: Iterable[Mapping[str, Any]],
    *,
    pg_dsn: str | None = None,
    rest_pitches_3d: int = REST_PITCHES_3D,
    timeout: float = MLB_TIMEOUT_S,
    stored_games: Set[int] = frozenset(),
) -> LoadCounts:
    """Build and store the availability of the games in ``workload_records``.

    ``workload_records`` is the whole :func:`compute_bullpen_workload` output,
    as records. ``pg_dsn`` is the Postgres DSN of the write, ``rest_pitches_3d``
    the ``recent_use`` threshold and ``timeout`` the HTTP time-out in seconds
    per MLB read. ``stored_games`` already have rows: :func:`_games_to_load`
    drops them, and their appearances still count toward each arm's rest. A
    game that stores no row is a failed game. Returns the rows stored and the
    failed games.
    """
    by_game, timeline = _group_by_game(workload_records)
    games = {pk: by_game[pk] for pk in _games_to_load(by_game, stored_games)}
    log.info("%d game(s) to load, %d up to date.", len(games), len(by_game) - len(games))
    meta_cache: dict[int, _GameMeta | None] = {}
    total = 0
    failed: list[int] = []
    outages_in_a_row = 0
    for number, (game_pk, recs) in enumerate(games.items(), 1):
        try:
            rows = load_game_availability(
                game_pk,
                recs,
                timeline,
                meta_cache=meta_cache,
                pg_dsn=pg_dsn,
                rest_pitches_3d=rest_pitches_3d,
                timeout=timeout,
            )
            total += len(rows)
            outages_in_a_row = 0
            if not rows:
                failed.append(game_pk)
        except Exception as exc:  # noqa: BLE001 - one game must not stop the others
            log.warning("SIM-433: ingest failed for game_pk %s: %s", game_pk, exc)
            failed.append(game_pk)
            outages_in_a_row = outages_in_a_row + 1 if is_transient(exc) else 0
            if outages_in_a_row == MAX_OUTAGES_IN_A_ROW:
                log.error(
                    "The MLB Stats API gave no answer for %d games in a row: the run stops "
                    "with %d game(s) not tried.",
                    outages_in_a_row,
                    len(games) - number,
                )
                break
    log.info("SIM-433: stored %d availability rows; %d game(s) failed.", total, len(failed))
    return LoadCounts(total, tuple(failed))


def _persist(rows: list[AvailabilityRow], pg_dsn: str | None) -> None:
    """Write step: upsert the rows into ``raw.game_bullpen_availability``.

    The tests stub this database seam. A second run refreshes a row.
    Raises ``RuntimeError`` when ``pg_dsn`` is unset.
    """
    if not rows:
        return
    if not pg_dsn:
        raise RuntimeError(
            "_persist needs a pg_dsn — set BASEBALL_DB_DSN or stub _persist (tests do)."
        )
    import psycopg2
    from psycopg2.extras import execute_values

    sql = """
            INSERT INTO raw.game_bullpen_availability (
                game_pk, team_id, pitcher_id, available, reason,
                days_rest, pitches_last_3d, back_to_back, is_starter, source
            ) VALUES %s
            ON CONFLICT (game_pk, team_id, pitcher_id) DO UPDATE SET
                available       = EXCLUDED.available,
                reason          = EXCLUDED.reason,
                days_rest       = EXCLUDED.days_rest,
                pitches_last_3d = EXCLUDED.pitches_last_3d,
                back_to_back    = EXCLUDED.back_to_back,
                is_starter      = EXCLUDED.is_starter,
                source          = EXCLUDED.source,
                updated_at      = NOW()
        """
    conn = psycopg2.connect(pg_dsn)
    try:
        with conn, conn.cursor() as cur:
            execute_values(cur, sql, [r.as_tuple() for r in rows])
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    """The command-line entry point. Returns 1 when a game failed."""
    set_up_command_log()
    ap = argparse.ArgumentParser(description="Record which pitchers each team could use.")
    ap.add_argument("--seasons", nargs="+", type=int, help="with --missing: last season and this")
    ap.add_argument("--missing", action="store_true", help="load only the games with no rows")
    ap.add_argument("--dsn", default="", help="Postgres DSN (default: BASEBALL_DB_DSN).")
    ap.add_argument("--rest-pitches-3d", type=int, default=REST_PITCHES_3D)
    args = ap.parse_args(argv)
    if not args.seasons and not args.missing:
        ap.error("give --seasons, or --missing")
    dsn = args.dsn or require_dsn()
    seasons = args.seasons or default_seasons(datetime.now(UTC).date())

    stored = _games_with_rows(dsn, seasons) if args.missing else set()
    records = _load_workload_records(dsn, seasons)
    counts = load_availability(
        records, pg_dsn=dsn, rest_pitches_3d=args.rest_pitches_3d, stored_games=stored
    )
    if counts.failed_games:
        log.error("%d game(s) failed: %s", len(counts.failed_games), counts.failed_games[:20])
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover — CLI
    sys.exit(main())
