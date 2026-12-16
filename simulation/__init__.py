"""simulation: set up a matchup, play its games, summarize the runs.

:mod:`simulation.simulate_matchup` is the one way in: a game id to a finished
batch. It calls the three steps in order.

* Step 9, set up the matchup: :mod:`simulation.setup` (the lineups, the pens,
  the game inputs, a start from a real plate appearance).
* Step 10, play the games: :mod:`simulation.make_workers` (what each worker
  builds once), :mod:`simulation.run_batch` (N games on the worker pool),
  :mod:`simulation.game` (one game, pitch by pitch) and :mod:`simulation.draws`
  (every draw).
* Step 11, summarize the runs: :mod:`simulation.outputs`.

Shared by every step: :mod:`simulation.game_state` (the game in progress),
:mod:`simulation.flags` (every ``SIM_*`` switch) and :mod:`simulation.vocabulary`
(the outcome names). :mod:`simulation.what_if` writes a user's managerial changes onto
a start state before the first simulated pitch. The API's what-if route runs the two games
with one seed.
"""
