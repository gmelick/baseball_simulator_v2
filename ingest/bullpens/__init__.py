"""Record which pitchers each team can use in each game. The files, by step:

- ``load_bullpen_availability``: the run and the command
  (``python -m ingest.bullpens.load_bullpen_availability``). It finds the games, calls
  the steps below, writes the rows and logs the counts.
- 2 fetch: ``fetch_rosters``: each game's date and teams; each team's roster and
  injured list on that date.
- 3 parse: ``compute_workload``: each pitcher's rest and recent pitches, from
  ``raw.pitches``.
- 4 check: ``decide_availability``: one row per pitcher, available or not, with the reason.

The run computes the workload (step 3) before it reads the rosters (step 2).
"""
