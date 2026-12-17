"""The book vocabulary: our book names, their kinds, the bettable books and the graded-book order.

An odds row stores our book name (SIM-708). These tests pin the names in ``betting/markets.py``
that every writer and reader shares, and the BettingPros fetcher's map from its ids to them.
"""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from betting.bettingpros.fetch_odds import _book_name
from betting.markets import (
    BETTABLE_BOOKS,
    BOOK_KIND,
    BOOK_NAMES,
    FULL_GAME_MARKET_TYPES,
    GRADED_BOOK_PREFERENCE,
    ODDS_ROW_VERSION,
    book_display_name,
    graded_row_order_sql,
    resolve_book,
)

_ROOT = Path(__file__).resolve().parents[3]


class TestBookVocabulary:
    def test_a_name_is_its_display_name_in_lower_case_with_no_spaces(self) -> None:
        """``resolve_book`` rests on this rule: it needs no table of short names."""
        for book, shown in BOOK_NAMES.items():
            assert book == shown.lower().replace(" ", "")
            assert resolve_book(shown) == book
            assert resolve_book(shown.upper()) == book

    def test_every_book_has_a_kind(self) -> None:
        assert set(BOOK_KIND) == set(BOOK_NAMES)
        assert BOOK_KIND["bettingprosconsensus"] == "blend"
        assert BOOK_KIND["prizepicks"] == "dfs"
        assert BOOK_KIND["novig"] == "exchange"
        assert BOOK_KIND["kalshi"] == "prediction"

    def test_the_bettable_books_are_the_sportsbooks(self) -> None:
        assert BETTABLE_BOOKS == (
            "fanduel",
            "draftkings",
            "caesars",
            "fanatics",
            "sugarhouse",
            "betrivers",
            "betmgm",
            "bet365",
            "partycasino",
            "thescorebet",
            "hardrock",
        )

    def test_the_pickem_apps_and_prediction_markets_are_not_bettable(self) -> None:
        """Some carry a sportsbook's name: DraftKings Predictions, FanDuel Picks."""
        for book in ("draftkingspredictions", "underdogpredict", "plus500"):
            assert BOOK_KIND[book] == "prediction", book
        for book in ("thrivefantasy", "betr", "dabble", "fanduelpicks", "draftkingspick6"):
            assert BOOK_KIND[book] == "dfs", book

    def test_display_names(self) -> None:
        assert book_display_name("fanduel") == "FanDuel"
        assert book_display_name("bettingprosconsensus") == "BettingPros Consensus"
        assert book_display_name("bp:999") == "bp:999"
        assert book_display_name("consensus") == "consensus"
        assert book_display_name(None) == ""

    def test_resolve_book(self) -> None:
        for text in ("draftkings", "DraftKings", "Draft Kings"):
            assert resolve_book(text) == "draftkings", text
        assert resolve_book("theScore Bet") == "thescorebet"
        for text in ("consensus", "pinnacle", "circa", "", "bp:12"):
            assert resolve_book(text) is None, text

    def test_the_bettingpros_ids(self) -> None:
        assert _book_name(0) == "bettingprosconsensus"
        assert _book_name(12) == "draftkings"
        assert _book_name(19) == "betmgm"
        assert _book_name(33) == "thescorebet"
        # A new book keeps its id, so nobody grades or bets it until it has a name.
        assert _book_name(999) == "bp:999"
        assert "bp:999" not in BETTABLE_BOOKS

    def test_the_stored_names_are_the_fetchers_names(self) -> None:
        """Migration 0032 gave the stored rows their names. A book renamed here needs a
        migration of its rows too, or no reader finds them."""
        config = Config()
        config.set_main_option("script_location", str(_ROOT / "db" / "migrations"))
        migration = ScriptDirectory.from_config(config).get_revision("0032").module
        assert {i: _book_name(i) for i in migration.BOOKS} == migration.BOOKS

    def test_the_graded_preference(self) -> None:
        assert GRADED_BOOK_PREFERENCE == (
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
        assert set(GRADED_BOOK_PREFERENCE) == set(BETTABLE_BOOKS)

    def test_the_graded_row_order(self) -> None:
        assert graded_row_order_sql("$3") == (
            "array_position($3::varchar[], book) NULLS LAST, fetched_at DESC"
        )
        assert ODDS_ROW_VERSION == "sim555.2"

    def test_the_full_game_markets(self) -> None:
        assert FULL_GAME_MARKET_TYPES == ("moneyline", "runline", "total")
