# Betting

The `betting/` folder holds everything about the market's prices. It gets the odds from
BettingPros (the odds vendor), checks each row, stores it, and compares the simulator's
probabilities with the stored prices. Each step of the work has one file.

| Step | File |
|---|---|
| Our market names and book names | [`betting/markets.py`](../../betting/markets.py) |
| 1. The provider: read the vendor, match the game, fetch the odds, build one row per book | [`betting/bettingpros/fetch_odds.py`](../../betting/bettingpros/fetch_odds.py) |
| 2. Validate each row (the load guard) | [`betting/validate_odds.py`](../../betting/validate_odds.py) |
| 3. Load the kept rows, and stamp the closing line | [`betting/load_odds_to_db.py`](../../betting/load_odds_to_db.py) |
| 4a. Find the players whose props a game needs, and their roles | [`betting/find_prop_roles.py`](../../betting/find_prop_roles.py) |
| 4b. One game's current lines now, every book: the live service's load | [`betting/load_current_odds.py`](../../betting/load_current_odds.py) |
| 5. Load the finished games (the nightly pass, the backfills and the repairs) | [`betting/historical_loader.py`](../../betting/historical_loader.py) |
| 6. Price the markets: no-vig probability, edge, expected value, bet signal | [`betting/pricing.py`](../../betting/pricing.py) |

