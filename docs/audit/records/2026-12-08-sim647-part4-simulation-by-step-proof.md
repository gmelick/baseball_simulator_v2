# `simulation/` laid out by step, with one class per file for the loop and the sampler: the proofs (SIM-647, part 4)

The record behind part 4 of the code layout plan
(`docs/audit/2026-11-23-sim647-code-layout-plan.md`, section 10.5 item 6, and the owner's
decision 10). `simulation/` now follows its three steps: set up the matchup (`setup/`), play the
games (`make_workers.py`, `run_batch.py`, `game/`, `draws/`), summarize the runs (`outputs/`).
`simulate_matchup.py` is the one way in. The game loop (`StateMachine`, from `sim_loop.py` and
six mixin files) is one class whole in `game/play_game.py` (2,891 lines). The sampler
(`FullPoolSampler`, from `full_pool_sampler.py` and eight mixin files) is one class whole in
`draws/sampler.py` (3,410 lines). The branch is `sim647-part4-simulation-by-step`, stacked on
part 3b. It is not merged.

## Step A: the move and the two class merges

The piece comparison, old tree (d2f9b58) against new, docstrings removed:

| | Pieces |
|---|---:|
| Old pieces (43 files) | 1,036 |
| Identical, in the same file | 148 |
| Identical, in a new file | 867 |
| Old pieces with no identical new piece | 21 |

The 21: 16 class headers (the 14 mixin headers are gone; the two classes lost their base
lists), 3 type-check blocks (they told the type checker what one mixin read from another;
mypy passes without them), `StateMachine._move_runner` (it called `RunningGameMixin._clear_base`
and now calls `StateMachine._clear_base`), and `_build_full_pool_sampler` (its two lazy imports
are in sorted order). Ten more pieces differ only in a module name and count as identical once
the old names read as new.

The two merged classes, method by method:

| Class | Methods | From | Identical bodies |
|---|---:|---:|---:|
| `StateMachine` | 48 | 6 files | 47 (`_move_runner`, above) |
| `FullPoolSampler` | 105 | 9 files | 105 |

No method was defined in two mixins, no method calls `super()`, and the class constants are
equal, so the order in which Python searched the mixins decided nothing. The methods follow the
loop's order.

## Step B: the one way in

The simulation seam moved out of the game routes into `simulation/simulate_matchup.py`. 24
requests ran through the games and betting routers on both trees (a fake pool, a fake lineup
resolver, the no-database factory): the status, the `Retry-After` header and the body are equal
in all 24 (8 answers of 200, 10 of 503, 6 of 404); only the `simulated_at` time stamp was left
out. With a stand-in for `sqlglot`, the app's OpenAPI schema equals `frontend/openapi.json` on
both trees, byte for byte. The sampler's two copies of the park-sector expression became one
helper, `_sector_index`; a test holds it equal to both old copies on three park grids (every
sector edge, random angles, float32 angles, rows with no spray).

## The behaviour fingerprint

`scripts/behaviour_fingerprint.py` on the host (Python 3.13.7, numpy 2.1.3), old code against
new: `nodb` 1,000 of 1,000 game hashes equal; `synthetic` 2,000 of 2,000 equal (1,000 seeds,
two flag sets). The in-memory bundle these modes use has no cell index, park geometry,
receiving table, fielder matrices or born-ball features, so the fence stage and four weights
never run there: a coverage run reached 42 of the loop's 48 methods and 62 of the sampler's
105. The method comparison above covers the rest, and the `production` mode exercises it on a
real bundle. **The production fingerprint did not run** (Docker down). Its commands, from
Git Bash on the main checkout, with the new side at this branch's tip:

    M=C:/Users/grego/Documents/baseball_simulator_v2; WT=$M/.claude/worktrees/sim647-part4; OLD=$WT/results/part4/code_old
    mounts() { for f in api pipeline betting ingest profiles pools bundle operations similarity simulation db; do printf -- '-v %s/%s:/app/%s ' "$1" "$f" "$f"; done; }
    MSYS_NO_PATHCONV=1 docker compose -f "$M/docker-compose.yml" --project-directory "$M" run --rm --no-deps -T app sh -c 'mkdir -p /data/sim647p4 && cp -a "$(readlink -f /data/play_pool/engine_artifacts)" /data/sim647p4/bundle_pin'
    MSYS_NO_PATHCONV=1 docker compose -f "$M/docker-compose.yml" --project-directory "$M" run --rm --no-deps -T -v "$OLD:/app" $(mounts "$OLD") -v "$WT/results:/app/results" app python scripts/behaviour_fingerprint.py production --bundle-dir /data/sim647p4/bundle_pin --kwargs-cache results/part4/production_kwargs.json --seeds 4 --out results/part4/fp_old_production.json
    MSYS_NO_PATHCONV=1 docker compose -f "$M/docker-compose.yml" --project-directory "$M" run --rm --no-deps -T -v "$WT:/app" $(mounts "$WT") app python scripts/behaviour_fingerprint.py production --bundle-dir /data/sim647p4/bundle_pin --kwargs-cache results/part4/production_kwargs.json --seeds 4 --out results/part4/fp_new_production.json
    cd "$WT" && python scripts/behaviour_fingerprint.py compare results/part4/fp_old_production.json results/part4/fp_new_production.json

## Step C

The function review's safe findings are done (below); the rest are tickets. The comment
commit changes no code: 27 files, syntax trees equal with docstrings removed.

## The checks

ruff, the format check and mypy pass. The builder ran the host lanes one file per process
(some host tests hang on a Redis socket in the old tree too): with Redis unreachable, the old
tree reads 6,071 passed and the final branch 6,092 passed, with every test's outcome the same in
both; the 21 more are new tests (`test_simulate_matchup.py`, `test_fence_sector_index.py`, two
pinned counts). The failures are the host's (`sqlglot`), the same in both trees.

## What changed on purpose

- **The factory names.** `simulation.run_batch:rng_driven_machine_factory` and
  `simulation.make_workers:production_machine_factory`. The name is part of the result cache's
  key, so each request misses the cache once after the deploy. Compose sets no
  `SIM_MACHINE_FACTORY_REF`.
- **Logger names** follow the modules (`simulation.draws.sampler` and the like).
- **GET /simulate** reads the runner, the factory name and the DuckDB connection before it
  resolves the lineup; the answers are the same.
- **Names that left `api/routes/games.py`** for `simulation/simulate_matchup.py`:
  `_apply_override` is `apply_roster_override`, `_run_batch` is `run_matchup`,
  `_build_prop_set` is `run_matchup_props`.
- **Deleted, with no reader:** `FullPoolSampler._emb_z` and its cache (its one reader was a
  deleted probe), `CONTACT_PITCH_OUTCOME`, the re-exports of the box-score names, a second copy
  of `OUTS_PER_INNING`.
- **Renamed:** `_steal_pick` is `_pick_row` (the steal and pickoff draws use it; the other five
  draws keep their own pick: the Step C commit message says otherwise and is wrong),
  `_DEFAULT_MANAGER_PROFILE` is `_MANAGER_ON`, `_validate_market` is `_market_kind`.

No computed number and no flag default changed.
