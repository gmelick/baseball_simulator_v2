# The one thin-sample function changes no value: the proof (SIM-665)

The record behind `profiles/shrink_to_league.py`. The function replaces twelve copies of the
thin-sample rule (the rule that pulls a player-season with few plays toward the league
average). This record shows that the replacement changes no value the program stores or
scores with.

## The method

One frozen copy of the profile database (`/data/sim647_bytecheck/old.duckdb`, built
2026-11-24, every season) served both runs, read-only. Each run built the eight profile
engines in the app image and wrote one JSON file:

- **Run A:** master 8782df7, with the eight `EmpiricalBayesShrinkage` classes.
- **Run B:** the branch `sim665-shrink-to-league`, with the one function.

The script (`results/sim665/engine_digest.py`, a one-off, not committed) wrapped the rule in
each run and recorded four things per engine:

1. **Every thin-sample call.** One SHA-256 hash of the call's own values, league values,
   sample size, prior and result. The hashes go into a sum, so the order of the calls does
   not matter. Equal sums mean that every call with the same inputs gave the same bytes.
2. **Every share** (`eb_alpha`, the share of his own value that a profile keeps).
3. **Every profile after the build:** one hash per profile key over all its fields.
4. **The normalizer, the league rows and the partition** (the matrices the engine scores from).

## The result (2026-12-06)

| Engine | Profiles | Calls | Shrunk values | Own value missing | League missing, own present | Priors | Differences |
|---|---:|---:|---:|---:|---:|---|---:|
| Pitcher | 6,137 | 6,137 | 42,959 | 0 | 0 | 5 | 0 |
| Batter | 4,407 | 22,035 | 145,431 | 0 | 0 | 5 | 0 |
| Fielder | 4,744 | 21,367 | 70,069 | 7,437 | 0 | 15, 25, 50 | 0 |
| Runner (extra bases) | 1,583 | 4,749 | 20,579 | 825 | 0 | 15 | 0 |
| Runner (steals) | 969 | 2,424 | 4,848 | 184 | 0 | 20, 50 | 0 |
| Catcher | 759 | 3,032 | 8,345 | 0 | 0 | 15 | 0 |
| Pitcher against the run | 5,869 | 8,186 | 22,241 | 650 | 0 | 25 | 0 |
| Manager | 308 | 924 | 5,236 | 0 | 0 | 30 | 0 |
| **Total** | **24,776** | **68,854** | **319,708** | | **0** | | **0** |

For every engine the two runs agree on all four records: the calls, the 24,776 shares, every
profile, and the normalizer, the league rows and the partition.

The other four sites:

- **The catcher receiving file** (`bundle/catcher_receiving.py`, two formulas). Both runs
  built the document from the frozen copy's pitch pool: 1,105 catcher-seasons, ten seasons.
  The two documents have the same hash.
- **The park factors** (`profiles/park_factors.py`). The new SQL text multiplies in the other
  order (`2000 * 1.0`, not `1.0 * 2000`). On the 2,970 stored rows the old text and the new
  text give the same value in every row.
- **The catcher's uncaught-third-strike rate** (`profiles/catcher.py`). The new SQL text is
  the old text, character for character. A unit test holds it.

## The one case where the rule changed

Four engines (the pitcher, the batter, the catcher, the manager) returned a missing value
when the league value was missing and the own value was present. The other four kept the
own value. The one function keeps the own value. The frozen copy holds no such cell (the
column "League missing, own present" is 0 for every engine), and the live profiles held none
on 2026-12-04 (0 of 319,992).

## What keeps the proof alive

`tests/unit/profiles/test_shrink_to_league.py` keeps each old formula as a reference function
and compares it with the one function, bit for bit, on random values with missing entries.
It also fails if an engine file defines its own copy again.
