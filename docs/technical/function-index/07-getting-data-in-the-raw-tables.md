# Function index: 7. Getting data in: the raw tables

`scripts/docs_function_index.py` writes this page. Do not edit it by hand. [The index's first page](README.md) says how to read it. The [review path](../code-review-path.md#stage-7) says what this stage is.

## `db/statcast_codes.py`

[Source](../../../db/statcast_codes.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `sql_list` | Render strings as a SQL `IN` list: `('a', 'b')`. | `sql_batter_retired`, `sql_called_strike`, `sql_cs_out`, `sql_event_outs`, `sql_fielding_out`, `sql_hidden_runner_out`, `sql_in_play`, `sql_savant_whiff`, +4 more; 1 test file | — |
| `sql_in_play` | Ball-in-play row filter. | `ai_assistant` (module level), `analytics` (module level), `sql` (module level); 2 test files | `sql_list` |
| `sql_swing` | Swing row filter: the bat left the shoulder. | `ai_assistant` (module level), `analytics` (module level), `sql` (module level); 1 test file | `sql_list` |
| `sql_savant_whiff` | Savant's whiff row filter: a swing and a miss, or a foul tip. | `sql_csw`, `ai_assistant` (module level), `analytics` (module level); 1 test file | `sql_list` |
| `sql_called_strike` | Called-strike row filter: the umpire called a strike on a taken pitch. | `sql_csw`, `ai_assistant` (module level), `analytics` (module level); 1 test file | `sql_list` |
| `sql_csw` | CSW row filter: a called strike or a Savant whiff. | `analytics` (module level); 1 test file | `sql_called_strike`, `sql_savant_whiff` |
| `_outs_groups` | The events that record an out, grouped by out count, in ascending order. | `sql_event_outs` | — |
| `sql_event_outs` | CASE expression: the outs recorded by `events` alone (0 on NULL). | `sql_play_outs`; 1 test file | `_outs_groups`, `sql_list` |
| `sql_hidden_runner_out` | The hidden runner out (0 or 1). | `sql_play_outs` | `sql_list` |
| `sql_play_outs` | Outs recorded on the play: the events term + the hidden runner out. | `sql_outs_recorded`, `build_batted_ball_pool.build_outcome_pool`; 1 test file | `sql_event_outs`, `sql_hidden_runner_out` |
| `sql_cs_out` | A mid-plate-appearance caught stealing on this pitch (0 or 1). | `sql_outs_recorded`; 1 test file | `sql_list` |
| `sql_outs_recorded` | The total outs recorded on this row: the play outs + the caught-stealing outs. | `sql` (module level), `boxscore_audit.pitch_rows_sql`; 1 test file | `sql_cs_out`, `sql_play_outs` |
| `sql_runner_dest` | CASE expression: the destination of the pre-pitch runner on `base`. | `build_batted_ball_pool.build_outcome_pool`; 1 test file | — |
| `sql_batter_dest` | CASE expression: the batter-runner's destination (0 = out). | `build_batted_ball_pool.build_outcome_pool`; 1 test file | — |
| `sql_fielding_out` | Boolean: the play recorded at least one out (question 1). | `sql` (module level); 1 test file | `sql_list` |
| `sql_batter_retired` | Boolean: the batter was retired (question 2). | `sql` (module level); 1 test file | `sql_list` |
| `sql_steal_attempt` | Boolean: a steal of `base` was attempted on this pitch row. | `sql_any_steal_attempt`, `build_steal_opportunity_pool.build_steal_opportunity_pool`, `build_stolen_base_pool.build_stolen_base_pool`, `build_manager_profiles.compute_manager_profiles`, `build_running_game_profiles.build_baserunner_steal_metrics`, `build_running_game_profiles.build_pitcher_steal_metrics`, `build_running_game_profiles.compute_baserunner_profiles`, `score_catcher_pitches.compute_catcher_throwing`; 1 test file | — |
| `sql_any_steal_attempt` | Boolean: a steal of second, third or home was attempted on this pitch row. | `score_catcher_pitches.compute_catcher_throwing`; 1 test file | `sql_steal_attempt` |
| `sql_steal_success` | Boolean: an attempted steal of `base` succeeded on this pitch row. | `build_steal_opportunity_pool.build_steal_opportunity_pool`, `build_stolen_base_pool.build_stolen_base_pool`, `build_running_game_profiles.build_baserunner_steal_metrics`, `build_running_game_profiles.build_pitcher_steal_metrics`, `build_running_game_profiles.compute_baserunner_profiles`, `score_catcher_pitches.compute_catcher_throwing`, `boxscore_audit.pitch_rows_sql`; 1 test file | — |
| `play_outs` | Outs recorded on the play (question 1). | `fit_play_models.compute_infield_oaa`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |
| `batter_retired` | True when the batter did not reach base (question 2). | `fit_play_models.compute_outfield_catch_probability`, `score_fielder_plays.compute_dp_metrics`; 1 test file | — |

## `ingest/mlb/client.py`

[Source](../../../ingest/mlb/client.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `game_feed_url` | The address of one game's live feed. | `fetch_game.fetch_feed`, `load_posted_lineups._load_live_lineup`, `load_posted_lineups._load_preview_lineup`, `follow_games.LiveIngestionPipeline._fetch_feed`; 1 test file | — |
| `RetryPolicy` (class) | How a read retries a transient failure. | `client` (module level), `get`, `fetch_odds.BettingProsOddsProvider._http_get_json`, `backfill_box_scores._mlb_get`, `fetch_game` (module level), `load_fence_distances.fetch_venue_dimensions`, `fetch_savant` (module level); 2 test files | — |
| `RetryPolicy.wait_s` | The wait in seconds before retry `retry` (1, 2, ...) after `exc`. | `get`, `duckdb_bundle_backup.run_backup` | `retry_after_s` |
| `is_transient` | True when a failed read may succeed on a later attempt. | `get`, `load_bullpen_availability.load_availability`, `load_nightly.load_parts`; 1 test file | — |
| `retry_after_s` | The numeric `Retry-After` of a 429 or 503, in seconds, or None. | `RetryPolicy.wait_s` | — |
| `log_target` | The host and path of a URL, for a log line: no query string, no user part. | `get`, `fetch_odds._describe_error` | — |
| `Response` (class) | A successful response: the status, the headers, the decoded body and the URL. | `get`, `fetch_game._http_get`; 1 test file | — |
| `Response.json` | The body parsed as JSON. | by name: `LeagueFeed.get_json`, `get_json`, `fetch_game._get_json`, `copy_offsite.main`, `duckdb_bundle_backup.main` | — |
| `_decode_body` | Decode a body with its declared charset, else UTF-8. | `get`; 1 test file | — |
| `get` | GET `url` and return the response. | `get_json`, `fetch_game._http_get`, `fetch_savant.fetch_csv`; 1 test file | `Response`, `RetryPolicy`, `RetryPolicy.wait_s`, `_decode_body`, `is_transient`, `log_target` |
| `get_json` | GET `url` and parse its body as JSON. | `fetch_odds.BettingProsOddsProvider._http_get_json`, `fetch_rosters._mlb_get`, `backfill_box_scores._mlb_get`, `load_fence_distances.fetch_venue_dimensions`; 1 test file | `get` |
| `LeagueFeed` (class) | The async reader: GETs over one lazy `aiohttp` session. | `main.lifespan`, `fill_missing_venues._fetch_venue_id`, `fill_missing_venues.fill_missing_venues`, `follow_games.LiveIngestionPipeline.__init__`, `follow_games.LiveIngestionPipeline.start`; 1 test file | — |
| `LeagueFeed.__init__` | `timeout_s` defaults to `SLATE_FEED_TIMEOUT_S` (5 seconds when unset or bad). | Python calls it | — |
| `LeagueFeed.get_json` | GET `url` and parse its JSON body. | by name: `LeagueFeed.game_feed_payload`, `LeagueFeed.schedule_payload`, `similarity.get_pitcher_similarity_distribution`, `fill_missing_venues._fetch_venue_id`, `follow_games.LiveIngestionPipeline._fetch_feed`, `follow_games.LiveIngestionPipeline._league_json`, `follow_games.LiveIngestionPipeline._sync_live_games` | — |
| `LeagueFeed.schedule_payload` | The raw schedule response for `start..end`. | `slate._slate_schedule_payload` | `schedule.schedule_params` |
| `LeagueFeed.game_feed_payload` | The raw live feed of one game. | `game_feed._league_game_payload` | — |
| `LeagueFeed.close` | Close the session, if one is open. | by name: `get`, `auth.authenticate_websocket`, `bundle_watch.duckdb_writer_free`, `startup.close_resources`, `startup.open_read_only_pool`, `game._replay_call`, `historical_loader.run`, `build_bundle._build`, +77 more | — |

## `ingest/mlb/schedule.py`

[Source](../../../ingest/mlb/schedule.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `SchedulePlayer` (class) | One player named by the schedule: a probable pitcher or a lineup slot. | `ScheduleTeam`, `_player` | — |
| `ScheduleTeam` (class) | One side of a scheduled game. | `ScheduleGame`, `_team` | `SchedulePlayer` |
| `ScheduleGame` (class) | One game of the schedule, as the slate needs it. | `card_state`, `parse_game`, `parse_schedule`; 1 test file | `ScheduleTeam` |
| `ScheduleGame.lineups_posted` | True when the schedule carries both sides' batting orders. | `load_posted_lineups._load_preview_lineup` | — |
| `_date` | The calendar date of an ISO date or date-time string, else None. | `parse_game` | — |
| `_datetime` | *(no docstring)* | `parse_game` | — |
| `_player` | *(no docstring)* | `_team` | `SchedulePlayer`, `convert_values.int_or_none` |
| `_team` | *(no docstring)* | `parse_game` | `ScheduleTeam`, `_player`, `convert_values.int_or_none` |
| `parse_game` | Parse one schedule entry into a :class:`ScheduleGame`. | `parse_schedule`, `write_parent_rows.write_schedule_fields`, `load_posted_lineups._load_live_lineup`, `load_posted_lineups._load_preview_lineup` | `ScheduleGame`, `_date`, `_datetime`, `_team`, `convert_values.int_or_none` |
| `parse_schedule` | Every game of a schedule response, in the response's order. | `slate._schedule_game_for`, `slate.get_games_on_date`; 1 test file | `ScheduleGame`, `parse_game` |
| `card_state_of` | The card state of the league's three status fields. | `card_state`, `game_feed.feed_state` | — |
| `card_state` | The card state of a schedule game: scheduled, live, final or postponed. | `slate._schedule_card`, `slate.get_game_status_card`, `load_posted_lineups._load_live_lineup`, `load_posted_lineups._load_preview_lineup`; 1 test file | `ScheduleGame`, `card_state_of` |
| `card_state_from_raw` | The card state of a stored `raw.games.status` value, for a failed schedule read. | `slate._slate_from_db`; 1 test file | — |
| `schedule_params` | The query parameters of one schedule request. | `client.LeagueFeed.schedule_payload`, `follow_games.LiveIngestionPipeline._sync_live_games`; 1 test file | — |
| `is_postponed` | True when a schedule entry is a postponed game. | `game_facts_may_be_stale`, `played_index`, `fetch_odds._parse_game`; 2 test files | — |
| `was_moved` | True when the league moved this entry's game to a later entry. | `game_facts_may_be_stale`, `find_missing_games.final_games`, `follow_games.LiveIngestionPipeline._sync_live_games`; 1 test file | — |
| `game_facts_may_be_stale` | True when facts read earlier about this entry's game may be old. | `follow_games.LiveIngestionPipeline._forget_moved_game` | `is_postponed`, `was_moved` |
| `schedule_entries` | Every `(date, game)` entry of one schedule answer, in order. | `fetch_odds._parse_game`, `fetch_rosters._resolve_game_meta` | — |
| `played_index` | The index of the PLAYED entry of one game's schedule entries. | `fetch_odds._parse_game`, `fetch_rosters._resolve_game_meta` | `is_postponed` |

## `ingest/mlb/game_feed.py`

[Source](../../../ingest/mlb/game_feed.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `feed_state` | The card state of a feed's `gameData.status`, by the schedule's mapper. | `parse_game_feed`, `game_feed._league_game_payload`, `game_feed.get_real_plays` | `schedule.card_state_of` |
| `_person` | *(no docstring)* | `_live`, `parse_game_feed` | `convert_values.int_or_none` |
| `starting_position` | The position a player held when he entered the game. | `_batter_row`, `_lineup_side`, `_roster`, `parse_game_details.build_starting_lineup_rows`; 1 test file | — |
| `_linescore` | *(no docstring)* | `parse_game_feed` | `convert_values.int_or_none` |
| `_batter_row` | *(no docstring)* | `_box_side` | `starting_position`, `convert_values.int_or_none` |
| `_pitcher_row` | *(no docstring)* | `_box_side` | `convert_values.int_or_none` |
| `_box_side` | *(no docstring)* | `parse_game_feed` | `_batter_row`, `_pitcher_row` |
| `_lineup_side` | *(no docstring)* | `parse_game_feed` | `starting_position`, `convert_values.int_or_none` |
| `_last_play` | The description of the newest completed play. | `_live` | — |
| `_live` | *(no docstring)* | `parse_game_feed` | `_last_play`, `_person`, `convert_values.int_or_none` |
| `parse_game_feed` | The slate card's detail of one feed, as a JSON-ready dict. | `betting._actual_result`, `game_feed.get_game_feed`, `game_runs.get_what_if`; 1 test file | `_box_side`, `_linescore`, `_lineup_side`, `_live`, `_person`, `feed_state`, `convert_values.int_or_none` |
| `batter_finished` | True when the batter's plate appearance ended on this play, by its event alone. | `finished_flags` | — |
| `finished_flags` | Per play, whether the batter's plate appearance ended on it. | `parse_plays`, `state_at_pa` | `_pid`, `batter_finished` |
| `_pid` | *(no docstring)* | `_defense_of`, `_roster`, `finished_flags`, `parse_plays`, `state_at_pa` | `convert_values.int_or_none` |
| `_side_of` | *(no docstring)* | `state_at_pa` | — |
| `_names` | *(no docstring)* | `parse_plays`, `state_at_pa` | — |
| `parse_plays` | The real game's plate appearances, in order, and a name map. | `game_feed.get_real_plays`; 1 test file | `_names`, `_pid`, `finished_flags`, `convert_values.int_or_none` |
| `_roster` | *(no docstring)* | `state_at_pa` | `_pid`, `starting_position`, `convert_values.int_or_none` |
| `_hands` | *(no docstring)* | `state_at_pa` | `convert_values.int_or_none` |
| `_defense_of` | *(no docstring)* | `state_at_pa` | `_pid` |
| `PlateAppearanceNotFound` (class) | The game has no plate appearance with that index (or it has not begun). | `state_at_pa`, `game_feed._start_state`, `game_runs.get_what_if`; 1 test file | — |
| `state_at_pa` | The game state at the start of plate appearance `at_bat`; `None` means first pitch. | `game_feed._start_state`, `game_runs.get_what_if`; 1 test file | `PlateAppearanceNotFound`, `_defense_of`, `_hands`, `_names`, `_pid`, `_roster`, `_side_of`, `finished_flags`, +1 more |

## `ingest/games/load_games.py`

[Source](../../../ingest/games/load_games.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fetch_and_parse_game` | Read one game and parse it; return `(pitch_rows, game_dict)`. | `_load_game`; 4 test files | `fetch_game.fetch_game`, `parse_pitches.parse_pitches` |
| `load_game` | Fetch and load one game; return the counts of rows inserted, skipped and flagged. | `_dispatch_game`; 2 test files | `_load_game`, `connection.Connections` |
| `reload_game` | Re-fetch a game and REPLACE its stored `raw.pitches` rows; return the counts. | `_dispatch_game`, `repair_games.main`; 1 test file | `_load_game`, `connection.Connections` |
| `_load_game` | The shared body of :func:`load_game` and :func:`reload_game`. | `load_game`, `reload_game` | `fetch_and_parse_game`, `connection.Connections`, `write_game_rows.process_and_insert`, `write_parent_rows.ensure_prerequisites` |
| `load_date_range` | Load every Final game between two dates, inclusive; return the summary counts. | 4 test files | `_load_schedule_dates`, `connection.Connections`, `find_missing_games.window_schedules`, `record_outcome.FailureStreak`, `record_outcome.empty_summary`, `record_outcome.log_summary` |
| `refresh_seasons` | Load every Final game of the seasons from `start_year` to `end_year`. | `main`; 4 test files | `_load_schedule_dates`, `connection.Connections`, `find_missing_games.given_up_games`, `find_missing_games.season_schedule`, `record_outcome.FailureStreak`, `record_outcome.empty_summary`, `record_outcome.log_summary` |
| `_load_schedule_dates` | Send every Final game of the schedule's dates to :func:`_dispatch_game`. | `load_date_range`, `refresh_seasons` | `_dispatch_game`, `connection.Connections`, `find_missing_games.final_games`, `record_outcome.FailureStreak`, `record_outcome.record_pending_failures` |
| `_dispatch_game` | Load or reload one scheduled game, and add its outcome to `summary`. | `_load_schedule_dates`; 1 test file | `load_game`, `reload_game`, `connection.Connections`, `find_missing_games.game_already_loaded`, `record_outcome.FailureStreak`, `record_outcome.record_pending_failures` |
| `main` | Load every missing Final game of the seasons; return 1 when a game failed. | `load_games` (module level); 1 test file | `refresh_seasons`, `command_log.set_up_command_log`, `connection.close_connections`, `connection.open_connections`, `find_missing_games.default_seasons`, `record_outcome.FailureStreak`, `record_outcome.empty_summary`, `record_outcome.log_summary` |

## `ingest/games/connection.py`

[Source](../../../ingest/games/connection.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `Connections` (class) | What one load run holds between games: the DSN, the pool and the catalogue's answers. | `close_connections`, `ensure_pool`, `exists_once`, `get_conn`, `open_connections`, `find_missing_games.game_already_loaded`, `find_missing_games.given_up_games`, `load_games._dispatch_game`, +20 more; 8 test files | — |
| `open_connections` | Return the connections of a new load run. | `load_games.main`, `repair_games._refresh_venues`, `repair_games.main`; 5 test files | `Connections`, `dsn.require_dsn` |
| `ensure_pool` | Create the pool once, on the first database access, and return it. | `get_conn`; 1 test file | `Connections` |
| `get_conn` | Yield a pooled connection, and return it to the pool when the block ends. | `find_missing_games.game_already_loaded`, `find_missing_games.given_up_games`, `record_outcome.record_failed_load`, `record_outcome.record_freshness`, `write_game_rows.batch_insert`, `write_parent_rows.ensure_game`, `write_parent_rows.ensure_game_lineups`, `write_parent_rows.ensure_game_player_stats`, +4 more; 1 test file | `Connections`, `ensure_pool` |
| `exists_once` | Return whether `relation` (`schema.table`), or its `column`, exists. | `write_game_rows.write_play_events`, `write_parent_rows.ensure_game_lineups`, `write_parent_rows.ensure_game_player_stats`; 1 test file | `Connections`, `introspect.pg_column_exists`, `introspect.pg_relation_exists` |
| `close_connections` | Close every pooled connection and drop the pool. | `load_games.main`, `repair_games._refresh_venues`, `repair_games.main`; 2 test files | `Connections` |

## `ingest/games/find_missing_games.py`

[Source](../../../ingest/games/find_missing_games.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_date_chunks` | Split an inclusive date range into slices that the schedule endpoint answers in full. | `window_schedules`; 1 test file | — |
| `_schedule_game_is_final` | Return True when a schedule entry is a completed ('Final') game. | `final_games`; 1 test file | — |
| `default_seasons` | Return the nightly sweep's seasons: last season and this one. | `load_bullpen_availability.main`, `load_games.main`, `load_nightly.main`; 1 test file | — |
| `season_schedule` | Read the schedule of one season; return its date entries. | `load_games.refresh_seasons`; 1 test file | `fetch_game.fetch_schedule` |
| `window_schedules` | Read the schedule of a date window, slice by slice; yield each slice's date entries. | `load_games.load_date_range`; 1 test file | `_date_chunks`, `fetch_game.fetch_schedule` |
| `final_games` | Yield `(game_pk, season)` for each Final game of the schedule's dates. | `load_games._load_schedule_dates`; 1 test file | `_schedule_game_is_final`, `schedule.was_moved` |
| `game_already_loaded` | Return True when the game is loaded, so a range load skips it. | `load_games._dispatch_game`; 3 test files | `connection.Connections`, `connection.get_conn` |
| `given_up_games` | Return the games of `season` that failed on `GIVE_UP_AFTER` days or more. | `load_games.refresh_seasons`; 1 test file | `connection.Connections`, `connection.get_conn` |

## `ingest/games/fetch_game.py`

[Source](../../../ingest/games/fetch_game.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_http_get` | GET `url` with the loader's retry policy (the seam the tests patch). | `_get_json`, `fetch_venue`; 1 test file | `client.Response`, `client.get` |
| `_get_json` | GET `url` and parse its JSON body (the seam the tests patch). | `fetch_batter_hands`, `fetch_coaches`, `fetch_feed`, `fetch_person`, `fetch_schedule`, `fetch_venue` | `_http_get` |
| `fetch_schedule` | Read one schedule request; return its date entries. | `find_missing_games.season_schedule`, `find_missing_games.window_schedules`; 1 test file | `_get_json` |
| `FetchedGame` (class) | What the loader reads for one game: the feed and each team's coaches. | `fetch_game` | — |
| `fetch_feed` | Read one game's live feed, with each fielder's alignment. | `fetch_game` | `_get_json`, `client.game_feed_url` |
| `fetch_coaches` | Read a team's coaching staff on the game's date. | `fetch_game`; 1 test file | `_get_json` |
| `fetch_batter_hands` | Read the batting hand of each batter of the feed that the cache does not hold. | `fetch_game`; 1 test file | `_get_json` |
| `fetch_game` | Read everything the parser needs for one game. | `load_games.fetch_and_parse_game`; 1 test file | `FetchedGame`, `fetch_batter_hands`, `fetch_coaches`, `fetch_feed` |
| `fetch_venue` | Read one park; return `(dimensions, venue)`. | `write_parent_rows.ensure_venue`; 2 test files | `_get_json`, `_http_get`, `fetch_savant.SavantScrapeError`, `fetch_savant.parse_embedded_json` |
| `fetch_person` | Read one person's MLB Stats API record; return the `people` list of the answer. | `write_parent_rows.ensure_players`; 1 test file | `_get_json` |

## `ingest/games/parse_pitches.py`

[Source](../../../ingest/games/parse_pitches.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `parse_pitches` | Parse one game's live feed into pitch rows. | `load_games.fetch_and_parse_game`; 1 test file | `parse_game_details._manager_from_coaches`, `parse_game_details._resolve_venue`, `parse_play_events.extract_play_events` |

## `ingest/games/parse_play_events.py`

[Source](../../../ingest/games/parse_play_events.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_action_pickoff_kind` | Return the `event_type` of a pickoff outcome on an action event, else `None`. | `extract_play_events` | — |
| `_base_of` | Return the base a text names (`'2B'`, `'pickoff_2b'` → 2), else `None`. | `extract_play_events` | — |
| `_runners_state` | Return the base occupancy as three bits: bit 0 first, bit 1 second, bit 2 third. | `extract_play_events` | — |
| `_credits` | Return `(putout_player_id, assist_player_id)`, the first of each in a runner's credits. | `extract_play_events` | — |
| `_pickoff_runners` | Return each pickoff runner movement, keyed by its `playIndex`. | `extract_play_events` | — |
| `extract_play_events` | Return one row dict per non-pitch event in `play`. | `parse_pitches.parse_pitches`; 1 test file | `_action_pickoff_kind`, `_base_of`, `_credits`, `_pickoff_runners`, `_runners_state` |

## `ingest/games/parse_game_details.py`

[Source](../../../ingest/games/parse_game_details.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_manager_from_coaches` | Return a team's manager `(id, name)` from its coaches. | `parse_pitches.parse_pitches`; 1 test file | — |
| `parse_height` | Convert an MLB height string (`6' 2"` or `6-2`) to inches. | `write_parent_rows.player_row`; 1 test file | — |
| `_parse_wind` | Split the feed's wind string into `(speed_mph, direction)`. | `write_parent_rows.ensure_game`; 1 test file | — |
| `_map_game_status` | Map the feed's game state to the `raw.games` status value. | `write_parent_rows.ensure_game`, `write_parent_rows.write_live_game_row`; 2 test files | — |
| `build_starting_lineup_rows` | Build the `raw.game_lineups` rows of both starting lineups from the feed's box score. | `game_feed._feed_lineup_rows`, `write_parent_rows.ensure_game_lineups`, `load_posted_lineups._load_live_lineup`, `load_posted_lineups._load_preview_lineup`; 2 test files | `game_feed.starting_position` |
| `MissingVenueError` (class) | A game's feed carries no venue, and no venue is known for it. | `_resolve_venue`, `write_parent_rows.ensure_teams`; 1 test file | — |
| `_resolve_venue` | Return the `(id, name)` of the venue where the game was PLAYED. | `_resolve_venue_id`, `parse_pitches.parse_pitches`; 1 test file | `MissingVenueError`, `convert_values.to_str` |
| `_resolve_venue_id` | :func:`_resolve_venue` for the call sites that only need the id. | `write_parent_rows.ensure_game`, `write_parent_rows.ensure_prerequisites`; 1 test file | `_resolve_venue` |
| `_first_nonblank` | Return the first candidate that is a non-blank string, else `""`. | `write_parent_rows.ensure_venue`; 1 test file | `convert_values.to_str` |

## `ingest/games/parse_box_score.py`

[Source](../../../ingest/games/parse_box_score.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `PlayerGameStats` (class) | One player's official line for one game: one `raw.game_player_stats` row. | `parse_box_score` (module level), `parse_boxscore`, `write_box_score.persist`, `write_box_score.persist_sync`; 1 test file | — |
| `PlayerGameStats.as_tuple` | The row's values in :data:`COLUMNS` order, for the INSERT. | by name: `load_bullpen_availability._persist`, `write_box_score._write_async`, `write_box_score._write_sync`, `resolve_lineup._attach_bullpens` | — |
| `_batting_order` | The lineup slot of a `battingOrder` code: '100' is 1, '701' (a sub in slot 7) is 7. | `parse_boxscore` | — |
| `side_team_id` | A side's team id from the box, else the caller's id from `raw.games`. | `parse_boxscore`, `parse_bullpen_listing` | — |
| `parse_boxscore` | Parse a box score's `teams` dict into one row per player who appeared. | `backfill_box_scores.backfill_game`, `write_parent_rows.ensure_game_player_stats`; 3 test files | `PlayerGameStats`, `_batting_order`, `side_team_id`, `convert_values.int_or_zero` |
| `BullpenListing` (class) | One arm the MLB box lists for a game: one `raw.game_bullpen` row. | `parse_box_score` (module level), `parse_bullpen_listing`, `write_box_score.persist_bullpen`, `write_box_score.persist_bullpen_sync`; 1 test file | — |
| `BullpenListing.as_tuple` | The row's values in :data:`BULLPEN_COLUMNS` order, for the INSERT. | by name: `load_bullpen_availability._persist`, `write_box_score._write_async`, `write_box_score._write_sync`, `resolve_lineup._attach_bullpens` | — |
| `parse_bullpen_listing` | The arms the box lists for each side, from the `teams` dict :func:`parse_boxscore` reads. | `backfill_box_scores.backfill_game`, `write_parent_rows.ensure_game_player_stats`; 1 test file | `BullpenListing`, `side_team_id` |

## `ingest/games/parse_live_state.py`

[Source](../../../ingest/games/parse_live_state.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `PlayHistory` (class) | What the parse keeps of one game between refreshes. | `build_live_state`, `parse_play_history`, `follow_games.LiveIngestionPipeline.__init__`, `follow_games.LiveIngestionPipeline._play_history`; 2 test files | — |
| `build_live_state` | One game's state from its feed (`GET /api/v1.1/game/{game_pk}/feed/live`). | `app.create_app`, `follow_games.LiveIngestionPipeline._refresh_game_state`; 1 test file | `PlayHistory`, `parse_linescore`, `parse_play_history`, `parse_roster` |
| `parse_roster` | Returns (lineup, bullpen, bench) for one team. | `build_live_state`; 1 test file | `batch_days_rest`, `infer_role` |
| `batch_days_rest` | Each pitcher's days of rest, from one query of `raw.pitches` for a team's pitchers. | `parse_roster`; 1 test file | — |
| `infer_role` | Best-effort role inference from in-game stats. | `parse_roster`; 2 test files | — |
| `parse_play_history` | Converts allPlays into a lightweight at-bat-level log for the frontend play-by-play panel and for simulation replay. | `build_live_state`; 2 test files | `PlayHistory`, `history_entry` |
| `history_entry` | One play's history entry, shared by the incremental parse and any reader that reformats a single play. | `parse_play_history` | — |
| `parse_linescore` | Extracts inning-by-inning scoring in the shape the frontend expects. | `build_live_state` | — |

## `ingest/convert_values.py`

[Source](../../../ingest/convert_values.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `to_float` | Convert a feed value to float; return None for empty/missing/NaN. | `to_int`, `fetch_odds._rows`, `fetch_odds._same_line`, `sim_store._normalize_play_row`, `sim_store.load_play_stream`, `check_pitch_rows._build_row_dict`, `check_savant_rows.coerce_board_row`, `check_savant_rows.coerce_pitch_row`, +1 more; 1 test file | — |
| `to_int` | Convert a feed value to an int through :func:`to_float`; return None when that fails. | `check_pitch_rows._build_row_dict`, `check_savant_rows.check_row_seasons`, `check_savant_rows.coerce_board_row`, `check_savant_rows.coerce_pitch_row`, `check_savant_rows.coerce_sprint_speed_row`; 2 test files | `to_float` |
| `to_bool` | Convert a feed value to a bool: 'true', '1' and 'yes' are True, and None is False. | `check_pitch_rows._build_row_dict`; 1 test file | — |
| `to_str` | Convert a feed value to a stripped string; return None when it is empty. | `check_pitch_rows._build_row_dict`, `parse_game_details._first_nonblank`, `parse_game_details._resolve_venue`, `check_savant_rows.coerce_board_row`; 1 test file | — |
| `int_or_none` | `v` as an int; None when it is missing, blank, a NaN or a text that is no whole number. | `int_or_zero`, `game_feed.get_live_game_state`, `slate._game_card`, `slate.get_game_status_card`, `snapshots.PlayByPlayEntryModel.from_dataclass`, `fetch_odds._book_line`, `fetch_odds._books_on`, `sim_store._fill_context`, +17 more; 2 test files | — |
| `int_or_zero` | `v` as an int; 0 when :func:`int_or_none` gives None. | `parse_box_score.parse_boxscore`; 1 test file | `int_or_none` |
| `to_utc` | `v` as a datetime with a zone; None when it is not a datetime or ISO 8601 text. | `load_odds_to_db.insert_odds_rows`, `validate_odds._check_postponement`, `validate_odds._check_stamp`, `follow_games.LiveIngestionPipeline._mark_closing_rows`, `follow_games.pregame_odds_cadence_s`; 1 test file | — |

## `ingest/games/check_pitch_rows.py`

[Source](../../../ingest/games/check_pitch_rows.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_build_row_dict` | Convert one parsed pitch to a dict keyed by the `raw.pitches` columns. | `check_rows`; 1 test file | `convert_values.to_bool`, `convert_values.to_float`, `convert_values.to_int`, `convert_values.to_str` |
| `ValidationResult` (class) | The result of :func:`_validate_row`: a hard error skips the row, a warning flags it. | `_validate_row`; 1 test file | — |
| `ValidationResult.is_valid` | True when the row has no hard error. | `check_rows` | — |
| `_validate_row` | Check a built pitch row in two tiers, and return the result. | `check_rows`; 3 test files | `ValidationResult` |
| `check_rows` | Convert and check every parsed pitch of a game. | `write_game_rows.process_and_insert`; 1 test file | `ValidationResult.is_valid`, `_build_row_dict`, `_validate_row` |

## `ingest/games/write_parent_rows.py`

[Source](../../../ingest/games/write_parent_rows.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ensure_prerequisites` | Make sure every foreign-key parent of `raw.pitches` exists before the insert. | `load_games._load_game`; 2 test files | `ensure_game`, `ensure_game_lineups`, `ensure_game_player_stats`, `ensure_managers`, `ensure_players`, `ensure_teams`, `ensure_venue`, `connection.Connections`, +1 more |
| `ensure_venue` | Upsert the `raw.venues` row of a venue and season when it is missing. | `ensure_prerequisites`, `ensure_teams`, `repair_games._refresh_venues`; 3 test files | `connection.Connections`, `connection.get_conn`, `fetch_game.fetch_venue`, `parse_game_details._first_nonblank` |
| `_iso_date` | A person record's `YYYY-MM-DD` text as a date; anything else gives None. | `player_row` | — |
| `player_row` | One `raw.players` row from a league person record, in the upsert's column order. | `ensure_players`, `load_posted_lineups._ensure_players`; 1 test file | `_iso_date`, `parse_game_details.parse_height` |
| `ensure_players` | Upsert `raw.players` for every player in the game's box score. | `ensure_prerequisites`; 2 test files | `player_row`, `connection.Connections`, `connection.get_conn`, `fetch_game.fetch_person` |
| `ensure_teams` | Upsert `raw.teams` for each of the game's two teams that is missing. | `ensure_prerequisites`; 1 test file | `ensure_venue`, `connection.Connections`, `connection.get_conn`, `parse_game_details.MissingVenueError` |
| `ensure_managers` | Upsert `raw.managers` for the game's home and away managers. | `ensure_prerequisites`; 2 test files | `connection.Connections`, `connection.get_conn` |
| `ensure_game` | Upsert the `raw.games` row, after its venue, teams and managers exist. | `ensure_prerequisites`; 1 test file | `connection.Connections`, `connection.get_conn`, `parse_game_details._map_game_status`, `parse_game_details._parse_wind`, `parse_game_details._resolve_venue_id` |
| `ensure_game_lineups` | Insert the starting-lineup rows into `raw.game_lineups`. | `ensure_prerequisites` | `connection.Connections`, `connection.exists_once`, `connection.get_conn`, `parse_game_details.build_starting_lineup_rows` |
| `ensure_game_player_stats` | Upsert the official per-player box score into `raw.game_player_stats`. | `ensure_prerequisites`; 1 test file | `connection.Connections`, `connection.exists_once`, `connection.get_conn`, `parse_box_score.parse_boxscore`, `parse_box_score.parse_bullpen_listing`, `write_box_score.persist_bullpen_sync`, `write_box_score.persist_sync` |
| `ScheduleColumns` (class) | Whether `raw.games` has the schedule's columns (Alembic 0029). | `write_live_game_row`, `write_schedule_fields`, `follow_games.LiveIngestionPipeline._upsert_game_record`; 1 test file | — |
| `record_first_pitch` | Record `raw.games.first_pitch_at` the first time the live service sees a game Live. | `follow_games.LiveIngestionPipeline._sync_live_games` | — |
| `write_live_game_row` | Upserts a row in raw.games for the given game dict from the schedule API. | `follow_games.LiveIngestionPipeline._upsert_game_record`; 1 test file | `ScheduleColumns`, `write_schedule_fields`, `parse_game_details._map_game_status` |
| `write_schedule_fields` | The schedule's fields on the game row (Alembic 0029). | `write_live_game_row` | `ScheduleColumns`, `introspect.pg_column_exists_async`, `schedule.parse_game` |

## `ingest/games/write_box_score.py`

[Source](../../../ingest/games/write_box_score.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_upsert_sql` | The upsert of `columns` into `table`. | `write_box_score` (module level) | — |
| `_asyncpg_marks` | asyncpg's placeholders: `$1 … $n`. | `write_box_score` (module level) | — |
| `_write_async` | Run `sql` once per row through asyncpg. | `persist`, `persist_bullpen` | — |
| `_write_sync` | Run `sql` once per row on a psycopg2 cursor, in the caller's transaction. | `persist_bullpen_sync`, `persist_sync` | — |
| `persist` | Upsert player rows through asyncpg. | `backfill_box_scores.backfill_game`; 1 test file | `_write_async`, `parse_box_score.PlayerGameStats` |
| `persist_sync` | Upsert player rows on a psycopg2 cursor (the game loader's). | `write_parent_rows.ensure_game_player_stats`; 1 test file | `_write_sync`, `parse_box_score.PlayerGameStats` |
| `persist_bullpen` | Upsert bullpen listings through asyncpg. | `backfill_box_scores.backfill_game`; 1 test file | `_write_async`, `parse_box_score.BullpenListing` |
| `persist_bullpen_sync` | Upsert bullpen listings on a psycopg2 cursor (the game loader's). | `write_parent_rows.ensure_game_player_stats`; 1 test file | `_write_sync`, `parse_box_score.BullpenListing` |

## `ingest/games/write_game_rows.py`

[Source](../../../ingest/games/write_game_rows.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `ReloadShrinkError` (class) | A reload would replace a game's pitch rows with fewer rows. | `batch_insert`; 1 test file | — |
| `process_and_insert` | Check a game's pitch rows (`check_rows`), write the rows that pass, and record them. | `load_games._load_game`; 3 test files | `batch_insert`, `check_pitch_rows.check_rows`, `connection.Connections`, `record_outcome.record_freshness` |
| `write_error_ledger` | Write one `raw.etl_errors` row per skipped pitch, idempotently. | `batch_insert`; 2 test files | — |
| `write_play_events` | Write the game's non-pitch play events; return the rows written. | `batch_insert` | `connection.Connections`, `connection.exists_once` |
| `batch_insert` | Write one game in one transaction; return the pitch rows ACTUALLY written. | `process_and_insert`; 3 test files | `ReloadShrinkError`, `write_error_ledger`, `write_play_events`, `connection.Connections`, `connection.get_conn`, `record_outcome.write_ingest_outcome` |

## `ingest/games/write_live_state.py`

[Source](../../../ingest/games/write_live_state.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `write_live_state` | Upsert the game's live row of `sim.lineup_state`, alive for 24 hours. | `follow_games.LiveIngestionPipeline._refresh_game_state`; 1 test file | — |

## `ingest/games/record_outcome.py`

[Source](../../../ingest/games/record_outcome.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `FailureStreak` (class) | The failed loads of one run that came in a row. | `record_pending_failures`, `load_games._dispatch_game`, `load_games._load_schedule_dates`, `load_games.load_date_range`, `load_games.main`, `load_games.refresh_seasons`; 2 test files | — |
| `empty_summary` | The counts a range load returns, all zero. | `load_games.load_date_range`, `load_games.main`, `load_games.refresh_seasons`; 1 test file | — |
| `log_summary` | Log a range load's closing counts under the caller's label. | `load_games.load_date_range`, `load_games.main`, `load_games.refresh_seasons` | — |
| `write_ingest_outcome` | Record the game's terminal outcome in `raw.etl_game_ingest`. | `write_game_rows.batch_insert`; 1 test file | — |
| `record_failed_load` | Record a failed load in `raw.etl_game_ingest`, in a transaction of its own. | `record_pending_failures`; 1 test file | `connection.Connections`, `connection.get_conn` |
| `record_freshness` | Record each pitcher's and batter's last loaded game in `raw.etl_data_freshness`. | `write_game_rows.process_and_insert`; 2 test files | `connection.Connections`, `connection.get_conn` |
| `record_pending_failures` | Write the `failed` record of each failed load the streak held, then clear it. | `load_games._dispatch_game`, `load_games._load_schedule_dates`; 2 test files | `FailureStreak`, `record_failed_load`, `connection.Connections` |

## `ingest/command_log.py`

[Source](../../../ingest/command_log.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `set_up_command_log` | Send INFO and above to the console, each line with its time and its level. | `load_bullpen_availability.main`, `backfill_box_scores.main`, `load_games.main`, `load_leaderboards.main`, `load_nightly.main`, `load_pitch_tracking.main`, `load_sprint_speed.main`; 1 test file | — |

## `ingest/games/backfill_box_scores.py`

[Source](../../../ingest/games/backfill_box_scores.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_mlb_get` | GET an MLB Stats API endpoint (the network seam the tests stub). | `fetch_boxscore`; 2 test files | `client.RetryPolicy`, `client.get_json` |
| `fetch_boxscore` | Fetch `/game/{game_pk}/boxscore` and return its `teams` dict. | `backfill_game`; 1 test file | `_mlb_get` |
| `GameRef` (class) | What the parser needs from `raw.games` for one game. | `_find_final_games`, `backfill_game`; 1 test file | — |
| `RunSummary` (class) | The closing counts of a backfill run. | `run` | — |
| `RunSummary.failed` | The run failed as a whole: it stopped early, or it wrote nothing and a game failed. | `run` | — |
| `final_games_sql` | The query of the completed games: Final, scored, ordered by game_pk. | `_find_final_games`; 1 test file | — |
| `_find_final_games` | The games the run loads, from `raw.games`. | `run` | `GameRef`, `final_games_sql` |
| `backfill_game` | Fetch one game's box score and upsert its rows. | `run`; 1 test file | `GameRef`, `fetch_boxscore`, `parse_box_score.parse_boxscore`, `parse_box_score.parse_bullpen_listing`, `write_box_score.persist`, `write_box_score.persist_bullpen` |
| `run` | Run the backfill. | `main`; 1 test file | `RunSummary`, `RunSummary.failed`, `_find_final_games`, `backfill_game` |
| `parse_args` | *(no docstring)* | `main`; 1 test file | — |
| `main` | The backfill's command-line entry point. | `backfill_box_scores` (module level) | `parse_args`, `run`, `dsn.require_dsn`, `command_log.set_up_command_log` |

## `ingest/games/repair_games.py`

[Source](../../../ingest/games/repair_games.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_load_env` | Read the `.env` file at the repository root into a dict. | `main` | — |
| `_host_dsn` | Point the container's DSN at the database port the host publishes. | `main` | — |
| `_query` | Run one query on its own connection and return every row. | `_discover`, `_reconcile`, `_refresh_venues`, `_row_count`, `main` | — |
| `_row_count` | The game's row count in `raw.pitches`. | `main` | `_query` |
| `_discover` | Return `(targets, not_played)`; each target is `(season, game_pk, reason)`. | `main` | `_query` |
| `main` | Run the command line; return the exit code (1 when a game still fails). | `repair_games` (module level) | `_discover`, `_host_dsn`, `_load_env`, `_query`, `_reconcile`, `_refresh_venues`, `_row_count`, `connection.close_connections`, +2 more |
| `_refresh_venues` | Re-fetch every `raw.venues` row whose `venue_name` is blank. | `main` | `_query`, `connection.close_connections`, `connection.open_connections`, `write_parent_rows.ensure_venue` |
| `_reconcile` | Print the ledger against `raw.pitches`, per season. | `main` | `_query` |

## `ingest/games/reload_seasons.py`

[Source](../../../ingest/games/reload_seasons.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_done_count` | The number of games the progress file records as done. | `main` | — |
| `_run_attempt` | Run one child attempt; return `(exit_code, saw_complete_marker, failed_count)`. | `main`; 1 test file | — |
| `main` | Sweep each season until every game loads; return the exit code. | `reload_seasons` (module level); 1 test file | `_done_count`, `_run_attempt` |

## `ingest/lineups/load_posted_lineups.py`

[Source](../../../ingest/lineups/load_posted_lineups.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `projected_lineups_enabled` | `LIVE_PROJECTED_LINEUPS` (default 0, decision D3). | `LineupMemory` | — |
| `lineup_signature` | What the writer has seen of a game: both lineups' ids and both probables. | `_load_preview_lineup`; 1 test file | — |
| `with_probable_pitchers` | Add each side's probable pitcher as its `P` row when the side has none. | `_load_preview_lineup`, `_projected_rows`; 1 test file | — |
| `LineupMemory` (class) | What the lineup load keeps between the live service's polls. | `_load_live_lineup`, `_load_preview_lineup`, `load_live_lineup`, `load_preview_lineup`, `follow_games.LiveIngestionPipeline._lineup_memory`; 1 test file | `projected_lineups_enabled` |
| `load_preview_lineup` | Write the game's lineup when it is new or changed. | `follow_games.LiveIngestionPipeline._write_preview_lineup`; 1 test file | `LineupMemory`, `_load_preview_lineup` |
| `_load_preview_lineup` | *(no docstring)* | `load_preview_lineup` | `LineupMemory`, `_projected_rows`, `_rows_from_schedule`, `_write_rows`, `lineup_signature`, `with_probable_pitchers`, `parse_game_details.build_starting_lineup_rows`, `client.game_feed_url`, +3 more |
| `load_live_lineup` | Write a started game's starting lineup when none is stored. | `follow_games.LiveIngestionPipeline._write_live_lineup`; 1 test file | `LineupMemory`, `_load_live_lineup` |
| `_load_live_lineup` | *(no docstring)* | `load_live_lineup` | `LineupMemory`, `_write_rows`, `parse_game_details.build_starting_lineup_rows`, `client.game_feed_url`, `schedule.card_state`, `schedule.parse_game` |
| `_write_rows` | Replace the game's published and projected rows with `rows` in one transaction. | `_load_live_lineup`, `_load_preview_lineup` | `_ensure_players` |
| `_rows_from_schedule` | The schedule's posted lineups, when the feed's box carries none. | `_load_preview_lineup` | `sim_jobs.SimJobRegistry.position` |
| `_projected_rows` | Each team's last final lineup (same opposing hand when one exists), with today's probable as P. | `_load_preview_lineup` | `with_probable_pitchers` |
| `_ensure_players` | Add any player the database does not know, from the league's people endpoint. | `_write_rows`; 1 test file | `write_parent_rows.player_row` |

## `ingest/savant/board_registry.py`

[Source](../../../ingest/savant/board_registry.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `SavantBoard` (class) | One Savant CSV endpoint and how to turn its rows into raw table rows. | `board_registry` (module level), `check_savant_rows.check_board_columns`, `check_savant_rows.check_row_seasons`, `check_savant_rows.coerce_board_row`, `fetch_savant.build_board_url`, `fetch_savant.probe_season_param`, `load_leaderboards.load_board_season`, `load_leaderboards.resolve_boards`, +2 more; 1 test file | — |
| `SavantBoard.season_params` | Return the query parameters that name `season` in this board's style. | `fetch_savant.build_board_url` | — |
| `SavantBoard.target_columns` | The target table's columns in upsert order: the key, then the board's columns. | `write_savant_rows.upsert_sql` | — |

## `ingest/savant/fetch_savant.py`

[Source](../../../ingest/savant/fetch_savant.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `SeasonParamError` (class) | The board ignored the season parameter, so its rows are the wrong year. | `probe_season_param`, `check_savant_rows.check_row_seasons`; 3 test files | — |
| `SavantFetchError` (class) | The board returned something that is not CSV. | `parse_rows`; 1 test file | — |
| `build_board_url` | Return the URL of one pull of `board` for `season`. | `probe_season_param`, `load_leaderboards.load_board_season`; 4 test files | `board_registry.SavantBoard`, `board_registry.SavantBoard.season_params` |
| `build_pitch_search_url` | Return the search-export URL for the regular-season pitches of `day`. | `load_pitch_tracking.load_day`; 2 test files | — |
| `build_sprint_speed_url` | Return the URL of the sprint-speed board for `season`. | `fetch_sprint_speed_csv`; 1 test file | — |
| `fetch_csv` | GET `url` and return its body without a leading byte-order mark. | `fetch_sprint_speed_csv`, `probe_season_param`, `load_leaderboards.load_board_season`, `load_pitch_tracking.load_day`; 1 test file | `client.get` |
| `fetch_sprint_speed_csv` | Return the sprint-speed CSV of `season`. | `load_sprint_speed.load_season`; 1 test file | `build_sprint_speed_url`, `fetch_csv` |
| `open_csv` | Return the reader of a CSV body. | `parse_rows`, `load_sprint_speed.load_season`; 1 test file | — |
| `parse_rows` | Parse a CSV body into rows. | `probe_season_param`, `load_leaderboards.load_board_season`, `load_pitch_tracking.load_day`; 3 test files | `SavantFetchError`, `open_csv` |
| `probe_season_param` | Raise `SeasonParamError` unless the board honours its season parameter. | `load_leaderboards.main`, `load_nightly.load_board`; 2 test files | `SeasonParamError`, `build_board_url`, `fetch_csv`, `parse_rows`, `board_registry.SavantBoard` |
| `SavantScrapeError` (class) | Savant returned a page this parser cannot read. | `parse_embedded_json`, `fetch_game.fetch_venue`; 2 test files | — |
| `parse_embedded_json` | Return the parsed JSON literal between `start_marker` and `end_marker`. | `fetch_game.fetch_venue`; 1 test file | `SavantScrapeError` |

## `ingest/savant/check_savant_rows.py`

[Source](../../../ingest/savant/check_savant_rows.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `check_row_seasons` | Raise `SeasonParamError` when a row's season is not `season`. | `load_leaderboards.load_board_season`; 3 test files | `convert_values.to_int`, `board_registry.SavantBoard`, `fetch_savant.SeasonParamError` |
| `check_board_columns` | Raise `ValueError` when the CSV lacks a column that the registry names. | `load_leaderboards.load_board_season`; 1 test file | `board_registry.SavantBoard` |
| `coerce_board_row` | Turn one board row into one upsert payload. | `load_leaderboards.load_board_season`; 4 test files | `convert_values.to_float`, `convert_values.to_int`, `convert_values.to_str`, `board_registry.SavantBoard` |
| `TruncatedDayError` (class) | A single day hit the export's row cap, so its data is incomplete. | `check_pitch_day`; 1 test file | — |
| `check_pitch_day` | Raise `TruncatedDayError` on a day at the cap, and `RuntimeError` on another date. | `load_pitch_tracking.load_day`; 1 test file | `TruncatedDayError` |
| `coerce_pitch_row` | Turn one export row into one upsert payload. | `load_pitch_tracking.load_day`; 2 test files | `convert_values.to_float`, `convert_values.to_int` |
| `check_sprint_speed_columns` | Raise `ValueError` when the CSV header lacks a required column. | `load_sprint_speed.load_season`; 1 test file | — |
| `coerce_sprint_speed_row` | Turn one CSV row into one upsert payload. | `load_sprint_speed.load_season`; 1 test file | `convert_values.to_float`, `convert_values.to_int` |
| `filter_to_known_players` | Return the rows whose player is in `raw.players`. | `load_leaderboards.load_board_season`, `load_sprint_speed.load_season` | — |

## `ingest/savant/write_savant_rows.py`

[Source](../../../ingest/savant/write_savant_rows.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `upsert_sql_for` | Return the upsert of `columns` into `table`, keyed on `key`. | `write_savant_rows` (module level), `upsert_sql`; 1 test file | — |
| `upsert_sql` | Return one board's upsert, keyed on the player, the season, the split and the cutoff. | `load_leaderboards.load_board_season`; 5 test files | `upsert_sql_for`, `board_registry.SavantBoard`, `board_registry.SavantBoard.target_columns` |
| `upsert_rows` | Send `sql` once per row, `page_size` rows per round trip. | `load_leaderboards.load_board_season`, `load_pitch_tracking.load_day`, `load_sprint_speed.load_season`; 1 test file | — |

## `ingest/savant/load_nightly.py`

[Source](../../../ingest/savant/load_nightly.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `Part` (class) | One part of the run: its name for the log, the service it reads, the call that loads it. | `find_parts`, `load_parts`; 1 test file | — |
| `load_tracking_day` | Load one day of pitch tracking. | `find_parts` | `load_pitch_tracking.load_day` |
| `refuse_an_empty_board` | Raise when a board stored no row of a season that is not new. | `load_board`, `load_sprint_speeds` | — |
| `load_board` | Probe one board's season parameter, then load and commit each season. | `find_parts`; 1 test file | `refuse_an_empty_board`, `board_registry.SavantBoard`, `fetch_savant.probe_season_param`, `load_leaderboards.load_board_season` |
| `load_sprint_speeds` | Load one season of sprint speeds. | `find_parts`; 1 test file | `refuse_an_empty_board`, `load_sprint_speed.load_season` |
| `find_parts` | Return the parts of this run, in load order. | `main`; 1 test file | `Part`, `load_board`, `load_sprint_speeds`, `load_tracking_day`, `find_missing_savant.season_spans`, `find_missing_savant.seasons_to_pull`, `find_missing_savant.tracking_days_to_load` |
| `load_parts` | Load each part in its own transaction; return the names of the parts not loaded. | `main`; 1 test file | `Part`, `client.is_transient` |
| `old_short_days` | Return the days before the reload window that still have a short game. | `main` | `find_missing_savant.days_with_a_short_game`, `find_missing_savant.reload_window_start` |
| `main` | Find and load what is missing. | `load_nightly` (module level); 1 test file | `find_parts`, `load_parts`, `old_short_days`, `dsn.require_dsn`, `command_log.set_up_command_log`, `find_missing_games.default_seasons` |

## `ingest/savant/find_missing_savant.py`

[Source](../../../ingest/savant/find_missing_savant.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `regular_season_days` | Return the days of `season` with a Final regular-season game, in order. | `season_spans`, `tracking_days_to_load`, `load_pitch_tracking.season_days` | — |
| `tracked_days` | Return the days of `season` that already have tracking rows. | `load_pitch_tracking.main` | — |
| `days_with_a_short_game` | Return the days of `seasons` with a game that has fewer tracking rows than pitches. | `tracking_days_to_load`, `load_nightly.old_short_days` | — |
| `reload_window_start` | Return the first day of the window that every run loads again. | `tracking_days_to_load`, `load_nightly.old_short_days` | — |
| `tracking_days_to_load` | Return the days of `seasons` with a short game, and the recent game days, in order. | `load_nightly.find_parts`; 1 test file | `days_with_a_short_game`, `regular_season_days`, `reload_window_start` |
| `season_spans` | Return each season's first and last day with a Final regular-season game. | `load_nightly.find_parts`; 1 test file | `regular_season_days` |
| `seasons_to_pull` | Return the seasons of `spans` whose rows in `table` can still change. | `load_nightly.find_parts`; 1 test file | — |

## `ingest/savant/load_leaderboards.py`

[Source](../../../ingest/savant/load_leaderboards.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `load_board_season` | Fetch and upsert one board for one season. | `main`, `load_nightly.load_board`; 2 test files | `board_registry.SavantBoard`, `check_savant_rows.check_board_columns`, `check_savant_rows.check_row_seasons`, `check_savant_rows.coerce_board_row`, `check_savant_rows.filter_to_known_players`, `fetch_savant.build_board_url`, `fetch_savant.fetch_csv`, `fetch_savant.parse_rows`, +2 more |
| `resolve_boards` | Return the named boards in order, each once. | `main`; 3 test files | `board_registry.SavantBoard` |
| `main` | Load the boards and seasons the command line names, in one transaction. | `load_leaderboards` (module level) | `load_board_season`, `resolve_boards`, `dsn.require_dsn`, `command_log.set_up_command_log`, `fetch_savant.probe_season_param` |

## `ingest/savant/load_pitch_tracking.py`

[Source](../../../ingest/savant/load_pitch_tracking.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `load_day` | Fetch and upsert one day's pitches. | `main`, `load_nightly.load_tracking_day`; 1 test file | `check_savant_rows.check_pitch_day`, `check_savant_rows.coerce_pitch_row`, `fetch_savant.build_pitch_search_url`, `fetch_savant.fetch_csv`, `fetch_savant.parse_rows`, `write_savant_rows.upsert_rows` |
| `season_days` | Return the days to request for `season`. | `main`; 1 test file | `find_missing_savant.regular_season_days` |
| `main` | Load the days the command line names, with a commit every ten days. | `load_pitch_tracking` (module level) | `load_day`, `season_days`, `dsn.require_dsn`, `command_log.set_up_command_log`, `find_missing_savant.tracked_days` |

## `ingest/savant/load_sprint_speed.py`

[Source](../../../ingest/savant/load_sprint_speed.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `load_season` | Fetch and upsert one season. | `load_seasons`, `load_nightly.load_sprint_speeds`; 1 test file | `check_savant_rows.check_sprint_speed_columns`, `check_savant_rows.coerce_sprint_speed_row`, `check_savant_rows.filter_to_known_players`, `fetch_savant.fetch_sprint_speed_csv`, `fetch_savant.open_csv`, `write_savant_rows.upsert_rows` |
| `load_seasons` | Load each season in one transaction. | `main`; 1 test file | `load_season` |
| `main` | Load the seasons the command line names, and log the rows of each. | `load_sprint_speed` (module level); 1 test file | `load_seasons`, `dsn.require_dsn`, `command_log.set_up_command_log` |

## `ingest/parks/load_fence_distances.py`

[Source](../../../ingest/parks/load_fence_distances.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_as_feet` | Return a published distance in feet; `None` when absent, not a number or not positive. | `_venue_record` | — |
| `_venue_record` | Return one venue's record. | `fetch_venue_dimensions` | `_as_feet` |
| `fetch_venue_dimensions` | Return the published dimensions of every venue of `season`, keyed by venue id. | `write_venue_dimensions`; 1 test file | `_venue_record`, `client.RetryPolicy`, `client.get_json` |
| `read_venue_dimensions` | Return the bundle's copy, keyed by venue id; `{}` when the file is absent or unreadable. | `write_venue_dimensions`; 1 test file | — |
| `write_venue_dimensions` | Fetch every season of the window into the bundle's copy. | `export_park_geometry.build_park_geometry`; 1 test file | `fetch_venue_dimensions`, `read_venue_dimensions` |

## `ingest/parks/fill_missing_venues.py`

[Source](../../../ingest/parks/fill_missing_venues.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `fill_missing_venues` | Run one backfill pass. | `_main`, `schedule_venue_backfill_job`; 1 test file | `_fetch_venue_id`, `_find_null_venue_games`, `_finish_log_row`, `_start_log_row`, `_update_venue`, `client.LeagueFeed` |
| `_find_null_venue_games` | Find step: return the games with no venue, newest first. | `fill_missing_venues` | — |
| `_fetch_venue_id` | Fetch step: the venue id the schedule gives `game_pk`, or None when it has none yet. | `fill_missing_venues` | `client.LeagueFeed` |
| `_update_venue` | Check and write step: write the venue onto the game. | `fill_missing_venues` | — |
| `_start_log_row` | Record step: insert the run's `running` log row. | `fill_missing_venues`; 2 test files | — |
| `_finish_log_row` | Record step: close the run's log row, `success` or `partial` after an HTTP error. | `fill_missing_venues`; 1 test file | — |
| `schedule_venue_backfill_job` | Register the backfill run with an APScheduler instance, every `interval_hours`. | 1 test file | `fill_missing_venues` |
| `_parse_args` | *(no docstring)* | `_main` | — |
| `_main` | *(no docstring)* | `fill_missing_venues` (module level) | `_parse_args`, `fill_missing_venues` |

## `ingest/bullpens/load_bullpen_availability.py`

[Source](../../../ingest/bullpens/load_bullpen_availability.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `LoadCounts` (class) | What one run did: the rows stored and the games that failed. | `load_availability`; 1 test file | — |
| `_group_by_game` | Find step: the workload records of each game, and each pitcher's appearance timeline. | `load_availability` | `compute_workload._as_date` |
| `_games_with_rows` | Find step: the games of `seasons` that already have availability rows. | `main` | — |
| `_games_to_load` | Find step of `--missing`: the games with no rows, and the stored games they change. | `load_availability`; 1 test file | `compute_workload._as_date` |
| `load_game_availability` | Build and store the availability rows of one game. | `load_availability`; 1 test file | `_persist`, `compute_workload._as_date`, `decide_availability.AvailabilityRow`, `decide_availability.build_rows`, `fetch_rosters.PitcherStatus`, `fetch_rosters._GameMeta`, `fetch_rosters._fetch_team_pitchers`, `fetch_rosters._resolve_game_meta` |
| `load_availability` | Build and store the availability of the games in `workload_records`. | `main`; 1 test file | `LoadCounts`, `_games_to_load`, `_group_by_game`, `load_game_availability`, `fetch_rosters._GameMeta`, `client.is_transient` |
| `_persist` | Write step: upsert the rows into `raw.game_bullpen_availability`. | `load_game_availability`; 1 test file | `decide_availability.AvailabilityRow` |
| `main` | The command-line entry point. | `load_bullpen_availability` (module level); 1 test file | `_games_with_rows`, `load_availability`, `dsn.require_dsn`, `compute_workload._load_workload_records`, `command_log.set_up_command_log`, `find_missing_games.default_seasons` |

## `ingest/bullpens/fetch_rosters.py`

[Source](../../../ingest/bullpens/fetch_rosters.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `PitcherStatus` (class) | One pitcher's MLB roster status for a team on a date. | `_fetch_team_pitchers`, `parse_roster`, `decide_availability.build_rows`, `decide_availability.decide`, `load_bullpen_availability.load_game_availability`; 1 test file | — |
| `_GameMeta` (class) | The date and the two team ids of one game. | `_resolve_game_meta`, `load_bullpen_availability.load_availability`, `load_bullpen_availability.load_game_availability` | — |
| `_mlb_get` | GET an MLB Stats API endpoint (the network seam the tests stub). | `_fetch_team_pitchers`, `_resolve_game_meta`; 2 test files | `client.get_json` |
| `_resolve_game_meta` | The date and the two team ids of `game_pk`; None when the schedule has no such game. | `load_bullpen_availability.load_game_availability`; 1 test file | `_GameMeta`, `_mlb_get`, `schedule.played_index`, `schedule.schedule_entries` |
| `_is_il_status` | True when a roster `status.code` means the injured list. | `parse_roster`; 1 test file | — |
| `parse_roster` | The pitchers of a roster payload, as `{pitcher_id: PitcherStatus}`. | `_fetch_team_pitchers`; 1 test file | `PitcherStatus`, `_is_il_status` |
| `_fetch_team_pitchers` | A team's pitching staff on a date, with each arm's roster status. | `load_bullpen_availability.load_game_availability`; 1 test file | `PitcherStatus`, `_mlb_get`, `parse_roster` |

## `ingest/bullpens/compute_workload.py`

[Source](../../../ingest/bullpens/compute_workload.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_as_date` | A workload or schedule date as a plain :class:`datetime.date`, or None. | `load_bullpen_availability._games_to_load`, `load_bullpen_availability._group_by_game`, `load_bullpen_availability.load_game_availability`; 1 test file | — |
| `_rest_as_of` | An arm's `(days_rest, pitches_last_3d, back_to_back)` as of `game_date`. | `decide_availability.build_rows`; 1 test file | — |
| `compute_bullpen_workload` | Derive the per-game rest and recent workload the availability table (`raw.game_bullpen_availability`) needs, straight from `raw.pitches` (no network). | `_load_workload_records`; 1 test file | `situation.ColumnarSituationMeta.empty` |
| `_load_workload_records` | The bullpen workload rows of `seasons`, as records. | `load_bullpen_availability.main`; 1 test file | `compute_bullpen_workload`, `dsn.attach_pg`, `situation.ColumnarSituationMeta.empty` |

## `ingest/bullpens/decide_availability.py`

[Source](../../../ingest/bullpens/decide_availability.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `AvailabilityRow` (class) | One pitcher's availability for one game: one `raw.game_bullpen_availability` row. | `build_rows`, `load_bullpen_availability._persist`, `load_bullpen_availability.load_game_availability`; 1 test file | — |
| `AvailabilityRow.as_tuple` | The row's values in the INSERT column order of the write step. | by name: `load_bullpen_availability._persist`, `write_box_score._write_async`, `write_box_score._write_sync`, `resolve_lineup._attach_bullpens` | — |
| `decide` | Return `(available, reason)` for one pitcher. | `build_rows`; 1 test file | `fetch_rosters.PitcherStatus` |
| `build_rows` | One availability row per pitcher on each team's roster, used or not. | `load_bullpen_availability.load_game_availability`; 1 test file | `AvailabilityRow`, `decide`, `compute_workload._rest_as_of`, `fetch_rosters.PitcherStatus`, `convert_values.int_or_none` |

## `db/dsn.py`

[Source](../../../db/dsn.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `require_dsn` | Return the connection string in the variable `var`, stripped. | `attach_pg`, `historical_loader.run`, `load_bullpen_availability.main`, `backfill_box_scores.main`, `connection.open_connections`, `load_leaderboards.main`, `load_nightly.main`, `load_pitch_tracking.main`, +10 more; 2 test files | — |
| `dsn_label` | Return `host[:port]/dbname` for a log line, never the user or the password. | `accuracy_comparison.run`; 1 test file | — |
| `_redact` | Replace the DSN (and its password) in `text`; DuckDB quotes the DSN in an ATTACH error. | `attach_pg`; 1 test file | — |
| `attach_pg` | Attach Postgres read-only as the catalog `pg`; a no-op when `pg` is attached. | `compute_workload._load_workload_records`, `connection.open_connection`, `rebuild_pitch_pool._check_only`, `rebuild_pitch_pool._rebuild`, `rebuild_steal_pool._check_only`, `rebuild_steal_pool._rebuild`, `measure_filter_cells.open_connection`, `pool_window_census.main`; 2 test files | `_redact`, `require_dsn` |

## `db/introspect.py`

[Source](../../../db/introspect.py)

| Name | What it does | Used by | Uses |
|---|---|---|---|
| `_ident` | *(no docstring)* | `_dotted`, `_pg_column_sql`, `duck_columns`, `duck_table_exists` | — |
| `_dotted` | *(no docstring)* | `duck_relation_readable`, `pg_relation_exists` | `_ident` |
| `duck_columns` | The column names of `schema.table`; empty when the table is absent. | `export_pitch_pool.build_pitch_pool_artifact`, `export_pitching_change_pool.build_pitching_change_pool`, `export_steal_pool.build_steal_pool_artifact`, `select_columns.ymd_select`, `build_steal_opportunity_pool._require_steal_pool_0031`, `compute_league_averages.league_average_rows`, `migration.missing_columns`, `pickoffs.take_snapshot`, +12 more; 1 test file | `_ident` |
| `duck_table_exists` | Whether `schema.table` exists in the DuckDB catalog. | `export_advancement_pool.build_advancement_pool_artifact`, `fill_late_columns.fill_outfield_arm_block`; 2 test files | `_ident` |
| `duck_relation_readable` | Whether a `SELECT` on `relation` runs, for example `pg.raw.play_events`. | `build_steal_opportunity_pool._pickoff_outcomes_cte`, `check_leakage.check_pitch_sources_leakage`, `connection.apply_schema`, `read_sources.play_events_disengagement_cte`, `read_sources.play_events_outs_cte`; 1 test file | `_dotted` |
| `_pg_column_sql` | *(no docstring)* | `pg_column_exists`, `pg_column_exists_async` | `_ident` |
| `pg_column_exists` | Whether `schema.table` has `column`, on a psycopg2 cursor. | `connection.exists_once`; 1 test file | `_pg_column_sql` |
| `pg_relation_exists` | Whether `relation` (`schema.table`) exists, on a psycopg2 cursor. | `connection.exists_once`; 1 test file | `_dotted` |
| `pg_column_exists_async` | Whether `schema.table` has `column`, on an asyncpg connection or pool. | `write_parent_rows.write_schedule_fields`; 1 test file | `_pg_column_sql` |
