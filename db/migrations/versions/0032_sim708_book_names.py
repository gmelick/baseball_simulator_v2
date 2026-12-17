"""sim708_book_names

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-17

SIM-708: an odds row stores our name of the book (``draftkings``), not the BettingPros id
(``bp:12``). ``source`` already says where the price came from. The ids live in
``betting/bettingpros/fetch_odds.py``.

WHAT IT CHANGES
===============
    book        ``bp:12`` becomes ``draftkings``, and so on for the 29 named books, in
                raw.game_odds, raw.prop_odds and their two archives. A ``consensus`` row
                and a ``bp:`` id with no name stay as they are.
    odds_hash   The book is part of the hash that stops a duplicate row, so each changed
                row gets the hash the loader computes for its new name. Without it, the
                next load would store every price a second time.

HOW IT STAYS SAFE
=================
Before it changes a table, the migration recomputes the hash of each row it will change
from the OLD book and compares it with the stored one. One row that differs stops the
migration, and nothing is changed: then the SQL formula here and the loader's Python formula
(``betting.load_odds_to_db``) disagree. The four tables change in one transaction.

The indexes other than the primary key are dropped first and built again from their own
definitions, which is faster than updating them row by row and checks the dedup key again.

The code and the rows must change together: code from before SIM-708 finds no book under the
new names. Stop ``live``, ``jobs`` and the app's nightly odds pass, migrate, then start the
new code.

DOWNGRADE
=========
The same rewrite the other way.
"""

from __future__ import annotations

from alembic import op
from sqlalchemy import text

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

#: BettingPros book id -> our name, as of this migration.
BOOKS: dict[int, str] = {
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

#: The columns in a game row's hash and in a prop row's hash, in the loader's order.
_GAME_KEYS = (
    "book",
    "line_type",
    "market_type",
    "is_sharp_book",
    "home_ml",
    "away_ml",
    "home_spread",
    "home_spread_ml",
    "away_spread",
    "away_spread_ml",
    "total_line",
    "over_ml",
    "under_ml",
)
_PROP_KEYS = (
    "player_id",
    "prop_stat",
    "book",
    "line_type",
    "is_sharp_book",
    "line",
    "over_ml",
    "under_ml",
)
_TEXT_KEYS = frozenset({"book", "line_type", "market_type", "prop_stat", "player_id"})


def _value_sql(key: str, book: str) -> str:
    """One column as the loader writes it into the hash: a price or a line with 6 decimals."""
    if key == "book":
        return f"{book}::text"
    if key == "is_sharp_book":
        return "CASE WHEN t.is_sharp_book THEN '1' ELSE '0' END"
    if key in _TEXT_KEYS:
        return f"t.{key}::text"
    return f"COALESCE(round(t.{key}::numeric, 6)::text, '∅')"


def hash_sql(table: str, book: str) -> str:
    """The SQL of a row's ``odds_hash`` with ``book`` (an SQL expression) as its book."""
    keys = _PROP_KEYS if table.startswith("prop") else _GAME_KEYS
    payload = " || '|' || ".join(f"'{key}=' || {_value_sql(key, book)}" for key in keys)
    if keys is _GAME_KEYS:
        payload += " || COALESCE('|draw_ml=' || round(t.draw_ml::numeric, 6)::text, '')"
    return f"encode(sha256(convert_to({payload}, 'UTF8')), 'hex')"


def _rewrite(table: str, renames: dict[str, str]) -> None:
    """Give one table's rows their new book names and hashes."""
    conn = op.get_bind()
    conn.execute(text(f"LOCK TABLE raw.{table} IN ACCESS EXCLUSIVE MODE"))
    names = "(VALUES " + ", ".join(f"('{old}', '{new}')" for old, new in renames.items()) + ")"
    bad = conn.execute(
        text(
            f"SELECT count(*) FROM raw.{table} t JOIN {names} AS m(old, new) ON t.book = m.old "
            f"WHERE t.odds_hash IS NOT NULL AND t.odds_hash <> {hash_sql(table, 't.book')}"
        )
    ).scalar()
    if bad:
        raise RuntimeError(
            f"raw.{table}: {bad} rows hold a hash this migration cannot recompute; "
            "nothing was changed"
        )
    indexes = conn.execute(
        text(
            "SELECT i.indexrelid::regclass::text, pg_get_indexdef(i.indexrelid) "
            f"FROM pg_index i WHERE i.indrelid = 'raw.{table}'::regclass AND NOT i.indisprimary"
        )
    ).all()
    for name, _ in indexes:
        conn.execute(text(f"DROP INDEX {name}"))
    conn.execute(
        text(
            f"UPDATE raw.{table} t SET book = m.new, "
            f"odds_hash = CASE WHEN t.odds_hash IS NOT NULL THEN {hash_sql(table, 'm.new')} END "
            f"FROM {names} AS m(old, new) WHERE t.book = m.old"
        )
    )
    for _, definition in indexes:
        conn.exec_driver_sql(definition)
    # The planner's statistics still name the old books.
    conn.execute(text(f"ANALYZE raw.{table}"))


def _rewrite_all(renames: dict[str, str]) -> None:
    op.execute("SET LOCAL statement_timeout = 0")
    op.execute("SET LOCAL maintenance_work_mem = '512MB'")
    # The db container's shared memory is too small for a parallel index build.
    op.execute("SET LOCAL max_parallel_maintenance_workers = 0")
    for table in ("game_odds", "prop_odds", "game_odds_archive", "prop_odds_archive"):
        _rewrite(table, renames)


def upgrade() -> None:
    _rewrite_all({f"bp:{book_id}": name for book_id, name in BOOKS.items()})


def downgrade() -> None:
    _rewrite_all({name: f"bp:{book_id}" for book_id, name in BOOKS.items()})


__all__ = ["downgrade", "revision", "upgrade"]
