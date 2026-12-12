# `ingest/` laid out by processing step: the proofs (SIM-647, part 2b)

The record behind part 2b of the code layout plan
(`docs/audit/2026-11-23-sim647-code-layout-plan.md`, section 4 "Part 2b" and section 10.5).
The part has three steps. Step A moves each function to the file of its step and changes no
code. Step B turns the loader classes into functions and merges the duplicate steps. Step C
reviews each function and shortens the comments. Each step has its own proof below.

## Step A: the move changes no code (2026-12-08)

**The method.** A script cut each old file into its pieces: every function, every method,
every class attribute and every constant. It wrote each new file from the pieces that the
file map names. A second script compared the two trees. It parsed every piece of the old
`ingest/` tree (master d44e6bd) and of the new tree into its syntax tree, removed the
docstrings, and looked for an identical piece of the same kind and name in the new tree.
Both scripts are one-offs (`results/part2b/move_step_a.py`, `results/part2b/prove_step_a.py`,
not committed).

**The result.**

| | Pieces |
|---|---:|
| Pieces in the old tree | 558 |
| Identical, in the same file | 165 |
| Identical, in a new file | 385 |
| Old pieces with no identical new piece | 8 |
| Pieces in the new tree | 567 |
| New pieces with no identical old piece | 17 |

The comparison reads `fetch_game._connect(...)` as `_connect(...)`. The eleven calls of the
two read functions gained the module name, so that one test stub covers every read. With
the read function imported by name, a test stub missed it, and a test reached the live
MLB Stats API.

**The 8 old pieces with no identical new piece, and why:**

| Piece | Why it differs |
|---|---|
| The header of `HistoricalDataLoader` | It names two more method groups: `FindGamesMixin` and `RecordOutcomeMixin`. |
| The type-check stub of `_ensure_venue` in `ReferenceRowsMixin` | The method now sits in the same class, so the stub is gone. |
| `_CHILD` and `main` of the resumable sweep | Two texts name the file's new path (`ingest/games/reload_seasons.py`, `repair_games.py`). |
| `__all__` of the box-score file and of the bullpen file | Each list keeps only the names its file still defines. |
| `log` of the box-score file and of the bullpen file | Each logger took a fixed name; it now takes its module's name. |

**The 17 new pieces with no identical old piece:** the 8 above in their new form; 3 type-check
stubs that declare what one temporary method group reads from another; 6 more `log` lines,
because six new files log.

The temporary method groups (`FindGamesMixin`, `RecordOutcomeMixin`, the wider
`ReferenceRowsMixin` and the smaller `WritesMixin`) exist only between Step A and Step B.
Step B turns every method into a function.

**The checks.** ruff and the format check pass on the repository. mypy passes on the eleven
program folders (226 files). The ingest tests pass on the host (754), with the tests of the
files that read a moved name (1,839 in all; the host cannot import the SQL parser library,
so the container lane runs the rest).

## Step B: the classes became functions, and the rows did not change (2026-12-08)

Step B is commit 3b039b4. Three proofs cover it.

### Proof 1: each old method equals its new function

A script (`results/part2b/prove_step_b_functions.py`, a one-off) took each of the 22
methods of the old game loader class, applied the conversion rules to its syntax tree, and
compared the result with the new function, docstrings removed. The rules:

- `self` goes. A method that used the database takes the run's connections (`db`) first.
- `self._get_conn()` is `get_conn(db)`. `self._exists_once(cur, "<cache attribute>", ...)`
  is `exists_once(db, cur, ...)`.
- `self._name(...)` is `name(db, ...)`. A class constant is a module constant.
- The run's three state fields are `streak.count`, `streak.pending` and the `given_up`
  argument.
- An SQL text that sat inside a method lost four leading spaces per line. The comparison
  reads such a text with each run of white space as one space.

| | Methods |
|---|---:|
| Compared | 22 |
| Identical under the rules | 19 |
| Different | 3 |

The 3 differences are deliberate. `ensure_venue` and `ensure_players` call a function of
`fetch_game.py` for the read that they held inline (`fetch_venue`, `fetch_person`).
`batch_insert` names `parse_pitches` in one warning text; the text named
`_fetch_game_pitches`.

The functions with no old method to compare are new code: the connections record and its
five functions, the three find helpers, the seven reads of `fetch_game.py`, the failure
streak, and the two loops and the command in `load_games.py`. The tests and proof 2 cover
them.

### Proof 2: the same recorded games give the same rows

**The method.** The old code (master d44e6bd) and the new code (commit 3b039b4) each loaded
the same games into a scratch Postgres 15 database at Alembic head 0031. A layer under the
one MLB client stored every answer of the old run, keyed by the request. The new run got
those stored answers only: a request that the old run never made is an error. So both runs
saw the same bytes. A script then compared the two run records and every table of the `raw`
schema, row by row. The scripts are one-offs (`results/part2b/rowcmp/harness.py` and
`compare.py`).

