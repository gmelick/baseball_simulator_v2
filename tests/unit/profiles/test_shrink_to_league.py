"""The thin-sample rule has one copy, and that copy keeps every value the old copies gave (SIM-665).

A thin sample is a player-season with few plays. The rule pulls its numbers toward the league
average. Before SIM-665 the code wrote the rule in twelve places. The tests below hold three
things:

1. the rule itself (the share, the blend, the missing-value cases);
2. bit-for-bit equality with each old formula, which the tests keep as reference functions;
3. that no engine file carries its own copy again.
"""

from __future__ import annotations

import ast
import importlib
import re
from pathlib import Path

import duckdb
import numpy as np
import pytest

from profiles.shrink_to_league import (
    own_share,
    shrink_counts_to_league,
    shrink_counts_to_league_sql,
    shrink_to_league,
)

REPO = Path(__file__).resolve().parents[3]

ENGINE_MODULES = (
    "similarity.engines.pitcher_similarity",
    "similarity.engines.batter_similarity",
    "similarity.engines.catcher_similarity",
    "similarity.engines.manager_similarity",
    "similarity.engines.fielder_similarity",
    "similarity.engines.baserunner_similarity",
    "similarity.engines.baserunner_steal_similarity",
    "similarity.engines.pitcher_steal_similarity",
)


# ---------------------------------------------------------------------------
# The old formulas, kept as references. Each is the text the code had on master
# 8782df7, before the one function replaced it.
# ---------------------------------------------------------------------------


def _old_plain_rule(raw, avg, n, prior):
    """The pitcher, batter, catcher and manager engines' rule."""
    a = n / (n + prior)
    return a * np.where(np.isnan(raw), avg, raw) + (1.0 - a) * avg


def _old_keep_own_rule(raw, avg, n, prior):
    """The fielder, runner, steal and pitcher-against-the-run engines' rule."""
    a = n / (n + prior)
    avg_eff = np.where(np.isnan(avg), raw, avg)
    raw_clean = np.where(np.isnan(raw), avg_eff, raw)
    return a * raw_clean + (1.0 - a) * avg_eff


def _old_receiving_frame_rate(cs, n, league, prior):
    """The called-strike rate of ``bundle/export_catcher_receiving.py``."""
    return (float(cs) + league * prior) / (float(n) + prior)


def _old_receiving_block_ratio(actual, expected, prior):
    """The got-away ratio of ``bundle/export_catcher_receiving.py``."""
    return (actual + prior) / (expected + prior)


def _same_bits(a, b) -> bool:
    """True when two float arrays hold the same bytes (NaN equals NaN)."""
    a = np.ascontiguousarray(np.asarray(a, dtype=np.float64))
    b = np.ascontiguousarray(np.asarray(b, dtype=np.float64))
    return a.shape == b.shape and a.tobytes() == b.tobytes()


# ---------------------------------------------------------------------------
# 1. The rule
# ---------------------------------------------------------------------------


class TestOwnShare:
    def test_no_plays_gives_no_share(self):
        assert own_share(0, 15) == 0.0

    def test_as_many_plays_as_the_prior_gives_half(self):
        assert own_share(15, 15) == 0.5

    def test_many_plays_give_nearly_all(self):
        assert own_share(10_000, 15) > 0.998

    def test_the_formula(self):
        assert own_share(200, 5) == 200 / 205

    def test_more_plays_never_lower_the_share(self):
        shares = [own_share(n, 30) for n in range(0, 500, 7)]
        assert shares == sorted(shares)


