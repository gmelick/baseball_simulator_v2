# Data ingestion

The `ingest/` folder loads the real baseball data into the Postgres `raw.*` tables. It is
the first step of the program. It reads two sources. The MLB Stats API is the league's
public service for schedules, game feeds and box scores. Baseball Savant is the league's
Statcast site. The nightly builds read the tables next ([Player profiles](profiles.md),
[Play pools](pools.md)). The table layouts are on the [database page](database.md).

Two other parts also write `raw.*` tables. Both read the league through this folder's
client. The odds code lives in `betting/` ([Betting](betting.md)). The game-day service
in `live/` is a trigger ([Live service](live.md)): for each game's status it calls the
steps below, the live game state, the live game row and the posted lineups.

## The six steps, and the file of each

Every loader runs the same six steps. Inside a folder, each file is one step, and its
name starts with a verb. Each folder's `__init__.py` lists its files by step. A name in
parentheses is the function of the step, where one file holds several steps.

| Step | Games: [`ingest/games/`](../../ingest/games/) | Posted lineups: [`ingest/lineups/`](../../ingest/lineups/) | Bullpens: [`ingest/bullpens/`](../../ingest/bullpens/) | Savant: [`ingest/savant/`](../../ingest/savant/) | Parks: [`ingest/parks/`](../../ingest/parks/) |
|---|---|---|---|---|---|
| The run: the order of the steps, and the command | [`load_games.py`](#ingestgamesload_gamespy); the live service runs the live parse and writes ([Live service](live.md)) | the live service, each poll (no command) | [`load_bullpen_availability.py`](#ingestbullpensload_bullpen_availabilitypy) | [`load_nightly.py`](#ingestsavantload_nightlypy), every night; by hand, [`load_leaderboards.py`](#ingestsavantload_leaderboardspy), [`load_pitch_tracking.py`](#ingestsavantload_pitch_trackingpy), [`load_sprint_speed.py`](#ingestsavantload_sprint_speedpy) | [`load_fence_distances.py`](#ingestparksload_fence_distancespy), [`fill_missing_venues.py`](#ingestparksfill_missing_venuespy): each file is one whole load |
| 1. Find: what to load | [`find_missing_games.py`](#ingestgamesfind_missing_gamespy) | [`load_posted_lineups.py`](#ingestlineupsload_posted_lineupspy) (`lineup_signature`, the memory) | `load_bullpen_availability.py` (`_group_by_game`, `_games_with_rows`) | [`find_missing_savant.py`](#ingestsavantfind_missing_savantpy); [`board_registry.py`](#ingestsavantboard_registrypy); `load_pitch_tracking.py` (`season_days`) | `fill_missing_venues.py` (`_find_null_venue_games`) |
| 2. Fetch: a GET with retries | [`fetch_game.py`](#ingestgamesfetch_gamepy) | the caller's `get_json` (the follower's `LeagueFeed`, no retry) | [`fetch_rosters.py`](#ingestbullpensfetch_rosterspy) | [`fetch_savant.py`](#ingestsavantfetch_savantpy) | `load_fence_distances.py` (`fetch_venue_dimensions`); `fill_missing_venues.py` (`_fetch_venue_id`) |
| 3. Parse: the payload to records | [`parse_pitches.py`](#ingestgamesparse_pitchespy), [`parse_play_events.py`](#ingestgamesparse_play_eventspy), [`parse_game_details.py`](#ingestgamesparse_game_detailspy), [`parse_box_score.py`](#ingestgamesparse_box_scorepy), [`parse_live_state.py`](#ingestgamesparse_live_statepy) | `load_posted_lineups.py` (`build_starting_lineup_rows`, `_rows_from_schedule`, `_projected_rows`) | [`compute_workload.py`](#ingestbullpenscompute_workloadpy); `fetch_rosters.py` (`parse_roster`) | `fetch_savant.py` (`parse_rows`, `open_csv`) | `load_fence_distances.py` (`_venue_record`); `fill_missing_venues.py` (`_fetch_venue_id`) |
| 4. Check: typed, valid records; a decision about each record | [`check_pitch_rows.py`](#ingestgamescheck_pitch_rowspy) | `load_posted_lineups.py` (a started game's box must be complete) | [`decide_availability.py`](#ingestbullpensdecide_availabilitypy) | [`check_savant_rows.py`](#ingestsavantcheck_savant_rowspy) | `load_fence_distances.py` (`_as_feet`); `fill_missing_venues.py` (`_update_venue`) |
| 5. Write: store the records | [`write_parent_rows.py`](#ingestgameswrite_parent_rowspy), [`write_box_score.py`](#ingestgameswrite_box_scorepy), [`write_game_rows.py`](#ingestgameswrite_game_rowspy), [`write_live_state.py`](#ingestgameswrite_live_statepy) | `load_posted_lineups.py` (`_write_rows`, `_ensure_players`) | `load_bullpen_availability.py` (`_persist`) | [`write_savant_rows.py`](#ingestsavantwrite_savant_rowspy) | `load_fence_distances.py` (`write_venue_dimensions`); `fill_missing_venues.py` (`_update_venue`) |
| 6. Record: the ledger, the counts, the exit code | [`record_outcome.py`](#ingestgamesrecord_outcomepy) | `LineupMemory` (what was written); the `lineup_published` message (the follower) | `load_bullpen_availability.py` (`LoadCounts`, the exit code) | the log lines of each run file; the exit code of `load_nightly.py` | `load_fence_distances.py` (the `fetched` map of its file); `fill_missing_venues.py` (`_start_log_row`, `_finish_log_row`) |

Some files are not one step of one load. [`ingest/mlb/`](../../ingest/mlb/) holds the one
MLB client, the schedule parser and the game-feed parser. Two files serve every loader:
[`ingest/convert_values.py`](#ingestconvert_valuespy) and
[`ingest/command_log.py`](#ingestcommand_logpy). In `ingest/games/`,
[`connection.py`](#ingestgamesconnectionpy) holds the Postgres connections of one run. A
person runs three more files there by hand:
[`backfill_box_scores.py`](#ingestgamesbackfill_box_scorespy) and
[the repair tools](#the-repair-tools).

The Statcast code sets are not in this folder. They live in
[`db/statcast_codes.py`](../../db/statcast_codes.py); the database page covers them
([Database](database.md#dbstatcast_codespy)).

## The terms

| Term | Meaning |
|---|---|
| **Final game** | A game whose schedule entry reads `abstractGameState = "Final"`. Only a Final game has full pitch-by-pitch data, so the game loader loads no other game. |
| **The feed** | One game's live feed, `/api/v1.1/game/{game_pk}/feed/live`: every play, every pitch and both box scores. |
| **Hydrate** | A query parameter that adds a block to an MLB answer. `hydrate=alignment` adds the nine fielders to each pitch of the feed. |
| **The box** | The official box score: one line per player who appeared. A sportsbook grades a player prop on it. |
| **The pen listing** | The arms the box lists for each side: the starter, the relievers who pitched and the rest of the bullpen. |
| **A moved entry** | The schedule entry of a game that the league moved to a later entry. A postponed game with a new date carries `rescheduleGameDate` there. A suspended game carries `resumeGameDate`. The later entry holds the game's facts, so a reader skips the moved entry (`was_moved`). |
| **Transient failure** | A failed read that may succeed later. It is a time-out, a dropped connection, a truncated body, or HTTP 408, 425, 429 or 5xx. |
| **The connections** | The record that one run of the game loader holds between games (`Connections`). It holds the database address, the connection pool and the answers of the schema probes. |
| **The ingest ledger** | `raw.etl_game_ingest`: one row per game the loader tried, with its outcome: `loaded`, `empty` (no pitch row) or `failed`. |
| **The failed-load record** | A `failed` row of the ingest ledger. Its `attempts` counts the UTC days with a failure. Its `last_error` keeps the last error. |
| **A given-up game** | A game whose failed-load record counts `GIVE_UP_AFTER` (3) days or more. The season sweep skips it. |
| **The failure streak** | The failed loads of one run that came in a row (`FailureStreak`). `count` is their number. `pending` holds the failed loads that have no failed-load record yet. |
| **The error ledger** | `raw.etl_errors`: one row per pitch the loader refused, with the reasons. |
| **Upsert** | An insert that updates the stored row when the key exists. |
| **Seam** | A function that the tests replace with a stub. Each loader keeps its network read in one seam. |

## How it fits together

**The one MLB client.** Every program read of the MLB Stats API goes through
[`ingest/mlb/client.py`](../../ingest/mlb/client.py). The Savant reads and the BettingPros
reads use the same sync GET.

A transient failure retries by the caller's `RetryPolicy`; any other failure raises at
once. The async reader, `LeagueFeed`, never retries. Each caller sets its own policy:

| Caller | Retries | First wait | Time-out per attempt |
|---|---|---|---|
| The game loader (`fetch_game._http_get`), its Savant park pages included | 9 (ten attempts) | 2 s | 30 s |
| The box-score backfill (`backfill_box_scores._mlb_get`) | 3 (four attempts) | 1 s | 15 s |
| The bullpen load (`fetch_rosters._mlb_get`) | 3 (`DEFAULT_POLICY`) | 1 s | 15 s |
| The fence-distance load (`fetch_venue_dimensions`) | 1 | 2 s | 30 s |
| The Savant loaders (`fetch_savant.fetch_csv`) | 2 | 2 s | 180 s |
| BettingPros ([`betting/bettingpros/fetch_odds.py`](../../betting/bettingpros/fetch_odds.py)) | its own setting | its own setting | its own setting |
| `LeagueFeed`: the app's slate and game page, the live service, the venue fill | none | — | 5 s (`SLATE_FEED_TIMEOUT_S`); 10 s in the live service and the venue fill |

**One finished game.** The recipe is `_load_game` in
[`ingest/games/load_games.py`](../../ingest/games/load_games.py). `load_game` and
`reload_game` both run it. The list follows the order of the calls.

1. **Find.** `refresh_seasons` reads the season's schedule once (`season_schedule`).
   `final_games` yields each Final game and skips a moved entry. `_dispatch_game` skips a
   given-up game, and a game already loaded (`game_already_loaded`).
2. **Fetch.** `fetch_game.fetch_game` reads the feed with `hydrate=alignment`. It reads
   both teams' coaches on the game's date, and the batting hand of each new batter.
3. **Parse.** `parse_pitches` returns one dict per pitch. It calls `extract_play_events`
   for the events that are not pitches. It puts the managers and those events on the feed dict.
4. **Write the parent rows.** `ensure_prerequisites` writes each row a pitch row points
   at, in foreign-key order: `raw.venues`, `raw.teams`, `raw.players`, `raw.managers`,
   `raw.games`. Then it writes `raw.game_lineups`, the box (`raw.game_player_stats`) and
   the pen listing (`raw.game_bullpen`), from the feed in hand.
5. **Check.** `process_and_insert` calls `check_rows`. That function builds each pitch
   row (`_build_row_dict`) and checks it (`_validate_row`). A hard error refuses the
   row. A warning keeps the row and sets `data_quality_flag`.
6. **Write the game's rows.** `batch_insert` writes the game in one transaction. The
   transaction holds the play events, the pitch rows, the error ledger and the ingest ledger.
7. **Record.** `record_freshness` updates `raw.etl_data_freshness`. `_dispatch_game`
   adds the game's outcome to the run's counts.

The recipe writes the parent rows before it checks the pitch rows. A refused pitch row
does not stop the game. A reload runs the same recipe; its transaction first deletes the
game's pitch rows and play events.

**The nightly command.** The `nightly-finals` job runs `python -m ingest.games.load_games`
at 07:00 UTC, in the `jobs` container. The command sweeps last season and this season
(UTC). `--seasons` names other seasons. Each season costs one schedule read, and one
quick check per Final game. A night with no new game fetches no feed. The command exits 1
when a game failed in this run, else 0. The operations page describes the job and its
wrappers ([Operations](operations.md)).

**The failed-load record and the give-up rule.** A failed load leaves no pitch row. The
parent rows it wrote before the failure stay. `record_failed_load` then writes a
failed-load record, in a transaction of its own. A second failure on the same UTC day
adds no count to `attempts`. After `GIVE_UP_AFTER` (3) days the season sweep skips the
game. An ERROR line names the game on the day it reaches the limit. A WARNING line names
every given-up game of the season on each later run. `--retry-failed` tries the given-up
games again. A given-up game does not fail the run.

**The stop on failures in a row.** `_dispatch_game` contains one game's failure, so one
bad feed never stops a run. The failure streak holds each failed load until the streak
ends. The next game that loads, or that the loader skips as loaded, ends the streak and
writes the held records. The end of a schedule writes them too.
`CONSECUTIVE_FAILURE_LIMIT` (5) failures in a row stop the run with a `RuntimeError`.
That streak writes no failed-load record: an outage never counts against the games it hit.

**The bullpen load.** `python -m ingest.bullpens.load_bullpen_availability` records which
pitchers each team could use in each game. `compute_bullpen_workload` reads each
pitcher's rest and recent pitches from `raw.pitches`. `_group_by_game` groups those
records by game and builds each pitcher's timeline of appearances. For each game, the
fetch step reads the schedule and both teams' rosters on the game's date. `build_rows`
makes one row per roster pitcher, and `decide` says whether he could pitch. `_persist`
upserts the rows. A failed read stores nothing for that game, and the run goes on. The
command exits 1 when a game failed.

The `nightly-bullpen` job runs the command with `--missing` at 07:30 UTC. It loads only
the games of last season and this one that have no rows. A failed game has none, so the
next night loads it again. A game loaded late changes the recent pitches of its arms, so
the run also builds again the stored games of its two teams in the next 3 days.

**The nightly Savant load.** The `nightly-savant` job runs
`python -m ingest.savant.load_nightly` at 07:30 UTC, all year. Its find step asks the
database what is missing, for last season and this one:

- **The pitch tracking:** every day with a regular-season game that has fewer tracking
  rows than pitches, and every game day of the last 3 days. Savant can fill a pitch's
  measurements after its row exists.
- **The twelve boards and the sprint speeds:** each season whose last pull ran less than
  2 days after its last regular-season game. In season that is every night.

In the offseason the find step names nothing, so the job reads no Savant page. Each day
and each season of a board is one transaction. A failed part logs an error, and the run
goes on. The pitch search and the leaderboards are two services. Three parts in a row that
get no answer from one service skip the rest of its parts, because the 08:00 rebuild waits
for this job. The command exits 1 when a part failed, or when an older game is still short
of pitches.

**The three Savant loads by hand.** Each load fetches a CSV, checks it, types each row and
upserts the rows. The leaderboard run first probes each board's season parameter. For
each season it makes one pull per split, checks each row's season and drops the unknown
players. One transaction holds the whole run. The pitch-tracking run asks for one day per
request, and a day at the 25,000-row cap fails it. It commits every ten days. The
sprint-speed run makes one pull per season, in one transaction.

**The two park loads.** The bundle build calls `write_venue_dimensions`. The function
reads the venues of each season of the pool window, and merges them over a stored JSON
file. A failed season keeps the last copy. `fill_missing_venues` finds the `raw.games`
rows with no venue and asks the schedule for each. It writes a venue that `raw.venues`
holds, and logs the run in `raw.pipeline_run_log`.

**Docker.** [docker-compose.yml](../../docker-compose.yml) mounts `./ingest` into the
`app`, `live` and `jobs` services, and the image copies it too. An edit reaches those
containers without an image rebuild. A scheduled job runs the mounted copy at its next start.

### Who runs each loader, and what it writes

| Command | Started by | Writes |
|---|---|---|
| `python -m ingest.games.load_games` | the `nightly-finals` job at 07:00 UTC ([`deploy/ofelia/config.ini`](../../deploy/ofelia/config.ini)); the nightly rebuild, when the finals load did not run that day ([`wait_for_ingest.sh`](../../operations/jobs/wait_for_ingest.sh)); a person (`make ingest-catch-up`) | `raw.venues`, `raw.teams`, `raw.players`, `raw.managers`, `raw.games`, `raw.game_lineups`, `raw.game_player_stats`, `raw.game_bullpen`, `raw.play_events`, `raw.pitches`, `raw.etl_errors`, `raw.etl_game_ingest`, `raw.etl_data_freshness` |
| `python -m ingest.games.backfill_box_scores` | a person | `raw.game_player_stats`, `raw.game_bullpen` |
| `python ingest/games/repair_games.py` | a person, on the host | the game loader's tables, through `reload_game`; `raw.venues` with `--refresh-venues` |
| `python ingest/games/reload_seasons.py` | a person, on the host | the game loader's tables, through `refresh_seasons`; `.sweep_progress/<season>.txt` |
| `python -m ingest.bullpens.load_bullpen_availability` | the `nightly-bullpen` job at 07:30 UTC, with `--missing`; a person | `raw.game_bullpen_availability` |
| `write_venue_dimensions` (no command) | the bundle build (`build_park_geometry` in [`bundle/export_park_geometry.py`](../../bundle/export_park_geometry.py)) | `venue_dimensions.json` in the bundle folder; no table |
| `python -m ingest.parks.fill_missing_venues` | a person | `raw.games.venue_id`, `raw.pipeline_run_log` |
| `python -m ingest.savant.load_nightly` | the `nightly-savant` job at 07:30 UTC | `raw.savant_pitch_tracking`, the twelve `raw.savant_*` board tables, `raw.sprint_speed` |
| `python -m ingest.savant.load_leaderboards` | a person | the twelve `raw.savant_*` board tables |
| `python -m ingest.savant.load_pitch_tracking` | a person | `raw.savant_pitch_tracking` |
| `python -m ingest.savant.load_sprint_speed` | a person | `raw.sprint_speed` |
| `build_live_state`, `write_live_state`, `write_live_game_row`, `write_schedule_fields`, `record_first_pitch` (no command) | the live service ([Live service](live.md)) | `sim.lineup_state`; `raw.games` |
| `load_preview_lineup`, `load_live_lineup` (no command) | the live service | `raw.game_lineups`, `raw.players` |

The first data load of a new stack runs five of these commands by hand
([WORKFLOW.md](../../WORKFLOW.md)). Every loader that writes Postgres reads its address
from `BASEBALL_DB_DSN`. No loader has a default password
([the database page](database.md#dbdsnpy)).

## The shared files

`ingest/__init__.py` holds the package docstring only: the six steps and one line per
part. Import every name from its own module.

### `ingest/convert_values.py`

[Source](../../ingest/convert_values.py) · 88 lines · Tests: [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py), [test_etl_historical_loader.py](../../tests/unit/ingest/test_etl_historical_loader.py), [test_bullpen_availability.py](../../tests/unit/ingest/test_bullpen_availability.py)

A part of the check step: a feed value becomes a typed value. An empty string, None and a
NaN float all read as None.

| Function | What it does | Called by |
|---|---|---|
| `to_float`, `to_int`, `to_bool`, `to_str` | A value as a float, an int, a bool or a stripped string. `to_int` goes through `float`, so the text `"3.0"` reads 3. | `check_pitch_rows._build_row_dict`; `check_savant_rows.py`; `to_str` also `parse_game_details.py` |
| `int_or_none` | A value as an int. A text reads only when it is a whole number: `"3.0"` reads None. A float loses its fraction. | `ingest/mlb/schedule.py`, `ingest/mlb/game_feed.py`, `decide_availability.build_rows` |
| `int_or_zero` | `int_or_none`, with 0 for a missing value. | `parse_box_score.parse_boxscore` |
| `to_utc` | A datetime or an ISO 8601 text as a datetime with a zone. A value with no zone is UTC. | `betting/validate_odds.py`, `betting/load_odds_to_db.py`, `betting/load_current_odds.py` |

**Watch out:** the two integer converters differ on purpose. The Savant CSV files and the
pitch feed need `to_int`. The schedule, the box and the bullpen load need `int_or_none`.
Every other part of the program imports its number converters from this file too: the
odds provider, the replay store, the simulation set-up and the API. No other module
defines one.

### `ingest/command_log.py`

[Source](../../ingest/command_log.py) · 14 lines · Tests: [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py)

A part of the record step: the one log format of six load commands.

| Function | What it does | Called by |
|---|---|---|
| `set_up_command_log` | Sends INFO and above to the console. Each line carries its time and its level. | `load_games.main`, `backfill_box_scores.main`, the child process of `reload_seasons.py`, the `main` of each of the three Savant run files |

**Watch out:** `repair_games.py`, the bullpen load and the venue fill set up their own log.

## The MLB Stats API: `ingest/mlb/`

The three files are not a loader. They hold the reads and the parsers that the loaders
and the other parts share. `ingest/mlb/__init__.py` lists them.

### `ingest/mlb/client.py`

[Source](../../ingest/mlb/client.py) · 272 lines · Tests: [test_mlb_client.py](../../tests/unit/ingest/test_mlb_client.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py), [test_savant_loader.py](../../tests/unit/ingest/test_savant_loader.py), [test_boxscore_ingest.py](../../tests/unit/ingest/test_boxscore_ingest.py), [test_park_geometry_builder.py](../../tests/unit/bundle/test_park_geometry_builder.py)

The fetch step of every loader ends here. The file holds the endpoint addresses, the
sync GET with its retry rule, and the async reader. `LeagueFeed` is the one class of the
folder that holds something alive: an HTTP session.

| Function | What it does | Called by |
|---|---|---|
| `MLB_BASE`, `API_V1`, `SCHEDULE_URL`, `GAME_FEED_URL`, `PEOPLE_URL`, `VENUES_URL`, `VENUE_URL`, `COACHES_URL` | The endpoint addresses. | every reader of the league |
| `game_feed_url` | One game's feed address; `alignment=True` adds `hydrate=alignment`. | `fetch_game.fetch_feed` (with the fielders); the live follower's `_fetch_feed` and the lineup load (without) |
| `RetryPolicy`, `DEFAULT_POLICY` | How a read retries: `retries` after the first attempt, `first_wait_s` and `cap_s`. The wait before retry *n* is `first_wait_s × 2^(n−1)`. A numeric `Retry-After` on a 429 or a 503 sets a floor. `cap_s` (60 seconds by default) sets a ceiling. `DEFAULT_POLICY` is three retries, the first after one second. | each caller (the policy table above); `DEFAULT_POLICY`: `fetch_rosters._mlb_get` |
| `is_transient`, `retry_after_s` | For an HTTP error: true for 408, 425, 429 and every 5xx. For any other error: true for an `OSError` or an `http.client.HTTPException`. `retry_after_s` gives the numeric `Retry-After` of a 429 or a 503. | `get`; `RetryPolicy.wait_s` |
| `get`, `get_json` | One sync GET on `urllib`, with the retry rule. `get` returns a `Response`; `get_json` returns the parsed body. Each retry logs one INFO line, without the query string. After the last retry, the original error reaches the caller unchanged. A list value repeats its key in the query. `describe` cleans an error text: the odds reads take their key out. | `get`: `fetch_game._http_get`, `fetch_savant.fetch_csv`. `get_json`: `backfill_box_scores._mlb_get`, `fetch_rosters._mlb_get`, `load_fence_distances.fetch_venue_dimensions`, `fetch_odds.BettingProsOddsProvider._http_get_json` |
| `LeagueFeed` | The async reader over one `aiohttp` session, opened on the first read. `get_json` reads any address. `schedule_payload` reads the schedule. `game_feed_payload` reads one feed with `hydrate=alignment`. A status of 400 or above raises `aiohttp.ClientResponseError`. With no time-out from the caller, it reads `SLATE_FEED_TIMEOUT_S` (default 5 seconds). | `api/app/main.py` (`app.state.league_feed`, for the slate and the game page), `LiveIngestionPipeline.start`, `fill_missing_venues` |
| `Response`, `log_target`, `_decode_body` | A successful answer; a URL's host and path for a log line; a body decoded with its declared charset. | `get`; `log_target` also `betting/bettingpros/fetch_odds.py` (`_describe_error`) |

**Watch out:** `get` with no `policy` makes ONE attempt: `RetryPolicy()` has zero
retries. `LeagueFeed` never retries, so its caller handles a failure. A body that is not
JSON raises at once. Keep the sync GET on `urllib`: with `requests`, a long reload sweep
crashes with a memory fault. `urllib` asks for an uncompressed body, so the client has no
gunzip step. [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py)
(`TestHttpHygiene`) fails when another file of `ingest/` calls `urlopen` or
`requests.get`. It fails too when any file of `ingest/` imports `requests`.

### `ingest/mlb/schedule.py`

[Source](../../ingest/mlb/schedule.py) · 359 lines · Tests: [test_schedule_client.py](../../tests/unit/ingest/test_schedule_client.py), [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py), [test_odds_matcher.py](../../tests/unit/betting/test_odds_matcher.py)

The one parser of the league schedule, and the one status mapper. The day slate takes its
games from the schedule, not from the database (owner ruling 2026-08-29). The parser is
pure: it reads no network and no database. The tests run it on recorded answers in
`tests/fixtures/mlb_schedule/`.

| Function | What it does | Called by |
|---|---|---|
| `ScheduleGame`, `ScheduleTeam`, `SchedulePlayer` | The records of one game as the slate needs it. They hold the teams, their records and scores, the probable pitchers and the posted lineups. They also hold the start, the state, the venue and a live game's inning. `lineups_posted` is true when both batting orders are in. | the slate route, `ingest/lineups/load_posted_lineups.py`, the live service |
| `parse_schedule`, `parse_game` | One schedule answer to `ScheduleGame` records. `parse_schedule` logs and skips a malformed entry, so one bad entry never fails the day. | `parse_schedule`: `api/routes/slate.py`. `parse_game`: `parse_schedule`, `load_posted_lineups.py`, `write_parent_rows.write_schedule_fields` |
| `card_state_of`, `card_state`, `card_state_from_raw` | The four card states the slate draws: `scheduled`, `live`, `final`, `postponed`. `card_state_from_raw` maps a stored `raw.games.status` when the schedule read fails. | `card_state_of`: `card_state`, `game_feed.feed_state`. `card_state`: `games_slate.py`, `load_posted_lineups.py`. `card_state_from_raw`: `games_slate.py` |
| `schedule_params` | The query of one schedule request: every type in `GAME_TYPES`, the date window and the hydrate (`DEFAULT_HYDRATE`). | `LeagueFeed.schedule_payload`, `LiveIngestionPipeline._sync_live_games` |
| `is_postponed`, `was_moved` | `is_postponed`: the detailed state starts with "Postponed", or the coded state is `D`. `was_moved`: a moved entry. The entry the game moved TO does not match. | `is_postponed`: `played_index`, `fetch_odds.py`, `game_facts_may_be_stale`. `was_moved`: `find_missing_games.final_games`, `LiveIngestionPipeline._sync_live_games`, `game_facts_may_be_stale` |
| `game_facts_may_be_stale` | True when facts read earlier about the entry's game may be old: a moved or postponed entry, or a made-up or resumed game before its first pitch. | `LiveIngestionPipeline._forget_moved_game` |
| `schedule_entries`, `played_index` | Every `(date, game)` entry of one answer; the index of the PLAYED entry of a game the schedule lists twice. The played entry is the first that is not postponed. | `fetch_odds.py`; `fetch_rosters._resolve_game_meta` |
| `_date`, `_datetime`, `_player`, `_team` | The small parsers of one entry. | `parse_game` |

**Watch out:** the league marks a postponed game `abstractGameState = "Final"`, so
`card_state_of` reads the coded state first. The card shows a suspended game as
postponed, but `is_postponed` does not: MLB marks both entries of a suspended game
"Final". `GAME_TYPES` here holds `C`. The game loader's own list leaves `C` out, because
the `raw.games` CHECK refuses it.

### `ingest/mlb/game_feed.py`

[Source](../../ingest/mlb/game_feed.py) · 689 lines · Tests: [test_game_feed.py](../../tests/unit/ingest/test_game_feed.py), [test_starting_position.py](../../tests/unit/ingest/test_starting_position.py), [test_game_page_whatif.py](../../tests/unit/simulation/test_game_page_whatif.py)

The league's per-game feed, turned into plain dicts for the game page. The parsers are
pure. The tests run them on trimmed recorded feeds in `tests/fixtures/mlb_game_feed/`. A
field the feed lacks reads None, and the page hides it.

| Function | What it does | Called by |
|---|---|---|
| `parse_game_feed`, `feed_state` | The slate card's detail: the linescore, both box scores, the posted lineups and the probable pitchers. A live game adds the count, the runners, the fielders, the pitch count and the last play. `feed_state` gives a feed's card state. | `api/routes/game_feed.py` (`/feed`), `api/routes/game_runs.py`, `api/routes/betting.py` |
| `starting_position` | The position a player held when he entered: the first entry of `allPositions`. The box's `position` is his LAST position. A two-way starter who pitches and bats as the designated hitter reads `P`. | `parse_game_details.build_starting_lineup_rows`; this file's box, lineup and roster rows |
| `parse_plays`, `finished_flags`, `batter_finished` | The real game's plate appearances in order, with a name map. `finished_flags` keeps a batter's turn open when his half ends on an out on the bases. | `parse_plays`: `api/routes/game_feed.py` (`/feed/plays`). `finished_flags`: `parse_plays`, `state_at_pa` |
| `state_at_pa`, `PlateAppearanceNotFound` | The game as it stood at the start of one plate appearance. It holds the lineups, the defense, the runners, the score, the pitch counts, the bench and the pen. The "what if" runs start here; `simulation/setup/start_from_play.py` reads the result. The error means a lineup or a starter is not posted, or the plate appearance does not exist. | `api/routes/game_feed.py` (`_start_state`), `api/routes/game_runs.py` |
| `_linescore`, `_batter_row`, `_pitcher_row`, `_box_side`, `_lineup_side`, `_last_play`, `_live`, `_person`, `_roster`, `_hands`, `_defense_of`, `_names`, `_pid`, `_side_of` | The parts of the card and of the start state. | the four parsers above |

**Watch out:** `state_at_pa` needs the feed read with `hydrate=alignment`. Only then does
each pitch carry the fielding side's nine. `LeagueFeed.game_feed_payload` adds it.

## The game loader: `ingest/games/`

The folder loads each finished game, pitch by pitch. `ingest/games/__init__.py` lists the
files by step, and the sections below follow that order. A function that reads or writes
the database takes the connections as its first argument.

### `ingest/games/load_games.py`

[Source](../../ingest/games/load_games.py) · 463 lines · Tests: [test_load_games_sweep.py](../../tests/unit/ingest/test_load_games_sweep.py), [test_etl_historical_loader.py](../../tests/unit/ingest/test_etl_historical_loader.py), [test_etl_reload_game.py](../../tests/unit/ingest/test_etl_reload_game.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_etl_error_ledger.py](../../tests/unit/ingest/test_etl_error_ledger.py), [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py), [test_play_events.py](../../tests/unit/ingest/test_play_events.py)

The run: the recipe for one game, the two loops over a schedule and the command.

| Function | What it does | Called by |
|---|---|---|
| `main` | The command `python -m ingest.games.load_games`. It sweeps last season and this season (`default_seasons`), or the seasons of `--seasons`, one season at a time. `--retry-failed` also tries the given-up games. One failure streak covers all the seasons. It returns 1 when a game failed in this run. | the `nightly-finals` scheduler job; `wait_for_ingest.sh`; `make ingest-catch-up` |
| `refresh_seasons` | Loads every Final game of a range of seasons that is not loaded yet, one schedule read per season. It skips the given-up games and logs their list, unless `retry_failed=True`. `reload=True` sends every game through `reload_game` and ignores that list. | `main`; the child process of `reload_seasons.py` |
| `load_date_range` | Loads every Final game between two dates. The schedule goes out in slices (`window_schedules`). It knows no give-up list. | by hand only |
| `load_game`, `reload_game` | `load_game` loads one game; its pitch insert skips a row that exists. `reload_game` deletes and re-inserts the game's pitch rows and play events in one transaction. It refuses to store fewer rows than it deleted (`ReloadShrinkError`), unless `allow_shrink=True`. | `_dispatch_game`; `reload_game` also `repair_games.py` |
| `_load_game`, `fetch_and_parse_game` | The recipe: fetch and parse, write the parent rows, then check and write the game's rows. | `load_game`, `reload_game` |
| `_load_schedule_dates` | Sends every Final game of a schedule to `_dispatch_game`. At the end it writes the failed-load records that the streak holds. | `load_date_range`, `refresh_seasons` |
| `_dispatch_game` | Loads or reloads one game, and adds its outcome to the run's counts. It skips a given-up game. It contains one game's failure. A failed load (not a reload) joins the failure streak. `CONSECUTIVE_FAILURE_LIMIT` failures in a row drop the held loads and raise `RuntimeError`. | `_load_schedule_dates`; `reload_seasons.py` wraps it |

A run returns six counts: `attempted`, `loaded`, `failed`, `skipped` (already loaded),
`given_up` and `rows_written`. A call of `refresh_seasons` or `load_date_range` with no
`streak` starts a new failure streak. The command needs `BASEBALL_DB_DSN`.

**Watch out:** `load_game` cannot repair loaded data. Its insert carries
`ON CONFLICT ... DO NOTHING`, so a rerun after a parser fix writes nothing. Use
`reload_game`, or `reload=True` on a range load. A given-up game of an older season needs
`--seasons <year> --retry-failed`. `refresh_seasons` takes its default end year from the
local date; `main` takes its seasons from the UTC date. The child process of
`reload_seasons.py` replaces `_dispatch_game` on this module by name. A change to its
name or its parameters needs the same change in that child's text.

### `ingest/games/find_missing_games.py`

[Source](../../ingest/games/find_missing_games.py) · 162 lines · Tests: [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py), [test_etl_schedule_final_filter.py](../../tests/unit/ingest/test_etl_schedule_final_filter.py), [test_load_games_sweep.py](../../tests/unit/ingest/test_load_games_sweep.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_etl_historical_loader.py](../../tests/unit/ingest/test_etl_historical_loader.py)

Step 1, find. The schedule names the Final games. The ingest ledger and `raw.pitches` say
which of them are loaded, and which are given up.

| Function | What it does | Called by |
|---|---|---|
| `default_seasons` | Last season and this one. Last season stays in the sweep, so a late game still loads after New Year's Day. | `load_games.main` |
| `season_schedule`, `window_schedules` | One season's schedule; a date window's schedule, slice by slice. Both ask for the types of `GAME_TYPES` (`R`, `F`, `D`, `L`, `W`, `P`). `window_schedules` warns when a slice's answer stops short. | `refresh_seasons`; `load_date_range` |
| `final_games` | Yields `(game_pk, season)` for each Final game. It skips a moved entry, and every game that is not Final. | `load_games._load_schedule_dates` |
| `game_already_loaded` | True when the game has a pitch row, or a `loaded` or `empty` outcome in the ingest ledger. | `load_games._dispatch_game` |
| `given_up_games` | The given-up games of one season. | `refresh_seasons` |
| `_date_chunks`, `_schedule_game_is_final` | The slices of a date range, each at most 364 days from start to end; the Final test of one entry. | `window_schedules`; `final_games` |

**Watch out:** the schedule endpoint cuts a window wider than a year and still answers
HTTP 200. A cut answer looks like a stretch with no games. A game loaded while in
progress reads as loaded, and no later run completes it; so the loader takes Final games only.

### `ingest/games/fetch_game.py`

[Source](../../ingest/games/fetch_game.py) · 149 lines · Tests: [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py), [test_mlb_client.py](../../tests/unit/ingest/test_mlb_client.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_etl_ensure_rows.py](../../tests/unit/ingest/test_etl_ensure_rows.py)

Step 2, fetch. Every read of the game loader, each with the loader's retry policy.

| Function | What it does | Called by |
|---|---|---|
| `_http_get`, `_get_json` | One GET through the MLB client with `_POLICY` (nine retries, the first after two seconds) and `HTTP_TIMEOUT_S` (30 seconds). `_get_json` parses the JSON. They are the two seams of the loader. | every read of this file |
| `fetch_schedule` | One schedule request; its date entries. | `find_missing_games.season_schedule`, `window_schedules` |
| `fetch_game`, `FetchedGame` | Everything the parser needs for one game, as one record. The order is the feed, the home coaches, the away coaches, then each batter's hand. | `load_games.fetch_and_parse_game` |
| `fetch_feed`, `fetch_coaches`, `fetch_batter_hands` | The feed with `hydrate=alignment`; a team's coaches on the game's date; the batting hand of each batter the cache lacks. | `fetch_game` |
| `fetch_venue` | One park, as `(dimensions, venue)`. The dimensions come from Savant's park-factor page for the season, else from the park's own Savant page. The venue is the MLB record. | `write_parent_rows.ensure_venue` |
| `fetch_person` | One person's MLB record. | `write_parent_rows.ensure_players` |

**Watch out:** the tests patch `_get_json` and `_http_get` on this module. Every read of
the loader must go through them. The cache of batter hands lives for one run. `fetch_venue`
raises `SavantScrapeError` when a Savant page changes its shape.

### `ingest/games/parse_pitches.py`

[Source](../../ingest/games/parse_pitches.py) · 560 lines · Tests: [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py)

Step 3, parse. One game's feed becomes one dict per pitch. The file reads no network.

| Function | What it does | Called by |
|---|---|---|
| `parse_pitches` | Walks every play and every pitch of the feed. Each dict holds the count, the pitch's physics, the batted ball and the nine fielders. It also holds the runners before and after, the runs, the outs and the fielding credits. The function puts the managers under `_managers` and the non-pitch events under `_play_events` on the feed dict. | `load_games.fetch_and_parse_game` |
| `_MAX_ASSIST_SLOTS`, `_MAX_PUTOUT_SLOTS`, `_MAX_THROWING_ERROR_SLOTS` | 5, 3 and 2: the credit columns of `raw.pitches`. A credit past the last column sets `field_assist_6_plus`. | `parse_pitches` |

The rules of the parse:

* The plate appearance's number is the feed's `atBatIndex` plus 1.
* The outs entering a play come from the payload, not from a running sum.
* `outs_on_pitch` counts the runner outs that the feed keys to this pitch's own index.
* The plate appearance's result (`event`) goes on its last pitch only.
* A substitution flag goes on the first pitch after the substitution, and on no other pitch.
* The automatic runner of an extra inning is on second from the half's first pitch.
* `spray_angle` stays NULL for a ball that lands behind home plate.

**Watch out:** the parser reads many feed keys with no guard, so a malformed feed raises.
`_dispatch_game` contains that failure. A runner out on an `other_out` or `wild_pitch`
action that does not end the plate appearance reaches no table. The parser uses
`math.atan`: numpy loads its math libraries into every load process.

### `ingest/games/parse_play_events.py`

[Source](../../ingest/games/parse_play_events.py) · 365 lines · Tests: [test_play_events.py](../../tests/unit/ingest/test_play_events.py)

Step 3, parse. The events a pitch row cannot hold: pickoff throws and their outcomes,
step-offs, balks and intentional walks. An intentional walk has no pitch, so without this
file the database holds no intentional walk. The file is pure.

| Function | What it does | Called by |
|---|---|---|
| `extract_play_events` | One `raw.play_events` row per non-pitch event of one play. It joins each pickoff event to the runner movement at the same index. It names the pitcher who threw, a change in the middle of the plate appearance included. It builds an intentional walk's row from the play's result. | `parse_pitches` |
| `_pickoff_runners`, `_credits`, `_action_pickoff_kind`, `_base_of`, `_runners_state` | The pickoff runner movements by index; the first putout and assist; the kind of a pickoff outcome; the base a text names; the bases as three bits. | `extract_play_events` |

**Watch out:** each signal lives in an unexpected place in the feed. A pickoff throw is
`type == "pickoff"` with an empty event type. A pickoff OUT lives on the runner entry.
The feed writes home as `4B`. An intentional walk's row takes the index −1. The caller
passes the bases, the outs and the score entering the play: the file cannot derive them.

### `ingest/games/parse_game_details.py`

[Source](../../ingest/games/parse_game_details.py) · 240 lines · Tests: [test_etl_starting_lineups.py](../../tests/unit/ingest/test_etl_starting_lineups.py), [test_starting_position.py](../../tests/unit/ingest/test_starting_position.py), [test_venue_resolution.py](../../tests/unit/ingest/test_venue_resolution.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_etl_historical_loader.py](../../tests/unit/ingest/test_etl_historical_loader.py)

Step 3, parse. The small values of a game's feed.

| Function | What it does | Called by |
|---|---|---|
| `_manager_from_coaches` | A team's manager from its coaches: the acting manager, then the manager, then the bench coach. With none of them it returns `("", "")`. | `parse_pitches` |
| `parse_height` | A height string (`6' 2"` or `6-2`) in inches, or None. | `write_parent_rows.ensure_players`; `ingest/lineups/load_posted_lineups.py` |
| `_parse_wind`, `_map_game_status` | The feed's wind string (`"8 mph, L To R"`) as `(speed, direction)`; `"Calm"` reads `(0, "Calm")`. The feed's or a schedule entry's state as a `raw.games.status` value; the coded states `D`, `T` and `C` win over the abstract state, which reads "Final" for a postponed game. | `write_parent_rows.ensure_game`, `write_live_game_row` |
| `build_starting_lineup_rows` | Both starting lineups from the feed's box, as `raw.game_lineups` tuples. Each starter sits at the position he held at first pitch (`starting_position`). The starting pitcher joins with a NULL batting order when he does not bat. | `write_parent_rows.ensure_game_lineups`; `ingest/lineups/load_posted_lineups.py`; `api/routes/game_feed.py` |
| `_resolve_venue`, `_resolve_venue_id`, `MissingVenueError` | The `(id, name)` of the venue where the game was PLAYED: from `gameData.venue`, else from `_VENUE_OVERRIDES`. Else the error, with the steps to fix it. | `_resolve_venue`: `parse_pitches`. `_resolve_venue_id`: `write_parent_rows.ensure_prerequisites`, `ensure_game` |
| `_first_nonblank` | The first candidate that is a non-blank string. | `write_parent_rows.ensure_venue` |

**Watch out:** `_manager_from_coaches` has no fallback to the first coach listed. That
coach is usually a pitching coach, and a wrong id reaches every pitch row, `raw.games` and
`raw.managers`. Never fall back to `teams.home.venue` either. For a neutral-site game it
is the home team's regular park. A wrong venue id passes the NOT NULL and the foreign
key. It then distorts that park's park factor with no error.

### `ingest/games/parse_box_score.py`

[Source](../../ingest/games/parse_box_score.py) · 291 lines · Tests: [test_boxscore_ingest.py](../../tests/unit/ingest/test_boxscore_ingest.py), [test_game_bullpen_listing.py](../../tests/unit/ingest/test_game_bullpen_listing.py), [test_boxscore_reader.py](../../tests/unit/simulation/test_boxscore_reader.py), [test_accuracy_comparison_props.py](../../tests/unit/validation/test_accuracy_comparison_props.py)

Step 3, parse. The box is the truth a sportsbook grades a player prop on (owner decision
2026-09-12). A player who did not play has no row, so the book voids his bet. The file is pure.

| Function | What it does | Called by |
|---|---|---|
| `parse_boxscore` | A box's `teams` block to one `PlayerGameStats` per player whose batting or pitching block is not empty. The box endpoint and the feed share this shape. | `write_parent_rows.ensure_game_player_stats`; `backfill_box_scores.backfill_game` |
| `parse_bullpen_listing` | The pen listing, as `BullpenListing` rows. The first pitcher reads `started`, the other pitchers `pitched`, the rest of the pen `bullpen`. | the same two |
| `side_team_id`, `_batting_order` | A side's team id from the box, else the caller's id from `raw.games`. The lineup slot of a `battingOrder` code: `701` reads 7. | `side_team_id`: the two parsers. `_batting_order`: `parse_boxscore` |
| `PlayerGameStats`, `BullpenListing`, `COLUMNS`, `BULLPEN_COLUMNS` | The records of one `raw.game_player_stats` row and one `raw.game_bullpen` row. The insert columns derive from the records' fields. | the two parsers; `write_box_score.py` |
| `BATTING_FIELDS`, `PITCHING_FIELDS` | The box's field names to the columns. | `parse_boxscore` |

**Watch out:** `position_code` here is the box's `position`: the player's LAST position
in the game. A side with no team id in the box and none from the caller gets no rows.

### `ingest/games/parse_live_state.py`

[Source](../../ingest/games/parse_live_state.py) · 469 lines · Tests: [test_live_pipeline.py](../../tests/unit/live/test_live_pipeline.py), [test_live_pipeline_bugs.py](../../tests/unit/ingest/test_live_pipeline_bugs.py), [test_live_game_state_builder.py](../../tests/unit/ingest/test_live_game_state_builder.py)

Step 3, parse, for the live service. One live game's feed into the `game_state` dict that
`sim.lineup_state` stores and the browsers receive. The follower keeps one `PlayHistory`
per game, so each refresh parses only the plays that are new.

| Function | What it does | Called by |
|---|---|---|
| `build_live_state` | The whole state: the inning, the count, the outs, the runners, the score, the batter and the pitcher, both lineups, bullpens and benches, the play history and the line score. The pitcher comes from the current play's matchup, else the line score's defense, else the last play. | `LiveIngestionPipeline._refresh_game_state`; the live app's resimulate route |
| `PlayHistory` | The record the follower keeps per game: the history so far, the highest at-bat index parsed, the game's date. | `build_live_state`, `parse_play_history` |
| `parse_roster` | One team's lineup (the box's batting order), bullpen and bench. A pitcher is available when he has not thrown today, or when he has a day of rest and fewer than 30 pitches today. | `build_live_state` |
| `batch_days_rest` | Each bullpen pitcher's days of rest, from one query of `raw.pitches` per team, counted to the game's date. A failed query returns an empty dict. | `parse_roster` |
| `infer_role` | `SP` (4 innings or more), `Opener` (fewer, with 9 batters or more), `MRP` (an inning or more), else `RP`. | `parse_roster` |
| `parse_play_history`, `history_entry` | The plays after the last index parsed join the history; the play in progress is replaced each time. One play's entry: the at-bat, the batter, the pitcher, the event and each pitch. | `build_live_state` |
| `parse_linescore` | The runs of each inning, and the runs, hits and errors of each side. | `build_live_state` |

**Watch out:** `PlayHistory.game_date` is set on the first refresh and read by nothing.
The days of rest count to the date of each feed.

### `ingest/games/check_pitch_rows.py`

[Source](../../ingest/games/check_pitch_rows.py) · 451 lines · Tests: [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py), [test_etl_historical_loader.py](../../tests/unit/ingest/test_etl_historical_loader.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_etl_reload_game.py](../../tests/unit/ingest/test_etl_reload_game.py), [test_release_speed_bounds.py](../../tests/unit/ingest/test_release_speed_bounds.py)

Step 4, check. One `raw.pitches` row: the name map, the row builder and the two-tier check.

| Function | What it does | Called by |
|---|---|---|
| `check_rows` | Converts and checks every parsed pitch of one game. It returns the rows to write, the refused rows with their errors, and the count of flagged rows. It logs each warning and each refused row. | `write_game_rows.process_and_insert` |
| `_build_row_dict` | One parsed pitch to a dict keyed by the columns. An empty string becomes None, and each value takes its column's type. | `check_rows` |
| `_validate_row`, `ValidationResult` | The two-tier check and its result. A hard error refuses the row. A warning keeps the row with `data_quality_flag = TRUE`. | `check_rows` |
| `COLUMN_RENAME`, `HALF_INNING_MAP` | The parser's names to the column names; `top` and `bottom` to `Top` and `Bot`. | `_build_row_dict` |
| `ALWAYS_REQUIRED`, `IN_PLAY_REQUIRED` | The columns every pitch must fill; the columns an in-play pitch (type `X`, `D` or `E`) must fill. | `_validate_row` |

| Tier | The rules |
|---|---|
| Hard error | A missing key or required column. A half inning that is not `Top` or `Bot`. An inning outside 1 to 30. Balls outside 0 to 3; strikes or outs outside 0 to 2. A steal success with no attempt. A hand outside its set. A launch speed outside 0 to 130. A launch angle outside −90 to 90. A spin axis outside 0 to 360. A zone outside 1 to 14. |
| Warning | An in-play pitch with no launch speed, launch angle or batted-ball type. A release speed outside 50 to 110 mph. A launch speed above 125 mph. An induced vertical break outside ±25 inches. |

**Watch out:** the hard errors mirror the database's CHECK ranges. A value outside a CHECK
fails the whole game's insert, so it is a hard error, never a warning. The warning
bands must match the `raw.flag_pitch_quality()` trigger. A change to a band needs a
migration and an edit of `db/schemas/01_postgres_schema.sql`.

### `ingest/games/write_parent_rows.py`

[Source](../../ingest/games/write_parent_rows.py) · 922 lines · Tests: [test_etl_ensure_rows.py](../../tests/unit/ingest/test_etl_ensure_rows.py), [test_venue_resolution.py](../../tests/unit/ingest/test_venue_resolution.py), [test_boxscore_ingest.py](../../tests/unit/ingest/test_boxscore_ingest.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_etl_historical_loader.py](../../tests/unit/ingest/test_etl_historical_loader.py)

Step 5, write. The rows a game's pitches point at, then the starting lineups and the box.
The live service's writes of the game row sit at the end of the file (the second table).

| Function | What it does | Called by |
|---|---|---|
| `ensure_prerequisites` | Calls the seven functions below, in this order. Each step asks the database first and fetches only what is missing. | `load_games._load_game` |
| `ensure_venue` | Upserts a missing venue-season. The fence distances and wall heights come from Savant. The location, surface and roof come from the MLB venue record. `force=True` skips the existence test and fetches again. On a conflict it updates the name, the surface, the roof, the elevation and the five distances only. | `ensure_prerequisites`, `ensure_teams`, `repair_games._refresh_venues` |
| `ensure_teams` | Upserts each of the two teams that has no row for the season. It first makes sure the team's home park exists. It writes `NL` for a league name without "American", and `AL East` for a division name it does not know. | `ensure_prerequisites` |
| `ensure_players` | Upserts every player of the game's box. The person record comes from the feed, then the box, then `fetch_person`. The function skips a player whose batting or throwing hand stays unknown; it never guesses. `player_row` builds each row: `primary_position` is the player's primary position from his person record. | `ensure_prerequisites` |
| `ensure_managers` | Inserts each of the two managers that has no row for the season. A new manager closes the active stint of the team's incumbent on the game's date. | `ensure_prerequisites` |
| `player_row`, `PLAYER_UPSERT_SQL_PSYCOPG2`, `PLAYER_UPSERT_SQL_ASYNCPG` | One `raw.players` row from a league person record (the feed's or the people endpoint's), with its dates as `date` values; None when a hand is unknown. One upsert in each driver's form: a conflict refreshes the name, the hands and the position and keeps a stored birth date, height, weight and debut date. | `ensure_players`; the live lineup load's `_ensure_players` |
| `ensure_game` | Upserts the `raw.games` row: the venue, the teams, the type, the status and the weather. A Final game adds the final score, the inning scores and the winning, losing and save pitchers. On a conflict it overwrites the season, the date, the type and the status. Every other column keeps its stored value when the new value is NULL. | `ensure_prerequisites` |
| `ensure_game_lineups` | Inserts both starting lineups. It first deletes the game's rows that are not from the box (`source <> 'box'`). The final box then replaces a published or projected lineup. | `ensure_prerequisites` |
| `ensure_game_player_stats` | Upserts the box and the pen listing from the feed in hand, in one transaction. A savepoint, a rollback mark inside the transaction, guards the pen listing. A bad listing never costs the box rows their commit. A failure logs a warning and never fails the game load. | `ensure_prerequisites` |

The live service's game row, through asyncpg:

| Function | What it does | Called by |
|---|---|---|
| `write_live_game_row` | Upserts the `raw.games` row from a schedule entry: the official date, the season (else the date's year), the type, the status by the game loader's rule (`_map_game_status`), the venue (NULL when absent) and the teams. It sends the game loader's insert (`LIVE_GAME_ROW_SQL_ASYNCPG`, NULL for what an entry lacks) with its own conflict rule: a stored game changes its status only. Then it calls `write_schedule_fields`. | `LiveIngestionPipeline._upsert_game_record` |
| `write_schedule_fields`, `ScheduleColumns` | The schedule's fields (Alembic 0029): the start, the double-header fields, the detailed state and the probable pitchers. It probes once for the columns and keeps the answer in the record. A failure logs at debug level and never costs the game row. | `write_live_game_row` |
| `record_first_pitch` | `raw.games.first_pitch_at`, the first time the live service sees the game Live. The first write wins. | `LiveIngestionPipeline._sync_live_games` |

**Watch out:** `ensure_managers` writes only a manager with no row for the season. A
manager who has a row gets no write, so a closed stint stays closed when he returns. The
lineup insert carries `ON CONFLICT ... DO NOTHING`: a reload leaves a stored box row as
it is. The two game-row statements share one insert (`_GAME_ROW_INSERT`); the game
loader overwrites the identity columns on a conflict, the live service only the status.

### `ingest/games/write_box_score.py`

[Source](../../ingest/games/write_box_score.py) · 105 lines · Tests: [test_boxscore_ingest.py](../../tests/unit/ingest/test_boxscore_ingest.py), [test_game_bullpen_listing.py](../../tests/unit/ingest/test_game_bullpen_listing.py)

Step 5, write. The upserts of the box rows and the pen listing, for two database drivers.

| Function | What it does | Called by |
|---|---|---|
| `persist`, `persist_bullpen` | Upsert the player rows, or the listing rows, through asyncpg. A conflict on `(game_pk, player_id)`, or on `(game_pk, pitcher_id)`, refreshes the row and sets `fetched_at`. | `backfill_box_scores.backfill_game` |
| `persist_sync`, `persist_bullpen_sync` | The same on a psycopg2 cursor. The caller commits. | `write_parent_rows.ensure_game_player_stats` |
| `_upsert_sql`, `_asyncpg_marks`, `_write_async`, `_write_sync` | The one statement builder, the `$n` placeholders and the two batch writers. | the four functions above |

### `ingest/games/write_game_rows.py`

[Source](../../ingest/games/write_game_rows.py) · 392 lines · Tests: [test_etl_reload_game.py](../../tests/unit/ingest/test_etl_reload_game.py), [test_etl_error_ledger.py](../../tests/unit/ingest/test_etl_error_ledger.py), [test_etl_historical_loader.py](../../tests/unit/ingest/test_etl_historical_loader.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py)

Step 5, write. A game's pitch rows, its play events and the error ledger.

| Function | What it does | Called by |
|---|---|---|
| `process_and_insert` | Three calls in order: the check step (`check_rows`), the write (`batch_insert`), then the freshness record (`record_freshness`). It returns the rows inserted, skipped and flagged. | `load_games._load_game` |
| `batch_insert` | One transaction per game: the optional delete, the play events, the pitch rows, the error ledger and the ingest outcome. One `execute_batch` call sends all the pitch rows, in pages of 100. A count before and after measures the rows written. | `process_and_insert` |
| `write_play_events`, `write_error_ledger` | The non-pitch events, and one `raw.etl_errors` row per refused pitch, on the caller's cursor. `write_play_events` deletes the game's stored events first on a reload only. | `batch_insert` |
| `ReloadShrinkError` | A reload writes back fewer rows than it deleted. The error raises before the commit, so the delete rolls back. | `batch_insert` |
| `INSERT_SQL`, `PLAY_EVENTS_INSERT_SQL` | The two inserts. Both end in `ON CONFLICT ... DO NOTHING`. | `batch_insert`; `write_play_events` |

**Watch out:** the reload path never reads the ingest ledger. A reload still reaches a
game marked `empty` or `failed`. The usual cause of a `ReloadShrinkError` is a feed that
answers HTTP 200 with no pitch. `write_play_events` skips its write when
`raw.play_events` is absent; the game still loads.

### `ingest/games/write_live_state.py`

[Source](../../ingest/games/write_live_state.py) · 30 lines · Tests: [test_live_pipeline_upsert.py](../../tests/integration/test_live_pipeline_upsert.py), [test_live_pipeline.py](../../tests/unit/live/test_live_pipeline.py)

Step 5, write, for the live service. `write_live_state` upserts the game's live row of
`sim.lineup_state` with the built state. The row lives 24 hours after its last write. The
caller is `LiveIngestionPipeline._refresh_game_state`.

### `ingest/games/record_outcome.py`

[Source](../../ingest/games/record_outcome.py) · 209 lines · Tests: [test_load_games_sweep.py](../../tests/unit/ingest/test_load_games_sweep.py), [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py), [test_etl_error_ledger.py](../../tests/unit/ingest/test_etl_error_ledger.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_etl_flow.py](../../tests/integration/test_etl_flow.py)

Step 6, record. What happened to each game and to the run.

| Function | What it does | Called by |
|---|---|---|
| `write_ingest_outcome` | Writes the game's outcome to the ingest ledger, inside the game's transaction. `empty` marks a game with no pitch row, so the nightly run stops fetching it. | `write_game_rows.batch_insert` |
| `record_failed_load` | Writes or updates a failed-load record, in its own transaction. It keeps at most 2,000 characters of the error. It never overwrites a `loaded` or `empty` record. It logs and drops a write that fails. When the count reaches `GIVE_UP_AFTER`, it logs an ERROR line that names the game. | `record_pending_failures` |
| `record_pending_failures` | Writes the failed-load record of each load the streak holds, then clears the list. | `load_games._dispatch_game`, `load_games._load_schedule_dates` |
| `record_freshness` | Each pitcher's and batter's last loaded game in `raw.etl_data_freshness`. An older game never overwrites a newer one. | `write_game_rows.process_and_insert` |
| `empty_summary`, `log_summary` | The run's counts, all zero; the closing log line of a range load. | `load_date_range`, `refresh_seasons`, `load_games.main` |
| `FailureStreak`, `GIVE_UP_AFTER`, `CONSECUTIVE_FAILURE_LIMIT` | The failure streak of one run; 3 UTC days; 5 failures in a row (the environment sets it with `ETL_CONSECUTIVE_FAILURE_LIMIT`). | `load_games.py`; `GIVE_UP_AFTER` also `find_missing_games.given_up_games` |

**Watch out:** the ledger's `attempts` counts every try of a game, the loaded ones
included. Only a `failed` record's count decides the give-up rule. A game that loads
after a failure takes the outcome `loaded` or `empty`, and the ledger clears its error text.

### `ingest/games/connection.py`

[Source](../../ingest/games/connection.py) · 127 lines · Tests: [test_etl_connection_pool.py](../../tests/unit/ingest/test_etl_connection_pool.py), [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_secrets_baseline.py](../../tests/unit/ingest/test_secrets_baseline.py), [test_etl_flow.py](../../tests/integration/test_etl_flow.py)

The Postgres connections of one run, and what the run learned about the schema.

| Function | What it does | Called by |
|---|---|---|
| `Connections` | The record of the connections. Its text form leaves the address out, because the address holds the password. | every step that reads or writes the database |
| `open_connections`, `close_connections` | The connections of a new run, with no socket open yet. An explicit address overrides `BASEBALL_DB_DSN`. `close_connections` closes every pooled connection. | `load_games.main`, `repair_games.py`, the child process of `reload_seasons.py` |
| `ensure_pool`, `get_conn` | `ensure_pool` builds the `ThreadedConnectionPool` once, on the first database use, under a lock. `ETL_DB_POOL_MIN` and `ETL_DB_POOL_MAX` set its bounds (default 1 and 8). `get_conn` lends a connection for one block; the caller commits or rolls back. | every database step |
| `exists_once` | Whether a table or a column exists, asked once per run and kept. It logs an absence once. | `ensure_game_lineups`, `ensure_game_player_stats`, `write_play_events` |

**Watch out:** the answers of `exists_once` assume that no migration runs during a run.

### `ingest/games/backfill_box_scores.py`

[Source](../../ingest/games/backfill_box_scores.py) · 355 lines · Tests: [test_boxscore_ingest.py](../../tests/unit/ingest/test_boxscore_ingest.py), [test_game_bullpen_listing.py](../../tests/unit/ingest/test_game_bullpen_listing.py), [test_mlb_client.py](../../tests/unit/ingest/test_mlb_client.py)

A load by hand: the box and the pen listing of games already in `raw.games`. The game
loader writes the same two tables, so the backfill fills a gap or refreshes the rows.

| Function | What it does | Called by |
|---|---|---|
| `main`, `run`, `parse_args` | The command. `run` selects the games, loads each, logs the counts and returns the exit code. | a person |
| `final_games_sql`, `_find_final_games` | The games to load: Final, with a final score, in `game_pk` order. `--only-missing` (the default) leaves out a game that has rows. | `run` |
| `backfill_game` | Fetches one game's box and upserts its rows. It returns the player rows written. | `run` |
| `fetch_boxscore`, `_mlb_get` | Reads `/game/{game_pk}/boxscore` and returns its `teams` block. `_mlb_get` is the seam: four attempts, the wait doubling from one second. | `backfill_game` |
| `GameRef`, `RunSummary` | The record of one game from `raw.games`; the closing counts of a run. | `run` |

Run in the app container: `python -m ingest.games.backfill_box_scores --seasons 2024`, or
`--game-pks 746437 746438`. `--no-only-missing` refreshes the stored rows.
`--bullpen-only` writes the listing alone, for the games that lack it. Five failures in
a row stop the run (`--max-consecutive-failures`; 0 never stops). The exit code is 0 on
success, and 2 with no `--seasons` and no `--game-pks`. It is 1 when the run stops early,
or writes nothing while a game fails.

## The repair tools

The ordinary load cannot repair a loaded game: its insert skips every row that exists.
After a parser change, a person runs one of two tools. Both replace a game's rows through
`reload_game`, one transaction per game. Both read the database address from the
repository's `.env`, and both run on the host by default.

### `ingest/games/repair_games.py`

[Source](../../ingest/games/repair_games.py) · 381 lines · Tests: [test_load_games_sweep.py](../../tests/unit/ingest/test_load_games_sweep.py) (its two gap queries)

Reloads named games, or every gap it finds in the loaded games. It sorts the gaps into
four classes. It reloads the first three and lists the fourth.

- **STALE**: pitch rows but no ingest-ledger row. The game looks loaded, but its rows come
  from an older parser.
- **FAILED**: a `failed` ledger row, whatever the game's status. Also a row that is not
  `loaded` for a game whose status is `Final`.
- **NEVER LOADED**: a Final game with neither pitch rows nor a ledger row.
- **NOT PLAYED**: an `empty` outcome for a game that is not Final. Zero pitches is the
  correct answer.

| Function | What it does | Called by |
|---|---|---|
| `main` | The command. It finds or takes the games, reloads each and prints its rows before and after. | a person |
| `_discover` | The games to reload, each with its reason, and the games never played. | `main` |
| `_refresh_venues` | Fetches again every `raw.venues` row with a blank name, through `ensure_venue` with `force=True`. | `main` (`--refresh-venues`) |
| `_reconcile` | Per season, the ledger's loaded games against the distinct games in `raw.pitches`. More games in `raw.pitches` means stale games remain. | `main` |
| `_load_env`, `_host_dsn` | Read `BASEBALL_DB_DSN` from the repository's `.env`, and point it at the host's published port (`DB_HOST_PORT`, default 5432). | `main`; the child process of `reload_seasons.py` |
| `_query`, `_row_count` | One query on its own connection; a game's row count in `raw.pitches`. | `main`, `_discover`, `_refresh_venues`, `_reconcile` |

Run on the host: `python ingest/games/repair_games.py --dry-run`, then without
`--dry-run`. `--game-pk` names games. `--season` limits the search to one season.
`--allow-shrink` allows a smaller parse. `--refresh-venues` repairs blank venue names.
The exit code is 1 when a game still fails. It is 1 too for an unknown named game, and
for a venue name that stays blank.

**Watch out:** the script reads the address from `.env`, not from the environment.
`.env.example` carries the address line commented out, so add a line before a run. With
`--game-pk`, a game missing from `raw.games` takes its season from the ingest ledger.

### `ingest/games/reload_seasons.py`

[Source](../../ingest/games/reload_seasons.py) · 256 lines · Tests: [test_sweep_streaming.py](../../tests/unit/ingest/test_sweep_streaming.py)

Drives a reload of whole seasons to its end. The interpreter crashes now and then (the
SIM-445 crash class, CLAUDE.md §2a), and the driver survives that crash. It runs
`refresh_seasons` with `reload=True` in a child process, one season at a time. The child
records each game that LOADED in `.sweep_progress/<season>.txt`, which git ignores. After
a crash the driver starts a new child, which skips the recorded games. A crash cannot
corrupt a game, because each reload is one transaction.

| Function | What it does | Called by |
|---|---|---|
| `main` | Per season, runs attempts until the season completes with no failed game. An attempt that loads no new game stops the run with exit 1. | a person |
| `_run_attempt`, `_CHILD` | Runs one child (the program text `_CHILD`) and streams its output. It returns the exit code, whether the child finished the season, and the child's count of failed games. | `main` |
| `_done_count`, `PROGRESS_DIR` | The number of games a progress file records; the folder of the progress files. | `main` |

Run on the host: `python ingest/games/reload_seasons.py --season 2017 --end-season 2026`.
`--in-docker` keeps the address as `.env` holds it, instead of `127.0.0.1:DB_HOST_PORT`.
`--quiet` keeps the summaries, the crash text and a line every 25 games.
`--max-attempts` defaults to 500 per season. A full re-sweep of the ten seasons takes
about six hours (CLAUDE.md §2b).

**Watch out:** the child records a game only when the run's loaded count rises.
`_dispatch_game` contains a failure, so its return does not prove that the game loaded.
The child reads the address through `_load_env`, so the `.env` trap above applies.

## The posted lineups: `ingest/lineups/`

A game that has not started must be simulable, or the slate shows games the platform
cannot price. The simulator resolves a game from `raw.game_lineups`, and the game loader
writes that table only from a Final game's box. The live service calls this folder for
each game before first pitch, and once after it.

### `ingest/lineups/load_posted_lineups.py`

[Source](../../ingest/lineups/load_posted_lineups.py) · 365 lines · Tests: [test_published_lineup_writer.py](../../tests/unit/live/test_published_lineup_writer.py)

| Function | What it does | Called by |
|---|---|---|
| `load_preview_lineup` | When both lineups are posted, reads the feed once and writes the starting rows with `source = 'published'`. The schedule's lineups stand in when the box has none. Each side's probable pitcher becomes its `P` row. It writes again only when the lineups or the probables change (`lineup_signature`). It never raises. | `LiveIngestionPipeline._write_preview_lineup` |
| `load_live_lineup` | A started game with no lineup row gets its starting rows from the feed's box. It writes once, when both sides are complete: nine batting slots and a pitcher. It never raises. | `LiveIngestionPipeline._write_live_lineup` |
| `LineupMemory` | What the load keeps between polls: the signature per game, the started games done, and `LIVE_PROJECTED_LINEUPS`. | the two loads |
| `_projected_rows` | With `LIVE_PROJECTED_LINEUPS=1` and both probables known: each team's last final lineup, against a starter of the same hand when one of the last ten games had one. Today's probable is `P`, and the rows carry `source = 'projected'`. | `_load_preview_lineup` |
| `_write_rows` | Replaces the game's published and projected rows in one transaction. | the two loads |
| `_ensure_players` | Adds a player the database does not know, from the people endpoint (the foreign key). A player with no known hand raises: the load never guesses a hand. | `_write_rows` |
| `lineup_signature`, `with_probable_pitchers`, `projected_lineups_enabled` | The ids of both lineups and both probables; a side's probable as its `P` row; the flag. | the two loads |

**Flags:** `LIVE_PROJECTED_LINEUPS` (default 0; production 0).

**Watch out:** the final box is the authority. The load never touches a game that has box
rows, and the game loader deletes the published and projected rows before its own insert.
`_ensure_players` writes a new player with the game loader's row and upsert (`player_row`).

## The bullpens: `ingest/bullpens/`

The folder writes `raw.game_bullpen_availability`: one row per pitcher on each team's
roster, used or not. Each row says whether he could pitch, and why. The manager usage
profile (`profiles/build_manager_profiles.py`) reads it: a reliever the manager held back differs from
one who could not pitch. `ingest/bullpens/__init__.py` lists the files by step.

### `ingest/bullpens/load_bullpen_availability.py`

[Source](../../ingest/bullpens/load_bullpen_availability.py) · 305 lines · Tests: [test_bullpen_availability.py](../../tests/unit/ingest/test_bullpen_availability.py)

The run, with its find, write and record steps.

| Function | What it does | Called by |
|---|---|---|
| `main` | The command. It reads the workload records, then calls `load_availability`. It returns 1 when a game failed. | the `nightly-bullpen` job; a person |
| `load_availability` | Builds and stores the games that `_games_to_load` names. A stored game still counts toward each arm's rest. A failed game logs a warning, and the run goes on. `MAX_OUTAGES_IN_A_ROW` (5) games in a row with no answer stop the run. | `main` |
| `load_game_availability` | Builds and stores one game's rows. It reads the rosters of both teams of the schedule. A game whose schedule entry does not resolve writes nothing. A failed read raises. | `load_availability` |
| `_group_by_game` | The find step: the workload records of each game, and each pitcher's timeline of appearances. | `load_availability` |
| `_games_with_rows` | The find step of `--missing`: the games that already have rows. | `main` |
| `_games_to_load` | The find step of `--missing`: the games with no rows, and the stored games of the same teams in the 3 days after one (`REST_WINDOW_DAYS`). | `load_availability` |
| `LoadCounts` | The rows stored and the games that failed. A game that stored no row is a failed game. | `load_availability` |
| `_persist` | The write step: upserts the rows. It is the database seam of the tests. | `load_game_availability` |

Run: `python -m ingest.bullpens.load_bullpen_availability --missing` loads the games with
no rows, of last season and this one or of `--seasons`. `--seasons 2024` without
`--missing` loads every game of the season again. The load makes five MLB reads a game, so
a full season takes about an hour. `--dsn` defaults to `BASEBALL_DB_DSN`.
`--rest-pitches-3d` sets the threshold of recent use.

**Watch out:** after a change to the decision rules, run the seasons without `--missing`.
That mode keeps the stored rows.

### `ingest/bullpens/fetch_rosters.py`

[Source](../../ingest/bullpens/fetch_rosters.py) · 173 lines · Tests: [test_bullpen_availability.py](../../tests/unit/ingest/test_bullpen_availability.py), [test_mlb_client.py](../../tests/unit/ingest/test_mlb_client.py)

Step 2, fetch. A game's date and teams, and each team's pitchers on that date.

| Function | What it does | Called by |
|---|---|---|
| `_mlb_get` | The seam: one GET through the MLB client with `DEFAULT_POLICY` and `MLB_TIMEOUT_S` (15 seconds). | `_resolve_game_meta`, `_fetch_team_pitchers` |
| `_resolve_game_meta` | The game's official date and both teams, from the schedule's played entry. None when the schedule has no such game; a failed read raises. It keeps each answer of the run. | `load_game_availability` |
| `_fetch_team_pitchers` | A team's pitchers on a date: the active roster, plus the injured-list (IL) arms from the full-season roster. A failed read raises, and so does an active roster with no pitcher. | `load_game_availability` |
| `parse_roster`, `_is_il_status` | The pitchers of one roster answer, each with his status. Status `A` is the active roster. An IL code is `D` with a digit after it, or an `IL` prefix; `DES` (designated for assignment) is not the IL. | `_fetch_team_pitchers` |
| `PitcherStatus`, `_GameMeta` | The records of one pitcher's roster status, and of one game's date and teams. | this file; `decide_availability.py`; `load_bullpen_availability.py` |

**Watch out:** the date is the schedule's `officialDate`, never the UTC `gameDate`. A
western night game's UTC date is the next day: a roster read on it takes the wrong day.

### `ingest/bullpens/compute_workload.py`

[Source](../../ingest/bullpens/compute_workload.py) · 178 lines · Tests: [test_bullpen_availability.py](../../tests/unit/ingest/test_bullpen_availability.py)

Step 3, parse. Each arm's rest and recent workload, from the pitches already loaded.

| Function | What it does | Called by |
|---|---|---|
| `compute_bullpen_workload` | One row per game and pitcher who appeared. It gives the days of rest and the pitches in the 3 calendar days before the game. It also says whether he pitched the day before. It reads `raw.pitches` through DuckDB and leaves out the flagged pitches. | `_load_workload_records` |
| `_load_workload_records` | Opens an in-memory DuckDB connection, attaches Postgres read-only, runs the query and returns records. It opens no DuckDB file, so it can run beside the nightly rebuild. | `load_bullpen_availability.main` |
| `_rest_as_of`, `_as_date` | The rest of an arm who did not pitch in the game, from his timeline of appearances; a date value as a plain date. | `decide_availability.build_rows`; `load_bullpen_availability.py` |

**Watch out:** the timeline covers only the seasons of the run. An arm's first game of
the window has no earlier appearance, so he reads fully rested.

### `ingest/bullpens/decide_availability.py`

[Source](../../ingest/bullpens/decide_availability.py) · 181 lines · Tests: [test_bullpen_availability.py](../../tests/unit/ingest/test_bullpen_availability.py)

Step 4, check. The decision about each pitcher.

| Function | What it does | Called by |
|---|---|---|
| `decide` | The first rule that holds. Off the active roster or on the IL gives `IL`. Pitched the day before gives `rest`. `REST_PITCHES_3D` (45) or more pitches in 3 days gives `recent_use`. Else the arm is available, `active`. | `build_rows` |
| `build_rows` | One row per roster pitcher of each team. An arm who pitched but is missing from the roster read still gets a row (`source = 'workload'`). | `load_game_availability` |
| `AvailabilityRow` | The record of one `raw.game_bullpen_availability` row. | `build_rows`; `load_bullpen_availability._persist` |

**Watch out:** `REST_PITCHES_3D` (45) is a guess, not a fit. `AvailabilityRow.is_starter`
is always False. The reason `IL` covers every arm off the active roster, an arm with no
injury included.

## The parks: `ingest/parks/`

Each file is one small load. `ingest/parks/__init__.py` lists the two.

### `ingest/parks/load_fence_distances.py`

[Source](../../ingest/parks/load_fence_distances.py) · 152 lines · Tests: [test_park_geometry_builder.py](../../tests/unit/bundle/test_park_geometry_builder.py), [test_fence_stage.py](../../tests/unit/bundle/test_fence_stage.py)

The MLB API's published fence distances. They are the prior (the starting estimate) of a
park's fence line (the fence certification, SIM-478). The prior applies where the pool's
own balls are too few. The bundle keeps the last answer in `venue_dimensions.json`.

| Function | What it does | Called by |
|---|---|---|
| `write_venue_dimensions` | Fetches every season of the window and merges the answers over the stored copy. A venue's latest season wins. A failed season keeps the last copy. | `bundle/export_park_geometry.py` (`build_park_geometry`) |
| `fetch_venue_dimensions` | One season's venues with their five published distances (`PUBLISHED_DISTANCES`), the off-alley points, the roof and the turf. | `write_venue_dimensions` |
| `read_venue_dimensions` | The stored copy (`VENUE_DIMENSIONS_FILE`), or `{}`. | `write_venue_dimensions` |
| `_venue_record`, `_as_feet` | One venue's record; a distance in feet, or None when it is absent or not positive. | `fetch_venue_dimensions` |

**Watch out:** a broken answer can raise `http.client.HTTPException`, which is not an
`OSError`. `write_venue_dimensions` catches it by name.

### `ingest/parks/fill_missing_venues.py`

[Source](../../ingest/parks/fill_missing_venues.py) · 280 lines · Tests: [test_venue_id_fallback.py](../../tests/unit/ingest/test_venue_id_fallback.py), [test_etl_flow.py](../../tests/integration/test_etl_flow.py)

Fills a `raw.games.venue_id` that the schedule left empty. The live service writes a game
row as soon as the schedule lists the game. Some early entries have no venue yet.

| Function | What it does | Called by |
|---|---|---|
| `fill_missing_venues` | One pass: open the log row, find the games, fetch each venue, write it, close the log row. A second run changes nothing for a filled game. | `_main`; `schedule_venue_backfill_job` |
| `_find_null_venue_games` | The games with no venue, newest first. | `fill_missing_venues` |
| `_fetch_venue_id` | The venue id the schedule gives a game (`hydrate=venue`), through `LeagueFeed`. | `fill_missing_venues` |
| `_update_venue` | Writes the venue when `raw.venues` holds it. | `fill_missing_venues` |
| `_start_log_row`, `_finish_log_row` | The run's row in `raw.pipeline_run_log`: `running`, then `success`, or `partial` after a failed read. | `fill_missing_venues` |
| `schedule_venue_backfill_job` | Registers the pass on an APScheduler instance, every six hours. | nothing |
| `_main`, `_parse_args` | The command. It returns 2 with no address, else 0. | a person |

Run: `python -m ingest.parks.fill_missing_venues`, or with `--dry-run`. A dry run writes
no venue and no log row.

**Watch out:** nothing in the stack calls `schedule_venue_backfill_job`. A venue missing
from `raw.venues` gets a warning and no write; load the venue first.

## Baseball Savant: `ingest/savant/`

The folder loads the Savant numbers that no pitch row holds. `ingest/savant/__init__.py`
lists the files: the nightly run, the three runs by hand, then the steps they share.

### `ingest/savant/load_nightly.py`

[Source](../../ingest/savant/load_nightly.py) · 203 lines · Tests: [test_savant_nightly.py](../../tests/unit/ingest/test_savant_nightly.py), [test_load_schedule.py](../../tests/unit/operations/test_load_schedule.py)

The nightly run: what the database lacks of the three loads below.

| Function | What it does | Called by |
|---|---|---|
| `main` | The command. It finds the parts and loads them. It returns 1 when a part was not loaded, or when an older day is still short. | the `nightly-savant` job; a person |
| `find_parts` | The parts of the run in load order: each tracking day, each board with a season due, each season of the sprint speeds. | `main` |
| `load_parts` | Loads each part. A failed part rolls back, and the run goes on. `MAX_OUTAGES_IN_A_ROW` (3) parts in a row with no answer from one service skip the rest of its parts. | `main` |
| `Part`, `PITCH_SEARCH`, `LEADERBOARDS` | One part: its name, the service it reads and its call. The two services. | `find_parts`; `load_parts` |
| `load_tracking_day` | One day of pitch tracking. | a part |
| `load_board` | The season probe of one board, then each season due, with a commit after each. | a part |
| `load_sprint_speeds` | One season of sprint speeds. | a part |
| `refuse_an_empty_board` | Raises when a board stored no row of a season that is more than `EMPTY_BOARD_DAYS` (30) days old. | `load_board`; `load_sprint_speeds` |
| `old_short_days` | The days before the reload window that still have a short game. | `main` |

Run: `python -m ingest.savant.load_nightly`, for last season and this one. `--seasons`
names other seasons. A night in season takes a few minutes.

**Watch out:** only a part that got no answer counts toward the stop. A part that Savant
answered and a check refused does not, so one bad day never blocks the days behind it.

### `ingest/savant/find_missing_savant.py`

[Source](../../ingest/savant/find_missing_savant.py) · 128 lines · Tests: [test_savant_nightly.py](../../tests/unit/ingest/test_savant_nightly.py)

Step 1, find. What the database lacks. Every answer comes from the database.

| Function | What it does | Called by |
|---|---|---|
| `tracking_days_to_load` | The days with a short game, and the game days of the last `RELOAD_DAYS` (3) days. | `load_nightly.find_parts` |
| `days_with_a_short_game` | The days with a Final regular-season game that has fewer tracking rows than pitches in `raw.pitches`. A suspended game finished weeks later is one. | `tracking_days_to_load`; `load_nightly.old_short_days` |
| `seasons_to_pull` | The seasons of one table whose newest `scraped_at` is less than `SETTLE_DAYS` (2) days after the season's last game, or that have no row. | `load_nightly.find_parts` |
| `season_spans` | Each season's first and last day with a Final regular-season game. | `load_nightly.find_parts` |
| `regular_season_days`, `tracked_days` | The days of a season with a Final regular-season game in `raw.games`; the days with tracking rows. | this file; `load_pitch_tracking.py` |
| `reload_window_start` | The first day of the window that every run loads again. | this file; `load_nightly.old_short_days` |

### `ingest/savant/load_leaderboards.py`

[Source](../../ingest/savant/load_leaderboards.py) · 205 lines · Tests: [test_savant_loader.py](../../tests/unit/ingest/test_savant_loader.py), [test_savant_oaa_jump_boards.py](../../tests/unit/ingest/test_savant_oaa_jump_boards.py), [test_lead_distance.py](../../tests/unit/similarity/test_lead_distance.py)

The run of the leaderboards: every board of the registry, one table per board.

| Function | What it does | Called by |
|---|---|---|
| `main` | The command. It probes each board, then loads each season. It writes every board and season of a run in one transaction. | a person |
| `load_board_season` | Fetches, checks, types and upserts one board for one season, one pull per split. | `main`; `load_nightly.load_board` |
| `resolve_boards` | The named boards and groups, each once. An unknown name exits the program. | `main` |

Run: `python -m ingest.savant.load_leaderboards --boards all --seasons 2023 2024 2025 2026`.
`--boards` takes board names, or the groups `batter`, `fielding` and `running`.
`--dry-run` fetches and counts without a write, and needs no `BASEBALL_DB_DSN`. `--asof`
pulls a season up to a date, on the boards with a date control only. `--skip-probe` skips
the season probe.

**Watch out:** a failure on any board rolls back every board of the run. The nightly run
commits each board and season on its own.

### `ingest/savant/load_pitch_tracking.py`

[Source](../../ingest/savant/load_pitch_tracking.py) · 171 lines · Tests: [test_savant_loader.py](../../tests/unit/ingest/test_savant_loader.py)

The run of the per-pitch tracking: Savant's search export, one day per request, into
`raw.savant_pitch_tracking`. The measurements are bat speed, swing length, attack angle
and direction, and swing path tilt. The others are the two intercepts, arm angle and
hyper speed. Per-pitch rows let the batter profile average up to a cutoff date. A
backtest then never reads a season average that holds the future.

| Function | What it does | Called by |
|---|---|---|
| `main` | The command. It loads each day, pauses between two requests and commits every ten days. | a person |
| `load_day` | Fetches, checks, types and upserts one day's pitches. | `main`; `load_nightly.load_tracking_day` |
| `season_days` | The regular-season game days of a season in `raw.games`, else a calendar window (15 March to 15 November). | `main` |

Run: `python -m ingest.savant.load_pitch_tracking --seasons 2024`, with `--resume` to skip
the loaded days, or `--start` and `--end` for a window.

**Watch out:** the export stops at 25,000 rows and says nothing. So the loader asks for
one day at a time. The bat-tracking columns start in 2024: a 2023 day brings only
`arm_angle` and `hyper_speed`. On an error, `main` commits the days it fetched;
`--resume` loads the rest.

### `ingest/savant/load_sprint_speed.py`

[Source](../../ingest/savant/load_sprint_speed.py) · 120 lines · Tests: [test_savant_loader.py](../../tests/unit/ingest/test_savant_loader.py)

The run of the sprint speeds, into `raw.sprint_speed`. Each row holds one player-season:
the speed, the runs, the bolts and the home-to-first time. A bolt is a run at 30 feet per
second or faster.

| Function | What it does | Called by |
|---|---|---|
| `main` | The command. `--dsn` defaults to `BASEBALL_DB_DSN`. | a person |
| `load_seasons` | Loads every season in one transaction. It returns the rows of each season. | `main` |
| `load_season` | Fetches one season, checks the header, types the rows, drops the unknown players and upserts the rest. | `load_seasons`; `load_nightly.load_sprint_speeds` |

Run: `python -m ingest.savant.load_sprint_speed --seasons 2023 2024 2025`.

**Watch out:** `min=0` asks for every runner, but Savant keeps its own floor of 5 runs. The
table keeps `competitive_runs`, so a reader sets its own minimum.

### `ingest/savant/board_registry.py`

[Source](../../ingest/savant/board_registry.py) · 525 lines · Tests: [test_savant_loader.py](../../tests/unit/ingest/test_savant_loader.py), [test_savant_oaa_jump_boards.py](../../tests/unit/ingest/test_savant_oaa_jump_boards.py), [test_lead_distance.py](../../tests/unit/similarity/test_lead_distance.py), [test_point_in_time_batter.py](../../tests/unit/profiles/test_point_in_time_batter.py), [test_arm_angle_decision.py](../../tests/unit/similarity/test_arm_angle_decision.py)

Step 1, find. The registry of the twelve leaderboards. Each `SavantBoard` names its
address, how its query names the season, its target table and its columns. Each board
writes `raw.savant_<name>`.

| Function | What it does | Called by |
|---|---|---|
| `SavantBoard` | The record of one board. It holds the address, the season style, the table, the columns and the player column. It also holds the optional season column, the extra parameters, the split pulls and the date control. | the step files of the folder |
| `SavantBoard.season_params` | The season part of the query, in the board's style: `year`, `camel`, `snake`, `bracket` or `startyear`. | `fetch_savant.build_board_url` |
| `SavantBoard.target_columns` | The table's columns in upsert order: the key, then the board's columns. | `write_savant_rows.upsert_sql` |
| `BOARDS` | The registry, keyed by board name. | `load_leaderboards.py`; `load_nightly.py` |
| `BATTER_BOARDS`, `FIELDING_BOARDS`, `RUNNING_BOARDS` | The groups that `--boards` accepts. `batter`: `bat_tracking`, `swing_path`, `batting_stance`. `fielding`: `arm_strength`, `baserunning`, `poptime`, `catcher_throwing`, `first_base_receiving`, `outs_above_average`, `outfield_jump`. `running`: `basestealing`, `pitcher_running_game`, `baserunning`. | `load_leaderboards.resolve_boards` |
| `PROBE_SEASON` | 1990, a season no board holds. | `fetch_savant.probe_season_param` |

**Watch out:** Savant answers a season parameter it does not know with HTTP 200 and the
CURRENT season's rows. Each board pulls at the smallest minimum its endpoint honours,
never the qualified default (owner ruling 2026-09-16). The run-value boards ignore `n=0`,
so they use `n=1`. The loader pulls `outs_above_average` once per position and takes the
position from the query. `baserunning` pins `type=Run`, the runner's view; the fielder's
view needs its own pull. The stance board lives at `/visuals/batting-stance`, not under
`/leaderboard/`. The two swing boards and the stance board hold the date of the pull
(`asof_date`) in their table's key, so each night in season adds about 4,600 rows. The
batter profile reads each player's newest row at or before its cutoff.

### `ingest/savant/fetch_savant.py`

[Source](../../ingest/savant/fetch_savant.py) · 254 lines · Tests: [test_savant_loader.py](../../tests/unit/ingest/test_savant_loader.py), [test_savant_oaa_jump_boards.py](../../tests/unit/ingest/test_savant_oaa_jump_boards.py), [test_etl_hardening.py](../../tests/unit/ingest/test_etl_hardening.py), [test_game_loader_steps.py](../../tests/unit/ingest/test_game_loader_steps.py)

Step 2, fetch. The CSV read of the three Savant loads, and the JSON that a Savant page
embeds. The game loader's park lookup reads that JSON.

| Function | What it does | Called by |
|---|---|---|
| `build_board_url` | The address of one pull of a board. It holds the extra parameters, the season in the board's style, the split value and the optional as-of window. | `load_leaderboards.load_board_season`, `probe_season_param` |
| `build_pitch_search_url`, `build_sprint_speed_url` | The export address of one day's regular-season pitches; the address of the sprint-speed board for one season. | `load_pitch_tracking.load_day`; `fetch_sprint_speed_csv` |
| `fetch_csv`, `fetch_sprint_speed_csv` | One GET through the MLB client with `FETCH_POLICY` (two retries, 2 then 4 seconds apart) and `FETCH_TIMEOUT_S` (180 seconds). It removes a leading byte-order mark (an invisible first character). The sprint-speed read raises `ValueError` on an empty body. | `load_board_season`, `probe_season_param`, `load_day`; `load_sprint_speed.load_season` |
| `parse_rows`, `open_csv` | The CSV body as rows; the reader of a CSV body. An HTML page raises `SavantFetchError`. | `parse_rows`: `load_board_season`, `probe_season_param`, `load_day`. `open_csv`: `parse_rows`, `load_season` |
| `probe_season_param` | Asks the board for `PROBE_SEASON`. Any row raises `SeasonParamError`. | `load_leaderboards.main` |
| `parse_embedded_json` | The JSON literal a Savant page embeds (`var data = ...`). A missing marker, or a slice that is not JSON, raises `SavantScrapeError`. | `fetch_game.fetch_venue` |
| `PAUSE_BETWEEN_FETCHES_S`, `HEADERS` | 1.5 seconds between two requests; a browser user agent, because Savant blocks the default one. | the leaderboard run and the pitch-tracking run; `fetch_csv` |

**Watch out:** several boards answer a rejected parameter with the rendered HTML page and
HTTP 200. Parsed as CSV, that page reads as an empty season; `parse_rows` refuses it.

### `ingest/savant/check_savant_rows.py`

[Source](../../ingest/savant/check_savant_rows.py) · 258 lines · Tests: [test_savant_loader.py](../../tests/unit/ingest/test_savant_loader.py), [test_savant_oaa_jump_boards.py](../../tests/unit/ingest/test_savant_oaa_jump_boards.py), [test_lead_distance.py](../../tests/unit/similarity/test_lead_distance.py), [test_point_in_time_batter.py](../../tests/unit/profiles/test_point_in_time_batter.py)

Step 4, check. A Savant row has typed values, the season or day asked for, and a known player.

| Function | What it does | Called by |
|---|---|---|
| `check_board_columns` | The CSV carries every column the registry names. A renamed column would otherwise store NULL over good numbers. An empty CSV passes. | `load_leaderboards.load_board_season` |
| `check_row_seasons` | On a board with a season column, every row must carry the season asked for. A blank season passes. | `load_leaderboards.load_board_season` |
| `coerce_board_row` | One board row to one upsert payload; a blank reads None, never 0. An as-of board stamps the cutoff: the as-of date, else the earlier of the season's last day and today. | `load_board_season` |
| `check_pitch_day`, `coerce_pitch_row` | A day at `PITCH_ROW_CAP` (25,000 rows) raises `TruncatedDayError`. A row from another date raises `RuntimeError`. One export row becomes one payload (`PITCH_TRACKING_COLUMNS`), or None when its key is incomplete. | `load_pitch_tracking.load_day` |
| `check_sprint_speed_columns`, `coerce_sprint_speed_row` | A header that lacks a column of `SPRINT_SPEED_REQUIRED_COLUMNS` raises `ValueError`. One CSV row becomes one payload, or None without a player id, a speed or a run count. | `load_sprint_speed.load_season` |
| `filter_to_known_players` | Drops the rows whose player is not in `raw.players` (the foreign key). | `load_board_season`, `load_season` |

**Watch out:** a full pull of the season in progress is data as of TODAY. A stamp of 31
December dates it in the future, and the profile build then drops the season.

### `ingest/savant/write_savant_rows.py`

[Source](../../ingest/savant/write_savant_rows.py) · 84 lines · Tests: [test_savant_loader.py](../../tests/unit/ingest/test_savant_loader.py), [test_savant_oaa_jump_boards.py](../../tests/unit/ingest/test_savant_oaa_jump_boards.py), [test_point_in_time_batter.py](../../tests/unit/profiles/test_point_in_time_batter.py)

Step 5, write. The upsert statement of each Savant table, and the one batch write.

| Function | What it does | Called by |
|---|---|---|
| `upsert_sql_for` | The one statement builder: insert with `scraped_at = NOW()`, and on a key conflict overwrite every column outside the key. | `upsert_sql`; the two statements below |
| `upsert_sql` | One board's statement, keyed on the player, the season, the split and the cutoff. | `load_leaderboards.load_board_season` |
| `PITCH_TRACKING_UPSERT_SQL`, `SPRINT_SPEED_UPSERT_SQL` | The statement of a tracked pitch, keyed on the game, the plate appearance and the pitch. The statement of a sprint speed, keyed on the player and the season. | `load_pitch_tracking.load_day`; `load_sprint_speed.load_season` |
| `upsert_rows` | Sends one statement once per row, in pages. The caller commits. | the three run files |
