"""Fetch step: read a Baseball Savant CSV, or the JSON a Savant page embeds.

One copy for the three Savant loaders, and for the game loader's park lookup.
The three loaders differ in the URL they ask for. They share the GET and the
CSV reader. The leaderboard run and the pitch run share the pause between two
requests; the sprint-speed run does not pause.
"""

from __future__ import annotations

import csv
import io
import json
import logging
from datetime import date
from typing import Any
from urllib.parse import urlencode

from ingest.mlb import client as mlb_client
from ingest.mlb.client import RetryPolicy
from ingest.savant.board_registry import (
    BASE,
    PROBE_SEASON,
    SavantBoard,
)

log = logging.getLogger(__name__)


#: Savant blocks the default urllib user agent.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (baseball-sim-etl)",
    "Accept": "text/csv,application/octet-stream,*/*",
}


#: A full-roster season pull takes one to three minutes.
FETCH_TIMEOUT_S = 180


#: Two retries of a transient failure, the first after two seconds, the second after four.
FETCH_POLICY = RetryPolicy(retries=2, first_wait_s=2.0)


#: The pause between two fetches, so a whole run does not look like a hammering client.
PAUSE_BETWEEN_FETCHES_S = 1.5


#: The pitch-level search export, the source of the per-pitch tracking.
PITCH_SEARCH_URL = f"{BASE}/statcast_search/csv"


#: The sprint-speed board. It has its own loader, so the registry does not hold it.
SPRINT_SPEED_URL = f"{BASE}/leaderboard/sprint_speed"


class SeasonParamError(RuntimeError):
    """The board ignored the season parameter, so its rows are the wrong year."""


class SavantFetchError(RuntimeError):
    """The board returned something that is not CSV."""


# ---------------------------------------------------------------------------
# The URL of each loader
# ---------------------------------------------------------------------------


def build_board_url(
    board: SavantBoard, season: int, split_value: str = "", asof: date | None = None
) -> str:
    """Return the URL of one pull of ``board`` for ``season``.

    ``split_value`` is one value of the board's split pull: the pitcher's hand
    on the swing boards, Savant's position code on the outs-above-average board.
    The board names the parameter (``board.split_param``). An empty value sends
    nothing. ``asof`` pulls the season up to that date. It raises ``ValueError``
    on a board with no date control.
    """
    params: dict[str, str] = {}
    params.update(board.extra)
    params.update(board.season_params(season))
    if split_value:
        params[board.split_param] = split_value
    if asof is not None:
        # The window starts on 1 January, so it holds the season up to and
        # including the cutoff: what a simulator on that date would have seen.
        if not board.supports_date_range:
            raise ValueError(f"{board.name} has no date control; it cannot be pulled as of a date")
        params["dateStart"] = f"{season}-01-01"
        params["dateEnd"] = asof.isoformat()
    params["csv"] = "true"
    return f"{board.url}?{urlencode(params)}"


def build_pitch_search_url(day: date) -> str:
    """Return the search-export URL for the regular-season pitches of ``day``."""
    params = {
        "all": "true",
        "hfSea": f"{day.year}|",
        "player_type": "batter",
        "game_date_gt": day.isoformat(),
        "game_date_lt": day.isoformat(),
        # Regular season only, as the leaderboards' ``gameType=Regular``. Without
        # it, a March request returns spring-training pitches no pool row joins to.
        "hfGT": "R|",
        "type": "details",
    }
    return f"{PITCH_SEARCH_URL}?{urlencode(params)}"


def build_sprint_speed_url(season: int) -> str:
    """Return the URL of the sprint-speed board for ``season``.

    ``min=0`` asks for every runner; Savant still applies its own floor of
    5 runs. The table keeps ``competitive_runs``, so a reader can set its own
    minimum.
    """
    params = {
        "year": str(season),
        "position": "",
        "team": "",
        "min": "0",
        "csv": "true",
    }
    return f"{SPRINT_SPEED_URL}?{urlencode(params)}"


# ---------------------------------------------------------------------------
# The GET
# ---------------------------------------------------------------------------


