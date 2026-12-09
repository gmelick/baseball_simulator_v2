"""Read what really happened in a game: the official box score and the plate appearances.

The prop validation (``validation/props/validate_props.py``) and the accuracy
comparison (``validation/accuracy/grading.py``) grade a game's props on these two
reads. The official box score wins. A game with no box-score rows falls back to
the event label of each plate appearance.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)

#: The two sources a game's props can be graded on. The report counts games per
#: source, so a reader sees how many games the official record graded and how
#: many the fallback graded.
GROUND_TRUTH_OFFICIAL = "official_boxscore"
GROUND_TRUTH_EVENT_LABEL = "event_label"


async def fetch_pa_events(pool: Any, game_pk: int) -> list[tuple]:
    """One ``(batter, pitcher, events)`` tuple per completed plate appearance.

    ``raw.pitches.events`` is set only on the last pitch of a plate appearance,
    so the rows with an event are the plate appearances.
    :func:`validation.props.prop_validation.real_props_from_pa_events` reads them.
    """
    rows = await pool.fetch(
        "SELECT batter, pitcher, events FROM raw.pitches "
        "WHERE game_pk = $1 AND events IS NOT NULL AND events <> ''",
        int(game_pk),
    )
    return [(r["batter"], r["pitcher"], r["events"]) for r in rows]


#: Every column of ``raw.game_player_stats`` (migration 0023), so
#: :func:`validation.props.prop_validation.real_props_from_boxscore_rows` sees the
#: whole row and a new prop needs no second SELECT.
_OFFICIAL_BOXSCORE_SQL = """
    SELECT game_pk, player_id, team_id, side, season, game_date,
           batting_order, position_code, played_bat, played_pitch,
           pa, ab, r, h, b2, b3, hr, rbi, sb, cs, bb, k, hbp, sf, tb,
           p_outs, p_h, p_r, p_er, p_bb, p_k, p_hr, p_pitches,
           p_batters_faced, p_started, fetched_at
    FROM raw.game_player_stats
    WHERE game_pk = $1
"""

#: Set once the process has warned that the box-score table is missing.
_OFFICIAL_BOXSCORE_TABLE_MISSING_WARNED: bool = False


async def fetch_official_boxscore(pool: Any, game_pk: int) -> list[dict[str, Any]]:
    """Every ``raw.game_player_stats`` row of one game, as plain dicts.

    The table holds one row per player who appeared. An empty list means the
    game has no box-score rows, and the caller falls back to the event label.
    A missing table also reads as empty, with one warning per process.
    """
    global _OFFICIAL_BOXSCORE_TABLE_MISSING_WARNED
    import asyncpg

    try:
        rows = await pool.fetch(_OFFICIAL_BOXSCORE_SQL, int(game_pk))
    except asyncpg.exceptions.UndefinedTableError:
        if not _OFFICIAL_BOXSCORE_TABLE_MISSING_WARNED:
            _OFFICIAL_BOXSCORE_TABLE_MISSING_WARNED = True
            log.warning(
                "SIM-545: raw.game_player_stats does not exist on this database "
                "(migration 0023 not applied). Every game grades its props on the "
                "event-label fallback this run."
            )
        return []
    return [dict(r) for r in rows]
