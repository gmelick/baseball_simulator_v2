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
   still reads unavailable.
3. Fetch (``fetch_rosters.py``): each game's date and teams, then each team's
   active roster and injured list (IL) on that date.
4. Check (``decide_availability.py``): one row per pitcher, available or not,
   with the reason.
5. Write (:func:`_persist`): upsert the rows. A second run refreshes them.
6. Record: log the rows stored and the games. A failed game logs a warning,
   and the run goes on. The command exits 0.

The tests stub the network read (``fetch_rosters._mlb_get``) and the write
(:func:`_persist`). Run it (``--dsn`` defaults to ``BASEBALL_DB_DSN``; a season
reads the network for every game, so it is slow)::

    python -m ingest.bullpens.load_bullpen_availability --seasons 2024 --duckdb /data/baseball_sim.duckdb
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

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

log = logging.getLogger(__name__)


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
    resolve, writes nothing.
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
) -> int:
    """Build and store the availability of every game in ``workload_records``.

    ``workload_records`` is the whole :func:`compute_bullpen_workload` output,
    as records. ``pg_dsn`` is the Postgres DSN of the write, ``rest_pitches_3d``
    the ``recent_use`` threshold and ``timeout`` the HTTP time-out in seconds
    per MLB read. A failed game logs a warning, and the run goes on. Returns
    the rows stored.
    """
    by_game, timeline = _group_by_game(workload_records)
    meta_cache: dict[int, _GameMeta | None] = {}
    total = 0
    for game_pk, recs in by_game.items():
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
        except Exception as exc:  # noqa: BLE001
            log.warning("SIM-433: ingest failed for game_pk %s: %s", game_pk, exc)
    log.info("SIM-433: persisted %d availability rows across %d games.", total, len(by_game))
    return total


def _persist(rows: list[AvailabilityRow], pg_dsn: str | None) -> None:
    """Write step: upsert the rows into ``raw.game_bullpen_availability``.

    The tests stub this database seam. A second run refreshes a row.
    Raises ``RuntimeError`` when ``pg_dsn`` is unset.
    """
    if not rows:
        return
    if not pg_dsn:
        raise RuntimeError(
            "_persist needs a pg_dsn — set BASEBALL_DB_DSN or override _persist (tests do)."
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
    """The command-line entry point. Returns the exit code."""
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser(description="SIM-433 bullpen availability ingest")
    ap.add_argument("--seasons", nargs="+", type=int, required=True)
    ap.add_argument("--dsn", default="", help="Postgres DSN (default: BASEBALL_DB_DSN).")
    ap.add_argument("--duckdb", required=True, help="Path to the DuckDB profile file")
    ap.add_argument("--rest-pitches-3d", type=int, default=REST_PITCHES_3D)
    args = ap.parse_args(argv)
    args.dsn = args.dsn or require_dsn()

    records = _load_workload_records(args.duckdb, args.dsn, args.seasons)
    load_availability(records, pg_dsn=args.dsn, rest_pitches_3d=args.rest_pitches_3d)
    return 0


if __name__ == "__main__":  # pragma: no cover — CLI
    raise SystemExit(main())
