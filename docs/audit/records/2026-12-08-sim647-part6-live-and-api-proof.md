# `live/` keeps the watch loop only, and `api/` is laid out by screen: the proofs (SIM-647, part 6)

The record behind part 6 of the code layout plan
(`docs/audit/2026-11-23-sim647-code-layout-plan.md`, section 10.5 item 8). The branch is
`sim647-part6-live-and-api`, stacked on part 5. It is not merged.

- **The live service** (`pipeline/live/`) is `live/`: six files that decide when, and nothing
  else. The work they trigger moved to the step that owns it: the live game state and the
  live game row to `ingest/games/` (`parse_live_state.py`, `write_live_state.py`, the end of
  `write_parent_rows.py`), the posted lineups to `ingest/lineups/`, the current odds to
  `betting/load_current_odds.py`. The service runs `python -m live.run_live`.
- **The app** (`api/`) has its boot in `api/app/` and its routes by screen: `game.py`,
  `slate.py`, `game_feed.py`, `game_runs.py`, `game_models.py`, `data_lab/` (seven files) and
  `similarity/` (two files). uvicorn serves `api.app.main:app`.
- `pipeline/` is gone: part 4 moved `bullpen_usage.py` and this part moved `live/`. The
  Dockerfile, compose, the Makefile, CI and `pyproject.toml` drop it.

## The live half

**Step A, the move.** 170 old pieces, 162 identical in their new file. The 8 others: the
follower's class line, two temporary group class lines, and five logger names that now follow
their module (three log-capture tests follow them).

**Step B, the classes become functions.** 58 methods, 52 identical as functions. The 6 others
differ on purpose: the follower's `__init__`, its play history and lineup memory (now
records), its game-state refresh and two lineup methods. One module constant is new (the
`OffLoop` type).

**The replay.** The league serves a finished game's feed as it stood at any moment
(`feed/live?timecode=`). 32 finished games of 2025 and 2026: 1,079 recorded feeds and their
schedule entries, 775 moments, among them before the lineups, near the start, after the end,
and a postponed game's first entry. A stub odds provider, a fake Redis and a fixed clock; no
outside connection. Old code against Step B:

| Compared | Result |
|---|---|
| Events, moment by moment | 145,174 identical |
| Published messages | 672, the same |
| Database rows | 9,293 equal (lineups 640, game odds 1,428, prop odds 6,105, players 974, games 32, lineup states 32, seed rows 82) |
| A second run with no players seeded | 1,574 rows identical |
| Negative control (one character changed in the role rule) | 194 moments and 11 lineup-state rows differ |

The replay ran on a host PostgreSQL 18 cluster, because Docker was down.

## The app half

**The move.** 24 files moved (the map: `results/part6/api/moves.txt` in the part 6 worktree).
The piece comparison, docstrings removed and import paths read through the map: 423 old
pieces, 418 identical in their new file. The 5 others: three `include_router` lines name the
renamed route modules (`slate`, `game_feed`, `game_runs`), and two functions list their lazy
imports in sorted order. Logger names are unchanged (`api.main`, `api.routes.games` and the
rest), so log searches keep working.

**The routes.** The old and the new app, built on the host with a stand-in for `sqlglot`:
59 routes each, equal row by row and in order (path, methods, name, endpoint, response model,
status code, tags, schema flag and the chain of dependencies). The OpenAPI schema is equal to
`frontend/openapi.json` on both trees.

**The tests.** The 51 test files that import the app ran on the host in the old and the new tree,
with the same stand-in for `sqlglot` and Redis unreachable: 1,438 tests each. 1,356 passed and
69 failed in both trees, the same tests (the failures are the host's: the SQL console's
parser tests need the real `sqlglot`, and some routes wait on Redis). Two test ids changed
name only (`[api/routes/games.py]` is `[api/routes/game.py]`). One test failed in the new
tree on a doubled module name in its import; it is fixed, and its file passes (44 of 44).

## Not run (Docker down)

- The container lane and the integration tests (they skip without Docker).
- The OpenAPI snapshot regeneration. It is not needed: the schema did not change.
- `docker rm -f sim647p6-pg`: a scratch container of the builder, to delete once Docker runs.

## The twins: an owner decision

The plan's Step B for this part merges each pair of twins into one copy: the reader of a
game's feed, the status table, the writer of the game row and the writer of player rows. That
commit changes what the service stores, so it is NOT on this branch. It is on its own branch,
`sim647-part6-twins`, one commit on top of the stack. The replay against it:

- With every player seeded, only the two postponed entries differ: the status reads
  Postponed, not Final. The league marks a postponed game Final in its abstract state (games
  776691 and 824840); the merged status rule lets the coded state win.
- With no player seeded, the old code writes no lineups, players or props, and retries on
  every poll: the live lineup load passed a date as text, asyncpg refused it, and a lineup
  with an unknown player was never written. The merged writer adds 408 players, 640 published
  lineup rows, 5,532 prop rows (now valid against their key) and 32 lineup messages. Games,
  game odds and live states are equal.

Merging the twins fixes that defect. Dropping them keeps the defect; it then needs its own
ticket, and the player-position ticket (SIM-670) stays open.

## What changed on purpose

- **The commands:** `python -m live.run_live`; `uvicorn api.app.main:app`.
- **Logger names** of the moved live files follow their module.
- The once-per-process check of `raw.game_odds.last_seen_at` runs before the first vendor
  read. The play history and the lineup load read the pool at each call.

No computed number and no flag default changed.
