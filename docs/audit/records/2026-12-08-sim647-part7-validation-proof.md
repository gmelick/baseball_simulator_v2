# `validation/` holds every tool that measures the model; the odds provider without mixins: the proofs (SIM-647, part 7)

The record behind part 7 of the code layout plan
(`docs/audit/2026-11-23-sim647-code-layout-plan.md`, section 10.5 item 9). The branch is
`sim647-part7-validation`, stacked on part 6. It is not merged.

## What moved

- **`validation/`** is a new program folder, step 14 of the program: measure the model.
  - `accuracy/`: the accuracy comparison against the closing line and its instruments, from
    `scripts/accuracy_comparison.py`, `scripts/accuracy/` and three more scripts.
  - `props/`: the prop and win-probability validation (`make validate-props`), from
    `scripts/validate_props.py` and `simulation/prop_validation.py`, and one reader of the
    prop ground truth, `ground_truth.py` (SIM-618).
  - `weight_fit/`: the designed experiment, the offline draw fit, the SIM-548 shell runs and
    their game lists.
  - `backtesting/`, from `similarity/backtesting/`.
  - Nine tools at the top: `sim_stats.py`, `balanced_game_set.py`, `pool_window_census.py`,
    `fence_check.py`, `boxscore_audit.py`, `measure_filter_cells.py`,
    `running_game_replay.py`, `replay_chi_squared.py` (from `simulation/validation/`), and
    the certifying game set's data file.
- **A tool runs as `python -m validation.<name>`.** The `sys.path` blocks are gone. The
  Dockerfile copies `validation/`; compose mounts it in `app` and `jobs` (the tools import
  the simulator, so a baked copy would run against a newer simulator); `live` does not.
- **The BettingPros provider** (`betting/bettingpros/fetch_odds.py`) is one class with no
  mixins.

## The proofs

**Step A, the move.** Every piece at d2f9b58 against the move, docstrings removed: 932 old
pieces, 894 identical at their mapped path. The 38 others: 26 `sys.path` pieces, the
`__all__` of the deleted `simulation/validation/__init__.py`, 11 functions whose import line,
command text or data path changed, and 2 typing fixes for mypy that change no value. The data
files are byte-identical; the three shell runs changed paths only. All 14 commands answer
`--help` with exit code 0; after Step A every help text equals the old one.

**The odds provider.** All 41 old methods are identical to their new homes under the
conversion rules, and all 40 module items are identical. The recorded BettingPros answers
replayed through the old and the new provider (a fake `urlopen`, no network): 720 calls, 884
rows, 386 requests and 114 log lines, 0 differences. A copy broken on purpose shows 31.

**The prop ground truth (SIM-618).** Each old copy of the reader and the one new reader ran
the same 11 cases: the same results, SQL and arguments. A reader broken on purpose is caught.
One warning word changed ("pairs its props" is "grades its props").

**Step C.** Every module constant of `validation/`, the provider and the probes, before and
after: 12 gone, 4 new, none changed its value. The comment commit: 69 of 74 files have the same
syntax tree with docstrings removed; the other 5 are test files whose operator message changed.

**The stack.** Part 7 was rebased onto part 6 (b4fdd58). Every clashing region kept both
sides' import lines or took part 7's text, then the earlier parts' maps repointed the names.
The comment commit's 18 clashing files have the same syntax tree as the commit before it. The
factory reference `validation.sim_stats.FACTORY_REF` names part 4's module,
`simulation.make_workers:production_machine_factory`.

## The checks

ruff, the format check and mypy (283 files, the twelve program folders) pass on the stack.
The builder's host lanes before the rebase: the 41 affected test files gave the same counts per
file before and after Step A (975 passed, 24 skipped, 3 failed: the host's). The whole unit lane
read 5,995 passed with every failure traced to the missing `sqlglot`. The stacked lane is in the
morning review. Coverage on the host: 86.6% with `validation/` in the gate and three commands
left out (`balanced_game_set`, `pool_window_census`, `offline_draw_fit`: each only reads the
live databases).

**Not run (Docker down):** the container unit lane, the integration lane, an image build with
`COPY validation/`, `docker compose config`, `make validate-props` and `make type-check`.

## What changed on purpose

- **The commands:** `python -m validation.<name>`; `make validate-props` runs
  `python -m validation.props.validate_props`.
- **The prop validation's warning** says "grades"; it logs under
  `validation.props.ground_truth`, once per process.
- **The strikeout labels** are a tuple with the same members.
- **Text:** nine `--help` texts and five test messages.
- **Names:** `sim_stats.FACTORY_REF`, `resolve_state`, `running_game_replay.build_sampler` and
  `day_before` are public; `_read_schedule` is `_parse_schedule`; the backtesting package no
  longer re-exports its modules' names.

No computed number and no flag default changed.