Each run did four things:

- **A.** 320 Final games of 2025 (173) and 2026 (147), one by one through the sweep's
  dispatch, as the nightly job does. They are the 320 games of the part 2 comparison.
- **B.** The date window 2026-06-12 to 2026-06-14 through `load_date_range`: the find step,
  and the skip of a game already loaded.
- **C.** A reload of 20 games: the delete and the insert in one transaction.
- **D.** Two games that do not exist, through the dispatch: the failed-load record.

**The result: no difference.**

| What | Old | New |
|---|---:|---:|
| Requests | 2,349 | 2,349 |
| Requests the old run never made | | 0 |
| A: games loaded / pitch rows written | 320 / 93,831 | 320 / 93,831 |
| A: games with the same requests in the same order | | 320 of 320 |
| B: attempted / loaded / skipped as loaded / pitch rows | 42 / 42 / 2 / 12,357 | the same |
| C: reloads / errors / rows inserted | 20 / 0 / 5,711 | the same |
| D: failed loads, with the same error text | 2 | 2 |

| Table of the `raw` schema | Rows, equal in both databases |
|---|---:|
| `pitches` | 106,188 |
| `game_player_stats` | 10,719 |
| `game_bullpen` | 9,498 |
| `game_lineups` | 7,240 |
| `play_events` | 2,165 |
| `players` | 1,653 |
| `etl_data_freshness` | 1,467 |
| `etl_game_ingest` | 364 |
| `games` | 362 |
| `managers` | 67 |
| `venues` | 62 |
| `teams` | 60 |
| **All** | **139,845** |

The comparison left out 19 time-stamp columns that the database sets to the time of the
write (`created_at`, `updated_at`, `fetched_at`, `first_seen_at`). They hold a value in
every row of both databases. Three other time-stamp columns have no such default
(`games.first_pitch_at`, `games.schedule_seen_at`, `game_lineups.published_at`); the game
loader does not write them, and they are empty in both databases. `raw.etl_errors` is empty
in both.

**Where the comparison ran.** Both runs used the host's Python 3.13.7, not the app image.
The first attempts ran in the app image. The interpreter died there six times in about
1,000 games with a segmentation fault (exit 139), each time in plain Python code. The crash
report of one named `to_int` in the value converters. After one restart a game failed
because a fielder's id read as 0; the foreign key of `raw.pitches` refused the row. The same
game loads without a fault in the app image's first pass and on the host. This is the
random crash of the app image (the SIM-445 crash class). A run that can change a value is
no base for a comparison, so both runs moved to the host, where neither run crashed.

### Proof 3: the other loaders

Each builder of a loader folder wrote a comparison of the old tree (commit 5b0997d) with the
new tree, with the network and the database replaced by recorders. I ran each one again
after the builder reported.

| Loader | What the comparison holds | Values | Differences |
|---|---|---:|---:|
| Savant (three loaders) | Every board URL, the season probe, the typed rows of canned CSV text, every upsert statement, the retries, each command's output and exit code; 1,156 requests, 1,067 pauses, 1,703 database events | 124,071 | 0 |
| Bullpen availability | 150 cases: each request in order, each parsed roster, a grid of decisions, every row, the SQL and the rows of the write, the log lines, the command | 23,937 | 0 |
| Venue fill | 53 cases: the venue id of 16 feed payloads, the SQL and parameters of every write, whole runs in normal and dry-run mode | 1,627 | 0 |

The Savant builder also showed that its comparison can fail: it reports a difference for
each of ten one-line changes.

### What changed on purpose in Step B

- **The order of one game's reads when its feed is broken.** The reads now come before the
  parse: the feed, the home coaches, the away coaches, each batter's hand. For a good feed
  the order is the old order (proof 2). A feed with no venue made the old parser stop before
  it read the coaches; the new code reads the coaches and the hands first, then stops with
  the same error.
- **Text.** One warning names `parse_pitches`. The bullpen write's error text no longer
  names the deleted class. Each logger takes its module's name.
- **White space in SQL.** The statements that sat inside methods lost four leading spaces
  per line.
