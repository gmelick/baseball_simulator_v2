"""Step 7: fit the similarity engines' constants (``make calibrate``).

- ``run_fit.py``: the command, and ``fit_all_engines``, which runs the fits in order.
- ``fit_shared.py``: the fits every engine shares (the kernel sigma, the arsenal
  anchor, the empirical-Bayes prior, the reliability weights), the column probe and
  the z-scoring.
- ``batter.py``, ``pitcher.py``, ``fielder.py``, ``baserunner.py``, ``catcher.py``,
  ``baserunner_steal.py``, ``pitcher_steal.py``, ``manager.py``: one fit function per
  engine, each reading that engine's profiles.
- ``write_report.py``: ``CalibrationReport``, the fitted values and their JSON form.
"""
