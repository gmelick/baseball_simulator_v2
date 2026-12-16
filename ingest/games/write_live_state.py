"""Write step: a live game's state into ``sim.lineup_state``."""

from __future__ import annotations

import json
from typing import Any


async def write_live_state(db: Any, game_pk: int, game_state: dict) -> None:
    """Upsert the game's live row of ``sim.lineup_state``, alive for 24 hours.

    The first write of a game inserts its live row; each later write replaces the
    state and moves the expiry 24 hours on. ``db`` is an asyncpg pool.
    """
    game_state_json = json.dumps(game_state)
    await db.execute(
        """
        INSERT INTO sim.lineup_state
            (game_pk, is_live_game, game_state, expires_at)
        VALUES
            ($1, TRUE, $2::jsonb, NOW() + INTERVAL '24 hours')
        ON CONFLICT (game_pk) WHERE is_live_game = TRUE
        DO UPDATE SET
            game_state = EXCLUDED.game_state,
            updated_at = NOW(),
            expires_at = NOW() + INTERVAL '24 hours'
        """,
        game_pk,
        game_state_json,
    )
