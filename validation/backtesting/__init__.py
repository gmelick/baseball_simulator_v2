"""Offline validation harnesses: walk-forward backtests on in-memory data.

:mod:`validation.backtesting.recency_walk_forward` checks whether the recency
weight improves an out-of-sample k-nearest-neighbour prediction of a scalar
outcome. It is small and reads plain in-memory data.

:mod:`validation.backtesting.backtester` scores probability distributions over
discrete outcomes: the expected calibration error (ECE, the gap between the
stated confidence and the hit rate), the Brier score (the mean squared error
of the probability vector), the log-loss and the reliability curve. It also
runs a walk-forward ablation against a league-average baseline, on the folds
of :func:`validation.backtesting.recency_walk_forward.walk_forward_folds`.
Neither module reads a database, so the unit tests run both on synthetic data.

The package re-exports nothing: import each name from its module.
"""
