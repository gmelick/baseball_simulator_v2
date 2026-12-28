"""Our market names and our book names: the vocabulary every odds reader and writer shares."""

from __future__ import annotations

from typing import Literal

# ---------------------------------------------------------------------------
# The prop markets
# ---------------------------------------------------------------------------

#: The pitcher markets. A pitcher gets these and never a batter market.
PITCHER_PROP_STATS: tuple[str, ...] = (
    "strikeouts",
    "earned_runs",
    "walks",
    "outs_recorded",
    "hits_allowed",
)


#: The batter markets. A batter gets these and never a pitcher market.
#: Trap: ``hits`` is the batter market; ``hits_allowed`` is the pitcher market.
BATTER_PROP_STATS: tuple[str, ...] = (
    "hits",
    "home_runs",
    "total_bases",
    "rbis",
    "singles",
    "doubles",
    "triples",
    "runs",
    "stolen_bases",
    "hits_runs_rbis",
)


#: Every prop market, in the canonical order.
PROP_STATS: tuple[str, ...] = (
    "strikeouts",
    "hits",
    "home_runs",
    "earned_runs",
    "walks",
    "total_bases",
    "rbis",
    "singles",
    "doubles",
    "triples",
    "runs",
    "stolen_bases",
    "hits_runs_rbis",
    "outs_recorded",
    "hits_allowed",
)


#: The role of a prop-eligible player. A pitcher is asked only for the pitcher
#: markets and a hitter only for the batter markets. "both" is the safe default:
#: a player whose role is unknown, or a two-way player, is asked for every market.
PropRole = Literal["pitcher", "batter", "both"]


# ---------------------------------------------------------------------------
# The game markets
# ---------------------------------------------------------------------------

#: The three full-game markets.
FULL_GAME_MARKET_TYPES: tuple[str, ...] = ("moneyline", "runline", "total")


#: Every game market, in the canonical order: the full-game markets first.
GAME_MARKET_TYPES: tuple[str, ...] = (
    "moneyline",
    "runline",
    "total",
    "f1_moneyline",
    "f5_moneyline",
    "f1_total",
    "f5_total",
    "f1_runline",
    "f5_runline",
    "team_total_home",
    "team_total_away",
    "f5_team_total_home",
    "f5_team_total_away",
    "first_to_score",
    "first_inning_run",
)


#: The line types a loader writes: ``current`` (the price now) and ``closing`` (the
#: last price before first pitch). No loader writes an ``opening`` row; the opening
#: rows of the loads before 2026-12-23 are in the two archive tables.
LOADED_LINE_TYPES: tuple[str, ...] = ("current", "closing")


#: market_type → its kind, which says the columns it fills. A ``segment_moneyline`` market
#: is a first-inning or first-five moneyline: a bet with three results. A book that
#: refunds a tie posts two prices under it, and its row then has no ``draw_ml``.
GAME_MARKET_KIND: dict[str, str] = {
    "moneyline": "moneyline",
    "runline": "runline",
    "total": "total",
    "f1_moneyline": "segment_moneyline",
    "f5_moneyline": "segment_moneyline",
    "f1_total": "total",
    "f5_total": "total",
    "f1_runline": "runline",
    "f5_runline": "runline",
    "team_total_home": "total",
    "team_total_away": "total",
    "f5_team_total_home": "total",
    "f5_team_total_away": "total",
    "first_to_score": "moneyline",
    "first_inning_run": "yes_no",
}


#: market_type → the part of the game it settles on: ``game``, ``f1`` (the
#: first inning) or ``f5`` (the first five innings).
GAME_MARKET_SEGMENT: dict[str, str] = {
    "moneyline": "game",
    "runline": "game",
    "total": "game",
    "f1_moneyline": "f1",
    "f5_moneyline": "f5",
    "f1_total": "f1",
    "f5_total": "f5",
    "f1_runline": "f1",
    "f5_runline": "f5",
    "team_total_home": "game",
    "team_total_away": "game",
    "f5_team_total_home": "f5",
    "f5_team_total_away": "f5",
    "first_to_score": "game",
    "first_inning_run": "f1",
}


