"""Parse step: the official box score into one row per player, and the pen listing.

:func:`parse_boxscore` turns a box score's ``teams`` dict into one
:class:`PlayerGameStats` per player who appeared. :func:`parse_bullpen_listing`
turns the same dict into one :class:`BullpenListing` per arm the box lists.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import date
from typing import Any

log = logging.getLogger(__name__)


#: The two sides of a box score, in the order the rows are emitted.
SIDES: tuple[str, ...] = ("home", "away")


#: MLB box-score batting field → ``raw.game_player_stats`` column.
BATTING_FIELDS: dict[str, str] = {
    "plateAppearances": "pa",
    "atBats": "ab",
    "runs": "r",
    "hits": "h",
    "doubles": "b2",
    "triples": "b3",
    "homeRuns": "hr",
    "rbi": "rbi",
    "stolenBases": "sb",
    "caughtStealing": "cs",
    "baseOnBalls": "bb",
    "strikeOuts": "k",
    "hitByPitch": "hbp",
    "sacFlies": "sf",
    "totalBases": "tb",
}


#: MLB box-score pitching field → ``raw.game_player_stats`` column.
#: ``gamesStarted`` is not here: the parser turns it into the ``p_started`` boolean.
PITCHING_FIELDS: dict[str, str] = {
    "outs": "p_outs",
    "hits": "p_h",
    "runs": "p_r",
    "earnedRuns": "p_er",
    "baseOnBalls": "p_bb",
    "strikeOuts": "p_k",
    "homeRuns": "p_hr",
    "numberOfPitches": "p_pitches",
    "battersFaced": "p_batters_faced",
}


@dataclass(frozen=True, slots=True)
class PlayerGameStats:
    """One player's official line for one game: one ``raw.game_player_stats`` row.

    The field order is the INSERT column order (:data:`COLUMNS`). The table's
    default fills ``fetched_at``.
    """

    game_pk: int
    player_id: int
    team_id: int
    side: str  # 'home' | 'away'
    season: int
    game_date: date
    batting_order: int | None
    position_code: str | None
    played_bat: bool
    played_pitch: bool
    # batting line
    pa: int = 0
    ab: int = 0
    r: int = 0
    h: int = 0
    b2: int = 0
    b3: int = 0
    hr: int = 0
    rbi: int = 0
    sb: int = 0
    cs: int = 0
    bb: int = 0
    k: int = 0
    hbp: int = 0
    sf: int = 0
    tb: int = 0
    # pitching line
    p_outs: int = 0
    p_h: int = 0
    p_r: int = 0
    p_er: int = 0
    p_bb: int = 0
    p_k: int = 0
    p_hr: int = 0
    p_pitches: int = 0
    p_batters_faced: int = 0
    p_started: bool = False

    def as_tuple(self) -> tuple[Any, ...]:
        """The row's values in :data:`COLUMNS` order, for the INSERT."""
        return tuple(getattr(self, name) for name in COLUMNS)


#: The INSERT column list, derived from the dataclass so the two cannot drift.
COLUMNS: tuple[str, ...] = tuple(f.name for f in fields(PlayerGameStats))


# ---------------------------------------------------------------------------
# The pure parser
# ---------------------------------------------------------------------------


def _int(value: Any) -> int:
    """Coerce a box-score count to ``int``; a missing or odd value reads 0."""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _batting_order(value: Any) -> int | None:
    """The lineup slot of a ``battingOrder`` code: '100' is 1, '701' (a sub in slot 7) is 7.

    None when the code is absent or not a number.
    """
    if value in (None, ""):
        return None
    try:
        return int(value) // 100
    except (TypeError, ValueError):
        return None


def side_team_id(team_box: Mapping[str, Any], fallback: int | None) -> int | None:
    """A side's team id from the box, else the caller's id from ``raw.games``."""
    team_id = (team_box.get("team") or {}).get("id")
    return fallback if team_id is None else team_id


