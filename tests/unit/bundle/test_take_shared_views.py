"""The shared-view rule of the load side: a published view wins, and the disk is read only without one.

The four array readers of ``bundle/take_shared_views.py`` go through one reader,
``take_shared``. Each reader keeps its own fallback: a file, a column, an optional column, or
the recency weight with a missing value read as 1.0.
"""

from __future__ import annotations

import numpy as np
import pytest

from bundle.take_shared_views import (
    game_ymd_column,
    meta_column,
    optional_meta_column,
    recency_column,
    take_shared,
    take_view,
)


class TestTakeShared:
    def test_a_published_view_wins_and_the_fallback_never_runs(self):
        view = np.arange(3)

        def read():
            raise AssertionError("the fallback ran")

        assert take_shared({"k": view}, "k", read) is view

    def test_without_a_view_the_fallback_runs(self):
        assert take_shared({}, "k", lambda: "from disk") == "from disk"

    def test_a_value_that_is_not_an_array_is_not_a_view(self):
        assert take_shared({"k": [1, 2]}, "k", lambda: "from disk") == "from disk"


class TestTheFourReaders:
    def test_take_view_reads_the_file_without_a_view(self, tmp_path):
        path = tmp_path / "a.npy"
        np.save(path, np.array([1.5, 2.5], dtype=np.float32))
        out = take_view({}, "pool.R.geom", str(path))
        assert out.tolist() == [1.5, 2.5]
        view = np.zeros(2)
        assert take_view({"pool.R.geom": view}, "pool.R.geom", str(path)) is view

    def test_take_view_never_opens_the_file_when_a_view_exists(self, tmp_path):
        view = np.zeros(2)
        assert take_view({"k": view}, "k", str(tmp_path / "missing.npy")) is view

    def test_meta_column_fills_a_null_and_casts(self):
        meta = {"season": np.ma.masked_array([2025, 0], mask=[False, True])}
        out = meta_column({}, "pool.R.season", meta, "season", np.int64, fill=-1)
        assert out.dtype == np.int64 and out.tolist() == [2025, -1]

    def test_optional_meta_column_is_none_for_a_missing_column(self):
        assert optional_meta_column({}, "k", {}, "venue_id", np.int64) is None
        view = np.ones(1)
        assert optional_meta_column({"k": view}, "k", {}, "venue_id", np.int64) is view

    def test_recency_column_reads_a_null_or_nan_weight_as_one(self):
        meta = {"recency_weight": np.ma.masked_array([2.0, np.nan, 0.5], mask=[False, False, True])}
        out = recency_column({}, "k", meta)
        assert out.dtype == np.float32
        assert out.tolist() == pytest.approx([2.0, 1.0, 1.0])

    def test_game_ymd_column(self):
        assert game_ymd_column({}) is None
        meta = {"game_ymd": np.ma.masked_array([20260601, 0], mask=[False, True])}
        assert game_ymd_column(meta).tolist() == [20260601, 0]
