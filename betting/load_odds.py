"""Load a game's odds into the database: players, fetch, check, write, closing stamp.

The live service and the historical loader both run these steps. The ``players_from_*``
functions list whose props a game needs. :func:`game_offers` and :func:`prop_offers` fetch
every book's rows of a game and drop the rows with no price. :func:`write_offers` runs the
load guard on them and writes the kept rows. The fetch blocks on the network, so the live
service runs it on its vendor thread: :func:`load_current_odds` is its load of one game.

At first pitch the live service calls :func:`promote_closing_rows`, which turns each book's
last price into its closing row.
"""

from __future__ import annotations

import hashlib
import logging
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from datetime import datetime
from functools import partial
from typing import Any

from betting.markets import (
    GAME_MARKET_TYPES,
    GAME_ODDS_FIELDS,
    PROP_ODDS_FIELDS,
    PROP_STATS,
)
from betting.validate_odds import CLOSING_STAMP_GRACE, RefusalTally, check_row, has_price
from ingest.convert_values import to_utc

log = logging.getLogger(__name__)

#: One offer: its label for the logs, and every book's row of it.
Offer = tuple[str, list[dict[str, Any]]]

#: Runs a synchronous vendor read off the event loop and returns its result (the live
#: service passes its one vendor thread).
OffLoop = Callable[..., Awaitable[Any]]

# ---------------------------------------------------------------------------
# The players whose props a game needs. Every player is asked for every prop market, so no
# function looks at his position.
# ---------------------------------------------------------------------------


def _unique_ids(player_ids: Iterable[Any]) -> list[int]:
    """The ids in order, each one once, without the missing ones."""
    return list(dict.fromkeys(int(player_id) for player_id in player_ids if player_id))


def players_from_schedule(game: Mapping[str, Any]) -> list[int]:
    """The players of a game that has not started, from its schedule entry.

    Each side's probable pitcher, then the two posted lineups. Before the lineups are
    posted the list holds the probable pitchers only; it is empty when neither is known.
    """
    teams = game.get("teams") or {}
    lineups = game.get("lineups") or {}
    pitchers = [(teams.get(side) or {}).get("probablePitcher") or {} for side in ("home", "away")]
    hitters = [
        player or {}
        for side in ("homePlayers", "awayPlayers")
        for player in lineups.get(side) or []
    ]
    return _unique_ids(player.get("id") for player in pitchers + hitters)


def players_from_game_state(game_state: Mapping[str, Any]) -> list[int]:
    """The players of a live game: the pitcher on the mound, then both lineups."""
    hitters = [
        entry.get("player_id")
        for side in ("home_lineup", "away_lineup")
        for entry in game_state.get(side) or []
    ]
    return _unique_ids([game_state.get("current_pitcher_id"), *hitters])


async def players_from_lineup(conn: Any, game_pk: int) -> list[int]:
    """The players of a finished game, from ``raw.game_lineups``."""
    rows = await conn.fetch(
        "SELECT DISTINCT player_id FROM raw.game_lineups WHERE game_pk = $1 ORDER BY player_id",
        game_pk,
    )
    return [int(row["player_id"]) for row in rows]


# ---------------------------------------------------------------------------
# Fetch
# ---------------------------------------------------------------------------


def _fetch_offer(
    fetch: Callable[[], list[dict[str, Any]]],
    game_pk: int,
    label: str,
    failures: Counter[str] | None,
) -> list[Offer]:
    """The one offer that ``fetch`` reads, or none when no row has a price.

    A fetch that raises is logged and counted in ``failures`` under ``fetch``.
    """
    try:
        rows = [row for row in fetch() if has_price(row)]
    except Exception as exc:  # noqa: BLE001 — one market must not stop the rest
        log.warning("odds fetch failed game %s %s: %s", game_pk, label, exc)
        if failures is not None:
            failures["fetch"] += 1
        return []
    return [(label, rows)] if rows else []


def game_offers(
    provider: Any,
    game_pk: int,
    *,
    line_type: str = "current",
    game_markets: Sequence[str] = GAME_MARKET_TYPES,
    failures: Counter[str] | None = None,
) -> list[Offer]:
    """Every book's priced rows of each game market, one offer per market.

    A failed fetch does not stop the next market (:func:`_fetch_offer`).
    """
    offers: list[Offer] = []
    for market in game_markets:
        fetch = partial(provider.get_odds_by_book, game_pk, line_type=line_type, market_type=market)
        offers += _fetch_offer(fetch, game_pk, f"{line_type}/{market}", failures)
    return offers


