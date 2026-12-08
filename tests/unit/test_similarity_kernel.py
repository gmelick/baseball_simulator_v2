"""The kernel functions, the z-score functions and the arsenal distance functions (SIM-647 part 5).

Part 5 turned three kernel classes, the mixture-distance class and the normalizers'
copied helpers into functions. These tests hold each function to the formula its
old class computed, and hold the three kernel forms apart where they differ.
"""

from __future__ import annotations

import numpy as np
import pytest

from similarity.engines.kernel import (
    Kernel,
    fit_zscore,
    fit_zscore_measured,
    kernel_score,
    kernel_scores,
    masked_kernel_score,
    masked_kernel_scores,
    mean_kernel,
    mean_kernel_score,
    mean_kernel_scores,
    weighted_kernel,
    zscore,
    zscore_keep_nan,
)

RNG = np.random.default_rng(647)


def test_weighted_kernel_scales_the_weights_to_one():
    k = weighted_kernel(0.8, np.array([2.0, 3.0, 5.0]))
    assert isinstance(k, Kernel)
    assert k.sigma == 0.8
    assert k.gamma == 1.0 / (2.0 * 0.8**2)
    np.testing.assert_array_equal(k.weights, np.array([0.2, 0.3, 0.5]))


def test_weighted_kernel_with_no_weight_takes_equal_weights():
    k = weighted_kernel(1.0, np.zeros(4))
    np.testing.assert_array_equal(k.weights, np.full(4, 0.25))


def test_mean_kernel_has_no_weights():
    k = mean_kernel(1.2)
    assert k.weights is None
    assert k.gamma == 1.0 / (2.0 * 1.2**2)
    assert mean_kernel().sigma == 1.0


def test_the_kernel_record_is_frozen():
    k = weighted_kernel(1.0, np.ones(3))
    with pytest.raises(AttributeError):
        k.sigma = 2.0  # type: ignore[misc]


def test_kernel_score_is_the_weighted_formula():
    k = weighted_kernel(0.9, np.array([1.0, 2.0, 3.0]))
    x, y = RNG.normal(size=3), RNG.normal(size=3)
    w = np.array([1.0, 2.0, 3.0]) / 6.0
    expected = np.exp(-k.gamma * np.sum(w * (x - y) ** 2))
    assert kernel_score(k, x, y) == pytest.approx(expected, rel=1e-14)


def test_kernel_scores_match_the_single_scores():
    k = weighted_kernel(1.1, RNG.uniform(0.1, 1.0, 5))
    q, cands = RNG.normal(size=5), RNG.normal(size=(12, 5))
    batch = kernel_scores(k, q, cands)
    assert batch.shape == (12,)
    for i in range(12):
        assert batch[i] == pytest.approx(kernel_score(k, q, cands[i]), rel=1e-12)


def test_kernel_reads_a_nan_gap_as_no_distance():
    k = weighted_kernel(1.0, np.ones(4))
    x = np.array([0.5, np.nan, 0.8, 0.1])
    y = np.array([0.5, 2.5, 0.8, 0.1])
    assert kernel_score(k, x, y) == 1.0
    assert kernel_scores(k, x, y[np.newaxis, :])[0] == 1.0


def test_masked_kernel_drops_a_missing_feature():
    """The masked form divides by the weight of the features both sides have."""
    w = np.array([1.0, 1.0, 2.0])
    k = weighted_kernel(1.0, w)
    x = np.array([0.0, np.nan, 1.0])
    y = np.array([1.0, 3.0, 1.0])
    wn = w / w.sum()
    expected = np.exp(-k.gamma * (wn[0] * 1.0) / (wn[0] + wn[2]))
    assert masked_kernel_score(k, x, y) == pytest.approx(expected, rel=1e-14)
    # The weighted form reads the same gap as no distance, with the full weight total.
    assert kernel_score(k, x, y) == pytest.approx(np.exp(-k.gamma * wn[0]), rel=1e-14)
    assert masked_kernel_score(k, x, y) != kernel_score(k, x, y)


def test_masked_kernel_with_nothing_in_common_scores_one():
    k = weighted_kernel(1.0, np.ones(2))
    assert masked_kernel_score(k, np.array([np.nan, 1.0]), np.array([0.0, np.nan])) == 1.0


def test_masked_kernel_scores_match_the_single_scores():
    k = weighted_kernel(0.7, RNG.uniform(0.1, 1.0, 4))
    q = np.array([0.1, np.nan, -0.3, 1.2])
    cands = RNG.normal(size=(9, 4))
    cands[2, 0] = np.nan
    batch = masked_kernel_scores(k, q, cands)
    for i in range(9):
        assert batch[i] == pytest.approx(masked_kernel_score(k, q, cands[i]), rel=1e-12)


def test_masked_kernel_equals_the_weighted_kernel_without_nan():
    k = weighted_kernel(1.3, RNG.uniform(0.1, 1.0, 6))
    q, cands = RNG.normal(size=6), RNG.normal(size=(7, 6))
    np.testing.assert_allclose(
        masked_kernel_scores(k, q, cands), kernel_scores(k, q, cands), rtol=1e-12
    )


def test_mean_kernel_is_the_mean_squared_gap():
    k = mean_kernel(1.0453)
    x, y = RNG.normal(size=7), RNG.normal(size=7)
    expected = np.exp(-k.gamma * np.mean((x - y) ** 2))
    assert mean_kernel_score(k, x, y) == pytest.approx(expected, rel=1e-14)
    batch = mean_kernel_scores(k, x, np.stack([y, x]))
    assert batch[0] == pytest.approx(expected, rel=1e-14)
    assert batch[1] == 1.0


