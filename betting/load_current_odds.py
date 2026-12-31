"""One game's current lines, every book: the live service's odds load.

The fetch, the check and the write are in :mod:`betting.load_odds_to_db`. This file holds
what the live service adds to them:

- :func:`load_game_odds` and :func:`load_prop_odds`: one game's game markets and player
  props now, every book. The live service decides when (its cadence clocks); these do the
  load.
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

from betting.load_odds_to_db import game_offers, prop_offers, write_offers
from betting.markets import PropRole
from betting.validate_odds import RefusalTally
from ingest.convert_values import to_utc
from ingest.mlb.schedule import is_postponed, was_moved

log = logging.getLogger(__name__)

#: Runs a synchronous vendor read off the event loop and returns its result (the live
#: service passes its one vendor thread).
OffLoop = Callable[..., Awaitable[Any]]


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
    return to_utc(game.get("gameDate"))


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
) -> int:
    """Load every book's row of every game market of one game, now.

    The fetch runs through ``off_loop`` (the live service's vendor thread); the check
    and the writes run here (:func:`betting.load_odds_to_db.write_offers`). Returns the
    rows sent.
    """
    offers = await off_loop(game_offers, provider, game_pk)
    written = await write_offers(db, game_pk, offers, tally=tally)
    if written:
        log.info("persisted %d game-market rows for game %s", written, game_pk)
    return written


async def load_prop_odds(
    db: Any,
    provider: Any,
    game_pk: int,
    roles: Mapping[int, PropRole],
    *,
    off_loop: OffLoop,
    tally: RefusalTally,
) -> int:
    """Load every book's rows of each player's prop markets of one game, now.

    ``roles`` maps each player to a role: the pitcher markets for a
    pitcher, the batter markets for a hitter, both for a two-way or unknown player.
    The fetch runs through ``off_loop`` (:func:`betting.load_odds_to_db.prop_offers`);
    the load guard checks each row and each offer's kept rows go in one batch
    (:func:`betting.load_odds_to_db.write_offers`). Returns the rows sent.
    """
    offers = await off_loop(prop_offers, provider, game_pk, roles)
    written = await write_offers(db, game_pk, offers, tally=tally)
    if written:
        log.info(
            "persisted %d prop rows from %d offers for game %s (%d players)",
            written,
            len(offers),
            game_pk,
            len(roles),
        )
    return written