#: market_type → the team a team total counts; ``None`` for a both-team market.
GAME_MARKET_SIDE: dict[str, str | None] = {
    m: ("home" if m.endswith("_home") else "away" if m.endswith("_away") else None)
    for m in GAME_MARKET_TYPES
}


#: market_type → the plain name the API and the logs show.
GAME_MARKET_NAMES: dict[str, str] = {
    "moneyline": "Moneyline",
    "runline": "Run line",
    "total": "Total",
    "f1_moneyline": "First inning moneyline",
    "f5_moneyline": "First five moneyline",
    "f1_total": "First inning total",
    "f5_total": "First five total",
    "f1_runline": "First inning run line",
    "f5_runline": "First five run line",
    "team_total_home": "Home team total",
    "team_total_away": "Away team total",
    "f5_team_total_home": "Home team first five total",
    "f5_team_total_away": "Away team first five total",
    "first_to_score": "First team to score",
    "first_inning_run": "A run in the first inning",
}


#: The price and line fields of a game row, in the ``raw.game_odds`` column order.
#: A provider returns every field, with ``None`` where the market fills none.
GAME_ODDS_FIELDS: tuple[str, ...] = (
    "home_ml",
    "away_ml",
    "draw_ml",
    "home_spread",
    "home_spread_ml",
    "away_spread",
    "away_spread_ml",
    "total_line",
    "over_ml",
    "under_ml",
)


#: The price fields of a game row (the rest of :data:`GAME_ODDS_FIELDS` are lines).
GAME_PRICE_FIELDS: tuple[str, ...] = tuple(f for f in GAME_ODDS_FIELDS if f.endswith("_ml"))


#: The price fields of a prop row, and its line with them.
PROP_PRICE_FIELDS: tuple[str, ...] = ("over_ml", "under_ml")
PROP_ODDS_FIELDS: tuple[str, ...] = ("line", *PROP_PRICE_FIELDS)


# ---------------------------------------------------------------------------
# The books
# ---------------------------------------------------------------------------

#: Our book name → its display name. The name is what an odds row stores in ``book``:
#: the display name in lower case with no spaces. Each odds source maps its own ids to
#: these names in its fetcher.
BOOK_NAMES: dict[str, str] = {
    "bettingprosconsensus": "BettingPros Consensus",
    "fanduel": "FanDuel",
    "draftkings": "DraftKings",
    "caesars": "Caesars",
    "fanatics": "Fanatics",
    "sugarhouse": "SugarHouse",
    "betrivers": "BetRivers",
    "betmgm": "BetMGM",
    "bet365": "bet365",
    "partycasino": "PartyCasino",
    "thescorebet": "theScore Bet",
    "underdog": "Underdog",
    "prizepicks": "PrizePicks",
    "prophetx": "ProphetX",
    "fliff": "Fliff",
    "hardrock": "Hard Rock",
    "novig": "Novig",
    "sleeper": "Sleeper",
    "kalshi": "Kalshi",
    "polymarket": "Polymarket",
    "polymarketus": "Polymarket US",
    # The pick'em apps and prediction markets, so none passes as a sportsbook.
    "thrivefantasy": "ThriveFantasy",
    "betr": "Betr",
    "dabble": "Dabble",
    "fanduelpicks": "FanDuel Picks",
    "draftkingspick6": "DraftKings Pick6",
    "draftkingspredictions": "DraftKings Predictions",
    "underdogpredict": "Underdog Predict",
    "plus500": "Plus500",
}


