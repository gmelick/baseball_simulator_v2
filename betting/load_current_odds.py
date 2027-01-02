"""One game's current lines, every book: the live service's odds load.

The fetch, the check and the write are in :mod:`betting.load_odds_to_db`. The live
service (:mod:`live.follow_games`) decides when to load a game and for which players.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from betting.load_odds_to_db import game_offers, prop_offers, write_offers
from betting.validate_odds import RefusalTally

log = logging.getLogger(__name__)

#: Runs a synchronous vendor read off the event loop and returns its result (the live
#: service passes its one vendor thread).
OffLoop = Callable[..., Awaitable[Any]]


async def load_current_odds(
    db: Any,
    provider: Any,
    game_pk: int,
    player_ids: Sequence[int],
    *,
    off_loop: OffLoop,
    tally: RefusalTally,
) -> int:
    """Load every book's row of one game's game markets and of each player's props, now.

    The game markets are fetched and written first, then the props. The fetches run
    through ``off_loop``; the check and the writes run here. Returns the rows sent.
    """
    offers = await off_loop(game_offers, provider, game_pk)
    game_rows = await write_offers(db, game_pk, offers, tally=tally)
    offers = await off_loop(prop_offers, provider, game_pk, player_ids)
    prop_rows = await write_offers(db, game_pk, offers, tally=tally)
    if game_rows or prop_rows:
        log.info(
            "persisted %d game-market rows and %d prop rows for game %s (%d players)",
            game_rows,
            prop_rows,
            game_pk,
            len(player_ids),
        )
    return game_rows + prop_rows
