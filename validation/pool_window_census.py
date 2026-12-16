"""
Measure the three pool-window options and the pool-referenced frequency centres
(the owner's questions of 2026-08-20).

WHAT THIS IS
============
Two linked owner rulings of 2026-08-20 frame this census:

  1. **The grade**: the sim's frequencies are graded against the play
     pool's OWN totals (the data the sim draws from), not an external season.
  2. **The window**: which pool era does a game draw from? Three options:
       W1  the pool window, the last three completed seasons plus the current
           one (the window production uses)
       W2  the same without its oldest season
       W3  a rolling 3 years, up to the pool's newest game

The census reads the three from the pool (:func:`pool_windows`), so they roll
when the first game of a new season reaches it. The ruling compared them on
2023-2026, 2024-2026 and the game dates 2023-08-20 to 2026-08-19.

This script measures, per window:

  * pitch pool volume + the per-count outcome shares -> the count-machine
    chain -> the POOL-REFERENCED per-PA centres (BB, K, HBP, pitches/PA);
  * batted-ball (outcome-pool) volume, the per-BIP event mix (1B/2B/3B/HR/
    ROE), the per-cell DP-row rate, and the THINNEST hard-filter cells
    (stand x runners_state x outs — the batted-ball draw's hard filter, 24
    cells per batter hand, which never widens and RAISES on an empty cell);
  * steal-opportunity volume, the thinnest (target, outs, balls, strikes)
    cells, attempt rate and safe share;
  * advancement-pool volume per decision.

It then GRADES the 2026-08-20 diagnosis run (12x150, the measured sim
frequencies) against each window's pool centres, so the owner reads the same
sim against all three references side by side.

THE LABEL CHECK
===============
Per window, the census also compares the pool's chain with REAL plate
appearances counted from ``raw.pitches`` (Postgres): strikeouts, walks, hit by
pitch and pitches per plate appearance, with the relative gap and a PASS or
FAIL at 0.5% (``pools.check_pool_labels.LABEL_CHECK_TOLERANCE``). The pool
centres come from the pool's own labels, so a coding defect in the pool build
moves the centre with the sim, and no band sees it. Two coding defects have
hidden this way: the hit-by-pitch rows coded as balls (SIM-509) and the
two-strike foul tips coded as fouls (SIM-553; strikeouts -4.3% against real
play). The real count shares no label with the pool, so a coding defect opens
a gap here.

The label check reads the chain over the pool rows of real plate appearances
only (``chain_rates(..., pa_only=True)``), so both sides count the same
groups. Its first line proves that: the pool's plate appearances
(``pa_group_count``) must equal the real count, or the window FAILS, because
the two sides no longer read the same plate appearances (for example,
``raw.pitches`` gained games the pool has not been rebuilt for). The centres
stay on every pool row, because the simulator draws them all. A line after
the check prints the all-rows centres' gap for the record; the groups cut
short by a runner out put about +0.6 points on its walks
(``pools/check_pool_labels.py``, THE POPULATION RULE). On the window
2023-2026 the pool's coding reads +0.09% / -0.25% / +0.08% / +0.07%
(strikeouts / walks / hit by pitch / pitches).

The chain solver and the label check live in ``pools/check_pool_labels.py``.

USAGE
-----
    python -m validation.pool_window_census                  # all three windows
    python -m validation.pool_window_census --windows W1     # a subset
    python -m validation.pool_window_census --strict         # exit 1 on a label-check FAIL

Exit codes: 0 done; 1 ``--strict`` and a window's label check failed (a
channel gap, or unequal plate-appearance counts) or could not run (Postgres
unreachable); 2 the sim DuckDB cannot be opened read-only.
"""

from __future__ import annotations

import argparse
from typing import Any

from db.dsn import attach_pg
from pools.check_pool_labels import (
    LABEL_CHECK_TOLERANCE,
    format_gaps,
    format_label_check,
    format_pa_count,
    label_check,
    pool_count_matrix,
    run_label_check,
    solve_chain,
)
from pools.choose_seasons import RECENCY_FLOOR_SEASONS, last_n_seasons
from profiles.sql import sql_seasons
from simulation.setup.build_game_inputs import open_sim_duckdb  # noqa: E402

#: The short names ``--windows`` takes, the keys of :func:`pool_windows`.
WINDOW_KEYS = ("W1", "W2", "W3")