#: Our book name → what the book is. ``blend`` is the vendor's mix of other
#: books' prices; nobody can bet it. ``dfs`` is a daily-fantasy pick'em app.
BOOK_KIND: dict[str, str] = {
    "bettingprosconsensus": "blend",
    "fanduel": "sportsbook",
    "draftkings": "sportsbook",
    "caesars": "sportsbook",
    "fanatics": "sportsbook",
    "sugarhouse": "sportsbook",
    "betrivers": "sportsbook",
    "betmgm": "sportsbook",
    "bet365": "sportsbook",
    "partycasino": "sportsbook",
    "thescorebet": "sportsbook",
    "hardrock": "sportsbook",
    "underdog": "dfs",
    "prizepicks": "dfs",
    "fliff": "dfs",
    "thrivefantasy": "dfs",
    "betr": "dfs",
    "dabble": "dfs",
    "sleeper": "dfs",
    "fanduelpicks": "dfs",
    "draftkingspick6": "dfs",
    "prophetx": "exchange",
    "novig": "exchange",
    "kalshi": "prediction",
    "polymarket": "prediction",
    "draftkingspredictions": "prediction",
    "polymarketus": "prediction",
    "underdogpredict": "prediction",
    "plus500": "prediction",
}


#: The books whose prices a bettor can take. A reader keeps only these rows for the
#: graded row and the best price. A book not listed above is never bettable.
BETTABLE_BOOKS: tuple[str, ...] = tuple(b for b, kind in BOOK_KIND.items() if kind == "sportsbook")


#: The graded book, in order. A reader grades against the first book on the
#: list with a row for the market, the same list on every game. DraftKings is
#: first: it prices nearly every full-game market and strikeout prop, and no
#: other book is clearly sharper across the markets.
#: The books behind it are near-ties. SugarHouse and PartyCasino copy other
#: books' lines, so they come last. The order was set on 2024-2025 and held on
#: 2019-2026 (``docs/audit/records/sim705_book_order_all_seasons.txt``).
GRADED_BOOK_PREFERENCE: tuple[str, ...] = (
    "draftkings",
    "betmgm",
    "fanduel",
    "thescorebet",
    "betrivers",
    "bet365",
    "caesars",
    "hardrock",
    "fanatics",
    "sugarhouse",
    "partycasino",
)


#: The stamp of this row scheme. The readers write it into each report;
#: the skill table refuses to merge reports with different stamps.
ODDS_ROW_VERSION = "sim555.2"


def book_display_name(book: str | None) -> str:
    """The book's display name: ``'fanduel'`` → ``'FanDuel'``.

    An unknown name comes back unchanged; ``None`` gives an empty string.
    """
    return "" if book is None else BOOK_NAMES.get(book, book)


def resolve_book(text: str) -> str | None:
    """The book a person typed: ``'DraftKings'`` and ``'draft kings'`` → ``'draftkings'``.

    An unknown book gives ``None``.
    """
    name = text.lower().replace(" ", "")
    return name if name in BOOK_NAMES else None


def graded_row_order_sql(param: str) -> str:
    """The SQL ORDER BY tail that puts the graded book's row first.

    ``param`` is the query parameter that holds :data:`GRADED_BOOK_PREFERENCE`
    (``'$3'``). A book not on the list sorts last.
    A tie goes to the newest fetch.
    """
    return f"array_position({param}::varchar[], book) NULLS LAST, fetched_at DESC"


__all__ = [
    "PropRole",
    "PROP_STATS",
    "PITCHER_PROP_STATS",
    "BATTER_PROP_STATS",
    "GAME_MARKET_TYPES",
    "FULL_GAME_MARKET_TYPES",
    "GAME_MARKET_KIND",
    "GAME_MARKET_SEGMENT",
    "GAME_MARKET_SIDE",
    "GAME_MARKET_NAMES",
    "GAME_ODDS_FIELDS",
    "GAME_PRICE_FIELDS",
    "PROP_PRICE_FIELDS",
    "PROP_ODDS_FIELDS",
    "BOOK_NAMES",
    "BOOK_KIND",
    "GRADED_BOOK_PREFERENCE",
    "BETTABLE_BOOKS",
    "ODDS_ROW_VERSION",
    "book_display_name",
    "resolve_book",
    "graded_row_order_sql",
]
