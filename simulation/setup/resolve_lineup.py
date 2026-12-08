"""simulation.setup.resolve_lineup — the lineup and substitution resolver.

WHAT THIS IS
============
This module reads a game's lineups from Postgres and builds the
:class:`GameState` (``simulation.game_state``) the loop starts from.  The
state's lineup fields are *ordered batting orders plus a per-side slot
pointer*::

    away_lineup: list[int]       # away batting order (slot 1..9 -> player ids)
    home_lineup: list[int]       # home batting order
    away_lineup_slot: int = 0    # 0-based pointer into away_lineup
    home_lineup_slot: int = 0    # 0-based pointer into home_lineup
    batter_id: Optional[int]     # the batter due up (lineup[slot] for the offense)

The lineup data lives in **Postgres**:

  * ``raw.game_lineups`` — one row per (game_pk, team_id, player_id, sequence).
    ``sequence`` is 1 for the original entry and increments each time a batting
    slot changes occupant (a substitution); ``entered_inning`` /
    ``entered_at_bat`` record WHEN a sub entered; ``is_starter`` flags the
    player who started the game; ``pinch_role`` is 'PH'/'PR'/'DEF' for
    replacements; ``position_code`` is the position the player STARTED at;
    ``batting_order`` is the 1..9 slot (NULL for a pitcher who never bats in a
    lineup with a designated hitter).
  * ``raw.games`` — maps ``team_id`` to the home/away side and carries
    ``season`` (the pool season key on ``GameState``), the two managers and
    the game date.
  * ``raw.players`` — ``bats`` / ``throws`` give the batter hand and the
    pitcher throwing hand the draws filter on.
  * ``raw.game_player_stats`` — the official box score, which names each
    side's starting pitcher (``p_started``).

DESIGN — DB ACCESS IS SEPARATED FROM GAMESTATE BUILDING
=======================================================
So the GameState-building logic is unit-testable without a live DB, the module
is layered into three pieces:

  1. **Pure value types** (:class:`LineupSlot`, :class:`TeamLineup`,
     :class:`ResolvedLineup`) — no I/O.
  2. **Pure assembly** — :func:`resolve_lineup_from_rows` takes *canned rows*
     (the same dict shape asyncpg ``Record`` exposes) plus the team→side map and
     the hand map, applies the substitution rules, and returns a
     :class:`ResolvedLineup`.  :func:`build_game_state` maps a
     :class:`ResolvedLineup` into a :class:`GameState` via GameState's existing
     public constructor / fields only.  Neither touches a DB.
  3. **DB access** — :func:`fetch_game_sides`, :func:`fetch_lineup_rows`,
     :func:`fetch_box_starters` and :func:`fetch_player_hands` issue the
     asyncpg queries; the async orchestrator :func:`resolve_lineup` wires
     (3) -> (2).

A unit test drives layer (2) with a fake connection / canned rows; only an
integration test needs a live Postgres.

SUBSTITUTIONS
=============
For each batting-order slot the *current occupant* is the row with the highest
``sequence`` among the rows for that slot whose substitution had taken effect by
the requested point in time:

  * ``as_of_at_bat=None`` (default) -> the latest known occupant of every slot
    (whatever the most recent substitution left in place).
  * ``as_of_at_bat=N`` -> only substitutions with ``entered_at_bat <= N`` (or a
    NULL ``entered_at_bat``, treated as "in from the start") count, so a what-if
    simulation can rewind to the lineup as it stood at at-bat N.

The starter (``is_starter=TRUE``, ``sequence=1``) is the slot's occupant until a
later-sequence sub displaces it.  A pinch *runner* ('PR') does not change who is
*due up to bat* in that slot for the rest of the game — only PH / DEF / a new
position player does — but in ``raw.game_lineups`` every slot-occupant change is
a new row, so "highest applicable sequence wins" is the correct rule for the
*batting order* this resolver produces.  The current pitcher is resolved
separately (the highest-sequence row whose ``position_code`` is the pitcher slot)
so a mid-game pitching change is reflected in ``GameState.pitcher_id``.

THE STARTING PITCHER
====================
The official box (``raw.game_player_stats.p_started``) names each side's
starter, and the resolver reads it first.  The lineup's pitcher row is the
fallback for a game with no box yet.  The lineup row alone was wrong or missing
in 397 of the 45,484 team-games of 2017-2026 (the starter resolution, SIM-558),
for three reasons:

  * **A two-way starter** (80 team-games).  A player holds one lineup row, and
    a pitcher who also batted as the designated hitter was coded 'DH', so his
    side had no pitcher row.
  * **A position player who finished the game on the mound** (308).  The row
    held the LAST position a player played, so a starting fielder who pitched
    the ninth was coded 'P' ahead of the real starter's row.
  * **An announced starter who was scratched** (9).  The lineup names him; the
    box credits the start to the pitcher who threw the first pitch.

The lineup table stores the position each starter STARTED at (the
start-position repair, SIM-559), which fixes the first two cases in the table
itself.  The box stays the first source.

A recorded pitching change (a pitcher row with ``sequence`` above 1) still wins:
the box names the starter, not the current pitcher.  :func:`build_game_state`
refuses a game when EITHER side has no pitcher, because the loop swaps the
pitcher at each half and would otherwise keep one side's pitcher on the mound
for both halves.  The refusal is a :class:`LineupIncompleteError`: the game is
known, so the API answers 503 with ``Retry-After``, not 404.

This module does NOT mutate ``GameState`` after construction (the loop owns
mutation) and it does NOT edit ``simulation.game_state``: it only constructs a
GameState through that module's public surface.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from simulation.flags import read_str
from simulation.game_state import GameState, Half, Team

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: position_code values that denote the pitcher slot in raw.game_lineups.
#: '1' is the MLB scoring/position number for pitcher; 'P'/'SP'/'RP' cover the
#: abbreviation styles the live ingestion path may write.
PITCHER_POSITION_CODES = frozenset({"1", "P", "SP", "RP"})

#: MLB scorebook position number, as a string -> the canonical defensive-slot
#: name FieldSnapshot keys on (snapshots.DEFENSE_POSITIONS).  The nine fielding
#: positions are numbered 1..9 in scorebook order; codes outside this set (e.g.
#: '10'/'DH' for a designated hitter, or the pinch roles 'PH'/'PR'/'DEF') are
#: NOT fielding positions and the builder skips them.  ``raw.game_lineups``
#: stores the slot NAME; this map serves a source that writes the number.  It
#: is the inverse of snapshots.POSITION_NUMBER (name -> number), kept here (not
#: imported from snapshots) so the resolver has no dependency on the API
#: contract layer.
POSITION_CODE_TO_NAME: dict[str, str] = {
    "1": "P",
    "2": "C",
    "3": "1B",
    "4": "2B",
    "5": "3B",
    "6": "SS",
    "7": "LF",
    "8": "CF",
    "9": "RF",
}

#: The canonical defensive-slot names, in scorebook order (1=P .. 9=RF).  Equal
#: to snapshots.DEFENSE_POSITIONS; duplicated here to keep this module free of an
#: import from the contract layer.
DEFENSE_POSITION_NAMES: tuple[str, ...] = tuple(POSITION_CODE_TO_NAME.values())

#: Default batter hand when raw.players has no hand for a player (defensive).
#: 'R' is the league-modal hand; the sampler treats it as a pre-filter key only.
DEFAULT_BAT_HAND = "R"


class LineupResolutionError(ValueError):
    """Raised when a lineup cannot be resolved into a usable GameState.

    Subclasses :class:`ValueError` so callers that already catch the loop's
    invalid-state ``ValueError`` catch it without a new except clause.
    """


class LineupNotIngestedError(LineupResolutionError):
    """Raised when the game exists but ``raw.game_lineups`` has no rows yet.

    Distinct from the parent :class:`LineupResolutionError` (which covers
    "game not found in raw.games") so callers can distinguish a permanent
    failure (game unknown → 404) from a transient one (lineup not yet
    published by MLB → 503 Retry-After, typically 15 min before first pitch).
    """


class LineupIncompleteError(LineupResolutionError):
    """Raised when a KNOWN game has lineup rows that do not make a playable game.

    Three cases: a side with no resolvable pitcher (no 'P' row and no official
    box starter), a side with an empty batting order, or rows that resolve to
    no batting slot at all. The game exists, so 404 is the wrong answer; the
    gap is data that a later lineup publish or the box backfill fills, so the
    API answers 503 with ``Retry-After``, as it does for an unpublished lineup.
    A sibling of :class:`LineupNotIngestedError`, not a subclass: "no rows yet"
    and "rows that do not resolve" are different findings for an operator.
    """


# ---------------------------------------------------------------------------
# Pure value types (no I/O)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LineupSlot:
    """One resolved occupant of one batting-order slot for one team.

    ``batting_order`` is the 1..9 slot.  ``player_id`` is the *current* occupant
    after substitutions have been applied for the requested point in time.
    ``is_substitution`` is True when a later-sequence row (not the starter) is
    the occupant; ``sequence`` / ``pinch_role`` carry the provenance.
    """

    batting_order: int
    player_id: int
    position_code: str
    is_starter: bool
    sequence: int
    pinch_role: str | None = None

    @property
    def is_substitution(self) -> bool:
        """True when this occupant arrived via a substitution (not the starter)."""
        return not self.is_starter or self.sequence > 1


@dataclass(frozen=True)
class TeamLineup:
    """A resolved batting order for one side, plus the current pitcher.

    ``slots`` is sorted by ``batting_order`` (1..9).  ``batting_order_ids`` is the
    ordered list of player ids the GameState ``*_lineup`` field expects.
    """

    team_id: int
    slots: tuple[LineupSlot, ...]
    pitcher_id: int | None

    @property
    def batting_order_ids(self) -> list[int]:
        """The ordered list of batter ids (slot 1..9) for ``GameState.*_lineup``."""
        return [s.player_id for s in self.slots]


@dataclass
class ResolvedLineup:
    """Both sides' resolved lineups for a game, ready to build a GameState.

    This is the DB-free intermediate the builder consumes; an integration test
    that *does* hit Postgres asserts against this, and a unit test constructs it
    directly to exercise :func:`build_game_state` in isolation.
    """

    game_pk: int
    season: int
    home: TeamLineup
    away: TeamLineup
    #: player_id -> 'L'/'R'/'S' batting hand (from raw.players.bats).
    bat_hands: dict[int, str] = field(default_factory=dict)
    #: player_id -> 'L'/'R'/'S' throwing hand (from raw.players.throws).
    throw_hands: dict[int, str] = field(default_factory=dict)
    # Each side's manager and the game date (raw.games), and the real pen: the
    # arms the MLB box lists as available for the game (``raw.game_bullpen``,
    # minus the rotation and today's starter), keyed by the Team int (0 = AWAY,
    # 1 = HOME), with each arm's rest and recent usage. ``bullpen_source`` is
    # 'box' when the listing supplied the pen and 'synthetic' when it did not
    # (the caller then stages the synthetic pen and the decision log says so).
    home_manager_id: int | None = None
    away_manager_id: int | None = None
    game_date: Any = None
    bullpen: dict[int, list[int]] = field(default_factory=dict)
    pitcher_rest_days: dict[int, float] = field(default_factory=dict)
    pitcher_recent_usage: dict[int, tuple[int, int, int]] = field(default_factory=dict)
    bullpen_source: str = "synthetic"


# ---------------------------------------------------------------------------
# Pure assembly — canned rows -> ResolvedLineup (no DB)
# ---------------------------------------------------------------------------


def _row_get(row: Any, key: str, default: Any = None) -> Any:
    """Read ``key`` from an asyncpg ``Record`` or a plain dict uniformly.

    asyncpg Records support ``row[key]`` and ``.get`` is dict-only, so we go
    through ``__getitem__`` with a KeyError guard to accept both.
    """
    try:
        val = row[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if val is None else val


def _occupant_takes_effect(row: Any, as_of_at_bat: int | None) -> bool:
    """Whether a lineup row's occupant has taken effect by ``as_of_at_bat``.

    ``as_of_at_bat=None`` -> always (use the latest occupant of every slot).
    Otherwise a row counts only if it entered at or before ``as_of_at_bat``; a
    NULL ``entered_at_bat`` is treated as "in from the start" (the starter, or a
    sub whose at-bat the source didn't record) so it always counts.
    """
    if as_of_at_bat is None:
        return True
    entered = _row_get(row, "entered_at_bat")
    if entered is None:
        return True
    return int(entered) <= int(as_of_at_bat)


def _pick_team_slots(
    rows: Iterable[Mapping[str, Any]],
    *,
    as_of_at_bat: int | None,
    box_starter: int | None = None,
) -> tuple[list[LineupSlot], int | None]:
    """Reduce one team's raw rows to (ordered batting slots, current pitcher id).

    For each ``batting_order`` slot, the occupant is the row with the highest
    ``sequence`` whose substitution has taken effect by ``as_of_at_bat``.  The
    pitcher is resolved independently as the highest-sequence pitcher-position
    row (so a mid-game pitching change wins) regardless of batting_order — a
    pitcher in a lineup with a designated hitter has no batting slot.

    ``box_starter`` is the pitcher the official box credits with this
    team's start.  It replaces the lineup's pick unless that pick is a recorded
    pitching change (``sequence`` above 1).  See the module docstring for the
    three cases where the lineup's sequence-1 pitcher row is wrong or missing.
    """
    # batting_order -> the winning row so far (highest applicable sequence).
    best_by_slot: dict[int, Any] = {}
    # the winning pitcher row so far (highest applicable sequence).
    best_pitcher: Any | None = None

    for row in rows:
        if not _occupant_takes_effect(row, as_of_at_bat):
            continue
        seq = int(_row_get(row, "sequence", 1) or 1)

        # Pitcher resolution (independent of batting_order).
        pos = str(_row_get(row, "position_code", "") or "")
        if pos in PITCHER_POSITION_CODES:
            if best_pitcher is None or seq > int(_row_get(best_pitcher, "sequence", 1) or 1):
                best_pitcher = row

        # Batting-slot resolution (skip rows with no batting_order — e.g. a
        # pitcher who never bats, or a defensive replacement recorded w/o a slot).
        bo = _row_get(row, "batting_order")
        if bo is None:
            continue
        bo = int(bo)
        cur = best_by_slot.get(bo)
        if cur is None or seq > int(_row_get(cur, "sequence", 1) or 1):
            best_by_slot[bo] = row

    slots = [
        LineupSlot(
            batting_order=bo,
            player_id=int(_row_get(best_by_slot[bo], "player_id")),
            position_code=str(_row_get(best_by_slot[bo], "position_code", "") or ""),
            is_starter=bool(_row_get(best_by_slot[bo], "is_starter", False)),
            sequence=int(_row_get(best_by_slot[bo], "sequence", 1) or 1),
            pinch_role=_row_get(best_by_slot[bo], "pinch_role"),
        )
        for bo in sorted(best_by_slot)
    ]

    pitcher_id = int(_row_get(best_pitcher, "player_id")) if best_pitcher is not None else None
    if box_starter is not None:
        # The box names the starter.  Only a recorded pitching change (a
        # later-sequence pitcher row) is more current than the starter.
        best_seq = (
            int(_row_get(best_pitcher, "sequence", 1) or 1) if best_pitcher is not None else 0
        )
        if best_seq <= 1:
            pitcher_id = int(box_starter)
    return slots, pitcher_id


def resolve_lineup_from_rows(
    *,
    game_pk: int,
    season: int,
    home_team_id: int,
    away_team_id: int,
    lineup_rows: Iterable[Mapping[str, Any]],
    bat_hands: Mapping[int, str] | None = None,
    throw_hands: Mapping[int, str] | None = None,
    as_of_at_bat: int | None = None,
    box_starters: Mapping[int, int] | None = None,
) -> ResolvedLineup:
    """Assemble a :class:`ResolvedLineup` from raw ``raw.game_lineups`` rows.

    Pure (no I/O): the same logic an integration test exercises against live
    Postgres and a unit test exercises with canned rows.  ``lineup_rows`` is an
    iterable of mappings with at least:
    ``team_id, player_id, batting_order, position_code, is_starter, sequence,
    entered_at_bat, pinch_role`` (the ``raw.game_lineups`` columns).

    Rows whose ``team_id`` is neither side are ignored.  Substitution semantics
    are documented on :func:`_occupant_takes_effect` / :func:`_pick_team_slots`.

    ``box_starters`` maps ``team_id`` to the pitcher the official box
    credits with the start (:func:`fetch_box_starters`).  A side the map names
    takes its starter from the box; a side it does not name keeps the lineup's
    pitcher row.

    Raises
    ------
    LineupIncompleteError
        If neither side has any batting-order slot after resolution (an empty /
        missing lineup the loop cannot run against).  A
        :class:`LineupResolutionError` subclass.
    """
    home_rows: list[Mapping[str, Any]] = []
    away_rows: list[Mapping[str, Any]] = []
    for row in lineup_rows:
        tid = _row_get(row, "team_id")
        if tid is None:
            continue
        tid = int(tid)
        if tid == home_team_id:
            home_rows.append(row)
        elif tid == away_team_id:
            away_rows.append(row)
        # rows for other teams are silently ignored.

    starters = {int(k): int(v) for k, v in (box_starters or {}).items()}
    home_slots, home_pitcher = _pick_team_slots(
        home_rows, as_of_at_bat=as_of_at_bat, box_starter=starters.get(int(home_team_id))
    )
    away_slots, away_pitcher = _pick_team_slots(
        away_rows, as_of_at_bat=as_of_at_bat, box_starter=starters.get(int(away_team_id))
    )

    if not home_slots and not away_slots:
        raise LineupIncompleteError(
            f"no batting-order rows resolved for game_pk={game_pk} "
            f"(home_team_id={home_team_id}, away_team_id={away_team_id}); "
            "raw.game_lineups has no usable lineup for this game."
        )

    home = TeamLineup(team_id=home_team_id, slots=tuple(home_slots), pitcher_id=home_pitcher)
    away = TeamLineup(team_id=away_team_id, slots=tuple(away_slots), pitcher_id=away_pitcher)

    return ResolvedLineup(
        game_pk=game_pk,
        season=season,
        home=home,
        away=away,
        bat_hands=dict(bat_hands or {}),
        throw_hands=dict(throw_hands or {}),
    )


# ---------------------------------------------------------------------------
# Pure GameState building — ResolvedLineup -> GameState (no DB)
# ---------------------------------------------------------------------------


def _require_pitcher(resolved: ResolvedLineup, team: TeamLineup, side: str) -> int:
    """Return ``team``'s pitcher id, or refuse the game when it has none.

    ``side`` is 'home' or 'away'; the message names it so the caller sees which
    side is missing.
    """
    if team.pitcher_id is None:
        raise LineupIncompleteError(
            f"the {side} team ({team.team_id}) has no resolvable pitcher for "
            f"game_pk={resolved.game_pk}: raw.game_lineups has no pitcher row for "
            "it and the official box (raw.game_player_stats.p_started) names no "
            "starter; cannot start a plate appearance. A later lineup publish or "
            "the box backfill fills it."
        )
    return int(team.pitcher_id)


def build_game_state(
    resolved: ResolvedLineup,
    *,
    half: Half = Half.TOP,
    seed: int | None = None,
) -> GameState:
    """Build a fresh, top-of-the-1st :class:`GameState` from a resolved lineup.

    Populates the GameState lineup contract via GameState's *public fields only*
    (this module never mutates the GameState dataclass definition):

      * ``home_lineup`` / ``away_lineup`` — ordered batting orders (slot 1..9).
      * ``home_lineup_slot`` / ``away_lineup_slot`` — both 0 (top of the 1st;
        the loop advances the pointers from here).
      * ``pitcher_id`` — the *defending* team's current pitcher for the opening
        half (home pitches in the top of the 1st).
      * ``batter_id`` — the leadoff hitter of the *offense* (away in the top).
      * ``bat_hand`` / ``throw_hand`` — the hand filter keys from the hand
        maps (``bat_hand`` defaults to 'R' when a hand is unknown).
      * ``season`` — the pool season key from the resolved lineup.
      * both hand maps, both pitchers, both catchers and defenses, the
        managers and the pen.

    The required GameState identity fields (``pitcher_id``, ``bat_hand``,
    ``season``) are passed to the constructor; everything else defaults to a
    fresh game and is then filled with the lineup ids.

    Raises
    ------
    LineupIncompleteError
        If the offense (the side batting in ``half``) has no batting order, or
        EITHER side has no resolvable pitcher — the loop swaps the pitcher at
        each half, so it needs both. A ``LineupResolutionError`` subclass; the
        API answers it with 503 and ``Retry-After``.
    """
    offense_team = Team.AWAY if half == Half.TOP else Team.HOME

    away_ids = resolved.away.batting_order_ids
    home_ids = resolved.home.batting_order_ids
    offense_ids = away_ids if offense_team == Team.AWAY else home_ids

    if not offense_ids:
        raise LineupIncompleteError(
            f"offense ({offense_team.name}) has an empty batting order for "
            f"game_pk={resolved.game_pk}; cannot put a leadoff batter up."
        )

    # Check both sides, not only the side that pitches first: a game with no
    # away starter would run with the home pitcher on the mound in both halves.
    home_pitcher = _require_pitcher(resolved, resolved.home, "home")
    away_pitcher = _require_pitcher(resolved, resolved.away, "away")
    pitcher_id = home_pitcher if offense_team == Team.AWAY else away_pitcher

    leadoff_batter = offense_ids[0]
    bat_hand = resolved.bat_hands.get(leadoff_batter, DEFAULT_BAT_HAND)
    throw_hand = resolved.throw_hands.get(pitcher_id)

    state = GameState(
        pitcher_id=pitcher_id,
        bat_hand=bat_hand,
        season=resolved.season,
        half=half,
        seed=seed,
    )
    # Populate the lineup contract through the public fields.
    state.home_lineup = list(home_ids)
    state.away_lineup = list(away_ids)
    state.home_lineup_slot = 0
    state.away_lineup_slot = 0
    state.batter_id = leadoff_batter
    state.throw_hand = throw_hand
    # Keep the per-batter hand map and both starters, so the matchup follows
    # the lineup (the batter's hand per PA, the pitcher per half).
    state.bat_hands = dict(resolved.bat_hands)
    state.throw_hands = dict(resolved.throw_hands)
    state.home_pitcher_id = home_pitcher
    state.away_pitcher_id = away_pitcher
    # Each team's per-position defense map ('P','C','1B'..'RF' -> player_id).
    # The catcher keys the steal and pickoff draws and the receiving factor;
    # the full map feeds the fielder score matrices. Computed once per side.
    home_def = build_team_defense_map(resolved.home)
    away_def = build_team_defense_map(resolved.away)
    state.home_catcher_id = home_def.get("C")
    state.away_catcher_id = away_def.get("C")
    state.home_defense = home_def
    state.away_defense = away_def
    # The managers and the real pen (the pen rides the manager context the
    # pitching change pops from; ``simulate_game`` copies it per game).
    state.home_manager_id = resolved.home_manager_id
    state.away_manager_id = resolved.away_manager_id
    if resolved.bullpen:
        state.manager.bullpen_available = {int(k): list(v) for k, v in resolved.bullpen.items()}
    if resolved.pitcher_rest_days:
        state.pitcher_rest_days = dict(resolved.pitcher_rest_days)
    state.pitcher_recent_usage = dict(resolved.pitcher_recent_usage)
    state.bullpen_source = resolved.bullpen_source
    return state


# ---------------------------------------------------------------------------
# Per-position fielder map — ResolvedLineup -> {position name: player_id}
# ---------------------------------------------------------------------------


def build_team_defense_map(team: TeamLineup) -> dict[str, int]:
    """Map ONE team's resolved lineup to ``{defensive-slot name: player_id}``.

    Produces the ``defense_positions`` map ``FieldSnapshot.from_game_state`` takes
    (snapshots.DEFENSE_POSITIONS -> player id) for the fielding side, keyed by the
    canonical slot name ('P','C','1B'..'RF') derived from each occupant's MLB
    position code (``POSITION_CODE_TO_NAME``).

    Rules
    -----
      * Each batting-order slot's *current occupant* (the resolver already applied
        the highest-sequence-wins substitution rule) contributes one fielding
        slot, by its ``position_code``.
      * The pitcher is added from ``team.pitcher_id`` (a pitcher in a lineup
        with a designated hitter has no batting slot, so he would otherwise be
        missing); an explicit pitcher ALWAYS wins the 'P' slot over any
        batting-slot row that also maps to 'P'.
      * Non-fielding occupants are skipped: a DH (code '10'/'DH'), or a pinch
        role ('PH'/'PR'/'DEF') that is not yet in the field (an unmapped
        ``position_code``).  Their batting slot stays in the order but they
        hold no glove, so they get no FieldSnapshot slot.
      * If two batting slots map to the same fielding position (a defensive sub
        that the source recorded without retiring the prior occupant), the one
        with the higher ``sequence`` wins — consistent with the resolver's
        "current occupant = highest applicable sequence" substitution logic.

    The result has at most 9 entries (one per DEFENSE_POSITIONS name); a partial
    lineup yields a partial map (the FieldSnapshot leaves the rest unassigned).
    """
    # position name -> (winning sequence so far, player_id), so a same-position
    # collision resolves to the higher-sequence (current) occupant.
    best: dict[str, tuple[int, int]] = {}
    for slot in team.slots:
        code = str(slot.position_code)
        # raw.game_lineups stores position_code as the canonical NAME ('SS','C',
        # '1B'..) — accept it directly. Also map a numeric scorebook code ('1'..'9')
        # for an alternate source. 'DH' / pinch role / anything else has no
        # fielding slot -> skipped. Read through POSITION_CODE_TO_NAME alone
        # (keyed by NUMBER), a name would drop the catcher and the seven other
        # fielders, and only the explicitly-added pitcher would survive.
        name = code if code in DEFENSE_POSITION_NAMES else POSITION_CODE_TO_NAME.get(code)
        if name is None:
            continue
        cur = best.get(name)
        if cur is None or slot.sequence > cur[0]:
            best[name] = (slot.sequence, slot.player_id)

    out: dict[str, int] = {name: pid for name, (_seq, pid) in best.items()}

    # The current pitcher always owns 'P' (a mid-game pitching change is resolved
    # on TeamLineup.pitcher_id independently of the batting order, so prefer it).
    if team.pitcher_id is not None:
        out["P"] = int(team.pitcher_id)

    return out


def build_defense_map(resolved: ResolvedLineup, *, fielding_side: str) -> dict[str, int]:
    """Map the FIELDING team's lineup to ``{defensive-slot name: player_id}``.

    ``fielding_side`` selects which team is in the field: ``"home"`` or ``"away"``
    (case-insensitive; ``Team.HOME`` / ``Team.AWAY`` are also accepted).  Returns
    the ``defense_positions`` map ``FieldSnapshot.from_game_state`` consumes.

    See :func:`build_team_defense_map` for the position-code -> slot-name mapping
    and the substitution / DH / pinch-role rules.

    Raises
    ------
    LineupResolutionError
        If ``fielding_side`` is not a recognizable home/away selector.
    """
    side = _normalize_side(fielding_side)
    team = resolved.home if side == Team.HOME else resolved.away
    return build_team_defense_map(team)


def fielding_side_for_half(half: Half) -> Team:
    """Which team is in the FIELD for ``half`` (the defense).

    TOP   -> the AWAY team is batting, so the **HOME** team fields.
    BOTTOM-> the HOME team is batting, so the **AWAY** team fields.

    (Mirrors ``GameState.defense``: HOME defends in the top, AWAY in the bottom.)
    """
    return Team.HOME if half == Half.TOP else Team.AWAY


def build_defense_map_for_state(resolved: ResolvedLineup, state: GameState) -> dict[str, int]:
    """Convenience: pick the fielding side from ``state.half`` and build its map.

    Wires :func:`fielding_side_for_half` (the home/away <-> fielding convention)
    into :func:`build_defense_map`, so callers holding a live :class:`GameState`
    (e.g. the /state endpoint building a ``FieldSnapshot``) get the correct
    defensive map for the current half without restating the convention.
    """
    side = fielding_side_for_half(state.half)
    team = resolved.home if side == Team.HOME else resolved.away
    return build_team_defense_map(team)


def _normalize_side(side: Any) -> Team:
    """Coerce a side selector (``Team``, ``"home"``/``"away"``, 0/1) to a ``Team``."""
    if isinstance(side, Team):
        return side
    if isinstance(side, str):
        s = side.strip().lower()
        if s in ("home", "h"):
            return Team.HOME
        if s in ("away", "a"):
            return Team.AWAY
    if isinstance(side, int) and not isinstance(side, bool):
        try:
            return Team(side)
        except ValueError:
            pass
    raise LineupResolutionError(
        f"fielding_side={side!r} is not a recognizable side; expected 'home'/'away' or a Team."
    )


# ---------------------------------------------------------------------------
# DB access (asyncpg) — separated from the pure layers above
# ---------------------------------------------------------------------------

# A "connection" here is anything exposing async ``fetch`` / ``fetchrow``
# (asyncpg's Pool, Connection, and the project's mock_db_pool all satisfy this),
# so these helpers work against a pool or a single connection.

_GAME_SIDES_SQL = """
    SELECT game_pk, season, home_team_id, away_team_id,
           home_manager_id, away_manager_id, game_date
    FROM   raw.games
    WHERE  game_pk = $1
