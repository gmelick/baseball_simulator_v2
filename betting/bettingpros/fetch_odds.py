"""Get BettingPros' odds for an MLB game and build one row per book.

The module holds BettingPros' market and book ids, the first-five rules, the pure functions
that turn a market's selections into rows, the pure functions that match a game to its
BettingPros event, and the provider class. The class holds every step
that reads its settings, its caches or the network: the reads, the caches, the game
match, the offers and the first-five checks. The API root and the error text of a failed
read sit beside the class.
"""

from __future__ import annotations

import logging
import os
import time
import unicodedata
import urllib.parse
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any, NamedTuple, TypeVar

from betting.markets import (
    BETTABLE_BOOKS,
    BOOK_NAMES,
    GAME_MARKET_KIND,
    GAME_MARKET_SIDE,
    GAME_MARKET_TYPES,
    GAME_ODDS_FIELDS,
    GRADED_BOOK_PREFERENCE,
    PROP_STATS,
)
from betting.pricing import implied_prob_from_american
from ingest.mlb import client as mlb_client
from ingest.mlb.client import RetryPolicy
from ingest.mlb.schedule import is_postponed, played_index, schedule_entries

log = logging.getLogger("betting.bettingpros")


# ---------------------------------------------------------------------------
# The market ids
# ---------------------------------------------------------------------------

#: Our game market name -> the BettingPros market id. The two team totals of
#: one segment share an id: the response holds one offer per team.
_GAME_MARKET_IDS: dict[str, int] = {
    "moneyline": 122,
    "total": 175,
    "runline": 176,
    "f1_moneyline": 278,
    "f5_moneyline": 279,
    "f1_total": 280,
    "f5_total": 281,
    "f1_runline": 282,
    "f5_runline": 283,
    "team_total_home": 277,
    "team_total_away": 277,
    "f5_team_total_home": 407,
    "f5_team_total_away": 407,
    "first_to_score": 286,
    "first_inning_run": 369,
}


if set(_GAME_MARKET_IDS) != set(GAME_MARKET_TYPES):  # pragma: no cover — an import-time guard
    raise RuntimeError(
        "BettingPros game market ids and GAME_MARKET_TYPES disagree: "
        f"{sorted(set(_GAME_MARKET_IDS) ^ set(GAME_MARKET_TYPES))}"
    )


#: Our prop market name -> the BettingPros market id.
_PROP_MARKET_IDS: dict[str, int] = {
    "strikeouts": 285,
    "hits": 287,
    "home_runs": 299,
    "earned_runs": 290,
    "walks": 408,
    "total_bases": 293,
    "rbis": 289,
    "singles": 295,
    "doubles": 291,
    "triples": 292,
    "runs": 288,
    "stolen_bases": 294,
    "hits_runs_rbis": 403,
    "outs_recorded": 405,
    "hits_allowed": 404,
}


if set(_PROP_MARKET_IDS) != set(PROP_STATS):  # pragma: no cover — an import-time guard
    raise RuntimeError(
        "BettingPros prop market ids and PROP_STATS disagree: "
        f"{sorted(set(_PROP_MARKET_IDS) ^ set(PROP_STATS))}"
    )


# ---------------------------------------------------------------------------
# The book ids
# ---------------------------------------------------------------------------

#: The BettingPros book id (``/v3/books``) -> our book name.
_BOOK_NAME_BY_ID: dict[int, str] = {
    0: "bettingprosconsensus",
    10: "fanduel",
    12: "draftkings",
    13: "caesars",
    14: "fanatics",
    15: "sugarhouse",
    18: "betrivers",
    19: "betmgm",
    24: "bet365",
    27: "partycasino",
    33: "thescorebet",
    36: "underdog",
    37: "prizepicks",
    38: "prophetx",
    39: "fliff",
    44: "thrivefantasy",
    45: "betr",
    49: "hardrock",
    53: "dabble",
    60: "novig",
    63: "sleeper",
    68: "kalshi",
    69: "fanduelpicks",
    70: "draftkingspick6",
    73: "polymarket",
    74: "draftkingspredictions",
    75: "polymarketus",
    76: "underdogpredict",
    78: "plus500",
}


if set(_BOOK_NAME_BY_ID.values()) != set(BOOK_NAMES):  # pragma: no cover — an import-time guard
    raise RuntimeError(
        "BettingPros book ids and BOOK_NAMES disagree: "
        f"{sorted(set(_BOOK_NAME_BY_ID.values()) ^ set(BOOK_NAMES))}"
    )


def _book_name(book_id: int) -> str:
    """Our name of a BettingPros book.

    A book we have no name for keeps its id, as ``'bp:99'``: its rows are stored, and no
    reader grades or bets them.
    """
    return _BOOK_NAME_BY_ID.get(book_id, f"bp:{book_id}")


# ---------------------------------------------------------------------------
# The first-five rules
#
# Some books post first-inning prices under a first-five label. Two rules drop
# those entries: a dated rule for a known book, and the "twin" rule for a book
# whose first-five line copies its own first-inning line.
# ---------------------------------------------------------------------------

#: A first-five market id -> the first-inning market it may copy.
F5_TWIN_MARKETS: dict[int, int] = {283: 282, 281: 280, 279: 278}


#: A book whose first-five entries are first-inning bets from this date on.
#: DraftKings (12) from 2025-03-01, found by the 300-game census.
F5_EXCLUDED_BOOKS: dict[int, date] = {12: date(2025, 3, 1)}


#: The first-five markets each dated exclusion covers. A listed book with no
#: entry here is excluded on all three. DraftKings' first-five moneyline is
#: kept: only 5 of its 71 rows are first-inning bets, and the load guard
#: refuses all 5.
F5_EXCLUDED_MARKETS: dict[int, frozenset[int]] = {12: frozenset({283, 281})}


def f5_excluded_markets(book_id: int) -> frozenset[int]:
    """The first-five markets a book's dated exclusion covers.

    It does not say whether the book is excluded at all;
    :func:`is_f5_dated_excluded` does.
    """
    return F5_EXCLUDED_MARKETS.get(int(book_id), frozenset(F5_TWIN_MARKETS))


def is_f5_dated_excluded(book_id: int, market_id: int, game_date: date | None) -> bool:
    """True when the dated rule drops this book's row of this market on this date.

    An unknown game date excludes nothing.
    """
    start = F5_EXCLUDED_BOOKS.get(int(book_id))
    if start is None or game_date is None:
        return False
    return start <= game_date and int(market_id) in f5_excluded_markets(book_id)


#: (book id, prop market id) -> the first and last official date, both included, on which
#: BettingPros files another bet's prices under this book and prop. DraftKings' hits (287)
#: of 2024-08-23 to 2024-09-05 hold hits + runs + RBIs prices. The last two days mix in
#: real hits prices, sometimes inside one player's entry, so no row of the window is kept.
PROP_EXCLUDED_WINDOWS: dict[tuple[int, int], tuple[date, date]] = {
    (12, 287): (date(2024, 8, 23), date(2024, 9, 5)),
}


def prop_excluded_books(market_id: int, game_date: date | None) -> frozenset[int]:
    """The books whose rows of this prop market are dropped on this date.

    An unknown game date excludes nothing.
    """
    if game_date is None:
        return frozenset()
    return frozenset(
        book_id
        for (book_id, market), (first, last) in PROP_EXCLUDED_WINDOWS.items()
        if market == market_id and first <= game_date <= last
    )


#: The largest implied-probability gap at which a first-five line counts as a
#: copy of the same book's first-inning line.
TWIN_PRICE_TOLERANCE = 0.03


#: The gap for the moneyline. Both moneylines sit at the line 1, and a
#: near-even game's real first-five price can sit within 0.03 of the
#: first-inning price. The evidence for copies is run lines only, so a
#: moneyline is a copy only at identical prices.
TWIN_MONEYLINE_PRICE_TOLERANCE = 0.0


#: The first-five markets whose twin test needs identical prices.
_EXACT_TWIN_MARKETS: frozenset[int] = frozenset({279})


