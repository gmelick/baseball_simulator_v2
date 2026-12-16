"""One game's current lines, every book: the live service's odds load.

The fetch, the check and the write are in :mod:`betting.load_odds_to_db`. This file holds
what the live service adds to them:

- :func:`load_game_odds` and :func:`load_prop_odds`: one game's game markets and player
  props now, every book. The live service decides when (its cadence clocks); these do the
  load.
- :func:`prop_roles_from_game_state` and :func:`prop_roles_from_schedule`: the players
  whose props a game needs, and whether each one pitches or bats.
- :func:`mark_closing_lines` and :func:`mark_closing_prop_lines`: the closing-line stamp
  at first pitch.
- :func:`fetch_broadcast_odds` and :func:`jsonable_odds`: the one row the live refresh
  sends to the browsers, and its JSON form.
- :func:`odds_facts_may_be_stale` and :func:`forget_odds_game`: when the provider's cached
  facts of a game are old, and how to drop them.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import (
    date,
    datetime,
)
from typing import Any

from betting.load_odds_to_db import (
    _stamp_param,
    game_offers,
    promote_closing_game_rows,
    promote_closing_prop_rows,
    prop_offers,
    write_offers,
)
from betting.markets import PROP_ROLE_BATTER, PROP_ROLE_BOTH, PROP_ROLE_PITCHER
from betting.validate_odds import RefusalTally
from ingest.mlb.schedule import is_postponed, was_moved

log = logging.getLogger(__name__)

#: Runs a synchronous vendor read off the event loop and returns its result (the live
#: service passes its one vendor thread).
OffLoop = Callable[..., Awaitable[Any]]


#: Boxscore position codes that mark a pitcher (P; some feeds use
#: SP / RP; TWP is a two-way player).
_PITCHER_POSITION_CODES = frozenset({"P", "SP", "RP", "TWP"})


#: The by-book row keys that serve the load guard and the logs only. They are
#: never stored and never sent to a browser: the scheduled start (a datetime),
#: the official date and a made-up game's postponed original start.
_GUARD_ONLY_KEYS = frozenset({"scheduled_start", "game_date", "postponed_start"})


def jsonable_odds(odds: Mapping[str, Any] | None) -> dict[str, Any]:
    """An odds row made safe for ``json.dumps``.

    The row loses the guard-only keys (``scheduled_start``, ``game_date``,
    ``postponed_start``) and sends a date or a datetime (``book_line_at``) as
    ISO-8601 text. Every other key passes through unchanged. ``None`` gives an
    empty dict.
    """
    out: dict[str, Any] = {}
    for key, value in (odds or {}).items():
        if key in _GUARD_ONLY_KEYS:
            continue
        out[key] = value.isoformat() if isinstance(value, date) else value
    return out


def odds_facts_may_be_stale(game: Mapping[str, Any]) -> bool:
    """True when the odds provider's cached facts of a schedule entry's game may be old.

    The provider keeps a found game's schedule facts and vendor event for the
    process lifetime. A game looked up before a postponement keeps its
    original start and event. Three kinds of entry say the facts changed:

      * the original date's entry of a postponed or suspended game
        (``rescheduleGameDate`` / ``resumeGameDate``);
      * a postponed entry not yet rescheduled (``detailedState`` starting
        "Postponed", or ``codedGameState`` "D", as the provider reads it);
      * a made-up or resumed game before its first pitch (``rescheduledFrom`` /
        ``resumedFrom`` while ``Preview``). The poll reads yesterday to tomorrow
        in Eastern time, so it can miss the original date's entry of a game
        postponed to a later date; this entry catches that game on its new date.

    The poll drops the cached facts on each such entry. A live game keeps
    them, so the per-pitch refresh reads nothing again.
    """
    if was_moved(game) or is_postponed(game):
        return True
    status = game.get("status") or {}
    made_up = "rescheduledFrom" in game or "resumedFrom" in game
    return made_up and status.get("abstractGameState") == "Preview"


def scheduled_start_of(game: Mapping[str, Any]) -> datetime | None:
    """A schedule entry's scheduled start as an aware UTC datetime.

    The entry's ``gameDate`` is ISO 8601 UTC text ("2026-10-09T23:05:00Z").
    A missing or unreadable value gives ``None``.
    """
    return _stamp_param(game.get("gameDate"))


def forget_odds_game(provider: Any, game_pk: Any) -> None:
    """Make the provider read one game's schedule and event again.

    The provider keeps a found game for the process lifetime (``forget_game``).
    A provider without that method keeps nothing, so the call is skipped.
    """
    forget = getattr(provider, "forget_game", None)
    if game_pk is not None and callable(forget):
        forget(int(game_pk))


def fetch_broadcast_odds(provider: Any, game_pk: int) -> dict:
    """The one row the live refresh sends to the browser: the graded book's moneyline.

    A blocking vendor read: the live service runs it on its vendor thread. The row is
    not stored; :func:`load_game_odds` stores every book's row.
    """
    return provider.get_odds(game_pk)


async def load_game_odds(
    db: Any,
    provider: Any,
    game_pk: int,
    *,
    off_loop: OffLoop,
    tally: RefusalTally,
    restamp: bool,
) -> int:
    """Load every book's row of every game market of one game, now.

    The fetch runs through ``off_loop`` (the live service's vendor thread); the check
    and the writes run here (:func:`betting.load_odds_to_db.write_offers`). ``restamp``
    re-stamps a row the book still posts (Alembic 0029). Returns the rows sent.
    """
    offers = await off_loop(game_offers, provider, game_pk)
    written = await write_offers(
        db,
        game_pk,
        offers,
        tally=tally,
        restamp=restamp,
    )
    if written:
        log.info("persisted %d game-market rows for game %s", written, game_pk)
    return written


def prop_roles_from_game_state(game_state: dict) -> dict[int, str]:
    """
    player_id → role for every player eligible for prop-line
    capture in a built game_state.

    Props are offered on the pitcher on the mound and on the batters in
    both lineups.  We pull:
      * current_pitcher_id → PROP_ROLE_PITCHER
      * every player_id in home_lineup / away_lineup → PROP_ROLE_BATTER,
        read from the entry's boxscore ``position``

    The safe default is PROP_ROLE_BOTH (every market is requested):
      * a lineup entry with no ``position`` (the role is unknown);
      * a lineup entry whose position is a pitcher code — a two-way
        player bats AND pitches;
      * a player seen in two roles (the current pitcher who also bats).

    The dict keeps insertion order, is None-filtered and de-duplicated, so
    a fixed game_state always yields the same ids in the same order (keeps
    the dedup hash and tests stable).
    """
    roles: dict[int, str] = {}
    cp = game_state.get("current_pitcher_id")
    if cp:
        roles[int(cp)] = PROP_ROLE_PITCHER
    for side in ("home_lineup", "away_lineup"):
        for entry in game_state.get(side, []) or []:
            pid = entry.get("player_id")
            if not pid:
                continue
            pid = int(pid)
            position = str(entry.get("position") or "").upper()
            if not position or position in _PITCHER_POSITION_CODES:
                role = PROP_ROLE_BOTH
            else:
                role = PROP_ROLE_BATTER
            if pid in roles and roles[pid] != role:
                role = PROP_ROLE_BOTH
            roles[pid] = role
    return roles


def prop_roles_from_schedule(game: Mapping[str, Any]) -> dict[int, str]:
    """
    player_id → role for a game that has not started, read from
    the hydrated schedule entry (see ``SCHEDULE_HYDRATE``).

    A game before first pitch has no live feed, so the roles come from the
    schedule:
      * each side's probable pitcher (``teams.<side>.probablePitcher``)
        → PROP_ROLE_PITCHER;
      * each posted lineup player (``lineups.homePlayers`` /
        ``lineups.awayPlayers``) → PROP_ROLE_BATTER, or PROP_ROLE_BOTH when
        the player's primary position is a pitcher code or is missing.

    A player seen in two roles is PROP_ROLE_BOTH, as in
    :func:`prop_roles_from_game_state`. Before the lineups are posted the
    map holds the probable pitchers only; it is empty when neither is
    known. The order is fixed (home pitcher, away pitcher, home lineup,
    away lineup), so a fixed entry always gives the same ids.
    """
    roles: dict[int, str] = {}

    def _add(pid: Any, role: str) -> None:
        if not pid:
            return
        pid = int(pid)
        if pid in roles and roles[pid] != role:
            role = PROP_ROLE_BOTH
        roles[pid] = role

    teams = game.get("teams") or {}
    for side in ("home", "away"):
        pitcher = (teams.get(side) or {}).get("probablePitcher") or {}
        _add(pitcher.get("id"), PROP_ROLE_PITCHER)
    lineups = game.get("lineups") or {}
    for key in ("homePlayers", "awayPlayers"):
        for player in lineups.get(key) or []:
            position = str(
                ((player or {}).get("primaryPosition") or {}).get("abbreviation") or ""
            ).upper()
            role = (
                PROP_ROLE_BOTH
                if not position or position in _PITCHER_POSITION_CODES
                else PROP_ROLE_BATTER
            )
            _add((player or {}).get("id"), role)
    return roles


async def load_prop_odds(
    db: Any,
    provider: Any,
    game_pk: int,
    roles: Mapping[int, str],
    *,
    off_loop: OffLoop,
    tally: RefusalTally,
    restamp: bool,
) -> int:
    """Load every book's rows of each player's prop markets of one game, now.

    ``roles`` maps each player to a ``PROP_ROLE_*``: the pitcher markets for a
    pitcher, the batter markets for a hitter, both for a two-way or unknown player.
    The fetch runs through ``off_loop`` (:func:`betting.load_odds_to_db.prop_offers`);
    the load guard checks each row and each offer's kept rows go in one batch
    (:func:`betting.load_odds_to_db.write_offers`). Returns the rows sent.
    """
    offers = await off_loop(prop_offers, provider, game_pk, roles)
    written = await write_offers(
        db,
        game_pk,
        offers,
        tally=tally,
        restamp=restamp,
    )
    if written:
        log.info(
            "persisted %d prop rows from %d offers for game %s (%d players)",
            written,
            len(offers),
            game_pk,
            len(roles),
        )
    return written


async def mark_closing_lines(
    db: Any,
    game_pk: int,
    first_pitch_at: datetime,
    *,
    scheduled_start: datetime | None = None,
) -> int:
    """Designate a game's closing rows in raw.game_odds.

    One closing row per (market, book). Per key, the latest row fetched at
    or before
    ``first_pitch_at`` among the 'current' and 'closing' rows is promoted
    when it is 'current' and the load guard keeps its stamp against
    ``scheduled_start`` (``None`` = no stamp check). The promoted row's
    ``odds_hash`` is rewritten to its closing hash, so the nightly loader's
    identical row deduplicates against it. A second call promotes nothing.
    See :func:`promote_closing_game_rows`.

    The schedule poll calls this the first time it sees a game Live
    (``LiveIngestionPipeline._mark_closing_rows``). Returns the rows promoted.
    """
    updated = await promote_closing_game_rows(
        db, game_pk, first_pitch_at, scheduled_start=scheduled_start
    )
    if updated:
        log.info(
            "Closing lines designated: game %s at %s (%d rows promoted)",
            game_pk,
            first_pitch_at.isoformat(),
            updated,
        )
    return updated


async def mark_closing_prop_lines(
    db: Any,
    game_pk: int,
    first_pitch_at: datetime,
    *,
    scheduled_start: datetime | None = None,
) -> int:
    """The prop analogue of :func:`mark_closing_lines`.

    One closing row per (player, prop stat, book), by the same rule, with
    the prop hash rewritten. See :func:`promote_closing_prop_rows`.
    Returns the prop rows promoted.
    """
    updated = await promote_closing_prop_rows(
        db, game_pk, first_pitch_at, scheduled_start=scheduled_start
    )
    if updated:
        log.info(
            "Closing prop lines designated: game %s at %s (%d rows promoted)",
            game_pk,
            first_pitch_at.isoformat(),
            updated,
        )
    return updated
