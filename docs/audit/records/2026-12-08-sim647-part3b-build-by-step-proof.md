# `profiles/`, `pools/` and `bundle/` laid out by step, as plain functions: the proofs (SIM-647, part 3b)

The record behind part 3b of the code layout plan
(`docs/audit/2026-11-23-sim647-code-layout-plan.md`, section 10.5 item 5). The nightly build
was one class, `PlayerProfileComputor`, made of 15 mixins across `profiles/` and `pools/`. It is
now plain functions that take the DuckDB connection; `profiles/build_profiles.py` calls them in
order. The bundle splits into its build half and its load half, one file per step. The branch
is `sim647-part3b-build-by-step`, stacked on part 1b. It is not merged.

## Step A: the move changes no code

A script compared every piece of the old tree (d2f9b58) with the new tree, docstrings removed.

| | Pieces |
|---|---:|
| Old pieces | 527 |
| Identical, in the same file | 278 |
| Identical, in a new file | 247 |
| Old pieces with no identical new piece | 2 |

The two are class headers: the build class names five new method groups, and the steal pool
class split in two (the stolen-base pool and the steal-opportunity pool). The 14 new pieces
with no old twin are six headers of temporary method groups and eight logger lines of new files;
each logger keeps its old fixed name, because a test reads one by name.

## Step B: the class becomes functions

- **Each method against its function.** 50 methods, converted under fixed rules (`self` goes
  and the connection comes first; `self._conn` is `conn`; `self._re_matrix` is the argument
  `re_matrix`; `self._x()` is `x(conn, ...)`; a class constant is a module constant; three
  merged helpers are their calls). 49 are identical. `compute_dp_metrics` drops one line,
  `asof_date = asof or date.today()`, which nothing read after the cutoff helper merged in.
  The SQL text is byte-identical: no line inside a string moved.
- **The recipe.** The old `run` body against the new `build_all`: the same steps, in the same
  order, with the same arguments. The double-play step now receives `re_matrix=re_matrix`.
- **Module-level pieces.** 333 old against 414 new; none gone. Four changed: the four
  shared-view readers of the bundle call one rule, `take_shared`.
- **The league averages.** The old class and the new table-driven function ran on four
  fixture databases (the full schema; no steal tables; no columns of DuckDB migrations 0029
  and 0030; the fielder arm columns only). Both wrote the same SQL, white space aside, and
  the same rows: 30, 26, 30 and 30.
- **One transaction per pool (SIM-661).** Each of the six pool builds (pitch, batted ball,
  stolen base, steal opportunity, advancement, intentional-walk rates) runs its delete and its
  insert in one transaction. `tests/unit/pools/test_replace_pool_rows.py` makes an insert fail
  and reads the old rows back, for the helper and for two real builders. A mutant that runs the
  two statements apart fails 5 of its tests. The two pool rebuild scripts hold their own
  transaction and pass `own_transaction=False`, so nothing nests.
- **The behaviour fingerprint** (`scripts/behaviour_fingerprint.py`, on the host, old code
  against new): `nodb` 100 of 100 game hashes equal; `synthetic` 200 of 200 equal.

## Step C

47 private names that other modules import got public names (the map:
`results/part3b/STEP_B_MAP.md` and `renamed.json` in the worktree). The comment commit changes
no code: 56 files, syntax trees equal with docstrings removed.

## Not run: the build comparison

The full proof of the build is two builds of 2026 on copies of the frozen database
(`/data/sim647_bytecheck/old.duckdb`), one with the old code and one with the new, then a
comparison of every table and every bundle file by content. The script is ready:

    bash /c/Users/grego/Documents/baseball_simulator_v2/.claude/worktrees/sim647-part3b/results/part3b/build_compare/run.sh sim647-part3b-build-by-step d2f9b58

It takes about three hours, one container at a time; its last line reads
`RESULT: SAME BY CONTENT` or `RESULT: N differences`. It did not run: the Docker engine stopped
at 07:01 UTC and did not come back overnight. Its comparison script passed 12 synthetic cases
(5 equal builds read the same, 7 planted changes each read as a difference).

## The checks

ruff, the format check and mypy pass at every commit. On the host, every test file that names
these folders, one file at a time: 3,296 passed (3,222 on the old tree). Four tests fail on the
host only: DuckDB before 1.2 refuses a delete and a re-insert of one key in one transaction
(the host has 1.1.3; the image has 1.5). They pass on DuckDB 1.4.4. After the stacking on part
1b, the operations, pools, profiles and bundle test folders read 1,003 passed together.

## What changed on purpose

- The pools' transaction: a failed insert keeps the old rows. The code now needs DuckDB 1.2 or
  later (ticket filed), and a full rebuild holds the deleted rows until it commits, so its peak
  memory rises.
- `python -m profiles.build_profiles` calls `main()`; the arguments, the logs and the exit codes
  are the same. One help text names `compute_league_averages`. The league-average SQL differs
  in white space only.
- The bullpen workload load opens its connection through `profiles.connection.open_connection`.

## Left as they are, on purpose

The proposal's "change" twins stay, because each changes behaviour: the gate reads each pool's
source state twice; the clean-pitch filter has seven copies and one differs; two reads of one
pool are paired by row number (tickets SIM-635 and SIM-636, which change density weights); the
game-date reader fills 0 in one place and -1 in another; the JSON writer's white space differs.
`EngineArtifacts` stays a class: the class plan makes it a record, but 34 test files build it.