def pool_windows(con: Any) -> dict[str, tuple[str, str]]:
    """Each window's label and SQL predicate, by short name, read from the live pool.

    W1 is the pool window (``pools.choose_seasons.last_n_seasons``). The predicates
    name no alias: every pool table carries ``season`` and ``game_date``.
    """
    w1 = last_n_seasons(con)
    w2 = last_n_seasons(con, RECENCY_FLOOR_SEASONS - 1)
    first, last = con.execute(
        "SELECT CAST(MAX(game_date) - INTERVAL 3 YEAR + INTERVAL 1 DAY AS DATE), "
        "CAST(MAX(game_date) AS DATE) FROM sim.pitch_pool"
    ).fetchone()
    return {
        "W1": (f"W1 {w1[0]}-{w1[-1]}", f"season IN ({sql_seasons(w1)})"),
        "W2": (f"W2 {w2[0]}-{w2[-1]}", f"season IN ({sql_seasons(w2)})"),
        "W3": ("W3 rolling 3y", f"game_date BETWEEN DATE '{first}' AND DATE '{last}'"),
    }


#: The 2026-08-20 diagnosis run's measured sim frequencies (12x150;
#: docs/audit/2026-08-20-sim429-514-diagnosis-results.md). Terminal-PA rates
#: exclude IBB by construction.
SIM = {
    "BB/PA": 0.0850,
    "K/PA": 0.2160,
    "HBP/PA": 0.0113,
    "pitches/PA": 3.940,
    "3B/BIP": 0.00518,
    "DP/opportunity": 0.1417,
    "att/opp 2B": 0.0184,
    "att/opp 3B": 0.0042,
}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Measure the pool windows, their centres and the label check (SIM-553)."
    )
    ap.add_argument(
        "--windows",
        nargs="+",
        choices=WINDOW_KEYS,
        default=None,
        help="the windows to measure, by short name (default: all three)",
    )
    ap.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 when a window's label check fails or cannot run",
    )
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    con = open_sim_duckdb()
    if con is None:
        print("ERROR: cannot open the sim DuckDB read-only.")
        raise SystemExit(2)
    windows = pool_windows(con)

    # The label check reads real plate appearances from Postgres. An
    # attach failure leaves the rest of the census intact and reports the check
    # as NOT RUN; --strict counts that as a failure.
    pg_error: str | None = None
    try:
        attach_pg(con)
    except RuntimeError as exc:
        pg_error = str(exc)
    failed_windows: list[str] = []

    for key in args.windows or WINDOW_KEYS:
        name, pred = windows[key]
        print("\n" + "=" * 78)
        print(f" {name}   ({pred})")
        print("=" * 78)

        # --- pitch pool: volume + chain-implied per-PA centres -------------
        # pool_count_matrix RAISES on a class outside the chain's six, so no
        # class drops out of the centres silently.
        mat = pool_count_matrix(con, pred)
        n_pitch = int(sum(sum(row) for row in mat))
        chain = solve_chain(mat)
        chain_rcy = solve_chain(pool_count_matrix(con, pred, weighted=True))
        print(f" pitch pool: {n_pitch:,} pitches")
        print(
            f"   pool-referenced centres: BB/PA {chain['walk']:.4f}   K/PA {chain['k']:.4f}"
            f"   HBP/PA {chain['hbp']:.4f}   pitches/PA {chain['pitches']:.3f}"
        )
        print(
            f"   recency-weighted chain:  BB/PA {chain_rcy['walk']:.4f}"
            f"   K/PA {chain_rcy['k']:.4f}   HBP/PA {chain_rcy['hbp']:.4f}"
            f"   pitches/PA {chain_rcy['pitches']:.3f}"
        )

        # --- the label check: the chain vs real plate appearances ---------
        # The check reads the chain over the pool rows of real plate
        # appearances only (pa_only), so both sides count the same groups.
        # The centres above stay on every row: the simulator draws them all.
        if pg_error is not None:
            print(f" label check: NOT RUN ({pg_error})")
            failed_windows.append(name)
        else:
            # Both sides must read the same plate appearances. The
            # pool's count comes from the SQL the pa_only chain reads.
            run = run_label_check(con, pred)
            print(
                f" label check (the chain over the pool rows of the {run.n_real:,} real"
                f" PAs vs raw.pitches, tolerance {LABEL_CHECK_TOLERANCE * 100.0:.1f}%):"
                f" {'PASS' if run.ok else 'FAIL'}"
            )
            print(f"   {format_pa_count(run.n_pool, run.n_real)}")
            for line in format_label_check(run.rows):
                print(f"   {line}")
            # For the record: the all-rows centres against the same real PAs.
            # The gap includes the groups cut short (about +0.6 points on
            # walks in 2023-2026), so it is information, not the verdict.
            all_rows = format_gaps(label_check(chain, run.real))
            print(f"   for the record, the all-rows centres vs the same PAs: {all_rows}")
            if not run.ok:
                failed_windows.append(name)

        # --- batted-ball pool: volume, event mix, thin cells ---------------
        n_bip, n_1b, n_2b, n_3b, n_hr, n_roe = con.execute(
            f"SELECT COUNT(*), "
            f"SUM(CASE WHEN events = 'single' THEN 1 ELSE 0 END), "
            f"SUM(CASE WHEN events = 'double' THEN 1 ELSE 0 END), "
            f"SUM(CASE WHEN events = 'triple' THEN 1 ELSE 0 END), "
            f"SUM(CASE WHEN events = 'home_run' THEN 1 ELSE 0 END), "
            f"SUM(CASE WHEN events = 'field_error' THEN 1 ELSE 0 END) "
            f"FROM sim.outcome_pool WHERE {pred} AND dest_outs_consistent"
        ).fetchone()
        print(
            f" batted-ball pool (consistent): {n_bip:,} rows — per BIP: "
            f"1B {n_1b / n_bip:.4f}  2B {n_2b / n_bip:.4f}  3B {n_3b / n_bip:.5f}  "
            f"HR {n_hr / n_bip:.4f}  ROE {n_roe / n_bip:.5f}"
        )
        cells = con.execute(
            f"SELECT stand, runners_state, outs, COUNT(*) AS n "
            f"FROM sim.outcome_pool WHERE {pred} AND dest_outs_consistent "
            f"GROUP BY 1, 2, 3 ORDER BY n ASC LIMIT 5"
        ).fetchall()
        n_cells = con.execute(
            f"SELECT COUNT(*) FROM (SELECT stand, runners_state, outs "
            f"FROM sim.outcome_pool WHERE {pred} AND dest_outs_consistent "
            f"GROUP BY 1, 2, 3)"
        ).fetchone()[0]
        print(f"   hard-filter cells present: {n_cells}/48 (stand x rs x outs); the 5 thinnest:")
        for stand, rs, outs, n in cells:
            print(f"     stand={stand} rs={rs} outs={outs}: {n:,}")
        # The DP rate over runner-on-1B, <2-out cells (the (a) decomposition).
        dp_opp, dp_n = con.execute(
            f"SELECT COUNT(*), SUM(CASE WHEN runner_1b_dest = 0 AND batter_dest = 0 "
            f"THEN 1 ELSE 0 END) FROM sim.outcome_pool WHERE {pred} "
            f"AND dest_outs_consistent AND (runners_state & 1) = 1 AND outs < 2"
        ).fetchone()
        print(f"   DP rows / runner-on-1B <2-out BIP: {dp_n:,}/{dp_opp:,} = {dp_n / dp_opp:.4f}")

        # --- steal pool ----------------------------------------------------
        for target in (2, 3):
            n_opp, n_att, n_sb = con.execute(
                f"SELECT COUNT(*), SUM(CASE WHEN attempted THEN 1 ELSE 0 END), "
                f"SUM(CASE WHEN attempted AND success THEN 1 ELSE 0 END) "
                f"FROM sim.steal_opportunity_pool WHERE {pred} AND target_base = {target}"
            ).fetchone()
            thin = con.execute(
                f"SELECT outs, count_balls, count_strikes, COUNT(*) AS n "
                f"FROM sim.steal_opportunity_pool WHERE {pred} AND target_base = {target} "
                f"GROUP BY 1, 2, 3 ORDER BY n ASC LIMIT 3"
            ).fetchall()
            thin_s = ", ".join(f"o{o} {b}-{s}:{n:,}" for o, b, s, n in thin)
            print(
                f" steal pool [{target}B]: {n_opp:,} opportunities — att/opp "
                f"{n_att / n_opp:.4f}  safe {n_sb / max(1, n_att):.4f}   thinnest cells: {thin_s}"
            )

        # --- advancement pools ---------------------------------------------
        adv = con.execute(
            f"SELECT scenario, from_base, target_base, COUNT(*), "
            f"AVG(CASE WHEN attempted THEN 1.0 ELSE 0.0 END) "
            f"FROM sim.advancement_opportunity_pool WHERE {pred} "
            f"GROUP BY 1, 2, 3 ORDER BY 4 ASC"
        ).fetchall()
        adv_s = "  ".join(f"{s}_{f}_{t}:{n:,}({a:.2f})" for s, f, t, n, a in adv[:4])
        print(f" advancement pools (4 smallest, rows(att_rate)): {adv_s}")

        # --- the grade: the 2026-08-20 sim run vs THIS window's centres -----
        centres = {
            "BB/PA": chain["walk"],
            "K/PA": chain["k"],
            "HBP/PA": chain["hbp"],
            "pitches/PA": chain["pitches"],
            "3B/BIP": n_3b / n_bip,
            "DP/opportunity": dp_n / dp_opp,
        }
        print(" grade of the 2026-08-20 sim run vs this window's pool centres:")
        for k, c in centres.items():
            s = SIM[k]
            print(f"   {k:>16}: sim {s:.4f}  pool {c:.4f}  delta {(s - c) / c * 100.0:+.1f}%")

    con.close()

    print()
    if failed_windows:
        print(f"label check FAILED or NOT RUN on: {', '.join(failed_windows)}")
        if args.strict:
            raise SystemExit(1)
    else:
        print("label check PASSED on every window measured.")


if __name__ == "__main__":
    main()
