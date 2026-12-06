"""Pull a thin sample toward the league average: the one copy of the rule.

A thin sample is a player-season with few plays. Its own numbers are mostly noise, so the
rule blends them with the league average. The player's own value keeps the share
``n / (n + prior)``, and the league average takes the rest::

    share  = n / (n + prior)
    result = share * own + (1 - share) * league

``n`` is the size of the sample, in the unit the caller counts (pitches, plate appearances,
chances, games). ``prior`` is a sample size too: at ``n == prior`` the result sits halfway
between the own value and the league average. Each profile type passes its own prior.

The rule has two forms, and both give the same number:

* the rate form, :func:`shrink_to_league`, takes the own rate and the sample size;
* the count form, :func:`shrink_counts_to_league`, takes the own total (the rate times the
  sample size) and the sample size. :func:`shrink_counts_to_league_sql` is the count form
  as SQL text, for a statement that shrinks inside the database.

Each form keeps its own order of arithmetic, because the last digit of a float depends on
that order. A caller that held counts keeps the count form, so no stored value moves.

Two blends in the code are not this rule, because they do not pull toward a league average:
the fence line toward a park's published distance, and the win probability toward 0.5.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

__all__ = [
    "own_share",
    "shrink_counts_to_league",
    "shrink_counts_to_league_sql",
    "shrink_to_league",
]


def own_share(n: float, prior: float) -> float:
    """Return the share of the result that the player's own value keeps.

    The share is ``n / (n + prior)``: 0 with no plays, 0.5 at ``n == prior``, and near 1
    with many plays.
    """
    return n / (n + prior)


def shrink_to_league(
    own: ArrayLike,
    league: ArrayLike,
    n: float,
    prior: float,
) -> NDArray[Any]:
    """Blend own values with the league's: ``share * own + (1 - share) * league``.

    ``own`` and ``league`` are one value or arrays of one shape. The function changes
    neither.

    A missing value is a NaN:

    * a missing own value takes the league value;
    * a missing league value leaves the own value alone, because a value can shrink only
      toward an average that exists;
    * when both are missing, the result is missing.
    """
    share = own_share(n, prior)
    league_or_own = np.where(np.isnan(league), own, league)
    own_or_league = np.where(np.isnan(own), league_or_own, own)
    return share * own_or_league + (1.0 - share) * league_or_own


def shrink_counts_to_league(own_total: float, n: float, league: float, prior: float) -> float:
    """Return the count form of the rule: ``(own_total + prior * league) / (n + prior)``.

    ``own_total`` is the player's own total over the sample: his rate times ``n``. For a
    rate of events it is the count of events. The prior adds ``prior`` plays at the league
    rate. The function does not accept a missing value; the caller passes numbers.
    """
    return (own_total + prior * league) / (n + prior)


def shrink_counts_to_league_sql(own_total: str, n: str, league: str, prior: float) -> str:
    """Return :func:`shrink_counts_to_league` as a SQL expression.

    ``own_total``, ``n`` and ``league`` are SQL expressions that the caller trusts: column
    names or literals from our own code, never text from a request. ``prior`` is a number.
    """
    return f"({own_total} + {prior} * {league}) / ({n} + {prior})"
