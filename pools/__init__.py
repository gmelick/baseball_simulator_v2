"""Build the play pools in DuckDB ``sim.*``, the real plays the draws sample. The files, by step:

- 1 choose: ``choose_seasons``: the pool window (the four newest seasons), the recency
  reference season and the incremental-rebuild gate (the seasons whose source or builder
  changed).
- 2 weight: ``weight_by_recency``: the recency weight of a row's season; the re-weight of
  the kept seasons to a new reference season.
- 3 replace: ``replace_pool_rows``: the delete and the insert of a pool's seasons, in one
  transaction (the pools' transaction, SIM-661).
- 4 label: ``label_game_state``: the SQL of the base state and the score margin that a
  builder's insert writes into each row.
- 5 record: ``record_builds``: the builder version, and the build record of each pool and
  season in ``sim.pool_build_metadata``.
- The six pool builders, in the order ``profiles.build_profiles.build_all`` calls them:
  ``build_pitch_pool`` (``sim.pitch_pool``), ``build_batted_ball_pool``
  (``sim.outcome_pool``, from the pitch pool), ``build_stolen_base_pool``
  (``sim.stolen_base_pool``), ``build_steal_opportunity_pool``
  (``sim.steal_opportunity_pool``, with the pickoff rows), ``build_advancement_pool``
  (``sim.advancement_opportunity_pool``, from the batted-ball pool) and ``build_ibb_rates``
  (``sim.ibb_rates``, over the pool window).

Beside the chain: ``check_pool_labels`` solves the pitch pool's count chain and compares it
with real plate appearances.

The build runs after the profiles (``profiles/``), because the stolen-base pool reads the
profile tables. The steps after are ``similarity/`` and ``bundle/``. The plate-appearance
situations are not a pool: ``profiles/build_at_bat_situations.py`` builds them.
"""