def twin_price_tolerance(market_id: int) -> float:
    """The twin rule's price gap for a first-five market id."""
    if int(market_id) in _EXACT_TWIN_MARKETS:
        return TWIN_MONEYLINE_PRICE_TOLERANCE
    return TWIN_PRICE_TOLERANCE


#: The sides a row of each market kind must price.
#: A market that lacks a required side gets no row for any book.
_REQUIRED_SIDES: dict[str, tuple[str, ...]] = {
    "moneyline": ("home", "away"),
    "three_way": ("home", "away"),
    "runline": ("home", "away"),
    "total": ("over", "under"),
    "yes_no": ("yes", "no"),
    "prop": ("over", "under"),
}


#: The sides a row prices only when the book quotes them: a three-way market's tie.
_OPTIONAL_SIDES: dict[str, tuple[str, ...]] = {"three_way": ("draw",)}


#: A side's price, line and vendor stamp, read from one book's line.
_Quote = tuple[float | None, float | None, Any]


class _FirstInningReadError(RuntimeError):
    """Signal that the first-inning read failed, so the twin check cannot run.

    The first-five market then gets no rows.
    Without the check, a first-five row may be a first-inning bet under the wrong label.
    """


def _usable(ln: Mapping[str, Any]) -> bool:
    """Return True when a line is a price the book takes.

    A line flagged ``is_off`` or inactive, or a line without a price, is not a quote.
    """
    return not ln.get("is_off") and ln.get("active") is not False and ln.get("cost") is not None


def _opt_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _book_line(sel: Mapping[str, Any], book_id: int) -> dict[str, Any] | None:
    """Return the book's usable line on one selection, or ``None``.

    The feed normally lists one line per book per selection.
    When a book lists more than one usable line, the ``main`` line wins, else the first.
    """
    usable = [
        ln
        for book in sel.get("books") or []
        if _opt_int(book.get("id")) == book_id
        for ln in book.get("lines") or []
        if _usable(ln)
    ]
    if not usable:
        return None
    if len(usable) > 1:
        log.debug(
            "BettingPros: book %s lists %d usable lines on one selection; taking the main one",
            book_id,
            len(usable),
        )
        for ln in usable:
            if ln.get("main"):
                return ln
    return usable[0]


def _shared_opener(sides: Mapping[str, Mapping[str, Any]]) -> int | None:
    """Return the one book that opened every side, or ``None``.

    The rule matches the opening row's rule.
    Every side's ``opening_line`` must name a ``book_id`` and a ``cost``.
    All sides must name the same book.
    """
    openers: set[int] = set()
    for sel in sides.values():
        ol = sel.get("opening_line") or {}
        opener_id = _opt_int(ol.get("book_id"))
        if opener_id is None or _opt_float(ol.get("cost")) is None:
            return None
        openers.add(opener_id)
    return openers.pop() if len(openers) == 1 else None


def _stamp(value: Any) -> datetime | None:
    """Return a vendor stamp as a timezone-aware UTC datetime, or ``None``.

    The vendor writes UTC text with no zone, e.g. ``"2026-09-10 16:15:50"``.
    """
    if not value:
        return None
    parsed = _parse_utc(str(value))
    return None if parsed is None else parsed.replace(tzinfo=UTC)


def _books_on(sides: Mapping[str, Mapping[str, Any]]) -> list[int]:
    """Return every book id on the given sides, in the order the books first appear."""
    seen: list[int] = []
    for sel in sides.values():
        for book in sel.get("books") or []:
            book_id = _opt_int(book.get("id"))
            if book_id is not None and book_id not in seen:
                seen.append(book_id)
    return seen


def _same_line(
    a: Mapping[str, Any], b: Mapping[str, Any], tolerance: float = TWIN_PRICE_TOLERANCE
) -> bool:
    """Return True when two lines have the same line and prices within ``tolerance``.

    ``tolerance`` is a gap in implied probability; ``0.0`` asks for identical prices.
    """
    cost_a, cost_b = _opt_float(a.get("cost")), _opt_float(b.get("cost"))
    if cost_a is None or cost_b is None:
        return False
    if _opt_float(a.get("line")) != _opt_float(b.get("line")):
        return False
    if cost_a == 0 or cost_b == 0:
        # 0 is the vendor's placeholder for no price: two placeholders match.
        return cost_a == cost_b
    gap = implied_prob_from_american(cost_a) - implied_prob_from_american(cost_b)
    return abs(gap) <= tolerance


def _tie_rules_out_twin(
    f5_tie: Mapping[str, Any] | None,
    f1_tie: Mapping[str, Any] | None,
    tolerance: float = TWIN_PRICE_TOLERANCE,
) -> bool:
    """Return True when the ties show that a first-five entry is not a first-inning copy.

    A first-five tie that the first-inning entry lacks rules out a copy.
    A first-five tie beyond ``tolerance`` of the first-inning tie also rules out a copy.
    A first-five entry with no tie decides nothing; the team sides decide.
    On a near-even game the team sides match within the tolerance, so the tie must decide.
    """
    if f5_tie is None:
        return False
    if f1_tie is None:
        return True
    return not _same_line(f5_tie, f1_tie, tolerance)


def _opt_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# The sides and the rows: pure functions of one market's selections
# ---------------------------------------------------------------------------


def _game_sides(
    kind: str,
    selections: list[dict[str, Any]],
    home_abbrev: Any,
    away_abbrev: Any,
) -> dict[str, dict[str, Any]]:
    """Return the market's selections keyed by side; the first selection of a side wins.

    A moneyline or run line names the team in ``participant``.
    The tie of a three-way moneyline carries ``selection == 'draw'``.
    The vendor sometimes adds an unrelated yes / no pair to the first-five moneyline.
    Those selections have no participant and no ``draw``, so the function skips them.
    A total has an over and an under side; a yes / no market has a yes and a no side.
    """
    sides: dict[str, dict[str, Any]] = {}
    for sel in selections:
        key: str | None = None
        if kind in ("moneyline", "three_way", "runline"):
            participant = sel.get("participant")
            if participant and participant == home_abbrev:
                key = "home"
            elif participant and participant == away_abbrev:
                key = "away"
            elif kind == "three_way":
                name = str(sel.get("selection") or sel.get("label") or "").lower()
                key = "draw" if name == "draw" else None
        elif kind == "total":
            label = str(sel.get("label") or sel.get("selection") or "").lower()
            key = "over" if "over" in label else "under" if "under" in label else None
        elif kind == "yes_no":
            name = str(sel.get("selection") or sel.get("label") or "").lower()
            key = name if name in ("yes", "no") else None
        if key is not None and key not in sides:
            sides[key] = sel
    return sides