def fetch_csv(url: str) -> str:
    """GET ``url`` and return its body without a leading byte-order mark.

    The MLB client does the GET and retries a transient failure by
    ``FETCH_POLICY``. Any other failure, and the last retry's, raises the
    original error. The mark must go: a kept mark sticks to a quoted first
    header, and it hides an HTML page from the guard in ``parse_rows``.
    """
    resp = mlb_client.get(
        url,
        headers=HEADERS,
        timeout_s=FETCH_TIMEOUT_S,
        policy=FETCH_POLICY,
        logger=log,
        label="Savant",
    )
    return resp.text.removeprefix("﻿")


def fetch_sprint_speed_csv(season: int) -> str:
    """Return the sprint-speed CSV of ``season``. Raise ``ValueError`` on an empty body."""
    body = fetch_csv(build_sprint_speed_url(season))
    if not body.strip():
        raise ValueError("Empty response from Savant")
    return body


# ---------------------------------------------------------------------------
# The CSV reader
# ---------------------------------------------------------------------------


def open_csv(body: str) -> csv.DictReader[str]:
    """Return the reader of a CSV body.

    ``fieldnames`` holds the header. The reader then gives one dict per row,
    and reads each row only when the caller asks for it.
    """
    return csv.DictReader(io.StringIO(body))


def parse_rows(body: str) -> list[dict[str, str]]:
    """Parse a CSV body into rows. Raise ``SavantFetchError`` on an HTML page.

    The guard checks the payload, not the transport, so it lives here and not in
    ``fetch_csv``. Several Savant boards answer a parameter they reject with the
    rendered page and HTTP 200. Parsed as CSV, that page gives no rows and no
    error, which reads as an empty season.
    """
    if body.lstrip()[:1] == "<":
        raise SavantFetchError("HTML, not CSV — the board rejected a parameter")
    return list(open_csv(body))


# ---------------------------------------------------------------------------
# The season probe
# ---------------------------------------------------------------------------


def probe_season_param(board: SavantBoard, fetcher=fetch_csv) -> None:
    """Raise ``SeasonParamError`` unless the board honours its season parameter.

    The probe asks for a season with no Statcast data. An honoured parameter
    returns no rows. Any row means the board ignores the parameter, and every
    pull would carry the current season.
    """
    body = fetcher(build_board_url(board, PROBE_SEASON))
    rows = parse_rows(body)
    if rows:
        raise SeasonParamError(
            f"{board.name}: asked for {PROBE_SEASON} and got {len(rows)} rows. "
            f"The season parameter (style {board.season_style!r}) is being ignored, so "
            f"every pull would write the current season under the wrong year."
        )
    log.info("%s: season parameter honoured (style %s).", board.name, board.season_style)


# ---------------------------------------------------------------------------
# The JSON a Savant page embeds
# ---------------------------------------------------------------------------


class SavantScrapeError(RuntimeError):
    """Savant returned a page this parser cannot read.

    Some Savant data, such as the venue dimensions, exists only as an inline
    ``var data = …`` literal in an HTML page. The parse fails loudly. After a
    change to the page, a blind slice raises an opaque JSONDecodeError or,
    worse, parses a DIFFERENT object and writes wrong stadium dimensions.
    """


def parse_embedded_json(html: str, start_marker: str, end_marker: str, end_pad: int) -> Any:
    """Return the parsed JSON literal between ``start_marker`` and ``end_marker``.

    ``start_marker`` ends with the literal's opening bracket or brace.
    ``end_pad`` is the number of characters of ``end_marker`` that belong to
    the literal. Raises :class:`SavantScrapeError` when a marker is missing or
    the slice is not valid JSON.
    """
    start = html.find(start_marker)
    if start == -1:
        raise SavantScrapeError(
            f"start marker {start_marker!r} not found in the Savant response "
            f"({len(html)} bytes) — the page shape has changed"
        )
    payload_start = start + len(start_marker) - 1  # keep the opening bracket or brace
    end = html.find(end_marker, payload_start)
    if end == -1:
        raise SavantScrapeError(
            f"end marker {end_marker!r} not found after offset {payload_start} — "
            "the page shape has changed"
        )
    try:
        return json.loads(html[payload_start : end + end_pad])
    except json.JSONDecodeError as exc:
        raise SavantScrapeError(
            f"embedded Savant payload between {start_marker!r} and {end_marker!r} "
            f"is not valid JSON: {exc}"
        ) from exc
