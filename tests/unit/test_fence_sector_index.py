"""The sampler's one sector helper equals the two copies it replaced.

``FullPoolSampler._sector_index`` reads the sector of a field-side spray angle on
the geometry document's grid. The fence stage (``fence_at``) read it for one
angle, and the wall-margin band (``_bb_margins``) for every pool row, each with
its own copy of the formula. The test holds the helper to both old copies, on
the default grid and on another grid, for angles inside, on the edges of and
outside the grid.
"""

from __future__ import annotations

import numpy as np
import pytest

from simulation.draws.sampler import FullPoolSampler

GRIDS = [
    {},  # the document without the grid keys: the defaults
    {"spray_min": -55.0, "sector_deg": 10, "n_sectors": 11},
    {"spray_min": -45.0, "sector_deg": 7.5, "n_sectors": 12},
]


def _old_scalar(pg: dict, spray: float, n: int) -> int:
    """The fence stage's copy (``fence_at`` before the merge)."""
    s = (float(spray) - float(pg.get("spray_min", -45.0))) / float(pg.get("sector_deg", 10))
    return int(min(max(int(np.floor(s)), 0), n - 1))


def _old_vector(pg: dict, spray: np.ndarray, ok: np.ndarray, n_sec: int) -> np.ndarray:
    """The wall-margin band's copy (``_bb_margins`` before the merge)."""
    s_idx = (spray - float(pg.get("spray_min", -45.0))) / float(pg.get("sector_deg", 10))
    return np.clip(np.floor(np.where(ok, s_idx, 0.0)).astype(np.int64), 0, n_sec - 1)


def _angles() -> np.ndarray:
    rng = np.random.default_rng(7)
    edges = np.arange(-120.0, 121.0, 2.5)  # every sector edge of both grids, and beyond
    return np.concatenate(
        [
            edges,
            np.nextafter(edges, -np.inf),
            np.nextafter(edges, np.inf),
            rng.uniform(-90.0, 90.0, 5000),
            rng.uniform(-90.0, 90.0, 500).astype(np.float32).astype(np.float64),
        ]
    )


@pytest.mark.parametrize("pg", GRIDS)
def test_one_angle_reads_the_sector_the_fence_stage_read(pg):
    n = int(pg.get("n_sectors", 9))
    for spray in _angles():
        assert int(FullPoolSampler._sector_index(pg, np.float64(spray), n)) == _old_scalar(
            pg, spray, n
        )


@pytest.mark.parametrize("pg", GRIDS)
def test_one_float32_angle_reads_the_same_sector(pg):
    n = int(pg.get("n_sectors", 9))
    for spray in _angles()[:200].astype(np.float32):
        assert int(FullPoolSampler._sector_index(pg, np.float64(spray), n)) == _old_scalar(
            pg, spray, n
        )


@pytest.mark.parametrize("pg", GRIDS)
def test_every_pool_row_reads_the_sector_the_margin_band_read(pg):
    n_sec = int(pg.get("n_sectors", 9))
    spray = _angles()
    spray[::17] = np.nan  # rows with no usable spray
    ok = np.isfinite(spray)
    spray_min = float(pg.get("spray_min", -45.0))
    new = FullPoolSampler._sector_index(pg, np.where(ok, spray, spray_min), n_sec)
    old = _old_vector(pg, spray, ok, n_sec)
    assert new.dtype == old.dtype == np.int64
    assert np.array_equal(new, old)
