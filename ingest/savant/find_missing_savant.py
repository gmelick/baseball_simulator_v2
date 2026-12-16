"""Find step: the Savant numbers the database lacks. Every answer comes from the database.

The nightly load (``load_nightly.py``) asks two questions:

- **Which days of pitch tracking?** Every day with an incomplete game: a Final
  regular-season game with fewer tracking rows than pitches in ``raw.pitches``.
  Savant never holds fewer (7,288 games of 2024 to 2026 checked), so a shortfall is
  a gap. A suspended game finished weeks later shows up the same way. Every game
  day of the last ``RELOAD_DAYS`` days loads again too: Savant can fill a pitch's
  measurements after its row exists.
- **Which seasons of a board?** A board holds season totals, so it is stale while
  its season still plays. A season is pulled until ``SETTLE_DAYS`` days after its
  last regular-season game. The newest ``scraped_at`` of the table says when the
  last pull ran.

In the offseason both answers are empty, so a winter run reads no Savant page.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta

#: The last days that every run loads again.
RELOAD_DAYS = 3

#: The days after a season's last regular-season game that a pull must reach.
#: A pull on the next morning can come before Savant's own update.
SETTLE_DAYS = 2


def regular_season_days(conn, season: int) -> list[date]:
    """Return the days of ``season`` with a Final regular-season game, in order.

    The pitch export is asked for the regular season only (``hfGT=R|``), so any
    other day is a request that returns nothing.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT game_date FROM raw.games "
            "WHERE season = %s AND game_type = 'R' AND status = 'Final' ORDER BY game_date",
            (season,),
        )
        return [r[0] for r in cur.fetchall()]


def tracked_days(conn, season: int) -> set[date]:
    """Return the days of ``season`` that already have tracking rows."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT game_date FROM raw.savant_pitch_tracking WHERE season = %s",
            (season,),
        )
        return {r[0] for r in cur.fetchall()}


#: The days with a Final regular-season game whose tracking is short. A game with
#: no pitch loaded yet counts as short while it has no tracking row.
_SHORT_DAYS_SQL = """
    SELECT DISTINCT g.game_date
      FROM raw.games g
      LEFT JOIN (SELECT game_pk, COUNT(*) AS n FROM raw.pitches
                  WHERE season = %(season)s GROUP BY game_pk) p USING (game_pk)
      LEFT JOIN (SELECT game_pk, COUNT(*) AS n FROM raw.savant_pitch_tracking
                  WHERE season = %(season)s GROUP BY game_pk) t USING (game_pk)
     WHERE g.season = %(season)s AND g.game_type = 'R' AND g.status = 'Final'
       AND COALESCE(t.n, 0) < GREATEST(COALESCE(p.n, 0), 1)
"""


def days_with_a_short_game(conn, seasons: Iterable[int]) -> set[date]:
    """Return the days of ``seasons`` with a game that has fewer tracking rows than pitches."""
    days: set[date] = set()
    for season in seasons:
        with conn.cursor() as cur:
            cur.execute(_SHORT_DAYS_SQL, {"season": season})
            days |= {r[0] for r in cur.fetchall()}
    return days


def reload_window_start(today: date) -> date:
    """Return the first day of the window that every run loads again."""
    return today - timedelta(days=RELOAD_DAYS)


def tracking_days_to_load(conn, seasons: Iterable[int], today: date) -> list[date]:
    """Return the days of ``seasons`` with a short game, and the recent game days, in order."""
    seasons = list(seasons)
    window_start = reload_window_start(today)
    recent = {
        day
        for season in seasons
        for day in regular_season_days(conn, season)
        if day >= window_start
    }
    return sorted(days_with_a_short_game(conn, seasons) | recent)


def season_spans(conn, seasons: Iterable[int]) -> dict[int, tuple[date, date]]:
    """Return each season's first and last day with a Final regular-season game.

    A season with no such game is left out.
    """
    days = {season: regular_season_days(conn, season) for season in seasons}
    return {season: (played[0], played[-1]) for season, played in days.items() if played}


def seasons_to_pull(conn, table: str, spans: dict[int, tuple[date, date]]) -> list[int]:
    """Return the seasons of ``spans`` whose rows in ``table`` can still change.

    A season is due when ``table`` has no row of it, or when the newest pull ran
    less than ``SETTLE_DAYS`` days after the season's last game. ``table`` is a
    constant of this package, never an input.
    """
    if not spans:
        return []
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT season, MAX((scraped_at AT TIME ZONE 'UTC')::date) FROM {table} "
            "WHERE season = ANY(%s) GROUP BY season",
            (list(spans),),
        )
        last_pulls = dict(cur.fetchall())
    return [
        season
        for season, (_, last_game) in spans.items()
        if season not in last_pulls or last_pulls[season] < last_game + timedelta(days=SETTLE_DAYS)
    ]