- **Two schedule rules, each written once.** `was_moved` holds the rule that three places
  wrote inline: skip the first entry of a game that the league moved to a later entry. The
  plan named `played_index` and `is_postponed` for this merge. Those two answer another
  question (which of a game's entries was played), and a swap changes which entry of a
  suspended game the loader and the live service act on. So the three copies became one
  function with the rule they already had.

### A mistake that the review caught

A text replacement renamed the constant `_CONSECUTIVE_FAILURE_LIMIT` and also changed the
name of the environment variable it reads, to `ETLCONSECUTIVE_FAILURE_LIMIT`. Proof 1
compares methods, not constants, so it did not see the change. A read of the converted
files found it, and a comparison of every module-level constant with Step A now runs
beside proof 1. The variable is `ETL_CONSECUTIVE_FAILURE_LIMIT` again.

### Four tests reached the live MLB site between Step A and Step B

Step A moved the parser to its own file. Four tests patched the parser by its new file's
name, but the recipe called it by the name in its own file, so the patch did nothing and
the tests read the live MLB Stats API. They passed, because the site answered. The Step B
tests patch the name that the recipe calls. Each of the three test conversions ran its files
with every outside connection refused: 0 attempts.

### The independent review of Step B

A reviewer that had not seen the proofs compared the old tree with the new tree. It was told
to assume mistakes. It found no difference in any row that the loader writes for a game.
What it ran:

- The syntax tree of each old method against its new function, and every text constant of
  the two trees as a multiset: the URLs, the names of the environment variables, the SQL
  and the error texts. The one text that differs is the warning of proof 1.
- The old and the new code on a fake network and a fake database, in 48 cases: a load, a
  second load, a reload, a refused shrink, absent tables, a failing insert, each venue
  path, the season sweep with moved, unplayed, loaded and given-up games, the stop on five
  failures, the date window and the command.
- 3,000 feeds with random damage. 1,509 parsed in both trees, with the same pitch rows,
  managers, play events, reads and hand cache. 1,491 failed in both. No feed parsed in one
  tree and failed in the other. Of the failures, 139 show another error text or type, and
  479 make more reads in the new code. Both follow from the reads that now come before the
  parse.
- The child program of the resumable sweep, against stubs: it skips a game of the progress
  file and records only a game that loaded.

It reported two things beyond the list of deliberate changes:

| Finding | What was done |
|---|---|
| The count of failures in a row lived on the loader object, so a second call on the same object went on from the first call's count. Now a call starts a new count unless the caller passes its streak. The command passes one streak for all its seasons, and no other caller in the repository makes two calls. | Kept. The docstrings state the rule, and two tests hold both cases. |
| The text form of the new connections record showed the DSN, which holds the password. | Fixed in Step C: the text form leaves the DSN out. A test holds it. |

It also listed five comments that stated something false. Step C corrects them.

## Step C: the clean-up (2026-12-08, commit d0a6ccb)

A reviewer read every function and every module-level constant of `ingest/`: 39 files, 217
functions and methods, 25 classes and 122 constants. For each one it asked whether the code
needs it and whether it is the only copy. It searched every tracked Python file for each of
the 364 names. The table shows each group it reported and what was done.

| Function or group | Reason | Kept, merged or deleted |
|---|---|---|
| The log setup of six commands | Six equal copies | Merged: `set_up_command_log` in `ingest/command_log.py` |
| The check of each pitch row, inside the write file | The check step sat in the write file | Moved: `check_rows` in `check_pitch_rows.py`; `process_and_insert` calls it |
| `BATCH_SIZE` and its two loops | `execute_batch` sends pages of 100 rows by itself; the loops changed nothing on the wire | Deleted |
| `fetch_game._connect` | It is a GET that parses JSON; the name read like a database connection | Renamed `_get_json` |
| `log_freshness` | It writes a table | Renamed `record_freshness` |
| `_fetch_final_games`, `_fetch_null_venue_games`, `repair_games._fetch` | Database reads with the name of a network read | Renamed `_find_final_games`, `_find_null_venue_games`, `_query` |
| The backfill's `load_game` | The game loader's function has the same name | Renamed `backfill_game` |
| The three fielding-slot counts | They sat in the check file; only the parser reads them | Moved to `parse_pitches.py` |
| `_build_starting_lineup_rows`, `_parse_height`, `_parse_savant_embedded_json` | Another folder imports each | Public names: `build_starting_lineup_rows`, `parse_height`, `parse_embedded_json` |
| `import psycopg2.pool` in `write_parent_rows.py` | Nothing reads it | Deleted |
| Seventeen underscore names shared inside one folder | The underscore marks a name as private to its loader folder; no other folder imports them | Kept |
| The two `_mlb_get` (the bullpen load, the box-score backfill) | Each caller keeps its own time-out, retry count, header and log label (the rule of part 2) | Kept apart |
| `load_date_range`, `window_schedules`, `_date_chunks` | No command reaches them; they are the documented way to reload a date window from Python | Kept |
| `schedule_venue_backfill_job` | Nothing calls it | Kept: the venue-fill ticket decides (SIM-625) |
| `fetch_boxscore` in the backfill's run file | The plan keeps the backfill's read with its run; the nightly load takes the box from the feed | Kept |
| The row builders inside `write_parent_rows.py` (venue, player, team, game) | Parse work inside a write file | Kept for part 6: the live service's copies of the game row and the player row merge with them there |
| The half-inning map (pitch rows, play events) | A merge changes the stored value of a play with no half inning | Kept apart |
| The two upsert builders (box score, Savant) | Two placeholder styles and two stamp columns; a merge changes the SQL text | Kept apart |
| The two date parsers (`_as_date`, the schedule's `_date`) | The schedule's parser takes ISO text only; the workload's also takes a date and a time stamp | Kept apart |
| The pickoff row and the availability row, each built twice | The two copies differ in one rule each | Kept |
| `_validate_row` names a missing key column twice | A fix changes the text stored in `raw.etl_errors` | Kept |
| The batter's hand: one request per batter | The feed holds the same value (7,335 of 7,335 batter-games equal in the recorded games) | Ticket SIM-666 |
| The Savant fence read for `raw.venues` | No code reads the ten columns, and a changed Savant page fails a game's load | Ticket SIM-667 |
| The bullpen load opens the profile database | Its one query reads Postgres only | Ticket SIM-668 |
| The days of rest in game 2 of a doubleheader | The SQL and the function disagree | Ticket SIM-669 |

Step C also corrected what the independent review of Step B reported: the text form of the
connections record leaves the DSN out, and five comments that stated something false now
state what the code does. Three tests could not fail for the reason their name gives; they
can now. Two tests held code that is gone (a writer deleted by an earlier ticket, and the
batch size); they are deleted.

**The checks of Step C.**

- **The recorded games again.** The Step C code loaded the same recorded answers into an
  empty scratch database, on the host's Python. The result is the result of Step B:
  the same 2,349 requests in the same order, the same counts in all four parts of the run,
  and the same 139,845 rows in 12 tables.
- **Every module-level constant** of `ingest/`, Step B against Step C: `BATCH_SIZE` is
  gone, and the text of the resumable sweep's child program changed (it calls the shared
  log setup). No other constant differs.
- **The two batch loops changed nothing on the wire.** `execute_batch` joins the statements
  of 100 rows into one round trip. The loops cut a game's rows into slices of 500, a
  multiple of 100, so the pages of the slices were the pages of the whole list.
- **A test for each merged or moved function:** `set_up_command_log` (and that none of the
  six commands sets the format itself), `check_rows` (a good row, a refused row, a row with
  a warning, no rows), the connections record's text form, the failure streak across calls.
- **Every command** answers `--help`, and the child program of the resumable sweep compiles.

### The second independent review: the Savant, bullpen and park loaders

A second reviewer, told to distrust the builders' own comparisons, ran the old tree and the
new tree in separate processes on 143 cases. It replaced the network, the sleep, the two
database drivers and the log setup with recorders, ran each command as a program, and
compared every event in order as text.

| Result | Cases |
|---|---:|
| Identical, byte for byte | 122 |
| Different only in how the sprint-speed command exits (it now calls `sys.exit(0)`; both exit 0) | 13 |
| Different only in the logger's name on the bullpen command's fetch lines | 5 |
| Different only in the corrected error text of the bullpen write | 2 |
| Different only in the module that an error's trace names | 1 |

It found no difference in a request, a row, an SQL text, a commit, a pause, a retry or an
exit code. It checked 135 URLs with the order of their parameters, every upsert statement,
and each command's help text. The logger's name is the one finding: the bullpen command
prints each logger's name, and its fetch lines now come from `fetch_rosters.py`.

### The comments that stated something false (after the Step C commit)

The rewrite of the ingest page reads every docstring against the code. It and the two
reviews listed 13 comments that the code does not do. They are corrected. A comparison of
the syntax trees, docstrings removed, shows the same code in 13 of the 14 changed Python
files. The 14th differs in one error text of the bullpen write, which named a class that
is gone.

Two of the corrected comments describe a fault in the data, not only in the text:

| Comment | What the code does | Outcome |
|---|---|---|
| `ensure_players`: the box's position is the player's primary position | It is the last position he held in the game, and each load overwrites the stored value. The Data Lab shows the column as the player's position. | Ticket SIM-670 |
| `ensure_managers`: a manager seen again is active again | The function leaves a manager who has a row for the season as he is, so a closed stint stays closed. | Comment corrected; no ticket, because no code reads `season_end` |

The second review also found that the converters read the texts `NaN` and `inf` as numbers,
in the old code and the new: `to_float("NaN")` stores a NaN, and `to_int("NaN")` raises and
rolls a Savant run back (ticket SIM-671).
