"""The profile build's sample floors, its shrinkage priors and the column orders of its inserts.

Shrinkage pulls a small sample toward the league average; a prior sets how hard. A
positional insert (an INSERT with no column list) matches the SELECT to the table by
position, so its last columns must come in a fixed order.
"""

from __future__ import annotations

# derived.baserunner_season_metrics takes a POSITIONAL insert (no column
# list), so Savant's baserunning columns go LAST, in this order, after
# ``asof_date``. The runner builder's SELECT appends them in ``XB_COLUMN_ORDER``, and a
# unit test holds the live table's tail to ``BASERUNNER_TAIL_COLUMNS``.
XB_COLUMN_ORDER: tuple[str, ...] = (
    "xb_opportunities",
    "xb_attempt_rate",
    "xb_expected_attempt_rate",
    "xb_attempt_rate_above_expected",
)
BASERUNNER_TAIL_COLUMNS: tuple[str, ...] = ("asof_date", *XB_COLUMN_ORDER)

# The sample floors (each matches its column's comment in the DuckDB schema).
MIN_PITCHER_PITCHES = 200
MIN_BATTER_PA = 100
MIN_RUNNER_ADV_OPPS = 20
MIN_RUNNER_SB_ATTEMPTS = 5
MIN_FIELDER_PLAYS = 50
MIN_CATCHER_SB_ATTEMPTS = 10
MIN_MANAGER_GAMES = 50
# The two steal tables' floors copy their engines' gates: MIN_STEAL_ATTEMPTS
# (the baserunner-steal engine) and MIN_BASERUNNER_EVENTS (the pitcher-steal
# engine). Each engine reads only the rows not flagged below its floor.
MIN_RUNNER_STEAL_ATTEMPTS = 10
MIN_PITCHER_BASERUNNER_EVENTS = 30

#: The chance count at which an outfielder's arm block repeats year to year
#: at about 0.5, measured on the advancement pool. The fielder model shares
#: this value as the prior of the arm group's shrinkage confidence (the weight
#: on the player's own figure): chances / (chances + 50).
ARM_ALPHA_PRIOR_CHANCES = 50

# derived.fielder_season_metrics takes a POSITIONAL insert (no column list),
# so Savant's outs above average and the outfield jump go LAST, in this order,
# after ``asof_date``. The fielder aggregate's SELECT appends them in
# ``OAA_JUMP_COLUMN_ORDER``, and a unit test holds the live table's tail to
# ``FIELDER_TAIL_COLUMNS``.
OAA_JUMP_COLUMN_ORDER: tuple[str, ...] = (
    "savant_oaa",
    "savant_oaa_per_100",
    "jump_reaction_ft",
    "jump_burst_ft",
    "jump_route_ft",
    "jump_plays",
)
FIELDER_TAIL_COLUMNS: tuple[str, ...] = ("asof_date", *OAA_JUMP_COLUMN_ORDER)

#: The play count at which the outfield jump's year-to-year repeat passes
#: 0.8. The fielder model shares this value as the prior of the jump
#: features' shrinkage confidence: plays / (plays + 25).
JUMP_ALPHA_PRIOR_PLAYS = 25


# The FIP (fielding-independent pitching) constant: one league-wide
# approximation for every season.
FIP_CONSTANT = 3.17

# The park factor's shrinkage toward league average (1.0): at
# ``sample_pa == PARK_PRIOR_PA`` the estimate is half the prior, half the park's own.
PARK_PRIOR_PA = 2000
