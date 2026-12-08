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
