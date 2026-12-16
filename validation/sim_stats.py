"""
The scaled Monte-Carlo box-score harness.

WHAT THIS IS
============
Runs N iterations per game through the PRODUCTION sim (the full-pool sampler
over the engine-artifact bundle) and reports the box line and the per-channel
reads a calibration needs:

  * per-team R / H / HR / 2B / 3B / BB / K / SB / CS against the MLB-2025 baseline
    (this project's own 2025 season, SIM-508);
  * **home vs away** splits and the home win share, the home-field read;
  * the fence stage's counters and the wall-margin band's counters;
  * the outs check: the pitchers' credited outs against the outs each game
    played (the script's one gate: it exits 1 on a difference).

The default is 200 iterations per game (up to thousands), so a per-channel move
is readable above the noise. The harness opens the DuckDB file read-only. While
a nightly build holds the write lock, the open fails: the run then uses a neutral
park factor of 1.0 and says so. The ``--json-out`` record keeps
the per-game series, the park factors and the flag set behind the numbers.

USAGE
-----
    # Sandbox run — 4 games × 200 sims (~3-5 minutes, 1.6k total sims)
    python -m validation.sim_stats --iters 200 744795 661032 564734 825108

    # Tight calibration read — 1000 sims per game
    python -m validation.sim_stats --iters 1000 744795 661032 564734 825108

    # Machine-readable for downstream analysis
    python -m validation.sim_stats --iters 500 --json-out stats.json 744795 ...

    # Toggle the home-field draw weight for an A/B read (0.0 = hard conditioning)
    SIM_HOME_OFF_WEIGHT=1.0 python -m validation.sim_stats --iters 500 ...   # off
    SIM_HOME_OFF_WEIGHT=0.0 python -m validation.sim_stats --iters 500 ...   # production

    # The park kernel's bandwidth (production 0.02; 0 = off). The run PRINTS the
    # park factor and the defense-map sizes it passed, so a neutral no-op can
    # never read as a measured "no effect".
    SIM_PARK_KERNEL_SIGMA=0.02 python -m validation.sim_stats --iters 400 744795 ...
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import time
from pathlib import Path
from typing import Any

import asyncpg

from simulation.game.box_score import BoxScore
from simulation.game.play_game import simulate_game
from simulation.make_workers import production_machine_factory
from simulation.run_batch import GameSpec
from simulation.setup.build_game_inputs import (
    open_sim_duckdb,
    resolve_manager_profiles_onto_state,
    resolve_park_run_factor,
    resolve_venue_id,
    sim_kwargs_from_state,
)
from simulation.setup.resolve_lineup import resolve_game_state  # noqa: E402

FACTORY_REF = "simulation.make_workers:production_machine_factory"

# The MLB-2025 per-team per-game baseline (the calibration target, SIM-508,
# owner decision 2026-08-18): THIS PROJECT'S OWN ingested 2025 season, 2,430
# regular-season Final games and 4,860 team-games, measured 2026-08-18. 2025 sits
# inside the pool window, so the sim is graded against the era it draws from.
# BB includes intentional walks (595 from raw.play_events — the probe counts
# both canonical walk classes). CS includes all scored classes: pitch-steal CS,
# K+CS double plays, and advancing pickoffs (149 from raw.play_events, Rule
# 9.07(h)).
_MLB_2025 = {
    "R": 4.4473,
    "H": 8.2588,
    "HR": 1.1626,
    "2B": 1.5936,
    "3B": 0.1292,
    "BB": 3.1656,
    "K": 8.3525,
    "SB": 0.6251,
    "CS": 0.1922,
}

#: The measured 2025 home win share, over the same 2,430 games (the calibration
#: target, SIM-508).
_MLB_HOME_WIN_PCT = 0.5428

#: The ``SIM_*`` flags the harness prints and records, so an operator reads a
#: result against its configuration. Each is a registered flag of
#: ``simulation/flags.py``. The list is not every model flag: it leaves out the
#: fatigue bandwidths, the pitch cell index, the change draw and most actor powers.
_REALISM_FLAGS = (
    "SIM_MANAGER",
    "SIM_BB_PLATOON",
    "SIM_HOME_OFF_WEIGHT",  # the home-field draw weight (1.0 = off; production 0.0)
    "SIM_PARK_KERNEL_SIGMA",  # the park kernel's bandwidth (0 = off)
    "SIM_CATCHER_RECEIVING",  # the catcher receiving ratio on taken pitches
    "SIM_GOT_AWAY",  # honour the drawn row's got-away fact
    # The play-picker redesign's switches and powers (SIM-523).
    "SIM_PITCH_RESULT_SPLIT",
    "SIM_PITCH_PITCHER_POWER",
    "SIM_RESULT_PITCHER_POWER",
    "SIM_RESULT_BATTER_POWER",
    "SIM_BB_BORN_SIGMA",
    "SIM_BB_CLASS_FILTER",
    "SIM_PARK_WALL_ZONE_ONLY",
    "SIM_FENCE_STAGE",
    # The fence certification's amendments (SIM-478): the born ball's carry in the
    # live park's air, the born-ball kernel's exponent per feature, the wall-margin band.
    "SIM_CARRY_OFFSET",
    "SIM_BB_BORN_PER_FEATURE",
    "SIM_BB_MARGIN_BAND",
    "SIM_MANAGER_DRAW",
    # The manager draw (SIM-427): the pen source, the manager weight and the
    # reliever-draw weights.
    "SIM_BULLPEN_SOURCE",
    "SIM_ACTOR_POWER_MANAGER_USAGE",
    "SIM_RELIEF_ROLE_SIGMA",
    "SIM_RELIEF_PITCHER_POWER",
    "SIM_RELIEF_REST_SIGMA",
    "SIM_RELIEF_PITCHED2D_OFF_WEIGHT",
    "SIM_RELIEF_PITCHES3D_SIGMA",
    "SIM_RELIEF_HAND_OFF_WEIGHT",
    # The running game on the pitch (SIM-554): the pickoff draw before the pitch,
    # the steal draw after it in the pitch's class; 0 = the single pre-pitch draw.
    "SIM_STEAL_PITCH_CLASS",
)


def _dsn() -> str:
    from db.dsn import require_dsn  # the DSN or a loud error: no default password

    return require_dsn()


async def resolve_state(game_pk: int, duck: Any):
    """Resolve the GameState and put the venue park factor on it (SIM-449).

    ``resolve_game_state`` fills the lineups, the hand maps and the per-position
    defense maps.  It does NOT fill ``park_run_factor``.  The API endpoint resolves
    that from Postgres plus DuckDB before it builds the kwargs, so the harness does
    the same here.  A ``duck`` of ``None`` gives a neutral 1.0 — the same fallback
    the API takes.
    """
    conn = await asyncpg.connect(_dsn())
    try:
        state = await resolve_game_state(conn, game_pk, seed=0)
        state.park_run_factor = await resolve_park_run_factor(
            conn, duck, int(game_pk), int(getattr(state, "season", 2024) or 2024)
        )
        # The venue itself, for the fence stage.
        venue = await resolve_venue_id(conn, int(game_pk))
        if venue is not None:
            state.park = str(venue)
        # Each side's manager profile and the league means (the steal weight's inputs).
        resolve_manager_profiles_onto_state(state, duck)
        return state
    finally:
        await conn.close()


def _per_team_box(result, lineup_ids: set[int]) -> dict[str, int]:
    """Aggregate one team's box from boxscore lines filtered by lineup ids.

    The boxscore is keyed by player_id; we partition into home/away by which
    lineup the player belongs to.  This is approximate when a player appears in
    both lineups (extremely rare in a single game) but good enough for the
    per-half rate stat reads.
    """
    box = result.boxscore
    line_keys = ("h", "hr", "b2", "b3", "ab", "k", "bb", "r", "sb", "cs")
    out = dict.fromkeys(line_keys, 0)
    for pid, ln in box.lines.items():
        if int(pid) not in lineup_ids:
            continue
        for key in line_keys:
            out[key] += int(getattr(ln, key, 0))
    return out


def _game_summary(result, *, home_ids: set[int], away_ids: set[int]) -> dict:
    """Per-game summary: both-teams totals + per-team home/away splits + final R."""
    home_box = _per_team_box(result, home_ids)
    away_box = _per_team_box(result, away_ids)
    home_R = int(getattr(result, "home_score", 0))
    away_R = int(getattr(result, "away_score", 0))
    # Both-teams totals (sum across box lines, since the boxscore covers everyone).
    box = result.boxscore
    h = hr = b2 = b3 = ab = k = bb = sb = cs = p_outs = 0
    for ln in box.lines.values():
        p_outs += int(getattr(ln, "outs_recorded", 0) or 0)
        h += ln.h
        hr += ln.hr
        b2 += ln.b2
        b3 += ln.b3
        ab += ln.ab
        k += ln.k
        bb += ln.bb
        sb += ln.sb
        cs += ln.cs
    return {
        "R": home_R + away_R,
        "H": h,
        "HR": hr,
        "2B": b2,
        "3B": b3,
        "BB": bb,
        "K": k,
        "AB": ab,
        "SB": sb,
        "CS": cs,
        # Per-half (home vs away batting), for the home-field read:
        "home_R": home_R,
        "away_R": away_R,
        "home_H": home_box["h"],
        "away_H": away_box["h"],
        "home_HR": home_box["hr"],
        "away_HR": away_box["hr"],
        # Winner flag (home wins on home_R > away_R; tie => neither).
        "home_win": int(home_R > away_R),
        "away_win": int(away_R > home_R),
        "tie": int(home_R == away_R),
        # The outs on the pitchers' lines, and the outs the game played. A
        # result without ``outs_played`` gives None.
        "p_outs": p_outs,
        "outs_played": getattr(result, "outs_played", None),
    }


#: The outs check names at most this many differing game-simulations.
MAX_NAMED_MISMATCHES = 5


def outs_credit_check(per_game: list[list[dict]]) -> dict[str, Any]:
    """Compare the pitchers' credited outs with the outs each game played (SIM-557).

    ``per_game`` is the list of per-game lists of game summaries that
    ``_game_summary`` builds.  The check returns the mean credited outs a
    game-simulation, the mean played outs, and the count of game-simulations
    where the two differ.  The check is available only when every summary
    carries a played count.  An older simulator carries none: then the played
    mean is None, the mismatch count is 0 and ``available`` is False.

    The two counts are an identity, so this check is the script's one gate:
    ``main`` exits 1 when the check is available and any game-simulation
    differs.  The script's other reads stay reads.

    ``first_mismatches`` names up to ``MAX_NAMED_MISMATCHES`` game-simulations
    that differ, in run order: the game's index in ``per_game``, the
    iteration's index in that game (the seed in ``main``) and both counts.
    The operator replays a named game-simulation from these.
    """
    flat = [s for game in per_game for s in game]
    first_mismatches: list[dict[str, int]] = []
    for gi, game in enumerate(per_game):
        for it, s in enumerate(game):
            played_it = s.get("outs_played")
            credited_it = int(s.get("p_outs", 0) or 0)
            if played_it is None or credited_it == int(played_it):
                continue
            if len(first_mismatches) < MAX_NAMED_MISMATCHES:
                first_mismatches.append(
                    {
                        "game_index": gi,
                        "iteration": it,
                        "credited": credited_it,
                        "played": int(played_it),
                    }
                )
    credited = [float(s.get("p_outs", 0) or 0) for s in flat]
    played_raw = [s.get("outs_played") for s in flat]
    available = bool(flat) and all(p is not None for p in played_raw)
    credited_mean = statistics.mean(credited) if credited else 0.0
    if not available:
        return {
            "credited_per_game": credited_mean,
            "played_per_game": None,
            "mismatch_game_sims": 0,
            "available": False,
            "first_mismatches": [],
        }
    played = [int(p) for p in played_raw if p is not None]
    mismatch = sum(
        1 for s, p in zip(flat, played, strict=True) if int(s.get("p_outs", 0) or 0) != p
    )
    return {
        "credited_per_game": credited_mean,
        "played_per_game": statistics.mean(played),
        "mismatch_game_sims": mismatch,
        "available": True,
        "first_mismatches": first_mismatches,
    }


def _outs_credit_line(check: dict[str, Any]) -> str:
    """The report line of the outs check."""
    credited = f"pitcher outs a game: credited {check['credited_per_game']:.2f}, "
    if not check["available"]:
        return credited + "played: not available (the simulator predates SIM-557)"
    return (
        credited + f"played {check['played_per_game']:.2f}; "
        f"game-sims where they differ: {check['mismatch_game_sims']}"
    )


def _outs_mismatch_lines(check: dict[str, Any], game_pks: list[int]) -> list[str]:
    """One line for each differing game-simulation the check names (SIM-557).

    ``game_pks`` maps the check's game index to the game_pk.  The iteration
    index is the seed that ``main`` passes to ``simulate_game``.
    """
    lines = []
    for m in check.get("first_mismatches", []):
        gi = int(m["game_index"])
        gp = game_pks[gi] if 0 <= gi < len(game_pks) else gi
        lines.append(
            f"  game {gp} seed {m['iteration']}: credited {m['credited']}, played {m['played']}"
        )
    return lines


def _mean_sd(xs: list[float]) -> tuple[float, float]:
    if not xs:
        return 0.0, 0.0
    if len(xs) == 1:
        return float(xs[0]), 0.0
    return float(statistics.mean(xs)), float(statistics.stdev(xs))


def _aggregate(per_game: list[list[dict]]) -> dict:
    """Roll up a list of per-game (one entry per iter) summaries to a single
    flat dict of per-channel means.  Returns both raw means AND per-team means
    where the convention (per-team = both-teams-total / 2) applies."""
    flat: list[dict] = [s for game in per_game for s in game]
    n = len(flat)
    keys_total = ("R", "H", "HR", "2B", "3B", "BB", "K", "SB", "CS")
    keys_half = ("home_R", "away_R", "home_H", "away_H", "home_HR", "away_HR")
    win_keys = ("home_win", "away_win", "tie")
    means: dict[str, float] = {}
    for k in (*keys_total, *keys_half, *win_keys):
        means[k] = statistics.mean([float(s.get(k, 0)) for s in flat]) if flat else 0.0
    # Standard deviation on R only — the per-iteration variance is the read that
    # tells us whether 200 sims is enough at this game count.
    r_mean, r_sd = _mean_sd([float(s["R"]) for s in flat])
    means["_n_iters"] = n
    means["_R_sd"] = r_sd
    means["_R_se"] = r_sd / max(1, n) ** 0.5
    return means


def _print_report(agg: dict, *, n_games: int) -> None:
    print("\n" + "=" * 72)
    print(
        f" SIM_STATS — n_games={n_games}  n_iters_total={agg['_n_iters']}  "
        f"R sd={agg['_R_sd']:.3f}  R se={agg['_R_se']:.4f}"
    )
    print("=" * 72)

    # Both-teams totals per game.
    keys = ("R", "H", "HR", "2B", "3B", "BB", "K", "SB", "CS")
    print("\n--- Both-teams per game ---")
    print("  " + "  ".join(f"{k}={agg[k]:6.2f}" for k in keys))

    # Per-team vs MLB baseline.
    print("\n--- Per-team (both-teams / 2) vs MLB-2025 ---")
    for k in keys:
        sim = agg[k] / 2.0
        mlb = _MLB_2025.get(k, 0.0)
        delta_pct = ((sim - mlb) / mlb * 100.0) if mlb else 0.0
        print(f"  {k:3s} sim={sim:6.2f}   mlb={mlb:6.2f}   delta={delta_pct:+6.1f}%")

    # The home-field read: home_win_pct and home vs away R/H/HR.
    print("\n--- SIM-412 home-field validation ---")
    home_win = agg["home_win"]
    away_win = agg["away_win"]
    decisive = home_win + away_win
    home_win_pct = home_win / decisive if decisive > 0 else 0.0
    print(f"  home_win_pct = {home_win_pct:.3f}   (target MLB ~{_MLB_HOME_WIN_PCT:.3f})")
    print(
        f"  home R/g     = {agg['home_R']:5.2f}   "
        f"away R/g = {agg['away_R']:5.2f}   "
        f"delta = {agg['home_R'] - agg['away_R']:+.3f}  (target +0.13)"
    )
    print(
        f"  home H/g     = {agg['home_H']:5.2f}   "
        f"away H/g = {agg['away_H']:5.2f}   "
        f"delta = {agg['home_H'] - agg['away_H']:+.3f}"
    )
    print(
        f"  home HR/g    = {agg['home_HR']:5.2f}   "
        f"away HR/g = {agg['away_HR']:5.2f}  (no bias here — should be ~0)"
    )

    # Calibration heuristic: precision is good when R-SE < ~0.05.
    se = agg["_R_se"]
    if se > 0.10:
        verdict = "NOISY — bump iters above this read"
    elif se > 0.05:
        verdict = "moderate — fine for trend reads"
    else:
        verdict = "TIGHT — calibration-grade signal"
    print(f"\n--- precision: R standard error = {se:.4f}  ({verdict}) ---")


# The fence stage's own counters and their read (the fence certification,
# SIM-478, plan §7 D).
#: passed <= 0.1% of air balls; no matching rows <= 0.5%; over = 9 +/- 1%.
FENCE_PASSED_MAX = 0.001
FENCE_NO_ROWS_MAX = 0.005
FENCE_OVER_CENTRE = 0.09
FENCE_OVER_TOL = 0.01


def _fence_counter_summary(counts: Any) -> tuple[str, dict[str, Any]]:
    """One report line and one record for the sampler's ``fence_counts``.

    The six entries are [over, short, band, passed, no matching rows, not an
    air ball]; a ground ball, a popup or a bunt counts in BOTH short and
    not-an-air-ball, so air balls = over + (short - not_air) + band + passed.
    A five-entry array (an older sampler) has no sixth counter: the summary
    treats every short ball as an air ball and says so. Every share, the
    no-matching-rows share included, is over the air balls; the check
    script's ``counters_read`` (``validation/fence_check.py``) uses the
    same denominator, so one lane reads the same number in both.
    """
    c = [int(x) for x in (counts if counts is not None else [])]
    over, short, band, passed, no_rows = (c + [0] * 5)[:5]
    has_not_air = len(c) >= 6
    not_air = c[5] if has_not_air else 0
    air = over + (short - not_air) + band + passed
    shares = {
        "over": over / air if air else None,
        "passed": passed / air if air else None,
        "no_rows": no_rows / air if air else None,
    }

    def _pct(key: str, digits: int) -> str:
        v = shares[key]
        return f"{v * 100:.{digits}f}%" if v is not None else "n/a"

    text = (
        f"fence stage: over {over} ({_pct('over', 1)} of air balls) · short {short} · band {band} "
        f"· passed {passed} ({_pct('passed', 2)}) · no matching rows {no_rows} "
        f"({_pct('no_rows', 2)}) · not an air ball "
        + (str(not_air) if has_not_air else "n/a (a five-entry sampler; short counts every class)")
    )
    record = {
        "fence_counts": c,
        "fence_air_balls": air,
        "fence_over_share": shares["over"],
        "fence_passed_share": shares["passed"],
        "fence_no_rows_share": shares["no_rows"],
    }
    return text, record


def _margin_counter_summary(
    counts: Any, air_balls: int | None = None
) -> tuple[str, dict[str, Any]]:
    """One report line and one record for the sampler's ``bb_margin_counts``
    (the wall-margin band, plan §12.7): [applied, fallback (too few rows), skipped
    (not an air ball / over / no margin / off)]. The applied share is over
    the air balls when the caller gives their count (the fence counters'
    denominator); without it the line says "n/a". Informational: no read,
    no threshold."""
    c = [int(x) for x in (counts if counts is not None else [])]
    applied, fallback, skipped = (c + [0] * 3)[:3]
    share = applied / air_balls if air_balls else None
    share_txt = f"{share * 100:.1f}% of air balls" if share is not None else "n/a of air balls"
    text = (
        f"wall-margin band: applied {applied} ({share_txt}) · fallback {fallback} "
        f"· skipped {skipped}"
    )
    record = {
        "bb_margin_counts": c[:3] if c else [],
        "bb_margin_applied_share": share,
    }
    return text, record


def _fence_d_read(record: dict[str, Any]) -> tuple[str, bool]:
    """The §7 D thresholds as a read: PASS when every share sits inside."""
    over = record.get("fence_over_share")
    passed = record.get("fence_passed_share")
    no_rows = record.get("fence_no_rows_share")
    if over is None or passed is None or no_rows is None:
        return "D: no air balls counted — FAIL", False
    ok = (
        passed <= FENCE_PASSED_MAX
        and no_rows <= FENCE_NO_ROWS_MAX
        and abs(over - FENCE_OVER_CENTRE) <= FENCE_OVER_TOL
    )
    text = (
        f"D: passed {passed * 100:.2f}% (<= {FENCE_PASSED_MAX * 100:.1f}%), "
        f"no rows {no_rows * 100:.2f}% (<= {FENCE_NO_ROWS_MAX * 100:.1f}%), "
        f"over share {over * 100:.1f}% ({FENCE_OVER_CENTRE * 100:.0f} ± {FENCE_OVER_TOL * 100:.0f}%)"
        f" — {'PASS' if ok else 'FAIL'}"
    )
    return text, ok


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("game_pks", type=int, nargs="+")
    ap.add_argument("--iters", type=int, default=200, help="Iterations per game (default 200).")
    ap.add_argument(
        "--json-out",
        type=str,
        default=None,
        help="If set, write the per-channel aggregate + per-game series to this JSON file.",
    )
    args = ap.parse_args()

    started = time.perf_counter()
    per_game: list[list[dict]] = []
    print(
        f"sim_stats: {len(args.game_pks)} games × {args.iters} sims = "
        f"{len(args.game_pks) * args.iters} total sims"
    )
    # Name every realism input: a silent no-op (an empty defense map, a neutral
    # park factor) would otherwise look exactly like a measured "no effect".
    print("  flags: " + "  ".join(f"{n}={os.environ.get(n, '<unset>')}" for n in _REALISM_FLAGS))
    duck = open_sim_duckdb()
    if duck is None:
        print(
            "  sim DuckDB: UNAVAILABLE — every park_run_factor falls back to 1.0. "
            "The park kernel (SIM_PARK_KERNEL_SIGMA) is a NO-OP for this run. Do not "
            "read it as 'no effect'."
        )
    else:
        print("  sim DuckDB: open (read-only) — the harness resolves a park factor per game.")

    park_factors: dict[int, float] = {}
    fence_counts: Any = None
    margin_counts: Any = None
    try:
        for gp in args.game_pks:
            state = asyncio.run(resolve_state(gp, duck))
            pf = float(getattr(state, "park_run_factor", 1.0) or 1.0)
            n_home = len(getattr(state, "home_defense", {}) or {})
            n_away = len(getattr(state, "away_defense", {}) or {})
            park_factors[int(gp)] = pf
            print(
                f"  game {gp}: park_run_factor={pf:.4f}"
                + ("  [NEUTRAL — the park kernel cannot act]" if pf == 1.0 else "")
                + f"   defense home={n_home}/9 away={n_away}/9"
                + ("  [EMPTY — the fielder factor cannot act]" if not (n_home and n_away) else "")
            )
            home_ids = {int(x) for x in (getattr(state, "home_lineup", []) or [])}
            away_ids = {int(x) for x in (getattr(state, "away_lineup", []) or [])}
            # Include pitchers so per-pitcher pitching stats roll into "home/away".
            if getattr(state, "home_pitcher_id", None):
                home_ids.add(int(state.home_pitcher_id))
            if getattr(state, "away_pitcher_id", None):
                away_ids.add(int(state.away_pitcher_id))
            kw = sim_kwargs_from_state(state)
            spec = GameSpec(machine_factory=FACTORY_REF, sim_kwargs=dict(kw))
            machine = production_machine_factory(0, spec)
            # The fence counters live on the process-cached sampler (one object
            # across games), so they accumulate over the run; the first machine
            # zeroes them so the run reads its own.
            fp = getattr(machine, "full_pool_sampler", None)
            if fp is not None and hasattr(fp, "fence_counts"):
                if fence_counts is None:
                    fp.fence_counts[:] = 0
                fence_counts = fp.fence_counts
            # The wall-margin band's counters, the same way (a sampler without
            # them skips the line).
            if fp is not None and hasattr(fp, "bb_margin_counts"):
                if margin_counts is None:
                    fp.bb_margin_counts[:] = 0
                margin_counts = fp.bb_margin_counts
            game_summaries: list[dict] = []
            for seed in range(args.iters):
                machine.boxscore = BoxScore()  # reset per iteration
                res = simulate_game(state_machine=machine, seed=seed, **kw)
                game_summaries.append(_game_summary(res, home_ids=home_ids, away_ids=away_ids))
            per_game.append(game_summaries)
            # Per-game one-line summary so a long run shows progress.
            gm_means = {
                k: statistics.mean([float(s[k]) for s in game_summaries])
                for k in ("R", "H", "HR", "BB", "K", "home_R", "away_R")
            }
            print(
                f"  game {gp}: "
                + "  ".join(f"{k}={gm_means[k]:.2f}" for k in ("R", "H", "HR", "BB", "K"))
                + f"   (h_R={gm_means['home_R']:.2f}/a_R={gm_means['away_R']:.2f})"
            )
    finally:
        if duck is not None:
            duck.close()

    elapsed = time.perf_counter() - started
    agg = _aggregate(per_game)
    _print_report(agg, n_games=len(args.game_pks))
    # The fence stage's counters and their read (plan §7 D). A read, not a gate:
    # the harness's exit code does not change.
    fence_text, fence_record = _fence_counter_summary(fence_counts)
    print("\n--- SIM-478 the fence stage ---")
    print("  " + fence_text)
    print("  " + _fence_d_read(fence_record)[0])
    margin_record: dict[str, Any] = {}
    if margin_counts is not None:
        margin_text, margin_record = _margin_counter_summary(
            margin_counts, fence_record.get("fence_air_balls")
        )
        print("  " + margin_text)
    # The outs check. The credited and played outs are an identity, so this line
    # is the script's one gate (the exit comes after the record).
    outs_check = outs_credit_check(per_game)
    print("\n--- SIM-557 the outs check ---")
    print("  " + _outs_credit_line(outs_check))
    print(f"\nelapsed: {elapsed:.1f}s")

    if args.json_out:
        out = {
            "n_games": len(args.game_pks),
            "iters_per_game": args.iters,
            "game_pks": args.game_pks,
            "elapsed_s": elapsed,
            "aggregate": agg,
            "per_game": per_game,
            # The record names the park factor and the flag set that produced
            # these numbers, so a later reader can tell a real effect from a
            # neutral no-op.
            "park_run_factors": {str(k): v for k, v in park_factors.items()},
            "env": {n: os.environ.get(n) for n in _REALISM_FLAGS},
            # The fence stage's counters over the run, and the wall-margin
            # band's when the sampler has them.
            **fence_record,
            **margin_record,
            # The outs check's three numbers (played is None when the results
            # carry no ``outs_played``).
            "outs_credited_per_game": outs_check["credited_per_game"],
            "outs_played_per_game": outs_check["played_per_game"],
            "outs_mismatch_game_sims": outs_check["mismatch_game_sims"],
            "outs_first_mismatches": [
                {**m, "game_pk": args.game_pks[m["game_index"]]}
                for m in outs_check["first_mismatches"]
            ],
        }
        Path(args.json_out).write_text(json.dumps(out, indent=2))
        print(f"wrote {args.json_out}")

    if outs_check["available"] and outs_check["mismatch_game_sims"] > 0:
        print(
            f"FAIL: the pitchers' outs differ from the outs played in "
            f"{outs_check['mismatch_game_sims']} game-sims"
        )
        # Name the game-simulations to replay: the first few, in run order.
        for line in _outs_mismatch_lines(outs_check, args.game_pks):
            print(line)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