def test_mean_kernel_reads_a_nan_gap_as_no_distance():
    k = mean_kernel(1.0)
    x = np.array([1.0, np.nan])
    y = np.array([1.0, 5.0])
    assert mean_kernel_score(k, x, y) == 1.0


def test_fit_zscore():
    vecs = [np.array([1.0, 2.0, np.nan]), np.array([3.0, 2.0, 4.0]), np.array([5.0, 2.0, 6.0])]
    mean, std = fit_zscore(vecs)
    np.testing.assert_allclose(mean, [3.0, 2.0, 5.0])
    # The middle column has no spread, so its standard deviation is 1.
    np.testing.assert_allclose(std, [np.std([1.0, 3.0, 5.0]), 1.0, 1.0])


def test_fit_zscore_of_an_unmeasured_column_warns_and_gives_nan():
    vecs = [np.array([1.0, np.nan]), np.array([2.0, np.nan])]
    with pytest.warns(RuntimeWarning):
        mean, std = fit_zscore(vecs)
    assert np.isnan(mean[1]) and np.isnan(std[1])


def test_fit_zscore_measured_gives_an_unmeasured_column_mean_0_and_std_1():
    vecs = [np.array([1.0, np.nan]), np.array([3.0, np.nan])]
    mean, std = fit_zscore_measured(vecs)
    np.testing.assert_array_equal(mean, [2.0, 0.0])
    np.testing.assert_array_equal(std, [1.0, 1.0])


def test_fit_zscore_measured_equals_fit_zscore_when_every_column_is_measured():
    vecs = [RNG.normal(size=4) for _ in range(10)]
    vecs[3][1] = np.nan
    for a, b in zip(fit_zscore(vecs), fit_zscore_measured(vecs), strict=True):
        np.testing.assert_array_equal(a, b)


def test_zscore():
    mean, std = np.array([1.0, 2.0]), np.array([2.0, 4.0])
    np.testing.assert_array_equal(zscore(np.array([3.0, np.nan]), mean, std), [1.0, 0.0])
    v = np.array([7.0, np.nan])
    assert zscore(v, None, None) is v


def test_zscore_keep_nan():
    mean, std = np.array([1.0, 2.0]), np.array([2.0, 4.0])
    out = zscore_keep_nan(np.array([3.0, np.nan]), mean, std)
    assert out[0] == 1.0 and np.isnan(out[1])
    v = np.array([7.0, np.nan])
    assert zscore_keep_nan(v, None, None) is v


# ---------------------------------------------------------------------------
# The arsenal distance
# ---------------------------------------------------------------------------


def _gmm(components):
    from similarity.engines.pitcher import GMMComponent, GMMModel

    comps = [
        GMMComponent(
            component_id=i,
            weight=w,
            mean=np.asarray(m, float),
            covariance=np.asarray(c, float),
            n_pitches=100,
        )
        for i, (w, m, c) in enumerate(components)
    ]
    return GMMModel(
        n_components=len(comps),
        feature_names=[f"f{i}" for i in range(2)],
        feature_means=np.zeros(2),
        feature_stds=np.ones(2),
        components=comps,
    )


def test_arsenal_distance_of_one_gaussian_pair_is_the_closed_form():
    from similarity.engines.arsenal_distance import arsenal_distance, bures_wasserstein_sq

    a = _gmm([(1.0, [0.0, 0.0], np.eye(2))])
    b = _gmm([(1.0, [3.0, 4.0], np.eye(2))])
    assert bures_wasserstein_sq(
        np.zeros(2), np.eye(2), np.array([3.0, 4.0]), np.eye(2)
    ) == pytest.approx(25.0)
    assert arsenal_distance(a, b) == pytest.approx(5.0)


def test_arsenal_distance_with_an_empty_mixture_is_infinite():
    from similarity.engines.arsenal_distance import arsenal_distance

    a = _gmm([(1.0, [0.0, 0.0], np.eye(2))])
    assert arsenal_distance(a, _gmm([])) == float("inf")


def test_the_greedy_transport_matches_pot_on_a_small_case():
    from similarity.engines.arsenal_distance import build_cost_matrix, greedy_transport, ot

    a = _gmm([(0.5, [0.0, 0.0], np.eye(2)), (0.5, [2.0, 0.0], np.eye(2))])
    b = _gmm([(0.5, [0.0, 1.0], np.eye(2)), (0.5, [2.0, 1.0], np.eye(2))])
    cost = build_cost_matrix(a, b)
    assert cost.shape == (2, 2)
    wa = np.array([0.5, 0.5])
    greedy = greedy_transport(wa, wa, cost)
    assert greedy == pytest.approx(1.0)
    if ot is not None:
        assert ot.emd2(wa, wa, cost) == pytest.approx(greedy)


def test_arsenal_score_reads_the_pitcher_scale_at_call_time(monkeypatch):
    import similarity.engines.pitcher as pitcher
    from similarity.engines.arsenal_distance import arsenal_distance

    a = _gmm([(1.0, [0.0, 0.0], np.eye(2))])
    b = _gmm([(1.0, [3.0, 4.0], np.eye(2))])
    monkeypatch.setattr(pitcher, "ARSENAL_SCALE", 2.5)
    assert pitcher.arsenal_score(a, b) == pytest.approx(np.exp(-arsenal_distance(a, b) / 2.5))
    assert pitcher.arsenal_score(a, _gmm([])) == 0.0
