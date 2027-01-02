"""List the players whose props a game needs.

Each function reads the players from one place:

- :func:`players_from_schedule`: the schedule entry, before first pitch.
- :func:`players_from_game_state`: the live game state, once the game has started.
- :func:`players_from_lineup`: ``raw.game_lineups``, for a finished game.

Every player is asked for every prop market (:func:`betting.load_odds_to_db.prop_offers`),
so no function looks at his position.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


def _unique_ids(player_ids: Iterable[Any]) -> list[int]:
    """The ids in order, each one once, without the missing ones."""
    return list(dict.fromkeys(int(player_id) for player_id in player_ids if player_id))


def players_from_schedule(game: Mapping[str, Any]) -> list[int]:
    """The players of a game that has not started, from its schedule entry.

    Each side's probable pitcher, then the two posted lineups. Before the lineups are
    posted the list holds the probable pitchers only; it is empty when neither is known.
    """
    teams = game.get("teams") or {}
    lineups = game.get("lineups") or {}
    pitchers = [(teams.get(side) or {}).get("probablePitcher") or {} for side in ("home", "away")]
    hitters = [
        player or {}
        for side in ("homePlayers", "awayPlayers")
        for player in lineups.get(side) or []
    ]
    return _unique_ids(player.get("id") for player in pitchers + hitters)


def players_from_game_state(game_state: Mapping[str, Any]) -> list[int]:
    """The players of a live game: the pitcher on the mound, then both lineups."""
    hitters = [
        entry.get("player_id")
        for side in ("home_lineup", "away_lineup")
        for entry in game_state.get(side) or []
    ]
    return _unique_ids([game_state.get("current_pitcher_id"), *hitters])


async def players_from_lineup(conn: Any, game_pk: int) -> list[int]:
    """The players of a finished game, from ``raw.game_lineups``."""
    rows = await conn.fetch(
        "SELECT DISTINCT player_id FROM raw.game_lineups WHERE game_pk = $1 ORDER BY player_id",
        game_pk,
    )
    return [int(row["player_id"]) for row in rows]
