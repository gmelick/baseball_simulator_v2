"""The pitch-by-pitch game loop: the state machine and the full-game driver.

Every decision is a similarity-weighted draw from a hard-filtered pool, never a
hand-tuned formula, and the drawn row IS the play (the owner's rulings of
2026-08-10 and 2026-08-29). All the draws read one
:class:`~simulation.draws.sampler.FullPoolSampler` over an engine-artifact
bundle: the production bundle on disk, or a :mod:`bundle.synthetic_bundle`
bundle in a test.

:class:`StateMachine` is one class, whole in this file. Its methods follow the
order of a pitch: the pitch step, the manager's decisions, the running game,
the pitch draw, the ball in play, the plate appearances that end without a ball
in play, the run ledger and the out recorder, the box-score credit, and the end
of the plate appearance and the half-inning roll. :func:`simulate_game` drives
a machine through one game.

The count machine can run alone: a caller that passes ``pitch_outcome=`` to
:meth:`StateMachine.step_pitch` drives a fixed count sequence with no sampler.
Walks, strikeouts and the base-out bookkeeping resolve; an in-play pitch with
no sampler stays unresolved.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from simulation.flags import read_bool
from simulation.game.box_score import BoxScore, GameSimResult, PlayerStatLine
from simulation.game.run_value import resolve_runs
from simulation.game.values import (
    _HIGH_LEVERAGE,
    _LATE_INNING,
    _MAX_INNINGS,
    _NEXT_BASE,
    EVENT_HIT_BY_PITCH,
    EVENT_IN_PROGRESS,
    EVENT_INTENTIONAL_WALK,
    EVENT_STRIKEOUT,
    EVENT_WALK,
    FULL_POOL_STREAM,
    LOOP_STREAM,
    REGULATION_INNINGS,
    STEAL_CAUGHT,
    STEAL_SAFE,
    FieldingSignal,
    RunningGameTally,
    StealResolution,
    _venue_of,
    advance_count,
    spawn_rng_streams,
    times_through_order,
)
from simulation.game_state import (
    NO_PITCH,
    OUTS_PER_INNING,
    PITCH_OUTCOMES,
    Bases,
    GameState,
    Half,
    PlayResult,
    Team,
)
from simulation.vocabulary import FIELD_POSITION_NAMES, resolve_event_to_canonical


class StateMachine:
    """The plate-appearance and half-inning state machine.

    It reads a mutable :class:`~simulation.game_state.GameState`, draws one
    pitch, runs the count machine (:func:`advance_count`), commits the result
    and returns a :class:`~simulation.game_state.PlayResult`. Every draw comes
    from ``full_pool_sampler``, a
    :class:`~simulation.draws.sampler.FullPoolSampler`. With no sampler the
    caller supplies each ``pitch_outcome`` and an in-play pitch stays
    unresolved: the count, out and base machine runs alone.
    """

    def __init__(
        self,
        full_pool_sampler=None,
        *,
        rng: np.random.Generator | None = None,
        manager=None,
        ibb_rates: dict[tuple[int, int, bool, bool], float] | None = None,
    ) -> None:
        self.rng = rng if rng is not None else np.random.default_rng()
        #: The measured intentional-walk rate per (runners_state, outs,
        #: is_late, is_close) cell, from ``sim.ibb_rates`` (the factory loads
        #: it). None, the no-database default, means no intentional walk fires.
        self.ibb_rates = ibb_rates
        #: The full-pool sampler: the pitch draw, the fielding draw, the
        #: advancement draws, the steal and pickoff draws and the pitching
        #: change all read it. None = the count machine alone (a caller
        #: supplies each pitch outcome; an in-play pitch stays unresolved).
        self.full_pool_sampler = full_pool_sampler
        # The pitch draw's weight has three lifetimes, so it has two cache
        # keys (the third part, the count, is the per-pitch bucket):
        #   * ``_fp_pitcher_key`` gates ``new_half_inning``, the pitcher factor
        #     over the WHOLE pool: per pitcher, batter hand, season and catcher.
        #   * ``_fp_pa_key`` gates ``new_plate_appearance``, the batter factor
        #     times the situation kernel: per batter AND base-out state. The
        #     base-out state moves INSIDE a plate appearance (a steal, a wild
        #     pitch, a caught stealing), and the situation factor must follow.
        # A single key once carried the batter and omitted the base-out state:
        # it recomputed the pitcher factor ~78 times a game for nothing and
        # left the situation factor stale after every mid-PA move (SIM-455).
        self._fp_pitcher_key: tuple | None = None
        self._fp_pa_key: tuple | None = None
        #: The live pitcher's (pitches before this plate appearance, times
        #: through the order), taken on the plate appearance's first pitch and
        #: held across its mid-PA rebuilds. None until the fatigue weight reads it.
        self._fp_pa_fatigue: tuple[int, int] | None = None
        #: The platoon weight on the fielding draw (``SIM_BB_PLATOON``): pass
        #: the live pitcher's hand. Read once per machine.
        self._bb_platoon = read_bool("SIM_BB_PLATOON")
        #: Honor the drawn pitch row's got-away fact (``SIM_GOT_AWAY``): a
        #: passed ball or wild pitch on THAT pitch, an uncaught third strike
        #: included, moves the runners. Off, the game reads no got-away fact.
        self._got_away = read_bool("SIM_GOT_AWAY")
        #: The last drawn pitch's got-away fact (False on every other path).
        self._last_pitch_got_away = False
        #: The manager gate: any non-None value turns the manager's decisions
        #: on (the pitching change, the intentional walk and the steal weight),
        #: which read the real per-side profiles on the game state, never this
        #: object. None = no manager: every decision does nothing.
        self.manager = manager
        #: Each defending team's available arms, staged by the production
        #: factory when ``SIM_MANAGER`` is on. ``simulate_game`` reads it when
        #: no ``bullpen=`` is passed; None = no pen, so no change can be made.
        self.bullpen: dict | None = None
        #: The manager decisions taken this game, one small dict each:
        #: {"kind", "inning", "leverage", plus the decision's own ids}.
        self.manager_decisions: list[dict] = []
        #: The pitching change as a draw from the change opportunity pool
        #: (``SIM_MANAGER_DRAW``; the factory sets it). Off, no change is drawn.
        self.manager_draw = False
        #: The steal or pickoff staged for this pitch; consumed and cleared by
        #: :meth:`_resolve_steal_outcome`, so it never carries across pitches.
        self._pending_steal: StealResolution | None = None
        #: The running game's counts (pickoffs, no-pitch third outs, voided
        #: steals, dropped-third-strike advances). It changes no play.
        self.running_game_tally = RunningGameTally()
        #: The game's box score, created on the first credit
        #: (:meth:`_box_line`), so a machine that is never driven carries
        #: none. ``simulate_game`` returns it on :class:`GameSimResult`.
        self.boxscore: BoxScore | None = None
        #: The outs errors kept from the defense this half-inning: a reach on
        #: an error that would have been an out adds 1. :meth:`_accumulate_pa`
        #: makes a run unearned once the inning "should have ended" (Rule
        #: 9.16(b)). :meth:`advance_half_inning` resets it.
        self._half_inning_error_outs_lost: int = 0

    # ===================================================================
    # The pitch step: read the GameState, draw, classify, commit, emit
    # ===================================================================

    def step_pitch(
        self,
        state: GameState,
        *,
        pitch_outcome: str | None = None,
    ) -> PlayResult:
        """Advance the game by exactly ONE pitch.

        The order:
          1. **Read** the GameState and check its live invariants.
          2. **The manager's decisions**: the pitching change on a plate
             appearance's first pitch (:meth:`_start_of_pa_hook`), then the
             intentional walk and, without the running game on the pitch, the
             single pre-pitch steal draw (:meth:`_pre_pitch_hook`). An
             intentional walk ends the plate appearance with no pitch.
          3. **The pickoff draw**, in the running game on the pitch (the
             sampler's steal pool carries the pitch class and
             ``steal_pitch_class`` is on): a pickoff throw is drawn BEFORE the
             pitch and resolved at once. A pickoff that makes the third out
             ends the half-inning with NO pitch thrown: the result's
             ``pitch_outcome`` is :data:`NO_PITCH` and ``pa_voided`` reads
             ``"pickoff_third_out"``. No pitch, event or plate appearance is
             credited; the ledger (:meth:`_record_outs`) credits the out to
             the pitcher on the mound, and a picked-off caught stealing charges
             the runner a caught stealing. The same batter leads off his
             team's next inning.
          4. **The pitch draw** from the sampler (the live count is the draw's
             bucket), unless the caller supplied ``pitch_outcome``. Then, in
             the running game on the pitch, the steal draw among real pitches
             of the same count and the same class as the pitch that came out.
          5. **The count machine** (:func:`advance_count`) classifies the pitch.
          6. **Commit**: the staged steal resolves first; on a terminal pitch
             the plate appearance resolves (walk, strikeout, ball in play) and
             rolls over, and the half-inning rolls at three outs.
          7. **Emit** a ``PlayResult`` whose ``next_state`` is the committed
             GameState.

        ``pitch_outcome`` (when given) MUST be one of
        :data:`simulation.game_state.PITCH_OUTCOMES`; it lets the count-machine
        tests drive fixed count sequences without a sampler.
        """
        # --- 1. read and check the live state --------------------------------
        state.assert_invariants(in_play=True)
        # Refuse an unknown injected outcome before any hook or draw runs, so a
        # refused pitch leaves nothing staged and no count moved.
        if pitch_outcome is not None and pitch_outcome not in PITCH_OUTCOMES:
            raise ValueError(f"pitch_outcome {pitch_outcome!r} is not one of {PITCH_OUTCOMES}.")
        # The got-away fact belongs to ONE drawn pitch; clear any stale carry
        # before this pitch draws (an injected outcome never sets it).
        self._last_pitch_got_away = False

        # --- 2. the manager's decisions --------------------------------------
        # The pitching change runs once, on the plate appearance's first pitch,
        # before the intentional walk and the steal. A steal staged by a
        # caller (``stage_steal``) stands; otherwise the pre-pitch hook may
        # stage one. ``_pending_steal`` is consumed and cleared in
        # :meth:`_resolve_steal_outcome`, so an attempt never carries across
        # pitches.
        if int(state.balls) == 0 and int(state.strikes) == 0:
            self._start_of_pa_hook(state)
        self._pre_pitch_hook(state)

        # An intentional walk ends the plate appearance without the count
        # machine: the batter is awarded first base through the walk's force
        # mechanics, and the plate appearance rolls over.
        if state.manager.intentional_walk_signalled:
            return self._issue_intentional_walk(state)

        # --- 3. the pickoff draw, before the pitch ---------------------------
        # The pickoff is its own draw from the count group of the steal
        # opportunity pool (the pitch rows and the pickoff rows). It resolves
        # now, so the pitch draw sees the bases it left. The result exists
        # before the pitch: the pickoff's out and run value commit to it, and
        # the pitch's fields are filled in once a pitch is thrown. The result
        # names the pitcher on the mound and his side; the manager's hooks ran
        # above, so a reliever who enters on this pitch is the one named.
        result = PlayResult(
            pitch_outcome=NO_PITCH,
            pitcher_id=state.pitcher_id,
            fielding_team=state.defense,
        )
        on_the_pitch = self._steal_order_active()
        picked = False
        if on_the_pitch and self._pending_steal is None:
            picked = self._pickoff_before_the_pitch(state, result)
            if picked and state.is_half_inning_over():
                # The pickoff made the third out. No pitch is thrown: no pitch
                # count, no event, no plate appearance. The batting order does
                # not move, so the same batter leads off the next inning with a
                # fresh count. The out is already on the pitcher's line
                # (_record_outs credited it); this return only rolls the
                # half-inning.
                result.pa_voided = "pickoff_third_out"
                self.running_game_tally.no_pitch_third_outs += 1
                self.advance_half_inning(state)
                result.next_state = state
                return result

        # Count this pitch: a pitch is thrown on every path below, so count it
        # here, once. The change draw reads the count; nothing else does.
        state.pitcher_pitch_count += 1

        # --- 4. the pitch draw -----------------------------------------------
        if pitch_outcome is None:
            if self.full_pool_sampler is None:
                raise ValueError(
                    "step_pitch needs either a full_pool_sampler or an explicit "
                    "pitch_outcome (count-machine-only mode)."
                )
            pitch_outcome = self._full_pool_outcome(state)

        # The steal draw runs AFTER the pitch, among the real pitches of the
        # same base, outs and count whose class is the class of the pitch that
        # came out: "went or stayed, safe or caught". The batter's result was
        # drawn with no knowledge of the steal, and the steal never changes it.
        # No steal draw on a pitch that already carried a pickoff outcome.
        if on_the_pitch and not picked:
            self._steal_opportunity_draw(state, pitch_class=pitch_outcome)

        # --- 5. the count machine --------------------------------------------
        # The drawn (or injected) outcome is taken as it is.
        adv = advance_count(state.balls, state.strikes, pitch_outcome)

        result.pitch_outcome = pitch_outcome
        result.is_contact = adv.is_contact
        result.pa_terminal = adv.terminal
        result.event = adv.event if adv.event != EVENT_IN_PROGRESS else None

        # --- 6. commit --------------------------------------------------------
        # A steal resolves on the pitch whether or not the plate appearance
        # ended. On a non-terminal pitch it is the only baserunning; on a
        # terminal pitch it resolves BEFORE the walk, strikeout or ball in
        # play, so a caught stealing that is the third out pre-empts the
        # plate appearance's result.
        if not adv.terminal:
            # A live plate appearance: resolve any steal (it can be the third
            # out), then commit the advanced count.
            self._resolve_steal_outcome(state, result)
            if state.is_half_inning_over():
                # A caught stealing ended the half-inning on a non-terminal
                # pitch: roll it (clears the bases, resets the count) and emit.
                self.advance_half_inning(state)
                result.next_state = state
                return result
            # The drawn pitch got away (a passed ball or a wild pitch): the
            # runners advance one base; the drawn row is the play. Skipped when
            # a steal or a pickoff already resolved this pitch's baserunning
            # (the pool rows mix the two channels; one mover per pitch keeps
            # the accounting canonical).
            if (
                self._last_pitch_got_away
                and not result.steal_attempted
                and not result.pickoff_out
                and not result.pickoff_error
            ):
                self._resolve_got_away_advance(state, result)
            state.balls = adv.balls
            state.strikes = adv.strikes
            state.assert_count_valid(mid_count=True)
            result.next_state = state
            return result

        # A terminal plate appearance. Commit the terminal count for
        # inspection, resolve the steal, then the plate appearance, then roll
        # over.
        state.balls = adv.balls
        state.strikes = adv.strikes

        # With two outs, a third strike the catcher HOLDS is the third out
        # before any throw, so a steal staged on that pitch is void: no stolen
        # base, no caught stealing (the owner's decision 3 of 2026-10-01). The
        # real pool holds no attempt there, so a class draw never stages one;
        # the rule guards a staged steal (a test, the single pre-pitch draw).
        # A pickoff is thrown before the pitch and is never voided. A third
        # strike that got away keeps the dropped-third-strike order below.
        pending = self._pending_steal
        if (
            adv.event == EVENT_STRIKEOUT
            and int(state.outs) == OUTS_PER_INNING - 1
            and not self._last_pitch_got_away
            and pending is not None
            and pending.attempted
            and not pending.pickoff
        ):
            self._pending_steal = None
            result.steal_voided = "third_out_first"
            voided = self.running_game_tally.voided
            voided["third_out_first"] = voided.get("third_out_first", 0) + 1

        # The dropped-third-strike rule reads first base and the outs AT THE
        # PITCH. A steal runs on the pitch, and the loop resolves it below,
        # before the strikeout, so after a steal the rule reads this snapshot.
        # A pickoff is thrown BEFORE the pitch, so after a pickoff the live
        # state is the state at the pitch.
        first_open_at_pitch = state.bases.first is None
        outs_at_pitch = int(state.outs)
        self._resolve_steal_outcome(state, result)
        if not state.is_half_inning_over():
            if adv.is_contact:
                self._resolve_in_play(state, result)
            elif adv.event == EVENT_WALK:
                self._resolve_walk(state, result)
            elif adv.event == EVENT_HIT_BY_PITCH:
                # The walk's force mechanics, under its own canonical event.
                self._resolve_walk(state, result, event=EVENT_HIT_BY_PITCH)
            elif adv.event == EVENT_STRIKEOUT:
                if result.steal_attempted:
                    self._resolve_strikeout(
                        state,
                        result,
                        first_open_at_pitch=first_open_at_pitch,
                        outs_at_pitch=outs_at_pitch,
                    )
                else:
                    self._resolve_strikeout(state, result)

        # --- 7. the end of the plate appearance, then emit -------------------
        # Advance the batting order, then reset the count for the next batter
        # or roll the half-inning.
        self._end_of_pa(state, result)
        result.next_state = state
        return result

    # ===================================================================
    # The manager's decisions: the leverage index, the intentional walk
    # and the pitching change.
    # ===================================================================

    @staticmethod
    def compute_leverage(state: GameState) -> float:
        """A simple leverage index (LI) for the current base-out, score and
        inning spot.

        LI is the standard sabermetric idea: how much more the average event
        in this spot swings the win probability than an event in a neutral
        spot (LI 1.0). The real LI needs a win-expectancy table; this proxy
        multiplies the three drivers that dominate it, so the decisions stay
        transparent and need no database:

          * ``inning``: late innings raise LI, from ~0.6 in the 1st to ~2.0 by
            the 9th.
          * ``score_diff``: LI peaks in a tie or one-run game and decays as
            the margin grows: ``1 / (1 + |diff| * k)``.
          * the base-out state: runners on and fewer outs raise LI.

        The product is clamped to ``[0.05, 6.0]`` and is monotone in each
        driver, the one property the decisions rely on. The result is also
        written to ``state.manager.leverage``.
        """
        # Inning factor: ramps from ~0.6 in the 1st to ~2.0 by the 9th, flat after.
        inning = max(1, int(state.inning))
        inning_factor = 0.6 + 0.18 * min(inning - 1, 8)
        # Score factor: peaks at a tie (1.0) and decays with the margin.  Caps the
        # margin at 8 so a blowout floors the factor instead of vanishing.
        margin = min(abs(int(state.score_diff)), 8)
        score_factor = 1.0 / (1.0 + 0.55 * margin)
        # Base/out factor: more runners + fewer outs == more leverage.  A weighted
        # base count (runner nearer to scoring counts more) times the outs term.
        b = state.bases
        base_weight = (
            (0.9 if b.first is not None else 0.0)
            + (1.1 if b.second is not None else 0.0)
            + (1.3 if b.third is not None else 0.0)
        )
        outs = max(0, min(int(state.outs), 2))
        base_out_factor = 1.0 + 0.45 * base_weight * (3 - outs) / 3.0
        li = inning_factor * score_factor * base_out_factor
        li = float(max(0.05, min(li, 6.0)))
        state.manager.leverage = li
        return li

    def _manager_rng(self) -> float:
        """One [0, 1) draw from the machine's loop rng for a manager decision,
        so a fixed seed makes every decision deterministic."""
        return float(self.rng.random())

    def _pre_pitch_hook(self, state: GameState) -> None:
        """The decisions before every pitch: the intentional walk, then the
        single pre-pitch steal draw.

          1. **The intentional walk**: on a plate appearance's first pitch, a
             draw at the measured rate of its cell
             (:meth:`_should_issue_ibb`). A walk sets
             ``state.manager.intentional_walk_signalled``, and the count
             machine never runs on that pitch: the loop issues the walk.
          2. **The steal**: without the running game on the pitch, the steal
             opportunity draw runs here, before the pitch
             (:meth:`_steal_opportunity_draw`), unless a steal is already
             staged. With it, :meth:`step_pitch` runs the pickoff and the
             steal draws itself.

        With no manager wired no intentional walk fires; with no steal pool
        the draw stages nothing.
        """
        li = self.compute_leverage(state)
        mgr = state.manager
        # Reset the per-pitch signal: it applies to THIS pitch only.
        mgr.intentional_walk_signalled = False

        # --- (1) The intentional walk: the cell draw ---------------------------
        if self._should_issue_ibb(state):
            mgr.intentional_walk_signalled = True
            self.manager_decisions.append(
                {
                    "kind": "intentional_walk",
                    "inning": int(state.inning),
                    "leverage": li,
                    "batter_id": state.batter_id,
                }
            )
            return

        # --- (2) The single pre-pitch steal draw --------------------------------
        # A staged steal (a test's) stands. The decision is a draw from the
        # steal opportunity pool, where the manager's aggression is a WEIGHT on
        # attempted rows, never a gate in front of the draw: a gated chain once
        # attempted ZERO steals in production for ten weeks (SIM-495).
        if self._pending_steal is not None:
            return
        # In the running game on the pitch, step_pitch draws the pickoff
        # before the pitch and the steal after it, in the pitch's class group.
        if self._steal_order_active():
            return
        self._steal_opportunity_draw(state)

    def _should_issue_ibb(self, state: GameState) -> bool:
        """Decide an intentional walk: a draw at the REAL rate of the plate
        appearance's cell.

        ``sim.ibb_rates`` holds, for every (runners_state, outs, late, close)
        cell, how many real plate appearances entered it and how many were
        intentionally walked, over the pool's season window. One roll of the
        loop rng against ``issued / opportunities``, never a hand-tuned
        formula. The cell (late x close x base-out) IS the leverage context,
        measured instead of modelled.

        The draw fires ONCE per plate appearance, on its first pitch: a per-pitch
        roll compounds to 2.64x MLB's intentional-walk volume (SIM-429). A cell
        absent from the table has a measured rate of about 0 and never fires.
        With no manager wired, or no rate table loaded (a no-database test
        machine), no intentional walk fires.
        """
        if self.manager is None:
            return False
        rates = self.ibb_rates
        if not rates:
            return False
        # Once per PA: the first pitch is the only 0-0 pitch.
        if int(state.balls) != 0 or int(state.strikes) != 0:
            return False
        cell = (
            int(state.runners_state),
            int(state.outs),
            int(state.inning) >= _LATE_INNING,
            abs(int(state.home_score) - int(state.away_score)) <= 1,
        )
        rate = float(rates.get(cell, 0.0))
        if rate <= 0.0:
            return False
        return self._manager_rng() < rate

    def _start_of_pa_hook(self, state: GameState) -> None:
        """The decision at the START of a plate appearance, on its first
        pitch, before the intentional walk and the steal: the pitching change.

        The change is a draw from the change opportunity pool with the live
        manager's usage similarity as a weight, and the entering arm a draw
        from the live pen (the owner's decision of 2026-09-13). With
        ``self.manager is None`` nothing fires, so the no-database full-game
        tests run with no change.
        """
        if self.manager is None:
            return None
        li = self.compute_leverage(state)
        self._maybe_pull_starter(state, li)
        return None

    def _maybe_pull_starter(self, state: GameState, li: float) -> None:
        """The pitching change: a DRAW from the change opportunity pool at the
        pool's own rate for this boundary's cell, the live manager's usage
        similarity a weight. No floor, no ceiling, no formula. With the draw
        switch off (``manager_draw``), or no pool in the bundle, no change is
        drawn; the no-database synthetic bundle carries its own change pool.
        """
        if not self.manager_draw:
            return
        if self._pitching_change_by_draw(state):
            self._change_pitcher(state, li, forced=False, source="draw")

    def _pitching_change_by_draw(self, state: GameState) -> bool | None:
        """The boundary's inputs for the sampler's change draw: the current
        pitcher's key, whether he is the side's starter, whether this is the
        first plate appearance of the half, his pitches and batters faced so
        far, the situation from the fielding side's view and the fielding
        manager's key. None when the sampler has no change draw."""
        fp = self.full_pool_sampler
        draw = getattr(fp, "pitching_change_draw", None)
        if fp is None or draw is None or state.pitcher_id is None:
            return None
        pid = int(state.pitcher_id)
        defense = state.defense
        starter = state.home_starter_id if defense == Team.HOME else state.away_starter_id
        is_starter = starter is None or int(starter) == pid
        fld = state.home_score if defense == Team.HOME else state.away_score
        bat = state.away_score if defense == Team.HOME else state.home_score
        season = int(getattr(state, "season", 2024) or 2024)
        # The FIELDING side's manager keys his usage-similarity row.
        mid = state.home_manager_id if defense == Team.HOME else state.away_manager_id
        return draw(
            f"{pid}:{season}",
            is_starter=is_starter,
            new_half=int(state.half_pa_count) == 0,
            pitch_count=int(state.pitcher_pitch_count),
            batters_faced=int(state.pitcher_bf.get(pid, 0)),
            inning=int(state.inning),
            outs=int(state.outs),
            runners_state=int(state.runners_state),
            score_diff=int(fld) - int(bat),
            manager_key=(f"{int(mid)}:{season}" if mid is not None else None),
        )

    def _change_pitcher(self, state: GameState, li: float, *, forced: bool, source: str) -> None:
        """Bring in the reliever ``_pick_reliever`` selects and record the
        change in ``manager_decisions``. With no arm available the pitcher
        stays."""
        new_arm = self._pick_reliever(state, li)
        if new_arm is None:
            return  # bullpen empty -> degrade gracefully (stay with the starter).
        old = state.pitcher_id
        out_pitches = int(state.pitcher_pitch_count)
        out_bf = int(state.pitcher_bf.get(old, 0)) if old is not None else 0
        new_half = int(state.half_pa_count) == 0
        state.pitcher_id = int(new_arm)
        state.pitcher_pitch_count = 0  # fresh arm
        if state.half == Half.TOP:
            state.home_pitcher_id = int(new_arm)
        else:
            state.away_pitcher_id = int(new_arm)
        self.manager_decisions.append(
            {
                "kind": "pitching_change",
                "inning": int(state.inning),
                "leverage": li,
                "out_pitcher_id": old,
                "in_pitcher_id": int(new_arm),
                "forced": forced,
                "source": source,
                # The boundary's facts, for the manager probe and the lane.
                "pitch_count": out_pitches,
                "batters_faced": out_bf,
                "new_half": new_half,
            }
        )

    def _pick_reliever(self, state: GameState, li: float) -> int | None:
        """Choose the entering arm from the defending team's pen.

        The arm is a second draw from the live pen: each candidate's
        resemblance to the arm the drawn pool row brought in, in role, stuff,
        recent usage and hand (:meth:`FullPoolSampler.relief_arm_draw`). With
        every weight off, or no sampler, the pick is positional: in a
        high-leverage late spot the first arm (the closer, the arm the box
        listed first), otherwise the last. Pops the chosen arm so it cannot
        enter twice. None when no arm is available.
        """
        pen_map = state.manager.bullpen_available or {}
        team = state.defense
        arms = pen_map.get(team)
        if arms is None:
            arms = pen_map.get(int(team))
        if not arms:
            return None
        fp = self.full_pool_sampler
        draw = getattr(fp, "relief_arm_draw", None)
        if fp is not None and draw is not None:
            i = draw(
                list(arms),
                live_season=int(getattr(state, "season", 2024) or 2024),
                throw_hands=state.throw_hands,
                recent_usage=state.pitcher_recent_usage,
            )
            if i is not None:
                return int(arms.pop(int(i)))
        high_lev_late = li >= _HIGH_LEVERAGE and int(state.inning) >= _LATE_INNING
        if high_lev_late:
            return int(arms.pop(0))  # closer / highest-leverage arm.
        return int(arms.pop())  # middle reliever from the back.

    # ===================================================================
    # The running game: the steal, the pickoff and the got-away advance.
    # ===================================================================

    def _resolve_got_away_advance(self, state: GameState, result: PlayResult) -> None:
        """The drawn pitch got away: every runner advances one base, and a
        runner on third scores. The drawn row IS the play: its got-away fact
        came from a real passed ball or wild pitch, which is scored because a
        runner advanced. No random number, no out, no batter; with the bases
        empty nobody moves.

        The run accounting follows the steal of home, the other mid-pitch
        scoring path. The delta goes through :meth:`_commit_run_delta`. The
        run carries no RBI (Rule 9.04): ``steal_runs_scored`` is the
        no-RBI marker. On a NON-terminal pitch the runner's run and the
        pitcher's charge are credited here, because ``_accumulate_pa`` never
        runs; on a terminal pitch ``_accumulate_pa`` credits both. The run
        counts as earned: about 90% of real got-aways are wild pitches
        (earned, Rule 9.16), and the pool's flag does not tell the passed-ball
        minority apart.
        """
        b = state.bases
        if b.first is None and b.second is None and b.third is None:
            return
        pre_outs = int(state.outs)
        pre_bases = self._snapshot_bases(state)
        runs = 0
        scorer = pre_bases.third
        # Back to front so no move overwrites an occupied bag.
        if pre_bases.third is not None:
            self._move_runner(state, 3, 4)
            runs = 1
        if pre_bases.second is not None:
            self._move_runner(state, 2, 3)
            result.baserunner_advances[int(pre_bases.second)] = 3
        if pre_bases.first is not None:
            self._move_runner(state, 1, 2)
            result.baserunner_advances[int(pre_bases.first)] = 2
        self._check_bases(b)
        self._commit_run_delta(
            state,
            result,
            event="wild_pitch",
            result_hits=0,
            result_outs=0,
            result_runs=runs,
            pre_outs=pre_outs,
            pre_bases=pre_bases,
            batter_reached=False,
            runners_scored=runs,
            runners_retired=0,
        )
        if runs and scorer is not None:
            result.baserunner_advances[int(scorer)] = 0
            # No RBI on a got-away run (the same withholding a steal of home
            # uses — the field is the no-RBI marker, not steal-specific here).
            result.steal_runs_scored += runs
            # Credit the runner's box run ONLY on a NON-terminal pitch. On a
            # terminal pitch (a got-away strike three) ``_accumulate_pa`` runs
            # next and credits every runner whose ``baserunner_advances`` entry
            # reads 0; a credit here too would double the runner's run (the R
            # and HRR props read ``line.r``).
            if not result.pa_terminal:
                self._box_line(int(scorer)).r += 1
            if not result.pa_terminal and state.pitcher_id is not None:
                self._box_line(int(state.pitcher_id)).r_allowed += 1
                outs_lost = self._half_inning_error_outs_lost
                if int(state.outs) + outs_lost < 3:
                    self._box_line(int(state.pitcher_id)).er += 1

    def _resolve_steal_outcome(self, state: GameState, result: PlayResult) -> None:
        """Resolve the steal or pickoff staged on this pitch.

        On a SAFE steal the runner advances one base (scoring on a steal of
        home); on a CAUGHT stealing the runner is removed and ONE out is
        recorded. The out and any base-out delta go through
        :meth:`_commit_run_delta`. Records ``steal_attempted`` and
        ``steal_outcome`` on the ``PlayResult``. A no-op when nothing was
        staged.
        """
        steal = self._pending_steal
        # Consume and clear the staged attempt, so it never carries to the next pitch.
        self._pending_steal = None
        if steal is None or not steal.attempted:
            return
        if steal.pickoff:
            # A pickoff outcome is not a steal attempt: it never sets
            # steal_attempted or steal_outcome, and credits no stolen base and
            # no caught stealing except the picked-off runner who was breaking
            # (Rule 9.07(h)).
            self._resolve_pickoff(state, result, steal)
            return
        result.steal_attempted = True
        from_base = steal.from_base
        to_base = (
            steal.to_base
            if steal.to_base is not None
            else (_NEXT_BASE.get(from_base, 4) if from_base else 4)
        )
        rid = steal.runner_id
        # Measure the base-out state before _move_runner or _clear_base
        # changes it in place. ``moving`` is the runner actually standing on the
        # from-base: a steal staged from an empty bag moves no body, so the
        # transition facts below must say so rather than assume one.
        pre_outs = int(state.outs)
        pre_bases = self._snapshot_bases(state)
        moving = {1: pre_bases.first, 2: pre_bases.second, 3: pre_bases.third}.get(from_base)
        if steal.safe:
            result.steal_outcome = STEAL_SAFE
            # Move the runner off the from-base onto the to-base (or home).
            self._move_runner(state, from_base, to_base)
            # Credit the stolen base to the runner HERE, the one steal-commit
            # site, not in :meth:`_accumulate_pa`: a steal on a NON-terminal
            # pitch never reaches the end of the plate appearance.
            if rid is not None:
                self._box_line(int(rid)).sb += 1
            if to_base >= 4:
                # Steal of home: one run scores, through the run ledger. The
                # runner leaves third, so he is a body that scored.
                self._commit_run_delta(
                    state,
                    result,
                    event="stolen_base_home",
                    result_hits=0,
                    result_outs=0,
                    result_runs=1,
                    pre_outs=pre_outs,
                    pre_bases=pre_bases,
                    batter_reached=False,
                    runners_scored=1 if moving is not None else 0,
                    runners_retired=0,
                )
                # Mark the run as a STEAL run, so the terminal-pitch credit
                # withholds the batter's RBI (Rule 9.04(a) pays no RBI on a
                # stolen base).
                result.steal_runs_scored += 1
                if rid is not None:
                    result.baserunner_advances[rid] = 0
                    # The runner scored on the steal of home.
                    self._box_line(int(rid)).r += 1
                    # Mark the runner as credited, so a terminal pitch's
                    # ``_accumulate_pa`` skips exactly him (and no other scorer
                    # on the same pitch).
                    result.box_run_credited.add(int(rid))
                # Charge the pitcher the run, only on a NON-terminal pitch. On a
                # terminal pitch ``_accumulate_pa`` adds this play's
                # ``runs_scored`` (this run included) to r_allowed.
                if not result.pa_terminal and state.pitcher_id is not None:
                    self._box_line(int(state.pitcher_id)).r_allowed += 1
                    # A stolen-base run is EARNED (Rule 9.16(a)), and the
                    # non-terminal path never reaches ``_accumulate_pa``'s
                    # earned-run credit. It is unearned only when an earlier
                    # error means the inning should already be over (the rule
                    # ``_accumulate_pa`` applies).
                    outs_lost = self._half_inning_error_outs_lost
                    if int(state.outs) + outs_lost < 3:
                        self._box_line(int(state.pitcher_id)).er += 1
            elif rid is not None:
                result.baserunner_advances[rid] = to_base
        else:
            result.steal_outcome = STEAL_CAUGHT
            # Charge the caught stealing to the runner.
            if rid is not None:
                self._box_line(int(rid)).cs += 1
            # Remove the caught runner from his base, then commit the out
            # through the run ledger. A caught stealing RETIRES a baserunner;
            # the call states the retired count, so the ledger never guesses it.
            self._clear_base(state, from_base)
            self._commit_run_delta(
                state,
                result,
                event="caught_stealing",
                result_hits=0,
                result_outs=1,
                result_runs=0,
                pre_outs=pre_outs,
                pre_bases=pre_bases,
                batter_reached=False,
                runners_scored=0,
                runners_retired=1 if moving is not None else 0,
            )

            # Write NO ``baserunner_advances`` entry for the caught runner. An
            # entry of 0 means "scored" to ``_accumulate_pa``, which credits
            # every scorer on the pitch. Every path keeps the convention: a
            # retired runner has no entry.

    def _resolve_pickoff(
        self, state: GameState, result: PlayResult, steal: StealResolution
    ) -> None:
        """Resolve a drawn pickoff outcome.

        Three outcomes, mirroring the labeled pool rows:
          * out, advancing (``safe=False, pickoff_advancing=True``) — a
            picked-off CAUGHT STEALING: the runner broke for the next base and
            was tagged. One out, and the runner is charged a caught stealing
            (Rule 9.07(h)); the caught-stealing band's reference counts it.
          * out, plain (``safe=False``) — tagged at his own base. One out,
            NO caught-stealing credit.
          * error (``safe=True``) — an errant throw; the runner advances one
            base. No steal credit and no ledger delta, the same shape as a
            safe steal to 2B/3B (occupancy moves; no run, no out).
        """
        pre_outs = int(state.outs)
        pre_bases = self._snapshot_bases(state)
        from_base = steal.from_base
        to_base = (
            steal.to_base
            if steal.to_base is not None
            else (_NEXT_BASE.get(from_base, 4) if from_base else 4)
        )
        rid = steal.runner_id
        moving = {1: pre_bases.first, 2: pre_bases.second, 3: pre_bases.third}.get(from_base)
        if steal.safe:
            result.pickoff_error = True
            self._move_runner(state, from_base, to_base)
            if rid is not None:
                result.baserunner_advances[rid] = to_base
            return
        result.pickoff_out = True
        if steal.pickoff_advancing and rid is not None:
            self._box_line(int(rid)).cs += 1
        self._clear_base(state, from_base)
        self._commit_run_delta(
            state,
            result,
            event="caught_stealing" if steal.pickoff_advancing else "pickoff",
            result_hits=0,
            result_outs=1,
            result_runs=0,
            pre_outs=pre_outs,
            pre_bases=pre_bases,
            batter_reached=False,
            runners_scored=0,
            runners_retired=1 if moving is not None else 0,
        )

        # Write NO ``baserunner_advances`` entry for the retired runner:
        # ``_accumulate_pa`` reads an entry of 0 as "scored". A retired runner
        # has no entry on every path.

    @staticmethod
    def _move_runner(state: GameState, from_base: int | None, to_base: int) -> None:
        """Move a runner from ``from_base`` to ``to_base`` (4 == home/off bases)."""
        b = state.bases
        rid = {1: b.first, 2: b.second, 3: b.third}.get(from_base)
        StateMachine._clear_base(state, from_base)
        if to_base == 1:
            b.first = rid
        elif to_base == 2:
            b.second = rid
        elif to_base == 3:
            b.third = rid

        # to_base >= 4: scored — runner leaves the bases entirely.
        # No base-state check here: this is a low-level primitive with no ``self``,
        # and every caller validates once its whole move sequence is finished. A
        # check mid-sequence would fire on a legal intermediate state.

    @staticmethod
    def _clear_base(state: GameState, base: int | None) -> None:
        """Empty ``base`` (1-3); any other value does nothing."""
        b = state.bases
        if base == 1:
            b.first = None
        elif base == 2:
            b.second = None
        elif base == 3:
            b.third = None

    def _steal_order_active(self) -> bool:
        """True when the loop runs the running game on the pitch: the
        sampler's ``steal_pitch_class`` is on (``SIM_STEAL_PITCH_CLASS``) and
        its steal pool carries the pitch class (a bundle exported after
        migration 0031). Otherwise the steal and the pickoff are one draw
        before the pitch. Both reads must be exactly ``True``, so a duck-typed
        or mocked sampler keeps the single draw."""
        fp = self.full_pool_sampler
        if fp is None or getattr(fp, "steal_pitch_class", False) is not True:
            return False
        has = getattr(fp, "has_steal_classes", None)
        return callable(has) and has() is True

    @staticmethod
    def _lead_stealable_runner(state: GameState) -> tuple[Any, int, int] | None:
        """The lead stealable runner -> (runner id, his base, the target
        base), or None. On 1B with 2B open (target 2), or on 2B with 3B open
        (target 3, including 1B+2B — the lead runner drives)."""
        b = state.bases
        if b.first is not None and b.second is None:
            return b.first, 1, 2
        if b.second is not None and b.third is None:
            return b.second, 2, 3
        return None

    @staticmethod
    def _running_game_keys(state: GameState, runner_id: Any) -> tuple[str, str, str | None]:
        """The (runner, pitcher, catcher) keys the steal and pickoff draws
        read, as ``"{player id}:{season}"``; the catcher is the FIELDING
        side's, None when unknown."""
        season = int(getattr(state, "season", 2024) or 2024)
        pitcher = state.pitcher_id
        catcher = state.away_catcher_id if state.offense == Team.HOME else state.home_catcher_id
        return (
            f"{int(runner_id)}:{season}",
            f"{int(pitcher)}:{season}" if pitcher is not None else "",
            f"{int(catcher)}:{season}" if catcher is not None else None,
        )

    def _tally_pickoff(self, state: GameState, out: bool, error: bool) -> None:
        """Count one pickoff outcome at the count it was drawn at."""
        t = self.running_game_tally
        if out:
            t.pickoff_outs += 1
        elif error:
            t.pickoff_errors += 1
        key = (int(state.balls), int(state.strikes))
        t.pickoffs_by_count[key] = t.pickoffs_by_count.get(key, 0) + 1

    def _pickoff_before_the_pitch(self, state: GameState, result: PlayResult) -> bool:
        """Draw the pickoff for the lead stealable runner and resolve it
        now, before the pitch. True when a pickoff outcome
        happened — an out (a caught stealing when he was breaking) or a throw
        that got away and moved him up. One row of the count group answers;
        :meth:`_resolve_pickoff` commits it, with no steal credit either way."""
        fp = self.full_pool_sampler
        if fp is None or not fp.has_steal_pool():
            return False
        lead = self._lead_stealable_runner(state)
        if lead is None or lead[0] is None:
            return False
        runner_id, from_base, target = lead
        runner_key, pitcher_key, catcher_key = self._running_game_keys(state, runner_id)
        self.running_game_tally.pickoff_draws += 1
        drawn = fp.pickoff_draw(
            target,
            runner_key,
            pitcher_key,
            catcher_key,
            outs=int(state.outs),
            balls=int(state.balls),
            strikes=int(state.strikes),
            score_diff=int(state.score_diff),
        )
        if drawn is None:
            return False
        po_out, po_adv, po_err = drawn
        if not (po_out or po_err):
            return False
        self._tally_pickoff(state, bool(po_out), bool(po_err))
        self._resolve_pickoff(
            state,
            result,
            StealResolution(
                attempted=True,
                runner_id=runner_id,
                from_base=from_base,
                to_base=_NEXT_BASE.get(from_base, 4),
                safe=bool(po_err and not po_out),
                pickoff=True,
                pickoff_advancing=bool(po_adv),
            ),
        )
        return True

    def stage_steal(
        self,
        *,
        runner_id: int | None = None,
        from_base: int = 1,
        to_base: int | None = None,
        safe: bool,
    ) -> None:
        """Stage a steal attempt for :meth:`_resolve_steal_outcome`: the same
        pitch's when the steal draw stages it, the next pitch's when a test
        stages it between pitches.

        ``safe`` is the drawn row's own outcome (:meth:`_steal_opportunity_draw`
        passes it) or a test's explicit choice.
        """
        if to_base is None:
            to_base = _NEXT_BASE.get(from_base, 4)
        self._pending_steal = StealResolution(
            attempted=True,
            runner_id=runner_id,
            from_base=from_base,
            to_base=to_base,
            safe=bool(safe),
        )

    def _steal_aggression(self, state: GameState) -> float:
        """The batting side's manager weight on the steal draw's
        attempted rows — his measured ``steal_order_rate_per_1b_opp`` over the
        season's measured league mean, clamped to [0.05, 4.0]; exactly 1.0
        (neutral) with no manager wired, no profile or no league row."""
        if self.manager is None:
            return 1.0
        prof = (
            state.home_manager_profile if state.offense == Team.HOME else state.away_manager_profile
        ) or {}
        league = getattr(state, "manager_league_profile", None) or {}
        rate = prof.get("steal_order_rate_per_1b_opp")
        mean = league.get("steal_order_rate_per_1b_opp")
        if rate is None or mean is None or not (float(mean) > 0.0):
            return 1.0
        return float(min(max(float(rate) / float(mean), 0.05), 4.0))

    def _steal_opportunity_draw(self, state: GameState, *, pitch_class: str | None = None) -> None:
        """Stage a steal by drawing ONE row from the steal opportunity pool:
        a similarity-weighted draw, never a formula.

        ``pitch_class`` is the class of the pitch that came out. With it (the
        running game on the pitch) the draw runs AFTER the pitch among the real
        pitches of that count and that class, and stages a steal only (the
        pickoff was drawn before the pitch). Without it the draw runs before
        the pitch and its row may carry a pickoff outcome.

        Fires every pitch with a stealable lead runner: on 1B with 2B open
        (target 2), or on 2B with 3B open (target 3, including 1B+2B — the
        lead runner drives). The pool is per-pitch and its cell is the exact
        (outs, balls, strikes), so per-pitch and per-count attempt volume is
        the pool's own — no tuned constant. The drawn row's ``attempted`` flag
        decides whether the runner goes; its ``success`` flag decides safe or
        caught; :meth:`_resolve_steal_outcome` commits it. The manager's
        aggression is a WEIGHT on attempted rows, never a gate; with no
        manager wired it is neutral. A no-op when the sampler or the pool is
        absent.
        """
        fp = self.full_pool_sampler
        if fp is None or self._pending_steal is not None:
            return
        if not fp.has_steal_pool():
            return
        lead = self._lead_stealable_runner(state)
        if lead is None or lead[0] is None:
            return
        runner_id, from_base, target = lead
        runner_key, pitcher_key, catcher_key = self._running_game_keys(state, runner_id)
        # The manager's aggression: his measured steal-order rate over the
        # season's measured league mean, clamped, so even a manager who never
        # runs only DAMPS the draw (a weight, not a gate). There is no leverage
        # term: the draw's hard cell (outs, balls, strikes) and its score
        # kernel already carry how often real runners went at that leverage,
        # and a leverage multiplier cut ordinary-pitch attempts at second by
        # about 15% (the fit plan, SIM-476). A late-game residual, if one
        # shows, is a soft inning kernel on the draw, never a multiplier.
        aggression = self._steal_aggression(state)
        # The class keyword is passed only on the pitch, so a duck-typed
        # sampler without it keeps working.
        by_class: dict[str, Any] = {} if pitch_class is None else {"pitch_class": pitch_class}
        drawn = fp.steal_draw(
            target,
            runner_key,
            pitcher_key,
            catcher_key,
            outs=int(state.outs),
            balls=int(state.balls),
            strikes=int(state.strikes),
            score_diff=int(state.score_diff),
            aggression=aggression,
            **by_class,
        )
        if drawn is None:
            return
        if len(drawn) >= 5:
            attempted, success, po_out, po_adv, po_err = drawn[:5]
        else:
            # A duck-typed test sampler may return the (attempted, success) pair.
            (attempted, success), po_out, po_adv, po_err = drawn, False, False, False
        if po_out or po_err:
            # The drawn row carries a pickoff outcome, which pre-empts the
            # steal question for this pitch. It is staged like a steal and
            # resolved by _resolve_pickoff: an out retires the runner (a caught
            # stealing only when he was breaking), an errant throw moves him up.
            self._tally_pickoff(state, bool(po_out), bool(po_err))
            self._pending_steal = StealResolution(
                attempted=True,
                runner_id=runner_id,
                from_base=from_base,
                to_base=_NEXT_BASE.get(from_base, 4),
                safe=bool(po_err and not po_out),
                pickoff=True,
                pickoff_advancing=bool(po_adv),
            )
            return
        if not attempted:
            return
        self.stage_steal(runner_id=runner_id, from_base=from_base, safe=bool(success))

    # ===================================================================
    # The pitch draw
    # ===================================================================

    def _full_pool_outcome(self, state: GameState) -> str:
        """Draw a pitch outcome from the full-pool sampler.

        The pitch weight has three parts with three lifetimes, and this method
        refreshes each one on its own trigger:

          * ``f_pitcher`` (``new_half_inning``) scores the WHOLE pool against
            the pitcher. It changes only with the pitcher, the batter hand,
            the season or the fielding catcher, so it recomputes once per
            pitcher, not once per batter.
          * ``f_batter`` and the situation factor (``new_plate_appearance``)
            recompute when the batter changes OR the base-out state changes.
            The base-out state moves INSIDE a plate appearance on a steal, a
            wild pitch or a caught stealing, and the situation factor must
            follow it.

        A pitcher change invalidates the plate-appearance weight too, because
        ``new_plate_appearance`` multiplies the base that ``new_half_inning``
        builds.

        The count is in neither key: the draw conditions on the live count
        per pitch through the bucket CDFs."""
        fp = self.full_pool_sampler
        hand = state.bat_hand if state.bat_hand in fp.a.pools else "R"
        season = int(getattr(state, "season", 2024) or 2024)

        # --- lifetime 1: f_pitcher, per (pitcher, hand, season, catcher) ------
        # The fielding catcher is in the key so the receiving factor (staged
        # in new_half_inning) follows a catcher change.
        catcher = state.away_catcher_id if state.offense == Team.HOME else state.home_catcher_id
        pitcher_key = (state.pitcher_id, hand, season, catcher)
        if pitcher_key != self._fp_pitcher_key:
            self._fp_pitcher_key = pitcher_key
            # The new base invalidates the PA weight built on top of the old one.
            self._fp_pa_key = None
            self._fp_pa_fatigue = None  # a new arm, a fresh snapshot
            fp.new_half_inning(
                hand,
                f"{state.pitcher_id}:{season}",
                catcher_key=(f"{int(catcher)}:{season}" if catcher is not None else None),
            )

        # --- lifetimes 2 + 3: f_batter (per batter) x f_situation (per base-out)
        bat = state.home_score if state.offense == Team.HOME else state.away_score
        fld = state.away_score if state.offense == Team.HOME else state.home_score
        score_diff = max(-5, min(5, int(bat) - int(fld)))
        # base-out only; the count is conditioned per pitch via the draw bucket.
        base_out = (int(state.outs), int(state.runners_state), int(state.inning), score_diff)
        # The conditioning inputs, passed ONLY when a weight is on. Off (the
        # default), the call below takes two positional arguments, so a
        # duck-typed sampler with that signature still works.
        extra: dict[str, object] = {}
        if (
            float(getattr(fp, "fatigue_pc_sigma", 0.0)) > 0.0
            or float(getattr(fp, "fatigue_tto_sigma", 0.0)) > 0.0
        ):
            # Fatigue is a PLATE-APPEARANCE fact: snapshot it on the PA's first
            # pitch (the 0-0 count — no later pitch of a PA reads 0-0) and hold
            # it across mid-PA base-out rebuilds. ``pitcher_pitch_count`` was
            # already incremented for THIS pitch, so "pitches before the PA" is
            # one less; ``pitcher_bf`` counts COMPLETED PAs, so it already reads
            # "batters faced before this PA" — the pool's own definition.
            if (int(state.balls) == 0 and int(state.strikes) == 0) or self._fp_pa_fatigue is None:
                self._fp_pa_fatigue = (
                    max(0, int(state.pitcher_pitch_count) - 1),
                    times_through_order(state.pitcher_bf.get(state.pitcher_id, 0)),
                )
            extra["pitch_count"], extra["tto"] = self._fp_pa_fatigue
        # The cell index and the batting-side weight read the live batting side.
        if float(getattr(fp, "pitch_home_off_weight", 1.0)) != 1.0 or bool(
            getattr(fp, "pitch_cell_index", False)
        ):
            extra["bat_home"] = state.offense == Team.HOME
        pa_key = (state.batter_id, season, base_out, tuple(sorted(extra.items())))
        if pa_key != self._fp_pa_key:
            self._fp_pa_key = pa_key
            fp.new_plate_appearance(
                f"{state.batter_id}:{season}",
                np.array(base_out, dtype=np.float32),
                **extra,
            )
        outcome = fp.draw(state.balls, state.strikes)
        # Carry the drawn row's got-away fact to the resolvers (read only when
        # the switch is on).
        if self._got_away:
            self._last_pitch_got_away = fp.last_pitch_got_away()
        return outcome

    # ===================================================================
    # The ball in play: the fielding draw, the drawn row's transition
    # and the advancement draws.
    # ===================================================================

    def _full_pool_fielding(self, state: GameState) -> FieldingSignal | None:
        """Draw a batted ball from the batter hand's batted-ball pool,
        hard-filtered to the live base-out cell -> a :class:`FieldingSignal`
        carrying the drawn row's whole transition. None when no sampler or
        batted-ball pool is wired: the count machine then leaves the in-play
        pitch unresolved."""
        fp = self.full_pool_sampler
        if fp is None or not fp.has_battedball():
            return None
        hand = state.bat_hand if state.bat_hand in fp.a.bb_pools else "R"
        season = int(getattr(state, "season", 2024) or 2024)
        bat = state.home_score if state.offense == Team.HOME else state.away_score
        fld = state.away_score if state.offense == Team.HOME else state.home_score
        sd = max(-5, min(5, int(bat) - int(fld)))
        sit = np.array(
            [state.balls, state.strikes, state.outs, state.runners_state, state.inning, sd],
            dtype=np.float32,
        )
        # The live pitcher's hand, for the platoon weight (``SIM_BB_PLATOON``).
        pthrows = state.throw_hand if self._bb_platoon else None
        # The FIELDING team's defense map, for the fielder factor. The batting
        # side and the park run factor go to the call below; the sampler reads
        # each only when its weight is on.
        defense = state.home_defense if state.defense == Team.HOME else state.away_defense
        # The DRAWN pitch's geometry, so the batted ball agrees with the pitch
        # that produced it. Passed only when the kernel is on
        # (``SIM_BB_PITCH_SIGMA`` > 0); off, the call is unchanged.
        bb_extra: dict[str, object] = {}
        if float(getattr(fp, "bb_pitch_sigma", 0.0)) > 0.0:
            pg = fp.last_pitch_geom()
            if pg is not None:
                bb_extra["pitch_geom"] = pg
        # The batted ball BORN in the pitch-result draw (the result row's own,
        # through the artifact's pitch-id join). Passed only when a reader is
        # on: the born kernel, the class filter, the wall-zone rule or the
        # fence stage.
        if (
            float(getattr(fp, "bb_born_sigma", 0.0)) > 0.0
            or bool(getattr(fp, "bb_class_filter", False))
            or bool(getattr(fp, "park_wall_zone_only", False))
            or bool(getattr(fp, "fence_stage", False))
        ):
            reader = getattr(fp, "last_born_batted_ball", None)
            born = reader() if reader is not None else None
            if born is not None:
                bb_extra["born_bb"] = born
        # The live park for the fence stage (``state.park`` holds the venue
        # id; passed only when the stage is on).
        if bool(getattr(fp, "fence_stage", False)):
            bb_extra["venue_id"] = _venue_of(state)
        fp.battedball_new_pa(
            hand,
            f"{state.batter_id}:{season}",
            sit,
            pitcher_throws=pthrows,
            bat_home=(state.offense == Team.HOME),
            park_run_factor=float(getattr(state, "park_run_factor", 1.0) or 1.0),
            defense_map=defense or None,
            live_season=season,
            **bb_extra,
        )
        ev, rh, _ro, la = fp.battedball_draw()
        # The draw was hard-filtered to the live base-out cell and the drawn
        # row carries its whole transition: the row IS the play (the event, the
        # outs, WHO is out, every movement). A bundle without the transition
        # columns is a data defect; there is no other in-play path.
        tr = fp.last_transition()
        if tr is None:
            raise RuntimeError(
                "SIM-486: the batted-ball draw returned no transition — the bundle "
                "predates sim510.1 (no r1_dest / dest_ok / is_air columns). Rebuild "
                "the engine artifacts; there is no legacy resolution path."
            )
        live_fid, _pos = self._live_fielder_at_drawn_position(state, fp)
        return FieldingSignal(
            event=ev,
            result_hits=int(rh),
            result_outs=int(_ro),
            result_runs=0,
            launch_angle=float(la),
            is_error=(ev == "field_error"),
            fielder_id=live_fid,
            exit_velo=float(tr.get("ev", 0.0)),
            spray_angle=float(tr.get("spray", 0.0)),
            transition=tr,
        )

    def _live_fielder_at_drawn_position(
        self, state: GameState, fp
    ) -> tuple[int | None, str | None]:
        """The LIVE defender at the drawn pool row's position.

        The pool row says WHERE the ball went; the live defense map says WHO
        fields it in this game. Returns ``(fielder_id, position_name)``: the
        attribution for the play record and the arm the advancement draws
        condition on. ``(None, None)`` when the bundle or the defense map lacks
        the data (the draws then skip the arm factor).
        """
        f = fp.last_battedball_fielder()
        if f is None:
            return None, None
        pos_str = FIELD_POSITION_NAMES.get(int(f[0]))
        if pos_str is None:
            return None, None
        defense = state.home_defense if state.defense == Team.HOME else state.away_defense
        cur = defense.get(pos_str) if defense else None
        return (int(cur) if cur else None), pos_str

    @staticmethod
    def _normalized_dests(tr: dict, hit: int) -> dict[int, int]:
        """The drawn row's destinations with the five DISCRETIONARY movements
        clamped to station-to-station, so no extra base counts twice. The
        advancement draws are the sole authority on those extra bases; the
        row's own sends are the data for the opportunity pools.

        Keys 1/2/3 = the pre-pitch runner on that base; key 0 = the batter.
        Everything OUTSIDE the five scenarios is row truth at real data
        frequencies: forces, double plays, fielders' choices, doubled-off
        runners (dest 0 WITHOUT the advancing flag — no tag decision existed),
        productive ground-out advancement, a runner held on an infield hit,
        and a runner cut down at the plate from 3B on a single (not one of
        the five — station-to-station never converts a row out into a safe
        outside the enumerated movements).
        """
        d1, d2, d3, bd = int(tr["r1"]), int(tr["r2"]), int(tr["r3"]), int(tr["batter"])
        if hit == 1:  # a single
            if d1 >= 3 or (d1 == 0 and tr["adv1"]):
                d1 = 2  # scenario 1 — 1st -> 3rd on a single
            if d2 == 4 or (d2 == 0 and tr["adv2"]):
                d2 = 3  # scenario 2 — 2nd -> home on a single
            if bd >= 2 or bd == 0:
                bd = 1  # scenario 5 — the batter stretch
        elif hit == 2:  # a double
            if d1 == 4 or (d1 == 0 and tr["adv1"]):
                d1 = 3  # scenario 3 — 1st -> home on a double
            if bd >= 3 or bd == 0:
                bd = 2  # scenario 5 — the batter stretch
        elif hit == 0 and tr.get("is_air") and int(tr["batter"]) == 0:
            # scenario 4 — tag-ups on a caught ball, any runner.
            if d3 == 4 or (d3 == 0 and tr["adv3"]):
                d3 = 3
            if d2 >= 3 or (d2 == 0 and tr["adv2"]):
                d2 = 2
            if d1 >= 2 or (d1 == 0 and tr["adv1"]):
                d1 = 1
        return {1: d1, 2: d2, 3: d3, 0: bd}

    @staticmethod
    def _seat(seats: dict[int, int | None], want: int, rid: int) -> int:
        """Seat a body on ``want``, else the nearest open bag — downward first
        (can't-pass), then upward — else return 4: the body is forced home.

        A body is NEVER overwritten or dropped. A rare row whose normalized
        destinations collide would otherwise lose a runner and break the
        runner-conservation check (``Bases.assert_transition``). Such a row
        degrades to a forced-advance chain: every body keeps a bag or scores.
        The shape is about one plate appearance in 100,000; the upward and
        scoring branches are that tail, never the common path.
        """
        for b in (want, want - 1, want - 2, want + 1, want + 2):
            if 1 <= b <= 3 and seats[b] is None:
                seats[b] = rid
                return b
        return 4  # every bag taken: the chain forces the body home

    def _resolve_in_play_transition(
        self,
        state: GameState,
        result: PlayResult,
        sig: FieldingSignal,
        pre_outs: int,
        pre_bases: Bases,
    ) -> None:
        """Apply the drawn transition row: the row IS the play.

        The row was hard-filtered to the live base-out cell, so its per-base
        destinations apply one to one to the live runners: the event, the
        outs, WHO is out, and every forced or automatic movement come from the
        row. The five discretionary movements are normalized to
        station-to-station (:meth:`_normalized_dests`); the advancement draws
        below decide those extra bases, and a tag from third scores sacrifice
        flies. ``runners_retired`` is a real body count: the commit checks the
        out count against the bodies (``Bases.assert_transition``).
        """
        tr = sig.transition or {}
        hit = int(sig.result_hits)
        event_label = sig.event
        # A drawn sac-fly row's score was normalized away; the tag draw from
        # third (scenario 4) re-decides it and relabels the play.
        if event_label in ("sac_fly", "sacrifice_fly"):
            event_label = "field_out"
        ndest = self._normalized_dests(tr, hit)
        # --- 1. apply the row to the LIVE runners ---------------------------
        # The batter seats FIRST: his bag on a hit is law (a single puts him
        # on first). Runners then seat lead-first; a rare colliding row falls
        # through _seat's no-body-lost ladder (down, up, home).
        seats: dict[int, int | None] = {1: None, 2: None, 3: None}
        advances: dict[int, int] = {}
        runs = 0
        runners_retired = 0  # bodies removed from BASES (the batter counts
        # here only when he reached first — assert_transition's contract)
        bid = state.batter_id if state.batter_id is not None else -1
        bd = ndest[0]
        batter_reached = bd >= 1
        plate_out = 1 if bd == 0 else 0
        if bd == 4:
            runs += 1
            advances[bid] = 0
        elif bd >= 1:
            placed = self._seat(seats, bd, bid)
            if placed >= 4:
                runs += 1
                advances[bid] = 0
            else:
                advances[bid] = placed
        for frm, rid in ((3, pre_bases.third), (2, pre_bases.second), (1, pre_bases.first)):
            if rid is None:
                continue
            d = ndest[frm]
            if d < 0:
                d = frm  # no pool runner on this base — impossible under the
                # hard filter; hold the live runner (defensive)
            if d == 4:
                runs += 1
                advances[rid] = 0
            elif d == 0:
                runners_retired += 1
            else:
                placed = self._seat(seats, d, rid)
                if placed >= 4:
                    runs += 1
                    advances[rid] = 0
                else:
                    advances[rid] = placed
        state.bases = Bases(first=seats[1], second=seats[2], third=seats[3])
        self._check_bases(state.bases)
        # --- 2. the five-scenario advancement draws ------------------------
        outs_now = int(pre_outs) + runners_retired + plate_out
        adv_runs = adv_retired = 0
        if outs_now < OUTS_PER_INNING:
            adv_runs, adv_retired, event_label = self._run_advancement_draws(
                state,
                result,
                sig,
                tr,
                hit,
                pre_bases,
                pre_outs,
                outs_now,
                advances,
                event_label,
            )
            runs += adv_runs
            runners_retired += adv_retired
        # --- 3. record + commit --------------------------------------------
        result.event = event_label
        result.fielder_id = sig.fielder_id
        result.is_error = sig.is_error
        result.exit_velo = sig.exit_velo
        result.launch_angle = sig.launch_angle
        result.spray_angle = sig.spray_angle
        if advances:
            result.baserunner_advances.update({k: v for k, v in advances.items() if k != -1})
        self._commit_run_delta(
            state,
            result,
            event=event_label,
            result_hits=hit,
            result_outs=int(runners_retired + plate_out),
            result_runs=int(runs),
            pre_outs=pre_outs,
            pre_bases=pre_bases,
            batter_reached=batter_reached,
            runners_scored=int(runs),
            runners_retired=int(runners_retired),
        )

    def _run_advancement_draws(
        self,
        state: GameState,
        result: PlayResult,
        sig: FieldingSignal,
        tr: dict,
        hit: int,
        pre_bases: Bases,
        pre_outs: int,
        outs_now: int,
        advances: dict[int, int],
        event_label: str,
    ) -> tuple[int, int, str]:
        """The per-runner attempt and outcome draws for the five
        discretionary scenarios. Returns ``(runs, retired, event_label)`` and
        mutates ``state.bases`` + ``advances`` in place.

        Lead-first with can't-pass occupancy; if the lead runner does not
        attempt, no trailing draws — EXCEPT the batter-stretch draw, which
        stands alone (advance-on-the-throw is folded into it, an accepted
        approximation). Every advancement out is a TAG play, so Rule 5.08
        timing is free: runs banked by earlier (lead) resolutions stand when
        a trailing tag-out ends the inning, and no draw fires once the third
        out is recorded. A tag from 3B that scores on a caught ball relabels
        the play ``sacrifice_fly`` after the fact (no at-bat, an RBI).
        """
        fp = self.full_pool_sampler
        if fp is None or not fp.has_advancement():
            return 0, 0, event_label
        season = int(getattr(state, "season", 2024) or 2024)
        fid, pos_str = self._live_fielder_at_drawn_position(state, fp)
        fielder_key = f"{fid}:{pos_str}:{season}" if fid and pos_str else None
        ev = float(tr.get("ev", 0.0))
        la = float(sig.launch_angle or 0.0)
        spray = float(tr.get("spray", 0.0))
        dist = float(tr.get("dist", 0.0))
        seats: dict[int, int | None] = {
            1: state.bases.first,
            2: state.bases.second,
            3: state.bases.third,
        }
        runs = retired = 0
        outs = int(outs_now)
        bid = state.batter_id if state.batter_id is not None else -1

        def draw(scen: int, frm: int, tgt: int, rid: int):
            return fp.advancement_draw(
                scen,
                frm,
                tgt,
                f"{int(rid)}:{season}",
                fielder_key,
                outs=int(pre_outs),
                exit_velo=ev,
                launch_angle=la,
                spray_angle=spray,
                hit_distance=dist,
            )

        def resolve(rid: int, cur: int, safe_to: int, extra_to: int | None, res) -> bool:
            """Apply one draw. Returns True when the runner ATTEMPTED."""
            nonlocal runs, retired, outs
            if res is None:
                return False
            attempted, safe, extra = res
            if not attempted:
                return False
            seats[cur] = None
            if extra and extra_to is not None:
                place = extra_to
            elif safe or extra:
                place = safe_to
            else:
                retired += 1
                outs += 1
                advances.pop(rid, None)
                return True
            if place >= 4:
                runs += 1
                advances[rid] = 0
            else:
                placed = self._seat(seats, place, rid)
                if placed >= 4:
                    runs += 1
                    advances[rid] = 0
                else:
                    advances[rid] = placed
            return True

        if hit == 1:  # a single
            lead_declined = False
            r2 = pre_bases.second
            if r2 is not None and seats[3] == r2 and outs < OUTS_PER_INNING:
                lead_declined = not resolve(r2, 3, 4, None, draw(2, 2, 4, r2))
            r1 = pre_bases.first
            if (
                r1 is not None
                and seats[2] == r1
                and seats[3] is None
                and not lead_declined
                and outs < OUTS_PER_INNING
            ):
                lead_declined = not resolve(r1, 2, 3, 4, draw(1, 1, 3, r1))
            if bid != -1 and seats[1] == bid and seats[2] is None and outs < OUTS_PER_INNING:
                resolve(bid, 1, 2, 3, draw(5, 0, 2, bid))
        elif hit == 2:  # a double
            lead_declined = False
            r1 = pre_bases.first
            if r1 is not None and seats[3] == r1 and outs < OUTS_PER_INNING:
                lead_declined = not resolve(r1, 3, 4, None, draw(3, 1, 4, r1))
            if bid != -1 and seats[2] == bid and seats[3] is None and outs < OUTS_PER_INNING:
                resolve(bid, 2, 3, 4, draw(5, 0, 3, bid))
        elif hit == 0 and tr.get("is_air") and int(tr.get("batter", -1)) == 0:
            lead_declined = False
            r3 = pre_bases.third
            if r3 is not None and seats[3] == r3 and outs < OUTS_PER_INNING:
                went = resolve(r3, 3, 4, None, draw(4, 3, 4, r3))
                if went and advances.get(r3) == 0:
                    # The tag from third scored on a caught ball: the play IS
                    # a sacrifice fly (no at-bat, an RBI).
                    event_label = "sacrifice_fly"
                lead_declined = not went
            r2 = pre_bases.second
            if (
                r2 is not None
                and seats[2] == r2
                and seats[3] is None
                and not lead_declined
                and outs < OUTS_PER_INNING
            ):
                lead_declined = not resolve(r2, 2, 3, 4, draw(4, 2, 3, r2))
            r1 = pre_bases.first
            if (
                r1 is not None
                and seats[1] == r1
                and seats[2] is None
                and not lead_declined
                and outs < OUTS_PER_INNING
            ):
                resolve(r1, 1, 2, 3, draw(4, 1, 2, r1))
        state.bases = Bases(first=seats[1], second=seats[2], third=seats[3])
        self._check_bases(state.bases)
        return runs, retired, event_label

    def _resolve_in_play(self, state: GameState, result: PlayResult) -> None:
        """Resolve an in-play plate appearance: the fielding draw, then the
        advancement draws, then ONE commit through the run ledger.

        The drawn row IS the play: :meth:`_full_pool_fielding` draws it from
        the live base-out cell, and :meth:`_resolve_in_play_transition` applies
        its destinations to the live runners, runs the advancement draws for
        the discretionary extra bases and commits.

        In count-machine-only mode (no sampler, or a bundle with no batted-ball
        pool) the in-play outcome is left as an unresolved terminal
        (``event=None``) so the count machine can still be driven alone.
        """
        result.pa_terminal = True
        # Measure the base-out state HERE, at the top, above everything:
        # _resolve_in_play_transition rebuilds the whole base state, and the
        # ledger needs the state as it was before it. A snapshot below the
        # mutator reads the after-state as the before-state (SIM-499).
        pre_outs = int(state.outs)
        pre_bases = self._snapshot_bases(state)
        sig = self._full_pool_fielding(state)
        if sig is None:
            # Count-machine-only mode: terminal in-play, resolution handed off.
            result.event = None
            return
        self._resolve_in_play_transition(state, result, sig, pre_outs, pre_bases)

    # ===================================================================
    # The plate appearances that end without a ball in play: the walk,
    # the hit by pitch, the intentional walk, the strikeout and the
    # dropped third strike.
    # ===================================================================

    def _resolve_walk(self, state: GameState, result: PlayResult, event: str = EVENT_WALK) -> None:
        """Resolve ball four: force the runners and score any forced run,
        through the run ledger.

        A hit by pitch awards first base with the same force mechanics, so it
        resolves here too: pass ``event=EVENT_HIT_BY_PITCH`` and the play
        carries its own canonical event (never counted as a walk).

        A walk puts the batter on first and pushes each runner ahead only when
        the bag behind him is occupied (a true force). Each forced advance is
        recorded in ``result.baserunner_advances``, so the per-runner run
        credit in :meth:`_accumulate_pa` fires for a run the walk forces home.
        """
        result.event = event
        result.pa_terminal = True
        b = state.bases
        # Measure the base-out state BEFORE the force pushes anyone. ``b`` is
        # changed in place below, so the ledger needs a copy, not a reference
        # (SIM-499).
        pre_outs = int(state.outs)
        pre_bases = self._snapshot_bases(state)
        # Capture the runners before the push overwrites them: the advances
        # dict is keyed on the runner who moved, not the bag.
        rid_1 = b.first
        rid_2 = b.second
        rid_3 = b.third
        # A walk forces runners only on consecutive occupancy from 1B.
        forced_run = 0
        if rid_1 is not None:
            if rid_2 is not None:
                if rid_3 is not None:
                    forced_run = 1  # bases loaded -> run forced home
                    # Runner on 3B scored (end_base == 0 triggers the R credit).
                    result.baserunner_advances[int(rid_3)] = 0
                # push 2B -> 3B
                b.third = rid_2
                result.baserunner_advances[int(rid_2)] = 3
            # push 1B -> 2B
            b.second = rid_1
            result.baserunner_advances[int(rid_1)] = 2
        # Batter to 1B, unconditionally. With no batter set (the count-machine
        # path, which runs with no lineups) first base is simply vacant: the
        # push above already moved its runner to second, and keeping him on
        # first too would stand one runner on two bags.
        b.first = state.batter_id
        self._check_bases(b)
        if state.batter_id is not None:
            result.baserunner_advances[state.batter_id] = 1
        # The walk's after-state is deterministic: the batter reaches 1B (unless
        # no batter is set), and any forced run is a body that left the bases.
        # No runner is retired on a walk.
        self._commit_run_delta(
            state,
            result,
            event=event,
            result_hits=0,
            result_outs=0,
            result_runs=forced_run,
            pre_outs=pre_outs,
            pre_bases=pre_bases,
            batter_reached=state.batter_id is not None,
            runners_scored=forced_run,
            runners_retired=0,
        )

    def _issue_intentional_walk(self, state: GameState) -> PlayResult:
        """Issue the intentional walk the manager's hook signalled.

        No pitch is thrown: the batter is awarded first base through the walk's
        force mechanics, and the plate appearance rolls over (the batting order
        advances; the count resets or the half-inning rolls). The result's
        ``pitch_outcome`` reads ``"ball"``, since an intentional walk is
        recorded as four balls.

        The play carries its OWN canonical event, ``intentional_walk``, so the
        box credits a walk and a non-at-bat while the lane's intentional-walk
        band can still see it.
        """
        result = PlayResult(
            pitch_outcome="ball",
            is_contact=False,
            pa_terminal=True,
            event=EVENT_INTENTIONAL_WALK,
            # The walk names the pitcher who issues it and his side.
            pitcher_id=state.pitcher_id,
            fielding_team=state.defense,
        )
        # Consume the signal so it never carries to the next pitch / PA.
        state.manager.intentional_walk_signalled = False
        self._resolve_walk(state, result, event=EVENT_INTENTIONAL_WALK)
        self._end_of_pa(state, result)
        result.next_state = state
        return result

    def _resolve_strikeout(
        self,
        state: GameState,
        result: PlayResult,
        *,
        first_open_at_pitch: bool | None = None,
        outs_at_pitch: int | None = None,
    ) -> None:
        """Resolve strike three, the dropped third strike included.

        An ordinary strikeout commits one out through the run ledger. On a
        dropped third strike (a swinging strike three that got away, with
        first base open or two outs) the batter reaches first and no out is
        recorded.

        The reach commits as a STRIKEOUT, because the play is one: official
        scoring credits the pitcher's strikeout and charges the batter's
        (Rule 9.15(a)(3)). A run the reach forces home pays no RBI: Rule
        9.04(a) pays one only on a hit, a sacrifice, an infield out, a
        fielder's choice or a bases-full award, and this run scores on the
        wild pitch or the passed ball. ``first_open_at_pitch`` and
        ``outs_at_pitch`` carry the state at the pitch after a steal on the
        same pitch has moved it (:meth:`step_pitch`). Without them, the live
        state is the state at the pitch.
        """
        result.event = EVENT_STRIKEOUT
        result.pa_terminal = True
        # Read the dropped-third-strike rule at the pitch, before this method
        # moves anyone. A got-away strike three that CANNOT award first (1B
        # occupied, under two outs) still advances the runners: the ball
        # still got away. The advance commits its own delta. The strikeout's
        # snapshots below then measure the post-advance state, so the two
        # commits chain like a steal and a strikeout.
        d3k = self._dropped_third_strike(
            state,
            result,
            first_open_at_pitch=first_open_at_pitch,
            outs_at_pitch=outs_at_pitch,
        )
        # One mover per pitch, as on a non-terminal pitch: when a steal or a
        # pickoff already resolved this pitch's baserunning, the got-away
        # moves nobody.
        #
        # The advance runs on the dropped-third-strike reach too, BEFORE the
        # batter takes first (the owner's decision 4 of 2026-10-01). Every
        # runner moves up one base while the ball is loose (28 of 32 real
        # unforced runners moved, 2023-2026); a runner on third scores with no
        # RBI. First base is then open, so the reach below pushes nobody.
        if (
            self._last_pitch_got_away
            and not result.steal_attempted
            and not result.pickoff_out
            and not result.pickoff_error
        ):
            b = state.bases
            on_base = sum(x is not None for x in (b.first, b.second, b.third))
            self._resolve_got_away_advance(state, result)
            if d3k:
                self.running_game_tally.d3k_runners_moved += on_base
        # Measure the base-out state before _force_on_reach can push anyone:
        # ``_force_on_reach`` changes ``state.bases`` in place.
        pre_outs = int(state.outs)
        pre_bases = self._snapshot_bases(state)
        if d3k:
            # The batter reaches first with no out, pushing forced runners as a
            # walk does. After the got-away advance above first base is open,
            # so the push moves nobody unless a steal or a pickoff on this
            # pitch skipped the advance.
            self.running_game_tally.d3k_reaches += 1
            forced_run = self._force_on_reach(state, result)
            # The forced run scores on the wild pitch or the passed ball, not
            # on the batter, so it pays no RBI. The got-away advance and the
            # steal of home use the same marker.
            #
            # The run stays EARNED. The pool's got-away flag has no kind, so
            # the loop cannot tell a wild pitch (earned) from a passed ball
            # (unearned). About seven in ten real uncaught third strikes are
            # wild pitches (2023-2026). Splitting the charge needs a kind
            # column on the pitch pool and a rebuild.
            result.steal_runs_scored += forced_run
            # The reach commits as a strikeout and is not a hit
            # (``result_hits=0``). The run value comes from the two base-out
            # states, never from the label.
            self._commit_run_delta(
                state,
                result,
                event=EVENT_STRIKEOUT,  # the batter struck out and reached 1B
                result_hits=0,
                result_outs=0,
                result_runs=forced_run,
                pre_outs=pre_outs,
                pre_bases=pre_bases,
                batter_reached=state.batter_id is not None,
                runners_scored=forced_run,
                runners_retired=0,
            )
            return
        # Ordinary strikeout: one out, no base/score change beyond the out.  The
        # batter is retired at the plate, so he never becomes a runner and he is
        # NOT a retired baserunner: the bases do not move at all.
        self._commit_run_delta(
            state,
            result,
            event=EVENT_STRIKEOUT,
            result_hits=0,
            result_outs=1,
            result_runs=0,
            pre_outs=pre_outs,
            pre_bases=pre_bases,
            batter_reached=False,
            runners_scored=0,
            runners_retired=0,
        )

    def _dropped_third_strike(
        self,
        state: GameState,
        result: PlayResult,
        *,
        first_open_at_pitch: bool | None = None,
        outs_at_pitch: int | None = None,
    ) -> bool:
        """The dropped-third-strike rule: may the batter run to first?

        Only on a swinging strike three, and only when first base is OPEN or
        there are two outs (the official rule). Whether the ball got away is
        the DRAWN PITCH ROW's own fact: the row was a real uncaught third
        strike, with no roll and no formula. Without that fact it is an
        ordinary strikeout.

        The rule reads first base and the outs AT THE PITCH. When a steal on
        the same pitch has moved them, the caller passes the snapshot it took
        before the steal resolved. Otherwise this method reads the live state.

        Known gap: Rule 5.05(a)(2) also lets the batter run on a CALLED third
        strike that is not caught. This predicate reads swinging strikes only.
        The window holds two such rows, both in 2026 (of 296 uncaught third
        strikes in 2023-2026).
        """
        if result.pitch_outcome != "swinging_strike":
            return False
        first_base_open = (
            state.bases.first is None if first_open_at_pitch is None else first_open_at_pitch
        )
        outs = int(state.outs) if outs_at_pitch is None else int(outs_at_pitch)
        two_outs = outs >= OUTS_PER_INNING - 1
        if not (first_base_open or two_outs):
            return False
        return bool(self._last_pitch_got_away)

    def _force_on_reach(self, state: GameState, result: PlayResult) -> int:
        """Place the batter on first and force the runners behind him (the
        dropped-third-strike reach; the walk has its own copy in
        :meth:`_resolve_walk`). Returns the forced runs.

        Every forced runner is recorded in ``result.baserunner_advances`` as
        :meth:`_resolve_walk` records them. A run forced home from third is
        written as ``0`` ("scored"), because :meth:`_accumulate_pa` credits a
        runner's box run only from that entry (the R and HRR props read
        ``line.r``).
        """
        b = state.bases
        # Capture the pre-shift runner identities: the advances dict is keyed
        # on the runner who moved, not the bag.
        rid_1 = b.first
        rid_2 = b.second
        rid_3 = b.third
        forced_run = 0
        if rid_1 is not None:
            if rid_2 is not None:
                if rid_3 is not None:
                    forced_run = 1
                    result.baserunner_advances[int(rid_3)] = 0
                b.third = rid_2
                result.baserunner_advances[int(rid_2)] = 3
            b.second = rid_1
            result.baserunner_advances[int(rid_1)] = 2
        b.first = state.batter_id if state.batter_id is not None else b.first
        self._check_bases(b)
        if state.batter_id is not None:
            result.baserunner_advances[state.batter_id] = 1
        return forced_run

    # ===================================================================
    # The run ledger: every run value and out goes through here
    # ===================================================================

    @staticmethod
    def _snapshot_bases(state: GameState) -> Bases:
        """Copy the current base state.

        Several resolvers change ``state.bases`` **in place** before they
        commit, so a caller that keeps a reference keeps the changed object,
        and a ledger fed that reference reads the state AFTER the play as the
        state before it (SIM-499). Every caller of :meth:`_commit_run_delta`
        takes this copy first, at the top of the resolver, above every change.
        """
        b = state.bases
        return Bases(first=b.first, second=b.second, third=b.third)

    def _check_bases(self, bases: Bases, *, batter_id: int | None = None) -> None:
        """Assert the base state is legal. Passing ``batter_id`` also asserts
        the batter is not already standing on a bag."""
        bases.assert_consistent(batter_id=batter_id)

    def _commit_run_delta(
        self,
        state: GameState,
        result: PlayResult,
        *,
        event: str | None,
        result_hits: int,
        result_outs: int,
        result_runs: int,
        pre_outs: int,
        pre_bases: Bases,
        batter_reached: bool,
        runners_scored: int,
        runners_retired: int,
    ) -> None:
        """Resolve and commit ONE play's run value and base-out delta.

        This is the ONE place the loop turns a resolved play into a run value,
        a score change and an out count.

        **The caller supplies the state before the play.** ``pre_outs`` and
        ``pre_bases`` are what the caller measured BEFORE it touched anything.
        The state after the play is the live ``state``, which is ground truth
        here because every change has already happened. Neither state is
        derived. Reading the "before" state at commit time, after a resolver
        had moved the bases, mis-valued plays badly: a walk with a runner on
        first read +0.50 against a true +0.60, a caught stealing -0.24 against
        -0.62, a sac fly +0.76 against -0.13, a steal of home +1.00 against
        +0.11 (SIM-499).

        **The three transition facts** describe what happened to the bodies on
        the field, and go to :meth:`Bases.assert_transition`:

          * ``batter_reached`` — the batter BECAME a baserunner.  A batter
            retired at the plate is ``False`` and is NOT counted in
            ``runners_retired``; a home run is ``True`` and the batter is also
            one of ``runners_scored``.
          * ``runners_scored`` — bodies that crossed home, INCLUDING the batter
            on a home run.  This is a body count.  It is not always equal to
            ``result_runs``, which is the integer the pool supplied and the score
            commits; where they disagree, the pool row and the base state
            disagree, which is a defect elsewhere.
          * ``runners_retired`` — baserunners the fielders removed from a base.
            Outs on the batter are not in this count.

        The check is the runner-conservation identity: the bodies on base
        before plus the batter who reached equal the bodies on base after plus
        those who scored or were retired.

        ``result_hits`` does not feed the run value. It stays on the signature
        because it names the shape of the play; nothing reads it.
        """
        if int(state.outs) != int(pre_outs):
            raise AssertionError(
                f"_commit_run_delta: the caller passed pre_outs={pre_outs} but the "
                f"live state already holds outs={state.outs}. Outs must be recorded "
                "HERE, after the run value is resolved, never before the commit."
            )
        # A drawn multi-out event (a double play carrying 2 outs) can come from
        # a different base-out context: clamp it to the outs left in the
        # half-inning, so a double play with 2 out ends the inning at 3 rather
        # than overflowing to 4 (the ceiling check in _record_outs).
        outs_to_record = min(int(result_outs), max(0, OUTS_PER_INNING - int(pre_outs)))
        post_outs = int(pre_outs) + outs_to_record
        post_bases = state.bases

        # Check the runner-conservation identity. A failure here is a real
        # defect in the resolver that just ran. ``batter_id`` arms the two
        # checks that need to know who batted: no runner invented or swapped,
        # and the batter not standing on a base.
        pre_bases.assert_transition(
            post_bases,
            batter_reached=batter_reached,
            runners_scored=int(runners_scored),
            runners_retired=int(runners_retired),
            batter_id=state.batter_id,
        )

        rr = resolve_runs(
            event=event,
            pre_outs=int(pre_outs),
            pre_runners_state=int(pre_bases.runners_state),
            post_outs=post_outs,
            post_runners_state=int(post_bases.runners_state),
            result_runs=int(result_runs),
        )
        if rr.method != "re24_delta":
            raise AssertionError(
                f"_commit_run_delta: the ledger resolved by {rr.method!r}, not "
                "'re24_delta'. The context-free linear weight must never reach a "
                "committed run value (SIM-499)."
            )
        result.runs = rr.runs
        result.run_resolution_method = rr.method
        result.canonical_event = rr.canonical_event
        result.re_start = rr.re_start
        result.re_end = rr.re_end
        result.runs_scored += int(result_runs)
        if result_runs:
            state.add_runs(int(result_runs))
            state.assert_score_valid()
        if outs_to_record:
            result.outs_recorded += outs_to_record
            self._record_outs(state, outs_to_record)

    # ===================================================================
    # The out recorder: the one writer of a pitcher's outs
    # ===================================================================

    def _record_outs(self, state: GameState, n: int) -> None:
        """Record ``n`` outs and credit them to the pitcher on the mound.

        During live play the outs may reach 3 (the third out, which the
        half-inning roll then clears), so the check allows 3 and rejects 4 or
        more.

        This method is the one writer of a pitcher's outs on his box line (his
        innings pitched and the pitcher-outs prop).
        """
        if n < 0:
            raise ValueError("cannot record a negative number of outs.")
        state.record_out(n)
        # Allow the transient third out; the half-inning roll resets it.
        state.assert_outs_valid(in_play=False)
        # The ONE writer of a pitcher's outs. Every out the defense records
        # passes here once, before the half-inning rolls, so
        # ``state.pitcher_id`` still names the pitcher on the mound. A caught
        # stealing or a pickoff out on a pitch that does not end the plate
        # appearance gets the same credit as any other out. No other code may
        # add to ``outs_recorded`` on a box line, or an out counts twice.
        if n and state.pitcher_id is not None:
            self._box_line(int(state.pitcher_id)).outs_recorded += int(n)

    # ===================================================================
    # The box-score credit of a completed plate appearance.
    # ===================================================================

    #: Canonical PA outcomes that are NOT at-bats (PA but not AB): walks, HBP,
    #: and the two productive outs (sac fly / sac bunt).  Everything else that is
    #: a terminal PA counts as an AB.
    _NON_AB_CANONICAL: frozenset[str] = frozenset(
        {
            "walk",
            "intentional_walk",
            "hit_by_pitch",
            "sacrifice_fly",
            "sacrifice_hit",
        }
    )

    #: Canonical PA outcomes that are base hits.
    _HIT_CANONICAL: frozenset[str] = frozenset(
        {
            "single",
            "double",
            "triple",
            "home_run",
        }
    )

    #: Canonical PA outcomes that count as a walk against the pitcher.
    _BB_CANONICAL: frozenset[str] = frozenset({"walk", "intentional_walk"})

    @staticmethod
    def _current_batter_id(state: GameState) -> int | None:
        """The id of the batter who just completed THIS plate appearance.

        It reads the OFFENSE's lineup at its current slot when a lineup is
        wired. ``state.batter_id`` is not used: the loop leaves it at the
        previous half's last hitter for the first plate appearance of each new
        half, because ``_advance_batting_order`` moves it only at the end of a
        plate appearance. Falls back to ``state.batter_id`` with no lineup
        (the count-machine tests).
        """
        if state.offense == Team.HOME:
            lineup, slot = state.home_lineup, state.home_lineup_slot
        else:
            lineup, slot = state.away_lineup, state.away_lineup_slot
        if lineup:
            return lineup[slot % len(lineup)]
        return state.batter_id

    def _box_line(self, player_id: int) -> PlayerStatLine:
        """A player's line in the game's box score, which it creates on first
        use. Every credit writes through it, so a steal on a pitch that never
        ends a plate appearance shares the same per-game store."""
        if self.boxscore is None:
            self.boxscore = BoxScore()
        return self.boxscore.line(int(player_id))

    def _accumulate_pa(self, state: GameState, result: PlayResult) -> None:
        """Credit one completed plate appearance to the batter and the pitcher.

        :meth:`_end_of_pa` calls it BEFORE the batting order advances, so
        ``state.pitcher_id`` still names the pitcher who just finished it, and
        :meth:`_current_batter_id` the batter.

        The classification uses the play's canonical event
        (``result.canonical_event``, set by the run ledger). With none (a
        count-machine in-play pitch with no sampler) it resolves
        ``result.event``; a plate appearance with no resolvable event gets no
        credit.

        BATTER:
          * AB  — every plate appearance EXCEPT a walk, an intentional walk, a
            hit by pitch, a sacrifice fly or a sacrifice bunt.
          * H   — single / double / triple / home_run.
          * HR  — home_run.
          * SO  — a strikeout, the dropped-third-strike reach included; on
            ``so``, never on ``k``.
          * RBI — the runs that scored on this play (``result.runs_scored``),
            none on an error play. No RBI either on a run marked in
            ``result.steal_runs_scored``: a steal of home, a got-away advance,
            a run a dropped-third-strike reach forces home. Rule 9.04(a) pays
            none on a steal, a wild pitch or a passed ball. A solo home run
            drives in 1, a three-run home run 3.

        PITCHER:
          * IP  — written by :meth:`_record_outs` when the out is recorded; not
            here.
          * BF  — one batter faced on every completed plate appearance, the
            intentional walk included.
          * K   — a strikeout, credited even on a dropped-third-strike reach.
          * BB  — a walk or an intentional walk.
          * H   — a base hit allowed.
          * ER  — the runs that scored on this play, unless they are unearned.
          * R   — every run that scored on this play, earned or not.

        EARNED AND UNEARNED: Rule 9.16(b) makes a run UNEARNED when it would
        not have scored had the defense played without errors, which includes
        a run scored after the inning "should have ended". The approximation:
        a run on an error play is unearned, and so is any run once the outs
        before the play plus ``_half_inning_error_outs_lost`` (the reaches on
        an error this half) reach three. A runner who reached on an error and
        scored later is not traced; that needs per-runner provenance. The RBI
        reads the error play only: a clean RBI in an extended inning counts
        (Rule 9.04).
        """
        if self.boxscore is None:
            self.boxscore = BoxScore()
        box = self.boxscore

        canonical = result.canonical_event
        if canonical is None:
            canonical = resolve_event_to_canonical(result.event)

        runs = int(result.runs_scored or 0)
        outs = int(result.outs_recorded or 0)
        is_error = bool(result.is_error)

        # The unearned-run flag of the extended inning. ``state.outs`` already
        # holds this play's outs, so the count BEFORE the play is
        # ``state.outs - outs``. When errors earlier in the half kept the
        # defense from an out, the effective count may reach 3 before this
        # play, and any run here is unearned even on a clean play.
        outs_before_play = max(0, int(state.outs) - outs)
        effective_outs_before_play = outs_before_play + self._half_inning_error_outs_lost
        inning_should_have_ended = effective_outs_before_play >= 3
        run_is_unearned = is_error or inning_should_have_ended

        batter_id = self._current_batter_id(state)

        # ---- batter (offense) ----
        if batter_id is not None:
            bat = box.line(int(batter_id))
            if canonical is not None and canonical not in self._NON_AB_CANONICAL:
                bat.ab += 1
            if canonical in self._HIT_CANONICAL:
                bat.h += 1
                if canonical == "home_run":
                    bat.hr += 1
                # Doubles and triples are a subset of ``h``, so total bases
                # are exact downstream; singles need no field (h - b2 - b3 - hr).
                elif canonical == "double":
                    bat.b2 += 1
                elif canonical == "triple":
                    bat.b3 += 1
            # The batter's own strikeout, on every strikeout, the
            # dropped-third-strike reach included (Rule 9.15). It goes to
            # ``so``. ``k`` is the pitcher's, and the readers that tell a
            # pitcher by ``k`` would count this batter as one.
            if canonical == "strikeout":
                bat.so += 1
            # RBI: the runs the batter drove in, none on an error play. A run
            # that scored on a steal (a terminal-pitch steal of home folds its
            # run into ``runs``) pays no RBI (Rule 9.04(a)); the got-away runs
            # and the dropped-third-strike forced run share the marker.
            rbi_runs = max(0, int(runs) - int(result.steal_runs_scored))
            if rbi_runs and not is_error:
                bat.rbi += rbi_runs

        # ---- runs scored: each runner who crossed home on this play ----
        # ``baserunner_advances`` records ``end_base == 0`` for a runner or a
        # batter who SCORED; a retired runner has NO entry on every path. A
        # steal of home credits its runner in :meth:`_resolve_steal_outcome`
        # on every pitch and records him in ``box_run_credited``; skip exactly
        # him, so another scorer on the same pitch is still credited. A
        # got-away run on a terminal pitch is credited here only
        # (:meth:`_resolve_got_away_advance` credits it on a non-terminal
        # pitch only).
        for rid, end_base in result.baserunner_advances.items():
            if int(end_base) == 0 and int(rid) not in result.box_run_credited:
                box.line(int(rid)).r += 1

        # ---- pitcher (defense) ----
        if state.pitcher_id is not None:
            pit = box.line(int(state.pitcher_id))
            # One batter faced per completed plate appearance, following the
            # loop's own count (``state.pitcher_bf``, bumped in _end_of_pa).
            # The outs are not written here: _record_outs credits each out
            # when it is recorded.
            #
            # A known limit of the single pre-pitch steal draw
            # (SIM_STEAL_PITCH_CLASS=0, not production): a pickoff or a caught
            # stealing can make the third out before the pitch's result, and
            # the loop still ends this plate appearance, so the pitcher gets a
            # batter faced and the batter an at-bat. A fix changes the batter's
            # line too, so it needs its own ticket.
            pit.bf += 1
            if canonical == "strikeout":
                pit.k += 1
            if canonical in self._BB_CANONICAL:
                pit.bb += 1
            if canonical in self._HIT_CANONICAL:
                pit.h_allowed += 1
            # ER: the runs scored, unless unearned (an error play, or an
            # inning that should already have ended).
            if runs and not run_is_unearned:
                pit.er += runs
            # R: every run, earned or not, so R >= ER. A steal of home on a
            # NON-terminal pitch is charged in :meth:`_resolve_steal_outcome`
            # (it never reaches here); a terminal-pitch steal of home's run is
            # already in ``runs``.
            if runs:
                pit.r_allowed += runs

        # A reach on an error (an error play that recorded no out) counts as
        # one missed out: later runs this half are unearned once the effective
        # outs reach three.
        if is_error and outs == 0:
            self._half_inning_error_outs_lost += 1

    # ===================================================================
    # The end of a plate appearance and the half-inning roll
    # ===================================================================

    def _end_of_pa(self, state: GameState, result: PlayResult) -> None:
        """The end of a plate appearance: credit the box score, count the
        batter faced, advance the batting order, then reset the count for the
        next batter or roll the half-inning if the third out just landed.
        """
        # Credit the batter and the pitcher BEFORE the batting order advances:
        # ``state.pitcher_id`` still names the pitcher who just finished.
        self._accumulate_pa(state, result)

        # Count the batter the CURRENT pitcher just faced: the change draw and
        # the fatigue weight read it.
        pid = state.pitcher_id
        if pid is not None:
            state.pitcher_bf[pid] = state.pitcher_bf.get(pid, 0) + 1

        # Advance the batting-order pointer for the team that just batted.
        self._advance_batting_order(state)
        # One more plate appearance completed in this half.
        state.half_pa_count += 1

        if state.is_half_inning_over():
            # The third out ended the half-inning: the roll clears the bases,
            # resets the count and the outs, and flips the half.
            self.advance_half_inning(state)
        else:
            # Same half-inning, next batter: just reset the count.
            state.reset_count()
            state.batter_pa_count = 0
            # Re-validate the committed, ready-for-next-pitch state.
            state.assert_invariants(in_play=True)

    def advance_half_inning(self, state: GameState) -> None:
        """Roll the half-inning at three outs.

        * clear the bases,
        * reset the count and the outs to 0,
        * flip the half (TOP -> BOTTOM, or BOTTOM -> the next inning's TOP),
        * advance the inning number on the BOTTOM -> TOP flip,
        * point the matchup at the new half's due-up batter and pitcher.

        Each side's batting-order pointer lives on the GameState, so the side
        coming to bat resumes at the right batter. The game-level rules (the
        game-over check, the walk-off, the extra-innings ghost runner) are
        :func:`simulate_game`'s.
        """
        # Inspect the transient terminal state before clearing it.
        state.assert_outs_valid(in_play=False)  # tolerate outs == 3 here

        state.bases.clear()
        state.reset_outs()
        state.reset_count()
        state.half_pa_count = 0  # a fresh half inning
        # Errors don't carry across half-innings.
        self._half_inning_error_outs_lost = 0

        if state.half == Half.TOP:
            state.half = Half.BOTTOM
        else:
            state.half = Half.TOP
            state.inning += 1

        # Re-point the matchup at the new half's offense and defense (the
        # due-up batter and the fielding team's pitcher), so the draws follow
        # the game.
        self._set_half_matchup(state)

        # The freshly-rolled state must satisfy the live invariants.
        state.assert_invariants(in_play=True)

    # ===================================================================
    # The batting order and the half-inning matchup
    # ===================================================================

    def _advance_batting_order(self, state: GameState) -> None:
        """Advance the batting team's lineup-slot pointer by one, wrapping at
        the lineup length, and point ``batter_id`` at the new slot.

        No-op when the relevant lineup is empty (the count-machine tests run
        without a populated lineup).
        """
        if state.offense == Team.HOME:
            lineup = state.home_lineup
            if lineup:
                state.home_lineup_slot = (state.home_lineup_slot + 1) % len(lineup)
                state.batter_id = lineup[state.home_lineup_slot]
        else:
            lineup = state.away_lineup
            if lineup:
                state.away_lineup_slot = (state.away_lineup_slot + 1) % len(lineup)
                state.batter_id = lineup[state.away_lineup_slot]
        # The draws' batter hand follows the new batter.
        state.bat_hand = state.bat_hand_for(state.batter_id)

    def _set_half_matchup(self, state: GameState) -> None:
        """Point the matchup at the new half's offense and defense.

        :meth:`advance_half_inning` calls it AFTER the half flips: the side now
        batting resumes at its slot pointer (its due-up batter), and the
        pitcher becomes the fielding team's current pitcher (the away pitcher
        when home bats, and the reverse), refreshing the ``throw_hand`` and
        ``bat_hand`` the draws read. Each step is guarded, so the
        count-machine path (no lineups, no pitcher map) keeps its fixed
        matchup. A game that names only ONE side's pitcher never reaches here:
        ``simulate_game`` and the lineup resolver both refuse it, because the
        ``None`` guard below would leave the other side's pitcher on the mound.
        """
        if state.offense == Team.HOME:
            lineup, slot = state.home_lineup, state.home_lineup_slot
            pitcher = state.away_pitcher_id  # away team pitches when home bats
        else:
            lineup, slot = state.away_lineup, state.away_lineup_slot
            pitcher = state.home_pitcher_id
        if lineup:
            state.batter_id = lineup[slot % len(lineup)]
        if pitcher is not None:
            # With a manager wired, save the OUTGOING pitcher's count and
            # restore the INCOMING pitcher's own, so the two starters do not
            # share one count across half-innings (the change draw reads the
            # live ``pitcher_pitch_count``). A pulled starter's count is never
            # restored: the half swaps to the reliever in his place.
            if self.manager is not None and state.pitcher_id is not None:
                state.pitcher_pc[state.pitcher_id] = int(state.pitcher_pitch_count)
            state.pitcher_id = pitcher
            state.throw_hand = state.throw_hands.get(pitcher, state.throw_hand)
            if self.manager is not None:
                state.pitcher_pitch_count = int(state.pitcher_pc.get(pitcher, 0))
        state.bat_hand = state.bat_hand_for(state.batter_id)


# ---------------------------------------------------------------------------
# The full-game driver
# ---------------------------------------------------------------------------


def _place_ghost_runner(state: GameState) -> None:
    """Put the extra-innings automatic runner on second base.

    The rule's runner is the player who made the last out of the previous
    inning; the loop uses the batting team's previous lineup slot, the batter
    "due up minus one", so a real player id stands on second when a lineup is
    wired. Without a lineup the bag holds a synthetic id. Called only on the
    first pitch of an extra half-inning with the bases empty.
    """
    if state.bases.runners_state != 0:
        return  # already seeded / runners present — never double-place.
    lineup = state.home_lineup if state.offense == Team.HOME else state.away_lineup
    slot = state.home_lineup_slot if state.offense == Team.HOME else state.away_lineup_slot
    ghost_id: int | None = None
    if lineup:
        ghost_id = lineup[(slot - 1) % len(lineup)]
    # A non-None id so the bag reads as occupied even without a lineup; a
    # negative-id guard in Bases.assert_consistent rejects bad ids, so use a
    # large positive synthetic id for the no-lineup case.
    state.bases.second = ghost_id if ghost_id is not None else 999_000_000
    state.bases.assert_consistent()


def _game_over_after_half(state: GameState) -> bool:
    """The game-over check, run when a half-inning has just *completed*.

    ``state`` is the state AFTER the roll, so its ``inning`` and ``half``
    describe the half about to start; the check reasons about the half that
    just finished:

      * Just finished the **top** of an inning -> ``state.half == BOTTOM`` (the
        same inning). The game ends only if ``inning >= 9`` AND the **home
        team already leads**: the bottom is not played.
      * Just finished the **bottom** of an inning -> ``state.half == TOP`` and
        ``inning`` was incremented, so the completed inning is ``inning - 1``.
        The game ends if that inning is ``>= 9`` AND the score is **not tied**
        (a tie after a completed bottom means extra innings).
    """
    if state.half == Half.BOTTOM:
        # Top of `state.inning` just finished; bottom is pending.
        completed_inning = state.inning
        if completed_inning >= REGULATION_INNINGS and state.home_score > state.away_score:
            return True  # home leads after the top of the 9th+ -> no bottom.
        return False
    # state.half == TOP: the bottom of (state.inning - 1) just finished.
    completed_inning = state.inning - 1
    return bool(completed_inning >= REGULATION_INNINGS and state.home_score != state.away_score)


def _is_walkoff_live(state: GameState) -> bool:
    """True when a run that just scored is a walk-off: the **bottom** of the
    9th or any later inning with the **home team leading**. Checked after
    every pitch, so the game ends on the run that takes the lead, mid-inning,
    with no further batters."""
    return (
        state.half == Half.BOTTOM
        and state.inning >= REGULATION_INNINGS
        and state.home_score > state.away_score
    )


def simulate_game(
    state_machine: StateMachine | None = None,
    *,
    initial_state: GameState | None = None,
    seed: int | None = None,
    pitcher_id: int = 0,
    bat_hand: str = "R",
    season: int = 2024,
    away_lineup: list[int] | None = None,
    home_lineup: list[int] | None = None,
    bat_hands: dict[int, str] | None = None,
    throw_hands: dict[int, str] | None = None,
    home_pitcher_id: int | None = None,
    away_pitcher_id: int | None = None,
    home_catcher_id: int | None = None,
    away_catcher_id: int | None = None,
    home_defense: dict[str, int] | None = None,
    away_defense: dict[str, int] | None = None,
    park_run_factor: float = 1.0,
    venue_id: int | None = None,
    manager=None,
    bench=None,
    bullpen=None,
    pitcher_rest_days: dict[int, float] | None = None,
    # Each side's manager, the pen's recent usage and source, the per-side
    # profiles and the league means (all optional; every consumer is neutral
    # without them).
    home_manager_id: int | None = None,
    away_manager_id: int | None = None,
    pitcher_recent_usage: dict[int, tuple[int, int, int]] | None = None,
    bullpen_source: str | None = None,
    manager_profiles: Mapping[Any, dict[str, float]] | None = None,
    manager_league_profile: dict[str, float] | None = None,
    max_innings: int = _MAX_INNINGS,
    start_state: Mapping[str, Any] | None = None,
) -> GameSimResult:
    """Drive a :class:`StateMachine` through one complete game.

    The driver calls :meth:`StateMachine.step_pitch` until the game ends; the
    machine owns the count, the plays and the half-inning roll. The driver
    adds the game-level rules:

      * **Regulation:** nine full innings; the bottom of the 9th is skipped
        when the home team leads after the top.
      * **Walk-off:** the game ends at once, mid-inning, on the run that gives
        the home team the lead in the bottom of the 9th or later.
      * **Extra innings:** when tied after nine, more full innings, each half
        starting with the **ghost runner on second**.
      * **Determinism:** the per-game ``seed`` spawns two independent streams,
        one for the machine's loop rng (advancement, steal outcomes, the
        manager's decisions) and one for the sampler's rng (the pitch and the
        batted ball), so a (game, seed) pair replays exactly.
      * **The inning grid:** each team's runs per inning, on the result.

    Pass a built ``state_machine`` (the production factory's, or a test's over
    a :mod:`bundle.synthetic_bundle` bundle), or let the driver build a
    count-machine-only machine. Pass an ``initial_state``, or let the driver
    build a fresh "top of the 1st" GameState from ``pitcher_id`` /
    ``bat_hand`` / ``season`` / the two lineups and the other keyword facts.
    ``start_state`` starts the game at a plate appearance of the real game
    (:mod:`simulation.setup.start_from_play`). The driver needs both lineups: it raises
    ``ValueError`` before the first pitch when either side has no batting
    order, or when the game names one side's starting pitcher and not the
    other's.

    The manager's inputs (``manager``, ``bullpen``, ``pitcher_rest_days``) are
    wired only when supplied. ``manager`` is attached to the machine only if
    it carries none (a built machine wins); ``bench`` is accepted and ignored.
    ``bullpen`` (a ``{Team|int: [pitcher_id, ...]}`` map, else the machine's
    own ``bullpen``) seeds ``state.manager.bullpen_available`` for the
    pitching change; ``pitcher_rest_days`` (``{pitcher_id: days}``) goes on
    the state. With none supplied, ``manager`` stays None and every manager
    decision does nothing.

    Returns a :class:`GameSimResult`. A machine with no sampler must be a
    subclass that supplies each pitch outcome itself (the count-machine-only
    drivers); otherwise ``step_pitch`` raises.
    """
    # --- two INDEPENDENT random streams from the one per-game seed ----------
    _streams = spawn_rng_streams(seed)
    loop_rng = _streams[LOOP_STREAM]
    full_pool_rng = _streams[FULL_POOL_STREAM]

    # --- Build the machine (thread the seed through its loop rng) -------------
    if state_machine is None:
        state_machine = StateMachine(rng=loop_rng)
    elif seed is not None:
        # Re-seed the supplied machine's loop rng so the per-game seed governs
        # the loop's draws.
        state_machine.rng = loop_rng

    # --- the manager (wired only when supplied) -------------------------------
    # A built machine's own manager wins; with no manager anywhere every
    # manager decision does nothing.
    if manager is not None and getattr(state_machine, "manager", None) is None:
        state_machine.manager = manager

    # --- Thread the seed through the full-pool sampler's rng ------------------
    # The production factory caches one sampler per worker process and reuses
    # it across seeds, so the per-game rng must be re-seeded here for the
    # cached sampler to draw reproducibly per seed. It gets stream 1.
    if seed is not None:
        fp = getattr(state_machine, "full_pool_sampler", None)
        if fp is not None and hasattr(fp, "rng"):
            fp.rng = full_pool_rng

    # --- Build the initial GameState (fresh top of the 1st) ------------------
    if initial_state is None:
        initial_state = GameState(
            pitcher_id=pitcher_id,
            bat_hand=bat_hand,
            season=season,
            away_lineup=list(away_lineup or []),
            home_lineup=list(home_lineup or []),
            seed=seed,
        )
        # Point the batter at the leadoff slot when a lineup is wired.
        if initial_state.away_lineup:
            initial_state.batter_id = initial_state.away_lineup[0]
        # The per-batter hands and both starters, so the draws' hands follow
        # the lineup. All of these are plain data, so they survive the batch
        # runner's sim-kwargs path.
        if bat_hands:
            initial_state.bat_hands = dict(bat_hands)
        if throw_hands:
            initial_state.throw_hands = dict(throw_hands)
        initial_state.home_pitcher_id = home_pitcher_id
        initial_state.away_pitcher_id = away_pitcher_id
        # The starters, kept apart from the current pitchers.
        initial_state.home_starter_id = home_pitcher_id
        initial_state.away_starter_id = away_pitcher_id
        initial_state.home_catcher_id = home_catcher_id
        initial_state.away_catcher_id = away_catcher_id
        # Each team's defense map (position name -> player_id) for the fielder
        # factor, and the venue run factor for the park kernel. Empty or 1.0
        # leaves the consumers neutral.
        if home_defense:
            initial_state.home_defense = dict(home_defense)
        if away_defense:
            initial_state.away_defense = dict(away_defense)
        initial_state.park_run_factor = float(park_run_factor)
        # The live park, for the fence stage.
        if venue_id is not None:
            initial_state.park = str(int(venue_id))
        initial_state.bat_hand = initial_state.bat_hand_for(initial_state.batter_id)
    state = initial_state
    if seed is not None and state.seed is None:
        state.seed = seed
    # The "what if" (simulation/setup/start_from_play.py): start at a plate appearance of
    # the real game. Plain data applied to this iteration's own fresh state.
    if start_state:
        from simulation.setup.start_from_play import apply_start_state

        apply_start_state(state, start_state)

    # --- A game needs a batting order on each side ---------------------------
    # The loop rotates the batter through the lineup and seats a batter who
    # reaches base by his id. With no lineup the batter id is None, and the
    # first hit trips the base check deep inside the in-play resolver with a
    # message that does not name the cause. So refuse here and name the
    # requirement. The check reads the state, so the kwargs path and the
    # initial_state path get the same rule.
    away_batters = len(state.away_lineup or [])
    home_batters = len(state.home_lineup or [])
    if away_batters == 0 or home_batters == 0:
        raise ValueError(
            "simulate_game needs a batting order on each side: pass away_lineup "
            "and home_lineup, or an initial_state that carries them (got "
            f"{away_batters} away and {home_batters} home batters)."
        )

    # --- A game that names one starter names both -----------------------------
    # ``_set_half_matchup`` swaps the pitcher at each half from the two ids.
    # With one id missing it changes nothing, so the other side's pitcher stays
    # on the mound and pitches to his own team. A game with neither id is the
    # fixed-matchup seam of the no-database tests (one pitcher id for the
    # whole game) and still plays.
    if (state.home_pitcher_id is None) != (state.away_pitcher_id is None):
        missing = "away" if state.away_pitcher_id is None else "home"
        raise ValueError(
            f"simulate_game needs a starting pitcher on each side: the {missing} "
            "side has none (got home_pitcher_id="
            f"{state.home_pitcher_id!r}, away_pitcher_id={state.away_pitcher_id!r}). "
            "Without it the other side's pitcher pitches both halves."
        )

    # --- The pen and the per-pitcher rest, onto the state ---------------------
    # Applied whether the state was built here or passed in. ``bullpen`` is the
    # per-defending-team available-arms map the pitching change pops from;
    # copy the arm lists so popping a reliever never changes the caller's
    # bullpen. With no explicit bullpen, fall back to the one staged on the
    # machine (the production factory's). Neither present: no pen.
    eff_bullpen = bullpen if bullpen else getattr(state_machine, "bullpen", None)
    if eff_bullpen:
        state.manager.bullpen_available = {team: list(arms) for team, arms in eff_bullpen.items()}
    eff_rest = (
        pitcher_rest_days
        if pitcher_rest_days
        else getattr(state_machine, "pitcher_rest_days", None)
    )
    if eff_rest:
        state.pitcher_rest_days = dict(eff_rest)
    # The managers, the pen's recent usage and source, and the profiles.
    if home_manager_id is not None:
        state.home_manager_id = int(home_manager_id)
    if away_manager_id is not None:
        state.away_manager_id = int(away_manager_id)
    if pitcher_recent_usage:
        state.pitcher_recent_usage = {
            int(k): (int(v[0]), int(v[1]), int(v[2])) for k, v in pitcher_recent_usage.items()
        }
    if bullpen_source is not None:
        state.bullpen_source = str(bullpen_source)
    if manager_profiles:
        state.away_manager_profile = dict(
            manager_profiles.get(0) or manager_profiles.get("0") or {}
        )
        state.home_manager_profile = dict(
            manager_profiles.get(1) or manager_profiles.get("1") or {}
        )
    if manager_league_profile:
        state.manager_league_profile = dict(manager_league_profile)
    # The start state's pen (the arms not yet used) wins over the game's pen.
    if start_state:
        from simulation.setup.start_from_play import apply_start_bullpen

        apply_start_bullpen(state, start_state)

    # --- The game loop -------------------------------------------------------
    total_pitches = 0
    outs_played = 0
    walk_off = False
    # A pitch-count ceiling so a pathological machine that never records an out
    # (e.g. a degenerate injected outcome) cannot spin forever: a real inning is
    # ~15-40 pitches, so 200/inning is far above any plausible game yet bounds
    # the loop independently of the inning pointer (which only advances on a
    # completed half-inning).
    max_pitches = max(int(max_innings), REGULATION_INNINGS) * 200
    # The inning whose play actually decided / completed the game.  Tracked
    # explicitly because the half-inning roll advances ``state.inning`` PAST the
    # completed inning, so the post-loop pointer over-counts by one after a
    # completed regulation bottom half.
    last_played_inning = state.inning
    # Track whether the current half-inning has had its first pitch yet so the
    # ghost runner is seeded exactly once, at the start of each extra half.
    half_inning_open = False
    cur_inning, cur_half = state.inning, state.half
    # A start state is the real game: an extra half already has its runner on
    # second (or has moved him), so the first half is never seeded again.
    if start_state:
        half_inning_open = True

    # --- The inning grid ------------------------------------------------------
    # One run cell per inning for each team. The loop reads the score at the
    # start of each half; when the half ends, the batting side's cell is the
    # score now minus the score then. The roll comes after the runs are
    # credited, so a third-out play's runs land in the half it ended, as in
    # ``simulation.outputs.linescore``. The grid only reads the state: it draws no
    # random number.
    # A game that starts later than the top of the 1st (a caller's
    # ``initial_state``) has a ``None`` cell for each half it did not play,
    # as ``linescore_from_plays`` gives for the same plays.
    home_by_inning: list[int | None] = [None] * (state.inning - 1)
    away_by_inning: list[int | None] = [None] * (state.inning - 1)
    if state.half == Half.BOTTOM:
        away_by_inning.append(None)
    half_start_home, half_start_away = state.home_score, state.away_score
    # A start state carries the real runs of every completed half and the score
    # when the current half began, so the grid sums to the final score.
    if start_state:
        from simulation.setup.start_from_play import start_grid

        away_by_inning, home_by_inning, half_start_away, half_start_home = start_grid(start_state)

    def _close_half(half: Half) -> None:
        """Write the runs of the half that just ended into its team's list."""
        if half == Half.TOP:
            away_by_inning.append(state.away_score - half_start_away)
        else:
            home_by_inning.append(state.home_score - half_start_home)

    while True:
        # Detect a brand-new half-inning (the pointer changed, or the very first
        # pitch of the game): re-arm the per-half ghost-runner seeding.
        if (state.inning, state.half) != (cur_inning, cur_half) or not half_inning_open:
            cur_inning, cur_half = state.inning, state.half
            half_inning_open = True
            # Every EXTRA half-inning (inning > regulation) starts with the
            # automatic runner on second.
            if state.inning > REGULATION_INNINGS:
                _place_ghost_runner(state)

        # --- one pitch (the machine owns the pitch step) -----------------
        prev_inning, prev_half = state.inning, state.half
        last_played_inning = prev_inning
        step = state_machine.step_pitch(state)
        # A pickoff that made the third out before the pitch threw no pitch
        # (its result reads NO_PITCH); it rolls the half, so the inning
        # pointer still bounds the loop.
        if getattr(step, "no_pitch", False) is not True:
            total_pitches += 1
        # The play stream's outs; the pitchers' box lines must sum to it.
        outs_played += int(getattr(step, "outs_recorded", 0) or 0)

        # The committed state is always invariant-valid.
        state.assert_invariants(in_play=True)

        rolled = (state.inning, state.half) != (prev_inning, prev_half)
        if rolled:
            # A half-inning just completed (3 outs).  Re-arm for the next half.
            half_inning_open = False
            # The inning grid. A half that ended on a pickoff with no pitch
            # was still played and gets its cell too.
            _close_half(prev_half)
            half_start_home, half_start_away = state.home_score, state.away_score
            if _game_over_after_half(state):
                break
            continue

        # Same half-inning still in progress: check for a walk-off (the home
        # team took the lead in the bottom of the 9th or later -> end
        # mid-inning, no further batters; the half-inning does NOT complete).
        if _is_walkoff_live(state):
            walk_off = True
            # The walk-off half was played; its runs go in the grid.
            _close_half(state.half)
            break

        # Safety guard: never spin past the inning OR pitch ceiling (the latter
        # bounds a pathological never-an-out machine that never rolls an inning).
        if state.inning > max_innings or total_pitches >= max_pitches:
            # The half in progress had a pitch; its runs go in the grid.
            _close_half(state.half)
            break

    # ``last_played_inning`` is the inning the deciding play happened in, so it is
    # the true count of innings played (a completed regulation bottom-9th leaves
    # the pointer at the top of the 10th, but only 9 innings were actually
    # played).
    innings_played = last_played_inning
    extra_innings = last_played_inning > REGULATION_INNINGS

    # Give both lists one cell per inning. The home list is the short one when
    # the game ended after a top half: the bottom was never played, so its
    # cell is None (the scoreboard "x").
    grid_len = max(len(home_by_inning), len(away_by_inning))
    home_by_inning.extend([None] * (grid_len - len(home_by_inning)))
    away_by_inning.extend([None] * (grid_len - len(away_by_inning)))

    return GameSimResult(
        home_score=state.home_score,
        away_score=state.away_score,
        innings_played=innings_played,
        final_state=state,
        walk_off=walk_off,
        extra_innings=extra_innings,
        seed=seed,
        total_pitches=total_pitches,
        outs_played=outs_played,
        # The box score the machine accumulated; None if no plate appearance
        # was ever credited.
        boxscore=getattr(state_machine, "boxscore", None),
        home_by_inning=home_by_inning,
        away_by_inning=away_by_inning,
    )


__all__ = [
    "BoxScore",
    "GameSimResult",
    "StateMachine",
    "simulate_game",
]
