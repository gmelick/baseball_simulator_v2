"""The live service's settings: the MLB socket address, the poll and reconnect
intervals, the cache lifetimes, the re-simulation cooldown and the odds cadences.
"""

from __future__ import annotations

from zoneinfo import ZoneInfo

MLB_WS_TEMPLATE = "wss://ws.statsapi.mlb.com/api/v1/game/push/subscribe/gameday/{game_pk}"


#: The schedule poll asks for each game's probable pitchers and posted
#: lineups, so the pre-game odds cycle knows whose props to store before a game
#: has a live feed (``teams.<side>.probablePitcher``, ``lineups.<side>Players``).
SCHEDULE_HYDRATE = "probablePitcher,lineups"


SCHEDULE_POLL_S = 30  # how often to check for newly-live games


#: The league's day turns over in Eastern time.
_EASTERN = ZoneInfo("America/New_York")


WS_RECONNECT_BASE = 2.0  # base seconds for WS reconnect backoff


WS_RECONNECT_MAX = 60.0  # cap on WS reconnect backoff


HTTP_TIMEOUT_S = 10  # the per-request timeout of the MLB reads


REDIS_TTL_LIVE_S = 60  # cache TTL for live game states


REDIS_TTL_DONE_S = 3600  # cache TTL for completed game states


# The per-game cooldown of the manual /resimulate endpoint: generous enough
# for a user who re-simulates, reads the result and re-simulates again, tight
# enough that spam cannot queue dozens of 100-iteration runs.
RESIM_COOLDOWN_S = 10


#: The cadence of a live game's odds load, per game. The socket signals on every
#: pitch; the lines move far more slowly, and one load reads every market of every
#: player. The dedup hash (migration 0013) collapses a snapshot that did not change.
LIVE_ODDS_CADENCE_S = 60


#: The cadence of the pre-game odds load, per game. The schedule poll
#: runs every 30 seconds for every game of the day. Pre-game lines move slowly,
#: so a game in the ``Preview`` state reads the vendor at most once every ten
#: minutes. A live game keeps LIVE_ODDS_CADENCE_S.
PREGAME_ODDS_CADENCE_S = 600


#: The near-start window. Closing lines move most in the last minutes,
#: so once the scheduled start is this close (or past, while the game waits in
#: ``Preview``), the pre-game load reads the vendor every
#: PREGAME_NEAR_START_CADENCE_S instead. The live marker promotes the last row
#: fetched before first pitch, so that row is then at most a minute old.
PREGAME_NEAR_START_WINDOW_S = 900


#: The pre-game cadence inside the near-start window: the live cadence.
PREGAME_NEAR_START_CADENCE_S = LIVE_ODDS_CADENCE_S