class TestShrinkToLeague:
    def test_the_blend(self):
        own = np.array([0.30, 0.10])
        league = np.array([0.20, 0.20])
        out = shrink_to_league(own, league, 30, 30)
        np.testing.assert_allclose(out, [0.25, 0.15])

    def test_no_plays_gives_the_league_value(self):
        out = shrink_to_league(np.array([0.9, 0.1]), np.array([0.5, 0.4]), 0, 15)
        np.testing.assert_array_equal(out, [0.5, 0.4])

    def test_a_missing_own_value_takes_the_league_value(self):
        out = shrink_to_league(np.array([np.nan, 0.4]), np.array([0.2, 0.2]), 100, 15)
        assert out[0] == pytest.approx(0.2)
        assert out[1] == pytest.approx(own_share(100, 15) * 0.4 + (1 - own_share(100, 15)) * 0.2)

    def test_a_missing_league_value_leaves_the_own_value_alone(self):
        out = shrink_to_league(np.array([0.4, 0.4]), np.array([np.nan, 0.2]), 10, 15)
        assert out[0] == pytest.approx(0.4)
        assert out[1] < 0.4

    def test_both_missing_stays_missing(self):
        out = shrink_to_league(np.array([np.nan]), np.array([np.nan]), 10, 15)
        assert np.isnan(out[0])

    def test_the_inputs_are_not_changed(self):
        own = np.array([np.nan, 0.4])
        league = np.array([0.2, np.nan])
        own_before, league_before = own.copy(), league.copy()
        shrink_to_league(own, league, 10, 15)
        assert _same_bits(own, own_before)
        assert _same_bits(league, league_before)

    def test_the_result_lies_between_the_own_and_the_league_value(self):
        rng = np.random.default_rng(7)
        own = rng.normal(size=500)
        league = rng.normal(size=500)
        out = shrink_to_league(own, league, 40, 25)
        lo, hi = np.minimum(own, league), np.maximum(own, league)
        assert np.all(out >= lo - 1e-12)
        assert np.all(out <= hi + 1e-12)

    def test_each_call_takes_its_own_prior(self):
        own, league = np.array([1.0]), np.array([0.0])
        assert shrink_to_league(own, league, 25, 25)[0] == 0.5
        assert shrink_to_league(own, league, 25, 75)[0] == 0.25


class TestShrinkCountsToLeague:
    def test_the_formula(self):
        assert shrink_counts_to_league(3.0, 100.0, 0.02, 2000.0) == (3.0 + 2000.0 * 0.02) / 2100.0

    def test_no_plays_gives_the_league_rate(self):
        assert shrink_counts_to_league(0.0, 0.0, 0.31, 200.0) == pytest.approx(0.31)

    def test_it_is_the_same_rule_as_the_rate_form(self):
        rng = np.random.default_rng(11)
        for _ in range(2000):
            n = float(rng.integers(1, 5000))
            events = float(rng.integers(0, int(n) + 1))
            league = float(rng.uniform(0.01, 0.9))
            prior = float(rng.choice([5.0, 15.0, 200.0, 2000.0]))
            by_counts = shrink_counts_to_league(events, n, league, prior)
            by_rate = float(shrink_to_league(events / n, league, n, prior))
            assert by_counts == pytest.approx(by_rate, rel=1e-12, abs=1e-15)


# ---------------------------------------------------------------------------
# 2. Bit-for-bit equality with the old formulas
# ---------------------------------------------------------------------------


class TestSameBitsAsTheOldEngineRules:
    PRIORS = (5, 15, 20, 25, 30, 50)

    def _cases(self, with_missing_league: bool):
        rng = np.random.default_rng(20261206)
        for i in range(4000):
            k = int(rng.integers(1, 10))
            raw = rng.normal(scale=3.0, size=k)
            avg = rng.normal(scale=3.0, size=k)
            raw[rng.random(k) < 0.15] = np.nan
            if with_missing_league:
                avg[rng.random(k) < 0.15] = np.nan
            n = int(rng.integers(0, 3000))
            prior = self.PRIORS[i % len(self.PRIORS)]
            yield raw, avg, n, prior

    def test_the_four_engines_that_kept_the_own_value(self):
        for raw, avg, n, prior in self._cases(with_missing_league=True):
            assert _same_bits(
                shrink_to_league(raw, avg, n, prior), _old_keep_own_rule(raw, avg, n, prior)
            )

    def test_the_four_plain_engines_when_the_league_value_exists(self):
        for raw, avg, n, prior in self._cases(with_missing_league=False):
            assert _same_bits(
                shrink_to_league(raw, avg, n, prior), _old_plain_rule(raw, avg, n, prior)
            )

    def test_the_one_case_that_differs_from_the_plain_engines(self):
        """A league value that is missing while the own value exists.

        The four plain engines returned a missing value there. The one rule keeps the own
        value, as the other four engines did. The live profiles held no such cell on
        2026-12-04 (0 of 319,992).
        """
        raw, avg = np.array([0.4]), np.array([np.nan])
        assert np.isnan(_old_plain_rule(raw, avg, 10, 15)[0])
        assert shrink_to_league(raw, avg, 10, 15)[0] == 0.4

    def test_a_scalar_sample_size_from_numpy(self):
        raw, avg = np.array([0.4, np.nan]), np.array([0.2, 0.3])
        assert _same_bits(
            shrink_to_league(raw, avg, np.int64(40), 15), _old_keep_own_rule(raw, avg, 40, 15)
        )


