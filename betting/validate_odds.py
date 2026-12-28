"""The load guard: it refuses an odds row that cannot be one bet.

The one load path (:func:`betting.load_odds_to_db.keep_rows`) calls :func:`check_row` on
every priced row before the write. It logs a refused row, skips it, and counts it
in a :class:`RefusalTally`. The API's stored-odds read calls :func:`check_row`
again. The module does no I/O.

An implied probability is the chance a price stands for: 100 / (price + 100)
for a plus price, -price / (-price + 100) for a minus price. The sum over the
sides of one market is 1 plus the vig (the vig: the book's margin).

The rules, in the order of the checks. The comment on each limit below gives its value
and the reason for it; the audit docs ``docs/audit/2026-09-25-sim555-*.md`` hold the evidence.

* ``zero_price``: a price of 0, the vendor's placeholder for a price a book does not offer.
* ``missing_side``: a side has no price, or a total has no line.
* ``spread_size``: a run line with spreads of two sizes (-1 / +1.5). No book posts that pair.
* ``equal_spreads_priced_like_a_pair``: equal non-zero spreads priced like one book's pair.
* ``f5_win_or_tie``: a first-five "+0.5 / +0.5" pair that implies a first-inning tie rate.
* ``total_line_mismatch``: an over and an under at two different lines.
* ``f5_total_first_inning_line``: a first-five total of both teams at a first-inning line.
* ``team_total_placeholder_line``: a full-game team total at a placeholder line.
* ``f5_first_inning_team_prices``: a first-five moneyline with no tie price whose two
  team prices are those of a first-inning three-way bet.
* ``f5_tie_price``: a first-five tie at a first-inning tie price.
* ``three_way_sum_below_one``: a three-way row that sells every outcome for less than the stake.
* ``three_way_two_way_team_prices``: a three-way row whose two team prices are those of
  the bet that refunds a tie.
* ``three_way_sum_above_max``: a three-way row that adds to more than a real one does.
* ``late_closing_stamp``: a closing row stamped well after the start. That is an in-play line.
* ``stamped_before_postponement``: a row of a made-up game, stamped no later than the
  postponed original start. It prices the game not played. The provider must set
  ``postponed_start``; a row without it is not checked.

A three-way row is a first-inning or first-five moneyline with a tie price.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping
from datetime import timedelta
from typing import Any, Literal, NamedTuple, get_args

from betting.markets import (
    GAME_MARKET_KIND,
    GAME_MARKET_SEGMENT,
    GAME_ODDS_FIELDS,
    GAME_PRICE_FIELDS,
    PROP_ODDS_FIELDS,
    PROP_PRICE_FIELDS,
)
from betting.pricing import implied_prob_from_american
from ingest.convert_values import to_utc

#: Equal non-zero spreads whose prices add inside this band are one book's mislabelled pair.
#: Two real bets add to far more.
PAIR_PRICE_BAND = (1.00, 1.10)

#: The highest implied probability of a first-five tie (the real rate is 0.152).
#: Above it, the price is a first-inning tie price.
F5_TIE_IMPLIED_MAX = 0.35

#: A first-five "+0.5 / +0.5" pair adds to 1 + P(tie) + the vig.
#: Above this sum, the pair implies a first-inning tie.
F5_WIN_OR_TIE_SUM_MAX = 1.40

#: The lowest sum of the two team prices of a first-five moneyline with no tie price.
#: A first-five three-way pair adds to about 0.92 and a tie-refunded pair to about 1.06.
#: The team prices of a first-inning three-way bet add to about 0.51.
F5_TEAM_SUM_MIN = 0.75

#: The lowest sum of a three-way row. The 0.02 below 1.00 spares the near-fair
#: prices of the exchanges and the prediction markets.
THREE_WAY_SUM_MIN = 0.98

#: The highest sum of a three-way row. A real row adds to 1.02-1.15; a two-way pair
#: beside a tie price adds to more.
THREE_WAY_SUM_MAX = 1.18

#: The two team prices of a three-way row add to less than this.
#: At or above it, they are the prices of a bet that refunds a tie.
THREE_WAY_TEAM_SUM_MAX = 1.00

#: A first-five total of both teams at this line or below is a first-inning total.
#: A real one sits at 3.5-6.5.
F5_TOTAL_LINE_MAX = 1.5

#: A full-game team total at this line or below is a placeholder, not a bet. The 2024
#: census found it in opening rows and in seven closing rows of the vendor's blend.
#: A line of 1.5 is a real alternate line.
TEAM_TOTAL_LINE_MAX = 1.0

#: How long after the scheduled start a closing row may be stamped. A made-up game's row
#: is refused up to the same time after its postponed start: the minutes cover the
#: vendor's snapshot at the original start time.
CLOSING_STAMP_GRACE = timedelta(minutes=15)

#: The name of a rule, in the order of the checks, grouped by the market kind it checks.
Rule = Literal[
    "zero_price",
    "missing_side",
    "spread_size",
    "equal_spreads_priced_like_a_pair",
    "f5_win_or_tie",
    "total_line_mismatch",
    "f5_total_first_inning_line",
    "team_total_placeholder_line",
    "f5_first_inning_team_prices",
    "f5_tie_price",
    "three_way_sum_below_one",
    "three_way_two_way_team_prices",
    "three_way_sum_above_max",
    "late_closing_stamp",
    "stamped_before_postponement",
]

#: Every rule name, in the order of :data:`Rule`.
RULES: tuple[Rule, ...] = get_args(Rule)


class Refusal(NamedTuple):
    """Why the load guard refused a row."""

    rule: Rule
    message: str  # the reason in plain English, with the numbers


def has_price(row: Mapping[str, Any]) -> bool:
    """True when a game or prop row carries at least one price or line.

    A row with none is not a quote: the loaders skip it without a log line.
    """
    fields = GAME_ODDS_FIELDS if row.get("prop_stat") is None else PROP_ODDS_FIELDS
    return any(row.get(f) is not None for f in fields)


def _check_zero_price(row: Mapping[str, Any]) -> Refusal | None:
    """Refuse a row with a price of 0.

    BettingPros sends 0 as a placeholder for a price a book does not offer. No
    American price is 0, so the row has no real price on that side.
    """
    for field in GAME_PRICE_FIELDS if row.get("prop_stat") is None else PROP_PRICE_FIELDS:
        value = row.get(field)
        if value is not None and float(value) == 0.0:
            return Refusal("zero_price", f"{field} is 0, the vendor's placeholder for no price")
    return None


def _check_runline(row: Mapping[str, Any], segment: str | None) -> Refusal | None:
    hs, as_ = row.get("home_spread"), row.get("away_spread")
    hml, aml = row.get("home_spread_ml"), row.get("away_spread_ml")
    if hs is None or as_ is None or hml is None or aml is None:
        return Refusal("missing_side", "a side of the run line is missing")
    hs, as_ = float(hs), float(as_)
    if abs(hs) != abs(as_):
        return Refusal("spread_size", f"spreads of different size ({hs:+g} / {as_:+g})")
    total = implied_prob_from_american(hml) + implied_prob_from_american(aml)
    if hs == as_ != 0 and PAIR_PRICE_BAND[0] <= total <= PAIR_PRICE_BAND[1]:
        return Refusal(
            "equal_spreads_priced_like_a_pair",
            f"equal spreads ({hs:+g} / {as_:+g}) priced like a pair: "
            f"the implied probabilities add to {total:.3f}",
        )
    if segment == "f5" and hs == as_ == 0.5 and total > F5_WIN_OR_TIE_SUM_MAX:
        return Refusal(
            "f5_win_or_tie",
            f"a first-five win-or-tie pair (+0.5 / +0.5) whose implied probabilities add "
            f"to {total:.3f}: it implies a first-inning tie",
        )
    return None


def _check_total(row: Mapping[str, Any], market: str | None) -> Refusal | None:
    """Check a total, a yes / no market or a prop (``market`` is ``None`` for a prop)."""
    line = row.get("line") if market is None else row.get("total_line")
    if row.get("over_ml") is None or row.get("under_ml") is None or line is None:
        return Refusal("missing_side", "a side or the line of the total is missing")
    if "over_line" in row and "under_line" in row:
        over_line, under_line = row.get("over_line"), row.get("under_line")
        if over_line != under_line:
            return Refusal(
                "total_line_mismatch",
                f"the over and the under at different lines ({over_line} / {under_line})",
            )
    if market == "f5_total" and float(line) <= F5_TOTAL_LINE_MAX:
        return Refusal(
            "f5_total_first_inning_line",
            f"a first-five total at {float(line):g}: a first-inning total under the "
            "first-five label (a real first-five total sits at 3.5 or above)",
        )
    if market in ("team_total_home", "team_total_away") and float(line) <= TEAM_TOTAL_LINE_MAX:
        return Refusal(
            "team_total_placeholder_line",
            f"a full-game team total at {float(line):g}: a placeholder line, not a bet "
            "(a real one sits at 1.5 or above)",
        )
    return None


def _check_moneyline(row: Mapping[str, Any], segment: str | None) -> Refusal | None:
    """Check a moneyline: the two team prices, and the tie price when the row has one."""
    home, away = row.get("home_ml"), row.get("away_ml")
    if home is None or away is None:
        return Refusal("missing_side", "a side of the moneyline is missing")
    teams = implied_prob_from_american(home) + implied_prob_from_american(away)
    draw = row.get("draw_ml")
    if draw is None:
        if segment == "f5" and teams < F5_TEAM_SUM_MIN:
            return Refusal(
                "f5_first_inning_team_prices",
                f"a first-five moneyline whose two team prices add to {teams:.3f}: "
                "the team prices of a first-inning three-way bet",
            )
        return None
    p_draw = implied_prob_from_american(draw)
    if segment == "f5" and p_draw > F5_TIE_IMPLIED_MAX:
        return Refusal(
            "f5_tie_price",
            f"a first-five tie at {float(draw):+g} implies {p_draw:.3f}: a first-inning tie price",
        )
    total = teams + p_draw
    if total < THREE_WAY_SUM_MIN:
        return Refusal(
            "three_way_sum_below_one",
            f"the three prices add to {total:.3f}: no book sells every outcome "
            "for less than the stake",
        )
    if teams >= THREE_WAY_TEAM_SUM_MAX:
        return Refusal(
            "three_way_two_way_team_prices",
            f"the two team prices alone add to {teams:.3f}: they are a two-way "
            "(tie-refunded) pair listed beside a separate tie price",
        )
    if total > THREE_WAY_SUM_MAX:
        return Refusal(
            "three_way_sum_above_max",
            f"the three prices add to {total:.3f}: a real three-way market adds to "
            f"at most {THREE_WAY_SUM_MAX:g}",
        )
    return None


def _check_stamp(row: Mapping[str, Any]) -> Refusal | None:
    if row.get("line_type") != "closing":
        return None
    stamp = to_utc(row.get("book_line_at"))
    start = to_utc(row.get("scheduled_start"))
    if stamp is None or start is None:
        return None
    if stamp > start + CLOSING_STAMP_GRACE:
        minutes = (stamp - start).total_seconds() / 60.0
        return Refusal(
            "late_closing_stamp",
            f"stamped {minutes:.0f} minutes after the scheduled start",
        )
    return None


def _check_postponement(row: Mapping[str, Any]) -> Refusal | None:
    """Refuse a made-up game's row stamped before the game it prices was made up.

    The rule checks a row of any line type. A row without a stamp is not checked.
    """
    postponed = to_utc(row.get("postponed_start"))
    stamp = to_utc(row.get("book_line_at"))
    if postponed is None or stamp is None or stamp > postponed + CLOSING_STAMP_GRACE:
        return None
    return Refusal(
        "stamped_before_postponement",
        f"stamped {stamp:%Y-%m-%d %H:%M} UTC, no later than 15 minutes after the postponed "
        f"original start {postponed:%Y-%m-%d %H:%M} UTC: the price of the game that was not "
        "played",
    )


def check_row(row: Mapping[str, Any]) -> Refusal | None:
    """The load guard's verdict on one row: a :class:`Refusal`, or ``None`` to keep it.

    The guard checks a prop row (it has ``prop_stat``) as a full-game total.
    It checks a game row by its market's kind and segment, then checks the stamp.
    The guard keeps a row with no price field; the writers skip such a row.
    """
    if not has_price(row):
        return None
    refusal = _check_zero_price(row)
    if refusal is not None:
        return refusal
    is_prop = row.get("prop_stat") is not None
    market = None if is_prop else str(row.get("market_type"))
    kind = "total" if market is None else GAME_MARKET_KIND.get(market)
    segment = None if market is None else GAME_MARKET_SEGMENT.get(market)
    if kind == "runline":
        refusal = _check_runline(row, segment)
    elif kind in ("total", "yes_no"):
        refusal = _check_total(row, market)
    elif kind in ("moneyline", "segment_moneyline"):
        refusal = _check_moneyline(row, segment)
    return refusal or _check_stamp(row) or _check_postponement(row)


class RefusalTally:
    """The load guard's verdicts in one run.

    A writer calls :meth:`record` for every row it checks.
    The loader prints :meth:`summary` at the end of a run.
    """

    def __init__(self) -> None:
        #: The number of rows the guard checked.
        self.offered = 0
        #: (rule, market, book) → the number of refused rows.
        self.counts: Counter[tuple[Rule, str, str]] = Counter()

    def record(self, refusal: Refusal | None, market: str, book: str) -> None:
        """Count one checked row, and its refusal when the guard refused it."""
        self.offered += 1
        if refusal is not None:
            self.counts[(refusal.rule, market, book)] += 1

    @property
    def refused(self) -> int:
        """The number of rows the guard refused."""
        return self.counts.total()

    @property
    def refused_share(self) -> float:
        """The refused share of the checked rows (0 when the guard checked none)."""
        return self.refused / self.offered if self.offered else 0.0

    def summary(self) -> str:
        """A multi-line summary: the total, then by rule, then market, then book."""
        lines = [
            f"guard refusals: {self.refused} of {self.offered} rows offered "
            f"({self.refused_share:.1%})"
        ]
        by_rule: dict[Rule, dict[str, dict[str, int]]] = {}
        for (rule, market, book), n in self.counts.items():
            by_rule.setdefault(rule, {}).setdefault(market, {})[book] = n
        for rule in sorted(by_rule, key=RULES.index):
            markets = by_rule[rule]
            lines.append(f"  {rule}: {sum(sum(b.values()) for b in markets.values())}")
            for market in sorted(markets):
                books = markets[market]
                lines.append(f"    {market}: {sum(books.values())}")
                for book in sorted(books, key=lambda b: (-books[b], b)):
                    lines.append(f"      {book}: {books[book]}")
        return "\n".join(lines)

    def warn_if_share_above(self, share: float, log: logging.Logger) -> None:
        """Log a warning when the refused share passes ``share``."""
        if self.refused_share > share:
            log.warning(
                "the odds guard refused %d of %d rows (%.1f%%), above the %.1f%% limit",
                self.refused,
                self.offered,
                100.0 * self.refused_share,
                100.0 * share,
            )
