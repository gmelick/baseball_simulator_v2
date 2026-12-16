"""The weighted kernel every profile engine scores a sub-score with, and the z-score it reads.

A kernel is a Gaussian (an RBF: a score that falls off as a bell curve with the distance
between two vectors). A sub-score's features arrive as z-scores, and the kernel turns
their distance into a score from 0 to 1:

    K(x, y) = exp(-γ · d²),   γ = 1 / (2σ²)

σ (sigma) is the kernel's bandwidth. A :class:`Kernel` holds σ, γ and the feature
weights; the functions below compute the score. Three forms of d² exist, and they stay
apart because they give different numbers:

- **The weighted form** (:func:`kernel_score`, :func:`kernel_scores`):
  d² = Σ w_i (x_i − y_i)², with the weights summing to 1. A missing (NaN) gap counts
  as zero distance. The batter, fielder, catcher, manager and both steal engines use it.
- **The masked form** (:func:`masked_kernel_score`, :func:`masked_kernel_scores`): the
  same sum over the features both sides have, divided by their weight. A missing feature
  drops out of the distance instead of reading as an exact match. The advancement-runner
  engine uses it.
- **The mean form** (:func:`mean_kernel_score`, :func:`mean_kernel_scores`):
  d² = the mean of (x_i − y_i)², with no weights. A NaN gap counts as zero. The
  pitcher's command sub-score uses it. With equal weights the weighted form gives the
  same value, but its last digit can differ: it sums w·d² where this form divides the
  sum of d² once.

The weights sum to 1, not to the feature count: the exponent is the weighted AVERAGE
squared distance per feature, so a sub-score's typical score does not depend on how
many features it has.

The z-score functions turn a raw feature vector into the kernel's input: the gap from
the population mean, in population standard deviations. The engines' normalizers fit
and apply them, one pair of mean and standard deviation per feature group.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True, slots=True, eq=False)
class Kernel:
    """One sub-score's kernel: the bandwidth σ, γ = 1 / (2σ²), and the feature weights.

    ``weights`` sums to 1. It is ``None`` for the mean form, which weighs every
    feature the same.
    """

    sigma: float
    gamma: float
    weights: NDArray[np.float64] | None = None


def weighted_kernel(sigma: float, reliability_weights: NDArray[np.float64]) -> Kernel:
    """A kernel with per-feature reliability weights, scaled to sum to 1.

    The reliability weights give more pull to the features that stabilize sooner
    (they carry more true-talent signal). Weights that sum to 0 or less become equal
    weights.
    """
    gamma = 1.0 / (2.0 * sigma**2)
    total = reliability_weights.sum()
    if total > 0:
        weights = reliability_weights / total
    else:
        weights = np.ones_like(reliability_weights) / len(reliability_weights)
    return Kernel(sigma=sigma, gamma=gamma, weights=weights)


def mean_kernel(sigma: float = 1.0) -> Kernel:
    """A kernel of the mean form: no weights."""
    return Kernel(sigma=sigma, gamma=1.0 / (2.0 * sigma**2))


# ---------------------------------------------------------------------------
# The weighted form: a NaN gap counts as zero distance
# ---------------------------------------------------------------------------


def kernel_score(kernel: Kernel, x: NDArray, y: NDArray) -> float:
    """The weighted kernel between two vectors."""
    diff = x - y
    diff = np.nan_to_num(diff, nan=0.0)
    dist_sq = np.dot(kernel.weights * diff, diff)
    return float(np.exp(-kernel.gamma * dist_sq))


def kernel_scores(kernel: Kernel, query: NDArray, candidates: NDArray) -> NDArray[np.float64]:
    """The weighted kernel between one query and each candidate row; shape (n_candidates,)."""
    diff = candidates - query[np.newaxis, :]
    diff = np.nan_to_num(diff, nan=0.0)
    dist_sq = np.sum(kernel.weights[np.newaxis, :] * diff**2, axis=1)
    return np.exp(-kernel.gamma * dist_sq)


# ---------------------------------------------------------------------------
# The masked form: a feature missing on either side drops out
# ---------------------------------------------------------------------------


def masked_kernel_score(kernel: Kernel, x: NDArray, y: NDArray) -> float:
    """The masked kernel between two vectors.

    The sums run over the features both sides have. A pair with no feature in common
    scores 1.0 (an empty distance).
    """
    diff = x - y
    present = np.isfinite(diff)
    d2 = np.where(present, diff * diff, 0.0)
    wsum = float((kernel.weights * present).sum())
    dist_sq = float((kernel.weights * d2).sum()) / max(wsum, 1e-12)
    return float(np.exp(-kernel.gamma * dist_sq))


def masked_kernel_scores(
    kernel: Kernel, query: NDArray, candidates: NDArray
) -> NDArray[np.float64]:
    """The masked kernel between one query and each candidate row; shape (n_candidates,)."""
    diff = candidates - query[np.newaxis, :]
    present = np.isfinite(diff)
    d2 = np.where(present, diff * diff, 0.0)
    wsum = (kernel.weights[np.newaxis, :] * present).sum(axis=1)
    dist_sq = (kernel.weights[np.newaxis, :] * d2).sum(axis=1) / np.maximum(wsum, 1e-12)
    return np.exp(-kernel.gamma * dist_sq)


# ---------------------------------------------------------------------------
# The mean form: no weights; a NaN gap counts as zero
# ---------------------------------------------------------------------------


def mean_kernel_score(kernel: Kernel, x: NDArray, y: NDArray) -> float:
    """The mean-form kernel between two vectors, in [0, 1]."""
    diff = x - y
    diff = np.nan_to_num(diff, nan=0.0)
    mean_dist_sq = np.dot(diff, diff) / len(diff)
    return float(np.exp(-kernel.gamma * mean_dist_sq))


def mean_kernel_scores(kernel: Kernel, query: NDArray, candidates: NDArray) -> NDArray[np.float64]:
    """The mean-form kernel between one query and each candidate row; shape (n_candidates,)."""
    diff = candidates - query[np.newaxis, :]
    diff = np.nan_to_num(diff, nan=0.0)
    n_features = diff.shape[1]
    mean_dist_sq = np.sum(diff**2, axis=1) / n_features
    return np.exp(-kernel.gamma * mean_dist_sq)


# ---------------------------------------------------------------------------
# The z-score the kernels read
# ---------------------------------------------------------------------------


def fit_zscore(vecs: list[NDArray]) -> tuple[NDArray, NDArray]:
    """The mean and the standard deviation of each feature over ``vecs``, NaN-aware.

    A feature with no spread gets a standard deviation of 1.
    """
    mat = np.array(vecs, dtype=np.float64)
    m = np.nanmean(mat, axis=0)
    s = np.nanstd(mat, axis=0)
    s[s == 0] = 1.0
    return m, s


def fit_zscore_measured(vecs: list[NDArray]) -> tuple[NDArray, NDArray]:
    """:func:`fit_zscore`, with a mean of 0 and a standard deviation of 1 for a feature no
    vector measured.

    A column with no finite value (the Savant feature on a database without the Savant
    load) would give NaN statistics and a numpy warning.
    """
    mat = np.array(vecs, dtype=np.float64)
    measured = np.isfinite(mat).any(axis=0)
    m = np.zeros(mat.shape[1], dtype=np.float64)
    s = np.ones(mat.shape[1], dtype=np.float64)
    if measured.any():
        m[measured] = np.nanmean(mat[:, measured], axis=0)
        s[measured] = np.nanstd(mat[:, measured], axis=0)
    s[s == 0] = 1.0
    return m, s


def zscore(vec: NDArray, mean: NDArray | None, std: NDArray | None) -> NDArray:
    """The z-scores of one vector; a NaN becomes 0, the population mean.

    Before the fit (``mean`` is None) the vector passes through unchanged.
    """
    if mean is None:
        return vec
    return np.nan_to_num((vec - mean) / std, nan=0.0)


def zscore_keep_nan(vec: NDArray, mean: NDArray | None, std: NDArray | None) -> NDArray:
    """The z-scores of one vector; a NaN stays NaN, for the masked kernel to drop.

    Before the fit (``mean`` is None) the vector passes through unchanged.
    """
    if mean is None:
        return vec
    return (vec - mean) / std
