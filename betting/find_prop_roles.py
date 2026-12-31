"""Find the players whose props a game needs, and whether each one pitches or bats.

A pitcher is asked only for the pitcher markets and a batter only for the batter markets
(:func:`betting.load_odds_to_db.prop_offers`). Each function here reads the players from one
place:

- :func:`prop_roles_from_schedule`: the schedule entry, before first pitch.
- :func:`prop_roles_from_game_state`: the live game state, once the game has started.
- :func:`prop_roles_from_lineup`: ``raw.game_lineups``, for a finished game.

All three share one rule: a player seen in two roles is ``both``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from betting.markets import PropRole

#: The position codes of a player who pitches (TWP is a two-way player).
_PITCHER_CODES = frozenset({"P", "SP", "RP", "TWP"})


def _add_role(roles: dict[int, PropRole], player_id: Any, role: PropRole) -> None:
    """Give a player a role; a second, different role makes it ``both``. No id adds nothing."""
    if player_id:
        pid = int(player_id)
        roles[pid] = role if roles.get(pid, role) == role else "both"


def _hitter_role(position: str | None) -> PropRole:
    """The role of a player in a batting order: ``batter``, or ``both`` when he may also pitch.

    A missing position is ``both`` too, so an unknown player is asked for every market.
    """
    code = (position or "").upper()
    return "both" if not code or code in _PITCHER_CODES else "batter"


def prop_roles_from_schedule(game: Mapping[str, Any]) -> dict[int, PropRole]:
    """player_id → role for a game that has not started, from its schedule entry.

    Reads each side's probable pitcher, then the two posted lineups. Before the lineups are
    posted the map holds the probable pitchers only; it is empty when neither is known.
    """
    roles: dict[int, PropRole] = {}
    teams = game.get("teams") or {}
    for side in ("home", "away"):
        pitcher = (teams.get(side) or {}).get("probablePitcher") or {}
        _add_role(roles, pitcher.get("id"), "pitcher")
    lineups = game.get("lineups") or {}
    for key in ("homePlayers", "awayPlayers"):
        for player in lineups.get(key) or []:
            position = ((player or {}).get("primaryPosition") or {}).get("abbreviation")
            _add_role(roles, (player or {}).get("id"), _hitter_role(position))
    return roles


def prop_roles_from_game_state(game_state: Mapping[str, Any]) -> dict[int, PropRole]:
    """player_id → role for a live game: the pitcher on the mound and both lineups."""
    roles: dict[int, PropRole] = {}
    _add_role(roles, game_state.get("current_pitcher_id"), "pitcher")
    for side in ("home_lineup", "away_lineup"):
        for entry in game_state.get(side) or []:
            _add_role(roles, entry.get("player_id"), _hitter_role(entry.get("position")))
    return roles


async def prop_roles_from_lineup(conn: Any, game_pk: int) -> dict[int, PropRole]:
    """player_id → role for a finished game, from ``raw.game_lineups``.

    The table holds the position each starter played, so ``P`` is the only pitcher code. A
    player listed both to pitch and to bat is ``both``.
    """
    rows = await conn.fetch(
        "SELECT DISTINCT player_id, position_code FROM raw.game_lineups WHERE game_pk = $1",
        game_pk,
    )
    roles: dict[int, PropRole] = {}
    for row in rows:
        _add_role(roles, row["player_id"], "pitcher" if row["position_code"] == "P" else "batter")
    return roles
