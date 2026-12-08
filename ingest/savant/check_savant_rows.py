"""Check step: a Savant row has the season asked for, typed values and a known player."""

from __future__ import annotations

from datetime import date

from ingest.convert_values import to_float, to_int, to_str
from ingest.savant.board_registry import (
    SavantBoard,
)
from ingest.savant.fetch_savant import SeasonParamError


def check_row_seasons(board: SavantBoard, rows: list[dict[str, str]], season: int) -> None:
    """Raise ``SeasonParamError`` when a row's season is not ``season``.

    A board with no season column passes, and so does a row with a blank season.
    """
    if not board.season_column:
        return
    bad = {
        str(r.get(board.season_column))
        for r in rows
        if to_int(r.get(board.season_column)) not in (None, season)
    }
    if bad:
        raise SeasonParamError(f"{board.name}: asked for {season}, rows carry {sorted(bad)!r}.")


#: The target columns that hold a label, not a number.
_TEXT_TARGETS = frozenset({"bat_side", "split", "position", "primary_position"})


#: The target columns that hold whole numbers.
_INT_TARGETS = frozenset(
    {
        "competitive_swings",
        "total_throws",
        "n_opp_xb",
        "n_att_xb",
        "n_out",
        "n_safe",
        "pop_time_2b_count",
        "sb_attempts",
        "n_cs",
        "n_plays",
        "n_outs",
        "n_scoop",
        "outs_scoop",
        "height_in_inches",
        # The running-game boards' counts.
        "n_init",
        "n_sb",
        "n_pk",
        "n_bk",
        # The outs-above-average board's counts are whole outs, and so is the
        # outfield jump's ``outs_above_average``. Only these two boards use that
        # target: first base receiving stores ``total_oaa``, a float.
        "outs_above_average",
        "fielding_runs_prevented",
        "oaa_in_front",
        "oaa_toward_3b_line",
        "oaa_toward_1b_line",
        "oaa_behind",
        "oaa_vs_rhh",
        "oaa_vs_lhh",
    }
)


# ---------------------------------------------------------------------------
# Coerce
# ---------------------------------------------------------------------------


def coerce_row(
    board: SavantBoard,
    row: dict[str, str],
    season: int,
    split: str | None,
    asof: date | None = None,
) -> dict[str, object] | None:
    """Turn one CSV row into one upsert payload. Return None when it has no player id."""
    player_id = to_int(row.get(board.player_column))
    if player_id is None:
        return None
    out: dict[str, object] = {"player_id": player_id, "season": season}
    if board.asof_column:
        # A full pull of a completed season is data as of its last day. A full
        # pull of the season in progress is data as of TODAY. A 31 December
        # stamp would date it in the future. The profile builder admits only
        # rows dated at or before its cutoff, so every live build would drop
        # the current season silently.
        out[board.asof_column] = (
            asof if asof is not None else min(date(season, 12, 31), date.today())
        )
    if board.split_column:
        # A split board takes its label from the query: the pitcher's hand on
        # the swing boards, the PULLED position on the outs-above-average board
        # (its CSV names only the primary position). The stance board carries
        # its label in the CSV.
        out[board.split_column] = (
            split if split is not None else to_str(row.get(board.split_column))
        )
    for src, target in board.columns:
        raw = row.get(src)
        if target in _TEXT_TARGETS:
            out[target] = to_str(raw)
        elif target in _INT_TARGETS:
            out[target] = to_int(raw)
        else:
            out[target] = to_float(raw)
    return out


def filter_to_known_players(conn, rows: list[dict]) -> list[dict]:
    """Return the rows whose player is in ``raw.players``.

    Savant can publish a player before our pitch feed has seen him, and the raw
    tables carry a foreign key to ``raw.players``. A dropped row beats a failed
    batch; the caller logs the count.
    """
    if not rows:
        return []
    ids = sorted({int(r["player_id"]) for r in rows})
    with conn.cursor() as cur:
        cur.execute("SELECT player_id FROM raw.players WHERE player_id = ANY(%s)", (ids,))
        known = {r[0] for r in cur.fetchall()}
    return [r for r in rows if int(r["player_id"]) in known]
