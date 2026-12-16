"""``fit_all_engines``, the one call of ``make calibrate``'s fit (SIM-647 part 5).

The fit used to be a class of nine method groups; it is one function per engine now,
and ``fit_all_engines`` runs them in order on one read-only connection.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import numpy as np

from similarity.fit_constants import run_fit
from similarity.fit_constants.write_report import CalibrationReport

SCHEMA = Path(__file__).resolve().parents[2] / "db" / "schemas" / "02_duckdb_schema.sql"


def _empty_profiles_file(tmp_path: Path) -> str:
    path = str(tmp_path / "empty.duckdb")
    con = duckdb.connect(path)
    con.execute(SCHEMA.read_text(encoding="utf-8"))
    con.close()
    return path


def test_fit_all_engines_on_empty_tables_keeps_every_default(tmp_path):
    report = run_fit.fit_all_engines(
        _empty_profiles_file(tmp_path), [2024], target_median_score=0.5
    )
    assert isinstance(report, CalibrationReport)
    assert report.seasons_used == [2024]
    assert report.target_median_score == 0.5
    assert report.sigma_discipline == 0.0
    assert report.sigma_command == 0.0
    assert report.arsenal_gamma == 0.0
    assert report.calibration_time_sec > 0.0


def test_fit_all_engines_fits_the_arsenal_anchor_from_the_distances(tmp_path):
    dists = np.array([1.0, 2.0, 3.0, np.inf])
    report = run_fit.fit_all_engines(
        _empty_profiles_file(tmp_path), [2024], arsenal_w2_distances=dists
    )
    assert report.arsenal_median_w2 == 2.0
    # The squared form puts the median pair at 0.50: exp(-gamma * 2.0**2) = 0.5.
    assert abs(np.exp(-report.arsenal_gamma * 4.0) - 0.5) < 1e-9


def test_fit_all_engines_calls_each_engine_fit_in_order(tmp_path, monkeypatch):
    calls: list[str] = []
    for name in (
        "fit_batter_constants",
        "fit_pitcher_constants",
        "fit_fielder_constants",
        "fit_baserunner_constants",
        "fit_catcher_constants",
        "fit_baserunner_steal_constants",
        "fit_pitcher_steal_constants",
        "fit_manager_constants",
    ):
        monkeypatch.setattr(
            run_fit, name, lambda conn, seasons, target, report, _n=name: calls.append(_n) or report
        )
    monkeypatch.setattr(
        run_fit,
        "fit_arsenal_constants",
        lambda d, t, report: calls.append("fit_arsenal_constants") or report,
    )
    run_fit.fit_all_engines(_empty_profiles_file(tmp_path), [2024])
    assert calls == [
        "fit_batter_constants",
        "fit_pitcher_constants",
        "fit_arsenal_constants",
        "fit_fielder_constants",
        "fit_baserunner_constants",
        "fit_catcher_constants",
        "fit_baserunner_steal_constants",
        "fit_pitcher_steal_constants",
        "fit_manager_constants",
    ]
