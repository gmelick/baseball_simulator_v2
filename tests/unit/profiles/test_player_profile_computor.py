"""
Unit tests for profiles/build_profiles.py
=========================================================

Covers:
  - Module-level constants & dataclass-like config
  - Pure math/physics helpers (_hc_to_feet, _euclidean_hc, _throw_time, _estimate_hang_time,
    _estimate_gb_travel_time, _classify_direction_of)
  - Logistic helpers (_fit_logistic_model, _predict_proba, _quick_auc)
  - GMM fitting helpers (_fit_gmm_for_pitcher, _label_component)
  - build_run_expectancy_matrix with a mocked DuckDB connection
  - The build's connection and run: open_connection, apply_schema,
    delete_seasons, and run() / build_all() with every step on a stubbed
    DuckDB connection. The stub returns empty DataFrames, so each step
    takes its early exit.
  - compute_league_averages() and main()'s league-average pass, with a
    mocked DuckDB connection

All DuckDB / PostgreSQL access is replaced with a MagicMock that simulates
the shapes the production code expects (fetchall / fetchdf returning empty
DataFrames keeps coverage focused on the orchestration paths rather than
brittle data-shape assertions).
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from profiles import build_profiles as ppc
from profiles.build_run_expectancy import RE24_APPROX, build_run_expectancy_matrix
from profiles.clear_seasons import delete_seasons
from profiles.compute_league_averages import compute_league_averages
from profiles.connection import apply_schema, open_connection
from profiles.constants import (  # noqa: E402
    MIN_BATTER_PA,
    MIN_PITCHER_PITCHES,
    PARK_PRIOR_PA,
)
from profiles.field_geometry import (
    AVG_FIELDER_POS,
    AVG_THROW_VELO,
    HC_SCALE,
    _classify_direction_of,
    _estimate_gb_travel_time,
    _estimate_hang_time,
    _euclidean_hc,
    _fit_logistic_model,
    _hc_to_feet,
    _predict_proba,
    _quick_auc,
    _throw_time,
)
from profiles.fit_arsenals import (
    GMM_FEATURE_NAMES,
    GMM_MIN_K,
    _fit_gmm_for_pitcher,
    _label_component,
)
from profiles.fit_play_models import compute_infield_oaa, compute_outfield_catch_probability
from profiles.score_catcher_pitches import compute_catcher_blocking, compute_catcher_framing
from profiles.score_fielder_plays import compute_dp_metrics
from profiles.sql import (  # noqa: E402
    BARREL_MAX_LA,
    BARREL_MIN_LA,
    BARREL_MIN_VELO,
    HARD_HIT_MIN_VELO,
)

# ===========================================================================
# Module constants
# ===========================================================================


class TestModuleConstants:
    def test_gmm_feature_names_match_expected(self):
        assert GMM_FEATURE_NAMES == [
            "velo",
            "ivb",
            "hb",
            "spin_rate",
            "spin_axis",
            "release_x",
            "release_z",
            "release_ext",
        ]

    def test_sample_thresholds_positive(self):
        assert MIN_PITCHER_PITCHES > 0
        assert MIN_BATTER_PA > 0

    def test_park_prior_pa_positive(self):
        assert PARK_PRIOR_PA > 0

    def test_barrel_zone_correct_order(self):
        assert BARREL_MIN_LA < BARREL_MAX_LA
        assert BARREL_MIN_VELO > HARD_HIT_MIN_VELO

    def test_avg_fielder_pos_keys(self):
        for pos in ("SS", "2B", "3B", "1B", "LF", "CF", "RF"):
            assert pos in AVG_FIELDER_POS
            assert "L" in AVG_FIELDER_POS[pos]
            assert "R" in AVG_FIELDER_POS[pos]

    def test_avg_throw_velo_covers_positions(self):
        for pos in ("SS", "2B", "3B", "1B", "LF", "CF", "RF"):
            assert pos in AVG_THROW_VELO
            assert AVG_THROW_VELO[pos] > 0

    def test_re24_approx_basic_ordering(self):
        # No runners, 2 outs should be the lowest expected runs state listed.
        assert RE24_APPROX[(2, 0b000)] < RE24_APPROX[(0, 0b000)]
        assert RE24_APPROX[(0, 0b111)] > RE24_APPROX[(2, 0b001)]


# ===========================================================================
# Geometric / physics helpers
# ===========================================================================


class TestGeometricHelpers:
    def test_hc_to_feet(self):
        assert _hc_to_feet(HC_SCALE) == pytest.approx(1.0)
        assert _hc_to_feet(0) == 0.0

    def test_euclidean_hc(self):
        assert _euclidean_hc(0, 0, 3, 4) == pytest.approx(5.0)
        assert _euclidean_hc(1, 1, 1, 1) == 0.0

    def test_throw_time_positive_velo(self):
        t = _throw_time(distance_ft=100.0, velo_mph=85.0)
        # 85 mph = 124.69 ft/s; 100 / 124.69 ≈ 0.802
        assert t == pytest.approx(100.0 / (85.0 * 1.467), rel=0.01)

    def test_throw_time_zero_velo_returns_sentinel(self):
        assert _throw_time(distance_ft=50.0, velo_mph=0) == 999.0

    def test_throw_time_negative_velo_returns_sentinel(self):
        assert _throw_time(distance_ft=50.0, velo_mph=-5) == 999.0


class TestEstimateHangTime:
    def test_returns_none_for_none_inputs(self):
        assert _estimate_hang_time(None, 30.0) is None
        assert _estimate_hang_time(95.0, None) is None

    def test_returns_none_for_zero_speed(self):
        assert _estimate_hang_time(0, 30.0) is None

    def test_returns_none_for_out_of_range_angle(self):
        assert _estimate_hang_time(95.0, -45) is None
        assert _estimate_hang_time(95.0, 100) is None

    def test_high_angle_pops_up_long_hang(self):
        # A weak popup (high angle, low speed) hangs longer than a line drive
        popup = _estimate_hang_time(80.0, 70.0)
        line_drive = _estimate_hang_time(95.0, 12.0)
        assert popup is not None and line_drive is not None
        assert popup > line_drive

    def test_drag_factor_branches(self):
        """Exercise each drag-factor branch (angle bands)."""
        for la in (5, 15, 30, 55):
            out = _estimate_hang_time(95.0, la)
            assert out is not None
            assert out >= 0.5  # the min-clamp in the function

    def test_hang_time_minimum_clamp(self):
        # Any reasonable input should return at least 0.5 seconds
        out = _estimate_hang_time(95.0, 25.0)
        assert out >= 0.5


class TestEstimateGbTravelTime:
    def test_returns_none_for_none_or_zero_speed(self):
        assert _estimate_gb_travel_time(None, 10, 60) is None
        assert _estimate_gb_travel_time(0, 10, 60) is None

    def test_returns_none_for_zero_distance(self):
        assert _estimate_gb_travel_time(85.0, 10, 0) is None

    def test_realistic_ground_ball_returns_finite(self):
        # A 95-mph ground ball travelling 80 ft to shortstop
        t = _estimate_gb_travel_time(95.0, -5, 80)
        assert t is not None
        assert t > 0

    def test_ball_stops_before_reaching_distance(self):
        # Soft ground ball over a long distance — discriminant could go negative
        out = _estimate_gb_travel_time(20.0, -5, 500.0)
        assert out is None or out > 0  # either stop or valid time

    def test_min_time_clamp(self):
        t = _estimate_gb_travel_time(120.0, -5, 20)
        assert t >= 0.1


# ===========================================================================
# _classify_direction_of
# ===========================================================================


class TestClassifyDirection:
    def test_outfielder_going_back(self):
        # Ball deeper (smaller y) than fielder
        cat, going_back = _classify_direction_of(125, 80, 125, 50, "CF")
        assert going_back is True
        assert cat == "deep"

    def test_outfielder_charging(self):
        # Ball in front of fielder (larger y)
        cat, going_back = _classify_direction_of(125, 80, 125, 100, "CF")
        assert going_back is False
        assert cat == "charging"

    def test_outfielder_glove_side_lf(self):
        cat, _ = _classify_direction_of(80, 115, 90, 116, "LF")
        assert cat in ("glove_side", "arm_side")

    def test_outfielder_glove_side_rf(self):
        cat, _ = _classify_direction_of(170, 115, 160, 116, "RF")
        assert cat in ("glove_side", "arm_side")

    def test_infielder_charging(self):
        cat, going_back = _classify_direction_of(112, 152, 112, 170, "SS")
        assert cat == "charging"
        assert going_back is False

    def test_infielder_going_back(self):
        cat, going_back = _classify_direction_of(112, 152, 112, 130, "SS")
        assert cat == "deep"
        assert going_back is True

    def test_infielder_lateral_ss(self):
        cat, _ = _classify_direction_of(112, 152, 130, 152, "SS")
        assert cat in ("glove_side", "arm_side")

    def test_infielder_lateral_2b(self):
        cat, _ = _classify_direction_of(141, 152, 120, 152, "2B")
        assert cat in ("glove_side", "arm_side")


# ===========================================================================
# _fit_logistic_model / _predict_proba
# ===========================================================================


class TestFitLogisticModel:
    def test_insufficient_sample_returns_none(self):
        rng = np.random.default_rng(0)
        X = rng.normal(size=(50, 2))
        y = np.zeros(50)
        assert _fit_logistic_model(X, y) is None

    def test_all_one_class_returns_none(self):
        # 200 samples but all positive — y.sum() == 200, (1-y).sum() == 0
        X = np.random.default_rng(1).normal(size=(200, 2))
        y = np.ones(200)
        assert _fit_logistic_model(X, y) is None

    def test_fits_balanced_data(self):
        rng = np.random.default_rng(42)
        X = rng.normal(size=(500, 2))
        y = (X[:, 0] + X[:, 1] > 0).astype(int)
        model = _fit_logistic_model(X, y)
        assert model is not None
        # Has the attached scaler attribute
        assert hasattr(model, "_scaler")

    def test_predict_proba_uses_stored_scaler(self):
        rng = np.random.default_rng(42)
        X = rng.normal(size=(500, 2))
        y = (X[:, 0] + X[:, 1] > 0).astype(int)
        model = _fit_logistic_model(X, y)
        assert model is not None
        probs = _predict_proba(model, X)
        assert probs.shape == (500,)
        # Probabilities are in (0, 1)
        assert np.all((probs >= 0) & (probs <= 1))


class TestQuickAuc:
    def test_perfect_separation(self):
        y_true = np.array([0, 0, 1, 1])
        y_score = np.array([0.1, 0.2, 0.8, 0.9])
        auc = _quick_auc(y_true, y_score)
        assert auc == pytest.approx(1.0)

    def test_random_around_half(self):
        rng = np.random.default_rng(0)
        y_true = rng.integers(0, 2, size=100)
        y_score = rng.uniform(size=100)
        auc = _quick_auc(y_true, y_score)
        # AUC for random scores should be near 0.5
        assert 0.3 < auc < 0.7


# ===========================================================================
# _fit_gmm_for_pitcher
# ===========================================================================


class TestFitGmm:
    def _make_pitches_df(self, n: int = 300) -> pd.DataFrame:
        rng = np.random.default_rng(7)
        return pd.DataFrame(
            {
                "velo": rng.normal(94, 2, n),
                "ivb": rng.normal(15, 3, n),
                "hb": rng.normal(5, 2, n),
                "spin_rate": rng.normal(2300, 200, n),
                "spin_axis": rng.normal(200, 30, n),
                "release_x": rng.normal(-1.5, 0.5, n),
                "release_z": rng.normal(6.0, 0.3, n),
                "release_ext": rng.normal(6.5, 0.3, n),
            }
        )

    def test_too_few_pitches_returns_none(self):
        df = self._make_pitches_df(n=50)
        model, components = _fit_gmm_for_pitcher(df, pitcher_id=1, season=2024)
        assert model is None
        assert components == []

    def test_successful_fit_returns_model_and_components(self):
        df = self._make_pitches_df(n=600)
        model, components = _fit_gmm_for_pitcher(df, pitcher_id=1, season=2024)
        assert model is not None
        assert "n_components" in model
        assert model["n_components"] >= GMM_MIN_K
        assert len(components) == model["n_components"]
        assert all("pitcher_id" in c and c["pitcher_id"] == 1 for c in components)

    def test_zero_variance_column_handled(self):
        df = self._make_pitches_df(n=400)
        df["spin_axis"] = 200.0  # constant — std == 0
        # Must not raise; should still fit
        model, components = _fit_gmm_for_pitcher(df, pitcher_id=2, season=2024)
        assert model is not None


class TestLabelComponent:
    def _fi(self) -> dict[str, int]:
        return {name: i for i, name in enumerate(GMM_FEATURE_NAMES)}

    def test_4_seam_fastball(self):
        # high velo, high ivb, low hb
        mean = [95.0, 18.0, 4.0, 2400, 200, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "4-Seam Fastball"

    def test_2_seam_sinker_rhp(self):
        mean = [94.0, 10.0, 12.0, 2200, 180, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "2-Seam / Sinker"

    def test_2_seam_sinker_lhp(self):
        mean = [94.0, 10.0, -12.0, 2200, 180, 1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "2-Seam / Sinker (LHP)"

    def test_cutter(self):
        mean = [93.0, 4.0, 11.0, 2300, 200, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "Cutter"

    def test_generic_fastball(self):
        mean = [94.0, 9.0, 0.0, 2300, 200, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "Fastball"

    def test_12_6_curveball(self):
        mean = [85.0, -8.0, 2.0, 2500, 60, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "12-6 Curveball"

    def test_sweeping_slider(self):
        mean = [85.0, -2.0, 14.0, 2400, 100, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "Sweeping Slider"

    def test_slider(self):
        mean = [85.0, 2.0, 10.0, 2300, 120, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "Slider"

    def test_hard_breaking_ball_generic(self):
        mean = [85.0, 6.0, 4.0, 2300, 120, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "Hard Breaking Ball"

    def test_curveball_soft(self):
        mean = [75.0, -8.0, 4.0, 2400, 60, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "Curveball"

    def test_changeup_splitter(self):
        mean = [80.0, 8.0, 6.0, 1800, 200, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "Changeup / Splitter"

    def test_offspeed_generic(self):
        mean = [80.0, 2.0, 4.0, 1800, 200, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) == "Offspeed"

    def test_none_inputs_return_none(self):
        mean = [None, 18.0, 4.0, 2400, 200, -1.5, 6.0, 6.5]
        assert _label_component(mean, self._fi()) is None


# ===========================================================================
# build_run_expectancy_matrix
# ===========================================================================


class TestBuildReMatrix:
    def test_builds_from_mocked_duckdb(self):
        mock_conn = MagicMock()
        df = pd.DataFrame(
            {
                "outs": [0, 0, 1, 2],
                "runners_state": [0, 1, 0, 0],
                "expected_runs": [0.48, 0.83, 0.26, 0.10],
                "sample_size": [10, 5, 8, 4],
            }
        )
        # The first execute().fetchdf() is the data query; subsequent execute()s are writes.
        first = MagicMock()
        first.fetchdf.return_value = df
        mock_conn.execute.side_effect = [first] + [MagicMock() for _ in range(20)]
        out = build_run_expectancy_matrix(mock_conn, seasons=[2023, 2024])
        assert out[(0, 0)] == pytest.approx(0.48)
        assert out[(0, 1)] == pytest.approx(0.83)
        assert (2, 0) in out


# ===========================================================================
# The build's connection and run — lifecycle (mocked DuckDB)
# ===========================================================================


def _stub_mock_conn() -> MagicMock:
    """Build a DuckDB connection mock that survives any execute()/.fetchdf()/.fetchall()."""
    conn = MagicMock()
    # Default execute() returns a chain mock that supports .fetchdf and .fetchall
    result = MagicMock()
    result.fetchdf.return_value = pd.DataFrame()
    result.fetchall.return_value = []
    conn.execute.return_value = result
    return conn


class TestBuildLifecycle:
    def test_run_opens_one_connection_runs_the_steps_and_closes_it(self):
        """run() opens the DuckDB file with the Postgres address, hands the
        connection to build_all(), and closes it."""
        stub = _stub_mock_conn()
        with (
            patch("profiles.build_profiles.open_connection", return_value=stub) as opened,
            patch("profiles.build_profiles.build_all") as build_all,
        ):
            ppc.run("postgresql://x", "/tmp/y.duckdb", seasons=[2024])
        opened.assert_called_once_with("/tmp/y.duckdb", "postgresql://x")
        build_all.assert_called_once_with(stub, [2024], full_rebuild=False, asof=None)
        stub.close.assert_called_once()

    def test_build_all_hands_the_run_expectancy_matrix_to_the_double_play_step(self):
        """The double-play step reads the run-expectancy matrix that
        build_all() builds first. No matrix exists before build_all() runs."""
        stub = _stub_mock_conn()
        matrix = {(0, 0b000): 0.48}
        with (
            patch("profiles.build_profiles.build_run_expectancy_matrix", return_value=matrix),
            patch("profiles.build_profiles.compute_dp_metrics") as dp_step,
        ):
            ppc.build_all(stub, [2024])
        dp_step.assert_called_once_with(stub, [2024], asof=None, re_matrix=matrix)

    def test_run_closes_the_connection_when_a_step_raises(self):
        stub = _stub_mock_conn()
        with (
            patch("profiles.build_profiles.open_connection", return_value=stub),
            patch("profiles.build_profiles.build_all", side_effect=RuntimeError("step failed")),
            pytest.raises(RuntimeError, match="step failed"),
        ):
            ppc.run("postgresql://x", "/tmp/y.duckdb", seasons=[2024])
        stub.close.assert_called_once()

    def test_open_connection_opens_and_attaches_postgres(self):
        with patch("profiles.connection.duckdb.connect") as mock_connect:
            mock_connect.return_value = _stub_mock_conn()
            conn = open_connection("/tmp/y.duckdb", "postgresql://x")
            assert conn is mock_connect.return_value
            mock_connect.assert_called_once_with("/tmp/y.duckdb")
            # Confirm we installed/loaded the postgres extension and ATTACHed
            executed = [call.args[0] for call in conn.execute.call_args_list]
            assert any("INSTALL postgres" in sql for sql in executed)
            assert any("ATTACH" in sql for sql in executed)
            # The caller owns the connection: open_connection leaves it open.
            conn.close.assert_not_called()

    def test_apply_schema_skips_when_schema_present(self):
        conn = _stub_mock_conn()
        # First execute() succeeds → schema is present → the function returns early
        apply_schema(conn)
        # Confirm the probe SQL was issued
        first_sql = conn.execute.call_args_list[0].args[0]
        assert "pitcher_season_metrics" in first_sql

    def test_apply_schema_applies_schema_file_when_missing(self, tmp_path, monkeypatch):
        # First call to execute() raises (schema missing); subsequent calls succeed.
        conn = MagicMock()
        result_ok = MagicMock()
        result_ok.fetchall.return_value = []

        def execute_side(sql, *_):
            if "pitcher_season_metrics" in sql and "LIMIT 0" in sql:
                raise Exception("table not found")
            return result_ok

        conn.execute.side_effect = execute_side

        # Stage a fake schema file under the expected path.
        schema_dir = tmp_path / "db" / "schemas"
        schema_dir.mkdir(parents=True)
        schema_dir.joinpath("02_duckdb_schema.sql").write_text("-- empty DDL")
        monkeypatch.chdir(tmp_path)

        apply_schema(conn)
        # The DDL contents (or fallback CREATE SCHEMA) should have been executed.
        all_sql = " ".join(call.args[0] for call in conn.execute.call_args_list)
        assert "DDL" in all_sql or "SCHEMA" in all_sql

    def test_apply_schema_fallback_when_no_file(self, tmp_path, monkeypatch):
        conn = MagicMock()
        result_ok = MagicMock()
        result_ok.fetchall.return_value = []

        def execute_side(sql, *_):
            if "pitcher_season_metrics" in sql and "LIMIT 0" in sql:
                raise Exception("table not found")
            return result_ok

        conn.execute.side_effect = execute_side

        # No schema file present in cwd
        monkeypatch.chdir(tmp_path)
        apply_schema(conn)
        all_sql = " ".join(call.args[0] for call in conn.execute.call_args_list)
        # Fallback path creates schemas explicitly
        assert "CREATE SCHEMA IF NOT EXISTS derived" in all_sql

    def test_delete_seasons_executes_per_table(self):
        conn = _stub_mock_conn()
        delete_seasons(conn, [2023, 2024])
        sqls = [call.args[0] for call in conn.execute.call_args_list]
        # Should issue DELETE for at least the seasoned derived tables
        assert any("DELETE FROM derived.pitcher_season_metrics" in s for s in sqls)
        assert any("DELETE FROM derived.batter_season_metrics" in s for s in sqls)


# ===========================================================================
# run() smoke test — exercises every step of build_all()
# ===========================================================================


class TestBuildRunSmoke:
    def test_run_smoke_completes_with_stubbed_conn(self):
        """Exercise the full run() pipeline with a stubbed connection that
        returns empty DataFrames everywhere — every step should early-exit
        on insufficient data without raising."""
        # Patch duckdb.connect so open_connection() returns our stub
        stub = _stub_mock_conn()

        with (
            patch(
                "profiles.connection.duckdb.connect",
                return_value=stub,
            ),
            patch(
                "profiles.build_profiles.build_run_expectancy_matrix",
                return_value={},
            ),
        ):
            ppc.run("postgresql://x", "/tmp/y.duckdb", seasons=[2024], full_rebuild=False)

        # Connection should have been opened and closed
        stub.close.assert_called_once()
        # ATTACH was executed at least once
        executed = [call.args[0] for call in stub.execute.call_args_list]
        assert any("ATTACH" in sql for sql in executed)

    def test_run_with_full_rebuild_calls_delete(self):
        stub = _stub_mock_conn()
        with (
            patch(
                "profiles.connection.duckdb.connect",
                return_value=stub,
            ),
            patch(
                "profiles.build_profiles.build_run_expectancy_matrix",
                return_value={},
            ),
        ):
            ppc.run("postgresql://x", "/tmp/y.duckdb", seasons=[2024], full_rebuild=True)
        sqls = [call.args[0] for call in stub.execute.call_args_list]
        assert any("DELETE" in s for s in sqls)

    def test_run_default_seasons_uses_current_year(self):
        stub = _stub_mock_conn()
        with (
            patch(
                "profiles.connection.duckdb.connect",
                return_value=stub,
            ),
            patch(
                "profiles.build_profiles.build_run_expectancy_matrix",
                return_value={},
            ),
            patch("profiles.build_profiles.build_all", wraps=ppc.build_all) as build_all,
        ):
            ppc.run("postgresql://x", "/tmp/y.duckdb")  # no seasons argument
        assert build_all.call_args.args[1] == [date.today().year]
        stub.close.assert_called_once()  # closed cleanly


# ===========================================================================
# The league averages
# ===========================================================================


class TestLeagueAverages:
    def test_main_runs_the_league_average_pass_on_the_duckdb_file_and_closes_it(self):
        """main() opens the DuckDB file at --duckdb-path for the league
        averages and closes the connection after the pass."""
        stub = _stub_mock_conn()
        argv = [
            "--seasons",
            "2024",
            "2025",
            "--dsn",
            "postgresql://x",
            "--duckdb-path",
            "/tmp/y.duckdb",
        ]
        with (
            patch("profiles.build_profiles.run") as run,
            patch("profiles.build_profiles.duckdb.connect", return_value=stub) as mock_connect,
        ):
            ppc.main(argv)
        run.assert_called_once_with(
            "postgresql://x", "/tmp/y.duckdb", seasons=[2024, 2025], full_rebuild=False, asof=None
        )
        mock_connect.assert_called_once_with("/tmp/y.duckdb")
        sqls = [call.args[0] for call in stub.execute.call_args_list]
        assert any("INSERT OR REPLACE INTO derived.league_averages" in s for s in sqls)
        # Close was called on the connection the league-average pass opened
        stub.close.assert_called_once()

    def test_compute_runs_all_inserts(self):
        stub = _stub_mock_conn()
        compute_league_averages(stub, seasons=[2024, 2025])
        sqls = [call.args[0] for call in stub.execute.call_args_list]
        # Pitcher, batter, and 8 position-specific fielder inserts
        assert any("'pitcher'" in s for s in sqls)
        assert any("'batter'" in s for s in sqls)
        assert any("fielder_C" in s for s in sqls)
        assert any("fielder_RF" in s for s in sqls)


# ===========================================================================
# Iteration-path coverage — supply real DataFrames so the compute methods
# don't early-exit on empty data and the Python pandas-iteration paths get
# exercised.
# ===========================================================================


def _make_taken_pitches_df(n: int = 2000) -> pd.DataFrame:
    """Synthetic taken-pitch DataFrame for the framing model."""
    rng = np.random.default_rng(0)
    return pd.DataFrame(
        {
            "game_pk": rng.integers(700000, 750000, n),
            "at_bat_number": rng.integers(1, 80, n),
            "pitch_number": rng.integers(1, 8, n),
            "season": 2024,
            "catcher_id": rng.choice([2001, 2002, 2003, 2004], n),
            "plate_x": rng.normal(0, 0.8, n),
            "plate_z": rng.normal(2.5, 0.6, n),
            "sz_top": rng.normal(3.5, 0.1, n),
            "sz_bot": rng.normal(1.6, 0.1, n),
            "p_throws": rng.choice(["L", "R"], n),
            "stand": rng.choice(["L", "R"], n),
            "balls": rng.integers(0, 4, n),
            "strikes": rng.integers(0, 3, n),
            "is_strike": rng.integers(0, 2, n),
        }
    )


def _make_blocking_pitches_df(n: int = 2000) -> pd.DataFrame:
    """Synthetic pitch DataFrame for the catcher blocking model."""
    rng = np.random.default_rng(1)
    return pd.DataFrame(
        {
            "game_pk": rng.integers(700000, 750000, n),
            "at_bat_number": rng.integers(1, 80, n),
            "pitch_number": rng.integers(1, 8, n),
            "season": 2024,
            "catcher_id": rng.choice([2001, 2002, 2003, 2004], n),
            "plate_x": rng.normal(0, 0.9, n),
            "plate_z": rng.normal(2.5, 0.7, n),
            "release_speed": rng.normal(93, 3, n),
            "end_speed": rng.normal(86, 3, n),
            "vx0": rng.normal(0, 5, n),
            "vy0": rng.normal(-135, 4, n),
            "vz0": rng.normal(-3, 4, n),
            "ax": rng.normal(0, 8, n),
            "ay": rng.normal(28, 5, n),
            "az": rng.normal(-15, 5, n),
            "pfx_x": rng.normal(0, 0.6, n),
            "break_vertical": rng.normal(0, 5, n),
            "break_horizontal": rng.normal(0, 5, n),
            "p_throws": rng.choice(["L", "R"], n),
            "stand": rng.choice(["L", "R"], n),
            "passed_ball_wild_pitch": rng.integers(0, 2, n) * (rng.uniform(size=n) < 0.02),
            "on_1b": rng.choice([None, 200001], n),
            "on_2b": rng.choice([None, 200002], n),
            "on_3b": rng.choice([None, 200003], n),
        }
    )


def _make_outfield_plays_df(n: int = 800) -> pd.DataFrame:
    """Synthetic outfield-play DataFrame for OF catch probability."""
    rng = np.random.default_rng(2)
    return pd.DataFrame(
        {
            "pitch_id_str": [f"700000-{i}-1" for i in range(n)],
            "game_pk": rng.integers(700000, 750000, n),
            "season": 2024,
            "stand": rng.choice(["L", "R"], n),
            "fielder_7": rng.choice([7001, 7002, 7003], n),
            "fielder_8": rng.choice([8001, 8002, 8003], n),
            "fielder_9": rng.choice([9001, 9002, 9003], n),
            "fielded_by": rng.choice([7001, 8001, 9001], n),
            "hc_x": rng.uniform(60, 200, n),
            "hc_y": rng.uniform(40, 150, n),
            "launch_speed": rng.uniform(60, 110, n),
            "launch_angle": rng.uniform(15, 60, n),
            "spray_angle": rng.uniform(-45, 45, n),
            "hit_distance_sc": rng.uniform(150, 400, n),
            "bb_type": rng.choice(["fly_ball", "line_drive", "popup"], n),
            # SIM-501a: the `caught` label is events-based (batter retired).
            "events": rng.choice(["single", "double", "field_out", "sac_fly"], n),
        }
    )


class TestStepIterationPaths:
    """Exercise the pandas/sklearn iteration paths inside the `compute_*` steps
    by supplying real DataFrames via a side_effect-based mock conn."""

    def _make_method_conn(self, df: pd.DataFrame) -> MagicMock:
        """Build a conn whose first execute().fetchdf() returns ``df``; later
        execute() calls (writes / register) succeed silently."""
        conn = MagicMock()
        first = MagicMock()
        first.fetchdf.return_value = df
        first.fetchall.return_value = []
        # Default for subsequent execute() calls — return a blank chain
        blank = MagicMock()
        blank.fetchdf.return_value = pd.DataFrame()
        blank.fetchall.return_value = []
        conn.execute.side_effect = [first] + [blank] * 200
        return conn

    def test_catcher_framing_iterates(self):
        conn = self._make_method_conn(_make_taken_pitches_df())
        compute_catcher_framing(conn, seasons=[2024])
        # The conn should have been used to register the framing_agg frame
        conn.register.assert_called()

    def test_catcher_framing_below_threshold_skips(self):
        # Only 10 rows → below the 1000-row threshold → early return
        conn = self._make_method_conn(_make_taken_pitches_df(n=10))
        compute_catcher_framing(conn, seasons=[2024])
        conn.register.assert_not_called()

    def test_catcher_blocking_iterates(self):
        conn = self._make_method_conn(_make_blocking_pitches_df())
        compute_catcher_blocking(conn, seasons=[2024])
        conn.register.assert_called()

    def test_catcher_blocking_below_threshold_skips(self):
        conn = self._make_method_conn(_make_blocking_pitches_df(n=20))
        compute_catcher_blocking(conn, seasons=[2024])
        conn.register.assert_not_called()

    def test_outfield_catch_probability_iterates(self):
        conn = self._make_method_conn(_make_outfield_plays_df())
        compute_outfield_catch_probability(conn, seasons=[2024])
        # The step may have registered intermediate frames
        # (just ensuring it completed without raising is the win here)

    def test_outfield_catch_below_threshold_skips(self):
        conn = self._make_method_conn(_make_outfield_plays_df(n=10))
        compute_outfield_catch_probability(conn, seasons=[2024])
        # Just verify no crash


def _make_infield_plays_df(n: int = 800) -> pd.DataFrame:
    rng = np.random.default_rng(3)
    return pd.DataFrame(
        {
            "pitch_id_str": [f"700000-{i}-1" for i in range(n)],
            "game_pk": rng.integers(700000, 750000, n),
            "season": 2024,
            "stand": rng.choice(["L", "R"], n),
            "batter": rng.integers(200000, 300000, n),
            "fielder_3": rng.choice([3001, 3002, 3003], n),
            "fielder_4": rng.choice([4001, 4002, 4003], n),
            "fielder_5": rng.choice([5001, 5002, 5003], n),
            "fielder_6": rng.choice([6001, 6002, 6003], n),
            "fielded_by": rng.choice([3001, 4001, 5001, 6001], n),
            "hc_x": rng.uniform(80, 175, n),
            "hc_y": rng.uniform(140, 200, n),
            "launch_speed": rng.uniform(70, 110, n),
            "launch_angle": rng.uniform(-10, 10, n),
            "spray_angle": rng.uniform(-45, 45, n),
            "bb_type": ["ground_ball"] * n,
            # SIM-501a: the out label is events-based (any out recorded, via
            # play_outs(events, type) so the X-typed hidden runner out counts).
            "events": rng.choice(["single", "field_out", "force_out", "field_error"], n),
            "type": rng.choice(["X", "D"], n),
        }
    )


def _make_sprint_speed_df(n: int = 200) -> pd.DataFrame:
    rng = np.random.default_rng(4)
    return pd.DataFrame(
        {
            "player_id": rng.integers(200000, 300000, n),
            "season": [2024] * n,
            "sprint_speed": rng.uniform(24.0, 30.0, n),
        }
    )


def _make_dp_plays_df(n: int = 400) -> pd.DataFrame:
    rng = np.random.default_rng(5)
    return pd.DataFrame(
        {
            "pitch_id_str": [f"700000-{i}-1" for i in range(n)],
            "game_pk": rng.integers(700000, 750000, n),
            "at_bat_number": rng.integers(1, 80, n),
            "season": [2024] * n,
            "stand": rng.choice(["L", "R"], n),
            "batter": rng.integers(200000, 300000, n),
            "on_1b": rng.integers(200000, 300000, n),
            "outs": rng.integers(0, 2, n),
            "fielder_3": rng.choice([3001, 3002, 3003], n),
            "fielder_4": rng.choice([4001, 4002, 4003], n),
            "fielder_5": rng.choice([5001, 5002, 5003], n),
            "fielder_6": rng.choice([6001, 6002, 6003], n),
            "fielded_by": rng.choice([3001, 4001, 5001, 6001], n),
            "hc_x": rng.uniform(80, 175, n),
            "hc_y": rng.uniform(140, 200, n),
            "launch_speed": rng.uniform(70, 110, n),
            "launch_angle": rng.uniform(-10, 10, n),
            "bb_type": ["ground_ball"] * n,
            # SIM-501a: outs and post state derive from `events` (+ `type`
            # for the hidden runner out on an X-typed reach event).
            "events": rng.choice(["force_out", "double_play", "single"], n),
            "type": rng.choice(["X", "D"], n),
            "field_assist_1": rng.choice([3001, 4001, 5001, 6001], n),
            "field_assist_2": rng.choice([3001, 4001, 5001, 6001], n),
            "field_putout_1": rng.choice([3001, 4001, 5001, 6001], n),
            "field_putout_2": rng.choice([3001, 4001, 5001, 6001], n),
            "home_score": rng.integers(0, 10, n),
            "away_score": rng.integers(0, 10, n),
            "inning": rng.integers(1, 10, n),
            "inning_topbot": rng.choice(["Top", "Bot"], n),
            "runners_state": rng.integers(0, 8, n),
        }
    )


class TestInfieldOAAAndDP:
    def _make_seq_conn(self, frames: list[pd.DataFrame]) -> MagicMock:
        """Build a mock conn whose execute() yields the given frames in order
        on .fetchdf(); subsequent execute() calls return blank mocks."""
        conn = MagicMock()
        chains = []
        for f in frames:
            ch = MagicMock()
            ch.fetchdf.return_value = f
            ch.fetchall.return_value = []
            chains.append(ch)
        blank = MagicMock()
        blank.fetchdf.return_value = pd.DataFrame()
        blank.fetchall.return_value = []
        conn.execute.side_effect = chains + [blank] * 200
        return conn

    def test_infield_oaa_below_threshold_skips(self):
        conn = self._make_seq_conn([_make_infield_plays_df(n=10)])
        compute_infield_oaa(conn, seasons=[2024])

    def test_infield_oaa_iterates(self):
        conn = self._make_seq_conn([_make_infield_plays_df(n=800), _make_sprint_speed_df(n=200)])
        compute_infield_oaa(conn, seasons=[2024])

    def test_dp_metrics_below_threshold_skips(self):
        conn = self._make_seq_conn([_make_dp_plays_df(n=10)])
        compute_dp_metrics(conn, seasons=[2024], re_matrix={})

    def test_dp_metrics_iterates(self):
        conn = self._make_seq_conn([_make_dp_plays_df(n=400), _make_sprint_speed_df(n=200)])
        # Provide a small run-expectancy matrix so re_start/re_end lookups work
        re_matrix = {
            (0, 0b001): 0.83,
            (1, 0b001): 0.50,
            (2, 0b001): 0.22,
            (0, 0b000): 0.48,
            (1, 0b000): 0.26,
            (2, 0b000): 0.10,
        }
        compute_dp_metrics(conn, seasons=[2024], re_matrix=re_matrix)
