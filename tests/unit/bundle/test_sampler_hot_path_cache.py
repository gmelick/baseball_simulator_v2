"""tests/unit/bundle/test_sampler_hot_path_cache.py — the sampler's per-PA hot-path cache.

The full-pool per-PA path is the `/simulate` throughput cost. The sampler keeps
the per-hand constants it reads on every plate appearance in its per-hand
precompute (``_pool_meta``). The base-out situation columns are one contiguous
copy (``sit_baseout``): slicing ``pool.sit[:, 2:6]`` over the whole pool on
every PA cost ~0.67 s a game (the profile of the real bundle, SIM-430).

These tests pin the invariants that make the cache SAFE + REAL:
  1. **Behavioral equivalence** — the cache is pure memoization, so the drawn
     outcome sequence is byte-identical across two independent samplers at the
     same seed, and a repeated plate appearance draws the same.
  2. **The cache populates**: the base-out copy is contiguous and equals the
     slice.

Synthetic bundle only (no DuckDB / disk); HandPool / BattedBallPool / EngineArtifacts
constructed exactly as in test_engine_artifacts_shared_memory.
"""

from __future__ import annotations

import numpy as np

from bundle.load_bundle import EngineArtifacts
from bundle.worker_pools import BattedBallPool, HandPool
from simulation.draws.sampler import FullPoolSampler

_BATTERS = ["200:2024", "201:2024", "202:2024", "203:2024"]
_PITCHER = "100:2024"


