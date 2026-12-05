"""The fence counters in the harness and the acceptance lane's JSON record.

Pure functions, no live data:

* ``scripts/sim_stats.py`` ``_fence_counter_summary`` (the one report line and
  the JSON record) on a six-entry and a five-entry counter array,
  ``_fence_d_read`` (the D thresholds of §7 of the fence certification plan,
  SIM-478), and ``_margin_counter_summary`` (the wall-margin band's line and
  record, the plan's §12.7).
* ``tests/acceptance/conftest.py`` ``_lane_json`` on a hand-made
  ``AcceptanceRun`` (the keys the certification script reads).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.script_loader import load_script

sim_stats = load_script("sim_stats")


# ---------------------------------------------------------------------------
# sim_stats: the fence counter line and the D read
# ---------------------------------------------------------------------------


class TestFenceCounterSummary:
    def test_six_entries_count_air_balls_without_the_ground_balls(self) -> None:
        # over 90, short 1200 (of which 500 ground balls / popups), band 0,
        # passed 1, no rows 2, not an air ball 500 -> air = 90 + 700 + 0 + 1.
        text, rec = sim_stats._fence_counter_summary([90, 1200, 0, 1, 2, 500])
        assert rec["fence_counts"] == [90, 1200, 0, 1, 2, 500]
        assert rec["fence_air_balls"] == 791
        assert rec["fence_over_share"] == pytest.approx(90 / 791)
        assert rec["fence_passed_share"] == pytest.approx(1 / 791)
        assert rec["fence_no_rows_share"] == pytest.approx(2 / 791)
        assert text.startswith("fence stage: over 90 (11.4% of air balls)")
        assert "· short 1200 · band 0 · passed 1 (0.13%)" in text
        assert "· no matching rows 2 (0.25%)" in text
        assert text.endswith("· not an air ball 500")

    def test_five_entries_do_not_crash_and_say_so(self) -> None:
        text, rec = sim_stats._fence_counter_summary([9, 91, 0, 0, 0])
        assert rec["fence_counts"] == [9, 91, 0, 0, 0]
        assert rec["fence_air_balls"] == 100
        assert rec["fence_over_share"] == pytest.approx(0.09)
        assert "five-entry sampler" in text
        assert "not an air ball n/a" in text

    def test_empty_or_missing_counters_read_no_air_balls(self) -> None:
        for counts in (None, [], [0, 0, 0, 0, 0, 0]):
            text, rec = sim_stats._fence_counter_summary(counts)
            assert rec["fence_air_balls"] == 0
            assert rec["fence_over_share"] is None
            assert "n/a" in text
            d_text, ok = sim_stats._fence_d_read(rec)
            assert not ok
            assert d_text.endswith("FAIL")

    def test_numpy_counters_are_accepted(self) -> None:
        np = pytest.importorskip("numpy")
        _, rec = sim_stats._fence_counter_summary(np.array([9, 91, 0, 0, 0, 0], dtype=np.int64))
        assert rec["fence_counts"] == [9, 91, 0, 0, 0, 0]
        assert json.dumps(rec)  # plain ints, so the record serialises


class TestMarginCounterSummary:
    def test_the_line_and_the_record_with_the_air_count(self) -> None:
        text, rec = sim_stats._margin_counter_summary([250, 30, 611], 791)
        assert (
            text == "wall-margin band: applied 250 (31.6% of air balls) · fallback 30 · skipped 611"
        )
        assert rec == {
            "bb_margin_counts": [250, 30, 611],
            "bb_margin_applied_share": pytest.approx(250 / 791),
        }
        assert json.dumps(rec)

    def test_without_the_air_count_the_share_is_not_claimed(self) -> None:
        text, rec = sim_stats._margin_counter_summary([250, 30, 611])
        assert "(n/a of air balls)" in text
        assert rec["bb_margin_applied_share"] is None
        text, rec = sim_stats._margin_counter_summary([250, 30, 611], 0)
        assert rec["bb_margin_applied_share"] is None

    def test_empty_or_numpy_counters(self) -> None:
        text, rec = sim_stats._margin_counter_summary(None, 100)
        assert rec["bb_margin_counts"] == [] and rec["bb_margin_applied_share"] == 0.0
        assert text == "wall-margin band: applied 0 (0.0% of air balls) · fallback 0 · skipped 0"
        np = pytest.importorskip("numpy")
        _, rec = sim_stats._margin_counter_summary(np.array([5, 1, 2], dtype=np.int64), 10)
        assert rec["bb_margin_counts"] == [5, 1, 2]
        assert rec["bb_margin_applied_share"] == pytest.approx(0.5)
        assert json.dumps(rec)

    def test_the_realism_flags_name_the_three_amendment_flags(self) -> None:
        for name in ("SIM_CARRY_OFFSET", "SIM_BB_BORN_PER_FEATURE", "SIM_BB_MARGIN_BAND"):
            assert name in sim_stats._REALISM_FLAGS


class TestFenceDRead:
    def test_inside_every_threshold_passes(self) -> None:
        _, rec = sim_stats._fence_counter_summary([90, 910, 0, 0, 0, 0])
        text, ok = sim_stats._fence_d_read(rec)
        assert ok
        assert text == (
            "D: passed 0.00% (<= 0.1%), no rows 0.00% (<= 0.5%), over share 9.0% (9 ± 1%) — PASS"
        )

    @pytest.mark.parametrize(
        "counts",
        [
            [90, 908, 0, 2, 0, 0],  # passed 0.2% > 0.1%
            [90, 910, 0, 0, 6, 0],  # no rows 0.6% > 0.5%
            [110, 890, 0, 0, 0, 0],  # over 11% outside 9 ± 1
            [70, 930, 0, 0, 0, 0],  # over 7% outside 9 ± 1
        ],
    )
    def test_one_threshold_outside_fails(self, counts: list[int]) -> None:
        _, rec = sim_stats._fence_counter_summary(counts)
        text, ok = sim_stats._fence_d_read(rec)
        assert not ok
        assert text.endswith("FAIL")


# ---------------------------------------------------------------------------
# the acceptance lane's JSON record
# ---------------------------------------------------------------------------


def test_lane_json_carries_the_keys_the_check_reads() -> None:
    from tests.acceptance.conftest import AcceptanceRun, _lane_json

    run = AcceptanceRun(n_games=2, n_iters=3, elapsed_s=12.5)
    run.per_game = [
        {
            "game_pk": 776151,
            "venue_id": 3,
            "season": 2025,
            "iters": 3,
            "HR": 7,
            "H": 51,
            "R": 27,
            "BIP": 160,
            "PA": 230,
        },
        {
            "game_pk": 776142,
            "venue_id": 17,
            "season": 2025,
            "iters": 3,
            "HR": 5,
            "H": 48,
            "R": 22,
            "BIP": 155,
            "PA": 225,
        },
    ]
    run.pool_counts = {"PA": 455, "BIP": 315}
    run.fence_counts = [30, 400, 0, 0, 1, 180]
    run.bb_margin_counts = [120, 9, 481]
    run.cell_index = {"enabled": True, "min_cell": 20}
    run.park_factors = {776151: 0.9937, 776142: 0.9922}
    doc = _lane_json(run, {"SIM_FENCE_STAGE": "1"})
    assert set(doc) == {
        "n_games",
        "n_iters",
        "elapsed_s",
        "flags",
        "per_game",
        "pool_counts",
        "fence_counts",
        "bb_margin_counts",
        "cell_index",
        "park_factors",
    }
    assert doc["n_games"] == 2 and doc["n_iters"] == 3
    assert doc["flags"] == {"SIM_FENCE_STAGE": "1"}
    assert doc["per_game"][0]["venue_id"] == 3
    assert set(doc["per_game"][1]) == {
        "game_pk",
        "venue_id",
        "season",
        "iters",
        "HR",
        "H",
        "R",
        "BIP",
        "PA",
    }
    assert doc["fence_counts"] == [30, 400, 0, 0, 1, 180]
    assert doc["bb_margin_counts"] == [120, 9, 481]
    assert doc["park_factors"] == {"776151": 0.9937, "776142": 0.9922}
    json.dumps(doc)  # every value is JSON-native
    # A run on a sampler without the band's counters writes an empty list.
    run.bb_margin_counts = []
    assert _lane_json(run, {})["bb_margin_counts"] == []


def test_the_lane_flag_table_carries_the_three_amendment_flags() -> None:
    """The lane grades production: the carry offset, the exponent per feature
    and the wall-margin band at their production values, each with a
    SIM523_LANE_ twin for the other arm; the compose file must agree (the
    parity test in ``tests/acceptance``)."""
    from tests.acceptance.conftest import PRODUCTION_FLAGS

    assert PRODUCTION_FLAGS["SIM_CARRY_OFFSET"] == "1"
    assert PRODUCTION_FLAGS["SIM_BB_BORN_PER_FEATURE"] == "1"
    assert PRODUCTION_FLAGS["SIM_BB_MARGIN_BAND"] == "15"
    assert PRODUCTION_FLAGS["SIM_BB_MARGIN_MIN_ROWS"] == "20"
    src = (Path(__file__).resolve().parents[1] / "acceptance" / "conftest.py").read_text(
        encoding="utf-8"
    )
    for twin in (
        'os.environ.get("SIM523_LANE_CARRY_OFFSET", "1")',
        'os.environ.get("SIM523_LANE_BORN_PER_FEATURE", "1")',
        'os.environ.get("SIM523_LANE_MARGIN_BAND", "15")',
        'os.environ.get("SIM523_LANE_MARGIN_MIN_ROWS", "20")',
    ):
        assert twin in src
