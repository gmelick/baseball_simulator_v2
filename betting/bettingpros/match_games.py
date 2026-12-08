"""The rules that match a BettingPros event to an MLB game.

The module holds the MLB schedule read, the name key, the pure match rules and the error
text of a read. The provider class in :mod:`betting.bettingpros.fetch_odds` makes the
reads, keeps the caches and calls these functions.
"""

from __future__ import annotations

import logging
import unicodedata
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, NamedTuple

from ingest.mlb import client as mlb_client
from ingest.mlb.schedule import is_postponed, played_index, schedule_entries


def _parse_utc(value: str) -> datetime | None:
    """Parse a UTC timestamp from either source as a naive datetime, or return ``None``.

    The MLB schedule writes ``"2026-09-08T22:35:00Z"``.
    BettingPros writes ``"2026-09-08 22:35:00"``, with no zone, but also in UTC.
    So the naive datetimes from the two sources compare directly.
    """
    v = value.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(v, fmt)
        except ValueError:
            continue
    return None


def _normalize_name(name: str) -> str:
    """Return the name key: lower case, no accents or punctuation, single spaces."""
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    kept = "".join(c if c.isalnum() or c.isspace() else " " for c in ascii_only)
    return " ".join(kept.lower().split())


#: The largest gap between a game's start and its BettingPros event.
#: A larger gap is no match, so the game never takes another game's prices.
_MAX_EVENT_TIME_DELTA = timedelta(hours=2)


#: The largest gap the single-event rule accepts. The vendor sometimes keeps
#: a game's first start time after MLB moves it. For example, MLB moved game
#: 745169 to 18:15Z, and the vendor's event stayed at 00:15Z.
_MAX_SINGLE_EVENT_DELTA = timedelta(hours=12)


class _ScheduleInfo(NamedTuple):
    """The MLB schedule facts of one game, beyond the meta 4-tuple.

    The meta 4-tuple is (official date, home name, away name, start).
    Every time is naive UTC, as :func:`_parse_utc` gives it.
    """

    #: The vendor slates to search: the played date first, then the date of
    #: each later entry that is not postponed (a suspended game's resumption).
    slate_dates: tuple[str, ...]
    #: The played entry's start, then each later start that is not postponed.
    anchor_starts: tuple[datetime, ...]
    #: The played entry's ``doubleHeader`` code ('N', 'Y', 'S'), or ``None``.
    double_header: str | None
    #: The start of the last postponed entry before the played one, or ``None``.
    postponed_start: datetime | None
    #: The played entry's position among the game's schedule entries (0 = first).
    played_entry: int = 0
    #: The number of schedule entries the game has.
    n_entries: int = 1
    #: True when every entry is postponed: the game was never played.
    never_played: bool = False
    #: The played entry's ``gameNumber`` (1, or 2 on a double-header), or ``None``.
    game_number: int | None = None
    #: The played entry's ``status.startTimeTBD``: MLB lists no real start.
    start_tbd: bool = False

    @property
    def start_unknown(self) -> bool:
        """True for game 2 of a straight double-header with no listed start.

        MLB sets ``startTimeTBD`` on such a game. Its ``gameDate`` is a
        placeholder: game 1's start plus 5 minutes.
        """
        return self.double_header == "Y" and self.game_number == 2 and self.start_tbd


def _lone_schedule(date_str: str, game_dt: datetime | None) -> _ScheduleInfo:
    """The schedule facts of a game with one entry.

    The matcher uses them when the schedule cache holds nothing for the game.
    """
    anchors = () if game_dt is None else (game_dt,)
    return _ScheduleInfo((date_str,), anchors, None, None)