def prop_offers(
    provider: Any,
    game_pk: int,
    player_ids: Iterable[int],
    *,
    line_type: str = "current",
    prop_stats: Sequence[str] = PROP_STATS,
    failures: Counter[str] | None = None,
) -> list[Offer]:
    """Every book's priced rows of each player's prop markets, one offer per market.

    Every player is asked for every market of ``prop_stats``: a player without a price in a
    market gives no offer, and the provider reads each market once for all players. A failed
    fetch does not stop the next market (:func:`_fetch_offer`).
    """
    offers: list[Offer] = []
    for player_id in player_ids:
        for prop_stat in prop_stats:
            fetch = partial(
                provider.get_prop_odds_by_book, game_pk, player_id, prop_stat, line_type=line_type
            )
            label = f"{line_type}/{prop_stat} (player {player_id})"
            offers += _fetch_offer(fetch, game_pk, label, failures)
    return offers


# ---------------------------------------------------------------------------
# Check and write
# ---------------------------------------------------------------------------


def keep_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    game_pk: int,
    tally: RefusalTally,
    book: str | None = None,
) -> list[dict[str, Any]]:
    """The rows of one offer that the load guard keeps.

    ``book`` keeps one book's rows only. Each refused row is logged at INFO and
    counted in ``tally`` by rule, market and book.
    """
    kept: list[dict[str, Any]] = []
    for row in rows:
        if book is not None and row.get("book") != book:
            continue
        prop_stat = row.get("prop_stat")
        market = str(prop_stat if prop_stat is not None else row.get("market_type"))
        row_book = str(row.get("book"))
        refusal = check_row(row)
        tally.record(refusal, market, row_book)
        if refusal is None:
            kept.append(dict(row))
            continue
        shown = market if prop_stat is None else f"{market} (player {row.get('player_id')})"
        log.info(
            "refused game %s %s/%s %s: %s",
            game_pk,
            row.get("line_type"),
            shown,
            row_book,
            refusal.message,
        )
    return kept


async def write_offers(
    conn: Any,
    game_pk: int,
    offers: Sequence[Offer],
    *,
    tally: RefusalTally,
    book: str | None = None,
    failures: Counter[str] | None = None,
    written_by_book: Counter[str] | None = None,
) -> int:
    """Check each offer's rows and write the kept rows, one ``executemany`` per offer.

    A write that raises is logged and counted in ``failures`` under ``write``; the next
    offer still runs. ``written_by_book`` counts the rows sent per book. Returns the
    rows sent (a price already stored is stamped again, not added).
    """
    written = 0
    for label, rows in offers:
        kept = keep_rows(rows, game_pk=game_pk, tally=tally, book=book)
        if not kept:
            continue
        try:
            await insert_odds_rows(conn, kept)
        except Exception as exc:  # noqa: BLE001 — one offer must not stop the rest
            log.warning(
                "odds write failed game %s %s (%d rows): %s", game_pk, label, len(kept), exc
            )
            if failures is not None:
                failures["write"] += 1
            continue
        written += len(kept)
        if written_by_book is not None:
            written_by_book.update(str(row["book"]) for row in kept)
    return written


async def load_current_odds(
    db: Any,
    provider: Any,
    game_pk: int,
    player_ids: Sequence[int],
    *,
    off_loop: OffLoop,
    tally: RefusalTally,
) -> int:
    """Load every book's row of one game's game markets and of each player's props, now.

    The game markets are fetched and written first, then the props. The fetches run
    through ``off_loop``; the check and the writes run here. Returns the rows sent.
    """
    offers = await off_loop(game_offers, provider, game_pk)
    game_rows = await write_offers(db, game_pk, offers, tally=tally)
    offers = await off_loop(prop_offers, provider, game_pk, player_ids)
    prop_rows = await write_offers(db, game_pk, offers, tally=tally)
    if game_rows or prop_rows:
        log.info(
            "persisted %d game-market rows and %d prop rows for game %s (%d players)",
            game_rows,
            prop_rows,
            game_pk,
            len(player_ids),
        )
    return game_rows + prop_rows


