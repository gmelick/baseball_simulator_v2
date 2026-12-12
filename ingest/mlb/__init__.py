"""The MLB Stats API: the one client, the schedule and one game's feed.

- ``client``: every GET to the league, with retries; ``LeagueFeed`` for the async readers.
- ``schedule``: parse the schedule; the card state of a game; which entry of a moved
  game was played.
- ``game_feed``: parse one game's feed for the game page: the line score, the box, the
  plays and the state at any plate appearance.

The loaders, the API, the live service and the odds matcher read these modules.
"""
