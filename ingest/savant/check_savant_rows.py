"""Check step: a Savant row has typed values, the season or day asked for, and a known player.

One copy for the three Savant loaders. Each loader has its own row shape, so
each has its own function that types a row. The loaders with a player key share
the unknown-player filter.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from ingest.convert_values import to_float, to_int, to_str
from ingest.savant.board_registry import (
    SavantBoard,
)
from ingest.savant.fetch_savant import SeasonParamError

# ---------------------------------------------------------------------------
# The leaderboards
# ---------------------------------------------------------------------------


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


def check_board_columns(board: SavantBoard, rows: list[dict[str, str]]) -> None:
    """Raise ``ValueError`` when the CSV lacks a column that the registry names.

    A renamed column would otherwise read as missing on every row, and the upsert
    would write NULL over the season's good numbers. An empty CSV passes.
    """
    if not rows:
        return
    needed = {board.player_column, *(src for src, _ in board.columns)}
    if board.season_column:
        needed.add(board.season_column)
    if board.split_column and not board.splits:  # the label comes from the CSV
        needed.add(board.split_column)
    missing = needed - rows[0].keys()
    if missing:
        raise ValueError(f"{board.name}: the CSV lacks the columns {sorted(missing)}")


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


def coerce_board_row(
    board: SavantBoard,
    row: dict[str, str],
    season: int,
    split: str | None,
    asof: date | None = None,
) -> dict[str, object] | None:
    """Turn one board row into one upsert payload. Return None when it has no player id."""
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


# ---------------------------------------------------------------------------
# The per-pitch tracking
# ---------------------------------------------------------------------------

#: The search export's hard row cap. A day that hits it is incomplete, and the
#: export does not say which rows it dropped.
PITCH_ROW_CAP = 25_000

#: (export column, target column) of each tracking measurement. The key columns
#: are separate.
PITCH_TRACKING_COLUMNS: tuple[tuple[str, str], ...] = (
    ("bat_speed", "bat_speed"),
    ("swing_length", "swing_length"),
    ("attack_angle", "attack_angle"),
    ("attack_direction", "attack_direction"),
    ("swing_path_tilt", "swing_path_tilt"),
    ("intercept_ball_minus_batter_pos_x_inches", "intercept_x"),
    ("intercept_ball_minus_batter_pos_y_inches", "intercept_y"),
    ("arm_angle", "arm_angle"),
    ("hyper_speed", "hyper_speed"),
)


class TruncatedDayError(RuntimeError):
    """A single day hit the export's row cap, so its data is incomplete."""


def check_pitch_day(rows: list[dict[str, str]], day: date) -> None:
    """Raise ``TruncatedDayError`` on a day at the cap, and ``RuntimeError`` on another date."""
    if len(rows) >= PITCH_ROW_CAP:
        raise TruncatedDayError(
            f"{day}: {len(rows)} rows, at or over the {PITCH_ROW_CAP} cap. The export "
            f"drops the remainder silently, so this day is incomplete."
        )
    wrong = {str(r.get("game_date")) for r in rows if r.get("game_date") != day.isoformat()}
    if wrong:
        raise RuntimeError(f"{day}: rows carry other dates {sorted(wrong)[:5]!r}")


def coerce_pitch_row(row: dict[str, str], day: date) -> dict[str, object] | None:
    """Turn one export row into one upsert payload. Return None when its key is incomplete."""
    game_pk = to_int(row.get("game_pk"))
    ab = to_int(row.get("at_bat_number"))
    pitch = to_int(row.get("pitch_number"))
    if game_pk is None or ab is None or pitch is None:
        return None
    out: dict[str, object] = {
        "game_pk": game_pk,
        "at_bat_number": ab,
        "pitch_number": pitch,
        "game_date": day,
        "season": day.year,
        "batter": to_int(row.get("batter")),
        "pitcher": to_int(row.get("pitcher")),
    }
    for src, target in PITCH_TRACKING_COLUMNS:
        out[target] = to_float(row.get(src))
    return out


# ---------------------------------------------------------------------------
# The sprint speeds
# ---------------------------------------------------------------------------

#: The CSV columns a sprint-speed row cannot go without.
SPRINT_SPEED_REQUIRED_COLUMNS = frozenset({"player_id", "sprint_speed", "competitive_runs"})


def check_sprint_speed_columns(header: Sequence[str] | None, season: int) -> None:
    """Raise ``ValueError`` when the CSV header lacks a required column.

    ``header`` is the reader's ``fieldnames``: None for a body with no line.
    """
    missing = SPRINT_SPEED_REQUIRED_COLUMNS - set(header or [])
    if missing:
        raise ValueError(
            f"Savant CSV for {season} missing columns: {sorted(missing)}. Got: {header}"
        )


def coerce_sprint_speed_row(row: dict[str, str], season: int) -> dict[str, object] | None:
    """Turn one CSV row into one upsert payload.

    Return None when the row lacks a player id, a speed or a run count.
    """
    player_id = to_int(row.get("player_id"))
    sprint_speed = to_float(row.get("sprint_speed"))
    comp_runs = to_int(row.get("competitive_runs"))
    if player_id is None or sprint_speed is None or comp_runs is None:
        return None
    return {
        "player_id": player_id,
        "season": season,
        "sprint_speed": sprint_speed,
        "competitive_runs": comp_runs,
        "bolts": to_int(row.get("bolts")),
        "hp_to_1b": to_float(row.get("hp_to_1b")),
    }


# ---------------------------------------------------------------------------
# The unknown-player filter
# ---------------------------------------------------------------------------


def filter_to_known_players(conn, rows: list[dict]) -> list[dict]:
    """Return the rows whose player is in ``raw.players``.

    Savant can publish a player before our pitch feed has seen him, and the raw
    tables carry a foreign key to ``raw.players``. A dropped row beats a failed
    batch; the caller logs the count. The leaderboard loader and the
    sprint-speed loader use it.
    """
    if not rows:
        return []
    ids = sorted({int(r["player_id"]) for r in rows})
    with conn.cursor() as cur:
        cur.execute("SELECT player_id FROM raw.players WHERE player_id = ANY(%s)", (ids,))
        known = {r[0] for r in cur.fetchall()}
    return [r for r in rows if int(r["player_id"]) in known]