def _hand_pool(n: int, seed: int) -> HandPool:
    """A HandPool whose sit columns carry real count/base-out structure so the
    count-bucketing + the base-out situation kernel have something to
    discriminate on."""
    rng = np.random.default_rng(seed)
    sit = np.zeros((n, 6), dtype=np.float32)
    sit[:, 0] = np.arange(n) % 4  # balls 0..3
    sit[:, 1] = np.arange(n) % 3  # strikes 0..2
    sit[:, 2] = np.arange(n) % 3  # outs
    sit[:, 3] = np.arange(n) % 2  # runners
    sit[:, 4] = 5.0  # inning
    sit[:, 5] = (np.arange(n) % 5 - 2).astype(np.float32)  # score_diff
    return HandPool(
        geom=rng.standard_normal((n, 10)).astype(np.float32),
        sit=sit,
        pitcher_id=np.full(n, 100, dtype=np.int64),
        batter_id=np.tile([200, 201, 202, 203], n // 4 + 1)[:n].astype(np.int64),
        season=np.full(n, 2024, dtype=np.int64),
        outcome_type=np.asarray(
            [
                ["ball", "called_strike", "swinging_strike", "foul", "in_play"][i % 5]
                for i in range(n)
            ],
            dtype=object,
        ),
        recency=np.full(n, 1.0, dtype=np.float32),
    )


def _bb_pool(n: int, seed: int) -> BattedBallPool:
    rng = np.random.default_rng(seed)
    sit = rng.standard_normal((n, 6)).astype(np.float32)
    # The batted-ball draw hard-filters the live base-out cell, so
    # every row sits in the cell ``_draw_sequence`` plays in (one out, a
    # runner on first) and carries its transition: a single that pushes that
    # runner to second.
    sit[:, 2] = 1.0
    sit[:, 3] = 1.0
    return BattedBallPool(
        geom=rng.standard_normal((n, 3)).astype(np.float32),
        sit=sit,
        batter_id=np.tile([200, 201, 202, 203], n // 4 + 1)[:n].astype(np.int64),
        season=np.full(n, 2024, dtype=np.int64),
        event=np.asarray(["single"] * n, dtype=object),
        result_hits=np.ones(n, dtype=np.int8),
        result_outs=np.zeros(n, dtype=np.int8),
        recency=np.full(n, 1.0, dtype=np.float32),
        r1_dest=np.full(n, 2, dtype=np.int8),
        r2_dest=np.full(n, -1, dtype=np.int8),
        r3_dest=np.full(n, -1, dtype=np.int8),
        batter_dest=np.ones(n, dtype=np.int8),
        dest_ok=np.ones(n, dtype=np.int8),
        r1_adv_out=np.zeros(n, dtype=np.int8),
        r2_adv_out=np.zeros(n, dtype=np.int8),
        r3_adv_out=np.zeros(n, dtype=np.int8),
        is_air=np.zeros(n, dtype=np.int8),
        spray_raw=np.zeros(n, dtype=np.float32),
        hit_dist=np.zeros(n, dtype=np.float32),
    )


def _toy_artifacts() -> EngineArtifacts:
    """A 2-hand bundle with a NON-trivial batter embedding (mean/std) + a
    pitcher-sim entry for the pool's pitcher."""
    rng = np.random.default_rng(7)
    actor_emb = {
        "batter": {
            "keys": np.asarray(_BATTERS, dtype=object),
            "key_index": {k: i for i, k in enumerate(_BATTERS)},
            "vecs": rng.standard_normal((4, 8)).astype(np.float32),
            "mean": rng.standard_normal(8).astype(np.float32),
            "std": (np.abs(rng.standard_normal(8)) + 0.5).astype(np.float32),
        }
    }
    return EngineArtifacts(
        pools={"R": _hand_pool(40, 0), "L": _hand_pool(32, 5)},
        pitcher_sim={_PITCHER: {_PITCHER: 1.0}},
        pitcher_sim_index={_PITCHER: 0},
        actor_emb=actor_emb,
        bb_pools={"R": _bb_pool(28, 1), "L": _bb_pool(24, 2)},
    )


def _draw_sequence(s: FullPoolSampler, seed: int) -> list:
    s.rng = np.random.default_rng(seed)
    out: list = []
    base_out = np.array([1, 1, 5, 0], dtype=np.float32)
    st = np.array([0, 0, 1, 1, 5, 0], dtype=np.float32)
    for _hi in range(4):
        s.new_half_inning("R", _PITCHER)
        for j in range(4):
            s.new_plate_appearance(_BATTERS[j], base_out)
            for b, k in [(0, 0), (1, 0), (2, 1), (3, 2)]:
                out.append(s.draw(b, k))
            s.battedball_new_pa("R", _BATTERS[j], st)
            out.append(s.battedball_draw())
    return out


class TestCachingEquivalence:
    def test_caches_do_not_change_draw_sequence(self):
        # Two independent samplers over the SAME artifacts at the SAME seed must
        # produce the identical draw sequence (the caches are pure memoization).
        art = _toy_artifacts()
        seq_a = _draw_sequence(FullPoolSampler(art, np.random.default_rng(1)), 42)
        seq_b = _draw_sequence(FullPoolSampler(art, np.random.default_rng(1)), 42)
        assert seq_a == seq_b
        assert len(seq_a) == 4 * 4 * 5  # 4 half-innings * 4 PA * (4 pitches + 1 BB)

    def test_repeated_pa_same_batter_is_stable(self):
        # Re-drawing the same (pitcher,batter,state) PA twice at the same rng gives
        # the same draw — the memoized constants must not corrupt across calls.
        art = _toy_artifacts()
        s = FullPoolSampler(art, np.random.default_rng(0))
        s.new_half_inning("R", _PITCHER)
        base_out = np.array([1, 1, 5, 0], dtype=np.float32)
        s.rng = np.random.default_rng(7)
        s.new_plate_appearance("200:2024", base_out)
        d1 = s.draw(1, 1)
        s.rng = np.random.default_rng(7)
        s.new_plate_appearance("200:2024", base_out)
        d2 = s.draw(1, 1)
        assert d1 == d2


class TestCachesPopulate:
    def test_sit_baseout_is_contiguous_and_cached(self):
        art = _toy_artifacts()
        s = FullPoolSampler(art, np.random.default_rng(0))
        meta = s._pool_meta("R")
        sb = meta["sit_baseout"]
        assert sb.shape == (art.pools["R"].n, 4)
        assert sb.flags["C_CONTIGUOUS"]
        # It must equal the original slice exactly (same numbers, just contiguous).
        np.testing.assert_array_equal(sb, art.pools["R"].sit[:, 2:6])