#: The columns a game row and a prop row fill, in the order of the insert. The provider sets
#: every one. The insert adds ``odds_hash`` after them.
_GAME_COLUMNS = (
    "game_pk",
    "source",
    "is_mock",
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
    "draw_ml",
    "book_line_at",
)
_PROP_COLUMNS = (
    "game_pk",
    "player_id",
    "source",
    "is_mock",
    "prop_stat",
    "line",
    "over_ml",
    "under_ml",
    "book",
    "line_type",
    "is_sharp_book",
    "book_line_at",
)


def _insert_sql(table: str, columns: tuple[str, ...], unique_key: str) -> str:
    """The insert of one odds table. A price the book still posts is stamped again.

    ``unique_key`` is the table's unique index. A row with the same key is the same quote,
    so the insert only moves its ``last_seen_at``: the pre-game read then knows the price
    is current.
    """
    values = ", ".join(f"${i}" for i in range(1, len(columns) + 2))
    return f"""
        INSERT INTO raw.{table} ({", ".join(columns)}, odds_hash)
        VALUES ({values})
        ON CONFLICT ({unique_key}) WHERE odds_hash IS NOT NULL
        DO UPDATE SET last_seen_at = NOW()
        """


_INSERT_GAME_SQL = _insert_sql("game_odds", _GAME_COLUMNS, "game_pk, source, odds_hash")
_INSERT_PROP_SQL = _insert_sql("prop_odds", _PROP_COLUMNS, "game_pk, player_id, source, odds_hash")


async def insert_odds_rows(conn: Any, rows: Sequence[Mapping[str, Any]]) -> None:
    """Insert one offer's rows in one ``executemany``; ``conn`` is an asyncpg pool or connection.

    The rows are all game rows or all prop rows (a prop row has ``prop_stat``). A row that
    lacks a column raises ``KeyError``.
    """
    is_prop = rows[0].get("prop_stat") is not None
    columns = _PROP_COLUMNS if is_prop else _GAME_COLUMNS
    batch = [
        (
            *(to_utc(row[c]) if c == "book_line_at" else row[c] for c in columns),
            hash_odds(row),
        )
        for row in rows
    ]
    await conn.executemany(_INSERT_PROP_SQL if is_prop else _INSERT_GAME_SQL, batch)


# ---------------------------------------------------------------------------
# The odds hash
# ---------------------------------------------------------------------------