"""

_LINEUP_ROWS_SQL = """
    SELECT team_id, player_id, batting_order, position_code,
           is_starter, sequence, entered_inning, entered_at_bat, pinch_role
    FROM   raw.game_lineups
    WHERE  game_pk = $1
    ORDER  BY team_id, batting_order, sequence
"""

_PLAYER_HANDS_SQL = """
    SELECT player_id, bats, throws
    FROM   raw.players
    WHERE  player_id = ANY($1::int[])
"""

# The pitcher the official box credits with each side's start.
_BOX_STARTERS_SQL = """
    SELECT team_id, player_id
    FROM   raw.game_player_stats
    WHERE  game_pk = $1 AND p_started
"""


async def fetch_game_sides(conn: Any, game_pk: int) -> Mapping[str, Any] | None:
    """Read the ``raw.games`` row that maps team ids to the home/away sides.

    Returns the row (``game_pk, season, home_team_id, away_team_id,
    home_manager_id, away_manager_id, game_date``) or None when the game is
    unknown.
    """
    return await conn.fetchrow(_GAME_SIDES_SQL, int(game_pk))


async def fetch_lineup_rows(conn: Any, game_pk: int) -> Sequence[Mapping[str, Any]]:
    """Read every ``raw.game_lineups`` row for ``game_pk`` (all sequences).

    All sequences are returned; the substitution reduction happens in the pure
    :func:`resolve_lineup_from_rows` so it is unit-testable without a DB.
    """
    return await conn.fetch(_LINEUP_ROWS_SQL, int(game_pk))


async def fetch_box_starters(conn: Any, game_pk: int) -> dict[int, int]:
    """Read each side's starter from the official box.

    Returns ``{team_id: player_id}`` from ``raw.game_player_stats`` (the rows
    with ``p_started``).  A game with no box yet returns an empty map, and the
    lineup's pitcher row then stands.  A side with two ``p_started`` rows is
    left out of the map: the box cannot name one starter for it.

    A failed read (a database before Alembic 0023 has no table, or the
    database hiccups) logs a warning and returns an empty map.  The game is still
    refused later if a side has no pitcher at all.
    """
    try:
        rows = await conn.fetch(_BOX_STARTERS_SQL, int(game_pk))
    except Exception as exc:  # noqa: BLE001 — an absent table / a DB hiccup
        log.warning(
            "SIM-558: the box starters for game %s could not be read (%s: %s); "
            "the lineup's pitcher row stands in.",
            game_pk,
            type(exc).__name__,
            exc,
        )
        return {}
    by_team: dict[int, list[int]] = {}
    for r in rows:
        tid = _row_get(r, "team_id")
        pid = _row_get(r, "player_id")
        if tid is None or pid is None:
            continue
        by_team.setdefault(int(tid), []).append(int(pid))
    starters = {tid: pids[0] for tid, pids in by_team.items() if len(pids) == 1}
    for tid, pids in by_team.items():
        if len(pids) > 1:
            log.warning(
                "SIM-558: the box credits %d starters to team %s in game %s (%s); "
                "the lineup's pitcher row stands in.",
                len(pids),
                tid,
                game_pk,
                pids,
            )
    return starters


async def fetch_player_hands(
    conn: Any, player_ids: Iterable[int]
) -> tuple[dict[int, str], dict[int, str]]:
    """Read ``bats`` / ``throws`` for the given players in one round trip.

    Returns ``(bat_hands, throw_hands)`` dicts keyed by player_id.  Missing ids
    are simply absent (the builder falls back to a default hand).
    """
    ids = sorted({int(p) for p in player_ids})
    if not ids:
        return {}, {}
    rows = await conn.fetch(_PLAYER_HANDS_SQL, ids)
    bats: dict[int, str] = {}
    throws: dict[int, str] = {}
    for r in rows:
        pid = int(_row_get(r, "player_id"))
        b = _row_get(r, "bats")
        t = _row_get(r, "throws")
        if b is not None:
            bats[pid] = str(b)
        if t is not None:
            throws[pid] = str(t)
    return bats, throws


# ---------------------------------------------------------------------------
# Async orchestrator — DB access -> pure assembly -> GameState
# ---------------------------------------------------------------------------


async def resolve_lineup(
    conn: Any,
    game_pk: int,
    *,
    as_of_at_bat: int | None = None,
    fallback_rows: Sequence[Mapping[str, Any]] | None = None,
) -> ResolvedLineup:
    """Read Postgres and return the resolved (substitution-applied) lineup.

    ``fallback_rows`` (the game page's what-if) stand in for the lineup table
    when it holds no row for the game: a game that started before the live
    service stored its lineup. They take the ``raw.game_lineups`` columns.

    Thin orchestration only: it reads ``raw.games`` (the sides, the season,
    the managers and the date), ``raw.game_lineups`` (every sequence), the
    official box's starters and ``raw.players`` (hands), then delegates the
    lineup logic to the pure :func:`resolve_lineup_from_rows`.  Last it
    attaches the real pens (:func:`_attach_bullpens`).

    Raises
    ------
    LineupResolutionError
        When the game is unknown, or no usable lineup resolves.
    """
    game = await fetch_game_sides(conn, game_pk)
    if game is None:
        raise LineupResolutionError(
            f"game_pk={game_pk} not found in raw.games; cannot resolve a lineup."
        )

    season = int(_row_get(game, "season"))
    home_team_id = int(_row_get(game, "home_team_id"))
    away_team_id = int(_row_get(game, "away_team_id"))

    lineup_rows = await fetch_lineup_rows(conn, game_pk)
    if not lineup_rows and fallback_rows:
        lineup_rows = list(fallback_rows)
    if not lineup_rows:
        raise LineupNotIngestedError(
            f"no raw.game_lineups rows for game_pk={game_pk}; "
            "lineup not yet published — try again closer to game time."
        )

    # The official box names each side's starter (empty before the box
    # exists).  A starter the lineup does not list still needs his throwing hand.
    box_starters = await fetch_box_starters(conn, game_pk)

    player_ids = {
        int(_row_get(r, "player_id")) for r in lineup_rows if _row_get(r, "player_id") is not None
    }
    player_ids.update(box_starters.values())
    bat_hands, throw_hands = await fetch_player_hands(conn, player_ids)

    resolved = resolve_lineup_from_rows(
        game_pk=int(game_pk),
        season=season,
        home_team_id=home_team_id,
        away_team_id=away_team_id,
        lineup_rows=lineup_rows,
        bat_hands=bat_hands,
        throw_hands=throw_hands,
        as_of_at_bat=as_of_at_bat,
        box_starters=box_starters,
    )
    # The managers and the real pens.
    hm = _row_get(game, "home_manager_id")
    am = _row_get(game, "away_manager_id")
    resolved.home_manager_id = int(hm) if hm is not None else None
    resolved.away_manager_id = int(am) if am is not None else None
    resolved.game_date = _row_get(game, "game_date")
    await _attach_bullpens(conn, resolved)
    return resolved


def bullpen_source_enabled() -> bool:
    """Whether the resolver reads the REAL pen (``SIM_BULLPEN_SOURCE=box``, the
    MLB box's per-game listing) or leaves the synthetic pen in place.

    The code default is ``synthetic``; production sets ``box`` in the app
    service of ``docker-compose.yml``."""
    return read_str("SIM_BULLPEN_SOURCE").strip().lower() == "box"


async def _attach_bullpens(conn: Any, resolved: ResolvedLineup) -> None:
    """Fill ``resolved.bullpen`` / ``pitcher_rest_days`` /
    ``pitcher_recent_usage`` from the MLB box's per-game listing.

    The listing comes from ``simulation.setup.resolve_pen.fetch_pen_for_game``, for
    both sides, and the pen arms' throwing hands merge into the hand map.
    ``bullpen_source`` stays ``'synthetic'`` (and the maps empty) when the
    source switch is off (:func:`bullpen_source_enabled`), when the listing is
    absent for either side or when the table does not exist; the caller then
    falls back to the synthetic pen and says so."""
    from simulation.setup.resolve_pen import fetch_pen_for_game

    if not bullpen_source_enabled():
        return
    game_date = resolved.game_date
    if game_date is None:
        return
    if not isinstance(game_date, date):
        try:
            game_date = date.fromisoformat(str(game_date)[:10])
        except ValueError:
            return
    sides = ((0, resolved.away), (1, resolved.home))
    pens: dict[int, list[int]] = {}
    rest: dict[int, float] = {}
    usage: dict[int, tuple[int, int, int]] = {}
    for side_int, team in sides:
        try:
            out = await fetch_pen_for_game(
                conn,
                game_pk=int(resolved.game_pk),
                team_id=int(team.team_id),
                game_date=game_date,
                exclude=[team.pitcher_id] if team.pitcher_id is not None else [],
            )
        except Exception as exc:  # noqa: BLE001 — an absent table / a DB hiccup
            log.warning(
                "SIM-427: the pen for game %s team %s could not be read (%s: %s); "
                "the synthetic pen stands in.",
                resolved.game_pk,
                team.team_id,
                type(exc).__name__,
                exc,
            )
            return
        if out is None:
            return
        pen, arm_usage = out
        pens[side_int] = list(pen)
        for pid, u in arm_usage.items():
            rest[int(pid)] = float(u.days_rest)
            usage[int(pid)] = u.as_tuple()
    pen_ids = {pid for arms in pens.values() for pid in arms}
    if pen_ids:
        _, pen_throws = await fetch_player_hands(conn, pen_ids)
        for pid, hand in pen_throws.items():
            resolved.throw_hands.setdefault(int(pid), str(hand))
    resolved.bullpen = pens
    resolved.pitcher_rest_days = rest
    resolved.pitcher_recent_usage = usage
    resolved.bullpen_source = "box"


async def resolve_game_state(
    conn: Any,
    game_pk: int,
    *,
    half: Half = Half.TOP,
    as_of_at_bat: int | None = None,
    seed: int | None = None,
    fallback_rows: Sequence[Mapping[str, Any]] | None = None,
) -> GameState:
    """One-call convenience: Postgres ``game_pk`` -> a fresh :class:`GameState`.

    Wires :func:`resolve_lineup` (DB) into :func:`build_game_state` (pure).
    """
    resolved = await resolve_lineup(
        conn, game_pk, as_of_at_bat=as_of_at_bat, fallback_rows=fallback_rows
    )
    return build_game_state(resolved, half=half, seed=seed)


__all__ = [
    # value types
    "LineupSlot",
    "TeamLineup",
    "ResolvedLineup",
    "LineupResolutionError",
    "LineupNotIngestedError",
    "LineupIncompleteError",
    # pure assembly + building
    "resolve_lineup_from_rows",
    "build_game_state",
    # per-position fielder map
    "build_team_defense_map",
    "build_defense_map",
    "build_defense_map_for_state",
    "fielding_side_for_half",
    # DB access
    "fetch_game_sides",
    "fetch_lineup_rows",
    "fetch_box_starters",
    "fetch_player_hands",
    # orchestrators
    "resolve_lineup",
    "resolve_game_state",
    # constants
    "PITCHER_POSITION_CODES",
    "POSITION_CODE_TO_NAME",
    "DEFENSE_POSITION_NAMES",
    "DEFAULT_BAT_HAND",
]
