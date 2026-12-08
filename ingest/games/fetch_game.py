"""Fetch step: every read of the game loader, each one GET with the loader's retry policy.

The reads: the season's schedule, a game's feed, each team's coaches, a batter's
hand, a park and a person. ``_connect`` and ``_http_get`` are the two names the
tests patch; every read goes through them.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from ingest.mlb import client as mlb_client
from ingest.mlb.client import Response, RetryPolicy
from ingest.savant.fetch_savant import SavantScrapeError, _parse_savant_embedded_json

log = logging.getLogger(__name__)


#: The loader's reads: ten attempts, the first retry after two seconds.
_POLICY = RetryPolicy(retries=9, first_wait_s=2.0)


HTTP_TIMEOUT_S = 30.0


_USER_AGENT = "baseball-sim-etl/1.0 (+historical loader)"


def _http_get(url: str, params: dict | None = None) -> Response:
    """GET ``url`` with the loader's retry policy (the seam the tests patch)."""
    return mlb_client.get(
        url,
        params,
        headers={"User-Agent": _USER_AGENT},
        timeout_s=HTTP_TIMEOUT_S,
        policy=_POLICY,
        logger=log,
        label="The game loader",
    )


def _connect(url: str, params: dict | None = None) -> dict:
    """GET ``url`` and parse its JSON body (the seam the tests patch)."""
    return _http_get(url, params).json()


def fetch_schedule(params: dict) -> list[dict]:
    """Read one schedule request; return its date entries."""
    return _connect(mlb_client.SCHEDULE_URL, params)["dates"]


@dataclass
class FetchedGame:
    """What the loader reads for one game: the feed and each team's coaches."""

    feed: dict[str, Any]
    home_coaches: list[dict[str, Any]]
    away_coaches: list[dict[str, Any]]


def fetch_feed(game_pk: int) -> dict[str, Any]:
    """Read one game's live feed, with each fielder's alignment."""
    return _connect(mlb_client.GAME_FEED_URL.format(game_pk=game_pk) + "?hydrate=alignment")


def fetch_coaches(team_id: int, game_date: str) -> list[dict[str, Any]]:
    """Read a team's coaching staff on the game's date."""
    return _connect(mlb_client.COACHES_URL.format(team_id=team_id) + f"?date={game_date}").get(
        "roster", []
    )


def fetch_batter_hands(feed: dict[str, Any], batter_hand_cache: dict[int, str]) -> None:
    """Read the batting hand of each batter of the feed that the cache does not hold.

    The cache is shared across games, so each batter's hand is read once. The
    batters are read in the order of their first pitch.
    """
    for play in feed["liveData"]["plays"]["allPlays"]:
        for play_event in play["playEvents"]:
            if not play_event["isPitch"]:
                continue
            batter = play_event["offense"]["batter"]["id"]
            if batter not in batter_hand_cache:
                batter_hand_cache[batter] = _connect(
                    f"{mlb_client.MLB_BASE}{play_event['offense']['batter']['link']}"
                )["people"][0]["batSide"]["code"]


def fetch_game(game_pk: int, batter_hand_cache: dict[int, str]) -> FetchedGame:
    """Read everything the parser needs for one game.

    The order is the feed, the home coaches, the away coaches, then each batter's
    hand that ``batter_hand_cache`` lacks.
    """
    feed = fetch_feed(game_pk)
    game_date = feed["gameData"]["datetime"]["officialDate"]
    home_coaches = fetch_coaches(feed["gameData"]["teams"]["home"]["id"], game_date)
    away_coaches = fetch_coaches(feed["gameData"]["teams"]["away"]["id"], game_date)
    fetch_batter_hands(feed, batter_hand_cache)
    return FetchedGame(feed=feed, home_coaches=home_coaches, away_coaches=away_coaches)


def fetch_venue(venue_id: int, season: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read one park; return ``(dimensions, venue)``.

    ``dimensions`` is the park's row of Baseball Savant's fence distances for
    ``season``. When that page does not list the park, the park's own Savant
    page gives the row. ``venue`` is the park's MLB Stats API record, with its
    location, its field and its time zone.
    """
    resp = _http_get(
        "https://baseballsavant.mlb.com/leaderboard/statcast-park-factors"
        f"?type=dimensions&year={season}&parks=All&fenceStatType=distance"
    )
    venue_data = _parse_savant_embedded_json(resp.text, "var data = [", "}];", 2)

    dimensions = None
    for venue in venue_data:
        if venue.get("venue_id") != venue_id:
            continue
        dimensions = venue
        break

    if dimensions is None:
        resp = _http_get(
            f"https://baseballsavant.mlb.com/leaderboard/statcast-venue?venueId={venue_id}"
        )
        payload = _parse_savant_embedded_json(resp.text, "var data = {", "]};", 2)
        venues = payload.get("venues") if isinstance(payload, dict) else None
        if not venues:
            raise SavantScrapeError(
                f"statcast-venue payload for venue {venue_id} has no 'venues' entries "
                "— the page shape has changed"
            )
        dimensions = venues[0]

    data = _connect(
        mlb_client.VENUE_URL.format(venue_id=venue_id),
        params={"hydrate": "location,fieldInfo,timezone"},
    )
    return dimensions, data["venues"][0]


def fetch_person(player_id: int) -> list[dict[str, Any]]:
    """Read one person's MLB Stats API record; return the ``people`` list of the answer."""
    return _connect(mlb_client.PEOPLE_URL.format(player_id=player_id)).get("people", [])
