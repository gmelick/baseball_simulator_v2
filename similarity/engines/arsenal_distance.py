"""The W₂ distance between two pitchers' pitch mixtures.

Each pitcher-season's arsenal is a GMM (a Gaussian mixture model: one Gaussian per pitch
cluster). The W₂ distance (the Wasserstein-2 distance: the least cost to move one mixture
onto the other) solves an optimal transport between the components of the two mixtures.
The cost to move component i onto component j is their squared Bures-Wasserstein distance
(the closed-form W₂² between two Gaussians), which reads the full covariance.

The POT library (Python Optimal Transport) solves the transport. requirements.txt installs
it, but the import stays optional, so the module imports on a host without POT. Without
POT, :func:`arsenal_distance` uses a greedy transport instead.

The pitcher engine turns a distance into a score (``arsenal_score`` in
``similarity/engines/pitcher.py``), and ``ArsenalCache`` keeps each distance once.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray
from scipy.linalg import sqrtm

if TYPE_CHECKING:
    from similarity.engines.pitcher import GMMModel

try:  # pragma: no cover
    import ot

    _POT_AVAILABLE = True
except ImportError:  # pragma: no cover
    ot = None  # type: ignore[assignment]
    _POT_AVAILABLE = False


def bures_wasserstein_sq(
    m1: NDArray,
    C1: NDArray,
    m2: NDArray,
    C2: NDArray,
) -> float:
    """The squared Bures-Wasserstein distance between N(m1, C1) and N(m2, C2)::

        W₂² = ||m1 - m2||² + Tr(C1 + C2 - 2 (C1^½ C2 C1^½)^½)

    This is the closed-form W₂² between two multivariate Gaussians, with the matrix
    square root of ``scipy.linalg.sqrtm``. Rounding can give ``sqrtm`` a tiny imaginary
    part: the function keeps the real part, and clamps the result at 0.
    """
    mean_diff_sq = np.sum((m1 - m2) ** 2)

    C1_sqrt = sqrtm(C1)
    if np.iscomplexobj(C1_sqrt):
        C1_sqrt = C1_sqrt.real

    inner = C1_sqrt @ C2 @ C1_sqrt

    inner_sqrt = sqrtm(inner)
    if np.iscomplexobj(inner_sqrt):
        inner_sqrt = inner_sqrt.real

    trace_term = np.trace(C1) + np.trace(C2) - 2.0 * np.trace(inner_sqrt)

    # Rounding can push a near-zero distance below 0.
    return float(max(mean_diff_sq + trace_term, 0.0))


def build_cost_matrix(
    gmm_a: GMMModel,
    gmm_b: GMMModel,
) -> NDArray[np.float64]:
    """The |K_a| × |K_b| cost matrix: entry (i, j) is the squared Bures-Wasserstein
    distance between component i of gmm_a and component j of gmm_b."""
    n_a = len(gmm_a.components)
    n_b = len(gmm_b.components)
    cost = np.zeros((n_a, n_b), dtype=np.float64)

    for i, ca in enumerate(gmm_a.components):
        for j, cb in enumerate(gmm_b.components):
            cost[i, j] = bures_wasserstein_sq(
                ca.mean,
                ca.covariance,
                cb.mean,
                cb.covariance,
            )
    return cost


def arsenal_distance(gmm_a: GMMModel, gmm_b: GMMModel) -> float:
    """The W₂ distance between two GMMs.

    The function solves the optimal transport problem::

        min_T Σ_ij T_ij · C_ij   subject to   T · 1 = weights_a,   Tᵀ · 1 = weights_b

    where C_ij is the squared Bures-Wasserstein distance between the components. It
    returns the square root of the least cost (W₂, not W₂²), or inf when either GMM has
    no component.
    """
    if not gmm_a.components or not gmm_b.components:
        return float("inf")

    cost = build_cost_matrix(gmm_a, gmm_b)
    weights_a = np.array([c.weight for c in gmm_a.components], dtype=np.float64)
    weights_b = np.array([c.weight for c in gmm_b.components], dtype=np.float64)

    # The weights should sum to 1 already; normalize them to be safe.
    weights_a /= weights_a.sum()
    weights_b /= weights_b.sum()

    if ot is not None:
        # The exact transport: POT's linear-program solver.
        transport_cost = ot.emd2(weights_a, weights_b, cost)
    else:
        transport_cost = greedy_transport(weights_a, weights_b, cost)

    return float(np.sqrt(max(transport_cost, 0.0)))


def greedy_transport(
    wa: NDArray,
    wb: NDArray,
    cost: NDArray,
) -> float:
    """A greedy transport, for a host without POT.

    The function takes the (i, j) pairs from the cheapest up, and moves as much mass as
    both sides still hold. The result is not optimal, but it is close for a few
    components.
    """
    wa = wa.copy()
    wb = wb.copy()
    total_cost = 0.0

    n_a, n_b = cost.shape
    entries = []
    for i in range(n_a):
        for j in range(n_b):
            entries.append((cost[i, j], i, j))
    entries.sort()

    for c, i, j in entries:
        if wa[i] <= 0 or wb[j] <= 0:
            continue
        transfer = min(wa[i], wb[j])
        total_cost += transfer * c
        wa[i] -= transfer
        wb[j] -= transfer

    return total_cost
