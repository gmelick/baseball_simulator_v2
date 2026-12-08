"""Load the posted starting lineups of the games that have not ended. The files, by step:

- ``load_posted_lineups``: parse the posted lineups (the feed's box, else the
  schedule's) and write them into ``raw.game_lineups``, with the players they need.
  The live service calls it for each game before first pitch and once after.
"""
