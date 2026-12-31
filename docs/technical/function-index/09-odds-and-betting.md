# Function index: 9. Odds and betting

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-9) says what this stage is.

## `betting/markets.py`

[Source](../../../betting/markets.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `book_display_name` | The book's display name: `'fanduel'` → `'FanDuel'`. | `betting_card._card_odds_from_rows`, `betting_pricing._books_by_market`, `markets.BetSignalModel.from_dataclass`, `markets.EdgeReportModel.from_dataclass`, `historical_loader.run`, `report._graded_book_line`; 1 test file | — |
| `resolve_book` | The book a person typed: `'DraftKings'` and `'draft kings'` → `'draftkings'`. | `historical_loader._book`, `pricing.resolve_benchmark_book`; 1 test file | — |
| `graded_row_order_sql` | The SQL ORDER BY tail that puts the graded book's row first. | `fatigue_probe` (module level), `manager_probe` (module level), `pricing._graded_order_sql`; 1 test file | — |

## `betting/bettingpros/fetch_odds.py`

[Source](../../../betting/bettingpros/fetch_odds.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_book_name` | Our name of a BettingPros book. | `BettingProsOddsProvider._f5_exclusions`, `_rows`; 1 test file | — |
| `f5_excluded_books` | The books whose rows of this first-five market are dropped on this date. | `BettingProsOddsProvider._f5_exclusions`; 1 test file | — |
| `prop_excluded_books` | The books whose rows of this prop market are dropped on this date. | `BettingProsOddsProvider.get_prop_odds_by_book`; 1 test file | — |
| `_FirstInningReadError` (class) | Signal that the first-inning read failed, so the twin check cannot run. | `BettingProsOddsProvider._f1_selections`, `BettingProsOddsProvider.get_odds_by_book` | — |
| `_check_line_type` | Raise `ValueError` for a line type the provider does not build. | `BettingProsOddsProvider.get_odds_by_book`, `BettingProsOddsProvider.get_prop_odds_by_book` | — |
| `_usable` | Return True when a line is a price the book takes. | `_book_line`; 1 test file | — |
| `_book_line` | Return the book's usable line on one selection, or `None`. | `BettingProsOddsProvider._f5_exclusions`, `_rows`; 3 test files | `_usable`, `convert_values.int_or_none` |
| `_stamp` | Return a vendor stamp as a timezone-aware UTC datetime, or `None`. | `_rows` | `_parse_utc` |
| `_books_on` | Return every book id on the given sides, in the order the books first appear. | `BettingProsOddsProvider._f5_exclusions`, `_rows` | `convert_values.int_or_none` |
| `_same_line` | Return True when two lines have the same line and prices within the twin gap. | `BettingProsOddsProvider._f5_exclusions`; 1 test file | `pricing.implied_prob_from_american`, `convert_values.to_float` |
| `_sides` | Return the market's selections keyed by side; the first selection of a side wins. | `BettingProsOddsProvider.get_odds_by_book`, `BettingProsOddsProvider.get_prop_odds_by_book` | — |
| `_fill` | Write one book's quote into the columns of the market kind. | `_rows` | — |
| `_base_game_row` | Return a game market's row with no book's prices: every price and line is `None`. | `BettingProsOddsProvider.get_odds`, `BettingProsOddsProvider.get_odds_by_book` | — |
| `_rows` | Return one row per book for a market's sides. | `BettingProsOddsProvider.get_odds_by_book`, `BettingProsOddsProvider.get_prop_odds_by_book` | `_book_line`, `_book_name`, `_books_on`, `_fill`, `_stamp`, `convert_values.to_float` |
| `_Game` (class) | What the MLB schedule says about one game. | `BettingProsOddsProvider.__init__`, `BettingProsOddsProvider._match_by_start`, `BettingProsOddsProvider._resolve_game`, `_match_game_two`, `_parse_game`, `_same_team_events`; 3 test files | — |
| `_parse_utc` | Parse a UTC timestamp from either source as a naive datetime, or return `None`. | `BettingProsOddsProvider._guard_fields`, `BettingProsOddsProvider._match_by_start`, `_match_game_two`, `_parse_game`, `_stamp` | — |
| `_normalize_name` | Return the name key: lower case, no accents or punctuation, single spaces. | `BettingProsOddsProvider._find_player_offer`, `BettingProsOddsProvider._resolve_player_name`, `_same_team_events`; 1 test file | — |
| `_parse_game` | One game's facts from its `schedule?gamePk=` answer. | `BettingProsOddsProvider._resolve_game`; 1 test file | `_Game`, `_parse_utc`, `schedule.is_postponed`, `schedule.played_index`, `schedule.schedule_entries` |
| `_same_team_events` | The slate's events between the game's two teams, with the same home team. | `BettingProsOddsProvider._find_event`, `BettingProsOddsProvider._match_by_start` | `_Game`, `_normalize_name` |
| `_match_game_two` | The vendor event of game 2 of a straight double-header with no listed start. | `BettingProsOddsProvider._match_by_start` | `_Game`, `_parse_utc` |
| `_describe_error` | The error for a log line, with the URL's query and the API key taken out. | `BettingProsOddsProvider._http_get_json` | `client.log_target` |
| `BettingProsOddsProvider` (class) | The BettingPros odds provider. | `historical_loader._load_game`, `historical_loader.run`, `follow_games.LiveIngestionPipeline.__init__`, `follow_games.LiveIngestionPipeline._odds_provider`; 11 test files | — |
| `BettingProsOddsProvider.__init__` | *(no docstring)* | Python calls it | `_Game` |
| `BettingProsOddsProvider._http_get_json` | GET `url` and decode its JSON body. | `BettingProsOddsProvider._bp_get`, `BettingProsOddsProvider._mlb_get` | `_describe_error`, `client.RetryPolicy`, `client.get_json` |
| `BettingProsOddsProvider._bp_get` | GET a BettingPros v3 endpoint (the network seam stubbed in tests). | `BettingProsOddsProvider._events_for_date`, `BettingProsOddsProvider._fetch_offers_all_pages` | `BettingProsOddsProvider._http_get_json` |
| `BettingProsOddsProvider._mlb_get` | GET an MLB Stats API endpoint (the network seam stubbed in tests). | `BettingProsOddsProvider._resolve_game`, `BettingProsOddsProvider._resolve_player_name` | `BettingProsOddsProvider._http_get_json` |
| `BettingProsOddsProvider._is_fresh` | True while a cache entry stored at `stored_at` is inside the time-to-live. | `BettingProsOddsProvider._events_for_date`, `BettingProsOddsProvider._failed_recently`, `BettingProsOddsProvider._offers`, `BettingProsOddsProvider._store` | — |
| `BettingProsOddsProvider._failed_recently` | True while a failed `kind` lookup of `key` is inside the time-to-live. | `BettingProsOddsProvider._lookup` | `BettingProsOddsProvider._is_fresh` |
| `BettingProsOddsProvider._note_failed_lookup` | Keep a failed lookup for one time-to-live (see :meth:`_failed_recently`). | `BettingProsOddsProvider._lookup` | `BettingProsOddsProvider._store` |
| `BettingProsOddsProvider._store` | Put `payload` in `cache` under `key` after dropping every stale entry. | `BettingProsOddsProvider._events_for_date`, `BettingProsOddsProvider._note_failed_lookup`, `BettingProsOddsProvider._offers`, `run_batch.InMemoryCache.__init__`, `run_batch.InMemoryCache.clear`, `run_batch.InMemoryCache.get`, `run_batch.InMemoryCache.set` | `BettingProsOddsProvider._is_fresh` |
| `BettingProsOddsProvider._lookup` | Return a cached lookup, or run `find` and remember what it gives. | `BettingProsOddsProvider._resolve_event`, `BettingProsOddsProvider._resolve_game`, `BettingProsOddsProvider._resolve_player_name` | `BettingProsOddsProvider._failed_recently`, `BettingProsOddsProvider._note_failed_lookup` |
| `BettingProsOddsProvider._read_then_parse` | Run `read`, then `parse` on its answer; return `None` when either fails. | `BettingProsOddsProvider._find_event`, `BettingProsOddsProvider._resolve_game`, `BettingProsOddsProvider._resolve_player_name` | — |
| `BettingProsOddsProvider.forget_failed_lookups` | Drop every stored failed lookup, so the next call reads again. | `historical_loader._load_game` | — |
| `BettingProsOddsProvider.forget_game` | Drop every cached fact of one game, so the next call reads it again. | `load_current_odds.forget_odds_game` | — |
| `BettingProsOddsProvider._resolve_game` | `game_pk` → what the MLB schedule says about the game, or `None`. | `BettingProsOddsProvider._find_event`, `BettingProsOddsProvider._guard_fields` | `BettingProsOddsProvider._lookup`, `BettingProsOddsProvider._mlb_get`, `BettingProsOddsProvider._read_then_parse`, `_Game`, `_parse_game` |
| `BettingProsOddsProvider._events_for_date` | The BettingPros events of one date, from the per-date cache while fresh. | `BettingProsOddsProvider._find_event`, `BettingProsOddsProvider._match_by_start` | `BettingProsOddsProvider._bp_get`, `BettingProsOddsProvider._is_fresh`, `BettingProsOddsProvider._store` |
| `BettingProsOddsProvider._resolve_event` | `game_pk` → its BettingPros event, or `None`. | `BettingProsOddsProvider.get_odds_by_book`, `BettingProsOddsProvider.get_prop_odds_by_book` | `BettingProsOddsProvider._find_event`, `BettingProsOddsProvider._lookup` |
| `BettingProsOddsProvider._find_event` | Read the game's slate and pick its event; `None` when no event matches. | `BettingProsOddsProvider._resolve_event` | `BettingProsOddsProvider._events_for_date`, `BettingProsOddsProvider._match_by_start`, `BettingProsOddsProvider._read_then_parse`, `BettingProsOddsProvider._resolve_game`, `_same_team_events` |
| `BettingProsOddsProvider._match_by_start` | The vendor event of a game with a known start, or `None`. | `BettingProsOddsProvider._find_event` | `BettingProsOddsProvider._events_for_date`, `_Game`, `_match_game_two`, `_parse_utc`, `_same_team_events` |
| `BettingProsOddsProvider._guard_fields` | Return the game's official date and the three fields the load guard reads. | `BettingProsOddsProvider.get_odds_by_book`, `BettingProsOddsProvider.get_prop_odds_by_book` | `BettingProsOddsProvider._resolve_game`, `_parse_utc` |
| `BettingProsOddsProvider._offers` | Every offer of one (event, market), from the offers cache while fresh. | `BettingProsOddsProvider._f1_selections`, `BettingProsOddsProvider._offers_or_empty` | `BettingProsOddsProvider._fetch_offers_all_pages`, `BettingProsOddsProvider._is_fresh`, `BettingProsOddsProvider._store` |
| `BettingProsOddsProvider._fetch_offers_all_pages` | GET every `/offers` page of one (event, market). | `BettingProsOddsProvider._offers` | `BettingProsOddsProvider._bp_get` |
| `BettingProsOddsProvider._offers_or_empty` | Return the market's offers, or `[]` when the read fails. | `BettingProsOddsProvider._find_player_offer`, `BettingProsOddsProvider._selections`, `BettingProsOddsProvider._team_offer_selections` | `BettingProsOddsProvider._offers` |
| `BettingProsOddsProvider._selections` | Return the selections of the one offer of a game market. | `BettingProsOddsProvider.get_odds_by_book` | `BettingProsOddsProvider._offers_or_empty` |
| `BettingProsOddsProvider._team_offer_selections` | Return the selections of one team's offer in a team-total market. | `BettingProsOddsProvider.get_odds_by_book` | `BettingProsOddsProvider._offers_or_empty` |
| `BettingProsOddsProvider._resolve_player_name` | MLB `player_id` → normalized full name. | `BettingProsOddsProvider.get_prop_odds_by_book` | `BettingProsOddsProvider._lookup`, `BettingProsOddsProvider._mlb_get`, `BettingProsOddsProvider._read_then_parse`, `_normalize_name` |
| `BettingProsOddsProvider._find_player_offer` | Return the prop offer whose participant matches `player_name`, or `None`. | `BettingProsOddsProvider.get_prop_odds_by_book` | `BettingProsOddsProvider._offers_or_empty`, `_normalize_name` |
| `BettingProsOddsProvider._f1_selections` | Return the selections of the first-inning market that matches a first-five market. | `BettingProsOddsProvider._f1_twin_sides` | `BettingProsOddsProvider._offers`, `_FirstInningReadError` |
| `BettingProsOddsProvider._f1_twin_sides` | Return the first-inning selections that match a first-five market's sides. | `BettingProsOddsProvider._f5_exclusions` | `BettingProsOddsProvider._f1_selections` |
| `BettingProsOddsProvider._log_f5_exclusion` | Log a first-five exclusion at INFO, once per event, market and book. | `BettingProsOddsProvider._f5_exclusions` | — |
| `BettingProsOddsProvider._f5_exclusions` | Return the books whose first-five entry is really a first-inning bet. | `BettingProsOddsProvider.get_odds_by_book` | `BettingProsOddsProvider._f1_twin_sides`, `BettingProsOddsProvider._log_f5_exclusion`, `_book_line`, `_book_name`, `_books_on`, `_same_line`, `f5_excluded_books` |
| `BettingProsOddsProvider.get_odds_by_book` | Return one row per book for one game market and line type. | `BettingProsOddsProvider.get_odds`, `load_odds_to_db.game_offers` | `BettingProsOddsProvider._f5_exclusions`, `BettingProsOddsProvider._guard_fields`, `BettingProsOddsProvider._resolve_event`, `BettingProsOddsProvider._selections`, `BettingProsOddsProvider._team_offer_selections`, `_FirstInningReadError`, `_base_game_row`, `_check_line_type`, +2 more |
| `BettingProsOddsProvider.get_odds` | The graded book's row of one game market: the row the live service broadcasts. | `load_current_odds.fetch_broadcast_odds` | `BettingProsOddsProvider.get_odds_by_book`, `_base_game_row` |
| `BettingProsOddsProvider.get_prop_odds_by_book` | Return one row per book for one player's prop market. | `load_odds_to_db.prop_offers` | `BettingProsOddsProvider._find_player_offer`, `BettingProsOddsProvider._guard_fields`, `BettingProsOddsProvider._resolve_event`, `BettingProsOddsProvider._resolve_player_name`, `_check_line_type`, `_rows`, `_sides`, `prop_excluded_books` |

## `betting/validate_odds.py`

[Source](../../../betting/validate_odds.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `Refusal` (class) | Why the load guard refused a row. | `RefusalTally.record`, `_check_moneyline`, `_check_postponement`, `_check_runline`, `_check_stamp`, `_check_total`, `_check_zero_price`, `check_row`; 1 test file | — |
| `has_price` | True when a game or prop row carries at least one price or line. | `check_row`, `load_odds_to_db._fetch_offer`; 1 test file | — |
| `_check_zero_price` | Refuse a row with a price of 0. | `check_row` | `Refusal` |
| `_check_runline` | *(no docstring)* | `check_row` | `Refusal`, `pricing.implied_prob_from_american` |
| `_check_total` | Check a total, a yes / no market or a prop (`market` is `None` for a prop). | `check_row` | `Refusal` |
| `_check_moneyline` | Check a moneyline: the two team prices, and the tie price when the row has one. | `check_row` | `Refusal`, `pricing.implied_prob_from_american` |
| `_check_stamp` | *(no docstring)* | `check_row` | `Refusal`, `convert_values.to_utc` |
| `_check_postponement` | Refuse a made-up game's row stamped before the game it prices was made up. | `check_row` | `Refusal`, `convert_values.to_utc` |
| `check_row` | The load guard's verdict on one row: a :class:`Refusal`, or `None` to keep it. | `betting_stored_odds._stored_rows_by_market`, `load_odds_to_db.closing_candidates`, `load_odds_to_db.keep_rows`; 5 test files | `Refusal`, `_check_moneyline`, `_check_postponement`, `_check_runline`, `_check_stamp`, `_check_total`, `_check_zero_price`, `has_price` |
| `RefusalTally` (class) | The load guard's verdicts in one run. | `historical_loader._load_game`, `historical_loader.run`, `load_current_odds.load_game_odds`, `load_current_odds.load_prop_odds`, `load_odds_to_db.keep_rows`, `load_odds_to_db.write_offers`, `follow_games.LiveIngestionPipeline.__init__`, `follow_games.LiveIngestionPipeline._refusal_tally`; 6 test files | — |
| `RefusalTally.__init__` | *(no docstring)* | Python calls it | — |
| `RefusalTally.record` | Count one checked row, and its refusal when the guard refused it. | `load_odds_to_db.keep_rows` | `Refusal` |
| `RefusalTally.refused` | The number of rows the guard refused. | `RefusalTally.refused_share`, `RefusalTally.summary`, `RefusalTally.warn_if_share_above`, `historical_loader.run` | — |
| `RefusalTally.refused_share` | The refused share of the checked rows (0 when the guard checked none). | `RefusalTally.summary`, `RefusalTally.warn_if_share_above` | `RefusalTally.refused` |
| `RefusalTally.summary` | A multi-line summary: the total, then by rule, then market, then book. | by name: `sim_jobs.SimJobRegistry._play`, `betting._summary_and_winprob`, `game._store_history_run`, `game.simulate_game_endpoint`, `game.simulate_with_override_endpoint`, `historical_loader.run`, `run_fit.main` | `RefusalTally.refused`, `RefusalTally.refused_share` |
| `RefusalTally.warn_if_share_above` | Log a warning when the refused share passes `share`. | `historical_loader.run` | `RefusalTally.refused`, `RefusalTally.refused_share` |

## `betting/load_odds_to_db.py`

[Source](../../../betting/load_odds_to_db.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_fetch_offer` | The one offer that `fetch` reads, or none when no row has a price. | `game_offers`, `prop_offers` | `validate_odds.has_price` |
| `game_offers` | Every book's priced rows of each game market, one offer per market. | `historical_loader._load_game`, `load_current_odds.load_game_odds`; 5 test files | `_fetch_offer`, `fetch_odds.BettingProsOddsProvider.get_odds_by_book` |
| `prop_offers` | Every book's priced rows of each player's prop markets, one offer per market. | `historical_loader._load_game`, `load_current_odds.load_prop_odds`; 5 test files | `_fetch_offer`, `fetch_odds.BettingProsOddsProvider.get_prop_odds_by_book` |
| `keep_rows` | The rows of one offer that the load guard keeps. | `write_offers`; 1 test file | `validate_odds.RefusalTally`, `validate_odds.RefusalTally.record`, `validate_odds.check_row` |
| `write_offers` | Check each offer's rows and write the kept rows, one `executemany` per offer. | `historical_loader._load_game`, `load_current_odds.load_game_odds`, `load_current_odds.load_prop_odds`; 3 test files | `insert_odds_rows`, `keep_rows`, `validate_odds.RefusalTally` |
| `_insert_sql` | The insert of one odds table. | `load_odds_to_db` (module level) | — |
| `insert_odds_rows` | Insert one offer's rows in one `executemany`; `conn` is an asyncpg pool or connection. | `write_offers`; 3 test files | `hash_odds`, `convert_values.to_utc` |
| `hash_odds` | The fingerprint of one quote (SHA-256): the same quote always gives the same hash. | `closing_candidates`, `insert_odds_rows`; 9 test files | — |
| `_closing_read_sql` | One pre-pitch row per `key`: its closing row when it has one, else its latest current row. | `load_odds_to_db` (module level) | — |
| `_closing_update_sql` | Promote the rows `$1` with the new hashes `$2`. | `load_odds_to_db` (module level) | — |
| `closing_candidates` | The (row id, new hash) of every row to promote, from the promotion's read. | `promote_closing_rows`; 1 test file | `hash_odds`, `validate_odds.check_row` |
| `promote_closing_rows` | Promote one game's closing rows; returns how many. | `follow_games.LiveIngestionPipeline._mark_closing_rows`; 3 test files | `closing_candidates` |

## `betting/find_prop_roles.py`

[Source](../../../betting/find_prop_roles.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_add_role` | Give a player a role; a second, different role makes it `both`. | `prop_roles_from_game_state`, `prop_roles_from_lineup`, `prop_roles_from_schedule` | — |
| `_hitter_role` | The role of a player in a batting order: `batter`, or `both` when he may also pitch. | `prop_roles_from_game_state`, `prop_roles_from_schedule` | — |
| `prop_roles_from_schedule` | player_id → role for a game that has not started, from its schedule entry. | `follow_games.LiveIngestionPipeline._persist_pregame_odds`; 1 test file | `_add_role`, `_hitter_role` |
| `prop_roles_from_game_state` | player_id → role for a live game: the pitcher on the mound and both lineups. | `follow_games.LiveIngestionPipeline._persist_prop_odds_cycle`; 3 test files | `_add_role`, `_hitter_role` |
| `prop_roles_from_lineup` | player_id → role for a finished game, from `raw.game_lineups`. | `historical_loader._load_game`; 1 test file | `_add_role` |

## `betting/load_current_odds.py`

[Source](../../../betting/load_current_odds.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `jsonable_odds` | An odds row made safe for `json.dumps`. | `follow_games.LiveIngestionPipeline._refresh_game_state`; 1 test file | — |
| `odds_facts_may_be_stale` | True when the odds provider's cached facts of a schedule entry's game may be old. | `follow_games.LiveIngestionPipeline._sync_live_games`; 1 test file | `schedule.is_postponed`, `schedule.was_moved` |
| `scheduled_start_of` | A schedule entry's scheduled start as an aware UTC datetime. | `follow_games.LiveIngestionPipeline._mark_closing_rows`, `follow_games.pregame_odds_cadence_s` | `convert_values.to_utc` |
| `forget_odds_game` | Make the provider read one game's schedule and event again. | `follow_games.LiveIngestionPipeline._sync_live_games`; 1 test file | `fetch_odds.BettingProsOddsProvider.forget_game` |
| `fetch_broadcast_odds` | The one row the live refresh sends to the browser: the graded book's moneyline. | `follow_games.LiveIngestionPipeline._refresh_game_state` | `fetch_odds.BettingProsOddsProvider.get_odds` |
| `load_game_odds` | Load every book's row of every game market of one game, now. | `follow_games.LiveIngestionPipeline._persist_game_odds_cycle` | `load_odds_to_db.game_offers`, `load_odds_to_db.write_offers`, `validate_odds.RefusalTally` |
| `load_prop_odds` | Load every book's rows of each player's prop markets of one game, now. | `follow_games.LiveIngestionPipeline._persist_prop_roles_cycle` | `load_odds_to_db.prop_offers`, `load_odds_to_db.write_offers`, `validate_odds.RefusalTally` |

## `betting/historical_loader.py`

[Source](../../../betting/historical_loader.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_book` | The book that `--book` names; an unknown name is a usage error. | `parse_args` | `markets.resolve_book` |
| `_retries` | `--retries`: a whole number, 0 or more. | `parse_args` | — |
| `_seconds` | `--retry-wait`: a positive number of seconds. | `parse_args` | — |
| `parse_args` | *(no docstring)* | `main`; 4 test files | `_book`, `_retries`, `_seconds` |
| `_missing_odds_sql` | The condition that keeps only the games missing odds; adds its values to `params`. | `_find_games` | — |
| `_find_games` | The game_pk of each Final game this run loads, in order. | `run`; 2 test files | `_join`, `_missing_odds_sql` |
| `read_done_file` | The games a `--done-file` lists, one game_pk per line; empty when it does not exist. | `run`; 2 test files | — |
| `append_done` | Add one complete game to the `--done-file`, forced to disk before the next game. | `run`; 1 test file | — |
| `_load_game` | Load one game; returns its game rows, its prop rows and what failed (`""` = complete). | `run` | `fetch_odds.BettingProsOddsProvider`, `fetch_odds.BettingProsOddsProvider.forget_failed_lookups`, `find_prop_roles.prop_roles_from_lineup`, `load_odds_to_db.game_offers`, `load_odds_to_db.prop_offers`, `load_odds_to_db.write_offers`, `validate_odds.RefusalTally` |
| `_join` | *(no docstring)* | `_find_games`, `run` | — |
| `run` | Load the games `args` picks and report; returns the exit code. | `main`; 2 test files | `_find_games`, `_join`, `_load_game`, `append_done`, `read_done_file`, `fetch_odds.BettingProsOddsProvider`, `markets.book_display_name`, `validate_odds.RefusalTally`, +3 more |
| `main` | *(no docstring)* | `historical_loader` (module level) | `parse_args`, `run` |

## `betting/pricing.py`

[Source](../../../betting/pricing.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `american_to_decimal` | Convert American odds to decimal odds: `+150` -&gt; 2.50, `-110` -&gt; 1.909. | `expected_value`, `stake_fraction`, `betting_stored_odds._stored_market`, `hypothetical_return.score_hypothetical_return`, `pricing.best_bettable_price`; 2 test files | — |
| `implied_prob_from_american` | The implied probability of one price, with the vig still in it. | `devig`, `devig_one_sided`, `reference_margin_from_prices`, `fetch_odds._same_line`, `validate_odds._check_moneyline`, `validate_odds._check_runline`, `market_skill._implied`, `pricing._implied`; 8 test files | — |
| `prob_to_american` | The fair American price of a probability: the price with no vig. | `edge_report`, `grading.score_run_line_market`; 2 test files | — |
| `devig` | The no-vig probabilities of a market's sides, in the order given. | `_two_way`, `three_way_edge_report`, `betting_pricing._price_segment_market`, `grading.score_run_line_market`, `grading.score_segment_market_accuracy`; 5 test files | `implied_prob_from_american` |
| `devig_one_sided` | The no-vig probability of a bet with no opposite side. | `betting_pricing._price_run_line`, `grading.score_run_line_market`; 1 test file | `implied_prob_from_american` |
| `expected_value` | The EV per unit staked at the offered price, if `p_sim` is the truth. | `edge_report`, `stake_fraction`, `betting_pricing._at_offered_price`, `hypothetical_return.score_hypothetical_return`; 4 test files | `american_to_decimal` |
| `MarketSide` (class) | The side of a market. | `BetSignal`, `EdgeReport`, `_two_way`, `edge_report`, `moneyline_edge_report`, `prop_edge_report`, `run_line_bet_cover_prob`, `run_line_edge_report`, +12 more; 8 test files | — |
| `OddsQuote` (class) | The prices of a two-way market, from the caller's point of view. | `_two_way`, `moneyline_edge_report`, `prop_edge_report`, `run_line_edge_report`, `samples_over_under_edge_report`, `betting_pricing._build_edge_reports`, `betting_pricing._price_run_line`, `betting_pricing._price_segment_market`, +3 more; 6 test files | — |
| `EdgeReport` (class) | The edge and the EV of one side of one market. | `BetSignal`, `_passes_gate`, `_two_way`, `bet_signals_from_edges`, `edge_report`, `moneyline_edge_report`, `prop_edge_report`, `run_line_edge_report`, +9 more; 1 test file | `MarketSide` |
| `EdgeReport.positive_edge` | True when the edge is above zero. | `_passes_gate`, `markets.EdgeReportModel.from_dataclass` | — |
| `edge_report` | Build a report from the simulator's probability and the market's no-vig one. | `_two_way`, `three_way_edge_report`, `betting_pricing._price_run_line`, `betting_pricing._price_segment_market`; 3 test files | `EdgeReport`, `MarketSide`, `expected_value`, `prob_to_american` |
| `_two_way` | Build a report for a two-way market: de-vig the quote, then call :func:`edge_report`. | `moneyline_edge_report`, `prop_edge_report`, `run_line_edge_report`, `samples_over_under_edge_report` | `EdgeReport`, `MarketSide`, `OddsQuote`, `devig`, `edge_report` |
| `moneyline_edge_report` | The report of a moneyline side, from the simulator's win probability. | `betting_pricing._build_edge_reports`, `grading.score_game_accuracy`; 3 test files | `EdgeReport`, `MarketSide`, `OddsQuote`, `_two_way`, `win_probability.WinProbability` |
| `prop_edge_report` | The report of a player prop side, from the player's prop distribution. | `game.get_player_prop_edge`, `grading.score_prop_accuracy`; 2 test files | `EdgeReport`, `MarketSide`, `OddsQuote`, `_two_way`, `box_score.BoxScore.line`, `prop_distributions.PropDistribution`, `prop_distributions.PropDistribution.p_over`, `prop_distributions.PropDistribution.p_under` |
| `samples_over_under_edge_report` | The report of an over / under side, from one sample per simulated game. | `betting_pricing._build_edge_reports`, `betting_pricing._price_segment_market`, `grading.score_game_accuracy`; 2 test files | `EdgeReport`, `MarketSide`, `OddsQuote`, `_two_way`, `box_score.BoxScore.line` |
| `three_way_edge_report` | The report of one side of a market with a tie (the first-inning and first-five moneylines). | `betting_pricing._price_segment_market`; 1 test file | `EdgeReport`, `MarketSide`, `devig`, `edge_report` |
| `_as_margin_array` | The per-game margin `home - away` as a float array. | `spread_cover_prob` | `summarize_runs.GameSimSummary` |
| `spread_cover_prob` | The simulator's cover probability of a run-line side. | `run_line_bet_cover_prob`, `run_line_edge_report`; 3 test files | `MarketSide`, `_as_margin_array`, `summarize_runs.GameSimSummary` |
| `run_line_bet_cover_prob` | The cover probability of one run-line bet at its OWN spread. | `betting_pricing._price_run_line`, `grading.score_game_accuracy`; 1 test file | `MarketSide`, `spread_cover_prob`, `summarize_runs.GameSimSummary` |
| `run_line_edge_report` | The report of one side of a run-line PAIR. | `betting_pricing._price_run_line`; 2 test files | `EdgeReport`, `MarketSide`, `OddsQuote`, `_two_way`, `spread_cover_prob`, `box_score.BoxScore.line`, `summarize_runs.GameSimSummary` |
| `run_line_is_pair` | True when the two spreads are the two sides of one bet (away = -home). | `betting_pricing._price_run_line`, `grading.score_run_line_market`; 2 test files | — |
| `reference_margin_from_prices` | The margin and the name of the first usable reference market. | `betting_pricing._unstored_reference_margin`, `betting_stored_odds._stored_reference_margin`, `pricing.reference_margin`; 1 test file | `implied_prob_from_american` |
| `BetSignalConfig` (class) | The gate and the stake settings. | `pricing` (module level), `_passes_gate`, `bet_signals_from_edges`, `stake_fraction`, `betting.get_game_signals`; 1 test file | — |
| `BetSignalConfig.__post_init__` | *(no docstring)* | Python calls it | — |
| `stake_fraction` | The recommended stake for a report, as a fraction of the bankroll. | `bet_signals_from_edges`; 1 test file | `BetSignalConfig`, `EdgeReport`, `american_to_decimal`, `expected_value` |
| `BetSignal` (class) | One side that passed the gate, with its stake and its rank. | `bet_signals_from_edges`; 1 test file | `EdgeReport`, `MarketSide` |
| `_passes_gate` | True when the edge is above zero and at least `min_edge`, and the EV is above `min_ev`. | `bet_signals_from_edges` | `BetSignalConfig`, `EdgeReport`, `EdgeReport.positive_edge` |
| `bet_signals_from_edges` | Gate, stake and rank the reports. | `betting.get_game_signals`; 1 test file | `BetSignal`, `BetSignalConfig`, `EdgeReport`, `_passes_gate`, `stake_fraction`, `box_score.BoxScore.line` |
