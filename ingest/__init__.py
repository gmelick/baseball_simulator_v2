"""Get the real data into the Postgres ``raw.*`` tables: the first step of the program.

Every loader runs the same six steps: find what to load, fetch it, parse it, check it,
write it, and record what happened. Inside a folder, each file is one step.

- :mod:`ingest.mlb`: the MLB Stats API client, the schedule and the per-game feed.
- :mod:`ingest.games`: load each finished game's pitches, plays, lineups, venue and box score.
- :mod:`ingest.bullpens`: record which pitchers each team can use in each game.
- :mod:`ingest.parks`: load the fence distances and fill the missing venues.
- :mod:`ingest.savant`: load the Baseball Savant leaderboards, pitch tracking and sprint speed.
- :mod:`ingest.convert_values`: the value converters every loader shares.
- :mod:`ingest.command_log`: the log format the load commands share.

The next steps are the profiles (``profiles/``), the pools (``pools/``), the similarity
engines, the bundle, the simulation and the outputs.
"""
