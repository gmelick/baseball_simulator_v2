"""Step 3: the source readers that several profile builders share.

The pickoff outs and the pickoff throws per pitcher-season, from ``raw.play_events``, and
the season an undated Savant board joins on.
"""

from __future__ import annotations

from datetime import date

import duckdb

from db.introspect import duck_relation_readable
from profiles.sql import sql_date_cutoff

# ------------------------------------------------------------------
# The pickoff-out common table expression
# ------------------------------------------------------------------


def play_events_outs_cte(conn: duckdb.DuckDBPyConnection, asof_sql: str | None = None) -> str:
    """Return the SQL of the pickoff outs per (pitcher, season), from ``raw.play_events``.

    A pickoff out lives in no ``raw.pitches`` row (the innings-pitched
    residual documented in ``db/statcast_codes.py``), so the two
    ``outs_recorded`` readers add these counts. ``pitcher_id`` there is
    the pitcher who threw, so the out lands on the right arm. The relation
    is empty when the table is absent (Alembic 0018 adds it; a unit-test
    fixture may lack it), so the join adds nothing.

    ``asof_sql`` (an ISO date) keeps only the plays at or before the
    cutoff; ``None`` keeps every play of the season.
    """
    if not duck_relation_readable(conn, "pg.raw.play_events"):
        return (
            "SELECT NULL::INTEGER AS pitcher_id, NULL::SMALLINT AS season, 0 AS n_outs WHERE FALSE"
        )
    cutoff = sql_date_cutoff(asof_sql)
    return (
        "SELECT pitcher_id::INTEGER AS pitcher_id, season::SMALLINT AS season, "
        "COUNT(*) AS n_outs FROM pg.raw.play_events "
        f"WHERE is_out {cutoff} GROUP BY pitcher_id, season"
    )


def savant_season_sql(col: str, asof: date | None) -> str:
    """Return the SQL of the season that an undated Savant board joins on.

    On a cutoff build, the cutoff's own season joins the prior season's
    board, because the current board holds data from after the cutoff.
    """
    if asof is None:
        return col
    return f"(CASE WHEN {col} = {asof.year} THEN {col} - 1 ELSE {col} END)"


def play_events_disengagement_cte(
    conn: duckdb.DuckDBPyConnection, asof_sql: str | None = None
) -> str:
    """The SQL of the pickoff throws and stepoffs per (pitcher, season), from
    ``raw.play_events``.

    These are the pitcher's hold-runner habits: how often he throws over
    and how often he steps off. ``pitcher_id`` is the pitcher who threw.
    A ``pickoff_error`` is still a throw, so it counts. The relation is
    empty when the table is absent (a database before Alembic 0018, or a
    unit-test fixture).

    ``asof_sql`` (an ISO date) keeps only the plays at or before the
    cutoff; ``None`` keeps every play of the season.
    """
    if not duck_relation_readable(conn, "pg.raw.play_events"):
        return (
            "SELECT NULL::INTEGER AS pitcher_id, NULL::SMALLINT AS season, "
            "0 AS n_pickoffs, 0 AS n_stepoffs WHERE FALSE"
        )
    cutoff = sql_date_cutoff(asof_sql)
    return (
        "SELECT pitcher_id::INTEGER AS pitcher_id, season::SMALLINT AS season, "
        "SUM(CASE WHEN event_type IN ('pickoff', 'pickoff_error') "
        "THEN 1 ELSE 0 END) AS n_pickoffs, "
        "SUM(CASE WHEN event_type = 'stepoff' THEN 1 ELSE 0 END) AS n_stepoffs "
        f"FROM pg.raw.play_events WHERE pitcher_id IS NOT NULL {cutoff} "
        "GROUP BY pitcher_id, season"
    )
