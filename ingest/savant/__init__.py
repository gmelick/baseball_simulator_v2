"""Load the Baseball Savant numbers that no pitch row holds. The files, in run order:

- The nightly run: ``load_nightly``. It loads what the database lacks of the three below.
- The three runs by hand, each one command: ``load_leaderboards`` (every board of the
  registry, one table per board), ``load_pitch_tracking`` (the per-pitch swing and arm
  numbers, day by day) and ``load_sprint_speed`` (one row per player-season).
- 1 find: ``find_missing_savant``: the days and the seasons to load.
  ``board_registry``: every board, its address, its season parameter and the columns it
  fills.
- 2 fetch: ``fetch_savant``: the CSV read of a board, of a day's pitches and of the
  sprint speeds; the JSON that a Savant page embeds.
- 4 check: ``check_savant_rows``: the season a row carries, typed values, a known
  player, a day cut short.
- 5 write: ``write_savant_rows``: the upsert statement of each table and the batch write.
"""
