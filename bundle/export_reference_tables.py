"""Build step 2: export the intentional-walk rates and the venue run factors into the bundle.

The export writes ``ibb_rates.json`` and ``venue_run_factors.json``, each a ``{"rows": [...]}``
document. ``bundle.read_documents`` holds their file names and their readers.
"""

from __future__ import annotations

import json
import logging
import os

import duckdb

from bundle.read_documents import IBB_RATES_FILE, VENUE_RUN_FACTORS_FILE

log = logging.getLogger("engine_artifacts")


def build_reference_tables(con: duckdb.DuckDBPyConnection, out_dir: str) -> dict[str, int]:
    """Write the intentional-walk rates and the venue run factors into the bundle.

    The rows are the ones the worker's fallback readers take from DuckDB
    (``simulation/production_factory._load_ibb_rates`` and ``_load_venue_run_factors``).
    A table the database lacks writes no file. The worker falls back to DuckDB only when
    the bundle holds neither file; with one file present, the other table reads as None.
    Each file goes in under a temporary name and moves into place in one step. Returns
    the row count per file.
    """
    os.makedirs(out_dir, exist_ok=True)
    counts: dict[str, int] = {}
    tables = (
        (
            IBB_RATES_FILE,
            "SELECT runners_state, outs, is_late, is_close, opportunities, issued "
            "FROM sim.ibb_rates WHERE opportunities > 0 ORDER BY 1, 2, 3, 4",
        ),
        (
            VENUE_RUN_FACTORS_FILE,
            "SELECT venue_id, season, regressed_factor FROM derived.park_factors "
            "WHERE factor_type = 'R' AND regressed_factor IS NOT NULL ORDER BY 1, 2",
        ),
    )
    for name, sql in tables:
        try:
            rows = [list(r) for r in con.execute(sql).fetchall()]
        except duckdb.Error as exc:
            log.warning("SIM-563: %s not written (%s)", name, exc)
            continue
        tmp = os.path.join(out_dir, f"tmp_{name}")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"rows": rows}, fh)
        os.replace(tmp, os.path.join(out_dir, name))
        counts[name] = len(rows)
    log.info("SIM-563: reference tables written: %s", counts)
    return counts