The odds tables are on the [database page](database.md#odds). The betting routes are on
the [API page](api.md#the-betting-routes).

## The terms

| Term | Meaning |
|---|---|
| **Book** | A sportsbook, a fantasy app, an exchange or a prediction market that posts prices. A stored row holds our name of the book: its display name in lower case with no spaces (`draftkings`, `hardrock`). `bettingprosconsensus` is the vendor's blend of every book: it is stored and never graded. A BettingPros book with no name here is stored as `bp:<id>`, and no reader grades or bets it. The BettingPros ids live in `bettingpros/fetch_odds.py` only. |
| **Line type** | `current` (the price now) or `closing` (the last price before first pitch). No loader writes an `opening` row (the first price a book posted). The opening rows of the loads before 2026-12-23 are in the two archive tables. |
| **American odds** | The book's price. `-110` means stake 110 to win 100. `+150` means stake 100 to win 150. |
| **Decimal odds** | The total return per unit staked. `+150` is 2.50. |
| **Implied probability** | The probability a price stands for, with the book's margin still in it. `-110` implies 0.5238. |
| **Vig** | The book's margin. A market's implied probabilities add up to more than 1; the excess is the vig. |
| **No-vig probability** | The implied probabilities scaled so the sides add up to exactly 1. Removing the vig is the "de-vig". |
| **Edge** | The simulator's probability minus the no-vig probability. Positive: the simulator rates the side higher than the market. |
| **Expected value (EV)** | The profit per unit staked if the simulator is right: `EV = p × b − (1 − p)`, where `b` is the profit per unit on a win at the OFFERED price. |
| **Fair price** | The American price of a probability with no vig. The report shows the simulator's fair price next to the offered price. |
| **Graded book** | The first book on `GRADED_BOOK_PREFERENCE` that has a row. Its row gives the no-vig probability. |

The edge reads the no-vig probability. The EV reads the offered price, because a bet
takes that price. Mixing the two up counts the vig twice or not at all.

The folder computes no closing line value (CLV: how a bet's price compares with the
closing price). The model is not judged by it (owner ruling 2026-09-28).

## How it fits together

**Getting the odds in.**

1. `BettingProsOddsProvider` is the one odds source; each of the two callers builds its own. It
   reads the vendor key from `ODDS_API_KEY`. Without the key, every BettingPros read fails
   with one plain message; the provider logs it, counts it in `read_failures` and returns
   no rows.
2. The provider matches the MLB game to its BettingPros event. It reads the MLB schedule
   for the official date, the teams and the start. It then reads the vendor's events of that
   date and picks the one with the same teams and the nearest start.
3. For one market and line type, the provider reads the event's offers and builds one row
   per book (`fetch_odds.py`). A row is written for each book that prices every side.
4. `betting.load_odds_to_db` drops a row with no price (`has_price`), runs the load guard on the rest
   (`validate_odds.check_row`), logs and counts each refusal, and writes the kept rows of one
   offer in one `executemany`. A price already stored only gets a new `last_seen_at`.
5. Two callers run steps 3 and 4.
   * The live service ([Live service](live.md)) loads the current lines of every
     watched game once a minute, and of each Preview game every ten minutes. Its follower
     keeps the clocks and calls `betting.load_current_odds` for the load: the fetch on the
     follower's vendor thread (`game_offers`, `prop_offers`), the write on its event loop
     (`write_offers`). At first pitch it stamps each book's last pre-pitch row as
     `closing` (`load_odds_to_db.promote_closing_rows`).
   * The historical loader (`python -m betting.historical_loader`) runs the same steps for each Final
     game. The scheduler's `nightly-closing-lines` job
     ([`operations/jobs/nightly_closing_lines.sh`](../../operations/jobs/nightly_closing_lines.sh)) runs it
     at 10:30 UTC over last season and this one; it loads only the games missing a
     closing line.

**Pricing.**

1. The game page's Betting card calls `GET /api/betting/games/{game_pk}/edges` and
   `.../signals` ([betting.ts](../../frontend/src/api/betting.ts)).
2. The route (`api/routes/betting.py`) runs or reuses a simulation of the game.
3. `api/routes/betting_pricing.py` finds each market's prices: the injected query
   parameters, else the stored lines (`api/routes/betting_stored_odds.py`). A market with
   neither gets no report, and its `odds_source` reads `none`.
4. For each side, the pricing code calls one report builder. The builder turns the
   simulator output into a probability, de-vigs the prices and returns an `EdgeReport`.
5. `/edges` returns the reports. `/signals` passes them to `bet_signals_from_edges`.

The accuracy comparison (`validation/accuracy/`) uses the same pricing functions offline,
against the closing lines of past games ([Measuring the model](validation.md#validationaccuracy)).

**Docker.** `docker-compose.yml` mounts `./betting` into the `app`, `live` and `jobs`
services, so an edit reaches them without an image rebuild.

## The modules

### `betting/__init__.py`

[Source](../../betting/__init__.py) · 12 lines

The package docstring only: one line per module. Import every name from its own module.

### `betting/markets.py`

[Source](../../betting/markets.py) · 350 lines · Tests: [test_odds_vocabulary.py](../../tests/unit/betting/test_odds_vocabulary.py), [test_odds_game_markets.py](../../tests/unit/betting/test_odds_game_markets.py), [test_odds_book_vocabulary.py](../../tests/unit/betting/test_odds_book_vocabulary.py), [test_odds_readers.py](../../tests/unit/validation/test_odds_readers.py)

The names every odds reader and writer shares. The module is constants and small pure
functions.

| Name | What it does | Called from |
|---|---|---|
| `PROP_STATS` / `PITCHER_PROP_STATS` / `BATTER_PROP_STATS` | The fifteen prop markets: five pitcher markets and ten batter markets. `hits` is a batter market; `hits_allowed` is a pitcher market. | `fetch_odds.py`, `load_odds_to_db.py`, `historical_loader.py`, migration 0022 |
| `PropRole` | The type of a player's role: `pitcher`, `batter` or `both`. `both` is the safe default for an unknown role or a two-way player. | `historical_loader.py`, `load_current_odds.py`, `load_odds_to_db.py`, `live/follow_games.py` |
| `GAME_MARKET_TYPES` / `FULL_GAME_MARKET_TYPES` | The fifteen game markets; the three full-game ones (`moneyline`, `runline`, `total`). | the routes, the loaders, `validation/accuracy/`, `simulation/outputs/game_market_prices.py` |
| `GAME_MARKET_KIND` / `GAME_MARKET_SEGMENT` / `GAME_MARKET_SIDE` / `GAME_MARKET_NAMES` | Per market: the kind (`moneyline`, `segment_moneyline`, `runline`, `total`, `yes_no`), which says the columns it fills. A `segment_moneyline` market is a first-inning or first-five moneyline; a book that refunds a tie posts two prices under it, and its row has no `draw_ml`. `LOADED_LINE_TYPES` holds the two line types a loader writes; the segment (full game, first inning, first five); the team of a team total; the display name. | the same, `validate_odds.py` |
| `GAME_ODDS_FIELDS` / `GAME_PRICE_FIELDS` / `PROP_ODDS_FIELDS` / `PROP_PRICE_FIELDS` | The price and line columns of a game row and of a prop row; the price columns alone. | `fetch_odds.py`, `load_odds_to_db.hash_odds`, `validate_odds.py` |
| `BOOK_NAMES` / `BOOK_KIND` / `BOOK_IDS_BY_NAME` / `BETTABLE_KINDS` | The books by id, their kind (sportsbook, fantasy app, exchange, prediction market, blend) and their short names. Only a sportsbook is bettable. | the `book_*` helpers, `historical_loader.py` |
| `BOOK_NAMES` / `BOOK_KIND` / `book_display_name` / `resolve_book` | Each book's display name and its kind. `resolve_book` gives the book for a name a person typed (`Draft Kings`). To rename a book, migrate its stored rows too. | `fetch_odds.py`, `historical_loader.py`, the betting routes, `validation/accuracy/`, the probes |
| `GRADED_BOOK_PREFERENCE` / `graded_row_order_sql` | The graded book order (DraftKings first), and as an SQL `ORDER BY` tail. | `fetch_odds.get_odds`, `api/routes/betting_stored_odds.py`, `betting_card.py`, `validation/accuracy/pricing.py`, the probes |
| `BETTABLE_BOOKS` | The sportsbooks, whose prices a bettor can take. A reader keeps only these rows, so an old mixed `consensus` row never reaches it. | `betting_stored_odds.py`, `validation/accuracy/pricing.py`, the probes |
| `ODDS_ROW_VERSION` | The stamp of the one-book-per-row format (`sim555.2`) that an accuracy report records. | `validation/accuracy/pricing.py` |

**Watch out:** a new prop market goes in three places together: the tuples here, a
migration that widens the `raw.prop_odds` CHECK, and the BettingPros market id in
`fetch_odds.py`. An import-time guard in `fetch_odds.py` and the vocabulary test fail when
one is missing.

### `betting/bettingpros/fetch_odds.py`

[Source](../../betting/bettingpros/fetch_odds.py) · 1489 lines · Tests: [test_odds_matcher.py](../../tests/unit/betting/test_odds_matcher.py), [test_bettingpros_provider.py](../../tests/unit/betting/test_bettingpros_provider.py), [test_odds_one_book_per_row.py](../../tests/unit/betting/test_odds_one_book_per_row.py), [test_odds_game_markets.py](../../tests/unit/betting/test_odds_game_markets.py), [test_odds_provider_retry.py](../../tests/unit/betting/test_odds_provider_retry.py), [test_odds_provider_pin.py](../../tests/unit/betting/test_odds_provider_pin.py)

Gets BettingPros' odds for a game and builds one row per book. The module holds the
market ids, the first-five rules, the pure functions that turn a market's selections into
rows, and one class, `BettingProsOddsProvider`, with no base class. The API root
(`_BP_BASE`) and the error text of a failed read (`_describe_error`) sit beside the class.

The class keeps every step that reads its settings, its caches or the network. The file
groups its methods by step: the settings and the constructor, the reads, the caches, the
game match, the offers, the first-five checks, the rows, the public methods. The tests
subclass the class and replace `_bp_get`, `_mlb_get`, `_resolve_event` and
`_resolve_game` ([bp_recorded.py](../../tests/bp_recorded.py)), so every read goes
through `self`. Every part logs as `betting.bettingpros`.

| Name | What it does | Called from |
|---|---|---|
| `_GAME_MARKET_IDS` / `_PROP_MARKET_IDS` | Our market name → the vendor's market id. Two import-time guards fail when the keys differ from `GAME_MARKET_TYPES` or `PROP_STATS`. | the row builders |
| `BettingProsOddsProvider.get_odds_by_book` | One row per book for one game market and line type. An unknown market raises `ValueError`; a game with no match gives `[]`. | `load_odds_to_db.game_offers` |
| `BettingProsOddsProvider.get_prop_odds_by_book` | One row per book for one player's prop market. | `load_odds_to_db.prop_offers` |
| `BettingProsOddsProvider.get_odds` | The graded book's row of one market, else the first other sportsbook's, else a row of `None` prices. The live service broadcasts it and never stores it. | `load_current_odds.fetch_broadcast_odds` |
| `_http_get_json` | One GET through `ingest.mlb.client.get_json` with the provider's retry policy. It retries a transient failure (a time-out, a dropped connection, HTTP 408, 425, 429 or 5xx), waits twice as long each time (at most 60 s, a `Retry-After` included), and removes the key from the retry's log line. | `_bp_get`, `_mlb_get` |
| `_describe_error(exc, url, api_key)` | A function beside the class: the error text of a retry's log line, without the URL's query (`ingest.mlb.client.log_target`) and the API key. | `_http_get_json` |
| `_bp_get` / `_mlb_get` | The two network seams the tests stub: a BettingPros v3 read (it raises at once with no key) and an MLB Stats API read. | every read |
| `_BP_BASE` | The BettingPros v3 API root, beside the class. | `_bp_get` |
| `_is_fresh` / `_store` / `_failed_recently` / `_note_failed_lookup` | The time-to-live caches: a stored entry stays fresh for `ODDS_OFFERS_CACHE_TTL_S`; a store first drops the stale entries. | the lookups and the cached reads |
| `forget_game` / `forget_failed_lookups` | Drop one game's cached facts; drop every stored failed lookup. | `load_current_odds.forget_odds_game`; `historical_loader.py` before each game |
| `_Game` / `_parse_game` | What the MLB schedule says about one game, from one `schedule?gamePk=` answer: the official date, the two teams and the start; for a special game, a suspended game's resumption dates and starts, the postponed start, the double-header code, and whether the start is a placeholder. The played entry wins over a postponed one (`ingest.mlb.schedule.played_index`, shared with the bullpen load). An answer with no entry raises `LookupError`. | `_resolve_game` |
| `_resolve_game` | Game → its `_Game`, cached. The date is `officialDate`, never the UTC `gameDate`. | `_resolve_event`, `_guard_fields` |
| `_lookup` / `_read_then_parse` | The shared steps of the three lookups (game, event, player). `_lookup` keeps a found value for the process lifetime and a failure for one time-to-live. `_read_then_parse` logs a failure and counts only a failed read in `read_failures`. | `_resolve_game`, `_resolve_event`, `_resolve_player_name` |
| `_events_for_date` | The vendor's events of one date, from the per-date cache while fresh. | `_resolve_event`, `_match_by_start` |
| `_resolve_event` / `_match_by_start` | Game → its BettingPros event. With a known start, the nearest same-team event wins. Game 2 of a straight double-header with no listed start goes to `_match_game_two`. | the row builders |
| `_same_team_events` | The events of a slate between the game's two teams. A participant without an id raises `KeyError`, and the caller counts it as no match. | `_resolve_event`, `_match_by_start` |
| `_match_game_two` | Game 2 of a straight double-header with no listed start: the later of exactly two same-team events. Any other count is no match (a WARNING). | `_match_by_start` |
| `_MAX_EVENT_TIME_DELTA` / `_MAX_SINGLE_EVENT_DELTA` | The largest gap between a game's start and its event: 2 hours, or 12 hours when the event is the two teams' only one that day. | `_match_by_start` |
| `_parse_utc` / `_normalize_name` | Parse a timestamp from either source; the name key of a team or a player (lower case, no accents or punctuation). | the match, `_stamp`, `_find_player_offer` |
| `_guard_fields` | The official date, and the three fields the guard reads on each row: the start, the official date as text and a made-up game's original start. The guard refuses a row that priced the game not played. | the row builders |
| `_offers` / `_fetch_offers_all_pages` | Every offer of one (event, market), every page; only a complete market is cached. | `_offers_or_empty`, `_f1_selections` |
| `_offers_or_empty` / `_selections` / `_team_offer_selections` / `_find_player_offer` | The offers of a market, or none when the read fails: the failure logs and counts in `read_failures`. Then the selections of a game market's one offer; the selections of one team's offer in a team-total market; the prop offer of one player, by name. | the row builders |
| `_resolve_player_name` | MLB player id → the name key the vendor's offers carry. | `get_prop_odds_by_book` |
| `F5_TWIN_MARKETS` / `TWIN_PRICE_TOLERANCE` / `_f5_exclusions` | The twin rule, on the first-five run line and total: a book's first-five line that copies its own first-inning line is a first-inning bet, so its row is dropped. A copy has the same line and prices within 0.10 implied. A failed first-inning read drops the first-five rows. The moneyline has no twin rule: the load guard refuses a first-inning price there by its shape (`f5_first_inning_team_prices`). | `get_odds_by_book` |
| `F5_EXCLUDED_FROM` / `f5_excluded_books` | The dated rule, one table keyed by book and market: DraftKings' first-five run line and total from 2025-03-01 are first-inning bets. | `_f5_exclusions` |
| `PROP_EXCLUDED_WINDOWS` / `prop_excluded_books` | The dated prop rule: DraftKings' hits lines of 2024-08-23 to 2024-09-05 are hits + runs + RBIs lines, so they get no row. | `get_prop_odds_by_book` |
| `_sides` | Function: a market's selections keyed by side (home, away, draw, over, under, yes, no). A total and a prop share the over and under rule. | `get_odds_by_book`, `get_prop_odds_by_book` |
| `_rows` / `_fill` | Functions: one row per book for a market's sides: a row for each book with a usable line on every required side. A three-way row takes the tie price when the book quotes one. The provider refuses a line type outside `LOADED_LINE_TYPES` (`_check_line_type`). `_fill` writes one book's prices into the columns of the market kind. `book_line_at` is the newest stamp of the row's sides. | `get_odds_by_book`, `get_prop_odds_by_book` |
| `_base_game_row` | Function: a game market's row with no book's prices; `get_odds` returns it when no sportsbook has a row. | `get_odds_by_book`, `get_odds` |

A found game, event or player stays cached for the process lifetime. A failed lookup stays
for one cache lifetime (`ODDS_OFFERS_CACHE_TTL_S`). A read that raised adds 1 to
`read_failures`; a normal absence (no event, no offer) does not.

**Flags:** `ODDS_API_KEY` (the vendor key). `ODDS_OFFERS_CACHE_TTL_S` (default 30 seconds,
half the live cadence; 0 turns the caches off; the historical loader always uses 600). `BETTINGPROS_MAX_RETRIES` (default 0) and
`BETTINGPROS_RETRY_WAIT_S` (default 2.0).

**Watch out:**

* Leave `BETTINGPROS_MAX_RETRIES` unset in the app and the live service. A retry waits with
  `time.sleep`, which stalls the live service's vendor thread. Only the historical loader
  turns retries on (`--retries`).
* The provider reads every price as a float (`-110.0`); Postgres stores it as an integer.
  `load_odds_to_db.hash_odds` writes both the same way.

### `betting/validate_odds.py`

[Source](../../betting/validate_odds.py) · 361 lines · Tests: [test_odds_one_book_per_row.py](../../tests/unit/betting/test_odds_one_book_per_row.py), [test_odds_writers.py](../../tests/unit/betting/test_odds_writers.py), [test_odds_closing_rows.py](../../tests/unit/betting/test_odds_closing_rows.py)

The load guard: it refuses a row that no single book could post. The module does no I/O.

| Name | What it does | Called from |
|---|---|---|
| `check_row(row)` | Returns a `Refusal` (a rule and a plain reason) or `None`. The checks run in the order of `RULES`. | `load_odds_to_db.keep_rows`, `api/routes/betting_stored_odds.py` |
| `has_price(row)` | True when a game or prop row has at least one price or line. A row with none is skipped with no log line. | `check_row`, `load_odds_to_db.game_offers`, `load_odds_to_db.prop_offers` |
| `Rule` / `RULES` | The 15 rule names, as a type and as a tuple: `zero_price` (BettingPros sends 0 for a price a book does not offer); a missing side; run-line spreads of two sizes; equal spreads priced like a pair; a first-five "+0.5 / +0.5" pair priced like a first-inning tie; an over and an under at two lines; a first-five total at a first-inning line; a placeholder team-total line (found in opening rows and in the blend's closing rows); a first-five moneyline with no tie price whose two team prices add below 0.75 (first-inning three-way prices); a first-five tie at a first-inning price; three three-way rules (a sum below 0.98, team prices that refund a tie, a sum above 1.18); a closing row stamped more than 15 minutes after the start; a price stamped before a postponed game's original start. | `check_row`, `RefusalTally.summary` |
| `RefusalTally` | `record` counts each checked row, and its refusal by rule, market and book; `summary()` prints the counts; `warn_if_share_above` warns past a share. | `load_odds_to_db.keep_rows`, `historical_loader.py`, the live follower (`live/follow_games.py`) |
| `CLOSING_STAMP_GRACE` | 15 minutes: how late a closing row may be stamped. | `check_row`, `load_odds_to_db.py` (the closing stamp) |

The guard reads prices through `betting.pricing.implied_prob_from_american`, the one price
formula. `zero_price` runs first, so the formula never sees a price of 0.

### `betting/load_odds_to_db.py`

[Source](../../betting/load_odds_to_db.py) · 416 lines · Tests: [test_odds_writers.py](../../tests/unit/betting/test_odds_writers.py), [test_odds_closing_rows.py](../../tests/unit/betting/test_odds_closing_rows.py), [test_odds_last_seen.py](../../tests/unit/betting/test_odds_last_seen.py), [test_odds_loader_retry.py](../../tests/unit/betting/test_odds_loader_retry.py), [test_odds_one_book_per_row.py](../../tests/unit/betting/test_odds_one_book_per_row.py)

The one load path: fetch, check, write. The file also holds the odds hash and the closing stamp.

| Name | What it does | Called from |
|---|---|---|
| `game_offers` / `prop_offers` | Every book's priced rows, for one line type: one offer per market or per (player, market). A fetch that raises is logged, counted under `fetch`, and the next market runs. These block on the network. | `historical_loader.run`; `load_current_odds.load_game_odds`, `load_prop_odds` on the live vendor thread |
| `keep_rows` | The rows of one offer the guard keeps; logs each refusal at INFO and counts it. `book` keeps one book. | `write_offers` |
| `write_offers` | Checks and writes each offer, one `executemany` per offer. A write that raises is logged, counted under `write`, and the next offer runs. Returns the rows sent. | `historical_loader.run`; `load_current_odds.load_game_odds`, `load_prop_odds` |
| `insert_odds_rows(conn, rows)` | Inserts one offer's rows, all game rows or all prop rows, in one `executemany`. A price the book still posts (the same hash) only gets `last_seen_at = NOW()`. A row that lacks a column raises. | `write_offers` |
| `hash_odds(row)` | The SHA-256 of a game row's or a prop row's book, line type, market and prices. The vendor stamp is not in it, so an unchanged price fetched again is not stored twice. Do not change its field lists: every stored hash would stop matching. | `insert_odds_rows`, `closing_candidates` |
| `promote_closing_rows(..., props)` | At first pitch: per (market, book), or with `props` per (player, prop, book), the latest pre-pitch `current` row stamped no later than the start plus 15 minutes becomes `closing`. One read, then one update. A key that holds a closing row is done, so a second call promotes nothing. | `LiveIngestionPipeline._mark_closing_rows` |
| `closing_candidates` | The rows to promote, each with the hash of the same row as `closing`, so the nightly loader's identical row deduplicates against it. | `promote_closing_rows` |

**Watch out:** when a row with the new closing hash already exists, the loader got there
first, and the live row stays `current`. A key with no closing row at first pitch (a book
that first posts in play) can take an in-play row on a later promotion.

### `betting/find_prop_roles.py`

[Source](../../betting/find_prop_roles.py) · 83 lines · Tests: [test_betting_load.py](../../tests/unit/betting/test_betting_load.py), [test_odds_vocabulary.py](../../tests/unit/betting/test_odds_vocabulary.py), [test_odds_writers.py](../../tests/unit/betting/test_odds_writers.py), [test_live_pipeline.py](../../tests/unit/live/test_live_pipeline.py)

The players whose props a game needs, and whether each one pitches or bats. A player seen in
two roles is `both`, and so is a hitter whose position is missing or is a pitcher code.

| Name | What it does | Called from |
|---|---|---|
| `prop_roles_from_schedule` | From a schedule entry before first pitch: the probable pitchers, then the posted lineups by primary position. | `LiveIngestionPipeline._persist_pregame_odds` |
| `prop_roles_from_game_state` | From a built game state: the pitcher on the mound, and each lineup entry by its box position. | `LiveIngestionPipeline._persist_prop_odds_cycle` |
| `prop_roles_from_lineup` | From `raw.game_lineups`, for a finished game. The table's only pitcher code is `P`. | `historical_loader._load_game` |

### `betting/load_current_odds.py`

[Source](../../betting/load_current_odds.py) · 163 lines · Tests: [test_odds_writers.py](../../tests/unit/betting/test_odds_writers.py), [test_odds_closing_rows.py](../../tests/unit/betting/test_odds_closing_rows.py), [test_odds_provider_ingestion.py](../../tests/unit/betting/test_odds_provider_ingestion.py), [test_odds_vocabulary.py](../../tests/unit/betting/test_odds_vocabulary.py), [test_live_pipeline.py](../../tests/unit/live/test_live_pipeline.py)

One game's current lines, every book: what the live service adds to the load path. The
live follower decides when (its one-minute and ten-minute clocks, [Live service](live.md));
these functions do the load when it calls them.

| Name | What it does | Called from |
|---|---|---|
| `load_game_odds(db, provider, game_pk, *, off_loop, tally)` | Every book's row of the fifteen game markets: `game_offers` through `off_loop` (the follower's vendor thread), then `write_offers`. Returns the rows sent. | `LiveIngestionPipeline._persist_game_odds_cycle` |
| `load_prop_odds(db, provider, game_pk, roles, *, off_loop, tally)` | Every book's rows of each player's prop markets: the pitcher markets for a pitcher, the batter markets for a hitter, both for a two-way or unknown player. | `LiveIngestionPipeline._persist_prop_roles_cycle` |
| `fetch_broadcast_odds` | The one row the live refresh sends to the browsers: the graded book's moneyline (`get_odds`). A blocking read, run on the vendor thread; never stored. | `LiveIngestionPipeline._refresh_game_state` |
| `jsonable_odds` | That row made safe for JSON: the guard-only keys go (`scheduled_start`, `game_date`, `postponed_start`), and a date goes as ISO-8601 text. | `_refresh_game_state` |
| `odds_facts_may_be_stale`, `forget_odds_game` | Whether a schedule entry says the provider's cached facts of its game may be old (postponed, suspended, moved or made up), and the call that drops them. | `LiveIngestionPipeline._sync_live_games` |
| `scheduled_start_of` | A schedule entry's `gameDate` as an aware UTC datetime, or None. | the closing stamp; the pre-game cadence |

**Watch out:** the load guard's refusals of the live loads collect in the follower's one
`RefusalTally` for the life of the process.

### `betting/historical_loader.py`

[Source](../../betting/historical_loader.py) · 400 lines · Tests: [test_odds_loader_retry.py](../../tests/unit/betting/test_odds_loader_retry.py), [test_odds_writers.py](../../tests/unit/betting/test_odds_writers.py), [test_odds_closing_rows.py](../../tests/unit/betting/test_odds_closing_rows.py), [test_odds_vocabulary.py](../../tests/unit/betting/test_odds_vocabulary.py)

Loads the closing odds of finished games. For each game it loads the game markets, then the
props of every player in `raw.game_lineups` (a pitcher gets the pitcher markets, every other
player the batter markets).

By default it picks only the Final games of the seasons that are missing odds: a game with
no closing row in a table the run writes. Props count only for a game with lineup rows. A
game the loader already tried is skipped: one of its rows was fetched or seen again two or
more days after the game date. So each game gets two nightly tries.

| Option | What it does |
|---|---|
| `--seasons` | The seasons to load. |
| `--games GAME_PK ...` | Load these Final games again, whatever they already hold: the repair of a game that loaded only in part. Takes the place of `--seasons`. |
| `--reload` | Load every Final game of the seasons, not only the games missing odds. |
| `--max-games N` | Stop after N games (a smoke run). |
| `--prop-stats`, `--game-markets`, `--no-props`, `--no-game-odds` | Narrow the markets. |
| `--book NAME` | Load one book's rows (a smoke run or a top-up). |
| `--done-file PATH` | Skip the games the file lists; add each complete game to it. For a long `--reload`. |
| `--retries N`, `--retry-wait S` | The vendor-read retry policy (default 3 retries, the first after 5 s). |

| Name | What it does | Called from |
|---|---|---|
| `parse_args` | The options. An unknown market, book or number stops the run before any fetch. | `main` |
| `run(args)` | Builds the provider, finds the games, loads each, then logs the guard's summary, the rows per book and the incomplete games. Returns the exit code. | `main` |
| `_find_games` | The Final games the run loads. It warns about a named game that is not Final. | `run` |
| `_missing_odds_sql` | The SQL condition that keeps only the games missing odds, for the run's tables, book and markets. | `_find_games` |
| `_load_game` | Loads one game. Returns its rows and what failed: the growth of the provider's `read_failures`, and the fetches and writes that raised. | `run` |
| `read_done_file` / `append_done` | Read and append the done-file, forced to disk. | `run` |

**Watch out:**

* A game with some closing rows counts as loaded, so the nightly pass never fills the rest
  of an incomplete game. The run ends with the `--games` command that loads it again.
* A whole-season run with `--no-game-odds` takes about 45 seconds to find its games.

**Exit codes:** 0 when every game is complete; 1 when a game is incomplete (its rows so
far stay written), or on an uncaught error; 2 on a usage error.

Run: `make load-historical-odds FLAGS="--seasons 2024"`, or
`python -m betting.historical_loader --seasons 2024` in the app container. Without
`ODDS_API_KEY`, every read fails and every game is incomplete.

### `betting/pricing.py`

[Source](../../betting/pricing.py) · 611 lines · Tests: [test_bet_signal_pricing.py](../../tests/unit/simulation/test_bet_signal_pricing.py), [test_bet_signal_run_line.py](../../tests/unit/betting/test_bet_signal_run_line.py), [test_bet_signal.py](../../tests/unit/betting/test_bet_signal.py), [test_segment_edges.py](../../tests/unit/simulation/test_segment_edges.py), [test_live_run_lines.py](../../tests/unit/simulation/test_live_run_lines.py)

The pricing math. It is plain arithmetic: no database, no random numbers and no odds
fetch. The caller passes the prices in. The module has seven sections, in this order.

**1. The conversions.**

| Name | What it does | Called from |
|---|---|---|
| `american_to_decimal` | American odds to decimal odds. | `expected_value`, `stake_fraction`; `betting_stored_odds.py`; `validation/accuracy/pricing.py`, `hypothetical_return.py` |
| `implied_prob_from_american` | A price's implied probability, vig included. The one copy of the formula; a price of 0 raises. | `devig`, `devig_one_sided`, `reference_margin_from_prices`; `validate_odds.py`; the twin rule in `fetch_odds.py`; `validation/accuracy/pricing.py`, `market_skill.py` |
| `prob_to_american` | A probability's fair price. Raises on 0 or 1. | `edge_report` (the report's `sim_fair_american`); `validation/accuracy/grading.py` (to skip a 0 or 1 probability) |

**2. The de-vig.**

| Name | What it does | Called from |
|---|---|---|
| `devig(american_prices)` | The no-vig probabilities of two or more prices: `q_i / Σ q`. Two prices for a two-way market, three for a market with a tie. | every two-way builder, `three_way_edge_report`; `betting_pricing.py`; `validation/accuracy/grading.py` |
| `devig_one_sided(american, margin)` | The no-vig probability of a bet with no opposite side: its implied probability over another market's margin, capped at 1. | `betting_pricing.py`, `validation/accuracy/grading.py` |

**3. The expected value.** `expected_value(p_sim, offered_american)` is the EV per unit
staked. It is used by `edge_report`, `stake_fraction`, `betting_pricing.py` and
`validation/accuracy/hypothetical_return.py`.

**4. The records.**

| Name | What it does |
|---|---|
| `MarketSide` | HOME, AWAY, OVER, UNDER, DRAW (the tie). |
| `OddsQuote` | A two-way market's prices: `side` (the side being priced), `other` and `line`. |
| `EdgeReport` | One side of one market: the simulator's probability, the no-vig probability, the edge, the EV, the offered price and the simulator's fair price. |
| `edge_report(...)` | Builds an `EdgeReport` from the simulator's probability, the no-vig probability and the offered price. Every builder ends here; `betting_pricing.py` calls it for a separate run-line bet and the first-to-score moneyline. |

**5. The report builders.** Each one reads a different simulator output.

| Name | Simulator output | Called from |
|---|---|---|
| `moneyline_edge_report` | the win probability | `betting_pricing.py`, `validation/accuracy/grading.py` |
| `prop_edge_report` | a player's prop distribution | `simulation/simulate_matchup.py`, `validation/accuracy/grading.py` |
| `samples_over_under_edge_report` | one number per simulated game: the game total (label `total`), the first-five runs, a team's runs, the first-inning runs | `betting_pricing.py`, `validation/accuracy/grading.py` |
| `three_way_edge_report` | the home, away and tie probabilities of the first-inning and first-five moneylines | `betting_pricing.py` |

**The push.** Scores are whole numbers. On a half-integer line no game lands on the line,
so the two sides add up to 1. On a whole-number line a game on the line is a push and
counts for neither side.

**6. The run line.** The book lists a run line in one of two ways.

* **A pair:** one bet with two sides (home −1.5 / away +1.5). The away spread is the
  negative of the home spread. The two prices de-vig against each other
  (`run_line_edge_report`).
* **Two separate bets:** the spreads share a sign (home −1.5 / away −1.5). Both can lose
  on a one-run game, so they must never de-vig against each other. Each bet is priced
  from its own price over the margin of another two-way market of the same game
  (`devig_one_sided`). The caller lists the reference markets in order: the segment's
  total, the full-game total, the moneyline. A margin outside `REFERENCE_MARGIN_BAND`
  (1.00 to 1.15) is skipped. With none usable, `DEFAULT_ONE_SIDED_MARGIN` (1.05) applies.
  A three-way market is never a reference, because its margin also covers the tie.

| Name | What it does | Called from |
|---|---|---|
| `spread_cover_prob(margins, line, side)` | The cover probability of a side. `line` is always the HOME line. | `run_line_edge_report`, `run_line_bet_cover_prob`. `simulation/outputs/game_market_prices.py` mirrors its push rule but does not call it |
| `run_line_bet_cover_prob(margins, side, own_line)` | The cover probability of one bet at its OWN spread. Kept apart from `spread_cover_prob` because the two line conventions are easy to mix up. | `betting_pricing.py`, `validation/accuracy/grading.py` |
| `run_line_edge_report` | The report of one side of a pair. | `betting_pricing.py` |
| `run_line_is_pair` | True when away spread = −home spread. | `betting_pricing.py`, `validation/accuracy/grading.py` |
| `reference_margin_from_prices` | The margin of the first usable reference market. | `betting_pricing.py`, `betting_stored_odds.py`, `validation/accuracy/pricing.py` |

**7. The signals.** `bet_signals_from_edges` has three steps.

1. **The gate.** A report passes when its edge is above zero and at least `min_edge`
   (0.02), and its EV is above `min_ev` (0.0).
2. **The stake.** The Kelly criterion gives the stake that grows a bankroll fastest:
   `f* = EV / b`. The stake is `min(cap, kelly_fraction × max(0, f*))`, with quarter
   Kelly (0.25) and a 5% cap by default.
3. **The rank.** Signals sort by EV, then edge, then stake, highest first.

| Name | What it does | Called from |
|---|---|---|
| `DEFAULT_MIN_EDGE` | The 0.02 edge floor. | `BetSignalConfig`; `validation/accuracy/confidence.py`, `hypothetical_return.py` |
| `BetSignalConfig`, `DEFAULT_CONFIG` | The gate and stake settings, and their default instance. A negative Kelly fraction or cap raises `ValueError`. | `api/routes/betting.py` builds a `BetSignalConfig`; `DEFAULT_CONFIG` is the default argument inside the module |
| `stake_fraction(report, config)` | The recommended stake as a fraction of the bankroll. | `bet_signals_from_edges` |
| `BetSignal` | One signal: the report's label, side, line, price, edge and EV, plus the stake and the rank. It keeps the source report. | `api/schemas/markets.py` (`BetSignalModel`) |
| `bet_signals_from_edges(reports, config)` | Gate, stake and rank. | `api/routes/betting.py` |

A signal says the simulator prices a side above the market. It is not proof that the bet
makes money. A signal holds at the price its report captured; the caller rebuilds the
report when the price moves. `/signals` fires on all fifteen game markets, the
uncalibrated segment and team markets included (the segment markets, SIM-546).

**Watch out:** every builder raises `ValueError` on a simulator probability of exactly 0
or 1, because such a probability has no fair price. The pricing route and the accuracy
comparison skip that side.

## Who calls the folder

| Caller | What it uses |
|---|---|
| [`live/follow_games.py`](../../live/follow_games.py) | `BettingProsOddsProvider`, `RefusalTally`, `promote_closing_rows`, the two live functions of `find_prop_roles.py`, and every function of `load_current_odds.py` ([Live service](live.md#livefollow_gamespy)) |
| [`operations/jobs/nightly_closing_lines.sh`](../../operations/jobs/nightly_closing_lines.sh) | `python -m betting.historical_loader` for the games missing odds, last season and this one |
| [`api/routes/betting.py`](../../api/routes/betting.py) | `/edges` and `/signals`; `BetSignalConfig`, `bet_signals_from_edges` |
| [`api/routes/betting_pricing.py`](../../api/routes/betting_pricing.py) | Every report builder, the de-vigs and the margin rule |
| [`api/routes/betting_stored_odds.py`](../../api/routes/betting_stored_odds.py) | `check_row`, the book helpers, `reference_margin_from_prices`, `american_to_decimal` |
| [`simulation/simulate_matchup.py`](../../simulation/simulate_matchup.py) | `GET /api/games/{pk}/props/{player_id}/{prop}`; `prop_edge_report` |
| [`validation/accuracy/`](../../validation/accuracy/) | The accuracy comparison: grading, pricing, the confidence floor and the hypothetical return; the skill table's implied probability ([Measuring the model](validation.md#validationaccuracy)) |

No betting-value measurement runs until every band the acceptance lanes grade is green
(owner ruling 2026-09-08).
