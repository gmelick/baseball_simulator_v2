"""Label the game state of each pool row: the SQL of the runners on base and the score margin.

The pool builders write both expressions into their inserts.
"""

from __future__ import annotations


def sql_runners_state(q: str = "") -> str:
    """The base-state bitmask (bit 0 = 1B, bit 1 = 2B, bit 2 = 3B); ``q`` prefixes the columns."""
    return (
        f"(CASE WHEN {q}on_1b IS NOT NULL THEN 1 ELSE 0 END"
        f" + CASE WHEN {q}on_2b IS NOT NULL THEN 2 ELSE 0 END"
        f" + CASE WHEN {q}on_3b IS NOT NULL THEN 4 ELSE 0 END)::SMALLINT"
    )


def sql_score_diff(q: str = "") -> str:
    """The batting side's lead, clamped to -5..5; ``q`` prefixes the columns."""
    return f"GREATEST(-5, LEAST(5, {q}bat_score - {q}fld_score))::SMALLINT"