#: The fields a row's hash covers, in order. Do NOT change a list or its order: every stored
#: hash would stop matching, and each price would be stored a second time.
_GAME_HASH_FIELDS = (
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
_PROP_HASH_FIELDS = (
    "player_id",
    "prop_stat",
    "book",
    "line_type",
    "is_sharp_book",
    "line",
    "over_ml",
    "under_ml",
)
_NUMBER_FIELDS = frozenset(GAME_ODDS_FIELDS + PROP_ODDS_FIELDS)


def hash_odds(row: Mapping[str, Any]) -> str:
    """The fingerprint of one quote (SHA-256): the same quote always gives the same hash.

    The unique index of each odds table holds the hash, so a quote is stored once. The
    vendor's stamp is not in the hash. Every price and line is written as a float, because
    Postgres gives back as an integer the price that the provider sent as a float.
    """

    def text(field: str) -> str:
        value = row.get(field)
        if value is None:
            return "∅"
        if isinstance(value, bool):
            return "1" if value else "0"
        return f"{float(value):.6f}" if field in _NUMBER_FIELDS else str(value)

    fields = _GAME_HASH_FIELDS if row.get("prop_stat") is None else _PROP_HASH_FIELDS
    # The tie price joins only when it is set, so a row with no tie price keeps the hash it
    # had before the column existed.
    if row.get("draw_ml") is not None:
        fields = (*fields, "draw_ml")
    return hashlib.sha256("|".join(f"{f}={text(f)}" for f in fields).encode()).hexdigest()


# ---------------------------------------------------------------------------
# The closing rows
# ---------------------------------------------------------------------------
# A closing row is the last price a book posted before first pitch. The nightly loader
# writes the same closing rows from the vendor's history, so a promoted row takes the hash
# of the loader's row: whichever comes second then adds nothing.


def _closing_read_sql(table: str, key: str) -> str:
    """One pre-pitch row per ``key``: its closing row when it has one, else its latest current row.

    A key that holds a closing row is done, so a second call promotes nothing, even after a
    restart mid-game that finds in-play rows. A current row stamped after ``$3`` (the start
    plus the grace; NULL = no check) is skipped, so in a delayed game a book that moved its
    line during the delay keeps its last line from before it.
    """
    return f"""
        SELECT DISTINCT ON ({key}) *
        FROM raw.{table}
        WHERE game_pk = $1
          AND line_type IN ('current', 'closing')
          AND fetched_at <= $2
          AND (line_type = 'closing' OR $3::timestamptz IS NULL
               OR book_line_at IS NULL OR book_line_at <= $3::timestamptz)
        ORDER BY {key}, (line_type = 'closing') DESC, fetched_at DESC, id DESC
        """


def _closing_update_sql(table: str, unique_key: tuple[str, ...]) -> str:
    """Promote the rows ``$1`` with the new hashes ``$2``.

    A row whose new hash is already stored stays current: the nightly loader wrote that
    closing row first. A row another call already promoted is skipped.
    """
    same_key = " AND ".join(f"stored.{column} = odds.{column}" for column in unique_key)
    return f"""
        UPDATE raw.{table} AS odds
        SET    line_type = 'closing', odds_hash = pick.odds_hash
        FROM   unnest($1::bigint[], $2::text[]) AS pick(id, odds_hash)
        WHERE  odds.id = pick.id
          AND  odds.line_type = 'current'
          AND  NOT EXISTS (
                 SELECT 1 FROM raw.{table} AS stored
                 WHERE {same_key} AND stored.odds_hash = pick.odds_hash)
        """


_CLOSING_GAME_READ_SQL = _closing_read_sql("game_odds", "market_type, book")
_CLOSING_PROP_READ_SQL = _closing_read_sql("prop_odds", "player_id, prop_stat, book")
_CLOSING_GAME_UPDATE_SQL = _closing_update_sql("game_odds", ("game_pk", "source"))
_CLOSING_PROP_UPDATE_SQL = _closing_update_sql("prop_odds", ("game_pk", "player_id", "source"))


def closing_candidates(
    rows: Sequence[Mapping[str, Any]], *, scheduled_start: datetime | None
) -> list[tuple[int, str]]:
    """The (row id, new hash) of every row to promote, from the promotion's read.

    A row is picked when it is current and the load guard keeps it as a closing row. The
    new hash is the hash of the same row as a closing row.
    """
    picks: list[tuple[int, str]] = []
    for row in rows:
        if row["line_type"] != "current":
            continue
        closing = {**row, "line_type": "closing", "scheduled_start": scheduled_start}
        if check_row(closing) is None:
            picks.append((int(row["id"]), hash_odds(closing)))
    return picks


async def promote_closing_rows(
    conn: Any,
    game_pk: int,
    first_pitch_at: datetime,
    *,
    scheduled_start: datetime | None,
    props: bool,
) -> int:
    """Promote one game's closing rows; returns how many.

    ``props`` picks the table: one row per (player, prop stat, book) of ``raw.prop_odds``,
    else one per (market, book) of ``raw.game_odds``. The rows are those fetched at or
    before ``first_pitch_at``. ``scheduled_start`` feeds the rule on a late stamp (``None`` =
    no check). A second call promotes nothing.
    """
    read_sql = _CLOSING_PROP_READ_SQL if props else _CLOSING_GAME_READ_SQL
    update_sql = _CLOSING_PROP_UPDATE_SQL if props else _CLOSING_GAME_UPDATE_SQL
    stamp_bound = None if scheduled_start is None else scheduled_start + CLOSING_STAMP_GRACE
    rows = [dict(r) for r in await conn.fetch(read_sql, game_pk, first_pitch_at, stamp_bound)]
    picks = closing_candidates(rows, scheduled_start=scheduled_start)
    if not picks:
        return 0
    status = await conn.execute(update_sql, [i for i, _ in picks], [h for _, h in picks])
    return int(status.split()[-1])  # asyncpg answers "UPDATE 12"
