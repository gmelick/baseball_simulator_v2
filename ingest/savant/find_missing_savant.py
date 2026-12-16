"""Find step: the Savant numbers the database lacks. Every answer comes from the database.

The nightly load (``load_nightly.py``) asks two questions:

- **Which days of pitch tracking?** Every regular-season day with a Final game and
  no tracking rows, and every game day of the last ``RELOAD_DAYS`` days. Savant can
  publish a late game after the nightly run, so a recent day is loaded again.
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


def reload_window_start(today: date) -> date:
    """Return the first day of the window that every run loads again."""
    return today - timedelta(days=RELOAD_DAYS)


def tracking_days_to_load(conn, seasons: Iterable[int], today: date) -> list[date]:
    """Return the game days of ``seasons`` with no tracking rows, and the recent ones."""
    window_start = reload_window_start(today)
    days: list[date] = []
    for season in seasons:
        tracked = tracked_days(conn, season)
        days += [
            day
            for day in regular_season_days(conn, season)
            if day not in tracked or day >= window_start
        ]
    return days


def last_game_days(conn, seasons: Iterable[int]) -> dict[int, date]:
    """Return each season's last day with a Final regular-season game; skip a season with none."""
    last = {season: regular_season_days(conn, season)[-1:] for season in seasons}
    return {season: days[0] for season, days in last.items() if days}


def seasons_to_pull(conn, table: str, last_games: dict[int, date]) -> list[int]:
    """Return the seasons of ``last_games`` whose rows in ``table`` can still change.

    A season is due when ``table`` has no row of it, or when the newest pull ran
    less than ``SETTLE_DAYS`` days after the season's last game. ``table`` is a
    constant of this package, never an input.
    """
    if not last_games:
        return []
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT season, MAX((scraped_at AT TIME ZONE 'UTC')::date) FROM {table} "
            "WHERE season = ANY(%s) GROUP BY season",
            (list(last_games),),
        )
        last_pulls = dict(cur.fetchall())
    return [
        season
        for season, last_game in last_games.items()
        if season not in last_pulls or last_pulls[season] < last_game + timedelta(days=SETTLE_DAYS)
    ]
