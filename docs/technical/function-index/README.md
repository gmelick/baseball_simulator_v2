# Function index

Every function, class and method of every Python program file: what it does, what uses it and what it uses. One page per stage of the [code review path](../code-review-path.md), with one table per file, in the order of the [file index](../file-index.md).

`scripts/docs_function_index.py` writes these pages from the code. Do not edit them by hand. Regenerate them with `python scripts/docs_function_index.py`. `tests/unit/test_docs_function_index.py` fails when a page differs from the code.

| Stage | Files | Names | No docstring |
|---|--:|--:|--:|
| [1. The game's vocabulary](01-the-game-s-vocabulary.md) | 4 | 52 | 3 |
| [2. One pitch: the loop](02-one-pitch-the-loop.md) | 4 | 72 | 3 |
| [3. The draws: the sampler](03-the-draws-the-sampler.md) | 4 | 131 | 2 |
| [4. The sampler's data: the bundle](04-the-sampler-s-data-the-bundle.md) | 26 | 113 | 7 |
| [5. The similarity scores](05-the-similarity-scores.md) | 26 | 369 | 95 |
| [6. Profiles and pools: the DuckDB layer](06-profiles-and-pools-the-duckdb-layer.md) | 36 | 107 | 0 |
| [7. Getting data in: the raw tables](07-getting-data-in-the-raw-tables.md) | 42 | 326 | 24 |
| [8. Running many games and reading the results](08-running-many-games-and-reading-the-results.md) | 17 | 303 | 37 |
| [9. Odds and betting](09-odds-and-betting.md) | 7 | 162 | 11 |
| [10. The API](10-the-api.md) | 38 | 436 | 153 |
| [11. Game day: the live service](11-game-day-the-live-service.md) | 5 | 65 | 23 |
| [13. Operations: the stack, the nightly jobs, the backups](13-operations-the-stack-the-nightly-jobs-the-backups.md) | 16 | 149 | 1 |
| [14. Measurement and maintenance tools](14-measurement-and-maintenance-tools.md) | 51 | 690 | 237 |
| **All** | **276** | **2,975** | **596** |

## How to read a row

- **Name**: a function, a class, or a method as `Class.method`. A nested function is part of the function that holds it.
- **What it does**: the first sentence of the docstring. A poor sentence needs a better docstring, not an edit here.
- **Used by**: the functions that name it. A name with no file is in the same file; `file.name` is in another file. `(module level)` is code outside any function. The cell then counts the test files that use it. `registered by` shows the decorator of a function that only a framework calls. `none found` is a function to check: it is dead code, or its user finds it at run time.
- **Used by, the weaker answers**: `by name:` lists the functions that call a method of this name on an object of unknown class; another class with the same method name gets the same list. `Python calls it` marks a special method (`__init__`). `not traced` marks a method whose name a built-in type also has (`get`), so the script cannot tell the calls apart.
- **Uses**: the program's own functions and classes that it names. A cell lists at most 8 names.

## What the script cannot see

The script reads the code and does not run it.

- A call on an object of unknown class (`sampler.draw(...)`) is matched by the method's name, and only when one class in the program defines that name and no built-in type does. A method name that two classes share gets no such match.
- A name built at run time (a table of strings) is not followed. A `getattr(obj, "name")` with the name written out is followed.
- The index leaves out the tests, the database migrations and the frontend.