def parse_boxscore(
    teams: Mapping[str, Any],
    *,
    game_pk: int,
    season: int,
    game_date: date,
    home_team_id: int | None = None,
    away_team_id: int | None = None,
) -> list[PlayerGameStats]:
    """Parse a box score's ``teams`` dict into one row per player who appeared.

    ``teams`` is ``response["teams"]`` from the boxscore endpoint, or
    ``liveData["boxscore"]["teams"]`` from the live feed. Both have this shape:
    ``{"home"|"away": {"team": {"id"}, "players": {"ID<pid>": {"person":
    {"id"}, "position": {"abbreviation"}, "battingOrder", "stats": {"batting":
    {...}, "pitching": {...}}}}}}``.

    A player appeared when his ``stats.batting`` or ``stats.pitching`` dict is
    not empty. ``played_bat`` and ``played_pitch`` read ``gamesPlayed >= 1`` in
    each block, so a two-way player keeps both. A player with both dicts empty
    (a bench bat, an unused reliever) gets no row.

    ``team_id`` comes from the box. The caller's ``home_team_id`` and
    ``away_team_id`` (from ``raw.games``) fill a missing one; a side with
    neither logs a warning and gets no rows.
    """
    fallback_team = {"home": home_team_id, "away": away_team_id}
    rows: list[PlayerGameStats] = []
    for side in SIDES:
        team_box = teams.get(side) or {}
        team_id = side_team_id(team_box, fallback_team[side])
        for pdata in (team_box.get("players") or {}).values():
            pid = (pdata.get("person") or {}).get("id")
            if pid is None:
                continue
            stats = pdata.get("stats") or {}
            batting = stats.get("batting") or {}
            pitching = stats.get("pitching") or {}
            if not batting and not pitching:
                continue  # he did not appear: no row, and the book voids his bet
            if team_id is None:
                log.warning(
                    "SIM-545: game %s %s side has no team id — player %s skipped.",
                    game_pk,
                    side,
                    pid,
                )
                continue
            values: dict[str, Any] = {
                "game_pk": int(game_pk),
                "player_id": int(pid),
                "team_id": int(team_id),
                "side": side,
                "season": int(season),
                "game_date": game_date,
                "batting_order": _batting_order(pdata.get("battingOrder")),
                "position_code": ((pdata.get("position") or {}).get("abbreviation") or None),
                "played_bat": _int(batting.get("gamesPlayed")) >= 1,
                "played_pitch": _int(pitching.get("gamesPlayed")) >= 1,
            }
            if values["position_code"] is not None:
                values["position_code"] = str(values["position_code"])[:5]
            for mlb_name, col in BATTING_FIELDS.items():
                values[col] = _int(batting.get(mlb_name))
            for mlb_name, col in PITCHING_FIELDS.items():
                values[col] = _int(pitching.get(mlb_name))
            values["p_started"] = _int(pitching.get("gamesStarted")) >= 1
            rows.append(PlayerGameStats(**values))
    return rows


# ---------------------------------------------------------------------------
# The per-game bullpen listing (the arms the box lists per side)
# ---------------------------------------------------------------------------

#: ``raw.game_bullpen.listed`` values, in the order the parser emits them.
LISTED_BULLPEN = "bullpen"


LISTED_PITCHED = "pitched"


LISTED_STARTED = "started"


@dataclass(frozen=True, slots=True)
class BullpenListing:
    """One arm the MLB box lists for a game: one ``raw.game_bullpen`` row.

    The simulator's pitching-change draw takes its pen from these rows.
    ``listed`` is ``'bullpen'`` (on the roster, did not pitch), ``'pitched'``
    (a reliever who appeared) or ``'started'`` (the side's starting pitcher:
    the first entry of the box's ``pitchers`` list). The field order is the
    INSERT column order (:data:`BULLPEN_COLUMNS`).
    """

    game_pk: int
    pitcher_id: int
    team_id: int
    side: str
    listed: str

    def as_tuple(self) -> tuple[Any, ...]:
        """The row's values in :data:`BULLPEN_COLUMNS` order, for the INSERT."""
        return tuple(getattr(self, name) for name in BULLPEN_COLUMNS)


#: The INSERT column list of ``raw.game_bullpen``, from the dataclass fields.
BULLPEN_COLUMNS: tuple[str, ...] = tuple(f.name for f in fields(BullpenListing))


def parse_bullpen_listing(
    teams: Mapping[str, Any],
    *,
    game_pk: int,
    home_team_id: int | None = None,
    away_team_id: int | None = None,
) -> list[BullpenListing]:
    """The arms the box lists for each side, from the ``teams`` dict :func:`parse_boxscore` reads.

    The first id in ``pitchers`` reads ``'started'``, the rest of ``pitchers``
    ``'pitched'``, and every id in ``bullpen`` ``'bullpen'``. An id in both
    lists (a corrected box does this) keeps its ``pitchers`` reading. A side
    with no team id logs a warning and gets no rows.
    """
    fallback_team = {"home": home_team_id, "away": away_team_id}
    rows: list[BullpenListing] = []
    for side in SIDES:
        team_box = teams.get(side) or {}
        team_id = side_team_id(team_box, fallback_team[side])
        if team_id is None:
            log.warning("SIM-427: game %s %s side has no team id — no bullpen rows.", game_pk, side)
            continue
        seen: dict[int, str] = {}
        pitchers = [int(x) for x in (team_box.get("pitchers") or []) if x is not None]
        for i, pid in enumerate(pitchers):
            seen[pid] = LISTED_STARTED if i == 0 else LISTED_PITCHED
        for x in team_box.get("bullpen") or []:
            if x is None:
                continue
            pid = int(x)
            seen.setdefault(pid, LISTED_BULLPEN)
        for pid, listed in seen.items():
            rows.append(
                BullpenListing(
                    game_pk=int(game_pk),
                    pitcher_id=pid,
                    team_id=int(team_id),
                    side=side,
                    listed=listed,
                )
            )
    return rows