class TestSameBitsAsTheOldReceivingFormulas:
    def test_the_called_strike_rate(self):
        rng = np.random.default_rng(3)
        for _ in range(20_000):
            n = int(rng.integers(1, 9000))
            cs = int(rng.integers(0, n + 1))
            league = float(rng.uniform(0.0, 1.0))
            new = shrink_counts_to_league(float(cs), float(n), league, 200.0)
            assert new == _old_receiving_frame_rate(cs, n, league, 200.0)

    def test_the_got_away_ratio(self):
        rng = np.random.default_rng(4)
        for _ in range(20_000):
            actual = float(rng.integers(0, 120))
            expected = float(rng.uniform(0.0, 120.0))
            new = shrink_counts_to_league(actual, expected, 1.0, 5.0)
            assert new == _old_receiving_block_ratio(actual, expected, 5.0)


class TestSqlText:
    def test_the_uncaught_third_strike_text_is_the_old_text(self):
        old = "(k.uncaught_k3 + 2000.0 * lg.league_rate) / (k.k3_received + 2000.0)"
        new = shrink_counts_to_league_sql(
            "k.uncaught_k3", "k.k3_received", "lg.league_rate", 2000.0
        )
        assert re.sub(r"\s+", " ", new).strip() == old

    def test_the_park_factor_text_gives_the_old_values_in_duckdb(self):
        """The park statement multiplied in the other order (``1.0 * prior``). The values hold."""
        prior = 2000
        old = f"(COALESCE(f, 1.0) * pa + 1.0 * {prior}) / (pa + {prior})"
        new = shrink_counts_to_league_sql("COALESCE(f, 1.0) * pa", "pa", "1.0", prior)
        rng = np.random.default_rng(5)
        rows = [
            (
                None if rng.random() < 0.1 else float(rng.uniform(0.3, 2.5)),
                int(rng.integers(0, 9000)),
            )
            for _ in range(5000)
        ]
        con = duckdb.connect(":memory:")
        con.execute("CREATE TABLE t (f DOUBLE, pa INTEGER)")
        con.executemany("INSERT INTO t VALUES (?, ?)", rows)
        differing, total, same_type = con.execute(
            f"SELECT COUNT(*) FILTER (WHERE ({old}) IS DISTINCT FROM ({new})), COUNT(*), "
            f"BOOL_AND(typeof({old}) = typeof({new})) FROM t"
        ).fetchone()
        assert total == 5000
        assert differing == 0
        assert same_type

    def test_the_text_and_the_python_form_agree(self):
        con = duckdb.connect(":memory:")
        sql = shrink_counts_to_league_sql("7.0", "310.0", "0.021", 2000.0)
        assert con.execute(f"SELECT {sql}").fetchone()[0] == shrink_counts_to_league(
            7.0, 310.0, 0.021, 2000.0
        )


# ---------------------------------------------------------------------------
# 3. One copy
# ---------------------------------------------------------------------------


class TestOneCopy:
    @pytest.mark.parametrize("module_name", ENGINE_MODULES)
    def test_no_engine_keeps_its_own_shrink_class(self, module_name):
        module = importlib.import_module(module_name)
        assert not hasattr(module, "EmpiricalBayesShrinkage")
        assert module.shrink_to_league is shrink_to_league

    def test_no_program_file_defines_the_class(self):
        folders = ("similarity", "profiles", "pools", "bundle", "simulation", "api", "ingest")
        hits = []
        for folder in folders:
            for path in (REPO / folder).rglob("*.py"):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.ClassDef) and node.name == "EmpiricalBayesShrinkage":
                        hits.append(str(path.relative_to(REPO)))
        assert hits == []

    def test_the_other_sites_call_the_function(self):
        """The two profile statements and the receiving file import the rule, and write none."""
        for rel, name in (
            ("profiles/build_park_factors.py", "shrink_counts_to_league_sql"),
            ("profiles/fill_late_columns.py", "shrink_counts_to_league_sql"),
            ("bundle/export_catcher_receiving.py", "shrink_counts_to_league"),
        ):
            text = (REPO / rel).read_text(encoding="utf-8")
            assert f"{name}(" in text, rel
        receiving = (REPO / "bundle/export_catcher_receiving.py").read_text(encoding="utf-8")
        assert "+ RECV_FRAME_PRIOR)" not in receiving
        assert "+ RECV_BLOCK_PRIOR)" not in receiving