def _prop_sides(offer: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Return a prop offer's over and under selections, keyed ``over`` / ``under``."""
    sides: dict[str, dict[str, Any]] = {}
    for sel in offer.get("selections", []):
        label = str(sel.get("label") or sel.get("selection") or "").lower()
        key = "over" if "over" in label else "under" if "under" in label else None
        if key is not None and key not in sides:
            sides[key] = sel
    return sides


def _fill(kind: str, row: dict[str, Any], quote: Mapping[str, _Quote]) -> None:
    """Write one book's quote into the columns of the market kind.

    Each market fills only its own columns; two markets never share one row.
    A total, yes / no or prop row also gets ``over_line`` / ``under_line``.
    The load guard (``betting/validate_odds.py``) reads those two lines.
    """

    def cost(key: str) -> float | None:
        return quote[key][0] if key in quote else None

    def line(key: str) -> float | None:
        return quote[key][1] if key in quote else None

    if kind in ("moneyline", "three_way"):
        row["home_ml"], row["away_ml"] = cost("home"), cost("away")
        if kind == "three_way":
            row["draw_ml"] = cost("draw")
    elif kind == "runline":
        row["home_spread"], row["home_spread_ml"] = line("home"), cost("home")
        row["away_spread"], row["away_spread_ml"] = line("away"), cost("away")
    elif kind == "total":
        row["over_ml"], row["under_ml"] = cost("over"), cost("under")
        row["over_line"], row["under_line"] = line("over"), line("under")
        row["total_line"] = line("over")
    elif kind == "yes_no":
        # "A run in the first inning: yes" is "over 0.5 first-inning runs".
        row["over_ml"], row["under_ml"] = cost("yes"), cost("no")
        row["over_line"], row["under_line"] = line("yes"), line("no")
        priced = row["over_ml"] is not None or row["under_ml"] is not None
        row["total_line"] = 0.5 if priced else None
    elif kind == "prop":
        row["over_ml"], row["under_ml"] = cost("over"), cost("under")
        row["over_line"], row["under_line"] = line("over"), line("under")
        row["line"] = line("over") if line("over") is not None else line("under")


def _rows(
    base: Mapping[str, Any],
    kind: str,
    sides: Mapping[str, dict[str, Any]],
    line_type: str,
    *,
    excluded: frozenset[int] = frozenset(),
    opener_is_twin: bool = False,
) -> list[dict[str, Any]]:
    """Return one row per book for a market's sides.

    Each row is a copy of ``base`` with one book's prices and our name of the book.
    A market that lacks a required side gets no rows.

    On ``'opening'`` the function returns at most one row, the opener's.
    Every required side must name the same opening book, or the market gets no row.
    A three-way tie joins the row only when the same book opened the tie.
    An excluded opener, or an opener that copies its first-inning opener, gets no row.
    The stamp ``book_line_at`` is the newest ``created`` of the row's sides.

    On another line type, each book with a usable line on every required side gets a row.
    The rows keep the payload's book order; the vendor's blend is one of them.
    The stamp is the newest ``updated`` of the row's sides.
    """
    required = _REQUIRED_SIDES[kind]
    optional = tuple(k for k in _OPTIONAL_SIDES.get(kind, ()) if k in sides)
    if any(k not in sides for k in required):
        return []

    def make_row(book_id: int, quote: Mapping[str, _Quote]) -> dict[str, Any]:
        row = dict(base)
        row["book"] = _book_name(book_id)
        _fill(kind, row, quote)
        stamps = [s for s in (_stamp(q[2]) for q in quote.values()) if s is not None]
        row["book_line_at"] = max(stamps) if stamps else None
        return row

    if line_type == "opening":
        quote: dict[str, _Quote] = {}
        openers: set[int] = set()
        for key in required:
            ol = sides[key].get("opening_line") or {}
            opener_id, cost = _opt_int(ol.get("book_id")), _opt_float(ol.get("cost"))
            if opener_id is None or cost is None:
                return []
            openers.add(opener_id)
            quote[key] = (cost, _opt_float(ol.get("line")), ol.get("created"))
        if len(openers) != 1:
            return []  # two openers: no one book opened the market
        opener = openers.pop()
        if opener in excluded or opener_is_twin:
            return []
        for key in optional:
            ol = sides[key].get("opening_line") or {}
            cost = _opt_float(ol.get("cost"))
            if _opt_int(ol.get("book_id")) == opener and cost is not None:
                quote[key] = (cost, _opt_float(ol.get("line")), ol.get("created"))
        return [make_row(opener, quote)]

    book_ids = _books_on({k: sides[k] for k in required})
    rows: list[dict[str, Any]] = []
    for book_id in book_ids:
        if book_id in excluded:
            continue
        lines = {k: _book_line(sides[k], book_id) for k in (*required, *optional)}
        if any(lines[k] is None for k in required):
            continue
        quote = {
            k: (_opt_float(ln.get("cost")), _opt_float(ln.get("line")), ln.get("updated"))
            for k, ln in lines.items()
            if ln is not None
        }
        rows.append(make_row(book_id, quote))
    return rows


# ---------------------------------------------------------------------------
# The game match
#
# BettingPros has its own event id for each game, so a game is found by its
# date, its two teams and its start time.
# ---------------------------------------------------------------------------

#: The largest gap between a game's start and its BettingPros event.
#: A larger gap is no match, so the game never takes another game's prices.
_MAX_EVENT_TIME_DELTA = timedelta(hours=2)


#: The largest gap when the event is the two teams' only one that day. The
#: vendor sometimes keeps a game's first start time after MLB moves it: game
#: 745169 started 2024-06-07 18:15Z, and the vendor's event stayed at
#: 2024-06-08 00:15Z, the evening of the same day in St. Louis.
_MAX_SINGLE_EVENT_DELTA = timedelta(hours=12)


class _Game(NamedTuple):
    """What the MLB schedule says about one game. Most games fill only the first four.

    Every time is naive UTC, as :func:`_parse_utc` gives it.
    """

    #: The local date of play (``officialDate``), the date BettingPros lists the game
    #: under. A night game's UTC start often falls on the next day.
    official_date: str
    home_name: str
    away_name: str
    start: datetime | None
    #: A suspended game's later dates and starts. The vendor may list it there.
    resumption_dates: tuple[str, ...] = ()
    resumption_starts: tuple[datetime, ...] = ()
    #: The last start the game was postponed from, or ``None``.
    postponed_start: datetime | None = None
    #: MLB's code: ``'N'`` no double-header, ``'Y'`` a straight one (game 2 follows
    #: game 1), ``'S'`` a split one (each game has its own start).
    double_header: str | None = None
    #: True for game 2 of a straight double-header with no listed start. MLB then
    #: gives game 1's start plus 5 minutes, so ``start`` points at the wrong game.
    start_is_placeholder: bool = False


def _parse_utc(value: str) -> datetime | None:
    """Parse a UTC timestamp from either source as a naive datetime, or return ``None``.

    The MLB schedule writes ``"2026-09-08T22:35:00Z"``.
    BettingPros writes ``"2026-09-08 22:35:00"``, with no zone, but also in UTC.
    So the naive datetimes from the two sources compare directly.
    """
    v = value.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(v, fmt)
        except ValueError:
            continue
    return None


def _normalize_name(name: str) -> str:
    """Return the name key: lower case, no accents or punctuation, single spaces."""
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    kept = "".join(c if c.isalnum() or c.isspace() else " " for c in ascii_only)
    return " ".join(kept.lower().split())


def _parse_game(data: Mapping[str, Any]) -> _Game:
    """One game's facts from its ``schedule?gamePk=`` answer.

    MLB lists a game once per date it touched. A made-up game has a postponed
    entry, then a played one. A suspended game has two "Final" entries: the
    first pitch and the resumption. The facts come from the PLAYED entry: the
    first that is not postponed, or the first when every entry is postponed.

    Raises ``LookupError`` when the answer lists no entry, and ``KeyError``
    when the played entry lacks its date or a team.
    """
    entries = schedule_entries(data)
    if not entries:
        raise LookupError("the schedule lists no entry for the game")
    played_i = played_index(entries)
    played = entries[played_i][1]
    official_date = str(played["officialDate"])
    start = _parse_utc(str(played.get("gameDate", "")))

    dates: list[str] = []
    starts: list[datetime] = []
    for day_date, entry in entries[played_i + 1 :]:
        if is_postponed(entry):
            continue
        for value in (day_date, entry.get("officialDate")):
            if value and str(value) not in (official_date, *dates):
                dates.append(str(value))
        resumed = _parse_utc(str(entry.get("gameDate", "")))
        if resumed is not None and resumed != start and resumed not in starts:
            starts.append(resumed)

    earlier = [_parse_utc(str(entry.get("gameDate", ""))) for _, entry in entries[:played_i]]
    postponed = [t for t in earlier if t is not None]
    double_header = played.get("doubleHeader")
    return _Game(
        official_date=official_date,
        home_name=str(played["teams"]["home"]["team"]["name"]),
        away_name=str(played["teams"]["away"]["team"]["name"]),
        start=start,
        resumption_dates=tuple(dates),
        resumption_starts=tuple(starts),
        postponed_start=postponed[-1] if postponed else None,
        double_header=None if double_header is None else str(double_header),
        start_is_placeholder=(
            double_header == "Y"
            and played.get("gameNumber") == 2
            and (played.get("status") or {}).get("startTimeTBD") is True
        ),
    )


def _same_team_events(slate: list[dict[str, Any]], game: _Game) -> list[dict[str, Any]]:
    """The slate's events between the game's two teams, with the same home team.

    The vendor's nickname matches the end of the MLB name ("Tigers" in
    "Detroit Tigers"). A participant without an id raises ``KeyError``, and
    the caller treats it as no match.
    """
    home, away = _normalize_name(game.home_name), _normalize_name(game.away_name)
    events = []
    for e in slate:
        parts = {p["id"]: _normalize_name(p["name"]) for p in e.get("participants", [])}
        home_nick = parts.get(e.get("home"), "")
        away_nick = parts.get(e.get("visitor"), "")
        if home.endswith(home_nick) and away.endswith(away_nick) and home_nick:
            events.append(e)
    return events


def _match_game_two(
    game_pk: int, played: list[dict[str, Any]], game: _Game
) -> dict[str, Any] | None:
    """The vendor event of game 2 of a straight double-header with no listed start.

    The placeholder start sits nearest game 1's event. So the function takes
    the LATER of exactly two same-team events on the played slate. Any
    other count, or two events at one time, is no match (a WARNING).
    """
    starts = [(_parse_utc(str(e.get("scheduled", ""))), e) for e in played]
    timed = [(start, e) for start, e in starts if start is not None]
    if len(played) != 2 or len(timed) != 2 or timed[0][0] == timed[1][0]:
        log.warning(
            "BettingPros: game_pk %s is game 2 of a straight double-header with no "
            "listed start; the played slate holds %d same-team events (%s), not two at "
            "two times, so treating it as unmatched rather than take game 1's event",
            game_pk,
            len(played),
            ", ".join(str(e.get("scheduled")) for e in played) or "none",
        )
        return None
    event = max(timed, key=lambda pair: pair[0])[1]
    made_up = ""
    if game.postponed_start is not None:
        made_up = f"; the game was postponed from {game.postponed_start} and made up"
    log.info(
        "BettingPros: game_pk %s matched event %s (scheduled=%s): game 2 of a straight "
        "double-header with no listed start, the later of the two events%s",
        game_pk,
        event.get("id"),
        event.get("scheduled"),
        made_up,
    )
    return event


#: The most ``/offers`` pages read for one (event, market). The API pages
#: at 10 offers, and a batter market fills two to three pages. The cap only
#: stops a pager that never ends.
_MAX_OFFER_PAGES = 20


#: The key type and the payload type of a time-to-live cache (see ``_store``).
_K = TypeVar("_K")
_V = TypeVar("_V")


# ---------------------------------------------------------------------------
# The provider
# ---------------------------------------------------------------------------


#: The BettingPros v3 API root.
_BP_BASE = "https://api.bettingpros.com/v3"


def _describe_error(exc: BaseException, url: str, api_key: str | None) -> str:
    """The error for a log line, with the URL's query and the API key taken out."""
    text = f"{type(exc).__name__}: {exc}".replace(url, mlb_client.log_target(url))
    if api_key:
        text = text.replace(api_key, "<api key>")
    return text


class BettingProsOddsProvider:
    """The BettingPros odds provider.

    ``offers_cache_ttl_s`` is the cache lifetime in seconds; ``None`` reads
    ``ODDS_OFFERS_CACHE_TTL_S`` (default 30). ``max_retries`` and
    ``retry_wait_s`` set the retries and the first wait; ``None`` reads
    ``BETTINGPROS_MAX_RETRIES`` (default 0) and ``BETTINGPROS_RETRY_WAIT_S``
    (default 2.0). ``clock`` and ``sleep`` are injectable for tests.

    ``read_failures`` counts each failed read the provider caught. A normal
    absence (no event, no offer, a matcher decline) does not count. The
    historical loader keeps a game whose count grew off its done-list.
    """

    # ------------------------------------------------- the settings and the constructor
    API_KEY_ENV = "ODDS_API_KEY"
    MAX_RETRIES_ENV = "BETTINGPROS_MAX_RETRIES"
    RETRY_WAIT_ENV = "BETTINGPROS_RETRY_WAIT_S"
    DEFAULT_MAX_RETRIES = 0
    #: The first wait in seconds; it doubles per retry.
    DEFAULT_RETRY_WAIT_S = 2.0
    #: The longest wait before one retry, a ``Retry-After`` included.
    RETRY_WAIT_CAP_S = 60.0
    OFFERS_CACHE_TTL_ENV = "ODDS_OFFERS_CACHE_TTL_S"
    DEFAULT_OFFERS_CACHE_TTL_S = 30.0

    def __init__(
        self,
        api_key: str | None = None,
        *,
        timeout: float = 15.0,
        offers_cache_ttl_s: float | None = None,
        clock: Callable[[], float] | None = None,
        max_retries: int | None = None,
        retry_wait_s: float | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._api_key = api_key or os.environ.get(self.API_KEY_ENV)
        self._timeout = timeout
        if offers_cache_ttl_s is None:
            offers_cache_ttl_s = float(
                os.environ.get(self.OFFERS_CACHE_TTL_ENV, self.DEFAULT_OFFERS_CACHE_TTL_S)
            )
        self._offers_cache_ttl_s = float(offers_cache_ttl_s)
        self._clock: Callable[[], float] = clock or time.monotonic
        if max_retries is None:
            max_retries = int(os.environ.get(self.MAX_RETRIES_ENV, self.DEFAULT_MAX_RETRIES))
        if retry_wait_s is None:
            retry_wait_s = float(os.environ.get(self.RETRY_WAIT_ENV, self.DEFAULT_RETRY_WAIT_S))
        self._max_retries: int = self.DEFAULT_MAX_RETRIES
        self._retry_wait_s: float = self.DEFAULT_RETRY_WAIT_S
        self.set_retry_policy(max_retries, retry_wait_s)
        self._retry_sleep: Callable[[float], None] = sleep or time.sleep
        self.read_failures = 0

        # Found lookups, kept for the process lifetime.
        self._event_cache: dict[int, dict[str, Any]] = {}
        self._game_cache: dict[int, _Game] = {}
        self._player_name_cache: dict[int, str] = {}
        # Failed lookups and payloads, kept for one time-to-live: (stored_at, payload).
        self._failed_lookups: dict[tuple[str, int], tuple[float, None]] = {}
        self._offers_cache: dict[tuple[int, int], tuple[float, list[dict[str, Any]]]] = {}
        self._events_by_date_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        # The first-five exclusions already logged, per (event, market, book).
        self._f5_logged: set[tuple[int, int, str]] = set()

    def set_retry_policy(self, max_retries: int, retry_wait_s: float) -> None:
        """Set the number of retries of a transient read failure and the first wait.

        ``max_retries`` is a whole number, 0 or more (0 means one attempt).
        ``retry_wait_s`` is 0 or more seconds. Any other value raises
        ``ValueError``.
        """
        if max_retries < 0 or int(max_retries) != max_retries:
            raise ValueError(f"max_retries must be a whole number >= 0, not {max_retries!r}")
        if not retry_wait_s >= 0:  # a NaN fails this test too
            raise ValueError(f"retry_wait_s must be >= 0 seconds, not {retry_wait_s!r}")
        self._max_retries = int(max_retries)
        self._retry_wait_s = float(retry_wait_s)

    # ----------------------------------------------------------- the client (the reads)
    def _http_get_json(self, url: str, headers: dict[str, str] | None = None) -> dict[str, Any]:
        """GET ``url`` and decode its JSON body. Every vendor and MLB read uses it.

        The read goes through the one client (``ingest.mlb.client``) with this
        provider's policy: up to ``max_retries`` retries of a transient failure,
        a wait that doubles from ``retry_wait_s`` and stops at
        :attr:`RETRY_WAIT_CAP_S`. Each retry logs one INFO line without the
        query or the API key. After the last retry the original error raises.
        """
        return mlb_client.get_json(
            url,
            headers=headers,
            timeout_s=self._timeout,
            policy=RetryPolicy(self._max_retries, self._retry_wait_s, self.RETRY_WAIT_CAP_S),
            sleep=self._retry_sleep,
            logger=log,
            label="BettingPros",
            describe=lambda exc: _describe_error(exc, url, self._api_key),
        )

    def _bp_get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        """GET a BettingPros v3 endpoint (the network seam stubbed in tests)."""
        if not self._api_key:
            raise RuntimeError(
                f"BettingProsOddsProvider needs an API key — set {self.API_KEY_ENV}."
            )
        qs = urllib.parse.urlencode(params)
        url = f"{_BP_BASE}/{path}?{qs}"
        return self._http_get_json(
            url, headers={"x-api-key": self._api_key, "Content-Type": "application/json"}
        )

    def _mlb_get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        """GET an MLB Stats API endpoint (the network seam stubbed in tests)."""
        qs = urllib.parse.urlencode(params)
        return self._http_get_json(f"{mlb_client.API_V1}/{path}?{qs}")

    # ----------------------------------------------------------------------- the caches
    def _is_fresh(self, stored_at: float) -> bool:
        """True while a cache entry stored at ``stored_at`` is inside the time-to-live."""
        return self._clock() - stored_at < self._offers_cache_ttl_s

    def _failed_recently(self, kind: str, key: int) -> bool:
        """True while a failed ``kind`` lookup of ``key`` is inside the time-to-live.

        ``kind`` is ``'game'``, ``'event'`` or ``'player'``.
        """
        hit = self._failed_lookups.get((kind, int(key)))
        return hit is not None and self._is_fresh(hit[0])

    def _note_failed_lookup(self, kind: str, key: int) -> None:
        """Keep a failed lookup for one time-to-live (see :meth:`_failed_recently`)."""
        self._store(self._failed_lookups, (kind, int(key)), None)

    def _store(self, cache: dict[_K, tuple[float, _V]], key: _K, payload: _V) -> None:
        """Put ``payload`` in ``cache`` under ``key`` after dropping every stale entry.

        The drop holds a cache to one time-to-live's worth of entries.
        A time-to-live of 0 stores nothing.
        """
        if self._offers_cache_ttl_s <= 0:
            return
        stale = [k for k, (stored_at, _) in cache.items() if not self._is_fresh(stored_at)]
        for k in stale:
            del cache[k]
        cache[key] = (self._clock(), payload)

    def forget_failed_lookups(self) -> None:
        """Drop every stored failed lookup, so the next call reads again.

        The historical loader calls this before each game. Without it, a
        failure stored in one game cuts the next game short without a count
        in ``read_failures``.
        """
        self._failed_lookups.clear()

    def forget_game(self, game_pk: int) -> None:
        """Drop every cached fact of one game, so the next call reads it again.

        A game postponed or suspended after its lookup otherwise keeps its old
        start and event. The live pipeline calls this for such a game.
        """
        key = int(game_pk)
        self._game_cache.pop(key, None)
        self._event_cache.pop(key, None)
        self._failed_lookups.pop(("game", key), None)
        self._failed_lookups.pop(("event", key), None)

    # ------------------------------------------------------------------- the game match
    def _resolve_game(self, game_pk: int) -> _Game | None:
        """``game_pk`` → what the MLB schedule says about the game, or ``None``.

        A found game stays cached for the process lifetime. A failure stays
        for one time-to-live. A read that raised counts in ``read_failures``.
        """
        if game_pk in self._game_cache:
            return self._game_cache[game_pk]
        if self._failed_recently("game", game_pk):
            return None
        game: _Game | None = None
        read_done = False
        try:
            data = self._mlb_get("schedule", {"sportId": 1, "gamePk": game_pk})
            read_done = True
            game = _parse_game(data)
        except Exception as exc:  # noqa: BLE001
            log.warning("BettingPros: could not resolve game_pk %s: %s", game_pk, exc)
            if not read_done:
                self.read_failures += 1  # the schedule read failed
        if game is None:
            self._note_failed_lookup("game", game_pk)
        else:
            self._game_cache[game_pk] = game
        return game

    def _events_for_date(self, date_str: str) -> list[dict[str, Any]]:
        """The BettingPros events of one date, from the per-date cache while fresh.

        A read failure raises to the caller and is not cached.
        """
        hit = self._events_by_date_cache.get(date_str)
        if hit is not None and self._is_fresh(hit[0]):
            return hit[1]
        data = self._bp_get("events", {"sport": "MLB", "date": date_str})
        events = list(data.get("events", []))
        self._store(self._events_by_date_cache, date_str, events)
        return events

    def _resolve_event(self, game_pk: int) -> dict[str, Any] | None:
        """``game_pk`` → its BettingPros event, or ``None``.

        With a known start, :meth:`_match_by_start` picks the event. Without
        one, the method takes a lone same-team event and refuses two.

        A matched event stays cached for the process lifetime. No match stays
        for one time-to-live. A failed slate read counts in ``read_failures``;
        no match does not.
        """
        if game_pk in self._event_cache:
            return self._event_cache[game_pk]
        if self._failed_recently("event", game_pk):
            return None
        event: dict[str, Any] | None = None
        game = self._resolve_game(game_pk)
        if game is not None:
            read_done = False
            try:
                slate = self._events_for_date(game.official_date)
                read_done = True
                candidates = _same_team_events(slate, game)
                if game.start is not None:
                    event = self._match_by_start(game_pk, candidates, game, game.start)
                elif len(candidates) == 1:
                    # No start to check against, but only one team match: take it.
                    event = candidates[0]
                elif len(candidates) > 1:
                    # Two or more matches and no start to tell them apart: refuse.
                    log.warning(
                        "BettingPros: %d events matched game_pk %s (double-header) but "
                        "the game's own start time is unknown — refusing to guess which",
                        len(candidates),
                        game_pk,
                    )
            except Exception as exc:  # noqa: BLE001
                log.warning("BettingPros: event lookup failed for game_pk %s: %s", game_pk, exc)
                if not read_done:
                    self.read_failures += 1  # the events read failed
        if event is not None:
            self._event_cache[game_pk] = event
        else:
            self._note_failed_lookup("event", game_pk)
        return event

    def _match_by_start(
        self,
        game_pk: int,
        played: list[dict[str, Any]],
        game: _Game,
        start: datetime,
    ) -> dict[str, Any] | None:
        """The vendor event of a game with a known start, or ``None``.

        ``played`` holds the same-team events of the official date's slate.
        ``start`` is ``game.start``, known to be set. The method adds the
        same-team events of a suspended game's resumption dates. The event with
        the smallest gap to any start of the game wins; the official date's
        slate wins a tie.

        * A gap of 2 hours or less is a match.
        * The single-event rule takes a gap of up to 12 hours (a WARNING).
          The event must be the only same-team event on the official date, and
          the game is not a double-header.
        * Any other gap is no match (a WARNING).

        Game 2 of a straight double-header with no listed start goes to
        :func:`_match_game_two`. When a later slate fails to read, the method
        counts the failure and uses the 2-hour rule only.
        """
        if game.start_is_placeholder:
            return _match_game_two(game_pk, played, game)
        candidates = list(played)
        slate_of = {id(e): game.official_date for e in played}
        seen = {e.get("id") for e in played if e.get("id") is not None}
        extra_failed = False
        for extra_date in game.resumption_dates:
            try:
                extra = self._events_for_date(extra_date)
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "BettingPros: the %s slate (a later date of game_pk %s) could not be "
                    "read; matching on the slates read, by the two-hour rule only: %s",
                    extra_date,
                    game_pk,
                    exc,
                )
                self.read_failures += 1  # a later date's slate read failed
                extra_failed = True
                continue
            for e in _same_team_events(extra, game):
                key = e.get("id")
                if key is not None and key in seen:
                    continue
                if key is not None:
                    seen.add(key)
                candidates.append(e)
                slate_of[id(e)] = extra_date
        if not candidates:
            return None
        starts = (start, *game.resumption_starts)

        def _gap(candidate: dict[str, Any]) -> tuple[timedelta, int]:
            """(the smallest gap to a start, the index of that start)."""
            c_dt = _parse_utc(str(candidate.get("scheduled", "")))
            if c_dt is None:
                return timedelta.max, 0
            gaps = [abs(c_dt - s) for s in starts]
            nearest = min(range(len(gaps)), key=gaps.__getitem__)
            return gaps[nearest], nearest

        best = min(candidates, key=lambda c: _gap(c)[0])
        best_gap, start_i = _gap(best)
        on_official_date = slate_of[id(best)] == game.official_date
        event: dict[str, Any] | None = None
        if best_gap <= _MAX_EVENT_TIME_DELTA:
            event = best
            if len(candidates) > 1:
                log.info(
                    "BettingPros: %d events matched game_pk %s (double-header); "
                    "picked scheduled=%s (%s from the real start time)",
                    len(candidates),
                    game_pk,
                    event.get("scheduled"),
                    best_gap,
                )
        else:
            best_dt = _parse_utc(str(best.get("scheduled", "")))
            played_gap = None if best_dt is None else abs(best_dt - start)
            if (
                on_official_date
                and len(played) == 1
                and game.double_header in (None, "N")
                and not extra_failed
                and played_gap is not None
                and played_gap <= _MAX_SINGLE_EVENT_DELTA
            ):
                event = best
                log.warning(
                    "BettingPros: game_pk %s matched event %s (scheduled=%s) by the "
                    "single-event rule. The event is %s from the real start %s, over the "
                    "%s limit. It is the two teams' only event that day, so the vendor "
                    "kept another start time for the game. The load guard drops a "
                    "closing price stamped more than 15 minutes after the real first pitch",
                    game_pk,
                    best.get("id"),
                    best.get("scheduled"),
                    played_gap,
                    start,
                    _MAX_EVENT_TIME_DELTA,
                )
            else:
                log.warning(
                    "BettingPros: closest event (scheduled=%s) for game_pk %s is "
                    "%s from the real start time — over the %s sanity limit, "
                    "treating as unmatched rather than risk the wrong game",
                    best.get("scheduled"),
                    game_pk,
                    best_gap,
                    _MAX_EVENT_TIME_DELTA,
                )
        notes = []
        if game.postponed_start is not None:
            notes.append(f"the game was postponed from {game.postponed_start} and made up")
        if start_i > 0:
            notes.append(f"the event matches the resumption at {starts[start_i]}")
        if not on_official_date:
            notes.append(f"the event sits on a later date's slate, not on {game.official_date}'s")
        if event is not None and notes:
            log.info(
                "BettingPros: game_pk %s matched event %s (scheduled=%s) on the %s slate: %s",
                game_pk,
                event.get("id"),
                event.get("scheduled"),
                slate_of[id(event)],
                "; ".join(notes),
            )
        return event

    def _game_meta_fields(
        self, game_pk: int, event: Mapping[str, Any] | None = None
    ) -> tuple[datetime | None, date | None, str | None]:
        """(start as aware UTC, official date, official date text) for a game.

        The load guard reads the start. Game 2 of a straight double-header
        with no listed start takes ``event``'s start instead of MLB's
        placeholder. The vendor's start is an estimate, so an early game 2
        can let an in-play price pass the guard.
        """
        game = self._resolve_game(game_pk)
        if game is None:
            return None, None, None
        start = game.start
        if event is not None and game.start_is_placeholder:
            start = _parse_utc(str(event.get("scheduled", ""))) or start
        try:
            official = date.fromisoformat(game.official_date)
        except (TypeError, ValueError):
            official = None
        return (
            None if start is None else start.replace(tzinfo=UTC),
            official,
            game.official_date,
        )

    def _postponed_start(self, game_pk: int) -> datetime | None:
        """The original start of a game postponed and made up later, as aware UTC.

        The method gives ``None`` for any other game, or when the schedule
        facts are missing. The load guard refuses a price stamped no later
        than 15 minutes after this start.
        """
        game = self._resolve_game(game_pk)
        if game is None or game.postponed_start is None:
            return None
        return game.postponed_start.replace(tzinfo=UTC)

    # ----------------------------------------------------------------------- the offers
    def _offers(self, event_id: int, market_id: int) -> list[dict[str, Any]]:
        """Every offer of one (event, market), from the offers cache while fresh.

        Only a complete market is cached.
        """
        key = (int(event_id), int(market_id))
        hit = self._offers_cache.get(key)
        if hit is not None and self._is_fresh(hit[0]):
            return hit[1]
        offers, complete = self._fetch_offers_all_pages(event_id, market_id)
        if complete:
            self._store(self._offers_cache, key, offers)
        return offers

    def _fetch_offers_all_pages(
        self, event_id: int, market_id: int
    ) -> tuple[list[dict[str, Any]], bool]:
        """GET every ``/offers`` page of one (event, market).

        The vendor pages at 10 offers, so a batter market needs every page
        to list every hitter. Returns ``(offers, complete)``. A failure on
        page 1 raises. A failure on a later page logs a warning and returns
        the offers in hand with ``complete=False``. A ``_pagination`` block
        that is not a dict counts as one page.
        """
        params: dict[str, Any] = {"sport": "MLB", "market_id": market_id, "event_id": event_id}
        data = self._bp_get("offers", params)
        offers = list(data.get("offers", []))
        pagination = data.get("_pagination")
        total_pages = 1
        if isinstance(pagination, dict):
            try:
                total_pages = int(pagination.get("total_pages") or 1)
            except (TypeError, ValueError):
                total_pages = 1
        for page in range(2, min(total_pages, _MAX_OFFER_PAGES) + 1):
            try:
                more = self._bp_get("offers", {**params, "page": page})
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "BettingPros: offers page %d of %d failed (event %s, market %s); "
                    "using the %d offers in hand: %s",
                    page,
                    total_pages,
                    event_id,
                    market_id,
                    len(offers),
                    exc,
                )
                self.read_failures += 1  # the market comes back partial
                return offers, False
            offers.extend(more.get("offers", []))
        return offers, True

    def _selections(self, event_id: int, market_id: int) -> list[dict[str, Any]]:
        """Return the selections of the one offer of a game market."""
        try:
            offers = self._offers(event_id, market_id)  # Cached per (event, market)
        except Exception as exc:  # noqa: BLE001
            log.warning("BettingPros: offers fetch failed (market %s): %s", market_id, exc)
            self.read_failures += 1
            return []
        return offers[0].get("selections", []) if offers else []

    def _team_offer_selections(
        self, event_id: int, market_id: int, team_abbrev: Any
    ) -> list[dict[str, Any]]:
        """Return the selections of one team's offer in a team-total market.

        A team-total market holds one offer per team.
        Each offer names its team in ``team_id`` and again as its only participant.
        The name is the abbreviation the event uses for ``home`` or ``visitor``.
        The method returns ``[]`` when the team has no offer.
        """
        try:
            offers = self._offers(event_id, market_id)
        except Exception as exc:  # noqa: BLE001
            log.warning("BettingPros: team offers fetch failed (market %s): %s", market_id, exc)
            self.read_failures += 1
            return []
        if not team_abbrev:
            return []
        for offer in offers:
            if offer.get("team_id") == team_abbrev:
                return offer.get("selections", [])
            ids = {p.get("id") for p in offer.get("participants", [])}
            if team_abbrev in ids:
                return offer.get("selections", [])
        return []

    def _resolve_player_name(self, player_id: int) -> str | None:
        """MLB ``player_id`` → normalized full name.

        A found name stays cached for the process lifetime. A failure stays
        for one time-to-live. A read that raised counts in ``read_failures``.
        """
        if player_id in self._player_name_cache:
            return self._player_name_cache[player_id]
        if self._failed_recently("player", player_id):
            return None
        name: str | None = None
        read_done = False
        try:
            data = self._mlb_get(f"people/{player_id}", {})
            read_done = True
            full = data["people"][0]["fullName"]
            name = _normalize_name(str(full))
        except Exception as exc:  # noqa: BLE001
            log.warning("BettingPros: could not resolve player_id %s: %s", player_id, exc)
            if not read_done:
                self.read_failures += 1  # the player read failed
        if name is None:
            self._note_failed_lookup("player", player_id)
        else:
            self._player_name_cache[player_id] = name
        return name

    def _find_player_offer(
        self, event_id: int, market_id: int, player_name: str
    ) -> dict[str, Any] | None:
        """Return the prop offer whose participant matches ``player_name``, or ``None``."""
        try:
            offers = self._offers(event_id, market_id)  # Cached per (event, market)
        except Exception as exc:  # noqa: BLE001
            log.warning("BettingPros: prop offers fetch failed (market %s): %s", market_id, exc)
            self.read_failures += 1
            return None
        for offer in offers:
            for part in offer.get("participants", []):
                player = part.get("player") or {}
                first = player.get("first_name", "")
                last = player.get("last_name", "")
                if _normalize_name(f"{first} {last}") == player_name:
                    return offer
                # Without a first and last name, use the participant's display name.
                if part.get("name") and _normalize_name(part["name"]) == player_name:
                    return offer
        return None

    # ------------------------------------------------------------ the first-five checks
    def _f1_selections(self, event_id: int, market_id: int) -> list[dict[str, Any]]:
        """Return the selections of the first-inning market that matches a first-five market.

        An empty market returns ``[]``: no twin is possible, so the first-five rows stand.
        A failed read raises :class:`_FirstInningReadError`, and the caller drops the rows.
        ``_offers`` does not cache a failure, so the next call reads again.
        """
        f1_market = F5_TWIN_MARKETS[market_id]
        try:
            offers = self._offers(event_id, f1_market)
        except Exception as exc:  # noqa: BLE001
            raise _FirstInningReadError(
                f"the first-inning read (event {event_id}, market {f1_market}) failed: {exc}"
            ) from exc
        return offers[0].get("selections", []) if offers else []

    def _f1_twin_sides(
        self, event_id: int, market_id: int, required_sides: Mapping[str, Mapping[str, Any]]
    ) -> dict[str, dict[str, Any]] | None:
        """Return the first-inning selections that match a first-five market's sides.

        A team side matches by ``participant``; an over or under side matches by label.
        The first-inning tie, when the market lists one, comes back under ``'draw'``.
        The method returns ``None`` when the first-inning market lacks a required side.
        A failed first-inning read raises :class:`_FirstInningReadError`.
        """
        f1_selections = self._f1_selections(event_id, market_id)
        matched: dict[str, dict[str, Any]] = {}
        for key, f5_sel in required_sides.items():
            for sel in f1_selections:
                if key in ("home", "away"):
                    hit = bool(sel.get("participant")) and (
                        sel.get("participant") == f5_sel.get("participant")
                    )
                else:
                    hit = key in str(sel.get("label") or sel.get("selection") or "").lower()
                if hit:
                    matched[key] = sel
                    break
            else:
                return None
        for sel in f1_selections:
            if str(sel.get("selection") or sel.get("label") or "").lower() == "draw":
                matched["draw"] = sel
                break
        return matched

    def _log_f5_exclusion(self, event_id: int, market_id: int, who: str, why: str) -> None:
        """Log a first-five exclusion at INFO, once per event, market and book."""
        key = (int(event_id), int(market_id), who)
        if key in self._f5_logged:
            return
        self._f5_logged.add(key)
        log.info(
            "BettingPros: first-five exclusion (event %s, market %s, %s): %s",
            event_id,
            market_id,
            who,
            why,
        )

    def _f5_dated_exclusions(
        self,
        event_id: int,
        market_id: int,
        required_sides: Mapping[str, Mapping[str, Any]],
        game_date: date | None,
    ) -> frozenset[int]:
        """Return the books that the dated list excludes from this first-five market.

        A book on :data:`F5_EXCLUDED_BOOKS` drops from its start date on.
        The exclusion covers only the markets :data:`F5_EXCLUDED_MARKETS` lists for the book.
        Example: DraftKings drops from 2025-03-01 on the run line and the total.
        An unknown game date excludes nothing.
        The method logs an exclusion only when the book quoted the market or opened it.
        """
        if market_id not in F5_TWIN_MARKETS or game_date is None:
            return frozenset()
        excluded: set[int] = set()
        opener = _shared_opener(required_sides)
        for book_id, start in F5_EXCLUDED_BOOKS.items():
            if is_f5_dated_excluded(book_id, market_id, game_date):
                excluded.add(book_id)
                quoted = all(
                    _book_line(sel, book_id) is not None for sel in required_sides.values()
                )
                if quoted or opener == book_id:
                    self._log_f5_exclusion(
                        event_id, market_id, _book_name(book_id), f"excluded from {start}"
                    )
        return frozenset(excluded)

    def _f5_exclusions(
        self,
        event_id: int,
        market_id: int,
        required_sides: Mapping[str, Mapping[str, Any]],
        game_date: date | None,
        *,
        tie: Mapping[str, Any] | None = None,
    ) -> frozenset[int]:
        """Return the books whose first-five entry is really a first-inning bet.

        The method applies two rules, to the three first-five markets only.
        Rule 1 is the dated list (:meth:`_f5_dated_exclusions`).
        Rule 2 is the twin: a first-five line that copies the same book's first-inning line.
        A twin has the same line on every required side, and prices within the tolerance.
        The tolerance is :func:`twin_price_tolerance`, a gap in implied probability.
        The moneyline asks for identical prices, so a near-even game is not taken for a copy.
        ``tie`` is a three-way market's first-five tie; :func:`_tie_rules_out_twin` checks it.
        A failed first-inning read raises :class:`_FirstInningReadError`.
        """
        if market_id not in F5_TWIN_MARKETS:
            return frozenset()
        excluded = set(self._f5_dated_exclusions(event_id, market_id, required_sides, game_date))
        f1_sides = self._f1_twin_sides(event_id, market_id, required_sides)
        if f1_sides is None:
            return frozenset(excluded)
        f1_tie = f1_sides.get("draw")
        tolerance = twin_price_tolerance(market_id)
        for book_id in _books_on(required_sides):
            if book_id in excluded:
                continue
            twin = True
            for key, f5_sel in required_sides.items():
                f5_line = _book_line(f5_sel, book_id)
                f1_line = _book_line(f1_sides[key], book_id)
                if (
                    f5_line is None
                    or f1_line is None
                    or not _same_line(f5_line, f1_line, tolerance)
                ):
                    twin = False
                    break
            if twin and _tie_rules_out_twin(
                None if tie is None else _book_line(tie, book_id),
                None if f1_tie is None else _book_line(f1_tie, book_id),
                tolerance,
            ):
                twin = False
            if twin:
                excluded.add(book_id)
                self._log_f5_exclusion(
                    event_id,
                    market_id,
                    _book_name(book_id),
                    "its first-five lines copy its own first-inning lines",
                )
        return frozenset(excluded)

    def _f5_opener_is_twin(
        self,
        event_id: int,
        market_id: int,
        required_sides: Mapping[str, Mapping[str, Any]],
        *,
        tie: Mapping[str, Any] | None = None,
    ) -> bool:
        """Return True when the first-five opener copies the first-inning opener.

        A copy has the same opening book on every required side.
        Each side also has the same line, and prices within :func:`twin_price_tolerance`.
        On a three-way market, only a tie that the same book opened counts.
        A first-five opening tie that rules out a copy clears the opener.
        A market with a copied opener gets no opening row.
        A failed first-inning read raises :class:`_FirstInningReadError`.
        """
        if market_id not in F5_TWIN_MARKETS:
            return False
        f1_sides = self._f1_twin_sides(event_id, market_id, required_sides)
        if f1_sides is None:
            return False
        tolerance = twin_price_tolerance(market_id)
        opener: int | None = None
        for key, f5_sel in required_sides.items():
            f5_open = f5_sel.get("opening_line") or {}
            f1_open = f1_sides[key].get("opening_line") or {}
            f5_book = _opt_int(f5_open.get("book_id"))
            if f5_book is None or f5_book != _opt_int(f1_open.get("book_id")):
                return False
            if not _same_line(f5_open, f1_open, tolerance):
                return False
            opener = f5_book

        def opening_tie(sel: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
            ol = None if sel is None else sel.get("opening_line")
            if not ol or _opt_int(ol.get("book_id")) != opener or ol.get("cost") is None:
                return None
            return ol

        if _tie_rules_out_twin(opening_tie(tie), opening_tie(f1_sides.get("draw")), tolerance):
            return False
        self._log_f5_exclusion(
            event_id,
            market_id,
            "opener",
            "the first-five opener copies the first-inning opener; no opening row",
        )
        return True

    # ------------------------------------------------------------------------- the rows
    def _game_market_rows(
        self, game_pk: int, line_type: str, market_type: str
    ) -> list[dict[str, Any]]:
        """Return one row per book for one game market and line type.

        Each row carries ``scheduled_start``, ``game_date`` and ``postponed_start``.
        The load guard and the logs read those fields; the database never stores them.
        When the first-inning read fails, a first-five market gets no rows at all.
        An unchecked row may be a first-inning bet; a WARNING names the game.
        """
        if market_type not in GAME_MARKET_KIND:
            known = ", ".join(GAME_MARKET_TYPES)
            raise ValueError(f"Unknown market_type '{market_type}'. Known values: {known}")
        kind = GAME_MARKET_KIND[market_type]
        base: dict[str, Any] = {
            "game_pk": game_pk,
            "source": "bettingpros",
            "is_mock": False,
            "book": "consensus",
            "line_type": line_type,
            "market_type": market_type,
            "is_sharp_book": False,
        }
        for field in GAME_ODDS_FIELDS:
            base[field] = None
        if kind in ("total", "yes_no"):
            base["over_line"] = None
            base["under_line"] = None
        base["book_line_at"] = None
        event = self._resolve_event(game_pk)
        if event is None:
            log.warning("BettingPros: no event for game_pk %s — returning empty odds", game_pk)
            return []
        start, official, date_str = self._game_meta_fields(game_pk, event)
        base.update(
            {
                "scheduled_start": start,
                "game_date": date_str,
                "postponed_start": self._postponed_start(game_pk),  # For the guard
            }
        )
        event_id = event["id"]
        home_abbrev, away_abbrev = event.get("home"), event.get("visitor")
        market_id = _GAME_MARKET_IDS[market_type]
        side = GAME_MARKET_SIDE[market_type]
        if kind == "total" and side is not None:
            team_abbrev = home_abbrev if side == "home" else away_abbrev
            selections = self._team_offer_selections(event_id, market_id, team_abbrev)
        else:
            selections = self._selections(event_id, market_id)
        sides = _game_sides(kind, selections, home_abbrev, away_abbrev)
        required = _REQUIRED_SIDES[kind]
        if any(k not in sides for k in required):
            return []
        required_sides = {k: sides[k] for k in required}
        tie = sides.get("draw")
        try:
            # The opening row drops when either rule excludes its opener.
            # It also drops when the opener copies its own first-inning opener.
            excluded = self._f5_exclusions(event_id, market_id, required_sides, official, tie=tie)
            opener_is_twin = line_type == "opening" and self._f5_opener_is_twin(
                event_id, market_id, required_sides, tie=tie
            )
        except _FirstInningReadError as exc:
            log.warning(
                "BettingPros: game_pk %s %s/%s: no first-five rows, the twin check "
                "could not run: %s",
                game_pk,
                line_type,
                market_type,
                exc,
            )
            self.read_failures += 1  # The first-inning read failed
            return []
        rows = _rows(base, kind, sides, line_type, excluded=excluded, opener_is_twin=opener_is_twin)
        return rows

    def _prop_market_rows(
        self, game_pk: int, player_id: int, prop_stat: str, line_type: str
    ) -> list[dict[str, Any]]:
        """Return one row per book for one player's prop market.

        A book on :data:`PROP_EXCLUDED_WINDOWS` gets no row inside its dates.
        """
        if prop_stat not in _PROP_MARKET_IDS:
            known = ", ".join(sorted(_PROP_MARKET_IDS))
            raise ValueError(f"Unknown prop_stat '{prop_stat}'. Known values: {known}")
        base: dict[str, Any] = {
            "game_pk": game_pk,
            "player_id": player_id,
            "prop_stat": prop_stat,
            "line": None,
            "over_ml": None,
            "under_ml": None,
            "book": "consensus",
            "line_type": line_type,
            "is_sharp_book": False,
            "source": "bettingpros",
            "is_mock": False,
            "book_line_at": None,
            "scheduled_start": None,
            "over_line": None,
            "under_line": None,
            "game_date": None,
            "postponed_start": None,  # A made-up game's original start; the guard reads it
        }
        event = self._resolve_event(game_pk)
        player_name = self._resolve_player_name(player_id)
        if event is None or player_name is None:
            return []
        start, official, date_str = self._game_meta_fields(game_pk, event)
        base.update(
            {
                "scheduled_start": start,
                "game_date": date_str,
                "postponed_start": self._postponed_start(game_pk),
            }
        )
        market_id = _PROP_MARKET_IDS[prop_stat]
        offer = self._find_player_offer(event["id"], market_id, player_name)
        if offer is None:
            return []
        excluded = prop_excluded_books(market_id, official)
        return _rows(base, "prop", _prop_sides(offer), line_type, excluded=excluded)

    # --------------------------------------------------------------- the public methods
    def get_odds_by_book(
        self,
        game_pk: int,
        *,
        line_type: str = "current",
        market_type: str = "moneyline",
    ) -> list[dict[str, Any]]:
        """One row per book for one game market and line type.

        ``market_type`` is a value of ``GAME_MARKET_TYPES``; another value
        raises ``ValueError``. A game with no match gives an empty list.
        """
        return self._game_market_rows(game_pk, line_type, market_type)

    def get_odds(
        self,
        game_pk: int,
        *,
        line_type: str = "current",
        market_type: str = "moneyline",
    ) -> dict[str, Any]:
        """The graded book's row of one game market: the row the live service broadcasts.

        The graded book is the first book on ``GRADED_BOOK_PREFERENCE`` with a
        row, else the first other sportsbook. The blend, the fantasy apps and
        the exchanges never count. With no such row, every price is ``None``.
        """
        rows = self._game_market_rows(game_pk, line_type, market_type)
        by_book = {row["book"]: row for row in reversed(rows)}
        for book in GRADED_BOOK_PREFERENCE:
            if book in by_book:
                return dict(by_book[book])
        for row in rows:
            if row["book"] in BETTABLE_BOOKS:
                return dict(row)
        empty: dict[str, Any] = {
            "game_pk": game_pk,
            "source": "bettingpros",
            "is_mock": False,
            "book": "consensus",
            "line_type": line_type,
            "market_type": market_type,
            "is_sharp_book": False,
        }
        empty.update(dict.fromkeys(GAME_ODDS_FIELDS))
        return empty

    def get_prop_odds_by_book(
        self,
        game_pk: int,
        player_id: int,
        prop_stat: str,
        *,
        line_type: str = "current",
    ) -> list[dict[str, Any]]:
        """One row per book for one player's prop market.

        ``line`` is the over's line, or the under's when the over has none.
        An unknown ``prop_stat`` raises ``ValueError``. A game or player with
        no match, or a player with no offer, gives an empty list.
        """
        return self._prop_market_rows(game_pk, player_id, prop_stat, line_type)


__all__ = [
    "BettingProsOddsProvider",
]
