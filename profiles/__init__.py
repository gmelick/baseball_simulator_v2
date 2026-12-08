"""Build each player's season profile in DuckDB ``derived.*``: the second step of the program.

The files, by step, in the order the recipe calls them:

- ``build_profiles``: the recipe (``build_all``) and the command
  (``python -m profiles.build_profiles``, the nightly rebuild).
- ``connection``: open the DuckDB file, attach Postgres read-only as ``pg``, apply the schema.
- 1 refuse: ``keep_one_cutoff``: refuse a build that would leave a profile table at two
  cutoffs.
- 2 clear: ``clear_seasons``: on a full rebuild, delete the seasons and keep the indexes.
- 3 build: ``build_park_factors``, ``build_pitcher_profiles``, ``build_batter_profiles``,
  ``build_running_game_profiles`` (the runners and the two steal tables) and
  ``build_manager_profiles``. ``read_sources`` holds the source readers they share.
- 4 fit: ``fit_arsenals`` (each pitcher's pitch mixture; the pitcher step calls it) and
  ``build_run_expectancy`` (the runs expected from each state of outs and bases).
- 5 score: ``score_catcher_pitches`` (framing, blocking, throwing), ``fit_play_models``
  (it fits the outfield catch model and the infield out model, then scores each play)
  and ``score_fielder_plays`` (double plays, bunts, first-base scoops, errors). Each
  function writes one temp table for step 6. ``field_geometry`` holds the distances,
  the hang times and the throw times; ``write_temp_tables`` holds the table writer.
- 6 aggregate: ``aggregate_fielder_seasons``, then ``aggregate_catcher_seasons``. Each
  first creates an empty placeholder for a temp table that step 5 did not write.
- 7 fill: ``fill_late_columns``: the uncaught third strike of the catcher rows. After the
  pools, the outfield arm block of the fielder rows, because it reads the advancement pool.
- Then the pools of ``pools/``, the intentional-walk rates and, last,
  ``build_at_bat_situations`` (a step-3 builder: the game state before each plate
  appearance).
- 8 stamp and 9 check run inside the builders, after the insert. ``keep_one_cutoff``
  stamps each table that carries ``asof_date`` at the cutoff. ``check_leakage`` checks
  that no source row is dated after the cutoff.
- 10 average: ``compute_league_averages``: the league-average rows. The command runs it
  after the recipe.

Shared: ``sql`` (the SQL fragments), ``constants`` (the sample floors, the priors and the
column orders of the positional inserts) and ``shrink_to_league`` (the thin-sample rule).

The step before is ``ingest/``. The steps after are ``similarity/`` and ``bundle/``.
"""
