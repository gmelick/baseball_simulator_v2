"""The betting layer: the odds from BettingPros, their checks and load, and the pricing.

- :mod:`betting.markets`: our market names and book names.
- :mod:`betting.bettingpros.fetch_odds`: read the game and its odds, match the event, and
  build one row per book.
- :mod:`betting.validate_odds`: the checks a row must pass before it is stored.
- :mod:`betting.load_odds_to_db`: write the rows, and stamp the closing line.
- :mod:`betting.find_prop_roles`: the players whose props a game needs, and their roles.
- :mod:`betting.load_current_odds`: load one game's odds now (the live service).
- :mod:`betting.historical_loader`: load the closing odds of finished games.
- :mod:`betting.pricing`: no-vig probabilities, the edge, the expected value, the signal.
"""
