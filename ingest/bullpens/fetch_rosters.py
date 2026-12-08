"""Fetch step: a game's date and teams, and each team's pitchers, from the MLB Stats API.

:func:`_mlb_get` is the one network read; the tests stub it.
:func:`_resolve_game_meta` reads the schedule for the game's date and teams.
:func:`_fetch_team_pitchers` reads a team's roster on that date. The roster
parse (:func:`parse_roster`) sits here, next to the read it follows.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ingest.mlb import client as mlb_client
from ingest.mlb.schedule import played_index, schedule_entries

log = logging.getLogger(__name__)


#: The HTTP time-out of one MLB read, in seconds.
MLB_TIMEOUT_S = 15.0


#: The roster ``status.code`` values of an arm on the active roster. Every other
#: code (the IL codes, 'RM' removed, 'DES' designated, 'SU' suspended) reads
#: unavailable.
_ACTIVE_STATUS_CODES = frozenset({"A"})


#: The IL code prefix of the newer feeds ('IL10', 'IL60'); :func:`_is_il_status`
#: reads the older 'D' codes apart.
_IL_STATUS_PREFIXES = ("IL",)


#: The MLB ``position.code`` of a pitcher. The table holds pitchers only.
_PITCHER_POSITION_CODES = frozenset({"1"})


@dataclass
class PitcherStatus:
    """One pitcher's MLB roster status for a team on a date."""

    pitcher_id: int
    on_active_roster: bool
    on_il: bool


@dataclass
class _GameMeta:
    """The date and the two team ids of one game."""

    date: str  # 'YYYY-MM-DD'
    home_team_id: int
    away_team_id: int


def _mlb_get(
    path: str, params: Mapping[str, Any], timeout: float = MLB_TIMEOUT_S
) -> dict[str, Any]:
    """GET an MLB Stats API endpoint (the network seam the tests stub)."""
    return mlb_client.get_json(
        f"{mlb_client.API_V1}/{path}",
        params,
        timeout_s=timeout,
        policy=mlb_client.DEFAULT_POLICY,
        logger=log,
        label="The bullpen load",
    )


def _resolve_game_meta(
    game_pk: int,
    meta_cache: dict[int, _GameMeta | None],
    timeout: float = MLB_TIMEOUT_S,
) -> _GameMeta | None:
    """The date and the two team ids of ``game_pk``, from the MLB schedule; None on failure.

    ``meta_cache`` holds each answer of the run, a failure included, so a game
    costs one read.

    The date is the schedule's ``officialDate``: the local date of play.
    Never cut it from ``gameDate``, a UTC time. A western night game's UTC
    date is the next day, and the roster read would then take the wrong
    day's roster. A made-up game takes its played entry (``played_index``).
    """
    if game_pk in meta_cache:
        return meta_cache[game_pk]
    meta: _GameMeta | None = None
    try:
        data = _mlb_get("schedule", {"sportId": 1, "gamePk": game_pk}, timeout)
        entries = schedule_entries(data)
        game = entries[played_index(entries)][1]  # IndexError when none: caught below
        meta = _GameMeta(
            date=str(game["officialDate"]),
            home_team_id=int(game["teams"]["home"]["team"]["id"]),
            away_team_id=int(game["teams"]["away"]["team"]["id"]),
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("SIM-433: could not resolve game_pk %s: %s", game_pk, exc)
    meta_cache[game_pk] = meta
    return meta


def _is_il_status(code: str) -> bool:
    """True when a roster ``status.code`` means the injured list.

    The older codes are 'D' and the days ('D10', 'D15', 'D60'); the newer
    feeds use an 'IL' prefix ('IL10'). 'DES' (designated for assignment)
    also starts with 'D' and is not the IL, so the 'D' match needs a digit
    after the 'D'.
    """
    c = (code or "").upper()
    if c.startswith("D") and c[1:2].isdigit():
        return True
    return any(c.startswith(p) for p in _IL_STATUS_PREFIXES)


def parse_roster(payload: Mapping[str, Any]) -> dict[int, PitcherStatus]:
    """The pitchers of a roster payload, as ``{pitcher_id: PitcherStatus}``.

    A pitcher has ``position.code`` '1' or ``position.type`` 'Pitcher'.
    Status 'A' is the active roster; an IL code is the injured list. An
    entry with no position or no status block reads as not a pitcher or not
    active, so an odd entry never passes as an available arm.
    """
    out: dict[int, PitcherStatus] = {}
    for entry in payload.get("roster", []) or []:
        person = entry.get("person") or {}
        pid = person.get("id")
        if pid is None:
            continue
        position = entry.get("position") or {}
        pos_code = str(position.get("code", ""))
        pos_type = str(position.get("type", ""))
        is_pitcher = pos_code in _PITCHER_POSITION_CODES or pos_type == "Pitcher"
        if not is_pitcher:
            continue
        status = entry.get("status") or {}
        status_code = str(status.get("code", ""))
        on_il = _is_il_status(status_code)
        on_active = status_code in _ACTIVE_STATUS_CODES and not on_il
        out[int(pid)] = PitcherStatus(
            pitcher_id=int(pid),
            on_active_roster=on_active,
            on_il=on_il,
        )
    return out


def _fetch_team_pitchers(
    team_id: int, date_str: str, timeout: float = MLB_TIMEOUT_S
) -> dict[int, PitcherStatus]:
    """A team's pitching staff on a date, with each arm's roster status.

    The ``active`` roster gives the active staff. An injured arm drops off
    that roster, so the ``fullSeason`` roster adds the IL arms. A failed
    read logs and the function returns what it has.
    """
    statuses: dict[int, PitcherStatus] = {}
    try:
        active = _mlb_get(
            f"teams/{team_id}/roster",
            {"rosterType": "active", "date": date_str},
            timeout,
        )
        statuses.update(parse_roster(active))
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "SIM-433: active roster fetch failed (team %s, %s): %s",
            team_id,
            date_str,
            exc,
        )
    try:
        full = _mlb_get(
            f"teams/{team_id}/roster",
            {"rosterType": "fullSeason", "date": date_str},
            timeout,
        )
        for pid, st in parse_roster(full).items():
            # Add only an IL arm the active read lacks. Never override an
            # arm the active read already holds.
            if st.on_il and pid not in statuses:
                statuses[pid] = st
    except Exception as exc:  # noqa: BLE001
        log.debug("SIM-433: full-season roster fetch skipped (team %s): %s", team_id, exc)
    return statuses
