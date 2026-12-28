"""SIM-519 Part G — odds currency: the last-seen stamp.

The writers stored a row per (game, market, book, price) and skipped an
identical one, so a price that moved A -> B -> A kept B as its newest row, and a
withdrawn price kept its last row forever. The live writers now re-stamp a row
the book still posts; the pre-game read orders a book's rows by that stamp and
drops a current row not seen within 20 minutes of the game's newest pass.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import api.routes.betting_stored_odds as stored_odds

T0 = datetime(2026, 10, 9, 18, 0, tzinfo=UTC)


def _ml(
    book: str,
    home: float,
    away: float,
    fetched: datetime,
    seen: datetime,
    line_type: str = "current",
):
    return {
        "market_type": "moneyline",
        "book": book,
        "line_type": line_type,
        "fetched_at": fetched,
        "last_seen_at": seen,
        "home_ml": home,
        "away_ml": away,
    }


def test_a_b_a_reads_a() -> None:
    # Pass 1 stores A, pass 2 stores B, pass 3 sees A again: A's row is re-stamped.
    a = _ml("draftkings", -150, 130, fetched=T0, seen=T0 + timedelta(minutes=20))
    b_row = _ml(
        "draftkings", -140, 120, fetched=T0 + timedelta(minutes=10), seen=T0 + timedelta(minutes=10)
    )
    rows = stored_odds._latest_pregame_rows([a, b_row], ("current", "closing"))
    assert [r["home_ml"] for r in rows] == [-150]


def test_a_withdrawn_price_ages_out() -> None:
    fresh = _ml("draftkings", -150, 130, fetched=T0, seen=T0 + timedelta(minutes=40))
    withdrawn = _ml("fanduel", -160, 140, fetched=T0, seen=T0 + timedelta(minutes=10))
    rows = stored_odds._latest_pregame_rows([fresh, withdrawn], ("current", "closing"))
    assert {r["book"] for r in rows} == {"draftkings"}


def test_within_twenty_minutes_both_stay() -> None:
    one = _ml("draftkings", -150, 130, fetched=T0, seen=T0 + timedelta(minutes=30))
    two = _ml("fanduel", -160, 140, fetched=T0, seen=T0 + timedelta(minutes=15))
    assert len(stored_odds._latest_pregame_rows([one, two], ("current", "closing"))) == 2


def test_a_closing_row_always_counts() -> None:
    fresh = _ml("draftkings", -150, 130, fetched=T0, seen=T0 + timedelta(hours=3))
    closing = _ml("fanduel", -160, 140, fetched=T0, seen=T0, line_type="closing")
    rows = stored_odds._latest_pregame_rows([fresh, closing], ("current", "closing"))
    assert {r["book"] for r in rows} == {"draftkings", "fanduel"}