def _read_schedule(
    data: Mapping[str, Any],
) -> tuple[tuple[str, str, str, datetime | None], _ScheduleInfo]:
    """The meta 4-tuple and the schedule facts of one ``schedule?gamePk=`` answer.

    A made-up game has a postponed entry at the original start, then a
    played entry. A suspended game has two "Final" entries: the first pitch
    and the resumption. The PLAYED entry is the first entry that is not
    postponed, or the first entry when every entry is postponed. The meta
    comes from the played entry, so a suspended game keeps its original
    first pitch.

    Raises ``LookupError`` when the answer lists no entry. Raises ``KeyError``
    when the played entry lacks a field the meta needs.
    """
    entries = schedule_entries(data)
    if not entries:
        raise LookupError("the schedule lists no entry for the game")
    played_i = played_index(entries)
    played = entries[played_i][1]
    date_str = str(played["officialDate"])
    home = str(played["teams"]["home"]["team"]["name"])
    away = str(played["teams"]["away"]["team"]["name"])
    game_dt = _parse_utc(str(played.get("gameDate", "")))
    slate_dates = [date_str]
    anchors = [] if game_dt is None else [game_dt]
    for day_date, game in entries[played_i + 1 :]:
        if is_postponed(game):
            continue
        for value in (day_date, game.get("officialDate")):
            if value and str(value) not in slate_dates:
                slate_dates.append(str(value))
        resumed = _parse_utc(str(game.get("gameDate", "")))
        if resumed is not None and resumed not in anchors:
            anchors.append(resumed)
    postponed_start: datetime | None = None
    for _day_date, game in entries[:played_i]:
        parsed = _parse_utc(str(game.get("gameDate", "")))
        if parsed is not None:
            postponed_start = parsed
    double_header = played.get("doubleHeader")
    game_number = played.get("gameNumber")
    info = _ScheduleInfo(
        slate_dates=tuple(slate_dates),
        anchor_starts=tuple(anchors),
        double_header=None if double_header is None else str(double_header),
        postponed_start=postponed_start,
        played_entry=played_i,
        n_entries=len(entries),
        never_played=is_postponed(played),
        game_number=game_number if isinstance(game_number, int) else None,
        start_tbd=(played.get("status") or {}).get("startTimeTBD") is True,
    )
    return (date_str, home, away, game_dt), info


log = logging.getLogger("betting.bettingpros")


_BP_BASE = "https://api.bettingpros.com/v3"


def _describe_error(exc: BaseException, url: str, api_key: str | None) -> str:
    """The error for a log line, with the URL's query and the API key taken out."""
    text = f"{type(exc).__name__}: {exc}".replace(url, mlb_client.log_target(url))
    if api_key:
        text = text.replace(api_key, "<api key>")
    return text


def _same_team_events(
    slate: list[dict[str, Any]], home_n: str, away_n: str
) -> list[dict[str, Any]]:
    """The slate's events whose home and visitor nicknames match the two MLB teams.

    A nickname matches the end of the MLB name ("Tigers" in "Detroit
    Tigers"). A participant without an id raises ``KeyError``, and the
    caller treats it as no match.
    """
    candidates = []
    for e in slate:
        parts = {p["id"]: _normalize_name(p["name"]) for p in e.get("participants", [])}
        home_nick = parts.get(e.get("home"), "")
        away_nick = parts.get(e.get("visitor"), "")
        if home_n.endswith(home_nick) and away_n.endswith(away_nick) and home_nick:
            candidates.append(e)
    return candidates


def _match_game_two(
    game_pk: int, played: list[dict[str, Any]], info: _ScheduleInfo
) -> dict[str, Any] | None:
    """The vendor event of game 2 of a straight double-header with no listed start.

    The placeholder start sits nearest game 1's event. So the function takes
    the LATER of exactly two same-team events on the played slate. Any
    other count, or two events at one time, is no match (a WARNING).
    """
    starts = [(_parse_utc(str(e.get("scheduled", ""))), e) for e in played]
    timed = [(start, e) for start, e in starts if start is not None]
    if len(played) != 2 or len(timed) != 2 or timed[0][0] == timed[1][0]:
        log.warning(
            "BettingPros: game_pk %s is game 2 of a straight double-header with no "
            "listed start; the played slate holds %d same-team events (%s), not two at "
            "two times, so treating it as unmatched rather than take game 1's event",
            game_pk,
            len(played),
            ", ".join(str(e.get("scheduled")) for e in played) or "none",
        )
        return None
    event = max(timed, key=lambda pair: pair[0])[1]
    made_up = ""
    if info.played_entry > 0:
        made_up = (
            f"; the game was postponed from {info.postponed_start} and made up "
            f"(schedule entry {info.played_entry + 1} of {info.n_entries})"
        )
    log.info(
        "BettingPros: game_pk %s matched event %s (scheduled=%s): game 2 of a straight "
        "double-header with no listed start, the later of the two events%s",
        game_pk,
        event.get("id"),
        event.get("scheduled"),
        made_up,
    )
    return event
