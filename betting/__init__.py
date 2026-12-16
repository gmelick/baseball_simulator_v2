"""The betting layer: the odds from BettingPros, their checks and load, and the pricing.

- :mod:`betting.markets`: our market names and book labels.
- :mod:`betting.bettingpros.match_games`: the pure rules that match an MLB game to its
  BettingPros event.
- :mod:`betting.bettingpros.fetch_odds`: read the game and its odds, match the event, and
  build one row per book.
- :mod:`betting.validate_odds`: the checks a row must pass before it is stored.
- :mod:`betting.load_odds_to_db`: write the rows, and stamp the closing line.
- :mod:`betting.historical_loader`: load the odds of finished games (the nightly pass, backfills).
- :mod:`betting.pricing`: no-vig probabilities, the edge, the expected value, the signal.
"""
