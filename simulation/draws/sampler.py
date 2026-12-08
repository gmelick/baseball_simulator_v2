"""The full-pool similarity sampler: every draw of the simulator.

Each draw scores a hard-filtered pool of real plays by the applicable
similarity engines and takes one row by that weight. The pitch draw's weight
factorizes so its cost amortizes::

    w_i = f_pitcher[pid:season_i] * f_batter[bid:season_i]
          * f_situation(state, sit_i) * recency_i

The pitcher factor is fixed for a half-inning; the batter factor and the
situation kernel for a plate appearance. Each pitch is then one ``searchsorted``
draw from the live count's CDF. A missing artifact or key leaves its factor
neutral (1.0), so the sampler runs on a partial bundle.

:class:`FullPoolSampler` is one class, whole in this file. Its methods follow
the order of a game: the constructor and the state each draw keeps, the shared
machinery, the pitching-change and reliever draws, the pickoff and steal draws,
the pitch draw, the pitch-result draw, the fence stage, the fielding draw and
the advancement draws. The module-level helpers live in
:mod:`simulation.draws.kernels`.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np

from bundle.load_bundle import EngineArtifacts
from bundle.read_documents import carry_predict, parse_group_key, recv_block_cell, recv_zone_group
from bundle.worker_pools import STEAL_PITCH_CLASS_CODE, HandPool, StealPool
from simulation.draws.filter_cells import (
    DEFAULT_MIN_CELL,
    N_BAND,
    N_BASE,
    N_COUNT,
    N_OUTS,
    score_band,
    score_band_array,
)
from simulation.draws.kernels import (
    _PITCH_FEATURE_WEIGHTS,
    _count_cell,
    _group_rows,
    _raise_neutral,
    _repower_neutral,
)
from simulation.vocabulary import FIELD_POSITION_NAMES

#: The steal pool's warning keeps the sampler's logger name.
log = logging.getLogger("simulation.draws.sampler")


class FullPoolSampler:
    """The similarity-weighted draws over one engine-artifact bundle.

    Every switch, power and bandwidth defaults to the value that makes its
    factor a no-op (a power of 1.0, a sigma of 0.0, a weight of 1.0), except
    ``steal_pitch_class``, which defaults to on. The production factory sets
    them from the ``SIM_*`` flags.
    """

    def __init__(
        self,
        artifacts: EngineArtifacts,
        rng: np.random.Generator | None = None,
        *,
        sit_sigma: float = 2.0,
        platoon_off_weight: float = 0.6,
        home_off_weight: float = 1.0,
    ) -> None:
        self.a = artifacts
        self.rng = rng if rng is not None else np.random.default_rng()
        #: The situation kernel's bandwidth (``SIM_SIT_SIGMA``).
        self.sit_sigma = float(sit_sigma)
        self._init_base()
        self._init_pitch()
        self._init_pitch_result()
        self._init_fielding(platoon_off_weight, home_off_weight)
        self._init_fence()
        self._init_steal()
        self._init_advancement()
        self._init_manager()

    # ===================================================================
    # The state of each draw, set up by __init__ in this order.
    # ===================================================================

    def _init_base(self) -> None:
        """The shared caches and the as-of cutoff."""
        #: Per-hand one-time precompute of the pitch pool (``_pool_meta``).
        self._pool_cache: dict[str, dict] = {}
        #: The point-in-time cutoff of a backtest, a YYYYMMDD integer. None draws
        #: from the whole pool, as a live game does; set, every draw refuses
        #: plays from after that date.
        self.asof_ymd: int | None = None
        self._asof_masks: dict[int, np.ndarray] = {}
        #: The power each actor's score matrix is raised to, by matrix name
        #: (``SIM_ACTOR_POWER_<NAME>``). 1.0 is the raw 0-to-1 score; 0 turns
        #: the actor's factor off. A matrix the bundle lacks, or a live actor
        #: or pool row the matrix lacks, is neutral (1.0).
        self.actor_power: dict[str, float] = {}
        #: Matrix name -> each actor-embedding row's matrix column (-1 = unscored).
        self._emb_to_mat_cache: dict[str, np.ndarray] = {}
        #: The draw-neutral rule's caches: the live pitcher's score vector, and
        #: the mean scored weight per (hand, actor, key, power).
        self._prof_score_cache: dict[str, np.ndarray] = {}
        self._neutral_cache: dict[tuple, float] = {}
        #: The z-scored actor embeddings (``_emb_z``).
        self._steal_emb_z: dict[str, np.ndarray] = {}

    def _init_pitch(self) -> None:
        """The pitch draw's live matchup, its weights and the cell index."""
        #: The live matchup: the batter hand, the half-inning base weight (the
        #: pitcher factor times recency, cutoff applied) and the per-PA
        #: count-bucket CDFs.
        self._hand: str | None = None
        self._base: np.ndarray | None = None
        self._bucket_cdf: list | None = None
        #: The half-inning's pitcher factor; the result draw re-raises it.
        self._f_pitcher_vec: np.ndarray | None = None
        #: The pitch draw's powers on the pitcher and batter factors (1.0 =
        #: the raw score). ``result_pitcher_power`` is absolute: the result
        #: draw re-raises from ``pitch_pitcher_power`` to it.
        self.pitch_pitcher_power = 1.0
        self.pitch_batter_power = 1.0
        #: The per-matchup neutral values the result draw re-raises an
        #: unscored row by.
        self._pitcher_neutral_adj = 1.0
        self._bat_neutral_rb = 1.0
        #: The last RESULT row (the play; its got-away and born-ball reads) and
        #: the last PITCH-draw row (the pitch thrown), as global pitch-pool
        #: indices. The two are equal while the split is off; None before any
        #: draw or after an empty-bucket fallback.
        self._pp_last_i: int | None = None
        self._pp_pitch_i: int | None = None
        #: The conditioning weights, each off by default (a 0.0
        #: sigma or a 1.0 weight runs no multiplication). Fatigue: Gaussians on
        #: |live - row| pitch count and times through the order, normalized to
        #: a mean of 1 within each count bucket; a row with an unknown value is
        #: neutral. The batting side: a row whose side mismatches the live one
        #: is multiplied by ``pitch_home_off_weight`` (0.0 = a hard match).
        self.fatigue_pc_sigma = 0.0
        self.fatigue_tto_sigma = 0.0
        self.pitch_home_off_weight = 1.0
        #: The pitch-draw cell index. Off, the per-PA weight covers
        #: the whole pool. On, each plate appearance selects its hard-filter
        #: cell -- (runners, outs, score band, batting side) -- and assembles
        #: the same weights over that cell's twelve count sub-cells only. A
        #: sub-cell under ``pitch_min_cell`` rows widens in a fixed order (band,
        #: then side, then count); ``widen_counts`` counts the draws per level.
        #: A pool without ``bat_home`` has no side dimension.
        self.pitch_cell_index = False
        self.pitch_min_cell = DEFAULT_MIN_CELL
        self._cell_cache: dict[str, dict] = {}
        #: The current PA's per-count sub-cell rows, widening levels and keys
        #: (the cell path only; None on the whole-pool path).
        self._pa_rows: list[np.ndarray] | None = None
        self._pa_levels: list[int] | None = None
        self._pa_keys: list[tuple] | None = None
        #: Draws per widening level 0..3.
        self.widen_counts = np.zeros(4, dtype=np.int64)
        #: Per-count raw per-PA weights and pitcher / batter factors, kept only
        #: while the split is on (the result draw re-weights them).
        self._bucket_w: list[np.ndarray | None] | None = None
        self._bucket_fp: list[np.ndarray | None] | None = None
        self._bucket_fb: list[np.ndarray | None] | None = None

    def _init_pitch_result(self) -> None:
        """The split's switches and bandwidths and the receiving ratio."""
        #: The pitch / pitch-result split (``SIM_PITCH_RESULT_SPLIT``). Off,
        #: one draw picks the pitch and its result. On, the result draw weighs
        #: the pitch draw's candidate rows by the pitch engine's similarity to
        #: the drawn pitch (bandwidth ``result_pitch_sigma``; 0 = the result is
        #: the pitch row), re-raises the pitcher and batter factors to their
        #: result powers, and divides by each row's local density under the
        #: same kernel (``result_density_power``; 1.0 = the full correction,
        #: 0 = off). The density correction keeps the split's marginals on the
        #: single draw's at neutral powers: without it the ball share fell 7%
        #: and walks 37% (the probe of 2026-09-08).
        self.pitch_result_split = False
        self.result_pitch_sigma = 1.0
        self.result_pitcher_power = 1.0
        self.result_batter_power = 1.0
        self.result_density_power = 1.0
        #: Per-hand (mean, std, complete-row mask) of the pitch pool's geometry.
        self._pp_geom_stats: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        #: The catcher receiving ratio (``SIM_CATCHER_RECEIVING``), the last
        #: factor of the pitch-result draw, on taken pitches only. A called
        #: strike times the live catcher's framing multiplier at its zone
        #: group, a ball times its mirror, a got-away times his blocking ratio
        #: and the other taken rows times its mirror; the taken group is then
        #: rescaled to its old total, so the ratio never moves the swing-or-take
        #: split. Off by default; fitting and enabling it is open work (SIM-526).
        self.catcher_receiving = False
        #: (hand, catcher key) -> the per-row ratio, or None.
        self._recv_cache: dict[tuple[str, str], np.ndarray | None] = {}
        #: The per-count receiving factors kept for the result draw.
        self._bucket_recv: list[np.ndarray | None] | None = None
        #: The fielding catcher's key, staged by ``new_half_inning``.
        self._catcher_key: str | None = None

    def _init_fielding(self, platoon_off_weight: float, home_off_weight: float) -> None:
        """The fielding draw's weights, filters, counters and caches."""
        #: The weight of an opposite-hand row when the platoon weight is on
        #: (same-hand rows keep 1.0; 1.0 turns the weight off).
        self.platoon_off_weight = float(platoon_off_weight)
        #: The weight of a row whose batting side mismatches the live one
        #: (``SIM_HOME_OFF_WEIGHT``; 1.0 runs no multiplication). 0.0, the
        #: production value, is a hard match: home advantage comes from the
        #: pool's own home and away rates.
        self.home_off_weight = float(home_off_weight)
        #: The park kernel: a Gaussian on |park run factor of the live venue -
        #: that of the row's venue| (``SIM_PARK_KERNEL_SIGMA``; 0.0 = off).
        #: ``venue_run_factors`` maps (venue_id, season) to the regressed run
        #: factor; the factory loads it when the kernel is on.
        self.park_sigma = 0.0
        self.venue_run_factors: dict[tuple[int, int], float] | None = None
        #: Per-hand per-row park factor (1.0 for an unknown venue).
        self._bb_park: dict[str, np.ndarray] = {}
        #: Per-hand per-row fielder-embedding index (-1 = absent).
        self._bb_fielder_emb: dict[str, np.ndarray] = {}
        #: The pitch-similarity kernel: a Gaussian on the z-scored
        #: distance between the drawn pitch and each row's own pitch
        #: (0.0 = off).
        self.bb_pitch_sigma = 0.0
        #: The born-ball kernel: a Gaussian on the z-scored (exit velocity,
        #: launch angle, spray, distance) distance between the ball born in the
        #: pitch-result draw and each row's (0.0 = off), divided by each row's
        #: local density under the same kernel to the power
        #: ``bb_born_density_power`` (1.0 = the full correction, 0 = off). The
        #: kernel alone leans toward the dense, weakly hit balls and under-draws
        #: hits; the correction removes that lean.
        self.bb_born_sigma = 0.0
        self.bb_born_density_power = 1.0
        #: The born kernel's exponent per feature (``SIM_BB_BORN_PER_FEATURE``):
        #: on, the divisor is 2 sigma^2; off, 2 sigma^2 times the feature count.
        #: The kernel always measures on the born ball's class (fly balls
        #: against fly balls) when the ball has one.
        self.bb_born_per_feature = False
        #: The born ball's class (ground, line, fly, popup, bunt) as a hard
        #: filter after the cell (``SIM_BB_CLASS_FILTER``). An empty
        #: (cell, class) keeps the cell and is counted: [0] filtered,
        #: [1] fell back.
        self.bb_class_filter = False
        self.bb_class_counts = np.zeros(2, dtype=np.int64)
        #: The power on the fielding draw's batter factor (1.0 = the raw score).
        self.bb_batter_power = 1.0
        #: The park kernel applies only to a ball in the wall zone
        #: (``SIM_PARK_WALL_ZONE_ONLY``).
        self.park_wall_zone_only = False
        #: Draws whose every candidate weight underflowed to zero. The draw then
        #: runs uniform over the filtered rows: the filters are the facts, the
        #: weights only a preference.
        self.bb_zero_weight_count = 0
        #: Per-hand caches: the batter matrix column per row, the born kernel's
        #: statistics per (hand, class) and its feature matrix, and the
        #: pitch-geometry statistics.
        self._bb_bat_cols: dict[str, np.ndarray | None] = {}
        self._bb_born_stats: dict[
            tuple[str, int | None], tuple[np.ndarray, np.ndarray, np.ndarray]
        ] = {}
        self._bb_born_x: dict[str, np.ndarray] = {}
        self._bb_pgeom_stats: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
        #: The current PA's hand, candidate rows and CDF, and the last drawn row.
        self._bb_hand: str | None = None
        self._bb_rows: np.ndarray | None = None
        self._bb_cdf: np.ndarray | None = None
        self._bb_last_i: int | None = None
        #: Per-hand: each row's batter-embedding index, the right-handed
        #: pitcher mask and the transition precompute (the base-out cell index).
        self._bb_pool_bat: dict[str, np.ndarray] = {}
        self._bb_throws_r: dict[str, np.ndarray] = {}
        self._bb_meta_cache: dict[str, dict] = {}

    def _init_fence(self) -> None:
        """The fence stage's switches, counters and caches."""
        #: The wall zone: an air ball (a line drive or a fly ball) carrying at
        #: least this many feet.
        self.wall_zone_distance = 300.0
        #: The fence stage (``SIM_FENCE_STAGE``) and its band in feet. The band
        #: is 0, a decisive fence: a 10-foot band lost about 30% of home runs,
        #: because a born home run inside the band drew a home run only 21% of
        #: the time under the born kernel's ~50 ft distance bandwidth.
        self.fence_stage = False
        self.fence_margin = 0.0
        #: Fence decisions: [0] over, [1] short, [2] the band, [3] passed (no
        #: geometry, venue or direction), [4] a decision with no matching rows
        #: (the rows stay), [5] not an air ball (also counted in [1]).
        self.fence_counts = np.zeros(6, dtype=np.int64)
        #: The last decision of ``_fence_rows`` (None before the stage runs).
        self._fence_last_dec: int | None = None
        #: The parsed season groups of each venue, keyed to the document.
        self._fence_groups: dict[str, list[tuple[int, int, list]]] = {}
        self._fence_groups_doc: dict | None = None
        #: Per-hand home-run mask over the batted-ball pool.
        self._bb_hr_cache: dict[str, np.ndarray] = {}
        #: The carry offset (``SIM_CARRY_OFFSET``): the born ball's carry in
        #: the live park's air, its own distance plus offset[live park] minus
        #: offset[its park] from the document's ``carry_offset_ft``. The fence
        #: check, the born kernel and the wall margin all read that one number;
        #: the candidate rows keep their own distances. Off, or a document
        #: without the table: no shift.
        self.carry_offset = False
        self._carry_offsets_cache: dict[int, float] | None = None
        self._carry_offsets_doc: dict | None = None
        #: The wall-margin band (``SIM_BB_MARGIN_BAND``, feet; 0 = off). A
        #: row's margin is its distance minus its own park's fence at its spray
        #: and season. A wall-zone air ball the fence did not call over draws
        #: only rows within the band of its own margin to the live fence;
        #: fewer than ``bb_margin_min_rows`` survivors leave the rows as they
        #: were. Counts: [0] applied, [1] fell back, [2] skipped.
        self.bb_margin_band = 0.0
        self.bb_margin_min_rows = 20
        self.bb_margin_counts = np.zeros(3, dtype=np.int64)
        #: Per-hand row margins (NaN = unknown), keyed to the document.
        self._bb_margin_cache: dict[str, np.ndarray] = {}
        self._bb_margin_doc: dict | None = None

    def _init_steal(self) -> None:
        """The steal draws' bandwidth, switch and caches."""
        #: The steal draw's score-margin bandwidth (the situation, not an actor).
        self.steal_score_sigma = 2.0
        #: The running game on the pitch (``SIM_STEAL_PITCH_CLASS``, default
        #: on). On a bundle whose steal pool carries the pitch class, the loop
        #: draws the pickoff before the pitch and the steal after it, among
        #: real pitches of the same class. False, or a bundle without classes:
        #: the single pre-pitch draw.
        self.steal_pitch_class = True
        self._steal_classes: bool | None = None
        #: Per-target precompute: the group indexes and the actor row gathers.
        self._steal_meta_cache: dict[str, dict] = {}

    def _init_advancement(self) -> None:
        """The advancement draws' bandwidth and cache."""
        #: Per-decision precompute (``_adv_meta``).
        self._adv_meta_cache: dict[str, dict] = {}
        #: The throw-geometry kernel's bandwidth (exit velocity, launch angle,
        #: spray, distance, outs: the ball, not an actor).
        self.adv_feat_sigma = 1.0

    def _init_manager(self) -> None:
        """The change and reliever draws' weights, counters and caches."""
        #: The change draw: a Gaussian on the z-scored soft columns
        #: (``change_sit_sigma``), the live pitcher's similarity to each row's
        #: pitcher (``change_pitcher_power``; 0 = off) and recency, inside the
        #: hard cell (role, half-inning boundary, pitch-count bucket, times
        #: through the order). A cell under ``change_min_cell`` rows widens.
        self.change_sit_sigma = 1.0
        self.change_pitcher_power = 1.0
        self.change_min_cell = 20
        #: The reliever draw's weights, by the candidate's resemblance to the
        #: arm the drawn row brought in: role (a Gaussian on the difference in
        #: high-leverage entry share), stuff (the pitcher engine's score at a
        #: power), rest (a Gaussian on days of rest), pitched in the last two
        #: days (a mismatch weight), pitches over the last three days (a
        #: Gaussian) and hand (a mismatch weight). Every one off (0 or 1.0):
        #: ``relief_arm_draw`` returns None and the loop keeps its positional
        #: pick.
        self.relief_role_sigma = 0.0
        self.relief_pitcher_power = 0.0
        self.relief_rest_sigma = 0.0
        self.relief_pitched2d_off_weight = 1.0
        self.relief_pitches3d_sigma = 0.0
        self.relief_hand_off_weight = 1.0
        #: Reliever draws, and the ones whose every weight was neutral.
        self.relief_draw_counts = np.zeros(2, dtype=np.int64)
        #: Change draws per widening level 0..3.
        self.change_widen_counts = np.zeros(4, dtype=np.int64)
        #: The manager power's starvation guard: the sum over change draws of
        #: the cell's effective-sample share (the Kish effective sample size of
        #: the final weights over the cell's row count), and the draw count.
        self.change_ess_stats = np.zeros(2, dtype=np.float64)
        self._change_meta_cache: dict | None = None
        self._change_last_row: int | None = None

    # ===================================================================
    # The sampler's shared machinery.
    # ===================================================================

    # ---- the per-hand pool precompute ------------------------------------
    def _pool_meta(self, hand: str) -> dict:
        """The hand pool's one-time precompute: each row's pitcher-profile
        index and batter-embedding row, the twelve count buckets' rows, the
        outcome and taken-pitch arrays, the contiguous base-out columns and
        the draw-neutral rule's counts. Cached per hand."""
        if hand in self._pool_cache:
            return self._pool_cache[hand]
        pool: HandPool = self.a.pools[hand]
        n = pool.n
        # candidate (pitcher_id:season) -> dense profile index in the pitcher-sim list
        pidx = self.a.pitcher_sim_index
        pool_prof = np.fromiter(
            (
                pidx.get(f"{int(p)}:{int(s)}", -1)
                for p, s in zip(pool.pitcher_id, pool.season, strict=False)
            ),
            dtype=np.int64,
            count=n,
        )
        # candidate (batter_id:season) -> dense batter-embedding row
        bemb = self.a.actor_emb.get("batter")
        if bemb is not None:
            bkidx = bemb["key_index"]
            pool_bat = np.fromiter(
                (
                    bkidx.get(f"{int(b)}:{int(s)}", -1)
                    for b, s in zip(pool.batter_id, pool.season, strict=False)
                ),
                dtype=np.int64,
                count=n,
            )
        else:
            pool_bat = np.full(n, -1, dtype=np.int64)
        # The count bucket per row (balls*3 + strikes, 12 buckets) and each
        # bucket's rows, so the pitch draw conditions on the live count. The
        # ball rate moves from 37% at 0-0 to 23% at 3-2, and a count-blind
        # draw inflates it 2.8 times (SIM-429).
        balls = np.clip(pool.sit[:, 0].astype(np.int64), 0, 3)
        strikes = np.clip(pool.sit[:, 1].astype(np.int64), 0, 2)
        cbucket = balls * 3 + strikes
        bucket_rows = [np.nonzero(cbucket == b)[0] for b in range(12)]
        outcome_arr = np.asarray(pool.outcome_type, dtype=object)
        meta = {
            "pool": pool,
            "pool_prof": pool_prof,
            "pool_bat": pool_bat,
            "outcome": np.asarray(pool.outcome_type, dtype=object),
            # The TAKEN rows (a called strike or a ball): the receiving ratio's.
            "taken": (outcome_arr == "called_strike") | (outcome_arr == "ball"),
            "bucket_rows": bucket_rows,
            # The base-out columns as one contiguous copy, so the per-PA
            # situation kernel is a plain subtract. Slicing ``pool.sit[:, 2:6]``
            # on every PA was the profiler's largest cost, ~0.67 s a game
            # (SIM-430).
            "sit_baseout": np.ascontiguousarray(pool.sit[:, 2:6]),
            # The rows whose pitcher has no profile (the draw-neutral rule at
            # a power) and the row counts per pitcher profile (the neutral
            # mean; the batter's counts are per matrix column,
            # ``bat_col_counts``).
            "prof_unscored": pool_prof < 0,
            "prof_counts": np.bincount(pool_prof[pool_prof >= 0], minlength=max(1, len(pidx))),
        }
        self._pool_cache[hand] = meta
        return meta

    # ---- the point-in-time cutoff ----------------------------------------
    def set_asof(self, ymd: int | None) -> None:
        """Refuse pool rows from after ``ymd`` (a YYYYMMDD integer).

        The pools hold four seasons and the sampler draws from all of them.
        Simulating a game played in April 2025 while the pool still offers plays
        from that September is look-ahead — and a larger one than the batter
        profiles carried, because it is the plays themselves. The cutoff is set
        per game, so a backtest walking a season needs no rebuild.

        Sparsity is not the worry it first looks like: the pool window keeps the
        three completed seasons before the current one, so a cutoff anywhere in
        the newest season still leaves roughly three quarters of the pool.
        """
        if ymd != self.asof_ymd:
            self._asof_masks.clear()
        self.asof_ymd = None if ymd is None else int(ymd)

    def _asof_mask(self, pool) -> np.ndarray | None:
        """A 0/1 float over ``pool``'s rows — 1 where the play is admissible.

        None when no cutoff is set, which keeps the live path free of any extra
        multiply. Raises when a cutoff IS set and the pool carries no dates: a
        bundle without ``game_ymd`` cannot be filtered, and drawing from it
        anyway would be exactly the silent leak this guards against.
        """
        if self.asof_ymd is None:
            return None
        key = id(pool)
        cached = self._asof_masks.get(key)
        if cached is not None:
            return cached
        ymd = getattr(pool, "game_ymd", None)
        if ymd is None:
            raise RuntimeError(
                f"{type(pool).__name__} carries no game dates, so the "
                f"{self.asof_ymd} cutoff cannot be applied. Rebuild the "
                "engine-artifact bundle (SIM-535)."
            )
        mask = (np.asarray(ymd) <= self.asof_ymd).astype(np.float32)
        self._asof_masks[key] = mask
        return mask

    def _apply_asof(self, w: np.ndarray, pool, rows: np.ndarray | None = None) -> np.ndarray:
        """Zero the weight of every play that had not happened yet."""
        m = self._asof_mask(pool)
        if m is None:
            return w
        return w * (m if rows is None else m[rows])

    # ---- the draw-neutral rule for unscored rows --------------------------
    # A pool row whose pitcher or batter has no score reads 1.0 in the raw
    # factor, the MAXIMUM. That is harmless at power 1 and fatal at a fitted
    # power: at power 12 a 3% unscored share outweighs the whole scored pool.
    # At any other power such a row weighs the mean scored weight instead. The
    # means come from the live actor's matrix row and the row counts per
    # column, with no pool pass.
    def _pitcher_prof_score(self, pitcher_key: str) -> np.ndarray | None:
        """The live pitcher's score over the pitcher-sim profiles — the vector
        :meth:`_f_pitcher` gathers onto the rows; None when he has no profile
        or an empty query (the factor is then flat). Cached per key."""
        cached = self._prof_score_cache.get(pitcher_key)
        if cached is not None:
            return cached
        n_prof = len(self.a.pitcher_sim_index)
        if n_prof == 0:
            return None
        out: np.ndarray | None = None
        matrix = getattr(self.a, "pitcher_sim_matrix", None)
        if matrix is not None:
            # The dense matrix: one contiguous shared row instead of the ~2 GB
            # pitcher_sim dict. A key absent from the index, or an empty query
            # (an all-zero row; a populated query always has a same-hand
            # score), leaves the factor flat, as the dict path does.
            i = self.a.pitcher_sim_index.get(pitcher_key)
            if i is not None and matrix[i].any():
                out = matrix[i]
        else:
            sims = self.a.pitcher_sim.get(pitcher_key)
            if sims:
                out = np.full(n_prof, 0.0, dtype=np.float32)
                idx = self.a.pitcher_sim_index
                for k, v in sims.items():
                    j = idx.get(k)
                    if j is not None:
                        out[j] = v
        if out is not None:
            self._prof_score_cache[pitcher_key] = out
        return out

    def _neutral_mean_pitcher(self, hand: str, pitcher_key: str, power: float) -> float:
        """The mean of f_pitcher^power over the hand pool's SCORED rows — what an
        unscored row weighs to stay draw-neutral at that power (1.0 at power 1)."""
        if power == 1.0:
            return 1.0
        key = (hand, "pitcher", pitcher_key, float(power))
        cached = self._neutral_cache.get(key)
        if cached is not None:
            return cached
        prof_score = self._pitcher_prof_score(pitcher_key)
        counts = self._pool_meta(hand)["prof_counts"]
        mean = 1.0
        if prof_score is not None and counts.sum() > 0:
            n = min(len(prof_score), len(counts))
            sc = np.power(np.clip(np.asarray(prof_score[:n], dtype=np.float64), 0.0, None), power)
            mean = float(counts[:n] @ sc / counts[:n].sum())
        self._neutral_cache[key] = mean
        return mean

    def _batter_matrix_on(self) -> bool:
        """The batter matrix reaches the pitch draws: a power above 0 (0 turns
        the factor off) and the bundle carrying the matrix."""
        return (
            float(self.actor_power.get("batter", 1.0)) > 0.0
            and self._actor_matrix("batter") is not None
            and self._emb_to_mat("batter") is not None
        )

    def _batter_cols(self, hand: str) -> np.ndarray | None:
        """The batter matrix column per pool row (-1 = unscored), with the
        row counts per column; None when the bundle has no batter matrix."""
        meta = self._pool_meta(hand)
        if "bat_cols" not in meta:
            e2m = self._emb_to_mat("batter")
            pb = meta["pool_bat"]
            if e2m is None or len(e2m) == 0:
                meta["bat_cols"] = None
                meta["bat_col_counts"] = None
            else:
                cols = np.where(pb >= 0, e2m[np.clip(pb, 0, len(e2m) - 1)], -1)
                meta["bat_cols"] = cols
                n_cols = int(cols.max()) + 1 if cols.size else 0
                meta["bat_col_counts"] = np.bincount(cols[cols >= 0], minlength=max(1, n_cols))
        return meta["bat_cols"]

    def _batter_unscored(self, hand: str) -> np.ndarray:
        """The rows whose batter has no score on the live path (the matrix
        column, or the embedding row on the kernel path)."""
        meta = self._pool_meta(hand)
        if self._batter_matrix_on():
            cols = self._batter_cols(hand)
            if cols is not None:
                return cols < 0
        return meta["pool_bat"] < 0

    def _batter_live_scores(
        self, hand: str, batter_key: str
    ) -> tuple[np.ndarray, np.ndarray] | None:
        """(the live batter's score per matrix column / embedding row, the
        pool-row counts per column / row) — the neutral mean's ingredients;
        None when he has no scores (the factor is flat)."""
        meta = self._pool_meta(hand)
        if self._batter_matrix_on():
            entry = self._actor_matrix("batter")
            assert entry is not None
            live = entry["index"].get(batter_key)
            self._batter_cols(hand)
            counts = meta["bat_col_counts"]
            if live is None or counts is None:
                return None
            row = np.asarray(entry["matrix"][live], dtype=np.float64)
            row = np.where(np.isfinite(row), row, 1.0)
            a = float(self.actor_power.get("batter", 1.0))
            if a != 1.0:
                row = np.power(np.clip(row, 0.0, None), a)
            return row, counts
        return None

    def _neutral_mean_batter(self, hand: str, batter_key: str, power: float) -> float:
        """The mean of f_batter^power over the hand pool's SCORED rows (1.0 at
        power 1, or when the batter has no scores)."""
        if power == 1.0:
            return 1.0
        key = (hand, "batter", batter_key, float(power), bool(self._batter_matrix_on()))
        cached = self._neutral_cache.get(key)
        if cached is not None:
            return cached
        ls = self._batter_live_scores(hand, batter_key)
        mean = 1.0
        if ls is not None:
            row, counts = ls
            n = min(len(row), len(counts))
            if n and counts[:n].sum() > 0:
                sc = np.power(np.clip(row[:n], 0.0, None), power)
                mean = float(counts[:n] @ sc / counts[:n].sum())
        self._neutral_cache[key] = mean
        return mean

    def _batter_factor_rows(self, hand: str, batter_key: str, rows: np.ndarray) -> np.ndarray:
        """The raw batter factor on ``rows``: the matrix score to the actor
        power when the batter matrix is on, else ones; 1.0 on an unscored row.
        The pitch draw's cell path reads it."""
        if self._batter_matrix_on():
            entry = self._actor_matrix("batter")
            assert entry is not None
            live = entry["index"].get(batter_key)
            out = np.ones(rows.size, dtype=np.float32)
            cols_all = self._batter_cols(hand)
            if live is None or cols_all is None:
                return out
            cols = cols_all[rows]
            valid = cols >= 0
            if valid.any():
                sc = entry["matrix"][live, cols[valid]].astype(np.float32)
                sc = np.where(np.isfinite(sc), sc, np.float32(1.0))
                a = float(self.actor_power.get("batter", 1.0))
                if a != 1.0:
                    sc = np.power(np.clip(sc, 0.0, None), np.float32(a)).astype(np.float32)
                out[valid] = sc
            return out
        return np.ones(rows.size, dtype=np.float32)

    # ---- the actor score-matrix lookups ----------------------------------
    #: Which actor embedding each matrix's keys index (fielder matrices are
    #: per position and share the fielder embedding).
    _MATRIX_EMBEDDING = {
        "batter": "batter",
        "catcher": "catcher",
        "catcher_throwing": "catcher",
        "runner_steal": "baserunner",
        "runner_adv": "baserunner",
        "pitcher_steal": "pitcher_steal",
    }

    def _actor_matrix(self, name: str) -> dict | None:
        """The named score matrix entry ({"index", "matrix"}) or None."""
        return getattr(self.a, "actor_sim", {}).get(name)

    def _emb_to_mat(self, name: str) -> np.ndarray | None:
        """Embedding row -> matrix column for ``name`` (-1 = unscored)."""
        cached = self._emb_to_mat_cache.get(name)
        if cached is not None:
            return cached
        entry = self._actor_matrix(name)
        actor = self._MATRIX_EMBEDDING.get(name, "fielder" if name.startswith("fielder_") else None)
        emb = self.a.actor_emb.get(actor) if actor else None
        if entry is None or emb is None:
            return None
        index = entry["index"]
        keys = emb.get("keys")
        if keys is None:
            keys = [k for k, _ in sorted(emb["key_index"].items(), key=lambda kv: kv[1])]
        out = np.fromiter((index.get(str(k), -1) for k in keys), dtype=np.int64, count=len(keys))
        self._emb_to_mat_cache[name] = out
        return out

    def _matrix_gather(self, name: str, live_key: str, emb_rows: np.ndarray) -> np.ndarray | None:
        """The live actor's matrix row gathered onto ``emb_rows`` (embedding
        indices per pool row, -1 = absent), raised to the factor's power.
        Neutral (1.0) where either side is unscored. None when the bundle has
        no such matrix or the power is 0 (the caller leaves the actor neutral)."""
        power = float(self.actor_power.get(name, 1.0))
        if power <= 0.0:
            return None  # power 0 turns this actor's factor off
        entry = self._actor_matrix(name)
        e2m = self._emb_to_mat(name)
        if entry is None or e2m is None:
            return None
        live = entry["index"].get(live_key)
        out = np.ones(len(emb_rows), dtype=np.float32)
        if live is None:
            return out
        cols = np.where(emb_rows >= 0, e2m[np.clip(emb_rows, 0, len(e2m) - 1)], -1)
        valid = cols >= 0
        if not valid.any():
            return out
        scores = entry["matrix"][live, cols[valid]].astype(np.float32)
        scores = np.where(np.isfinite(scores), scores, np.float32(1.0))
        if power != 1.0:
            scores = np.power(np.clip(scores, 0.0, None), np.float32(power)).astype(np.float32)
        out[valid] = scores
        if power != 1.0 and not valid.all():
            # At a power, an unscored row is draw-neutral.
            out[~valid] = np.float32(scores.mean())
        return out

    def _emb_z(self, actor: str) -> np.ndarray | None:
        """The z-scored embedding matrix for ``actor`` (memoized). The
        conditional-rate probe reads it."""
        z = self._steal_emb_z.get(actor)
        if z is not None:
            return z
        emb = self.a.actor_emb.get(actor)
        if emb is None:
            return None
        vecs, mean, std = emb.get("vecs"), emb.get("mean"), emb.get("std")
        if vecs is None or mean is None or std is None:
            return None
        z = ((vecs - mean) / std).astype(np.float32)
        self._steal_emb_z[actor] = z
        return z

    def _actor_factor(
        self,
        matrix: str | None,
        live_key: str,
        emb_rows_all: np.ndarray | None,
        rows: np.ndarray,
    ) -> np.ndarray | None:
        """The LIVE actor's engine score against each candidate row's actor,
        read from the named score ``matrix`` and raised to its power
        (:meth:`_matrix_gather`). ``emb_rows_all`` is the actor's embedding row
        per pool row, ``rows`` the candidate rows. 1.0 (neutral) for a row
        whose actor is unscored; None when there is no matrix or no embedding
        (the actor stays neutral). The steal and advancement draws use it."""
        if emb_rows_all is None or matrix is None:
            return None
        return self._matrix_gather(matrix, live_key, emb_rows_all[rows])

    # ===================================================================
    # The pitching-change draw and the reliever draw.
    # ===================================================================

    # ---- the pitching-change draw ------------------------------------------
    #: The pitch-count bucket width (pitches) of the hard cell.
    _CHANGE_PC_BUCKET = 10

    def _change_meta(self) -> dict | None:
        """One-time precompute: the hard-cell index — (is_starter, new_half,
        pitch-count bucket, times through the order) -> rows — the z-stats of
        the soft columns, and each row's pitcher profile index."""
        if self._change_meta_cache is not None:
            return self._change_meta_cache or None
        pool = getattr(self.a, "change_pool", None)
        if pool is None or pool.n == 0:
            self._change_meta_cache = {}
            return None
        sit = pool.sit
        pcb = np.clip(sit[:, 0].astype(np.int64) // self._CHANGE_PC_BUCKET, 0, 15)
        tto = np.clip(sit[:, 1].astype(np.int64) // 9 + 1, 1, 4)
        key = (
            (pool.is_starter.astype(np.int64) * 2 + pool.new_half.astype(np.int64)) * 100 + pcb
        ) * 10 + tto
        order = np.argsort(key, kind="stable")
        sk = key[order]
        uniq, starts = np.unique(sk, return_index=True)
        ends = np.append(starts[1:], len(order))
        cells: dict[tuple[int, int, int, int], np.ndarray] = {}
        for k, lo, hi in zip(uniq, starts, ends, strict=True):
            k = int(k)
            t = k % 10
            k //= 10
            b = k % 100
            k //= 100
            cells[(k // 2, k % 2, b, t)] = order[lo:hi]
        mean = sit.mean(axis=0).astype(np.float32)
        std = sit.std(axis=0).astype(np.float32)
        std = np.where(std > 1e-6, std, np.float32(1.0)).astype(np.float32)
        pidx = self.a.pitcher_sim_index
        prof = np.fromiter(
            (
                pidx.get(f"{int(p)}:{int(s)}", -1)
                for p, s in zip(pool.pitcher_id, pool.season, strict=False)
            ),
            dtype=np.int64,
            count=pool.n,
        )
        meta = {"cells": cells, "mean": mean, "std": std, "prof": prof, "widened": {}}
        # Each row's column in the manager-usage score matrix (-1 =
        # unscored, no manager on the row, or no matrix in the bundle).
        entry = self._actor_matrix("manager_usage")
        mid = getattr(pool, "manager_id", None)
        if entry is not None and mid is not None:
            index = entry["index"]
            meta["mgr_col"] = np.fromiter(
                (
                    index.get(f"{int(m)}:{int(s)}", -1) if int(m) >= 0 else -1
                    for m, s in zip(mid, pool.season, strict=False)
                ),
                dtype=np.int64,
                count=pool.n,
            )
        else:
            meta["mgr_col"] = None
        self._change_meta_cache = meta
        return meta

    def _change_rows(self, meta: dict, cell: tuple[int, int, int, int]) -> tuple[np.ndarray, int]:
        """The cell's rows, widened below ``change_min_cell`` in a fixed order:
        level 1 drops the times-through-the-order dimension, level 2 the
        pitch-count bucket too, level 3 the half-inning boundary too (the role
        alone). Cached per cell."""
        hit = meta["widened"].get(cell)
        if hit is not None:
            return hit
        cells = meta["cells"]
        need = max(int(self.change_min_cell), 1)
        starter, new_half, pcb, tto = cell
        rows = cells.get(cell, np.zeros(0, dtype=np.int64))
        level = 0
        if rows.size < need:
            rows = np.concatenate(
                [v for k, v in cells.items() if k[:3] == (starter, new_half, pcb)] or [rows]
            )
            level = 1
            if rows.size < need:
                rows = np.concatenate(
                    [v for k, v in cells.items() if k[:2] == (starter, new_half)] or [rows]
                )
                level = 2
                if rows.size < need:
                    rows = np.concatenate(
                        [v for k, v in cells.items() if k[0] == starter] or [rows]
                    )
                    level = 3
        out = (rows, level)
        meta["widened"][cell] = out
        return out

    def pitching_change_draw(
        self,
        pitcher_key: str,
        *,
        is_starter: bool,
        new_half: bool,
        pitch_count: int,
        batters_faced: int,
        inning: int,
        outs: int,
        runners_state: int,
        score_diff: int,
        manager_key: str | None = None,
    ) -> bool | None:
        """Step 1 of the loop: does the manager change pitchers at this
        plate-appearance boundary? ONE draw from the opportunity pool's hard
        cell — (starter or reliever, a half-inning boundary or mid-inning, the
        pitch-count bucket, times through the order), widened below
        ``change_min_cell`` — weighted by recency, a Gaussian on the z-scored
        soft columns (pitch count, batters faced, inning, outs, runners, the
        fielding side's score margin; bandwidth ``change_sit_sigma``), the
        current pitcher's similarity to each row's pitcher (the pitcher-sim
        row, raised to ``change_pitcher_power``; a row whose pitcher has no
        profile is neutral) and the live manager's usage similarity to each
        row's manager (``manager_key``, :meth:`_change_manager_factor`). The
        drawn row's ``changed`` flag IS the decision. None when the bundle
        carries no pool: the loop then makes no change."""
        pool = getattr(self.a, "change_pool", None)
        meta = self._change_meta()
        if pool is None or meta is None:
            return None
        pcb = int(min(max(int(pitch_count) // self._CHANGE_PC_BUCKET, 0), 15))
        tto = int(min(max(int(batters_faced) // 9 + 1, 1), 4))
        cell = (1 if is_starter else 0, 1 if new_half else 0, pcb, tto)
        rows, level = self._change_rows(meta, cell)
        self.change_widen_counts[level] += 1
        if rows.size == 0:
            return None
        live = (
            np.array(
                [pitch_count, batters_faced, inning, outs, runners_state, score_diff],
                dtype=np.float32,
            )
            - meta["mean"]
        ) / meta["std"]
        z = (pool.sit[rows] - meta["mean"]) / meta["std"]
        diff = z - live
        d2 = np.einsum("ij,ij->i", diff, diff)
        w = pool.recency[rows].astype(np.float32) * np.exp(
            -d2 / (2.0 * self.change_sit_sigma**2 * diff.shape[1])
        ).astype(np.float32)
        if self.change_pitcher_power != 0.0:
            f = self._change_pitcher_factor(pitcher_key, meta["prof"][rows])
            if f is not None:
                w = w * f
        # The live manager's USAGE similarity to each row's manager, from the
        # nightly matrix, at its power (``SIM_ACTOR_POWER_MANAGER_USAGE``;
        # 0 = off, the code default; the owner's decision of 2026-09-13). An
        # unscored row is draw-neutral.
        if manager_key:
            f = self._change_manager_factor(meta, rows, manager_key)
            if f is not None:
                w = w * f
        w = self._apply_asof(w, pool, rows)
        total = float(w.sum())
        if not np.isfinite(total) or total <= 0.0:
            return None
        sq = float(np.square(w.astype(np.float64)).sum())
        if sq > 0.0:
            self.change_ess_stats[0] += (total * total / sq) / rows.size
            self.change_ess_stats[1] += 1.0
        cdf = np.cumsum(w, dtype=np.float64)
        i = int(np.searchsorted(cdf, self.rng.random() * cdf[-1]))
        r = int(rows[min(i, rows.size - 1)])
        self._change_last_row = r
        return bool(pool.changed[r])

    def _change_manager_factor(
        self, meta: dict, rows: np.ndarray, manager_key: str
    ) -> np.ndarray | None:
        """The live manager's usage-similarity row gathered onto the
        cell's rows, raised to ``actor_power['manager_usage']`` (0 = off ->
        None), an unscored row draw-neutral at the mean scored weight. None
        when the bundle has no manager matrix, the pool no manager column, or
        the live manager no matrix row (then the factor is neutral)."""
        power = float(self.actor_power.get("manager_usage", 0.0))
        if power <= 0.0:
            return None
        entry = self._actor_matrix("manager_usage")
        cols_all = meta.get("mgr_col")
        if entry is None or cols_all is None:
            return None
        live = entry["index"].get(manager_key)
        if live is None:
            return None
        cols = cols_all[rows]
        valid = cols >= 0
        out = np.ones(len(rows), dtype=np.float32)
        if not valid.any():
            return out
        scores = entry["matrix"][live, cols[valid]].astype(np.float32)
        scores = np.where(np.isfinite(scores), scores, np.float32(1.0))
        if power != 1.0:
            scores = np.power(np.clip(scores, 0.0, None), np.float32(power)).astype(np.float32)
        out[valid] = scores
        if not valid.all():
            out[~valid] = np.float32(scores.mean())
        return out

    # ---- the reliever draw from the live pen ------------------------------
    def relief_weights_on(self) -> bool:
        """True when any reliever-draw weight is on."""
        return (
            self.relief_role_sigma > 0.0
            or self.relief_pitcher_power > 0.0
            or self.relief_rest_sigma > 0.0
            or self.relief_pitched2d_off_weight != 1.0
            or self.relief_pitches3d_sigma > 0.0
            or self.relief_hand_off_weight != 1.0
        )

    def relief_arm_draw(
        self,
        candidates: list[int],
        *,
        live_season: int,
        throw_hands: dict[int, str] | None = None,
        recent_usage: dict[int, tuple[int, int, int]] | None = None,
    ) -> int | None:
        """Draw the entering arm's INDEX in ``candidates`` (the live
        pen's available, unused arms), weighted by each candidate's resemblance
        to the arm the last drawn change-pool row brought in — role, stuff,
        recent usage and hand (the weights on the sampler; every one OFF ->
        None, and the caller keeps its positional pick). ``recent_usage`` maps
        a candidate to (days of rest, pitched in the last two days, pitches
        over the last three), the resolver's facts; ``throw_hands`` his hand.
        A fact missing on either side leaves that weight neutral for him."""
        if not candidates or not self.relief_weights_on():
            return None
        pool = getattr(self.a, "change_pool", None)
        r = self._change_last_row
        if pool is None or r is None:
            return None
        n = len(candidates)
        w = np.ones(n, dtype=np.float64)
        season = int(pool.season[r])
        drawn_id = int(pool.incoming_id[r])
        roles = getattr(self.a, "change_roles", None) or {}
        # role: the high-leverage entry share
        if self.relief_role_sigma > 0.0:
            drawn_role = roles.get(f"{drawn_id}:{season}")
            if drawn_role is not None:
                f = np.ones(n)
                for i, pid in enumerate(candidates):
                    cand = roles.get(f"{int(pid)}:{int(live_season)}") or roles.get(
                        f"{int(pid)}:{int(live_season) - 1}"
                    )
                    if cand is not None:
                        d = float(cand[1]) - float(drawn_role[1])
                        f[i] = np.exp(-(d * d) / (2.0 * self.relief_role_sigma**2))
                w *= f / max(float(f.mean()), 1e-12)
        # stuff: the pitcher engine's score between the drawn arm and the candidate
        if self.relief_pitcher_power > 0.0:
            scores = self._pitcher_prof_scores(f"{drawn_id}:{season}")
            if scores is not None:
                idx = self.a.pitcher_sim_index
                f = np.ones(n)
                valid = np.zeros(n, dtype=bool)
                for i, pid in enumerate(candidates):
                    j = idx.get(f"{int(pid)}:{int(live_season)}")
                    if j is None:
                        j = idx.get(f"{int(pid)}:{int(live_season) - 1}")
                    if j is not None and np.isfinite(scores[j]):
                        f[i] = max(float(scores[j]), 0.0) ** float(self.relief_pitcher_power)
                        valid[i] = True
                if valid.any():
                    f[~valid] = float(f[valid].mean())  # draw-neutral for an unscored arm
                    w *= f / max(float(f.mean()), 1e-12)
        # recent usage: rest, pitched in the last two days, pitches in three
        usage = recent_usage or {}
        in_rest = getattr(pool, "in_days_rest", None)
        in_p2 = getattr(pool, "in_pitched_2d", None)
        in_p3 = getattr(pool, "in_pitches_3d", None)
        if in_rest is not None and int(in_rest[r]) >= 0:
            d_rest, d_p2, d_p3 = int(in_rest[r]), int(in_p2[r]), int(in_p3[r])
            if self.relief_rest_sigma > 0.0:
                f = np.ones(n)
                for i, pid in enumerate(candidates):
                    u = usage.get(int(pid))
                    if u is not None:
                        d = float(u[0]) - float(d_rest)
                        f[i] = np.exp(-(d * d) / (2.0 * self.relief_rest_sigma**2))
                w *= f / max(float(f.mean()), 1e-12)
            if self.relief_pitched2d_off_weight != 1.0 and d_p2 >= 0:
                f = np.ones(n)
                for i, pid in enumerate(candidates):
                    u = usage.get(int(pid))
                    if u is not None and int(u[1]) != d_p2:
                        f[i] = float(self.relief_pitched2d_off_weight)
                w *= f / max(float(f.mean()), 1e-12)
            if self.relief_pitches3d_sigma > 0.0 and d_p3 >= 0:
                f = np.ones(n)
                for i, pid in enumerate(candidates):
                    u = usage.get(int(pid))
                    if u is not None:
                        d = float(u[2]) - float(d_p3)
                        f[i] = np.exp(-(d * d) / (2.0 * self.relief_pitches3d_sigma**2))
                w *= f / max(float(f.mean()), 1e-12)
        # hand: a mismatch with the drawn arm's throwing hand
        in_throws = getattr(pool, "in_throws", None)
        if self.relief_hand_off_weight != 1.0 and in_throws is not None and int(in_throws[r]) > 0:
            drawn_hand = "L" if int(in_throws[r]) == 1 else "R"
            hands = throw_hands or {}
            f = np.ones(n)
            for i, pid in enumerate(candidates):
                h = hands.get(int(pid))
                if h is not None and str(h)[:1].upper() != drawn_hand:
                    f[i] = float(self.relief_hand_off_weight)
            w *= f / max(float(f.mean()), 1e-12)
        total = float(w.sum())
        self.relief_draw_counts[0] += 1
        if not np.isfinite(total) or total <= 0.0:
            return None
        if np.allclose(w, w[0]):
            self.relief_draw_counts[1] += 1  # every weight neutral: a uniform draw
        cdf = np.cumsum(w)
        i = int(np.searchsorted(cdf, self.rng.random() * cdf[-1]))
        return min(i, n - 1)

    def _change_pitcher_factor(self, pitcher_key: str, prof_rows: np.ndarray) -> np.ndarray | None:
        """The live pitcher's similarity to each candidate row's pitcher, from
        the pitcher-sim row, raised to ``change_pitcher_power`` and normalized
        to a mean of 1 over the rows with a profile (a row without one is
        neutral). None without a matrix or a live profile."""
        scores = self._pitcher_prof_scores(pitcher_key)
        if scores is None:
            return None
        valid = prof_rows >= 0
        out = np.ones(len(prof_rows), dtype=np.float32)
        if not valid.any():
            return out
        s = np.asarray(scores[prof_rows[valid]], dtype=np.float32)
        s = np.where(np.isfinite(s), s, np.float32(0.0))
        p = float(self.change_pitcher_power)
        if p != 1.0:
            s = np.power(np.clip(s, 0.0, None), np.float32(p)).astype(np.float32)
        mean_w = float(s.mean())
        out[valid] = s / np.float32(mean_w) if mean_w > 0.0 else np.float32(1.0)
        return out

    def _pitcher_prof_scores(self, pitcher_key: str) -> np.ndarray | None:
        """The live pitcher's similarity to every profile in the pitcher-sim
        index (the dense matrix row, or the dictionary on a bundle without
        the matrix); None when the pitcher has no profile."""
        idx = self.a.pitcher_sim_index
        n_prof = len(idx)
        if n_prof == 0:
            return None
        matrix = getattr(self.a, "pitcher_sim_matrix", None)
        if matrix is not None:
            i = idx.get(pitcher_key)
            if i is None:
                return None
            return np.asarray(matrix[i], dtype=np.float32)
        sims = (self.a.pitcher_sim or {}).get(pitcher_key)
        if not sims:
            return None
        scores = np.zeros(n_prof, dtype=np.float32)
        for k, v in sims.items():
            j = idx.get(k)
            if j is not None:
                scores[j] = float(v)
        return scores

    def last_change_row(self) -> dict | None:
        """The last drawn change row: its index, ``changed``, the incoming and
        outgoing pitchers' ids, the row's manager and the incoming arm's rest
        and hand (None for a column the bundle lacks). None before any draw."""
        r = self._change_last_row
        pool = getattr(self.a, "change_pool", None)
        if r is None or pool is None:
            return None
        out = {
            "row": r,
            "changed": bool(pool.changed[r]),
            "incoming_id": int(pool.incoming_id[r]),
            "pitcher_id": int(pool.pitcher_id[r]),
        }
        for attr in ("manager_id", "in_days_rest", "in_pitched_2d", "in_pitches_3d", "in_throws"):
            col = getattr(pool, attr, None)
            out[attr] = int(col[r]) if col is not None else None
        return out

    # ===================================================================
    # The steal and pickoff draws over the steal opportunity pool.
    # ===================================================================

    def has_steal_pool(self) -> bool:
        """True when the bundle carries the steal opportunity pools."""
        return bool(self.a.steal_pools)

    def _steal_meta(self, target: str) -> dict | None:
        """Per-target one-time precompute: the group indexes plus per-row
        embedding-row gathers for the three actors.

        Up to three indexes over the pool's rows:

          * ``cells``: (outs, balls, strikes) -> the PITCH rows. The single
            pre-pitch draw reads it (the switch off, or a bundle without
            classes). The pickoff rows are left out, so that draw reads the
            same rows as on a bundle without them.
          * ``pickoff_cells``: (outs, balls, strikes) -> EVERY row, the pitch
            rows and the pickoff rows. The pickoff draw's count group.
          * ``class_cells``: (outs, balls, strikes, class code) -> the pitch
            rows of one class. The steal draw's group.

        The last two exist only when EVERY pitch row of the pool carries a
        class. A pickoff row is told apart by ``is_pickoff_row`` (by class code
        0 on a pool built without that column). A pool where some pitch rows
        have no class (a season not rebuilt since migration 0031) keeps the
        single pre-pitch draw over all its pitch rows, and logs a warning.
        """
        meta = self._steal_meta_cache.get(target)
        if meta is not None:
            return meta
        pool = self.a.steal_pools.get(target)
        if pool is None or pool.n == 0:
            return None
        sit = pool.sit  # cols: count_balls, count_strikes, outs, score_diff
        key = (sit[:, 2].astype(np.int64) * 100 + sit[:, 0].astype(np.int64) * 10) + sit[
            :, 1
        ].astype(np.int64)
        every = np.arange(pool.n, dtype=np.int64)
        pc = getattr(pool, "pitch_class", None)
        code = np.asarray(pc, dtype=np.int64) if pc is not None else None
        mark = getattr(pool, "is_pickoff_row", None)
        if mark is not None:
            pickoff = np.asarray(mark).astype(bool)
        elif code is not None:
            pickoff = code == 0  # a pool built without the mark: code 0 is a pickoff row
        else:
            pickoff = np.zeros(pool.n, dtype=bool)
        # A pickoff row is never a pitch: it leaves the pitch groups.
        pitch_rows = every[~pickoff]
        classes = code is not None and pitch_rows.size > 0 and bool(np.all(code[pitch_rows] > 0))
        if code is not None and not classes and pitch_rows.size > 0:
            log.warning(
                "steal_pool[%s]: %d of %d pitch rows carry no pitch class; this bundle "
                "keeps the single pre-pitch steal draw (rebuild those seasons with "
                "builder sim554.1, SIM-554)",
                target,
                int(np.count_nonzero(code[pitch_rows] <= 0)),
                int(pitch_rows.size),
            )
        cells = {_count_cell(k): r for k, r in _group_rows(key, pitch_rows).items()}

        def _rows(actor: str, ids: np.ndarray) -> np.ndarray | None:
            emb = self.a.actor_emb.get(actor)
            if emb is None:
                return None
            kidx = emb["key_index"]
            return np.fromiter(
                (
                    kidx.get(f"{int(a)}:{int(s)}", -1)
                    for a, s in zip(ids, pool.season, strict=False)
                ),
                dtype=np.int64,
                count=pool.n,
            )

        meta = {
            "cells": cells,
            "runner_rows": _rows("baserunner", pool.runner_id),
            "pitcher_rows": _rows("pitcher_steal", pool.pitcher_id),
            "catcher_rows": _rows("catcher", pool.catcher_id),
        }
        if classes and code is not None:
            pickoff_cells = {_count_cell(k): r for k, r in _group_rows(key, every).items()}
            meta["pickoff_cells"] = pickoff_cells
            # The count groups that hold at least one pickoff outcome: in any
            # other group the pickoff draw cannot answer "picked off", so it
            # skips the weights (and the random number).
            po = np.asarray(pool.pickoff_out, dtype=bool) | np.asarray(
                pool.pickoff_error, dtype=bool
            )
            meta["pickoff_live"] = {c for c, r in pickoff_cells.items() if bool(po[r].any())}
            meta["class_cells"] = {
                (*_count_cell(k // 10), k % 10): r
                for k, r in _group_rows(key * 10 + code, pitch_rows).items()
            }
        self._steal_meta_cache[target] = meta
        return meta

    def has_steal_classes(self) -> bool:
        """True when every steal pool carries the pitch class on every pitch
        row (a bundle exported after migration 0031 from rebuilt seasons). The
        running game on the pitch needs it: the pickoff draw before the pitch,
        the steal draw in the class group. One unclassed target keeps the
        single pre-pitch draw for both, so the two targets never run different
        orders. Cached."""
        if self._steal_classes is None:
            metas = [self._steal_meta(t) for t in self.a.steal_pools]
            live = [m for m in metas if m is not None]
            self._steal_classes = bool(live) and all("class_cells" in m for m in live)
        return self._steal_classes

    def _steal_pick(self, w: np.ndarray, rows: np.ndarray) -> int | None:
        """One random number -> one row of ``rows`` drawn by its weight ``w``;
        None (no random number used) when every weight is zero."""
        total = float(w.sum())
        if not np.isfinite(total) or total <= 0.0:
            return None
        cdf = np.cumsum(w, dtype=np.float64)
        i = int(np.searchsorted(cdf, self.rng.random() * cdf[-1]))
        return int(rows[min(i, len(rows) - 1)])

    def steal_draw(
        self,
        target_base: int,
        runner_key: str,
        pitcher_key: str,
        catcher_key: str | None,
        *,
        outs: int,
        balls: int,
        strikes: int,
        score_diff: int,
        aggression: float = 1.0,
        pitch_class: str | None = None,
    ) -> tuple[bool, bool, bool, bool, bool] | None:
        """Draw ONE steal-opportunity row -> (attempted, success, pickoff_out,
        pickoff_advancing, pickoff_error), or None when the pool or the group
        is absent (the caller then stages nothing).

        The hard filter is the target base and the exact (outs, balls,
        strikes) group of pitch rows. The weights are :meth:`steal_weights`':
        recency, a soft score-margin kernel (blowout damping comes from the
        pool, not a constant), the runner's, the pitcher's hold and the
        catcher's arm scores, and the manager's aggression on ATTEMPTED rows
        only (a weight, never a gate). A strong arm deters the attempt, because
        rows against similar catchers carry fewer attempts. The drawn row
        answers the whole running-game question: ``attempted`` whether the
        runner goes, ``success`` safe or caught, and the pickoff labels whether
        a pickoff retired him (``pickoff_advancing`` marks a picked-off caught
        stealing) or an errant throw moved him up.

        With ``pitch_class`` (the class of the pitch that came out), a bundle
        with classes and ``steal_pitch_class`` on, the hard filter adds the
        class: the rows are the real pitches of that count AND that class, and
        the group answers from its own rows however few. A group with no row
        stages no steal; nothing falls back to the count group. The pickoff
        was drawn before the pitch (:meth:`pickoff_draw`), so the three
        pickoff fields read False.
        """
        if pitch_class is not None and self.steal_pitch_class:
            meta = self._steal_meta(str(int(target_base)))
            if meta is not None and "class_cells" in meta:
                group = meta["class_cells"].get(
                    (
                        int(outs),
                        int(balls),
                        int(strikes),
                        STEAL_PITCH_CLASS_CODE.get(pitch_class, 0),
                    )
                )
                if group is None or len(group) == 0:
                    return None  # no real pitch like it: no steal
                got = self.steal_weights(
                    target_base,
                    runner_key,
                    pitcher_key,
                    catcher_key,
                    outs=outs,
                    balls=balls,
                    strikes=strikes,
                    score_diff=score_diff,
                    aggression=aggression,
                    rows=group,
                )
                if got is None:
                    return None
                pool, rows, w = got
                r = self._steal_pick(w, rows)
                if r is None:
                    return None
                return (bool(pool.attempted[r]), bool(pool.success[r]), False, False, False)
        got = self.steal_weights(
            target_base,
            runner_key,
            pitcher_key,
            catcher_key,
            outs=outs,
            balls=balls,
            strikes=strikes,
            score_diff=score_diff,
            aggression=aggression,
        )
        if got is None:
            return None
        pool, rows, w = got
        r = self._steal_pick(w, rows)
        if r is None:
            return None
        return (
            bool(pool.attempted[r]),
            bool(pool.success[r]),
            bool(pool.pickoff_out[r]),
            bool(pool.pickoff_advancing[r]),
            bool(pool.pickoff_error[r]),
        )

    def pickoff_draw(
        self,
        target_base: int,
        runner_key: str,
        pitcher_key: str,
        catcher_key: str | None,
        *,
        outs: int,
        balls: int,
        strikes: int,
        score_diff: int,
    ) -> tuple[bool, bool, bool] | None:
        """The pickoff draw BEFORE the pitch -> (out, advancing,
        error) of ONE row of the count group, or None when the group is absent
        or holds no pickoff outcome at all (no random number is then used).

        Every row of the (target, outs, balls, strikes) group is a candidate:
        the pitch rows (a pickoff the builder tagged to the plate appearance's
        first pitch of the pair) and the pickoff rows (a pickoff thrown before
        any pitch of the pair). The weights are
        :meth:`steal_weights`' own — recency, the score-margin curve, the
        runner, pitcher-hold and catcher look-alike weights — with no manager
        weight: the manager's weight acts on the steal's attempted rows.
        ``out`` retires the runner (a caught stealing when ``advancing``);
        ``error`` is a throw that got away and moves him up a base.
        """
        meta = self._steal_meta(str(int(target_base)))
        if meta is None or "pickoff_cells" not in meta:
            return None
        cell = (int(outs), int(balls), int(strikes))
        if cell not in meta["pickoff_live"]:
            return None
        got = self.steal_weights(
            target_base,
            runner_key,
            pitcher_key,
            catcher_key,
            outs=outs,
            balls=balls,
            strikes=strikes,
            score_diff=score_diff,
            rows=meta["pickoff_cells"][cell],
        )
        if got is None:
            return None
        pool, rows, w = got
        r = self._steal_pick(w, rows)
        if r is None:
            return None
        return (
            bool(pool.pickoff_out[r]),
            bool(pool.pickoff_advancing[r]),
            bool(pool.pickoff_error[r]),
        )

    def steal_weights(
        self,
        target_base: int,
        runner_key: str,
        pitcher_key: str,
        catcher_key: str | None,
        *,
        outs: int,
        balls: int,
        strikes: int,
        score_diff: int,
        aggression: float = 1.0,
        rows: np.ndarray | None = None,
    ) -> tuple[StealPool, np.ndarray, np.ndarray] | None:
        """The steal draw's candidate rows and their weights:
        ``(pool, rows, w)`` — or None when the pool or the cell is absent.

        The one code path :meth:`steal_draw` and :meth:`pickoff_draw` sample
        from and the running-game replay (``scripts/running_game_replay.py``)
        reads whole, so they cannot disagree. It consumes no random number.
        ``rows`` names the candidate rows (the pickoff draw's count group, the
        steal draw's class group); None = the (outs, balls, strikes) group of
        pitch rows.
        """
        pool = self.a.steal_pools.get(str(int(target_base)))
        meta = self._steal_meta(str(int(target_base)))
        if pool is None or meta is None:
            return None
        if rows is None:
            rows = meta["cells"].get((int(outs), int(balls), int(strikes)))
        if rows is None or len(rows) == 0:
            return None
        w = pool.recency[rows].astype(np.float32).copy()
        sd = pool.sit[rows, 3] - np.float32(score_diff)
        w *= np.exp(-(sd * sd) / (2.0 * self.steal_score_sigma**2)).astype(np.float32)
        f = self._actor_factor("runner_steal", runner_key, meta["runner_rows"], rows)
        if f is not None:
            w *= f
        f = self._actor_factor("pitcher_steal", pitcher_key, meta["pitcher_rows"], rows)
        if f is not None:
            w *= f
        if catcher_key:
            f = self._actor_factor("catcher_throwing", catcher_key, meta["catcher_rows"], rows)
            if f is not None:
                w *= f
        if aggression != 1.0:
            att = pool.attempted[rows].astype(bool)
            w = np.where(att, w * np.float32(aggression), w)
        w = self._apply_asof(w, pool, rows)
        return pool, rows, w

    # ===================================================================
    # The pitch draw.
    # ===================================================================

    # ---- the factors -----------------------------------------------------
    def _f_pitcher(self, hand: str, pitcher_key: str) -> np.ndarray:
        """The pitcher factor per pool row: the live pitcher's score against
        each row's pitcher, from the pitcher-sim row; 1.0 for a row whose
        pitcher has no profile, and on every row when the live pitcher has
        none."""
        meta = self._pool_meta(hand)
        prof_score = self._pitcher_prof_score(pitcher_key)
        if prof_score is None:
            return np.ones(meta["pool"].n, dtype=np.float32)
        n_prof = len(prof_score)
        pp = meta["pool_prof"]
        out = np.where(pp >= 0, prof_score[np.clip(pp, 0, n_prof - 1)], np.float32(1.0))
        return out.astype(np.float32)

    def _f_batter(self, hand: str, batter_key: str) -> np.ndarray:
        """The batter factor per pool row: the batter engine's score matrix
        row, at the batter power; ones on a bundle without the matrix."""
        meta = self._pool_meta(hand)
        f = self._matrix_gather("batter", batter_key, meta["pool_bat"])
        if f is not None:
            return f
        return np.ones(meta["pool"].n, dtype=np.float32)

    def _f_situation_baseout(self, hand: str, base_out: np.ndarray) -> np.ndarray:
        """The situation kernel: a Gaussian over the base-out columns only
        (outs, runners, inning, score margin), bandwidth ``sit_sigma``. The
        count is the per-pitch bucket, not this factor."""
        s = self._pool_meta(hand)["sit_baseout"]  # contiguous, cached
        diff: np.ndarray = s - np.asarray(base_out, dtype=np.float32)
        d2 = np.einsum("ij,ij->i", diff, diff)
        return np.exp(-d2 / (2.0 * self.sit_sigma**2 * s.shape[1])).astype(np.float32)

    # ---- the matchup lifecycle -------------------------------------------
    def new_half_inning(self, hand: str, pitcher_key: str, catcher_key: str | None = None) -> None:
        """Cache the half-inning base weight (the pitcher factor at the pitch
        power, times recency, the cutoff applied) and stage the fielding
        catcher for the receiving ratio."""
        self._hand = hand
        self._catcher_key = catcher_key
        pool = self.a.pools[hand]
        f_pitcher = self._f_pitcher(hand, pitcher_key)
        self._f_pitcher_vec = f_pitcher  # the result draw re-raises it
        # The pitch draw's pitcher POWER (1.0 = the raw score). At any other
        # power an unscored row weighs the mean scored weight (draw-neutral),
        # and the result draw re-raises such a row by the ratio of the two
        # neutral means.
        p = float(self.pitch_pitcher_power)
        q = float(self.result_pitcher_power)
        self._pitcher_neutral_adj = 1.0
        if p != 1.0:
            uns = self._pool_meta(hand)["prof_unscored"]
            mean_p = self._neutral_mean_pitcher(hand, pitcher_key, p)
            f_pitcher = _raise_neutral(f_pitcher, uns, p, mean_p)
            if q != p and mean_p > 0.0:
                self._pitcher_neutral_adj = (
                    self._neutral_mean_pitcher(hand, pitcher_key, q) / mean_p
                )
        elif q != 1.0:
            self._pitcher_neutral_adj = self._neutral_mean_pitcher(hand, pitcher_key, q)
        # The cutoff rides on the half-inning base, so BOTH pitch paths (the
        # cell index and the plain bucket draw) inherit it from the one place
        # they share.
        self._base = self._apply_asof((f_pitcher * pool.recency).astype(np.float32), pool)

    def new_plate_appearance(
        self,
        batter_key: str,
        base_out: np.ndarray,
        *,
        pitch_count: int | None = None,
        tto: int | None = None,
        bat_home: bool | None = None,
    ) -> None:
        """Assemble the plate appearance's weight (the base, times the batter
        factor and the base-out situation kernel, times the gated fatigue,
        batting-side and receiving weights) and split it into twelve
        count-bucket CDFs for the per-pitch draw.

        ``pitch_count`` (pitches the live pitcher threw BEFORE this plate
        appearance) and ``tto`` (his times through the order entering it) feed
        the fatigue weight; ``bat_home`` feeds the batting-side weight. Each is
        read only when its sigma or weight is on and the pool carries the
        column; omitted or off, it changes nothing."""
        assert self._hand is not None and self._base is not None, "call new_half_inning first"
        if self.pitch_cell_index:
            self._new_plate_appearance_cell(
                batter_key, base_out, pitch_count=pitch_count, tto=tto, bat_home=bat_home
            )
            return
        self._pa_rows = None
        self._pa_levels = None
        self._pa_keys = None
        f_bat = self._f_batter(self._hand, batter_key)
        # The batter powers, with the draw-neutral rule.
        uns_b = self._batter_unscored(self._hand)
        pb_power = float(self.pitch_batter_power)
        mean_pb = self._neutral_mean_batter(self._hand, batter_key, pb_power)
        self._bat_neutral_rb = self._neutral_mean_batter(
            self._hand, batter_key, float(self.result_batter_power)
        )
        w = self._base * f_bat * self._f_situation_baseout(self._hand, base_out)
        # The receiving ratio: applied per count bucket below (the single
        # draw), or kept for the result draw (the split).
        recv = (
            self._recv_factor(self._hand, self._catcher_key)
            if self._receiving_on() and self._catcher_key is not None
            else None
        )
        # --- the conditioning weights (each absent when off) ---------------
        if (self.fatigue_pc_sigma > 0.0 or self.fatigue_tto_sigma > 0.0) and (
            pitch_count is not None or tto is not None
        ):
            f_fat = self._f_fatigue(self._hand, pitch_count, tto)
            if f_fat is not None:
                w = w * f_fat
        if bat_home is not None and self.pitch_home_off_weight != 1.0:
            bh = getattr(self.a.pools[self._hand], "bat_home", None)
            if bh is not None:
                # An unknown-side row (-1) stays neutral; a mismatch × the weight.
                mismatch = (bh >= 0) & ((bh > 0) != bool(bat_home))
                w = w * np.where(mismatch, np.float32(self.pitch_home_off_weight), np.float32(1.0))
        rows = self._pool_meta(self._hand)["bucket_rows"]
        # The split keeps the raw weight per count for the result draw; off,
        # nothing is kept.
        if self.pitch_result_split:
            fpv = self._f_pitcher_vec
            self._bucket_w = [(w[r] if r.size else None) for r in rows]
            self._bucket_fb = [(f_bat[r] if r.size else None) for r in rows]
            self._bucket_fp = [(fpv[r] if (r.size and fpv is not None) else None) for r in rows]
            w = _repower_neutral(w, f_bat, uns_b, pb_power, mean_pb)
            self._bucket_recv = (
                [(recv[r] if r.size else None) for r in rows] if recv is not None else None
            )
        else:
            self._bucket_w = self._bucket_fb = self._bucket_fp = None
            self._bucket_recv = None
            # The single draw's batter power (1.0 = as is).
            w = _repower_neutral(w, f_bat, uns_b, pb_power, mean_pb)
            if recv is not None:
                taken = self._pool_meta(self._hand)["taken"]
                for r in rows:
                    if r.size:
                        w[r] = self._apply_receiving(w[r], taken[r], recv[r])
        self._bucket_cdf = [(np.cumsum(w[r], dtype=np.float64) if r.size else None) for r in rows]

    # ---- the cell index --------------------------------------------------
    def _cell_meta(self, hand: str) -> dict:
        """Per-hand one-time precompute of the cell index: every row's sub-cell
        id — ((runners, outs, band, side) × count) — a stable row order sorted
        by it, and the offsets that make each sub-cell one contiguous slice.
        The side axis has THREE values when the pool carries ``bat_home``
        (away / home / unknown, so an unknown-side row joins no live side's
        cell but every side union) and ONE when it does not (a pre-0023
        bundle). ~N int32 + a small offsets array; ~0.2 s per hand."""
        meta = self._cell_cache.get(hand)
        if meta is not None:
            return meta
        pool = self.a.pools[hand]
        sit = pool.sit
        rs = sit[:, 3].astype(np.int64) & 0b111
        outs = np.clip(sit[:, 2].astype(np.int64), 0, N_OUTS - 1)
        cb = np.clip(sit[:, 0].astype(np.int64), 0, 3) * 3 + np.clip(
            sit[:, 1].astype(np.int64), 0, 2
        )
        band = score_band_array(sit[:, 5])
        bh = getattr(pool, "bat_home", None)
        # A column that is UNKNOWN on every row (a migration-0023 pool exported
        # before its rebuild filled it) has no side dimension either: every
        # live side's cell would be empty and every draw would widen past the
        # score band. Treat it exactly like an absent column.
        if bh is None or not bool((bh >= 0).any()):
            n_side = 1
            side = np.zeros(pool.n, dtype=np.int64)
        else:
            n_side = 3
            side = np.where(bh > 0, 1, np.where(bh == 0, 0, 2)).astype(np.int64)
        sub = (((rs * N_OUTS + outs) * N_BAND + band) * n_side + side) * N_COUNT + cb
        n_sub = N_BASE * N_OUTS * N_BAND * n_side * N_COUNT
        order = np.argsort(sub, kind="stable").astype(np.int32)
        offsets = np.zeros(n_sub + 1, dtype=np.int64)
        offsets[1:] = np.cumsum(np.bincount(sub, minlength=n_sub))
        meta = {"n_side": n_side, "order": order, "offsets": offsets, "widened": {}}
        self._cell_cache[hand] = meta
        return meta

    def _subcell_rows(
        self, hand: str, rs: int, outs: int, band: int, side: int | None, cb: int
    ) -> tuple[np.ndarray, int]:
        """The rows of one count sub-cell of the live PA cell, WIDENED by
        decision #19's fixed ladder when the sub-cell holds fewer than
        ``pitch_min_cell`` rows: level 1 unions the five score bands, level 2
        the batting sides too, level 3 the twelve counts too. ``side`` None
        means the live side is unknown — level 0 already unions the sides.
        Returns ``(rows, level)``; cached per sub-cell (occupancy is a pool
        fact, not a live-state fact). An empty level-3 cell raises: the
        base-out cell is essential and never widens away."""
        meta = self._cell_meta(hand)
        n_side = meta["n_side"]
        order, off = meta["order"], meta["offsets"]
        key = (rs, outs, band, side, cb)
        cached = meta["widened"].get(key)
        if cached is not None:
            return cached

        def sl(b: int, s: int, c: int) -> np.ndarray:
            sub = (((rs * N_OUTS + outs) * N_BAND + b) * n_side + s) * N_COUNT + c
            return order[off[sub] : off[sub + 1]]

        sides = [side] if side is not None else list(range(n_side))
        need = max(int(self.pitch_min_cell), 1)
        parts = [sl(band, s, cb) for s in sides]
        rows = parts[0] if len(parts) == 1 else np.concatenate(parts)
        level = 0
        if rows.size < need:
            rows = np.concatenate([sl(b, s, cb) for b in range(N_BAND) for s in sides])
            level = 1
            if rows.size < need:
                rows = np.concatenate([sl(b, s, cb) for b in range(N_BAND) for s in range(n_side)])
                level = 2
                if rows.size < need:
                    rows = np.concatenate(
                        [
                            sl(b, s, c)
                            for b in range(N_BAND)
                            for s in range(n_side)
                            for c in range(N_COUNT)
                        ]
                    )
                    level = 3
                    if rows.size == 0:
                        raise RuntimeError(
                            f"SIM-467: base-out cell (runners_state={rs}, outs={outs}) is "
                            f"EMPTY in the {hand}-hand pitch pool — a data defect. The "
                            "base-out cell is essential and the ladder ends there; rebuild "
                            "the pool and investigate."
                        )
        result = (rows, level)
        meta["widened"][key] = result
        return result

    def _new_plate_appearance_cell(
        self,
        batter_key: str,
        base_out: np.ndarray,
        *,
        pitch_count: int | None,
        tto: int | None,
        bat_home: bool | None,
    ) -> None:
        """The cell path of :meth:`new_plate_appearance`: the same
        factors as the whole-pool path, evaluated on the live cell's rows only
        and multiplied in the same order, so every in-cell weight is bit-
        identical to the whole-pool path's weight for that row."""
        hand = self._hand
        assert hand is not None and self._base is not None
        meta = self._pool_meta(hand)
        cmeta = self._cell_meta(hand)
        bo = np.asarray(base_out, dtype=np.float32)
        rs = int(bo[1]) & 0b111
        outs = min(max(int(bo[0]), 0), N_OUTS - 1)
        band = score_band(int(bo[3]))
        side: int | None
        if cmeta["n_side"] == 1 or bat_home is None:
            side = None if cmeta["n_side"] > 1 else 0
        else:
            side = 1 if bat_home else 0
        base = self._base
        sitb = meta["sit_baseout"]
        # The batter factor per sub-cell (the matrix when on), its powers and
        # the draw-neutral rule's ingredients.
        uns_b = self._batter_unscored(hand)
        pb_power = float(self.pitch_batter_power)
        mean_pb = self._neutral_mean_batter(hand, batter_key, pb_power)
        self._bat_neutral_rb = self._neutral_mean_batter(
            hand, batter_key, float(self.result_batter_power)
        )
        # The receiving ratio: the single draw applies it per sub-cell; the
        # split keeps it for the result draw.
        recv: np.ndarray | None = (
            self._recv_factor(hand, self._catcher_key)
            if self._receiving_on() and self._catcher_key is not None
            else None
        )
        taken_all = meta["taken"]
        fatigue_on = (self.fatigue_pc_sigma > 0.0 or self.fatigue_tto_sigma > 0.0) and (
            pitch_count is not None or tto is not None
        )
        bh = getattr(self.a.pools[hand], "bat_home", None)
        home_on = bat_home is not None and self.pitch_home_off_weight != 1.0 and bh is not None
        pa_rows: list[np.ndarray] = []
        pa_levels: list[int] = []
        pa_keys: list[tuple] = []
        cdfs: list[np.ndarray | None] = []
        split = self.pitch_result_split
        fpv = self._f_pitcher_vec
        b_w: list[np.ndarray | None] = []
        b_fb: list[np.ndarray | None] = []
        b_fp: list[np.ndarray | None] = []
        b_recv: list[np.ndarray | None] = []
        for cb in range(N_COUNT):
            rows, level = self._subcell_rows(hand, rs, outs, band, side, cb)
            pa_rows.append(rows)
            pa_levels.append(level)
            pa_keys.append((rs, outs, band, -1 if side is None else side, cb))
            if rows.size == 0:
                cdfs.append(None)
                b_w.append(None)
                b_fb.append(None)
                b_fp.append(None)
                b_recv.append(None)
                continue
            f_bat = self._batter_factor_rows(hand, batter_key, rows)
            diff: np.ndarray = sitb[rows] - bo
            d2 = np.einsum("ij,ij->i", diff, diff)
            f_sit = np.exp(-d2 / (2.0 * self.sit_sigma**2 * sitb.shape[1])).astype(np.float32)
            w = base[rows] * f_bat * f_sit
            if fatigue_on:
                f_fat = self._fatigue_rows(hand, pitch_count, tto, rows)
                if f_fat is not None:
                    w = w * f_fat
            if home_on:
                assert bh is not None and bat_home is not None
                bhr = bh[rows]
                mismatch = (bhr >= 0) & ((bhr > 0) != bool(bat_home))
                w = w * np.where(mismatch, np.float32(self.pitch_home_off_weight), np.float32(1.0))
            if split:
                # Keep the raw weight and factors for the result draw; the
                # pitch draw's batter power applies here only.
                b_w.append(w)
                b_fb.append(f_bat)
                b_fp.append(fpv[rows] if fpv is not None else None)
                b_recv.append(recv[rows] if recv is not None else None)
                w = _repower_neutral(w, f_bat, uns_b[rows], pb_power, mean_pb)
            else:
                # The single draw's batter power (1.0 = as is).
                w = _repower_neutral(w, f_bat, uns_b[rows], pb_power, mean_pb)
                if recv is not None:
                    # The receiving ratio, last, mass-preserving.
                    w = self._apply_receiving(w, taken_all[rows], recv[rows])
            cdfs.append(np.cumsum(w, dtype=np.float64))
        self._pa_rows = pa_rows
        self._pa_levels = pa_levels
        self._pa_keys = pa_keys
        self._bucket_cdf = cdfs
        if split:
            self._bucket_w, self._bucket_fb, self._bucket_fp = b_w, b_fb, b_fp
            self._bucket_recv = b_recv if recv is not None else None
        else:
            self._bucket_w = self._bucket_fb = self._bucket_fp = None
            self._bucket_recv = None

    def _fatigue_rows(
        self, hand: str, pitch_count: int | None, tto: int | None, rows: np.ndarray
    ) -> np.ndarray | None:
        """:meth:`_f_fatigue` restricted to ``rows`` (one count sub-cell of the
        live cell): the same Gaussians, normalized to a mean of 1 over the
        sub-cell's valid rows; unknown rows exactly neutral."""
        pool = self.a.pools[hand]
        pc_col = getattr(pool, "pitch_count", None)
        tto_col = getattr(pool, "tto", None)
        out = np.ones(rows.size, dtype=np.float32)
        valid = np.zeros(rows.size, dtype=bool)
        touched = False
        if self.fatigue_pc_sigma > 0.0 and pitch_count is not None and pc_col is not None:
            pcr = pc_col[rows]
            ok = pcr >= 0
            d = pcr.astype(np.float32) - np.float32(pitch_count)
            f = np.exp(-(d * d) / (2.0 * self.fatigue_pc_sigma**2)).astype(np.float32)
            out = np.where(ok, out * f, out).astype(np.float32)
            valid |= ok
            touched = True
        if self.fatigue_tto_sigma > 0.0 and tto is not None and tto_col is not None:
            ttr = tto_col[rows]
            ok = ttr > 0
            d = ttr.astype(np.float32) - np.float32(tto)
            f = np.exp(-(d * d) / (2.0 * self.fatigue_tto_sigma**2)).astype(np.float32)
            out = np.where(ok, out * f, out).astype(np.float32)
            valid |= ok
            touched = True
        if not touched:
            return None
        if valid.any():
            mean_w = float(out[valid].mean())
            out[valid] = out[valid] / np.float32(mean_w) if mean_w > 0.0 else np.float32(1.0)
        return out

    def cell_index_stats(self) -> dict:
        """Draws per widening level (0 = the exact cell) and the index shape
        per hand, for the lane's report."""
        return {
            "enabled": bool(self.pitch_cell_index),
            "min_cell": int(self.pitch_min_cell),
            "draws_by_level": [int(x) for x in self.widen_counts],
            "n_side": {h: int(m["n_side"]) for h, m in self._cell_cache.items()},
        }

    def _f_fatigue(self, hand: str, pitch_count: int | None, tto: int | None) -> np.ndarray | None:
        """The per-row fatigue factor for the live pitcher's
        pitch count and times through the order — a Gaussian on each |live −
        row| distance (a sigma of 0.0 removes that term), NORMALIZED to a mean
        of 1 within each COUNT BUCKET over the rows that carry a value. A row
        with an unknown value (pitch count -1 / times-through 0, a pre-rebuild
        row) is exactly neutral. None when the pool carries neither column."""
        pool = self.a.pools[hand]
        pc_col = getattr(pool, "pitch_count", None)
        tto_col = getattr(pool, "tto", None)
        out = np.ones(pool.n, dtype=np.float32)
        valid = np.zeros(pool.n, dtype=bool)
        touched = False
        if self.fatigue_pc_sigma > 0.0 and pitch_count is not None and pc_col is not None:
            ok = pc_col >= 0
            d = pc_col.astype(np.float32) - np.float32(pitch_count)
            f = np.exp(-(d * d) / (2.0 * self.fatigue_pc_sigma**2)).astype(np.float32)
            out = np.where(ok, out * f, out).astype(np.float32)
            valid |= ok
            touched = True
        if self.fatigue_tto_sigma > 0.0 and tto is not None and tto_col is not None:
            ok = tto_col > 0
            d = tto_col.astype(np.float32) - np.float32(tto)
            f = np.exp(-(d * d) / (2.0 * self.fatigue_tto_sigma**2)).astype(np.float32)
            out = np.where(ok, out * f, out).astype(np.float32)
            valid |= ok
            touched = True
        if not touched:
            return None
        # Per-COUNT-BUCKET normalization over the valid rows: the factor
        # shifts WHICH pitch is drawn at a count, never how often a count's
        # pitches are drawn; a fully underflowed bucket goes neutral rather
        # than starving.
        for r in self._pool_meta(hand)["bucket_rows"]:
            if r.size == 0:
                continue
            m = valid[r]
            if not m.any():
                continue
            sel = r[m]
            mean_w = float(out[sel].mean())
            if mean_w > 0.0:
                out[sel] = out[sel] / np.float32(mean_w)
            else:
                out[sel] = np.float32(1.0)
        return out

    def draw(self, balls: int = 0, strikes: int = 0) -> str:
        """Draw one pitch outcome in the live count's bucket, by the plate
        appearance's weights. With the split on, the result draw then picks
        the play among the same rows. An empty bucket returns ``"ball"``."""
        assert self._bucket_cdf is not None, "call new_plate_appearance first"
        meta = self._pool_cache[self._hand]
        b = min(max(int(balls), 0), 3) * 3 + min(max(int(strikes), 0), 2)
        cdf = self._bucket_cdf[b]
        # On the cell path the bucket's rows are the live cell's sub-cell
        # (global indices, so the got-away and geometry reads work the same);
        # count the draw's widening level.
        if self._pa_rows is not None:
            rows = self._pa_rows[b]
            if self._pa_levels is not None:
                self.widen_counts[self._pa_levels[b]] += 1
        else:
            rows = meta["bucket_rows"][b]
        if cdf is None or cdf[-1] <= 0:
            self._pp_last_i = None
            self._pp_pitch_i = None
            return "ball"
        i = int(np.searchsorted(cdf, self.rng.random() * cdf[-1]))
        gi = int(rows[min(i, rows.size - 1)])
        self._pp_pitch_i = gi  # the pitch thrown
        if self.pitch_result_split and self._bucket_w is not None:
            gi = self._result_draw(b, rows, gi)
        self._pp_last_i = gi  # the RESULT row: the got-away / born-ball reads
        return str(meta["outcome"][gi])

    # ===================================================================
    # The pitch-result draw, the catcher receiving ratio and the readers
    # of the last drawn pitch.
    # ===================================================================

    # ---- the pitch-result draw -------------------------------------------
    def _pp_geom_z_stats(self, hand: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Per-column mean / std of the pitch pool's geometry over its
        complete rows (all finite, a real velocity), plus that row mask.
        Cached per hand; one pass over the pool."""
        cached = self._pp_geom_stats.get(hand)
        if cached is not None:
            return cached
        g = self.a.pools[hand].geom
        valid = np.isfinite(g).all(axis=1) & (g[:, 0] > 0.0)
        if valid.any():
            mean = g[valid].mean(axis=0).astype(np.float32)
            std = g[valid].std(axis=0).astype(np.float32)
        else:
            mean = np.zeros(g.shape[1], dtype=np.float32)
            std = np.ones(g.shape[1], dtype=np.float32)
        std = np.where(std > 1e-6, std, np.float32(1.0)).astype(np.float32)
        stats = (mean, std, valid)
        self._pp_geom_stats[hand] = stats
        return stats

    def _f_result_pitch(self, hand: str, rows: np.ndarray, pitch_gi: int) -> np.ndarray | None:
        """The pitch-to-pitch factor of every candidate row against the drawn
        pitch: a Gaussian on the pitch engine's own metric (z-scored geometry,
        each dimension weighted by the engine's feature weight), bandwidth
        ``result_pitch_sigma`` in per-feature standard deviations, normalized
        to a mean of 1 over the rows with complete geometry (an incomplete row
        is exactly neutral). None when the drawn pitch itself has no complete
        geometry or the bandwidth is 0 — the result is then the pitch row."""
        sigma = float(self.result_pitch_sigma)
        if sigma <= 0.0:
            return None
        mean, std, valid_all = self._pp_geom_z_stats(hand)
        if not bool(valid_all[pitch_gi]):
            return None
        g = self.a.pools[hand].geom
        live = (g[pitch_gi] - mean) / std
        valid = valid_all[rows]
        out = np.ones(len(rows), dtype=np.float32)
        if valid.any():
            diff = (g[rows[valid]] - mean) / std - live
            d2 = np.einsum("ij,ij->i", diff * _PITCH_FEATURE_WEIGHTS, diff)
            scale = 2.0 * sigma * sigma * float(_PITCH_FEATURE_WEIGHTS.sum())
            f = np.exp(-d2 / scale).astype(np.float32)
            mean_w = float(f.mean())
            out[valid] = f / np.float32(mean_w) if mean_w > 0.0 else np.float32(1.0)
        return out

    #: Reference rows per candidate set for the density estimate.
    _RESULT_DENSITY_REFS = 256

    def _result_inv_density(self, hand: str, key: tuple, rows: np.ndarray) -> np.ndarray:
        """The inverse local density of every candidate row under the result
        kernel — each row's mean kernel value against a fixed random subset
        of the candidate rows (a pool fact: cached per candidate set and
        bandwidth; the subset is drawn from a generator seeded by the key, so
        the sampler's own stream is untouched), raised to
        ``result_density_power``. Floored at 5% of the median density so a
        lone outlier gains at most 20× at power 1, normalized to a mean of 1;
        a row without complete geometry is exactly neutral."""
        meta = self._cell_meta(hand) if key[0] >= 0 else self._pool_meta(hand)
        cache = meta.setdefault("density", {})
        ckey = (key, float(self.result_pitch_sigma), float(self.result_density_power))
        hit = cache.get(ckey)
        if hit is not None:
            return hit
        mean, std, valid_all = self._pp_geom_z_stats(hand)
        valid = valid_all[rows]
        out = np.ones(len(rows), dtype=np.float32)
        vr = rows[valid]
        if vr.size:
            g = self.a.pools[hand].geom
            sw = np.sqrt(_PITCH_FEATURE_WEIGHTS)
            z = ((g[vr] - mean) / std) * sw  # weighted metric: plain squared distance
            m = int(min(self._RESULT_DENSITY_REFS, vr.size))
            if m < vr.size:
                seed = abs(hash((int(key[0]), int(key[1]), *[int(k) for k in key[2:]]))) % (2**32)
                pick = np.random.default_rng(seed).choice(vr.size, size=m, replace=False)
                ref = z[pick]
            else:
                ref = z
            scale = 2.0 * float(self.result_pitch_sigma) ** 2 * float(_PITCH_FEATURE_WEIGHTS.sum())
            ref_sq = np.einsum("ij,ij->i", ref, ref)
            dens = np.empty(vr.size, dtype=np.float64)
            for start in range(0, vr.size, 8192):
                zb = z[start : start + 8192]
                d2 = np.einsum("ij,ij->i", zb, zb)[:, None] + ref_sq[None, :] - 2.0 * (zb @ ref.T)
                dens[start : start + 8192] = np.exp(-np.maximum(d2, 0.0) / scale).mean(axis=1)
            floor = 0.05 * float(np.median(dens))
            inv = np.power(np.maximum(dens, max(floor, 1e-30)), -float(self.result_density_power))
            inv = inv / inv.mean()
            out[valid] = inv.astype(np.float32)
        cache[ckey] = out
        return out

    def result_weights(self, b: int, rows: np.ndarray, pitch_gi: int) -> np.ndarray | None:
        """The RESULT draw's weight over the pitch draw's candidate
        rows (the same count sub-cell ``b``), anchored on the pitch ``pitch_gi``:
        the raw per-PA weight × the pitch-to-pitch factor × the density
        correction × the re-raised pitcher / batter factors × the receiving
        ratio. None when nothing can condition the draw (the pitch row itself
        then stands). The one code path :meth:`_result_draw` samples from and
        the offline joint fit reads whole — so the two cannot disagree."""
        assert self._bucket_w is not None and self._hand is not None
        w = self._bucket_w[b]
        if w is None or w.size == 0:
            return None
        f = self._f_result_pitch(self._hand, rows, pitch_gi)
        if f is None:
            return None
        wr = w * f
        if self.result_density_power != 0.0:
            key = self._pa_keys[b] if self._pa_keys is not None else (-1, b)
            wr = wr * self._result_inv_density(self._hand, key, rows)
        # ``result_pitcher_power`` is ABSOLUTE. The raw weight
        # carries the pitcher factor at the PITCH draw's power, so the result
        # draw re-raises by the difference (1.0 here = no change).
        q = float(self.result_pitcher_power) - float(self.pitch_pitcher_power) + 1.0
        if q != 1.0 and self._bucket_fp is not None:
            fp = self._bucket_fp[b]
            if fp is not None:
                uns = self._pool_meta(self._hand)["prof_unscored"][rows]
                wr = _repower_neutral(wr, fp, uns, q, self._pitcher_neutral_adj)
        rb = float(self.result_batter_power)
        if rb != 1.0 and self._bucket_fb is not None:
            fb = self._bucket_fb[b]
            if fb is not None:
                uns = self._batter_unscored(self._hand)[rows]
                wr = _repower_neutral(wr, fb, uns, rb, self._bat_neutral_rb)
        # The catcher receiving ratio, last, on taken rows.
        if self._bucket_recv is not None and self._bucket_recv[b] is not None:
            taken = self._pool_meta(self._hand)["taken"][rows]
            wr = self._apply_receiving(wr, taken, self._bucket_recv[b])
        return wr

    def _result_draw(self, b: int, rows: np.ndarray, pitch_gi: int) -> int:
        """Step 4: draw the RESULT row among the pitch draw's candidate rows
        under :meth:`result_weights`. Falls back to the pitch row itself when
        nothing can condition the draw."""
        wr = self.result_weights(b, rows, pitch_gi)
        if wr is None:
            return pitch_gi
        cdf = np.cumsum(wr, dtype=np.float64)
        total = float(cdf[-1])
        if not np.isfinite(total) or total <= 0.0:
            return pitch_gi
        j = int(np.searchsorted(cdf, self.rng.random() * total))
        return int(rows[min(j, rows.size - 1)])

    def last_result_row(self) -> int | None:
        """The global pitch-pool index of the last RESULT row
        (the play), or None before any draw / after an empty-bucket fallback.
        Equal to the pitch row while the split is off."""
        return self._pp_last_i

    def last_born_batted_ball(self) -> dict | None:
        """The last result row's OWN batted ball, read through
        the artifact's pitch-id join — ``row`` (the batted-ball pool index),
        ``ev``, ``la``, ``spray`` (pull-relative), ``spray_raw``, ``dist``,
        ``is_air``. None when the last result was not in play, the bundle
        carries no join, or the join has no batted ball for that pitch."""
        i = self._pp_last_i
        if i is None or self._hand is None:
            return None
        br = getattr(self.a.pools[self._hand], "bb_row", None)
        if br is None:
            return None
        j = int(br[i])
        pool = self.a.bb_pools.get(self._hand)
        if j < 0 or pool is None or j >= pool.n:
            return None
        return {
            "row": j,
            "ev": float(pool.geom[j, 0]),
            "la": float(pool.geom[j, 1]),
            "spray": float(pool.geom[j, 2]),
            "spray_raw": (float(pool.spray_raw[j]) if pool.spray_raw is not None else None),
            "dist": (float(pool.hit_dist[j]) if pool.hit_dist is not None else None),
            "is_air": (bool(pool.is_air[j]) if pool.is_air is not None else None),
            # The class (``BB_CLASS``; None on a pool without it) and the park
            # the ball was hit in.
            "cls": (int(pool.bb_class[j]) if pool.bb_class is not None else None),
            "venue": (int(pool.venue_id[j]) if pool.venue_id is not None else None),
        }

    def last_pitch_got_away(self) -> bool:
        """Did the LAST drawn pitch row get away from its catcher (a
        passed ball / wild pitch, incl. an uncaught third strike)? The drawn
        row IS the play — this flag is its got-away fact. False before any
        draw, after an empty-bucket fallback, or on a pool without the
        ``got_away`` column."""
        i = self._pp_last_i
        if i is None or self._hand is None:
            return False
        ga = self.a.pools[self._hand].got_away
        if ga is None:
            return False
        return bool(ga[i])

    def last_pitch_geom(self) -> np.ndarray | None:
        """The LAST drawn pitch row's raw geometry (the ten
        pitch-pool columns, ``_GEOM_COLS`` order), so the batted-ball draw can
        condition on the pitch that produced it. None before any draw, after
        an empty-bucket fallback, or when the row's velocity is missing (the
        export writes a NULL as 0.0, and no real pitch reads 0 mph). It is the
        PITCH-draw row, the pitch thrown, which is the result row while the
        split is off."""
        i = self._pp_pitch_i if self._pp_pitch_i is not None else self._pp_last_i
        if i is None or self._hand is None:
            return None
        g = self.a.pools[self._hand].geom[i]
        if not (float(g[0]) > 0.0) or not bool(np.isfinite(g).all()):
            return None
        return g

    # ---- the catcher receiving ratio -------------------------------------
    def _receiving_on(self) -> bool:
        """True when the receiving ratio is on and a catcher is staged."""
        return bool(self.catcher_receiving) and self._catcher_key is not None

    def _recv_factor(self, hand: str, catcher_key: str) -> np.ndarray | None:
        """The per-row receiving ratio for the LIVE catcher over the hand's
        pitch pool — 1.0 on every swung-at, hit-by-pitch or unknown-zone row;
        on a taken row the framing multiplier at its zone group (a called
        strike) or the mirror (a ball), times the blocking ratio (a got-away)
        or its mirror (a taken pitch that stayed caught). None when the bundle
        carries no receiving document, no zones, or no entry for the catcher
        (the draw is then unweighted — a neutral catcher)."""
        key = (hand, catcher_key)
        if key in self._recv_cache:
            return self._recv_cache[key]
        out: np.ndarray | None = None
        table = getattr(self.a, "receiving", None) or {}
        pool = self.a.pools[hand]
        entry = (table.get("catchers") or {}).get(catcher_key)
        zone = getattr(pool, "zone", None)
        if entry is not None and zone is not None:
            meta = self._pool_meta(hand)
            outcome = meta["outcome"]
            g = recv_zone_group(zone)
            groups = list(table.get("groups") or [])
            # The league rates of each ROW's own season (the pooled rates for
            # a season the document lacks) — a called-strike rate that moved
            # between seasons must not read as catcher skill.
            per_season = table.get("league_frame") or {}
            pooled = table.get("league_frame_all") or {}
            row_season = np.asarray(pool.season, dtype=np.int64)
            gi = np.clip(g.astype(np.int64), 0, len(groups))
            L = np.ones(pool.n, dtype=np.float64)
            for s in np.unique(row_season):
                lf = per_season.get(str(int(s)))
                if not isinstance(lf, dict):
                    lf = pooled
                lg = np.array(
                    [1.0] + [float(lf.get(name, 0.0)) for name in groups], dtype=np.float64
                )
                sel_s = row_season == s
                L[sel_s] = lg[gi[sel_s]]
            mg = np.array(
                [1.0] + [float((entry.get("frame") or {}).get(name, 1.0)) for name in groups],
                dtype=np.float64,
            )
            known = (g > 0) & (gi <= len(groups))
            m = mg[gi]
            cs = outcome == "called_strike"
            ball = outcome == "ball"
            out = np.ones(pool.n, dtype=np.float32)
            sel = cs & known
            out[sel] = m[sel].astype(np.float32)
            with np.errstate(divide="ignore", invalid="ignore"):
                mirror = np.where(L < 1.0, (1.0 - L * m) / (1.0 - L), 1.0)
            sel = ball & known
            out[sel] = np.clip(mirror[sel], 0.0, None).astype(np.float32)
            b = entry.get("block")
            gb_season = table.get("league_block") or {}
            gb_all = list(table.get("league_block_all") or [])
            if b is not None and (gb_season or gb_all) and pool.got_away is not None:
                cell = recv_block_cell(zone, pool.geom[:, 9], pool.geom[:, 0] > 0.0)
                n_cells = len(gb_all) if gb_all else len(next(iter(gb_season.values())))
                gcell = np.zeros(pool.n, dtype=np.float64)
                ok = (cs | ball) & (cell >= 0) & (cell < n_cells)
                for s in np.unique(row_season):
                    cells = gb_season.get(str(int(s))) if isinstance(gb_season, dict) else None
                    if not cells:
                        cells = gb_all
                    if not cells:
                        continue
                    sel_s = ok & (row_season == s)
                    gcell[sel_s] = np.asarray(cells, dtype=np.float64)[cell[sel_s].astype(np.int64)]
                if ok.any():
                    G = gcell[ok]
                    ga = np.asarray(pool.got_away)[ok] > 0
                    bf = float(b)
                    with np.errstate(divide="ignore", invalid="ignore"):
                        fac = np.where(ga, bf, np.where(G < 1.0, (1.0 - G * bf) / (1.0 - G), 1.0))
                    out[ok] = out[ok] * np.clip(fac, 0.0, None).astype(np.float32)
        self._recv_cache[key] = out
        return out

    @staticmethod
    def _apply_receiving(w: np.ndarray, taken: np.ndarray, f: np.ndarray) -> np.ndarray:
        """Multiply the TAKEN rows' weights by their ratio factors and rescale
        the taken group so its total weight is unchanged; swung-at rows are
        untouched. A group with no weight, or one every factor zeroes, stays."""
        if not taken.any():
            return w
        before = float(w[taken].sum())
        wf = w[taken] * f[taken]
        after = float(wf.sum())
        if before <= 0.0 or after <= 0.0 or not np.isfinite(after):
            return w
        out = w.copy()
        out[taken] = wf * np.float32(before / after)
        return out

    # ===================================================================
    # The fence stage, the carry and the wall-margin band.
    # ===================================================================

    def in_wall_zone(self, born: dict) -> bool:
        """Is the born ball a wall-zone ball — an air ball (line drive or
        fly ball) carrying at least ``wall_zone_distance`` feet?"""
        cls = born.get("cls")
        dist = born.get("dist")
        if cls is None or dist is None:
            return False
        return int(cls) in (2, 3) and float(dist) >= float(self.wall_zone_distance)

    # ---- the fence stage -------------------------------------------------
    def _fence_line(self, pg: dict, venue_id: int | None, season: int | None) -> list | None:
        """The venue's fence line for a season. A venue's entry is
        either a plain list (an old document — the one group) or a dict of
        ``"FIRST-LAST"`` group keys. The group whose range holds the season
        wins; with no such group, or no season, the latest group (the
        largest last season). None for a venue the document lacks."""
        if venue_id is None:
            return None
        v = str(int(venue_id))
        entry = (pg.get("venues") or {}).get(v)
        if entry is None:
            return None
        if not isinstance(entry, dict):
            return list(entry)
        if self._fence_groups_doc is not pg:
            self._fence_groups = {}
            self._fence_groups_doc = pg
        groups = self._fence_groups.get(v)
        if groups is None:
            groups = [(*parse_group_key(str(k)), list(line)) for k, line in entry.items()]
            self._fence_groups[v] = groups
        if not groups:
            return None
        if season is not None:
            for first, last, line in groups:
                if first <= int(season) <= last:
                    return line
        return max(groups, key=lambda g: g[1])[2]

    @staticmethod
    def _sector_index(pg: dict, spray: Any, n_sectors: int) -> Any:
        """The sector of a field-side spray angle on the geometry document's
        grid: ``floor((spray - spray_min) / sector_deg)``, held to
        ``0 .. n_sectors - 1``. ``spray`` is one finite float64 angle or an
        array of them; the answer has the same shape. The fence stage and the
        wall-margin band both read the sector here."""
        s = (spray - float(pg.get("spray_min", -45.0))) / float(pg.get("sector_deg", 10))
        return np.clip(np.floor(s).astype(np.int64), 0, n_sectors - 1)

    def fence_at(
        self, venue_id: int | None, spray: float | None, season: int | None = None
    ) -> float | None:
        """The live park's effective fence (feet of carry) at a field-side
        spray angle in a season: the venue's line for that season's group,
        the league line for a venue or sector the geometry lacks, None
        without geometry or direction. The grid (sector width, its first
        angle, the sector count) is read from the document."""
        pg = getattr(self.a, "park_geometry", None)
        if not pg or spray is None or not np.isfinite(float(spray)):
            return None
        n = int(pg.get("n_sectors", 0))
        if n <= 0:
            return None
        sec = int(self._sector_index(pg, np.float64(spray), n))
        league = pg.get("league") or []
        line = self._fence_line(pg, venue_id, season)
        f = line[sec] if line is not None and sec < len(line) else None
        if f is None and sec < len(league):
            f = league[sec]
        return float(f) if f is not None else None

    def _carry_offsets(self) -> dict[int, float] | None:
        """The document's ``carry_offset_ft`` table as {venue:
        feet}, parsed once per document object; None without the table (or
        an empty one). A null entry (a park under 100 home runs) reads 0."""
        pg = getattr(self.a, "park_geometry", None)
        if not pg:
            return None
        if self._carry_offsets_doc is not pg:
            table = pg.get("carry_offset_ft") or {}
            offs: dict[int, float] = {}
            for k, v in table.items():
                try:
                    offs[int(k)] = float(v) if v is not None else 0.0
                except (TypeError, ValueError):
                    continue
            self._carry_offsets_cache = {k: v for k, v in offs.items() if np.isfinite(v)} or None
            self._carry_offsets_doc = pg
        return self._carry_offsets_cache

    def carry_shift(self, born: dict, venue_live: int | None) -> float:
        """offset[live park] - offset[the born ball's park], in
        feet; 0 when :attr:`carry_offset` is off, the document has no table,
        the live park or the ball's park is unknown (a park absent from the
        table reads 0)."""
        if not self.carry_offset or venue_live is None:
            return 0.0
        vr = born.get("venue")
        if vr is None:
            return 0.0
        offs = self._carry_offsets()
        if not offs:
            return 0.0
        return offs.get(int(venue_live), 0.0) - offs.get(int(vr), 0.0)

    def carry_of(self, born: dict, venue_live: int | None = None) -> float | None:
        """The born ball's carry: its own reported distance, else the bundle's
        carry model on its exit velocity and launch angle, else None. With
        ``venue_live`` given, the carry in that park's air — the offset
        difference of :meth:`carry_shift` added; a ball whose
        ``venue`` IS the live park shifts by exactly 0."""
        d = born.get("dist")
        carry: float | None = None
        if d is not None and np.isfinite(float(d)) and float(d) > 0.0:
            carry = float(d)
        else:
            pg = getattr(self.a, "park_geometry", None) or {}
            coef = (pg.get("carry") or {}).get("coef")
            ev, la = born.get("ev"), born.get("la")
            if coef and ev is not None and la is not None and float(ev) > 0.0:
                carry = carry_predict(coef, float(ev), float(la))
        if carry is None:
            return None
        return carry + self.carry_shift(born, venue_live)

    def _born_in_live_air(self, born_bb: dict | None, venue_live: int | None) -> dict | None:
        """The born ball re-expressed in the live park's air: a
        working copy whose ``dist`` is :meth:`carry_of` with the shift and
        whose ``venue`` is the live park. The ball itself (no copy) when the
        shift cannot apply: the flag off, no live park, no ``venue`` on the
        ball, a document without the offset table, or no carry at all."""
        if born_bb is None or not self.carry_offset or venue_live is None:
            return born_bb
        if born_bb.get("venue") is None or not self._carry_offsets():
            return born_bb
        carry = self.carry_of(born_bb, venue_live)
        if carry is None:
            return born_bb
        born = dict(born_bb)
        born["dist"] = carry
        born["venue"] = int(venue_live)
        return born

    def fence_decision(self, born: dict, venue_id: int | None, season: int | None = None) -> int:
        """0 = over the fence (a home run), 1 = short of it (no home run),
        2 = inside the band (the draw decides), 3 = the stage passes. The
        season picks the park's fence group. The carry is read in the live
        park's air; a copy from :meth:`_born_in_live_air` already is, and
        shifts by 0."""
        cls = born.get("cls")
        if cls is None or int(cls) <= 0:
            return 3
        if int(cls) not in (2, 3):
            return 1  # a ground ball, popup or bunt never leaves the park
        if venue_id is None:
            return 3
        fence = self.fence_at(venue_id, born.get("spray_raw"), season)
        carry = self.carry_of(born, venue_id)
        if fence is None or carry is None:
            return 3
        if carry >= fence + float(self.fence_margin):
            return 0
        if carry <= fence - float(self.fence_margin):
            return 1
        return 2

    def _bb_hr_mask(self, hand: str) -> np.ndarray:
        m = self._bb_hr_cache.get(hand)
        if m is None:
            m = np.asarray(self.a.bb_pools[hand].result_hits) == 4
            self._bb_hr_cache[hand] = m
        return m

    def _fence_rows(
        self,
        hand: str,
        meta: dict,
        cell: tuple[int, int],
        rows: np.ndarray,
        born: dict,
        venue_id: int | None,
        season: int | None = None,
    ) -> np.ndarray:
        """Apply the fence decision to the candidate rows: home-run rows only
        (the whole cell's when the class-filtered rows hold none), the rows
        without a home run, or the rows as they are. A ball the class rule
        called short (not an air ball) counts in [5] as well as [1]."""
        dec = self.fence_decision(born, venue_id, season)
        self._fence_last_dec = dec
        self.fence_counts[dec] += 1
        if dec == 1 and int(born.get("cls")) not in (2, 3):
            self.fence_counts[5] += 1
        if dec not in (0, 1):
            return rows
        hr = self._bb_hr_mask(hand)
        if dec == 0:
            sub = rows[hr[rows]]
            if sub.size == 0:
                cell_rows = meta["cells"][cell]
                sub = cell_rows[hr[cell_rows]]
        else:
            sub = rows[~hr[rows]]
        if sub.size == 0:
            self.fence_counts[4] += 1
            return rows
        return sub

    # ---- the wall-margin band --------------------------------------------
    def _bb_margins(self, hand: str) -> np.ndarray:
        """Every pool row's margin to its OWN wall, float32 per row. The
        margin is the row's distance minus its park's fence at its spray and
        season, read from the geometry document. The row's season picks the
        park's fence group. A park or sector the document lacks reads the
        league line, as :meth:`fence_at` does. NaN where the venue, the
        spray, the distance or the fence is missing. The array is computed
        once per hand at first use and cached against the document object.
        A rebuilt document recomputes it, so the margins always follow the
        lines. The bundle never stores them."""
        pg = getattr(self.a, "park_geometry", None)
        if self._bb_margin_doc is not pg:
            self._bb_margin_cache = {}
            self._bb_margin_doc = pg
        m = self._bb_margin_cache.get(hand)
        if m is not None:
            return m
        pool = self.a.bb_pools[hand]
        out = np.full(pool.n, np.nan, dtype=np.float32)
        n_sec = int(pg.get("n_sectors", 0)) if pg else 0
        if (
            pg
            and n_sec > 0
            and pool.venue_id is not None
            and pool.spray_raw is not None
            and pool.hit_dist is not None
        ):
            venue = np.asarray(pool.venue_id, dtype=np.int64)
            spray = np.asarray(pool.spray_raw, dtype=np.float64)
            dist = np.asarray(pool.hit_dist, dtype=np.float64)
            season = np.asarray(pool.season, dtype=np.int64)
            ok = (venue > 0) & np.isfinite(spray) & np.isfinite(dist) & (dist > 0.0)
            # A row with no usable spray reads sector 0; no fence lookup reads it.
            spray_min = float(pg.get("spray_min", -45.0))
            sec = self._sector_index(pg, np.where(ok, spray, spray_min), n_sec)
            league = np.full(n_sec, np.nan, dtype=np.float64)
            for i, f in enumerate(list(pg.get("league") or [])[:n_sec]):
                league[i] = float(f) if f is not None else np.nan
            fence = np.full(pool.n, np.nan, dtype=np.float64)
            keys = np.stack([venue, season], axis=1)[ok]
            pairs = np.unique(keys, axis=0) if keys.size else np.zeros((0, 2), dtype=np.int64)
            for v, y in pairs:
                sel = ok & (venue == v) & (season == y)
                line = self._fence_line(pg, int(v), int(y))
                arr = league.copy()
                if line is not None:
                    for i, f in enumerate(list(line)[:n_sec]):
                        if f is not None:
                            arr[i] = float(f)
                fence[sel] = arr[sec[sel]]
            good = ok & np.isfinite(fence)
            out[good] = (dist[good] - fence[good]).astype(np.float32)
        self._bb_margin_cache[hand] = out
        return out

    def _bb_margin_rows(self, hand: str, rows: np.ndarray, born_margin: float) -> np.ndarray:
        """The candidate rows whose margin to their own wall sits within
        :attr:`bb_margin_band` feet of the born ball's; the rows as they were
        (counted as the fallback) when fewer than :attr:`bb_margin_min_rows`
        survive. A row with no margin (NaN) never matches."""
        m = self._bb_margins(hand)[rows]
        with np.errstate(invalid="ignore"):
            keep = np.abs(m - np.float32(born_margin)) <= np.float32(self.bb_margin_band)
        n_keep = int(np.count_nonzero(keep))
        if n_keep < int(self.bb_margin_min_rows):
            self.bb_margin_counts[1] += 1
            return rows
        self.bb_margin_counts[0] += 1
        return rows[keep]

    def _bb_margin_stage(
        self,
        hand: str,
        rows: np.ndarray,
        born: dict,
        venue_id: int | None,
        season: int | None,
    ) -> np.ndarray:
        """Apply the band after the class filter and the fence stage: only for
        a born AIR ball IN THE WALL ZONE (a line drive or a fly ball carrying
        :attr:`wall_zone_distance` feet or more in the live air: the band is
        for the wall play, not every fly ball) that the fence did NOT
        call over (short, the band or passed; the stage's own decision when it
        ran, else a fresh read without a counter) whose margin to the live
        wall (its carry in the live air minus ``fence_at``) is finite.
        Everything else is counted as skipped and the rows stay. A ball short
        of the wall zone keeps the whole neighbourhood: for it the band would
        only select parks by fence depth, which is not the wall play."""
        cls = born.get("cls")
        if cls is None or int(cls) not in (2, 3) or venue_id is None:
            self.bb_margin_counts[2] += 1
            return rows
        if not self.in_wall_zone(born):
            self.bb_margin_counts[2] += 1
            return rows
        dec = self._fence_last_dec
        if dec is None:
            dec = self.fence_decision(born, venue_id, season)
        if dec == 0:
            self.bb_margin_counts[2] += 1
            return rows
        fence = self.fence_at(venue_id, born.get("spray_raw"), season)
        carry = self.carry_of(born, venue_id)
        if fence is None or carry is None or not np.isfinite(carry - fence):
            self.bb_margin_counts[2] += 1
            return rows
        return self._bb_margin_rows(hand, rows, float(carry - fence))

    # ===================================================================
    # The fielding (batted-ball) draw.
    # ===================================================================

    # ---- the batter factor and the per-row lookups -------------------------
    def _bb_batter_cols(self, hand: str) -> np.ndarray | None:
        """The batter matrix column per batted-ball row (-1 = unscored); None
        without the matrix. Cached per hand."""
        if hand in self._bb_bat_cols:
            return self._bb_bat_cols[hand]
        e2m = self._emb_to_mat("batter")
        pb = self._bb_pool_bat_idx(hand)
        cols = None if e2m is None else np.where(pb >= 0, e2m[np.clip(pb, 0, len(e2m) - 1)], -1)
        self._bb_bat_cols[hand] = cols
        return cols

    def _bb_batter_factor(self, hand: str, batter_key: str, rows: np.ndarray) -> np.ndarray:
        """The fielding draw's batter factor on ``rows``: the batter engine's
        score raised to ``bb_batter_power``. At a power other than 1 an unscored
        row weighs the rows' mean scored weight (draw-neutral). Ones on a bundle
        without the batter matrix."""
        if self._batter_matrix_on():
            entry = self._actor_matrix("batter")
            live = entry["index"].get(batter_key) if entry is not None else None
            cols_all = self._bb_batter_cols(hand)
            out = np.ones(rows.size, dtype=np.float32)
            if entry is None or live is None or cols_all is None:
                return out
            cols = cols_all[rows]
            valid = cols >= 0
            if not valid.any():
                return out
            sc = entry["matrix"][live, cols[valid]].astype(np.float32)
            sc = np.where(np.isfinite(sc), sc, np.float32(1.0))
            p = float(self.bb_batter_power)
            if p != 1.0:
                sc = np.power(np.clip(sc, 0.0, None), np.float32(p)).astype(np.float32)
                out[~valid] = np.float32(sc.mean())
            out[valid] = sc
            return out
        return np.ones(rows.size, dtype=np.float32)

    def _bb_pool_bat_idx(self, hand: str) -> np.ndarray:
        """Each batted-ball row's batter-embedding row (-1 = absent), cached
        per hand."""
        if hand in self._bb_pool_bat:
            return self._bb_pool_bat[hand]
        pool = self.a.bb_pools[hand]
        bemb = self.a.actor_emb.get("batter")
        if bemb is None:
            pb = np.full(pool.n, -1, dtype=np.int64)
        else:
            ki = bemb["key_index"]
            pb = np.fromiter(
                (
                    ki.get(f"{int(b)}:{int(s)}", -1)
                    for b, s in zip(pool.batter_id, pool.season, strict=False)
                ),
                dtype=np.int64,
                count=pool.n,
            )
        self._bb_pool_bat[hand] = pb
        return pb

    def _bb_park_factors(self, hand: str) -> np.ndarray | None:
        """The per-row park run factor of the hand's batted-ball pool, from
        ``venue_run_factors`` keyed (venue_id, row season), else the venue's
        mean over its seasons, else 1.0. None when the pool carries no per-row
        ``venue_id`` or no factor map is loaded: the caller then leaves the draw
        unweighted."""
        cached = self._bb_park.get(hand)
        if cached is not None:
            return cached
        vf = self.venue_run_factors
        pool = self.a.bb_pools[hand]
        vid = getattr(pool, "venue_id", None)
        if not vf or vid is None:
            return None
        # Venue-only mean fallback for (venue, season) pairs the map lacks.
        by_venue: dict[int, list[float]] = {}
        for (v, _s), f in vf.items():
            by_venue.setdefault(int(v), []).append(float(f))
        venue_mean = {v: sum(fs) / len(fs) for v, fs in by_venue.items()}
        out = np.fromiter(
            (
                vf.get((int(v), int(s)), venue_mean.get(int(v), 1.0))
                for v, s in zip(vid, pool.season, strict=False)
            ),
            dtype=np.float32,
            count=pool.n,
        )
        self._bb_park[hand] = out
        return out

    def _bb_fielder_emb_rows(self, hand: str) -> np.ndarray | None:
        """Each batted-ball row's fielder-embedding index, keyed
        ``fielder_id:POS:row_season``; -1 when absent. The key is the ROW's own
        season, not the game's: a game-season key would drop every pool fielder
        without a row that season, a survivorship filter. None when the pool has
        no fielder columns or no fielder embedding is loaded."""
        cached = self._bb_fielder_emb.get(hand)
        if cached is not None:
            return cached
        pool = self.a.bb_pools[hand]
        pos = getattr(pool, "fielder_pos", None)
        fid = getattr(pool, "fielder_id", None)
        emb = self.a.actor_emb.get("fielder")
        if pos is None or fid is None or emb is None:
            return None
        ki = emb["key_index"]
        out = np.fromiter(
            (
                ki.get(f"{int(f)}:{FIELD_POSITION_NAMES.get(int(p), '?')}:{int(s)}", -1)
                for f, p, s in zip(fid, pos, pool.season, strict=False)
            ),
            dtype=np.int64,
            count=pool.n,
        )
        self._bb_fielder_emb[hand] = out
        return out

    def _fielder_matrices_on(self) -> bool:
        """The fielder factor applies whenever the fielder power is above 0
        and the bundle carries at least one per-position matrix."""
        return float(self.actor_power.get("fielder", 1.0)) > 0.0 and any(
            self._actor_matrix(f"fielder_{n}") is not None for n in FIELD_POSITION_NAMES.values()
        )

    def _f_live_fielder(
        self, hand: str, rows: np.ndarray, defense_map: dict[str, int], season: int
    ) -> np.ndarray | None:
        """Per row, the LIVE defender at the row's position scored against the
        row's own fielder by the fielder engine's per-position matrix, raised
        to the fielder power and rescaled to a mean of 1 within each position.
        1.0 (neutral) for rows where either side is unscored; None when the
        bundle has no fielder embedding (the pool rows cannot be keyed)."""
        emb = self.a.actor_emb.get("fielder")
        row_emb = self._bb_fielder_emb_rows(hand)
        if emb is None or row_emb is None:
            return None
        ki = emb["key_index"]
        # The live defender's embedding index per position NUMBER (the row's
        # fielder_pos vocabulary), -1 when the defense map / embedding lacks it.
        live_by_pos = np.full(10, -1, dtype=np.int64)
        for p, name in FIELD_POSITION_NAMES.items():
            pid = defense_map.get(name)
            if pid:
                live_by_pos[p] = ki.get(f"{int(pid)}:{name}:{int(season)}", -1)
        pool = self.a.bb_pools[hand]
        pos = np.clip(np.asarray(pool.fielder_pos)[rows].astype(np.int64), 0, 9)
        live_idx = live_by_pos[pos]
        row_idx = row_emb[rows]
        out = np.ones(len(rows), dtype=np.float32)
        if not ((live_idx >= 0) & (row_idx >= 0)).any():
            return out
        # The fielder engine's per-position score matrix, gathered per
        # position; rows at a position without a matrix or a live key stay
        # neutral. The per-position mean-1 rescale below still applies (a
        # factor must never move balls between positions).
        valid = np.zeros(len(rows), dtype=bool)
        for p, name in FIELD_POSITION_NAMES.items():
            at = pos == p
            if not at.any():
                continue
            pid = defense_map.get(name)
            if not pid:
                continue
            f = self._matrix_gather(
                f"fielder_{name}", f"{int(pid)}:{name}:{int(season)}", row_idx[at]
            )
            if f is None:
                continue
            out[at] = f
            valid |= at & (row_idx >= 0)
        # The factor must not move batted balls BETWEEN positions. Where a
        # ball goes is batted-ball physics (the batter and situation kernels);
        # the fielder factor picks WHICH play at that position, given the live
        # defender. Raw weights break that: a position whose live defender
        # scores well against the pool outweighs one with a poorly scored
        # defender, and the draw moves balls toward well-matched positions.
        # Measured on an earlier fielder kernel, the outfield share of drawn
        # balls rose from 52.7% to 57.4%, which alone inflates hits about 6%
        # (the lane of 2026-09-01, SIM-476). A mean of 1 within each position
        # keeps the within-position discrimination and removes the shift; it
        # also leaves a row without a fielder identity (weight 1.0) neutral.
        for p in np.unique(pos[valid]):
            m = valid & (pos == p)
            mean_w = float(out[m].mean())
            if mean_w > 0.0:
                out[m] = out[m] / np.float32(mean_w)
            else:
                # Every weight at this position is zero (a live defender scored
                # 0 against every row): the factor has no usable discrimination
                # here, so it goes NEUTRAL — never zero, which would starve the
                # position of batted balls entirely.
                out[m] = np.float32(1.0)
        return out

    def _bb_same_hand_mask(self, hand: str, pitcher_throws: str) -> np.ndarray | None:
        """The mask of batted-ball rows whose pitcher threw the same hand as
        ``pitcher_throws``. None when the pool carries no per-row ``p_throws``:
        the caller then leaves the draw unweighted."""
        pool = self.a.bb_pools[hand]
        pt = getattr(pool, "p_throws", None)
        if pt is None:
            return None
        tr = self._bb_throws_r.get(hand)
        if tr is None:
            tr = np.asarray(pt, dtype=object) == "R"
            self._bb_throws_r[hand] = tr
        return tr if pitcher_throws == "R" else ~tr

    def has_transition(self, hand: str) -> bool:
        """True when this hand's batted-ball pool carries the transition
        columns (``r1_dest``, ``dest_ok``, ``is_air``; builder sim510.1 or
        later). Without them the batted-ball draw raises: there is no other
        in-play path."""
        pool = self.a.bb_pools.get(hand)
        return (
            pool is not None
            and getattr(pool, "r1_dest", None) is not None
            and getattr(pool, "dest_ok", None) is not None
            and getattr(pool, "is_air", None) is not None
        )

    def _transition_meta(self, hand: str) -> dict | None:
        """Per-hand one-time precompute: the base-out cell index over the
        consistent transition rows (``dest_ok``, the builder's outs-accounting
        check) and the soft-kernel situation columns.

        The hard filter is the base-out cell alone: 8 runner configurations x
        3 out states = 24 cells, all common (the owner's ruling of 2026-08-19).
        The filter never relaxes; the count stays a soft kernel; an empty cell
        raises as a data defect.
        """
        meta = self._bb_meta_cache.get(hand)
        if meta is not None:
            return meta
        if not self.has_transition(hand):
            return None
        pool = self.a.bb_pools[hand]
        ok = pool.dest_ok.astype(bool)
        outs = pool.sit[:, 2].astype(np.int64)
        rs = pool.sit[:, 3].astype(np.int64)
        cells: dict[tuple[int, int], np.ndarray] = {}
        for rstate in range(8):
            for o in range(3):
                rows = np.nonzero(ok & (rs == rstate) & (outs == o))[0]
                if len(rows):
                    cells[(rstate, o)] = rows
        # An empty cell raises AT DRAW TIME (battedball_new_pa), where the
        # live state names the hole — the defect surfaces on first contact.
        # The soft situation kernel runs over the NON-exact dims only:
        # balls, strikes, inning, score_diff (sit cols 0, 1, 4, 5).
        meta = {"cells": cells, "soft": np.ascontiguousarray(pool.sit[:, [0, 1, 4, 5]])}
        self._bb_meta_cache[hand] = meta
        return meta

    def battedball_new_pa(
        self,
        hand: str,
        batter_key: str,
        state: np.ndarray,
        pitcher_throws: str | None = None,
        bat_home: bool | None = None,
        park_run_factor: float | None = None,
        defense_map: dict[str, int] | None = None,
        live_season: int | None = None,
        pitch_geom: np.ndarray | None = None,
        born_bb: dict | None = None,
        venue_id: int | None = None,
    ) -> None:
        """Assemble the batted-ball weight CDF for the plate appearance.

        The filters, in order:

        * The exact base-out cell, always. The drawn row must be legal in the
          live state; that is what makes "the drawn row is the play" safe. A
          bundle without the transition columns raises.
        * The born ball's class (``born_bb``, the result row's own batted ball
          from :meth:`last_born_batted_ball`), with :attr:`bb_class_filter` on.
          An empty class falls back to the cell.
        * The fence stage (:attr:`fence_stage`, ``venue_id`` the live park):
          the born ball's carry against that park's fence at its direction
          decides home run, no home run or the band (:meth:`fence_decision`).
          ``live_season`` picks the park's fence group.
        * The wall-margin band (:attr:`bb_margin_band` > 0): a wall-zone air
          ball the fence did not call over draws only rows whose margin to
          their own wall is within the band of the born ball's margin to the
          live wall (:meth:`_bb_margin_stage`).

        With :attr:`carry_offset` on and a document that carries
        ``carry_offset_ft``, the born ball's distance is first re-read in the
        live park's air (:meth:`carry_of`); the class filter, the fence, the
        band and the born kernel all read that one copy.

        The weights: the batter factor (:meth:`_bb_batter_factor`), a Gaussian
        situation kernel over the soft columns (balls, strikes, inning, score
        margin) and recency, the as-of cutoff applied. Each gated extra runs
        only when its argument is given, its switch is on and the pool carries
        its column; otherwise the draw is unchanged:

        * ``pitcher_throws``: an opposite-hand row times
          :attr:`platoon_off_weight`.
        * ``bat_home``: a row from the other batting side times
          :attr:`home_off_weight`.
        * ``park_run_factor``: a Gaussian on the park-factor difference
          (:attr:`park_sigma`), only for a wall-zone ball when
          :attr:`park_wall_zone_only` is on.
        * ``defense_map`` (position name -> live defender id): the live
          defender's score against the row's fielder (:meth:`_f_live_fielder`).
        * ``pitch_geom`` (the drawn pitch's geometry, :meth:`last_pitch_geom`):
          a Gaussian on the distance to the row's own pitch
          (:attr:`bb_pitch_sigma`), so the pitch and the contact agree.
        * ``born_bb``: a Gaussian on the distance to the born ball
          (:attr:`bb_born_sigma`) on the ball's class ruler, divided by each
          row's local density (:attr:`bb_born_density_power`): the ball born in
          the pitch-result draw is the ball that gets fielded."""
        self._bb_hand = hand
        pool = self.a.bb_pools[hand]
        sv = np.asarray(state, dtype=np.float32)
        meta = self._transition_meta(hand)
        if meta is None:
            raise RuntimeError(
                f"SIM-486: the {hand}-hand batted-ball pool carries no transition "
                "columns (r1_dest / dest_ok / is_air) — a pre-sim510.1 bundle. Rebuild "
                "the engine artifacts; there is no legacy soft-draw path."
            )
        # --- the hard base-out cell ---------------------------------------
        rstate = int(sv[3]) & 0b111
        o = min(max(int(sv[2]), 0), 2)
        rows = meta["cells"].get((rstate, o))
        if rows is None:
            raise RuntimeError(
                f"SIM-511: base-out cell (runners_state={rstate}, outs={o}) is "
                f"EMPTY in the {hand}-hand batted-ball pool — a data defect. "
                "The base-out filter is essential and never widens (owner "
                "ruling 2026-08-19); rebuild the pool and investigate."
            )
        # --- the born ball's carry in the LIVE park's air -------------------
        # One working copy carries the live-air carry as its distance. Its
        # venue is the live park, so a second ``carry_of`` on it shifts by
        # exactly 0. The class filter, the fence stage, the margin band and the
        # kernel all read the copy.
        born = self._born_in_live_air(born_bb, venue_id)
        self._fence_last_dec = None
        # --- the batted-ball class, the second hard filter ------------------
        if born is not None and self.bb_class_filter:
            rows = self._bb_class_rows(hand, meta, (rstate, o), rows, born.get("cls"))
        # --- the fence stage ------------------------------------------------
        if born is not None and self.fence_stage:
            rows = self._fence_rows(hand, meta, (rstate, o), rows, born, venue_id, live_season)
        # --- the wall-margin band -------------------------------------------
        # A banded set is one subset per born margin. The density cache keys
        # a set by its ends and size, which names only the nested sets of the
        # cell, the class and the fence; a banded set skips the cache.
        banded = False
        if born is not None and self.bb_margin_band > 0.0:
            unbanded = rows
            rows = self._bb_margin_stage(hand, rows, born, venue_id, live_season)
            banded = rows is not unbanded
        f_bat = self._bb_batter_factor(hand, batter_key, rows)
        diff = meta["soft"][rows] - sv[[0, 1, 4, 5]]
        d2 = np.einsum("ij,ij->i", diff, diff)
        f_sit = np.exp(-d2 / (2.0 * self.sit_sigma**2 * diff.shape[1])).astype(np.float32)
        w = self._apply_asof(f_bat * f_sit * pool.recency[rows], pool, rows)
        if pitcher_throws and self.platoon_off_weight != 1.0:
            same = self._bb_same_hand_mask(hand, pitcher_throws)
            if same is not None:
                w = w * np.where(same[rows], np.float32(1.0), np.float32(self.platoon_off_weight))
        if bat_home is not None and self.home_off_weight != 1.0:
            bh = getattr(pool, "bat_home", None)
            if bh is not None:
                match = (bh[rows] > 0) == bool(bat_home)
                w = w * np.where(match, np.float32(1.0), np.float32(self.home_off_weight))
        if (
            park_run_factor is not None
            and self.park_sigma > 0.0
            # The park matters only to a ball that can reach its wall, when
            # the zone rule is on and the ball is known.
            and (born is None or not self.park_wall_zone_only or self.in_wall_zone(born))
        ):
            pf = self._bb_park_factors(hand)
            if pf is not None:
                d = pf[rows] - np.float32(park_run_factor)
                w = w * np.exp(-(d * d) / (2.0 * self.park_sigma**2)).astype(np.float32)
        if defense_map and self._fielder_matrices_on():
            ff = self._f_live_fielder(hand, rows, defense_map, int(live_season or 0))
            if ff is not None:
                w = w * ff
        if pitch_geom is not None and self.bb_pitch_sigma > 0.0:
            fpg = self._f_pitch_similarity(hand, rows, pitch_geom)
            if fpg is not None:
                w = w * fpg
        if born is not None and self.bb_born_sigma > 0.0:
            fbb = self._f_born_similarity(hand, rows, born)
            if fbb is not None:
                w = w * fbb
                if self.bb_born_density_power != 0.0:
                    w = w * self._born_inv_density(
                        hand, meta, rows, born.get("cls"), cache=not banded
                    )
        cdf = np.cumsum(w, dtype=np.float64)
        if not (cdf[-1] > 0.0) or not np.isfinite(cdf[-1]):
            # Every weight underflowed (a narrow candidate set under tight
            # kernels): keep the filtered rows, drop the preference.
            self.bb_zero_weight_count += 1
            cdf = np.cumsum(np.ones(len(rows), dtype=np.float64))
        self._bb_rows = rows
        self._bb_cdf = cdf

    # ---- the class filter --------------------------------------------------
    def _bb_class_rows(
        self, hand: str, meta: dict, cell: tuple[int, int], rows: np.ndarray, cls: int | None
    ) -> np.ndarray:
        """The cell's rows of the born ball's class (cached per cell and
        class); the whole cell when the class is unknown, the pool carries
        no class, or the class is empty in this cell (counted)."""
        bc = getattr(self.a.bb_pools[hand], "bb_class", None)
        if bc is None or cls is None or int(cls) <= 0:
            return rows
        cache = meta.setdefault("class_cells", {})
        key = (cell, int(cls))
        sub = cache.get(key)
        if sub is None:
            sub = rows[bc[rows] == int(cls)]
            cache[key] = sub
        if sub.size == 0:
            self.bb_class_counts[1] += 1
            return rows
        self.bb_class_counts[0] += 1
        return sub

    # ---- the born-ball and pitch-similarity kernels -----------------------
    def _bb_born_features(self, hand: str) -> np.ndarray:
        """The batted-ball pool's (exit velocity, launch angle, spray[,
        distance]) matrix — distance only when the pool carries it."""
        x = self._bb_born_x.get(hand)
        if x is None:
            pool = self.a.bb_pools[hand]
            if pool.hit_dist is not None:
                x = np.column_stack([pool.geom[:, :3], pool.hit_dist]).astype(np.float32)
            else:
                x = np.ascontiguousarray(pool.geom[:, :3], dtype=np.float32)
            self._bb_born_x[hand] = x
        return x

    def _bb_born_z_stats(
        self, hand: str, cls: int | None = None
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The born kernel's ruler: (mean, std, complete-row mask) of the
        pool's (exit velocity, launch angle, spray[, distance]). With ``cls``
        given and the pool carrying the class, the mean and spread come from
        the pool's complete rows of that class: fly balls are measured against
        fly balls. The pool-wide statistics apply when the ball has no class,
        the pool no class column, or the class fewer than two complete rows.
        The mask is completeness alone (finite, exit velocity above 0, a
        distance above 0 when the pool carries one), shared by every class.
        Cached per (hand, class)."""
        key = (hand, int(cls) if cls is not None and int(cls) > 0 else None)
        cached = self._bb_born_stats.get(key)
        if cached is not None:
            return cached
        x = self._bb_born_features(hand)
        valid = np.isfinite(x).all(axis=1) & (x[:, 0] > 0.0)
        if x.shape[1] == 4:
            valid &= x[:, 3] > 0.0
        sel = valid
        if key[1] is not None:
            bc = getattr(self.a.bb_pools[hand], "bb_class", None)
            if bc is None:
                stats = self._bb_born_z_stats(hand, None)
                self._bb_born_stats[key] = stats
                return stats
            sel = valid & (np.asarray(bc) == key[1])
            if int(np.count_nonzero(sel)) < 2:
                stats = self._bb_born_z_stats(hand, None)
                self._bb_born_stats[key] = stats
                return stats
        if sel.any():
            mean = x[sel].mean(axis=0).astype(np.float32)
            std = x[sel].std(axis=0).astype(np.float32)
        else:
            mean = np.zeros(x.shape[1], dtype=np.float32)
            std = np.ones(x.shape[1], dtype=np.float32)
        std = np.where(std > 1e-6, std, np.float32(1.0)).astype(np.float32)
        stats = (mean, std, valid)
        self._bb_born_stats[key] = stats
        return stats

    def _born_scale(self, n_features: int) -> float:
        """The born kernel's exponent divisor: 2 sigma^2 x the feature count,
        or 2 sigma^2 with :attr:`bb_born_per_feature` on."""
        n = 1 if self.bb_born_per_feature else int(n_features)
        return 2.0 * float(self.bb_born_sigma) ** 2 * n

    #: Reference rows per candidate set for the born kernel's density estimate.
    _BORN_DENSITY_REFS = 256

    def _born_inv_density(
        self,
        hand: str,
        meta: dict,
        rows: np.ndarray,
        cls: int | None = None,
        cache: bool = True,
    ) -> np.ndarray:
        """The inverse local density of every candidate row under the born
        kernel — each row's mean kernel value against a fixed random subset of
        the candidate rows (cached per candidate set, bandwidth and power; the
        subset comes from a generator seeded by the set, so the sampler's own
        stream is untouched), floored at 5% of the median, raised to
        ``bb_born_density_power`` and normalized to a mean of 1; a row with
        incomplete features is exactly neutral. The candidate set is keyed by
        its first and last row and its size, which names the nested sets of
        the cell, the class filter and the fence stage. A margin-banded set is
        one subset per born margin, so two banded sets can share that key and
        differ inside: the caller passes ``cache=False`` for a banded set, and
        the estimate then neither reads nor writes the cache. The key also
        carries the born ball's class (the ruler) and the per-feature flag;
        the estimate runs under the same ruler and exponent as
        :meth:`_f_born_similarity`."""
        store = meta.setdefault("born_density", {})
        cls_key = int(cls) if cls is not None and int(cls) > 0 else None
        key = (
            int(rows[0]) if rows.size else -1,
            int(rows[-1]) if rows.size else -1,
            int(rows.size),
            float(self.bb_born_sigma),
            float(self.bb_born_density_power),
            cls_key,
            bool(self.bb_born_per_feature),
        )
        hit = store.get(key) if cache else None
        if hit is not None:
            return hit
        mean, std, valid_all = self._bb_born_z_stats(hand, cls_key)
        x = self._bb_born_features(hand)
        valid = valid_all[rows]
        out = np.ones(len(rows), dtype=np.float32)
        vr = rows[valid]
        if vr.size:
            z = (x[vr] - mean) / std
            m = int(min(self._BORN_DENSITY_REFS, vr.size))
            if m < vr.size:
                seed = abs(hash(key[:3])) % (2**32)
                ref = z[np.random.default_rng(seed).choice(vr.size, size=m, replace=False)]
            else:
                ref = z
            scale = self._born_scale(z.shape[1])
            ref_sq = np.einsum("ij,ij->i", ref, ref)
            dens = np.empty(vr.size, dtype=np.float64)
            for start in range(0, vr.size, 8192):
                zb = z[start : start + 8192]
                d2 = np.einsum("ij,ij->i", zb, zb)[:, None] + ref_sq[None, :] - 2.0 * (zb @ ref.T)
                dens[start : start + 8192] = np.exp(-np.maximum(d2, 0.0) / scale).mean(axis=1)
            floor = 0.05 * float(np.median(dens))
            inv = np.power(np.maximum(dens, max(floor, 1e-30)), -float(self.bb_born_density_power))
            inv = inv / inv.mean()
            out[valid] = inv.astype(np.float32)
        if cache:
            store[key] = out
        return out

    def _f_born_similarity(self, hand: str, rows: np.ndarray, born: dict) -> np.ndarray | None:
        """The batted-ball similarity factor over the cell ``rows`` against the
        born ball: a Gaussian on the z-scored feature distance, normalized to
        a mean of 1 over the rows with complete data (an incomplete row is
        exactly neutral). None when the born ball is incomplete. The ruler is
        the born ball's class's (``born["cls"]``); the distance is the born
        ball's ``dist`` (its live-air carry when the offset is on)."""
        mean, std, valid_all = self._bb_born_z_stats(hand, born.get("cls"))
        x = self._bb_born_features(hand)
        live_vals = [born.get("ev"), born.get("la"), born.get("spray")]
        if x.shape[1] == 4:
            live_vals.append(born.get("dist"))
        if any(v is None for v in live_vals):
            return None
        live_arr = np.asarray(live_vals, dtype=np.float32)
        if not bool(np.isfinite(live_arr).all()) or not (float(live_arr[0]) > 0.0):
            return None
        live = (live_arr - mean) / std
        valid = valid_all[rows]
        out = np.ones(len(rows), dtype=np.float32)
        if valid.any():
            diff = (x[rows[valid]] - mean) / std - live
            d2 = np.einsum("ij,ij->i", diff, diff)
            f = np.exp(-d2 / self._born_scale(diff.shape[1])).astype(np.float32)
            mean_w = float(f.mean())
            out[valid] = f / np.float32(mean_w) if mean_w > 0.0 else np.float32(1.0)
        return out

    def _bb_pgeom_z_stats(self, hand: str) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        """Per-column mean and std of the batted-ball pool's producing-pitch
        geometry over its all-finite rows, plus that row mask. Cached per hand;
        None when the pool carries no ``pgeom``."""
        cached = self._bb_pgeom_stats.get(hand)
        if cached is not None:
            return cached
        pg = getattr(self.a.bb_pools[hand], "pgeom", None)
        if pg is None:
            return None
        valid = np.isfinite(pg).all(axis=1)
        if valid.any():
            mean = pg[valid].mean(axis=0).astype(np.float32)
            std = pg[valid].std(axis=0).astype(np.float32)
        else:
            mean = np.zeros(pg.shape[1], dtype=np.float32)
            std = np.ones(pg.shape[1], dtype=np.float32)
        std = np.where(std > 1e-6, std, np.float32(1.0)).astype(np.float32)
        stats = (mean, std, valid)
        self._bb_pgeom_stats[hand] = stats
        return stats

    def _f_pitch_similarity(
        self, hand: str, rows: np.ndarray, pitch_geom: np.ndarray
    ) -> np.ndarray | None:
        """The per-row pitch-similarity factor over the cell ``rows``: a
        Gaussian on the z-scored 10-dimension distance between
        the drawn pitch and each row's producing pitch, NORMALIZED to a mean
        of 1 over the rows with complete geometry; a row missing any value is
        exactly neutral. None when the pool carries no ``pgeom``."""
        stats = self._bb_pgeom_z_stats(hand)
        if stats is None:
            return None
        mean, std, valid_all = stats
        pg = self.a.bb_pools[hand].pgeom
        assert pg is not None
        live = (np.asarray(pitch_geom, dtype=np.float32) - mean) / std
        valid = valid_all[rows]
        out = np.ones(len(rows), dtype=np.float32)
        if valid.any():
            z = (pg[rows[valid]] - mean) / std
            diff = z - live
            d2 = np.einsum("ij,ij->i", diff, diff)
            f = np.exp(-d2 / (2.0 * self.bb_pitch_sigma**2 * diff.shape[1])).astype(np.float32)
            mean_w = float(f.mean())
            out[valid] = f / np.float32(mean_w) if mean_w > 0.0 else np.float32(1.0)
        return out

    def battedball_draw(self) -> tuple[str, int, int, float]:
        """Draw one batted ball -> (event, result_hits, result_outs, launch_angle).

        The drawn index maps through the plate appearance's candidate rows;
        :meth:`last_transition` reads the row's transition. Before any
        ``battedball_new_pa`` it returns a plain field out.
        """
        if self._bb_hand is None or self._bb_cdf is None or self._bb_cdf[-1] <= 0:
            self._bb_last_i = None
            return ("field_out", 0, 1, 0.0)
        pool = self.a.bb_pools[self._bb_hand]
        i = int(np.searchsorted(self._bb_cdf, self.rng.random() * self._bb_cdf[-1]))
        if self._bb_rows is not None:
            i = int(self._bb_rows[min(i, len(self._bb_rows) - 1)])
        else:
            i = min(i, pool.n - 1)
        self._bb_last_i = i  # the transition and fielder readers read this row
        return (
            str(pool.event[i]),
            int(pool.result_hits[i]),
            int(pool.result_outs[i]),
            float(pool.geom[i, 1]),
        )

    def last_transition(self) -> dict | None:
        """The drawn row's full transition, or None before any draw.

        Keys: ``r1``/``r2``/``r3`` — the destination of the pre-pitch runner
        on that base (-1 = no runner; 4 = scored; 3/2/1 = the post base;
        0 = retired); ``batter`` — the batter-runner's destination (0 = out);
        ``adv1``/``adv2``/``adv3`` — thrown-out-advancing flags (a
        discretionary out, never a force or a doubled-off runner);
        ``is_air`` — a caught-ball row (the tag-up shape); ``ev``/``spray``/
        ``dist`` — the throw geometry for the advancement draws' kernel.
        """
        i = self._bb_last_i
        if i is None or self._bb_hand is None or not self.has_transition(self._bb_hand):
            return None
        pool = self.a.bb_pools[self._bb_hand]
        if pool.r1_adv_out is None or pool.spray_raw is None or pool.hit_dist is None:
            return None
        return {
            "r1": int(pool.r1_dest[i]),
            "r2": int(pool.r2_dest[i]),
            "r3": int(pool.r3_dest[i]),
            "batter": int(pool.batter_dest[i]),
            "adv1": bool(pool.r1_adv_out[i]),
            "adv2": bool(pool.r2_adv_out[i]),
            "adv3": bool(pool.r3_adv_out[i]),
            "is_air": bool(pool.is_air[i]),
            "ev": float(pool.geom[i, 0]),
            "spray": float(pool.spray_raw[i]),
            "dist": float(pool.hit_dist[i]),
        }

    def last_battedball_fielder(self) -> tuple[int, int, int] | None:
        """``(fielded_by_position, fielder_player_id, season)`` of the row the
        last :meth:`battedball_draw` returned, or None when the pool lacks the
        fielder columns or no draw has happened. ``season`` is the pool row's
        own season."""
        i = self._bb_last_i
        if i is None or self._bb_hand is None:
            return None
        pool = self.a.bb_pools[self._bb_hand]
        pos, fid = getattr(pool, "fielder_pos", None), getattr(pool, "fielder_id", None)
        if pos is None or fid is None:
            return None
        return (int(pos[i]), int(fid[i]), int(pool.season[i]))

    def has_battedball(self) -> bool:
        """True when the bundle carries the batted-ball pools."""
        return bool(self.a.bb_pools)

    # ===================================================================
    # The advancement draws: the five discretionary extra-base
    # decisions.
    # ===================================================================

    def has_advancement(self) -> bool:
        """True when the bundle carries the advancement pools."""
        return bool(self.a.adv_pools)

    def _adv_meta(self, key: str) -> dict | None:
        """One decision's precompute: the z-scored throw-geometry matrix and
        each row's runner and fielder embedding rows. Cached per decision."""
        meta = self._adv_meta_cache.get(key)
        if meta is not None:
            return meta
        pool = self.a.adv_pools.get(key)
        if pool is None or pool.n == 0:
            return None
        feat = pool.feat.astype(np.float32)
        mean = feat.mean(axis=0)
        std = feat.std(axis=0)
        std[std < 1e-6] = 1.0
        zfeat = (feat - mean) / std

        runner_rows = None
        bemb = self.a.actor_emb.get("baserunner")
        if bemb is not None:
            kidx = bemb["key_index"]
            runner_rows = np.fromiter(
                (
                    kidx.get(f"{int(r)}:{int(s)}", -1)
                    for r, s in zip(pool.runner_id, pool.season, strict=False)
                ),
                dtype=np.int64,
                count=pool.n,
            )
        fielder_rows = None
        femb = self.a.actor_emb.get("fielder")
        if femb is not None:
            kidx = femb["key_index"]
            fielder_rows = np.fromiter(
                (
                    kidx.get(f"{int(f)}:{FIELD_POSITION_NAMES.get(int(p), '?')}:{int(s)}", -1)
                    for f, p, s in zip(pool.fielder_id, pool.fielder_pos, pool.season, strict=False)
                ),
                dtype=np.int64,
                count=pool.n,
            )
        meta = {
            "zfeat": zfeat,
            "mean": mean,
            "std": std,
            "rows": np.arange(pool.n, dtype=np.int64),
            "runner_rows": runner_rows,
            "fielder_rows": fielder_rows,
        }
        self._adv_meta_cache[key] = meta
        return meta

    def advancement_draw(
        self,
        scenario: int,
        from_base: int,
        target_base: int,
        runner_key: str,
        fielder_key: str | None,
        *,
        outs: int,
        exit_velo: float,
        launch_angle: float,
        spray_angle: float,
        hit_distance: float,
    ) -> tuple[bool, bool, bool] | None:
        """Draw one advancement-opportunity row -> (attempted, safe,
        error_extra), or None when the bundle has no pool for the decision
        (the caller then stages no extra base).

        The hard filter is the decision itself: (scenario, from base, target
        base) is its own pool. The weights are recency, a Gaussian over the
        z-scored throw geometry (exit velocity, launch angle, spray, distance,
        outs), the runner's score (his legs and his decisions) and the live
        fielder's score against each row's fielder. A strong arm deters the
        send, because rows against similar arms carry fewer attempts. The
        drawn row answers the whole question: ``attempted`` whether he goes,
        ``safe`` the throw's outcome, ``error_extra`` the extra base on a bad
        throw.
        """
        key = f"{int(scenario)}_{int(from_base)}_{int(target_base)}"
        pool = self.a.adv_pools.get(key)
        meta = self._adv_meta(key)
        if pool is None or meta is None:
            return None
        w = pool.recency.astype(np.float32).copy()
        live = (
            np.asarray([exit_velo, launch_angle, spray_angle, hit_distance, outs], dtype=np.float32)
            - meta["mean"]
        ) / meta["std"]
        diff = meta["zfeat"] - live
        d2 = np.einsum("ij,ij->i", diff, diff)
        w *= np.exp(-d2 / (2.0 * self.adv_feat_sigma**2 * diff.shape[1])).astype(np.float32)
        f = self._actor_factor("runner_adv", runner_key, meta["runner_rows"], meta["rows"])
        if f is not None:
            w *= f
        if fielder_key:
            # The live fielder key is "id:POS:season"; the fielder matrices are
            # per position, so the matrix name follows the key's position.
            parts = fielder_key.split(":")
            f = self._actor_factor(
                f"fielder_{parts[1]}" if len(parts) == 3 else None,
                fielder_key,
                meta["fielder_rows"],
                meta["rows"],
            )
            if f is not None:
                w *= f
        w = self._apply_asof(w, pool)
        total = float(w.sum())
        if not np.isfinite(total) or total <= 0.0:
            return None
        cdf = np.cumsum(w, dtype=np.float64)
        i = min(int(np.searchsorted(cdf, self.rng.random() * cdf[-1])), pool.n - 1)
        return (bool(pool.attempted[i]), bool(pool.safe[i]), bool(pool.error_extra[i]))
