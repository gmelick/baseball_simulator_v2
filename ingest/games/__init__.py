"""Load each finished game into the Postgres ``raw.*`` tables. The files, by step:

- ``load_games``: the recipe for one game, the loop over a schedule and the command
  (``python -m ingest.games.load_games``, the 07:00 UTC job). Its docstring gives the
  order in which the recipe calls the steps.
- 1 find: ``find_missing_games``: the Final games of the schedule; the games already
  loaded; the games given up.
- 2 fetch: ``fetch_game``: every read, with the loader's retry policy.
- 3 parse: ``parse_pitches`` (one row per pitch), ``parse_play_events`` (pickoffs,
  balks, intentional walks), ``parse_game_details`` (status, venue, weather, lineups),
  ``parse_box_score`` (the official box, the pen listing).
- 4 check: ``check_pitch_rows``: convert each value; flag a row or refuse it.
- 5 write: ``write_parent_rows`` (venue, teams, players, managers, the game row, the
  lineups, the box score), ``write_box_score``, ``write_game_rows`` (pitches, play
  events, the refused rows). The recipe writes the parent rows before it checks the
  pitch rows.
- 6 record: ``record_outcome``: loaded, failed or given up; the freshness record; the
  run's counts.
- ``connection``: the Postgres connections of one run.

Run by hand: ``backfill_box_scores`` (the box score of older games), ``repair_games``
(reload the games with a gap), ``reload_seasons`` (reload whole seasons, resumable).
"""
