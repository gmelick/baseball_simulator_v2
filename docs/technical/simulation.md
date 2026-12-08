# Simulation

The `simulation/` folder plays baseball games pitch by pitch. Its input is a game id. Its
output is a finished batch of N games: a summary, every player's prop distributions and the
price of every game market. The folder holds steps 9 to 11 of the program: set up the
matchup, play the games, summarize the runs.
[`simulation/simulate_matchup.py`](../../simulation/simulate_matchup.py) calls the three
steps in order.

Every decision in a game is a **draw**. The sampler keeps the rows of a real-play pool that
fit the live situation (the **hard filter**). It weighs each row by how much its situation and
its players resemble the live ones. Then it picks one row at random by that weight. The drawn
row IS the play (the owner's rulings of 2026-08-10 and 2026-08-29). The
[loop cheat sheet](sim-loop-cheat-sheet.md) lists every draw, its filters, its weights and
their production values on one page.

## The three steps, and the file of each

The package docstring, `simulation/__init__.py`, lists the steps. Each subfolder's
`__init__.py` lists its files.

| Step | File | What it does |
|---|---|---|
| The one way in | [`simulate_matchup.py`](#simulationsimulate_matchuppy) | A game id to a finished batch: set up, play, summarize. |
| 9. Set up the matchup | [`setup/resolve_lineup.py`](#simulationsetupresolve_lineuppy) | The lineups, the starters, the defenses and the hands, read from Postgres. |
| | [`setup/resolve_pen.py`](#simulationsetupresolve_penpy) | Each side's bullpen and each arm's recent usage. |
| | [`setup/build_game_inputs.py`](#simulationsetupbuild_game_inputspy) | The park factor, the managers' profiles and the cutoff date, as the game's inputs (the sim kwargs). |
| | [`setup/start_from_play.py`](#simulationsetupstart_from_playpy) | A game that starts at a plate appearance of the real game. |
| 10. Play the games | [`make_workers.py`](#simulationmake_workerspy) | What each worker builds once: the sampler over the bundle, and the game loop around it. |
| | [`run_batch.py`](#simulationrun_batchpy) | N games on the worker pool, and the cache. |
| | [`game/play_game.py`](#simulationgameplay_gamepy) | The game loop: one game, pitch by pitch. |
| | [`game/values.py`](#simulationgamevaluespy) | The loop's constants, value records and count machine. |
| | [`game/box_score.py`](#simulationgamebox_scorepy) | The per-game box score and the game result. |
| | [`game/run_value.py`](#simulationgamerun_valuepy) | The run value of one play. |
| | [`draws/sampler.py`](#simulationdrawssamplerpy) | The sampler: every draw. |
| | [`draws/kernels.py`](#simulationdrawskernelspy) | The sampler's module-level helpers. |
| | [`draws/filter_cells.py`](#simulationdrawsfilter_cellspy) | The hard-filter cells of the pitch draw. |
| 11. Summarize the runs | [`outputs/summarize_runs.py`](#simulationoutputssummarize_runspy) | The scores, the win shares and the inning grids of N games. |
| | [`outputs/prop_distributions.py`](#simulationoutputsprop_distributionspy) | Every player's distribution for every prop. |
| | [`outputs/win_probability.py`](#simulationoutputswin_probabilitypy) | The calibrated win probability. |
| | [`outputs/game_market_prices.py`](#simulationoutputsgame_market_pricespy) | The fifteen game markets. |
| | [`outputs/linescore.py`](#simulationoutputslinescorepy) | The linescore of one recorded game. |
| | [`outputs/pitcher_decisions.py`](#simulationoutputspitcher_decisionspy) | The win, the loss and the save of one recorded game. |
| | [`outputs/record_plays.py`](#simulationoutputsrecord_playspy) | One game with its ordered plays. |
| | [`outputs/field_snapshots.py`](#simulationoutputsfield_snapshotspy) | The field, the play-by-play and the override comparison. |
| | [`outputs/cache_codec.py`](#simulationoutputscache_codecpy) | The results to and from the Redis cache. |
| Shared by every step | [`game_state.py`](#simulationgame_statepy) | The game in progress and the result of one pitch. |
| | [`flags.py`](#simulationflagspy) | The registry of every `SIM_*` switch. |
| | [`vocabulary.py`](#simulationvocabularypy) | The outcome names and the defensive run values. |
| The game page's what-if | [`what_if.py`](#simulationwhat_ifpy) | A user's managerial changes on a start state. |

Two files have not moved yet; a later part of the code layout moves them:
[`prop_validation.py`](#simulationprop_validationpy) and
[`validation/replay_chi_squared.py`](#simulationvalidationreplay_chi_squaredpy). The
in-memory bundle of the no-database tests is
[`bundle/synthetic_bundle.py`](../../bundle/synthetic_bundle.py). The
[bundle page](bundle.md#bundlesynthetic_bundlepy) describes it.

## The terms

| Term | Meaning |
|---|---|
| **The game loop** | `StateMachine` in `game/play_game.py`. It plays one pitch at a time on a `GameState`. |
| **The sampler** | `FullPoolSampler` in `draws/sampler.py`. It makes every draw the game loop asks for. |
| **The bundle** | The engine-artifact bundle: a folder of real-play pools and similarity score matrices. The nightly build writes it ([The bundle](bundle.md)). |
| **Pool** | One table of real plays in the bundle: the pitches, the batted balls, the steal opportunities, the advancement opportunities or the pitching-change opportunities. |
| **Hard filter** | A fact a pool row must share with the live situation to be a candidate: the count, the outs or the runners, for example. |
| **Cell** | One combination of hard-filter values. The pitch draw's cell is runners × outs × count × score band × batting side. |
| **Widening** | A cell with too few rows drops one filter at a time, in a fixed order, until it holds enough. |
| **Power** | The exponent on a similarity score. 1 is the raw score; 0 turns the factor off. |
| **Draw-neutral** | A row whose player has no score weighs 1.0 at power 1, and the mean scored weight at any other power. |
| **Sim kwargs** | The keyword arguments of `simulate_game`: the lineups, the pitchers, the hands, the defenses, the park, the managers and the pen. |
| **Factory-only key** | A sim kwarg whose name starts with `_`, such as `_asof_ymd`. The machine factory reads it; `simulate_game` never sees it. |
| **`GameSpec`** | The picklable description of one matchup: the sim kwargs and the machine factory's dotted ref. It is the only thing that crosses to a worker. |
| **Machine factory** | A function `factory(seed, spec)` that builds the game loop for one game. A dotted ref, `"module:function"`, names it. |
| **The run ledger** | `StateMachine._commit_run_delta`: the one place a play becomes runs and outs. |
| **Start state** | The plain-data picture of a real game at the start of one plate appearance. The what-if starts a game there. |
| **No-pitch result** | The result of a pickoff that makes the third out before the pitch. Its `pitch_outcome` is `NO_PITCH`. |
| **The running game on the pitch** | The pickoff draw before the pitch and the steal draw after it, among real pitches of the same class. |
| **Born batted ball** | The batted ball of the drawn pitch-result row. The fielding draw fields that ball. |
| **The park-factor mark** | `UNRESOLVED_PARK_FACTOR`: a float equal to 1.0 that says nobody looked the park factor up yet. |
| **Inning grid** | Each team's runs per inning in one game. `None` marks a half the game never played. |
| **Backtest cutoff** | A date, the day before the game. Every draw gives zero weight to a play after it. |

## How it fits together

**The request path, from a route to a priced game.**

1. **The route.** `GET /api/games/{game_pk}/simulate` calls `simulate_matchup.simulate_matchup`.
   The other routes call its steps one at a time (the table below).
2. **Set up the matchup.** `resolve_matchup_state` reads the game from Postgres through
   `setup.resolve_lineup.resolve_game_state`. The result is a fresh `GameState`: both batting
   orders, both starters, both defenses, the managers and the pen. The function marks its park
   factor unresolved.
3. **Build the inputs.** `build_matchup_inputs` calls `setup.build_game_inputs.build_sim_kwargs`.
   That function looks up the park factor, both managers' profiles and the backtest cutoff.
   Then it turns the state into the sim kwargs.
4. **Play the games.** `run_matchup` runs `run_batch.BatchRunner.run` in a worker thread. The
   runner derives one seed per game. It sends each game to a worker process as a `GameSpec`.
5. **One worker.** `run_batch._run_one` builds the game loop through the machine factory. In
   production the factory is `make_workers.production_machine_factory`. The worker loads the
   bundle once and keeps the sampler warm.
6. **One game.** `game.play_game.simulate_game` calls `StateMachine.step_pitch` until the game
   ends. It applies the game rules: nine innings, the walk-off and the extra-innings runner on
   second.
7. **One pitch.** `step_pitch` runs the manager's decisions, the pickoff draw, the pitch draw,
   the steal draw and the count machine. A pitch that ends the plate appearance resolves a
   walk, a strikeout or a ball in play. Each draw is a method of the sampler.
8. **The run ledger.** Every resolved play commits through `_commit_run_delta`. The ledger
   checks that no runner appears or vanishes. It values the play with
   `game.run_value.resolve_runs` and records the outs. `_accumulate_pa` credits the box score
   at the end of each plate appearance.
9. **Summarize the runs.** The worker returns one `GameSimResult` per game. The parent folds
   them into a `GameSimSummary`, or into a `PropDistributionSet` on a prop run.
10. **Price.** `outputs.win_probability` gives the calibrated moneyline.
    `outputs.game_market_prices` prices the segment and team markets. The betting code prices
    the edges ([Betting](betting.md)).

**The routes and the steps they call.** Three helpers in
[`api/routes/game.py`](../../api/routes/game.py) read the request for the set-up step.
`resolve_factory_ref` passes the app's factory override to `machine_factory_ref`.
`_resolve_state_or_error` calls `resolve_matchup_state` and maps a refused lineup to a 503 or
a 404. `_resolved_sim_kwargs` calls `build_matchup_inputs`. The [API page](api.md) describes
each route.

| Route | Set up the matchup | Play and summarize |
|---|---|---|
| `GET /api/games/{game_pk}/simulate` | `simulate_matchup` | `simulate_matchup` (`BatchRunner.run`); one game stored for the replay |
| `POST /api/games/{game_pk}/simulate` (a run job) | the three helpers | `BatchRunner.run_job`, through `api/app/sim_jobs.py` |
| `POST /api/games/{game_pk}/what-if` | the three helpers, with the feed's lineup rows when the table holds none | two run jobs at one seed, each with a `start_state` |
| `POST /api/games/{game_pk}/sample-game` | the three helpers | `BatchRunner.record_game` |
| `POST /api/games/{game_pk}/simulate/with_override` | the three helpers, then `apply_roster_override` | `run_matchup` twice at one seed |
| `GET /api/games/{game_pk}/boxscore`, `GET .../props/{player_id}/{prop}` | the three helpers | `run_matchup_props` |
| `GET /api/betting/games/{game_pk}/edges`, `.../signals` | the three helpers | `run_matchup` |

**Three other paths share the game loop.**

- **The replay.** `outputs.record_plays.record_game` keeps every `PlayResult` of one game.
  `field_snapshots`, `linescore` and `pitcher_decisions` turn that stream into the game page's
  play-by-play, linescore and pitcher decisions. `BatchRunner.record_game` runs the recording
  on a worker, so the API process never loads the bundle.
- **The what-if.** `ingest.mlb.game_feed.state_at_pa` builds a start state from the league's
  feed. `what_if.apply_changes` applies the user's moves to it.
  `setup.start_from_play.apply_start_state` writes it onto each game's fresh state.
- **The no-database path.** `run_batch.rng_driven_machine_factory` builds the production game
  loop and sampler over `bundle.synthetic_bundle.league_artifacts()`. The unit tests run the
  production code this way.

**Docker.** [docker-compose.yml](../../docker-compose.yml) mounts `./simulation` into the
`app`, `live` and `jobs` services. An edit reaches them with a restart, not an image rebuild.

## The one way in

### `simulation/simulate_matchup.py`

[Source](../../simulation/simulate_matchup.py) · 267 lines · Tests: [test_simulate_matchup.py](../../tests/unit/test_simulate_matchup.py), [test_api_games.py](../../tests/unit/test_api_games.py), [test_sim_kwargs.py](../../tests/unit/test_sim_kwargs.py), [test_incomplete_lineup_api.py](../../tests/unit/test_incomplete_lineup_api.py)

A game id to a finished batch. The file holds the steps of a simulation; a route keeps the
request (the database pool, the runner, the overrides) and the response.

| Function | What it does | Called by |
|---|---|---|
| `simulate_matchup` | Sets up the matchup, runs N games in a worker thread and returns a `MatchupRun`. It raises the lineup resolver's errors; the caller maps them to its own answer. | `GET /api/games/{game_pk}/simulate` |
| `resolve_matchup_state` | The game's `GameState` from its stored lineup (`resolve_game_state`), with the park factor marked unresolved. It takes a connection pool or one connection. `fallback_rows` stand in when the lineup table holds no row. | `simulate_matchup`; `_resolve_state_or_error` in `api/routes/game.py` |
| `build_matchup_inputs` | Looks up the park factor and both managers' profiles, then builds the sim kwargs (`build_sim_kwargs`). With `con=None` the lookups read the snapshot the app primed at boot. | `simulate_matchup`; `_resolved_sim_kwargs` in `api/routes/game.py` |
| `run_matchup` | Runs N games and folds them into a summary (`BatchRunner.run`). It is sync; an async caller runs it in a worker thread. | `simulate_matchup`; the override route; `api/routes/betting.py` (as `_run_batch`) |
| `run_matchup_props` | Runs N games and folds them into every player's prop distributions (`BatchRunner.run_prop_set`). The runner caches a seeded set, so the projections card and every prop clicked read one run. | the `/boxscore` and `/props` routes |
| `apply_roster_override` | A copy of the sim kwargs with an override applied. Full lineups apply first, then the substitutions from left to right, then the pitcher and the bat hand. A slot outside the lineup is skipped. | the `/simulate/with_override` route |
| `machine_factory_ref` | The machine factory's dotted ref: the caller's override, else `$SIM_MACHINE_FACTORY_REF`, else `PRODUCTION_FACTORY_REF`. | `resolve_factory_ref` in `api/routes/game.py` |
| `PRODUCTION_FACTORY_REF` | `"simulation.make_workers:production_machine_factory"`. The ref is part of the summary and prop-set cache keys. | `machine_factory_ref` |
| `MatchupRun` | One finished batch: the state, the spec, the `BatchResult` and the batch's wall-clock seconds. The API's latency gauge reads the seconds. | `simulate_matchup` |

**Watch out:** a unit test has no bundle, so it sets `app.state.sim_factory_ref` to the
no-database factory, `"simulation.run_batch:rng_driven_machine_factory"`. The tests patch the
lineup resolver where this file calls it: `simulation.simulate_matchup.resolve_game_state`.
`test_sim_kwargs.py` counts the park-resolving calls of this file and of each route file.

## The shared files

### `simulation/game_state.py`

[Source](../../simulation/game_state.py) · 776 lines · Tests: [test_game_state_contract.py](../../tests/unit/test_game_state_contract.py), [test_base_invariants.py](../../tests/unit/test_base_invariants.py), [test_invalid_state_detection.py](../../tests/unit/test_invalid_state_detection.py), [test_no_pitch_readers.py](../../tests/unit/test_no_pitch_readers.py)

The data the game loop reads and writes. `GameState` is one game's mutable state. It holds the
count, the outs, the bases, the score, and both batting orders with their slot pointers. It
also holds both defenses, the managers, the pens and the per-pitcher counters. `PlayResult` is
the result of one pitch.

| Function / class | What it does | Called by |
|---|---|---|
| `Bases` | The runners by player id. `runners_state` is the 3-bit mask (bit 0 first, bit 1 second, bit 2 third) that the run-expectancy table and the pools share. | the whole game loop |
| `Bases.assert_transition` | The runner-conservation check of one play. The runners before, plus the batter who reached, equal the runners after plus those who scored or were retired. With `batter_id` it also catches an invented or swapped runner. | `StateMachine._commit_run_delta` |
| `GameState.bat_hand_for` | The batter's hand for the draws: a switch hitter bats opposite the pitcher. | the game loop, `simulate_game`, `start_from_play.apply_start_state` |
| `GameState.assert_invariants` | The committed-state checks: the count, the outs, the score and the bases. | the game loop, `simulate_game` |
| `PlayResult` | One pitch: the outcome, the event, the run value, the batted ball and the fielder. It also carries the runners' movements, the running-game outcomes, the pitcher on the mound (`pitcher_id`, `fielding_team`) and the committed next state. | every reader of the play stream |
| `NO_PITCH` / `PlayResult.no_pitch` | The outcome of a result with no pitch thrown (a pickoff third out). It is not one of `PITCH_OUTCOMES`. | `step_pitch`, `simulate_game`, `field_snapshots` |
| `OUTS_PER_INNING` | 3. The one copy; `game/run_value.py` imports it. | the game loop, `run_value` |

**Watch out:** every reader that counts pitches, plate appearances or count changes must skip
a no-pitch result. The result still carries the pickoff's out. On the play that ends a
half-inning, `next_state` already names the next half's pitcher. A reader asks the play's own
`pitcher_id` and `fielding_team` who pitched it. `pitcher_rest_days` rides on the state, but
no draw reads it: the reliever draw reads the rest from `pitcher_recent_usage`.

### `simulation/flags.py`

[Source](../../simulation/flags.py) · 544 lines · Tests: [test_flag_registry.py](../../tests/unit/test_flag_registry.py), [test_script_flag_names.py](../../tests/unit/test_script_flag_names.py)

The registry of every `SIM_*` flag: its name, type, code default, the work that owns it and a
one-line meaning. Code reads a flag only through these readers.

| Function / class | What it does | Called by |
|---|---|---|
| `FLAGS` / `Flag` | One row per flag. | `make_workers`, the registry test |
| `read_bool` | On: `1`, `true`, `yes`, `on`. Off: empty, `0`, `false`, `no`, `off`. Unset reads the default; any other value raises `FlagValueError`. | `make_workers`, `game/play_game.py`, `api/` |
| `read_float` / `read_int` / `read_str` | A number keeps its default when unset or unparsable, with a warning. A text flag reads as set. | `make_workers`, `run_batch`, `setup/resolve_lineup.py`, `simulate_matchup`, `api/` |
| `actor_power_overrides` | The `SIM_ACTOR_POWER_<ACTOR>` family as `{actor: power}`. A per-position fielder power keeps its position. | `make_workers.apply_actor_matrix_env` |
| `is_registered` | Whether a name is a registered flag or an actor power. | the registry tests, `scripts/accuracy/selection.py` |

**Watch out:** the code defaults are not production's. The production values live in the
`app` service of `docker-compose.yml`; `tests/conftest.py` pins the unit lane's. The registry
test fails when code reads, or compose sets, an unregistered name.

### `simulation/vocabulary.py`

[Source](../../simulation/vocabulary.py) · 158 lines · Tests: [test_simulation_constants.py](../../tests/unit/test_simulation_constants.py), [test_run_resolution.py](../../tests/unit/test_run_resolution.py)

The shared vocabularies: the thirteen canonical plate-appearance outcomes, the map from
Statcast's event strings onto them, the position numbers and the defensive run values. A reach
on an error (`field_error`) is its own outcome, never a hit. An import-time check makes every
alias target a canonical key. The file holds no run value per outcome: a play's value comes
from the base-out states (`game/run_value.py`).

| Function / class | What it does | Called by |
|---|---|---|
| `resolve_event_to_canonical` | A Statcast event or a canonical key to its canonical key; None for an unknown token. | `run_value.resolve_runs`, `StateMachine._accumulate_pa` |
| `FIELD_POSITION_NAMES` | Scorebook number (1-9) to position name. | the game loop, the sampler, `similarity/build_actor_scores.py` |
| `DEFENSIVE_RUN_VALUES` | Runs saved per out above average (0.75 infield, 0.90 outfield), per block (0.25) and per framing strike (0.125). | `profiles/field_geometry.py` |

### `simulation/what_if.py`

[Source](../../simulation/what_if.py) · 179 lines · Tests: [test_game_page_whatif.py](../../tests/unit/test_game_page_whatif.py)

Applies the user's managerial moves to a start state: pinch hitters, a new pitcher, pinch
runners and defensive changes. Every entering player must be on the start state's eligible
lists, so a player who left cannot return. The API's what-if route runs the two games.

| Function / class | What it does | Called by |
|---|---|---|
| `apply_changes` | A new start state with the moves applied; the input is not changed. Before the first pitch either side may change its lineup or its starter. | `start_what_if` in `api/routes/game.py` |
| `IllegalChange` | The error for a move the rules or the roster do not allow. The route answers it with 422. | `apply_changes` |
| `describe_changes` | One plain sentence per move, for the page. | `start_what_if` |

## Step 9: set up the matchup

### `simulation/setup/resolve_lineup.py`

[Source](../../simulation/setup/resolve_lineup.py) · 998 lines · Tests: [test_lineup_resolver.py](../../tests/unit/test_lineup_resolver.py), [test_starter_resolution.py](../../tests/unit/test_starter_resolution.py), [test_starting_position.py](../../tests/unit/ingest/test_starting_position.py), [test_fielder_map.py](../../tests/unit/test_fielder_map.py), [test_incomplete_lineup_api.py](../../tests/unit/test_incomplete_lineup_api.py)

Reads a game's lineups from Postgres (`raw.games`, `raw.game_lineups`, `raw.players`,
`raw.game_player_stats`, `raw.game_bullpen`) and builds the starting `GameState`. The logic
sits apart from the database reads, so a unit test drives it with canned rows.

| Function / class | What it does | Called by |
|---|---|---|
| `resolve_game_state` | `resolve_lineup`, then `build_game_state`: a game id to a starting state. | `simulate_matchup.resolve_matchup_state`, `scripts/sim_stats.py`, `scripts/behaviour_fingerprint.py`, `scripts/trace_game.py` |
| `resolve_lineup` | Reads the game, every lineup row, the box score's starters and the players' hands, then assembles them. `fallback_rows` stand in when the table holds no row for the game. Last it attaches the real pens. | `resolve_game_state`; `_resolve_lineup_best_effort` in `api/routes/game.py` |
| `resolve_lineup_from_rows` | The pure assembly. Each batting slot's occupant is the highest-sequence row that has taken effect (`as_of_at_bat` rewinds the substitutions). The box score's starter wins over the lineup's pitcher row; a recorded pitching change wins over both. | `resolve_lineup` |
| `build_game_state` | A fresh top-of-the-1st `GameState`: the lineups, the leadoff batter, both pitchers, the hands, both defenses and catchers, the managers and the pen. It refuses a game with no batting order or no pitcher on either side. | `resolve_game_state` |
| `build_team_defense_map` / `build_defense_map_for_state` | One team's `{position: player id}` map from its current occupants and its pitcher. The second picks the fielding side of a state's half. | `build_game_state`; `_build_replay_artifacts` in `api/routes/game.py` |
| `fetch_box_starters` | Each side's starter from the official box (`p_started`). A side with two starter rows is left out. | `resolve_lineup` |
| `_attach_bullpens` | With `SIM_BULLPEN_SOURCE=box`, the pen from the box's per-game listing (`resolve_pen.fetch_pen_for_game`), with each arm's rest and recent usage. Otherwise the synthetic pen stays. | `resolve_lineup` |
| `LineupNotIngestedError` / `LineupIncompleteError` | A known game with no lineup rows yet, and a known game whose rows do not make a playable game. The API answers both with 503 and `Retry-After`. | `api/routes/game.py` |

**Flags:** `SIM_BULLPEN_SOURCE` (code default `synthetic`; production `box`).

**Watch out:** catch the two error subclasses before `LineupResolutionError`, or a data gap on
a real game reads as "game not found".

### `simulation/setup/resolve_pen.py`

[Source](../../simulation/setup/resolve_pen.py) · 301 lines · Tests: [test_bullpen_usage.py](../../tests/unit/test_bullpen_usage.py)

The pen's facts for the pitching-change draw and the reliever draw. Each arm gets four facts:

- his rest in days, capped at 5;
- whether he pitched on either of the two days before;
- his pitches over the three days before;
- his role: a rotation starter leaves the pen.

One set of queries serves the bundle build, in bulk, and the lineup resolver, per game. So the
pool and the live candidates share one definition. Each query comes in two spellings: asyncpg
(`$n`) and psycopg2 (`%s`).

| Function / class | What it does | Called by |
|---|---|---|
| `fetch_pen_for_game` | The pen and each arm's usage for one game and team, or None when the box lists nothing. | `resolve_lineup._attach_bullpens` |
| `pen_from_listing` | Pure. The pen is the arms the box lists as `bullpen` or `pitched`, minus the rotation, minus today's starter. The arms who pitched come first. | `fetch_pen_for_game` |
| `rotation_starters_sql` | The team's rotation: the starters of its last 5 games who threw at least 45 pitches. An opener does not count. | `fetch_pen_for_game` |
| `usage_for_candidates_sql` / `fetch_usage_for_candidates` | The rest of a list of arms as of a date. An arm with no appearance in the window reads fully rested. | `fetch_pen_for_game` |
| `fetch_game_context_sync` | The bundle build's one Postgres read: each game's managers, each appearance's usage and each pitcher's hand. | `bundle/export_pitching_change_pool.py` |
| `usage_for_appearances_sql`, `game_managers_sql`, `pitcher_throws_sql` | The three bulk queries of that read. | `fetch_game_context_sync` |

**Watch out:** every window ends strictly before the game DATE, so the two games of a
doubleheader do not see each other's usage.

### `simulation/setup/build_game_inputs.py`

[Source](../../simulation/setup/build_game_inputs.py) · 1158 lines · Tests: [test_sim_kwargs.py](../../tests/unit/test_sim_kwargs.py), [test_park_factor_snapshot.py](../../tests/unit/test_park_factor_snapshot.py), [test_pool_cutoff.py](../../tests/unit/pools/test_pool_cutoff.py), [test_api_realism_wiring.py](../../tests/unit/test_api_realism_wiring.py), [test_manager_profile_snapshot.py](../../tests/unit/test_manager_profile_snapshot.py)

The one builder that turns a resolved `GameState` into sim kwargs, with the park-factor lookup
and the managers' profiles. The API and every script use the one builder, so they cannot send
different inputs. A script passes its own read-only connection. The API passes none: the app
reads the park factors and the manager tables into one in-memory snapshot at boot, then closes
the file.

| Function / class | What it does | Called by |
|---|---|---|
| `build_sim_kwargs` | Resolves the park factor and both managers' profiles onto the state, then calls `sim_kwargs_from_state`. Last it adds the backtest cutoff as `_asof_ymd`. With no park-factor source it builds anyway with a warning (`"proceed"`), or refuses (`"raise"`). It is async, because the venue and the game date come from Postgres. | `simulate_matchup.build_matchup_inputs`, `scripts/validate_props.py`, `scripts/behaviour_fingerprint.py` |
| `sim_kwargs_from_state` | The kwargs dict, with the keys of `SIM_KWARG_KEYS`. They hold the lineups, the hands, the pitchers, the defenses, the park, the managers, the pen and the profiles; `max_innings` is 12. It adds `_asof_ymd` when the state carries a cutoff. It refuses an unresolved park factor unless the caller allows it. It is sync. | `build_sim_kwargs`, `scripts/accuracy/replay.py`, `scripts/validate_props.py`, `scripts/sim_stats.py`, `scripts/offline_draw_fit.py`, `scripts/running_game_replay.py` |
| `UNRESOLVED_PARK_FACTOR` / `mark_park_factor_unresolved` | A float equal to 1.0 that `isinstance` tells apart from a looked-up 1.0, so "nobody looked" never reads as "a neutral park". | `simulate_matchup.resolve_matchup_state` stamps it |
| `resolve_park_run_factor` / `resolve_park_factor_onto_state` | The venue from `raw.games`, then its regressed run factor from `derived.park_factors`, through a connection or the snapshot. A real row in the 0.5-2.0 range comes back a plain float; every other outcome is the mark, with a reason and a warning. | `build_sim_kwargs`; scripts |
| `resolve_asof_ymd` | The backtest cutoff: the day before the game, so the simulator never copies the plays it predicts. | `build_sim_kwargs`; `scripts/accuracy/` |
| `prime_park_factor_source` / `refresh_park_factor_snapshot` | Read the run factors, the manager-seasons and the manager league means into memory in one open, then close the DuckDB file. The lookup re-reads all three when the file changes, at most once a minute. A failed re-read keeps the old snapshots. | `api/app/main.py` (the prime); `resolve_park_run_factor` (the refresh) |
| `resolve_manager_profiles_onto_state` | Each side's manager tendencies (this season, then the last) and the season's league means. It reads a connection, or the primed snapshot when the caller passes None. With nothing primed it leaves both sides `{}`, so the unit lane never reads a file. | `build_sim_kwargs`, `scripts/accuracy/replay.py`, `scripts/sim_stats.py` |
| `ManagerProfileSnapshot` | The manager half of the boot snapshot: profiles by (manager, season), and league means by season. | `prime_park_factor_source`, `resolve_manager_profiles_onto_state` |
| `open_sim_duckdb` | Opens the analytics file read-only (`BASEBALL_DUCKDB_PATH`), or returns None. | `make_workers`, `api/app/bundle_watch.py`, scripts |
| `park_factor_source_status` / `close_park_factor_source` | What the prime found (the `X-Park-Factor-Source` header); drop the snapshots at shutdown. | `api/app/middleware.py`; `api/app/main.py` |

**Watch out:** `test_sim_kwargs.py` pins the builder's output to `SIM_KWARG_KEYS`, so a dropped
key fails the unit lane. A new kwarg needs a matching `simulate_game` parameter, because
`simulate_game` takes no `**kwargs`.

### `simulation/setup/start_from_play.py`

[Source](../../simulation/setup/start_from_play.py) · 131 lines · Tests: [test_game_page_whatif.py](../../tests/unit/test_game_page_whatif.py)

Starts a game at a plate appearance of the real game (the game page's what-if). A start state
is plain data. It holds the inning, the outs, the runners and the score. It holds both batting
orders with their next slots, and each side's pitcher, starter and defense. It also holds the
pitch counts, the batters faced, the hands, the unused pen and the real runs of each completed
half. `ingest.mlb.game_feed.state_at_pa` builds it. It travels to the workers as the
`start_state` sim kwarg.

| Function / class | What it does | Called by |
|---|---|---|
| `apply_start_state` | Writes the start state onto a fresh state. | `simulate_game` |
| `apply_start_bullpen` | Sets each side's unused arms, after the game's own pen. | `simulate_game` |
| `start_grid` | The inning grid so far and the score when the current half began, so a game started midway still sums to its final score. | `simulate_game` |

## Step 10: play the games

### `simulation/make_workers.py`

[Source](../../simulation/make_workers.py) · 629 lines · Tests: [test_actor_powers.py](../../tests/unit/test_actor_powers.py), [test_manager_model.py](../../tests/unit/test_manager_model.py), [test_ibb_rates.py](../../tests/unit/pools/test_ibb_rates.py), [test_situation_sigma_env.py](../../tests/unit/test_situation_sigma_env.py), [test_worker_prewarm.py](../../tests/unit/test_worker_prewarm.py)

The production machine factory. It builds the sampler over the on-disk bundle once per worker
process. It sets every `SIM_*` switch on the sampler and attaches the manager when
`SIM_MANAGER` is on. There is no fallback: a missing or broken bundle raises.

| Function / class | What it does | Called by |
|---|---|---|
| `production_machine_factory` | Builds or reuses the cached sampler and sets the backtest cutoff (or clears the last game's). With `SIM_MANAGER` on it attaches the manager marker (`_MANAGER_ON`), the intentional-walk rates and the placeholder pen, and sets `manager_draw` from `SIM_MANAGER_DRAW`. Returns the `StateMachine`. | `run_batch._run_one`, `record_plays.record_game` (the API names it by `PRODUCTION_FACTORY_REF`) |
| `_build_full_pool_sampler` | Loads the bundle, with the parent's shared arrays spliced in, and builds the sampler. It applies every flag: inline for the batting side, park, fatigue, pitch-similarity, situation and cell-index settings, then the five `apply_*_env` functions. | `production_machine_factory`, `warm_worker_cache` |
| `apply_actor_matrix_env`, `apply_result_split_env`, `apply_fielding_env`, `apply_manager_env`, `apply_running_game_env`, `apply_sit_sigma_env` | Each reads one group of flags onto the sampler. | `_build_full_pool_sampler`, `scripts/accuracy/selection.py`, the acceptance lane, tests |
| `warm_worker_cache` / `_warm_sampler` | Builds the sampler and runs its lazy one-time indexes, so a worker's first game runs at full speed. Never raises. | `run_batch._prewarm_worker`, `scripts/accuracy/replay.py` |
| `_artifact_dir` | The bundle folder: a `_pool_dir` key, else the version the app pinned (`BASEBALL_ENGINE_ARTIFACT_DIR`), else `BASEBALL_PLAY_POOL_DIR/engine_artifacts`. | `_build_full_pool_sampler` |
| `_load_ibb_rates` / `_load_venue_run_factors` | The intentional-walk rates and the park run factors: from the bundle's reference data, else from DuckDB read-only. None on any failure. | `production_machine_factory`; `_build_full_pool_sampler` |
| `_default_bullpen_for_spec` / `set_bullpen_builder` | Six placeholder arms per side with negative ids; the second swaps the builder for a test. | `production_machine_factory`; `api/routes/game.py`; tests |
| `placeholder_reliever_number` | The number (1-6) of a placeholder arm, read from its negative id. | `api/routes/game.py` |
| `reset_caches` | Clears this process's cached sampler and rates. | tests |

**Flags:** `SIM_MANAGER` and `SIM_MANAGER_DRAW` (code default off; production on), and every
sampler flag the sampler's sections below list.

**Watch out:** wire every new sampler setting here, or it stays at its code default. The cached
sampler serves every game of the worker. So the factory calls `set_asof` on every build, with
None when the request has no cutoff.

### `simulation/run_batch.py`

[Source](../../simulation/run_batch.py) · 1253 lines · Tests: [test_batch_runner.py](../../tests/unit/test_batch_runner.py), [test_persistent_process_pool.py](../../tests/unit/test_persistent_process_pool.py), [test_shared_memory_attach.py](../../tests/unit/test_shared_memory_attach.py), [test_worker_forkserver.py](../../tests/unit/test_worker_forkserver.py), [test_worker_prewarm.py](../../tests/unit/test_worker_prewarm.py)

The parallel Monte-Carlo runner. It plays one matchup N times across worker processes and folds
the results. A worker never receives a live sampler. It receives a picklable `GameSpec` and
builds its own game loop.

| Function / class | What it does | Called by |
|---|---|---|
| `BatchRunner.run` | Derives N seeds (`derive_seed`: the base seed plus the game's index), plays the games (`_execute`), folds a `GameSimSummary` and caches it for 60 seconds. Returns a `BatchResult`. | `simulate_matchup.run_matchup` |
| `BatchRunner.run_prop_set` | Plays the games and returns the prop distributions; caches a seeded set for 15 minutes. | `simulate_matchup.run_matchup_props` |
| `BatchRunner.run_job` | Plays a run job's games in chunks, reports progress and stops on a cancel. It returns the summary and the prop set of one batch (`JobOutcome`). | `api/app/sim_jobs.py` |
| `BatchRunner.record_game` | Records one game with its plays on a worker (`record_plays.record_spec`). | `api/routes/game.py` |
| `BatchRunner.prewarm` | Starts every worker and warms its sampler before the first request, a few at a time (`SIM_PREWARM_MAX_CONCURRENT`), within a 120-second deadline. | `_background_prewarm` in `api/app/main.py` |
| `_execute` / `_map_pool` | One worker: every game in this process, in seed order. More: the warm pool, with the results put back in seed order. | `run`, `run_prop_set`, `run_job` |
| `_run_one` | The worker's unit of work: build the game loop through the factory, drop the factory-only keys, call `simulate_game`. | `_execute`, `_map_pool` |
| `GameSpec` | The picklable matchup: the machine factory's dotted ref and the sim kwargs. | the routes, the scripts, the tests |
| `publish_shared_arrays` / `_worker_init` | The parent copies the bundle's big read-only arrays into shared memory once; each worker attaches them with no copy. Only the parent unlinks the segments. | `BatchRunner._pool_kwargs` |
| `make_cache` / `RedisCache` / `InMemoryCache` | Redis when a server answers, else an in-process cache. Redis values are typed JSON (`cache_codec`), never a pickle, under the key prefix `sim443:`. | `BatchRunner.__init__` |
| `rng_driven_machine_factory` | The no-database factory: the production game loop and sampler over `synthetic_bundle.league_artifacts()`. The factory-only `_hit_rate` key reshapes the in-play mix. | `record_plays` (its default), tests, `scripts/behaviour_fingerprint.py` |

**Flags:** `SIM_MP_START_METHOD` (`forkserver`) and `SIM_PREWARM_MAX_CONCURRENT` (code default
2; production 4), read once at import. `api/app/startup.py` reads `SIM_RUNNER_WORKERS`; unset, the
runner uses min(CPU count − 1, 10).

**Watch out:** keep the forkserver start method. A forked worker inherits the app's engines
(about 6 GB), and its memory grows toward that. A forkserver worker loads only the bundle.
`tests/unit/test_cache_codec.py` fails if this file or `cache_codec.py` imports `pickle`.

### `simulation/game/play_game.py`

[Source](../../simulation/game/play_game.py) · 2891 lines · Tests: [test_state_machine.py](../../tests/unit/test_state_machine.py), [test_simulate_game_driver.py](../../tests/unit/test_simulate_game_driver.py), [test_run_ledger.py](../../tests/unit/test_run_ledger.py), [test_pitcher_outs_credit.py](../../tests/unit/test_pitcher_outs_credit.py), [test_rng_streams.py](../../tests/unit/test_rng_streams.py), [test_simulate_game_requires_lineup.py](../../tests/unit/test_simulate_game_requires_lineup.py)

The game loop. `StateMachine` is one class, whole in this file, and `simulate_game` drives it
through one game. The methods follow the order of a pitch. Each section below is one section of
the file, in the file's order. Every draw calls the sampler, `self.full_pool_sampler`. With no
sampler a caller supplies each `pitch_outcome`, and an in-play pitch stays unresolved: the count
machine runs alone.

**The constructor.** `StateMachine(full_pool_sampler=None, *, rng=None, manager=None,
ibb_rates=None)`. It reads `SIM_BB_PLATOON` and `SIM_GOT_AWAY` once. The attributes the factory
sets after it: `bullpen` (the placeholder pen) and `manager_draw`. The attributes a game fills:
`boxscore`, `manager_decisions` and `running_game_tally`.

#### The pitch step

| Method | What it does | Called by |
|---|---|---|
| `step_pitch` | Advances the game by one pitch. The manager's decisions come first: the pitching change on a plate appearance's first pitch, then the intentional walk. Then come the pickoff draw, the pitch draw, the steal draw and the count machine. The staged steal resolves next, then the walk, the strikeout or the ball in play. The end of the plate appearance comes last. A pickoff that makes the third out returns a no-pitch result (`pa_voided = "pickoff_third_out"`). With two outs, a third strike the catcher holds voids a staged steal (`steal_voided = "third_out_first"`). A caller may inject `pitch_outcome`. | `simulate_game`, `RecordingMachine.step_pitch` |

#### The manager's decisions

With no manager wired (`self.manager is None`), every hook does nothing. Tests:
[test_manager_draw.py](../../tests/unit/test_manager_draw.py),
[test_relief_draw.py](../../tests/unit/test_relief_draw.py),
[test_manager_decisions.py](../../tests/unit/test_manager_decisions.py),
[test_ibb_rates.py](../../tests/unit/pools/test_ibb_rates.py).

| Method | What it does | Called by |
|---|---|---|
| `compute_leverage` | A leverage index: how much the spot can swing the win probability (1.0 is average). It reads the inning, the margin and the base-out state, and it is clamped to [0.05, 6.0]. | `_pre_pitch_hook`, `_start_of_pa_hook` |
| `_manager_rng` | One random number from the game loop's own stream. Only the intentional walk uses it. | `_should_issue_ibb` |
| `_pre_pitch_hook` | Runs the intentional walk. Without the running game on the pitch, it then runs the single pre-pitch steal draw. | `step_pitch` |
| `_should_issue_ibb` | On a plate appearance's first pitch, one random number against the real rate of its cell. The cell: runners, outs, seventh inning or later, within one run. The rates come from `sim.ibb_rates`. | `_pre_pitch_hook` |
| `_start_of_pa_hook` / `_maybe_pull_starter` | On a plate appearance's first pitch, the pitching change. With `manager_draw` on, one draw from the change pool. | `step_pitch` |
| `_pitching_change_by_draw` | Passes the boundary's facts to `FullPoolSampler.pitching_change_draw`: the pitcher, starter or not, a new half or not, pitches, batters faced, inning, outs, runners, the fielding side's margin and its manager. | `_maybe_pull_starter` |
| `_change_pitcher` / `_pick_reliever` | Bring in the arm the reliever draw picks from the live pen, and record the change in `manager_decisions`. With every reliever weight off, the pick is positional: the first listed arm in a late high-leverage spot, else the last. | `_maybe_pull_starter` |

#### The running game

The steal, the pickoff and the got-away advance (a wild pitch or a passed ball). In production
the pickoff draw runs before the pitch and the steal draw after it (the running game on the
pitch). Without the pitch class, one draw before the pitch answers both questions. Tests:
[test_running_game_on_the_pitch.py](../../tests/unit/test_running_game_on_the_pitch.py),
[test_steal_draw.py](../../tests/unit/test_steal_draw.py),
[test_steal_run_credit.py](../../tests/unit/test_steal_run_credit.py).

| Method | What it does | Called by |
|---|---|---|
| `_resolve_got_away_advance` | Every runner moves up one base, and a runner on third scores with no RBI. | `step_pitch`, `_resolve_strikeout` |
| `_resolve_steal_outcome` | Resolves the staged steal: a safe runner moves up (a steal of home scores a run with no RBI); a caught runner is out. It credits the stolen base or the caught stealing. | `step_pitch` |
| `_resolve_pickoff` | A pickoff out removes the runner (a caught stealing when he was breaking); an errant throw moves him up one base. | `_resolve_steal_outcome`, `_pickoff_before_the_pitch` |
| `_move_runner` / `_clear_base` | Move one runner; empty one base. | the three resolvers above |
| `_steal_order_active` | True when the sampler's `steal_pitch_class` is on and every steal pool carries the pitch class. Both reads must be exactly `True`, so a mock sampler keeps the single draw. | `step_pitch`, `_pre_pitch_hook` |
| `_lead_stealable_runner` / `_running_game_keys` / `_tally_pickoff` | The lead runner on first with second open, or on second with third open; the runner, pitcher and catcher keys of the draws; the pickoff counters. | `_pickoff_before_the_pitch`, `_steal_opportunity_draw` |
| `_pickoff_before_the_pitch` | Draws the pickoff for the lead stealable runner and resolves it at once. | `step_pitch` |
| `stage_steal` | Stages a steal for this pitch (or, from a test, for the next pitch). | `_steal_opportunity_draw`, tests |
| `_steal_aggression` | The batting manager's steal-order rate over the season's league mean, clamped to [0.05, 4.0]; 1.0 with no manager or no profile. | `_steal_opportunity_draw` |
| `_steal_opportunity_draw` | Draws one row of the steal pool for the lead stealable runner. With `pitch_class` it stages a steal only; without it the row may carry a pickoff. The manager's aggression weighs the attempted rows. | `step_pitch`, `_pre_pitch_hook` |

#### The pitch draw

Tests: [test_matchup_weight_cache.py](../../tests/unit/test_matchup_weight_cache.py),
[test_draw_conditioning.py](../../tests/unit/test_draw_conditioning.py).

| Method | What it does | Called by |
|---|---|---|
| `_full_pool_outcome` | Refreshes the pitcher weight (`FullPoolSampler.new_half_inning`) when the pitcher, the batter's hand, the season or the catcher changes. Refreshes the plate-appearance weight (`new_plate_appearance`) when the batter or the base-out state changes. It passes the fatigue inputs, and the batting side, only when their weights are on. Then it calls `draw(balls, strikes)` and, with `SIM_GOT_AWAY` on, reads the drawn row's got-away fact. | `step_pitch` |

#### The ball in play

The fielding draw picks one row of the batted-ball pool; that row's event, outs and runner
destinations become the play. Five extra-base movements are the runners' own choices, so the
advancement draws decide them instead of the row. Tests:
[test_transition_draw.py](../../tests/unit/test_transition_draw.py),
[test_fielding_and_baserunning_steps.py](../../tests/unit/test_fielding_and_baserunning_steps.py),
[test_fielding_draw.py](../../tests/unit/test_fielding_draw.py).

| Method | What it does | Called by |
|---|---|---|
| `_full_pool_fielding` | Builds the fielding draw's inputs and draws a row. The inputs: the batter, the situation, the pitcher's hand, the batting side, the park factor, the defense, the born batted ball and the live park. It raises when the bundle carries no transition columns. | `_resolve_in_play` |
| `_live_fielder_at_drawn_position` | The live defender at the drawn row's position, from the fielding team's defense map. | `_full_pool_fielding`, `_run_advancement_draws` |
| `_normalized_dests` | The row's destinations, with the five discretionary movements clamped to one base at a time. | `_resolve_in_play_transition` |
| `_seat` | Puts a runner on his base, or the nearest open base, so a rare colliding row never loses a runner. | `_resolve_in_play_transition`, `_run_advancement_draws` |
| `_resolve_in_play_transition` | Seats the batter, then the runners, at the row's destinations; runs the advancement draws; and commits once through the run ledger. | `_resolve_in_play` |
| `_run_advancement_draws` | The five discretionary decisions: first to third on a single, second to home on a single, first to home on a double, the tag-ups on a caught fly, and the batter's stretch. The lead runner goes first, and a trailer cannot pass him. A tag from third that scores turns the play into a sacrifice fly. | `_resolve_in_play_transition` |
| `_resolve_in_play` | Snapshots the bases, runs the fielding draw and applies its row. Without a sampler the in-play pitch stays unresolved. | `step_pitch` |

#### The plate appearances that end without a ball in play

Tests: [test_hit_by_pitch.py](../../tests/unit/test_hit_by_pitch.py),
[test_dropped_third_strike_credits.py](../../tests/unit/test_dropped_third_strike_credits.py),
[test_uncaught_strike_three.py](../../tests/unit/test_uncaught_strike_three.py).

| Method | What it does | Called by |
|---|---|---|
| `_resolve_walk` | Puts the batter on first and pushes the forced runners. A hit by pitch uses the same mechanics under its own event. | `step_pitch`, `_issue_intentional_walk` |
| `_issue_intentional_walk` | Issues the walk the manager signalled, with no pitch thrown (`pitch_outcome` reads `"ball"`), and ends the plate appearance. | `step_pitch` |
| `_resolve_strikeout` | Strike three. On a dropped third strike the batter reaches first and no out is recorded; the play still counts as a strikeout for both players. When the pitch got away and no steal or pickoff moved anyone, the runners advance first. | `step_pitch` |
| `_dropped_third_strike` | The rule: a swinging strike three, first base open or two outs, and the drawn row's got-away fact. It reads first base and the outs as they stood at the pitch. | `_resolve_strikeout` |
| `_force_on_reach` | Seats the batter on first and pushes the forced runners after a dropped third strike. | `_resolve_strikeout` |

#### The run ledger and the out recorder

Tests: [test_run_ledger.py](../../tests/unit/test_run_ledger.py),
[test_pitcher_outs_credit.py](../../tests/unit/test_pitcher_outs_credit.py),
[test_outs_identity.py](../../tests/unit/test_outs_identity.py).

| Method | What it does | Called by |
|---|---|---|
| `_snapshot_bases` | A copy of the bases, taken before a resolver moves anyone. | every resolver |
| `_check_bases` | Asserts that the base state is legal. | the resolvers |
| `_commit_run_delta` | The run ledger. It takes the state before the play from the caller (`pre_outs`, `pre_bases`) and checks runner conservation (`Bases.assert_transition`). It values the play with `resolve_runs` (the run-expectancy change plus the runs scored), adds the runs to the score and records the outs. A drawn multi-out play is clamped to the outs left in the inning. | every resolver |
| `_record_outs` | Records outs and credits each one to the pitcher on the mound. It is the only writer of a pitcher's `outs_recorded`. | `_commit_run_delta` |

#### The box-score credit

Tests: [test_player_stat_lines.py](../../tests/unit/test_player_stat_lines.py),
[test_runner_run_credit.py](../../tests/unit/test_runner_run_credit.py),
[test_dropped_third_strike_credits.py](../../tests/unit/test_dropped_third_strike_credits.py).
Two credits happen elsewhere, when the play happens: a pitcher's outs (`_record_outs`) and the
steal credits (the running game).

| Method | What it does | Called by |
|---|---|---|
| `_current_batter_id` | The batter who just finished, read from the offense's lineup slot. | `_accumulate_pa` |
| `_box_line` | A player's line, created on first use. | every credit site |
| `_accumulate_pa` | Credits the batter (at-bat, hits by type, strikeout, RBI) and the pitcher (batter faced, strikeout, walk, hit allowed, earned and total runs). It credits a run to every runner whose `baserunner_advances` entry reads 0. A run on an error play, or after the inning should have ended, is unearned. A run that scored on a steal, a got-away pitch or a dropped-third-strike reach pays no RBI. | `_end_of_pa` |

#### The end of a plate appearance and the half-inning roll

| Method | What it does | Called by |
|---|---|---|
| `_end_of_pa` | Credits the box score, counts the batter faced and moves the batting order. Then it resets the count or rolls the half-inning. | `step_pitch`, `_issue_intentional_walk` |
| `advance_half_inning` | Clears the bases, resets the count and the outs, flips the half and calls `_set_half_matchup`. | `step_pitch`, `_end_of_pa` |
| `_advance_batting_order` | Moves the batting team's slot pointer by one and points `batter_id` at the new slot. | `_end_of_pa` |
| `_set_half_matchup` | Points the matchup at the new half's batter and pitcher. With a manager wired, it saves and restores each pitcher's own pitch count. | `advance_half_inning` |

#### The full-game driver

| Function | What it does | Called by |
|---|---|---|
| `simulate_game` | Spawns two independent random streams from one seed: the game loop's (the intentional walk) and the sampler's (every pool draw). It builds the starting state and seeds the pen, the managers and their profiles. It applies a start state when given. Then it steps pitches until the game ends. It refuses a game with no batting order on a side, or with one side's starter and not the other's. It builds the inning grid and returns a `GameSimResult`. | `run_batch._run_one`, `record_plays.record_game`, `validation.replay_chi_squared`, `scripts/sim_stats.py`, `scripts/trace_game.py`, the probes |
| `_game_over_after_half` / `_is_walkoff_live` / `_place_ghost_runner` | The game rules. The bottom of the ninth is skipped when the home team leads. A run that puts the home team ahead in the bottom of the ninth or later ends the game at once. Every extra half-inning starts with the previous batter on second. | `simulate_game` |

**Flags:** `SIM_GOT_AWAY` and `SIM_BB_PLATOON`, read once per machine in the constructor (code
default off; production on).

**Watch out:** every resolver copies the bases with `_snapshot_bases` before it moves anyone,
because several resolvers change `state.bases` in place. `test_run_ledger.py` reads each
resolver's source to check that order. `test_pitcher_outs_credit.py` reads this file to check
that only `_record_outs` adds to `outs_recorded`. The inning guard (`max_innings`, 12 on the
API's runs) is checked only after a pitch that does not roll the half. So a game tied after the
12th plays the first pitch of the 13th before it stops. Such a game can end tied;
`GameSimSummary.tie_pct` counts it.

### `simulation/game/values.py`

[Source](../../simulation/game/values.py) · 288 lines · Tests: [test_state_machine.py](../../tests/unit/test_state_machine.py), [test_rng_streams.py](../../tests/unit/test_rng_streams.py), [test_hit_by_pitch.py](../../tests/unit/test_hit_by_pitch.py)

The game loop's constants, its value records and the count machine. Nothing here changes a
`GameState`.

| Function / class | What it does | Called by |
|---|---|---|
| `advance_count` | The count machine, a pure function. A ball adds a ball (ball four is a walk). A called or swinging strike adds a strike (strike three is a strikeout). A foul adds a strike below two strikes. A hit by pitch and a ball in play end the plate appearance. | `StateMachine.step_pitch` |
| `spawn_rng_streams` | Two independent random generators from one per-game seed (`numpy.random.SeedSequence.spawn`), so a (game, seed) pair replays exactly. | `simulate_game` |
| `times_through_order` | The pitcher's time through the order from his batters faced (1 before any). | `StateMachine._full_pool_outcome`; the pool builders |
| `FieldingSignal` | One drawn batted ball: its event, its counts, the live fielder, the geometry and the row's whole base-out transition. | the ball in play |
| `StealResolution` | One staged steal or pickoff: the runner, the bases, safe or out, and whether it is a pickoff. | the running game |
| `RunningGameTally` | Counts of pickoffs, no-pitch third outs, voided steals and dropped-third-strike reaches. It changes no play. Only the tests read it. | the running game, `step_pitch` |
| `_venue_of` | The live venue id that `GameState.park` carries. | `StateMachine._full_pool_fielding` |
| `_DOUBLE_PLAY_EVENTS` | The Statcast events that record two outs. | the acceptance lane |

### `simulation/game/box_score.py`

[Source](../../simulation/game/box_score.py) · 179 lines · Tests: [test_player_stat_lines.py](../../tests/unit/test_player_stat_lines.py), [test_boxscore_extended.py](../../tests/unit/test_boxscore_extended.py), [test_outs_identity.py](../../tests/unit/test_outs_identity.py)

The per-game box score and the game result. Import the three classes from here; no other
module re-exports them.

| Function / class | What it does | Called by |
|---|---|---|
| `PlayerStatLine` | One player's batting line (`ab`, `h`, `hr`, `rbi`, `b2`, `b3`, `r`, `sb`, `cs`, `so`) and pitching line (`outs_recorded`, `bf`, `k`, `bb`, `er`, `h_allowed`, `r_allowed`). `k` is the pitcher's strikeouts; a batter's strikeouts go to `so`. | the box-score credit, `prop_distributions` |
| `BoxScore` | The lines by player id. `batters` and `pitchers` filter them by activity. | the box-score credit, `prop_distributions` |
| `GameSimResult` | One game's result: the score, the innings, the final state, and the walk-off and extra-innings flags. It also carries the seed, the pitch total, `outs_played`, the box score and the inning grid (`home_by_inning` / `away_by_inning`). | `simulate_game`, `GameSimSummary.from_results` |

### `simulation/game/run_value.py`

[Source](../../simulation/game/run_value.py) · 209 lines · Tests: [test_run_resolution.py](../../tests/unit/test_run_resolution.py), [test_run_ledger.py](../../tests/unit/test_run_ledger.py)

The run value of one play: the run expectancy after, minus the run expectancy before, plus the
runs that scored. Run expectancy (RE24) is the average runs from each of the 24 base-out states
to the end of the inning.

| Function / class | What it does | Called by |
|---|---|---|
| `resolve_runs` | Takes both base-out states and the runs scored (all five values required) and returns a `RunResolution` with `method = "re24_delta"`. It raises on a missing value or an impossible change (negative outs, outs removed, negative runs). | `StateMachine._commit_run_delta` |
| `re24_value` / `RE24_MATRIX` | The bundled 24-state table for a recent (about 2024) run environment; 0.0 at three outs. | `resolve_runs` |
| `re24_from_rows` | Builds a table of the same shape from `derived.run_expectancy_matrix` rows. No caller passes one today. | tests |

### `simulation/draws/sampler.py`

[Source](../../simulation/draws/sampler.py) · 3410 lines · Tests: [test_pitch_cell_index.py](../../tests/unit/test_pitch_cell_index.py), [test_fielding_draw.py](../../tests/unit/test_fielding_draw.py), [test_steal_draw.py](../../tests/unit/test_steal_draw.py), [test_transition_draw.py](../../tests/unit/test_transition_draw.py), [test_actor_matrices.py](../../tests/unit/test_actor_matrices.py), [test_actor_powers.py](../../tests/unit/test_actor_powers.py)

The sampler. `FullPoolSampler(artifacts, rng, *, sit_sigma=2.0, platoon_off_weight=0.6,
home_off_weight=1.0)` makes every draw over one `EngineArtifacts` bundle. It is one class,
whole in this file. Its methods follow the order of a game. First come the state each draw
keeps and the shared machinery. Then come the pitching change and the reliever, the pickoff and
the steal, and the pitch and its result. Last come the fence stage, the fielding draw and the
advancement draws.

Every switch, power and bandwidth is a plain attribute that `make_workers` sets from the
`SIM_*` flags. Every switch defaults to off, except `steal_pitch_class`. A kernel with no switch
of its own defaults to off: a bandwidth of 0.0, or a mismatch weight of 1.0. The platoon weight
(0.6) is the exception; the game loop turns it on by passing the pitcher's hand. A power
defaults to 1.0, or to 0.0 for the manager-usage and reliever powers. Every draw takes its
random number from `self.rng`.

#### The state of each draw

| Method | What it does | Called by |
|---|---|---|
| `__init__` | Stores the bundle and the random generator, then calls one `_init_*` per draw. | `make_workers._build_full_pool_sampler`, `synthetic_bundle.synthetic_sampler`, tests |
| `_init_base`, `_init_pitch`, `_init_pitch_result`, `_init_fielding`, `_init_fence`, `_init_steal`, `_init_advancement`, `_init_manager` | Each sets one draw's switches, bandwidths, counters and caches, with a comment per attribute. | `__init__` |

#### The shared machinery

Tests: [test_pool_cutoff.py](../../tests/unit/pools/test_pool_cutoff.py),
[test_actor_matrices.py](../../tests/unit/test_actor_matrices.py),
[test_pitcher_sim_matrix.py](../../tests/unit/bundle/test_pitcher_sim_matrix.py).

| Method | What it does | Called by |
|---|---|---|
| `_pool_meta` | The pitch pool's one-time precompute per batter hand: each row's pitcher and batter index, the twelve count buckets, the outcome and taken-pitch arrays, the base-out columns. | the pitch and pitch-result draws |
| `set_asof` / `_asof_mask` / `_apply_asof` | The backtest cutoff (a YYYYMMDD date): every draw gives zero weight to plays after it. A cutoff on a pool with no dates raises. | `make_workers.production_machine_factory`; every draw |
| `_pitcher_prof_score` / `_neutral_mean_pitcher` | The live pitcher's score vector from the pitcher matrix, and the mean scored weight that keeps an unscored row draw-neutral. | the pitch draw |
| `_batter_matrix_on`, `_batter_cols`, `_batter_unscored`, `_batter_live_scores`, `_neutral_mean_batter`, `_batter_factor_rows` | The batter factor on the pitch draws: the live batter's matrix row on each pool row, and the draw-neutral mean. | the pitch and pitch-result draws |
| `_actor_matrix` / `_emb_to_mat` / `_matrix_gather` / `_actor_factor` | The live actor's row of a nightly score matrix (`EngineArtifacts.actor_sim`), gathered onto the candidate rows and raised to the actor's power (`actor_power`). Power 0 turns the actor off. | the pitch, fielding, steal and advancement draws |

**Watch out:** `test_pool_cutoff.py` counts `self._apply_asof(` in this file. It expects five
draw sites: the pitch base, the batted ball, the pitching change, the steal and the
advancement. A new draw over a dated pool must apply the cutoff and update that count.

#### The pitching-change draw and the reliever draw

Tests: [test_manager_draw.py](../../tests/unit/test_manager_draw.py),
[test_relief_draw.py](../../tests/unit/test_relief_draw.py).

| Method | What it does | Called by |
|---|---|---|
| `pitching_change_draw` | One row of the change pool's hard cell. The cell: starter or reliever, a half-inning boundary or not, the pitch-count bucket of ten, and the times through the order. A cell under `change_min_cell` rows widens (`_change_rows`). The weights: recency and a Gaussian on the z-scored situation (`change_sit_sigma`). Two similarities join them: the live pitcher's to the row's pitcher, and the live manager's usage to the row's manager. The row's `changed` flag is the decision. | `StateMachine._pitching_change_by_draw` |
| `_change_meta` / `_change_rows` | The cell index and the widening ladder: drop the times through the order, then the pitch-count bucket, then the boundary. | `pitching_change_draw` |
| `_change_manager_factor` / `_change_pitcher_factor` / `_pitcher_prof_scores` | The manager-usage and pitcher factors of the change draw. | `pitching_change_draw`, `relief_arm_draw` |
| `relief_arm_draw` / `relief_weights_on` | Picks the entering arm from the live pen. Each candidate weighs by his resemblance to the arm the drawn change row brought in. The weights: role, stuff, days of rest, pitched in the last two days, pitches over three days and hand. Every weight off returns None. | `StateMachine._pick_reliever` |
| `last_change_row` | The last drawn change row, for inspection. | tests |

**Flags:** `SIM_CHANGE_SIT_SIGMA` (1.0), `SIM_CHANGE_PITCHER_POWER` (1.0), `SIM_CHANGE_MIN_CELL`
(20), `SIM_ACTOR_POWER_MANAGER_USAGE` (code default 0; production 1), `SIM_RELIEF_ROLE_SIGMA`
(code default 0; production 0.1), `SIM_RELIEF_PITCHER_POWER` (code default 0; production 1),
`SIM_RELIEF_REST_SIGMA` (code default 0; production 0.5), `SIM_RELIEF_PITCHED2D_OFF_WEIGHT`
(code default 1.0; production 0.25), `SIM_RELIEF_PITCHES3D_SIGMA` (code default 0; production
10), `SIM_RELIEF_HAND_OFF_WEIGHT` (1.0, off).

#### The pickoff and steal draws

The draws read the steal opportunity pool. It holds one row per real pitch with a stealable
runner. It also holds the pickoff rows: real pickoffs thrown before any pitch of their pair.
The pools are keyed by the target base. Tests: [test_steal_draw.py](../../tests/unit/test_steal_draw.py),
[test_steal_weights_seam.py](../../tests/unit/test_steal_weights_seam.py),
[test_running_game_on_the_pitch.py](../../tests/unit/test_running_game_on_the_pitch.py).

| Method | What it does | Called by |
|---|---|---|
| `has_steal_pool` / `has_steal_classes` | Whether the bundle carries the steal pools, and whether every pitch row carries a class. One unclassed target keeps the single draw for both targets and logs a warning. | `StateMachine._steal_order_active` and the running game |
| `_steal_meta` | The per-target group indexes: by count (the pitch rows), by count with the pickoff rows, and by count and class. | `steal_weights`, `steal_draw`, `pickoff_draw` |
| `_pick_row` | One random number picks one row by its weight; None, with no random number used, when every weight is zero. | `steal_draw`, `pickoff_draw` |
| `steal_draw` | With `pitch_class`: one row among the real pitches of the same target base, outs, balls, strikes and class; an empty group stages no steal. Without it: one row of the count group, which may carry a pickoff. Returns (attempted, success, pickoff out, pickoff advancing, pickoff error). | `StateMachine._steal_opportunity_draw` |
| `pickoff_draw` | One row of the count group, the pitch rows and the pickoff rows together, with no manager weight. It skips a group that holds no pickoff outcome, with no random number used. | `StateMachine._pickoff_before_the_pitch` |
| `steal_weights` | The one weight path of both draws. It uses recency, a Gaussian on the score margin (`steal_score_sigma`, 2 runs), and the runner, pitcher and catcher-throwing factors. The manager's aggression weighs the attempted rows. It uses no random number. | `steal_draw`, `pickoff_draw`, `scripts/running_game_replay.py` |

**Flags:** `SIM_STEAL_PITCH_CLASS` (code default on; production on).
`SIM_ACTOR_POWER_RUNNER_STEAL`, `SIM_ACTOR_POWER_PITCHER_STEAL` and
`SIM_ACTOR_POWER_CATCHER_THROWING` (production 1).

#### The pitch draw

A row's weight is the pitcher factor times recency (fixed while the pitcher, the batter's hand,
the season and the catcher stay the same). That base is multiplied by the batter factor and the
base-out situation kernel (fixed for the plate appearance), then by the gated extras. The
weight splits into twelve count buckets once per plate appearance; each pitch is one draw in the
live count's bucket. Tests: [test_pitch_cell_index.py](../../tests/unit/test_pitch_cell_index.py),
[test_matchup_weight_cache.py](../../tests/unit/test_matchup_weight_cache.py),
[test_draw_conditioning.py](../../tests/unit/test_draw_conditioning.py),
[test_sampler_hot_path_cache.py](../../tests/unit/test_sampler_hot_path_cache.py).

| Method | What it does | Called by |
|---|---|---|
| `_f_pitcher` / `_f_batter` / `_f_situation_baseout` | The pitcher factor, the batter factor and a Gaussian on the base-out columns (outs, runners, inning, margin; bandwidth `sit_sigma`). | `new_half_inning`, `new_plate_appearance` |
| `new_half_inning` | Caches the base weight (the pitcher factor at `pitch_pitcher_power`, times recency, the cutoff applied) and stages the fielding catcher. | `StateMachine._full_pool_outcome` |
| `new_plate_appearance` | Builds the plate appearance's weight: the base, the batter factor at `pitch_batter_power`, the situation kernel, and the fatigue, batting-side and receiving weights when on. With `pitch_cell_index` on it builds over the live cell only (`_new_plate_appearance_cell`). | `StateMachine._full_pool_outcome` |
| `_cell_meta` / `_subcell_rows` | The cell index, and the rows of one count sub-cell of the live cell. A sub-cell under `pitch_min_cell` rows widens in a fixed order: the score bands, then the sides, then the counts. An empty base-out cell raises. | `_new_plate_appearance_cell` |
| `_new_plate_appearance_cell` | The cell path of `new_plate_appearance`. Three things differ from the whole-pool path. The fatigue weight and the receiving ratio scale within the sub-cell. An unscored batter reads 1.0 at any power. | `new_plate_appearance` |
| `_f_fatigue` / `_fatigue_rows` | Gaussians on the gap between the live pitcher's pitch count and times through the order and the row's. They are normalized to a mean of 1 within each count, so they change which pitch is drawn at a count, never how often. | `new_plate_appearance`, `_new_plate_appearance_cell` |
| `draw` | Draws one row in the live count's bucket. With the split on, the result draw then picks the play among the same rows. An empty bucket returns `"ball"`. | `StateMachine._full_pool_outcome` |
| `cell_index_stats` | The draws per widening level, for the acceptance lane's report. | `tests/acceptance/conftest.py` |

**Flags:** `SIM_SIT_SIGMA` (2.0), `SIM_PITCH_CELL_INDEX` (code default off; production on),
`SIM_PITCH_MIN_CELL` (20), `SIM_FATIGUE_TTO_SIGMA` (code default 0; production 0.5),
`SIM_FATIGUE_PC_SIGMA` (0), `SIM_PITCH_HOME_OFF_WEIGHT` (1.0, off), `SIM_PITCH_PITCHER_POWER`
and `SIM_PITCH_BATTER_POWER` (1.0).

#### The pitch-result draw, the receiving ratio and the last row's readers

With the split on, the pitch draw picks the pitch thrown. The result draw then picks the play
among the same candidate rows, weighted toward rows whose pitch resembles the drawn one. Tests:
[test_pitch_result_split.py](../../tests/unit/test_pitch_result_split.py),
[test_receiving_ratio.py](../../tests/unit/test_receiving_ratio.py),
[test_receiving_kernel_consumers.py](../../tests/unit/test_receiving_kernel_consumers.py).

| Method | What it does | Called by |
|---|---|---|
| `result_weights` | The result draw's weight. It starts from the plate appearance's raw weight. It multiplies in a Gaussian on the pitch engine's distance to the drawn pitch (`result_pitch_sigma`) and a density correction (`result_density_power`). Then it raises the pitcher and batter factors to their result powers and applies the receiving ratio. | `_result_draw`, `scripts/offline_draw_fit.py`, `scripts/running_game_replay.py` |
| `_pp_geom_z_stats` / `_f_result_pitch` / `_result_inv_density` | The pitch geometry's ruler, the pitch-to-pitch Gaussian, and the density correction (so crowded pitch regions are not over-drawn). | `result_weights` |
| `_result_draw` | Draws the result row; falls back to the pitch row when nothing can condition the draw. | `draw` |
| `last_result_row` / `last_pitch_got_away` / `last_born_batted_ball` / `last_pitch_geom` | The last result row, and its got-away fact (a wild pitch, a passed ball or an uncaught third strike). Its own batted ball, through the bundle's pitch-to-batted-ball join. The geometry of the pitch thrown. | `StateMachine._full_pool_outcome`, `StateMachine._full_pool_fielding` |
| `_receiving_on` / `_recv_factor` / `_apply_receiving` | The catcher receiving ratio. On taken pitches it moves weight between called strikes and balls by the catcher's framing and blocking. Then it rescales the taken rows to their old total. | `new_plate_appearance`, `result_weights` |

**Flags:** `SIM_PITCH_RESULT_SPLIT` (code default off; production on), `SIM_RESULT_PITCH_SIGMA`
(1.0), `SIM_RESULT_DENSITY_POWER` (1.0), `SIM_RESULT_PITCHER_POWER` and
`SIM_RESULT_BATTER_POWER` (1.0), `SIM_CATCHER_RECEIVING` (off in code and production).

#### The fence stage, the carry and the wall-margin band

Before the fielding draw, the born ball's carry meets the live park's fence at its direction.
The fence lines come from the park geometry document (`park_geometry.json` in the bundle).
Tests: [test_fence_stage.py](../../tests/unit/test_fence_stage.py),
[test_fence_carry_and_margin.py](../../tests/unit/test_fence_carry_and_margin.py),
[test_fence_season_groups.py](../../tests/unit/test_fence_season_groups.py),
[test_fence_sector_index.py](../../tests/unit/test_fence_sector_index.py).

| Method | What it does | Called by |
|---|---|---|
| `in_wall_zone` | Whether the born ball is a line drive or fly ball of `wall_zone_distance` feet or more. | `battedball_new_pa`, `_bb_margin_stage` |
| `_fence_line` / `_sector_index` / `fence_at` | The live park's fence, in feet of carry, at a spray angle in a season. The document sets the sector grid; a park has one line per season group; the league line fills a gap. `_sector_index` is the one sector reader of the fence stage and the band. | `fence_decision`, `_bb_margin_stage`, `_bb_margins` |
| `_carry_offsets` / `carry_shift` / `carry_of` / `_born_in_live_air` | The born ball's carry: its distance, or the bundle's carry model on exit velocity and launch angle. With the offset on, the carry adds the live park's offset and subtracts the offset of the ball's own park. One working copy feeds the class filter, the fence, the band and the born kernel. | `battedball_new_pa`, `fence_decision` |
| `fence_decision` | 0 over the fence (the draw keeps home-run rows), 1 short (it drops them), 2 inside the band, 3 no decision. A ground ball, popup or bunt is always short. | `_fence_rows`, `_bb_margin_stage` |
| `_fence_rows` / `_bb_hr_mask` | Applies the decision to the candidate rows. Over, with no home-run row in the class, takes the whole cell's home-run rows. | `battedball_new_pa` |
| `_bb_margins` / `_bb_margin_rows` / `_bb_margin_stage` | The band, for a wall-zone air ball the fence did not call over. A row's margin is its distance minus its own park's fence. The band keeps the rows within `bb_margin_band` feet of the born ball's margin to the live fence. Fewer than `bb_margin_min_rows` survivors leave the rows unchanged. | `battedball_new_pa` |

**Flags:** `SIM_FENCE_STAGE` (code default off; production on), `SIM_FENCE_MARGIN` (0, a
decisive fence), `SIM_CARRY_OFFSET` (code default off; production on), `SIM_BB_MARGIN_BAND`
(code default 0; production 15), `SIM_BB_MARGIN_MIN_ROWS` (20), `SIM_WALL_ZONE_DISTANCE` (300).

#### The fielding draw

The filters, in order: the exact base-out cell (always), the born ball's class, the fence stage
and the wall-margin band. The drawn row carries its whole base-out transition. Tests:
[test_fielding_draw.py](../../tests/unit/test_fielding_draw.py),
[test_transition_draw.py](../../tests/unit/test_transition_draw.py),
[test_realism_consumers.py](../../tests/unit/test_realism_consumers.py).

| Method | What it does | Called by |
|---|---|---|
| `battedball_new_pa` | Builds the candidate rows and their weights. The base weight: the batter factor at `bb_batter_power`, a Gaussian on the soft situation (balls, strikes, inning, margin), recency and the cutoff. The gated extras follow: the platoon, the batting side, the park, the live fielder, the pitch similarity and the born ball. When every weight underflows, the draw runs uniform over the filtered rows. It raises on a bundle without transition columns, or on an empty base-out cell. | `StateMachine._full_pool_fielding` |
| `_bb_batter_cols` / `_bb_batter_factor` / `_bb_pool_bat_idx` / `_bb_park_factors` / `_bb_fielder_emb_rows` / `_bb_same_hand_mask` | The per-row lookups of the weights above. | `battedball_new_pa` |
| `_fielder_matrices_on` / `_f_live_fielder` | The live defender at each row's position, scored against the row's fielder by that position's matrix. The factor is rescaled to a mean of 1 within each position, so it never moves balls between positions. | `battedball_new_pa` |
| `has_transition` / `_transition_meta` | Whether the pool carries the transition columns, and the base-out cell index. | `battedball_new_pa`, `last_transition` |
| `_bb_class_rows` | The cell's rows of the born ball's class (ground ball, line drive, fly ball, popup, bunt); the whole cell when the class is empty. | `battedball_new_pa` |
| `_bb_born_features` / `_bb_born_z_stats` / `_born_scale` / `_born_inv_density` / `_f_born_similarity` | A Gaussian on the distance between the born ball and each row: exit velocity, launch angle, spray and distance. The ruler is the born ball's class. Each row's weight is divided by its local density. | `battedball_new_pa` |
| `_bb_pgeom_z_stats` / `_f_pitch_similarity` | A Gaussian on the distance between the drawn pitch and each row's own pitch. | `battedball_new_pa` |
| `battedball_draw` / `last_transition` / `last_battedball_fielder` | Draw one row; read its transition (each runner's and the batter's destination, the thrown-out-advancing flags, the throw geometry) and its fielder. | `StateMachine._full_pool_fielding`, `StateMachine._live_fielder_at_drawn_position` |
| `has_battedball` | Whether the bundle carries the batted-ball pools. | `StateMachine._full_pool_fielding` |

**Flags:** `SIM_BB_CLASS_FILTER` (code default off; production on), `SIM_BB_BATTER_POWER` (1.0),
`SIM_BB_BORN_SIGMA` (code default 0; production 1.0), `SIM_BB_BORN_DENSITY_POWER` (1.0),
`SIM_BB_BORN_PER_FEATURE` (code default off; production on), `SIM_BB_PITCH_SIGMA` (0),
`SIM_HOME_OFF_WEIGHT` (code default 1.0; production 0.0, a hard match on the batting side),
`SIM_PARK_KERNEL_SIGMA` (code default 0; production 0.02), `SIM_PARK_WALL_ZONE_ONLY` (code
default off; production on). The platoon weight (0.6) is a constructor default, not a flag.

#### The advancement draws

Each (scenario, from base, target base) is its own pool of real opportunities, attempted or not.
Tests: [test_transition_draw.py](../../tests/unit/test_transition_draw.py),
[test_run_ledger.py](../../tests/unit/test_run_ledger.py).

| Method | What it does | Called by |
|---|---|---|
| `has_advancement` / `_adv_meta` | Whether the bundle carries the pools, and one decision's precompute. | `advancement_draw`, `StateMachine._run_advancement_draws` |
| `advancement_draw` | Weighs the pool by recency, the runner's score and the live fielder's score at his position. It adds a Gaussian on the z-scored throw geometry: exit velocity, launch angle, spray, distance and outs (`adv_feat_sigma` 1.0). Returns (attempted, safe, error extra base), or None without a pool. | `StateMachine._run_advancement_draws` |

**Flags:** `SIM_ACTOR_POWER_RUNNER_ADV` and `SIM_ACTOR_POWER_FIELDER` (production 1).

### `simulation/draws/kernels.py`

[Source](../../simulation/draws/kernels.py) · 73 lines · Tests: [test_pitch_result_split.py](../../tests/unit/test_pitch_result_split.py)

The sampler's module-level helpers.

| Function / class | What it does | Called by |
|---|---|---|
| `_repower_neutral` / `_raise_neutral` | Raise a weight factor to a power. A row whose actor has no score gets the mean scored weight, so it stays draw-neutral at any power. Power 1.0 returns the input unchanged. | the pitch draw |
| `_PITCH_FEATURE_WEIGHTS` | The pitch-to-pitch engine's ten feature weights. A unit test pins them to the engine's. | the pitch-result draw |
| `_group_rows` / `_count_cell` | Group the steal pool's rows by count. | `FullPoolSampler._steal_meta` |

### `simulation/draws/filter_cells.py`

[Source](../../simulation/draws/filter_cells.py) · 194 lines · Tests: [test_filter_cells.py](../../tests/unit/test_filter_cells.py), [test_pitch_cell_index.py](../../tests/unit/test_pitch_cell_index.py), [test_fatigue_kernel_scan.py](../../tests/unit/test_fatigue_kernel_scan.py)

The one definition of the pitch draw's hard-filter cell: runners (8) × outs (3) × count (12) ×
score band (5) × batting side (2) = 2,880 cells. The score bands are ≤−3, −2 to −1, 0, +1 to +2
and ≥+3, on a margin clamped to ±5. `DEFAULT_MIN_CELL` (20) is the measured floor below which a
cell widens.

| Function / class | What it does | Called by |
|---|---|---|
| `score_band` / `score_band_array` | A margin to its band. | the sampler's cell index |
| `cell_key` / `decode_cell` / `count_bucket` | Encode a situation to its cell id, and back. | `scripts/measure_filter_cells.py` |

**Watch out:** a cell id computed under other band edges does not compare with an earlier census
(`scripts/measure_filter_cells.py`). An import-time check holds the band edges in order.

## Step 11: summarize the runs

### `simulation/outputs/summarize_runs.py`

[Source](../../simulation/outputs/summarize_runs.py) · 368 lines · Tests: [test_game_sim_summary.py](../../tests/unit/test_game_sim_summary.py), [test_inning_grid.py](../../tests/unit/test_inning_grid.py), [test_cache_codec.py](../../tests/unit/test_cache_codec.py)

The summary of N games of one matchup. The per-game types live in `game/box_score.py`.

| Function / class | What it does | Called by |
|---|---|---|
| `GameSimSummary.from_results` | Folds N results into the home, away and tie shares, and the score means and medians. It keeps the raw per-game score arrays, not a histogram. It adds normal-approximation (Wald) intervals. It keeps each game's inning grid (`inning_grids`), or None when any result lacks one. | `BatchRunner.run` / `run_job`, `win_probability`, `scripts/accuracy/replay.py` |
| `GameSimSummary.to_json` / `from_json` | The JSON form the Redis cache stores. | `cache_codec` |
| `ConfidenceInterval` | A point estimate with its low and high ends, its level and its method. | `prop_distributions`, `win_probability` |

### `simulation/outputs/prop_distributions.py`

[Source](../../simulation/outputs/prop_distributions.py) · 511 lines · Tests: [test_prop_distributions.py](../../tests/unit/test_prop_distributions.py), [test_prop_wrappers.py](../../tests/unit/test_prop_wrappers.py), [test_projections_on_pool.py](../../tests/unit/test_projections_on_pool.py)

One probability mass function (PMF: the probability of each whole-number value) per player and
prop over the N games. Fifteen props: pitchers K, BB, ER, OUTS, H_ALLOWED; batters H, HR, RBI,
TB, 1B, 2B, 3B, R, SB, HRR.

| Function / class | What it does | Called by |
|---|---|---|
| `PropDistributionSet.from_boxscores` / `from_results` | Every player's PMFs. A game the player missed counts as zero, so the denominator is always N. A player gets the pitcher props if he ever pitched, and the batter props if he ever batted or ran. HRR is summed per game, never convolved: one home run is a hit, a run and an RBI at once. `from_results` reads the box scores off a list of results. | `BatchRunner.run_prop_set` / `run_job`, `scripts/validate_props.py`, `scripts/accuracy/replay.py` |
| `PropDistribution.p_over` / `p_under` / `p_push` | The sportsbook convention: a half-point line cannot push; a whole-number line pushes on an exact match. | `betting/pricing.py`, `api/routes/game.py`, `prop_validation` |
| `PITCHER_PROPS` / `BATTER_PROPS` / `ALL_PROPS` | The prop names, core props first; the frontend shows the chips in this order. | `api/routes/game.py` (`_VALID_PROP_NAMES`), `api/schemas/props.py` |
| `PropDistributionSet.to_json` / `from_json` | The JSON form the cache and a stored run hold. | `cache_codec`; `api/app/sim_jobs.py` (the write) and `api/routes/game_runs.py` (the read) |

**Watch out:** a new prop needs a tuple entry (appended, never reordered), an extractor and the
matching odds vocabulary entry in `betting/markets.py`.

### `simulation/outputs/win_probability.py`

[Source](../../simulation/outputs/win_probability.py) · 389 lines · Tests: [test_win_probability.py](../../tests/unit/test_win_probability.py), [test_calibration_report_json.py](../../tests/unit/test_calibration_report_json.py)

The calibrated home and away win probability of a run.

| Function / class | What it does | Called by |
|---|---|---|
| `win_probability` | Folds the ties in, half a win each by default. It smooths with a Beta prior (Jeffreys, α 0.5), so 0 of N never reads 0.0. Then it applies the calibration map and adds a Wald interval. Returns a `WinProbability`. | `api/routes/betting.py`, `scripts/validate_props.py`, `scripts/accuracy/replay.py` |
| `CalibrationMap.from_report` | A monotone piecewise-linear map from the calibration report's reliability curve; the identity map without one. | `api/app/startup.py`, `scripts/accuracy/replay.py` |

### `simulation/outputs/game_market_prices.py`

[Source](../../simulation/outputs/game_market_prices.py) · 394 lines · Tests: [test_segment_markets.py](../../tests/unit/test_segment_markets.py), [test_segment_edges.py](../../tests/unit/test_segment_edges.py), [test_game_page_grading.py](../../tests/unit/test_game_page_grading.py)

Prices every game market the book posts, from the per-game inning grids. The markets: the
full-game, first-inning and first-five moneyline, total and run line. Then each team's
full-game and first-five total, the first team to score, and a run in the first inning. An
unplayed half counts as zero runs.

| Function / class | What it does | Called by |
|---|---|---|
| `SegmentRuns` | Per game: each team's full-game, first-inning and first-five runs, and who scored first. `from_inning_grids` builds it from a summary's grids; `from_official_grid` from one real game. | `segment_runs_from_summary`, `api/routes/betting.py`, `api/routes/betting_pricing.py`, `scripts/accuracy/` |
| `market_probability` | The probability of the market's fixed reference side (home, or over) at a line. A run line also takes the away bet at its own spread. | `scripts/accuracy/grading.py` |
| `market_outcome` | The 0/1 result of the reference side on one real game, or None on a push. A tied segment loses for home on a three-way market. | `api/routes/betting.py`, `scripts/accuracy/grading.py` |
| `total_probabilities` / `side_probabilities` / `cover_probabilities` | (over, under, push), (home, away, draw) and (home covers, away covers, push). | `market_probability`, `api/routes/betting_pricing.py` |
| `segment_runs_from_summary` | The `SegmentRuns` of a summary, or None when it has no grids. | `api/routes/betting_pricing.py` |

**Watch out:** none of these probabilities is calibrated; only the full-game moneyline goes
through the reliability curve.

### `simulation/outputs/linescore.py`

[Source](../../simulation/outputs/linescore.py) · 255 lines · Tests: [test_linescore.py](../../tests/unit/test_linescore.py), [test_inning_grid.py](../../tests/unit/test_inning_grid.py)

The linescore (runs per inning, plus each team's runs, hits and errors) of one recorded game.

| Function / class | What it does | Called by |
|---|---|---|
| `linescore_from_plays` | Credits each play to the half it happened in; a play that ended a half moves back to it. It charges each error to the fielding side. It marks an unplayed half as None. | `_build_replay_artifacts` in `api/routes/game.py`, `scripts/accuracy/replay.py` |

### `simulation/outputs/pitcher_decisions.py`

[Source](../../simulation/outputs/pitcher_decisions.py) · 326 lines · Tests: [test_pitcher_decisions.py](../../tests/unit/test_pitcher_decisions.py), [test_play_pitcher_decisions.py](../../tests/unit/test_play_pitcher_decisions.py)

The winning, losing and save pitchers of one recorded game, by the MLB rules. The win goes to
the pitcher of record when the lead is taken for good. A starter needs five innings for the win
(Rule 9.17(b)). The save reads the three-run clause (Rule 9.19).

| Function / class | What it does | Called by |
|---|---|---|
| `decisions_from_plays` | Walks the play stream, reading each play's own pitcher and side first, and returns a `PitcherDecisions`. | `_build_replay_artifacts` in `api/routes/game.py` |

### `simulation/outputs/record_plays.py`

[Source](../../simulation/outputs/record_plays.py) · 260 lines · Tests: [test_play_recorder.py](../../tests/unit/test_play_recorder.py), [test_replay_store.py](../../tests/unit/test_replay_store.py)

Keeps the ordered `PlayResult` stream of one game without changing the game loop. A wrapper,
`RecordingMachine`, sits around the factory's machine and keeps each result and the state before
it.

| Function / class | What it does | Called by |
|---|---|---|
| `record_game` / `record_game_plays` | Builds the game loop through a dotted factory; the default is the no-database factory. It wraps the loop and plays one game. It returns a `RecordedGame`: the result, the plays and the state before each play. `record_game_plays` returns the first two. | `record_spec`, `scripts/behaviour_fingerprint.py`; `record_game_plays`: `scripts/validate_props.py`, `scripts/accuracy/replay.py`, `scripts/accuracy_comparison.py` |
| `record_spec` | `record_game` for a `GameSpec`: the worker pool's unit of work. | `BatchRunner.record_game` |
| `RecordingMachine.step_pitch` | Calls the inner machine, deep-copies the result's next state and keeps it. Every other attribute read and write goes to the inner machine. | `simulate_game` |
| `RecordingStateMachine` | A `StateMachine` subclass that records, for a factory that returns None. | `record_game` |

**Watch out:** `step_pitch` returns the live state as `next_state`. Without the deep copy, every
recorded play points at the final state.

### `simulation/outputs/field_snapshots.py`

[Source](../../simulation/outputs/field_snapshots.py) · 523 lines · Tests: [test_play_snapshots.py](../../tests/unit/test_play_snapshots.py), [test_api_games_plays.py](../../tests/unit/test_api_games_plays.py), [test_no_pitch_readers.py](../../tests/unit/test_no_pitch_readers.py)

The data shapes of the game page's replay, and their pure builders.

| Function / class | What it does | Called by |
|---|---|---|
| `PlayByPlay.from_play_results` | One entry per pitch, grouped into plate appearances; a no-pitch result makes no entry. | `_build_replay_artifacts` in `api/routes/game.py` |
| `FieldSnapshot.from_game_state` / `StateAtPitch` | The field graphic: the nine fielders, the batter, the runners, the count, the outs and the score. | `api/routes/game.py` |
| `PitchContext` | The state before one pitch (inning, half, outs, batter). | `record_plays` |
| `OverrideDelta.from_summaries` | A baseline run against an override run. | `simulate_with_override_endpoint` in `api/routes/game.py` |
| `thrown_pitches` | The results that hold a pitch, one per play-by-play entry. | `api/routes/game.py` |

### `simulation/outputs/cache_codec.py`

[Source](../../simulation/outputs/cache_codec.py) · 72 lines · Tests: [test_cache_codec.py](../../tests/unit/test_cache_codec.py)

The JSON codec of the Redis sim cache. Every value is an envelope `{"t": tag, "v": payload}`
with the tag `summary`, `prop_set` or `json`. A pickle load runs code, so the cache never stores
one (the security hardening, SIM-443f).

| Function / class | What it does | Called by |
|---|---|---|
| `encode` | Writes the envelope. It raises `TypeError` on a value JSON cannot hold, and the cache skips the write. | `run_batch.RedisCache.set` |
| `decode` | Reads it back. Any text it cannot read is a cache miss. | `run_batch.RedisCache.get` |

## The files a later part moves

### `simulation/prop_validation.py`

[Source](../../simulation/prop_validation.py) · 818 lines · Tests: [test_validate_props.py](../../tests/unit/test_validate_props.py), [test_boxscore_reader.py](../../tests/unit/test_boxscore_reader.py)

Checks the simulator's probabilities against real outcomes. It also fits the win-probability
reliability curve: the map from each predicted probability to the rate at which the event really
happened.

| Function / class | What it does | Called by |
|---|---|---|
| `binary_reliability_curve` / `binary_ece` / `binary_brier` / `binary_log_loss` | The metrics of a yes/no forecast: the expected calibration error (ECE, the average gap between the forecast and the outcome rate), the Brier score and the log loss. | `scripts/accuracy/report.py`, `scripts/accuracy_comparison.py`, `validate_prop_over_under` |
| `fit_reliability_curve` | Bins the predicted home-win probabilities and returns the `[[predicted, observed], ...]` anchors that the calibration map reads. | `build_validation_report` |
| `real_props_from_boxscore_rows` | Real prop totals from the official box score (`raw.game_player_stats`), for every priced market. A player who did not play is absent. | `scripts/validate_props.py`, `scripts/accuracy/grading.py`, `scripts/boxscore_audit.py` |
| `real_props_from_pa_events` | Real H, HR, TB, K and BB from the `raw.pitches` event labels: the fallback for a game with no box score. | `scripts/validate_props.py`, `scripts/accuracy/grading.py` |
| `pair_props_for_validation` / `validate_prop_over_under` / `pit_values` / `pmf_coverage` | Pair the PMFs with the real totals and score them. | `build_validation_report` |
| `write_reliability_curve_to_calibration_report` | Writes the fitted curve into the calibration report file the API loads at boot. | `scripts/validate_props.py` |

### `simulation/validation/replay_chi_squared.py`

[Source](../../simulation/validation/replay_chi_squared.py) · 489 lines · Tests: [test_replay_chi_squared.py](../../tests/unit/test_replay_chi_squared.py)

The historical-replay harness. It replays games through `simulate_game` and compares the
simulated runs per team-game with a real or reference distribution, by a chi-squared
goodness-of-fit test. It pools the sparse high-run tail until every expected count is large
enough. The gate is p > 0.05. `simulation/validation/__init__.py` (36 lines) re-exports its
public names.

| Function / class | What it does | Called by |
|---|---|---|
| `replay_and_test` | Replays `HistoricalGame` rows and tests them against their real runs. | tests |
| `chi_squared_gof` | Bins, pools and runs `scipy.stats.chisquare`; returns a `ChiSquaredResult`. | `replay_and_test`, tests |
| `simulate_run_distribution` / `replay_historical_games` | One game per row at a fixed seed, through a machine factory that a test can replace. The default is the production game loop over the synthetic league bundle. | `replay_and_test`, tests |

## The package files

`simulation/__init__.py` (19 lines) holds the package docstring: the one way in, the three
steps and the shared files. `setup/__init__.py`, `game/__init__.py`, `draws/__init__.py` and
`outputs/__init__.py` list their files by step. Import every name from its own module: no
package file re-exports a name.
