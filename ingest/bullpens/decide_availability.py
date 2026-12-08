"""Check step: decide which pitchers a team can use in a game.

:func:`decide` takes the first rule that holds:

* off the active roster, or on the injured list (IL): unavailable, reason ``IL``;
* pitched the day before: unavailable, reason ``rest``;
* threw :data:`REST_PITCHES_3D` or more pitches in the last 3 days: unavailable,
  reason ``recent_use``;
* else: available, reason ``active``.

:func:`build_rows` makes one :class:`AvailabilityRow` for every pitcher on each
team's roster, used or not.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from ingest.bullpens.compute_workload import _rest_as_of
from ingest.bullpens.fetch_rosters import PitcherStatus
from ingest.convert_values import int_or_none

#: The pitches in the last 3 calendar days that make a reliever unavailable
#: ('recent_use'). A conservative guess, not a fit.
REST_PITCHES_3D = 45


@dataclass
class AvailabilityRow:
    """One pitcher's availability for one game: one ``raw.game_bullpen_availability`` row."""

    game_pk: int
    team_id: int
    pitcher_id: int
    available: bool
    reason: str  # 'active' | 'IL' | 'rest' | 'recent_use'
    days_rest: int | None
    pitches_last_3d: int
    back_to_back: bool
    # Reserved: no code sets it, so every stored row reads False. Do not read it
    # as a signal.
    is_starter: bool = False
    source: str = "mlb_api"  # 'mlb_api' | 'workload' (a pitched arm the roster read missed)

    def as_tuple(self) -> tuple[Any, ...]:
        """The row's values in the INSERT column order of the write step."""
        return (
            self.game_pk,
            self.team_id,
            self.pitcher_id,
            self.available,
            self.reason,
            self.days_rest,
            self.pitches_last_3d,
            self.back_to_back,
            self.is_starter,
            self.source,
        )


def decide(
    *,
    status: PitcherStatus | None,
    pitches_last_3d: int,
    back_to_back: bool,
    rest_pitches_3d: int = REST_PITCHES_3D,
) -> tuple[bool, str]:
    """Return ``(available, reason)`` for one pitcher.

    The first rule that holds wins: off the active roster or on the IL
    (``IL``), pitched the day before (``rest``), ``rest_pitches_3d`` or more
    pitches in the last 3 days (``recent_use``), else ``active``.
    """
    if status is None or not status.on_active_roster or status.on_il:
        return False, "IL"
    if back_to_back:
        return False, "rest"
    if pitches_last_3d >= rest_pitches_3d:
        return False, "recent_use"
    return True, "active"


def build_rows(
    game_pk: int,
    workload: Iterable[Mapping[str, Any]],
    roster_by_team: Mapping[int, Mapping[int, PitcherStatus]],
    timeline: Mapping[int, Iterable[tuple[date, int]]] | None = None,
    game_date: date | None = None,
    rest_pitches_3d: int = REST_PITCHES_3D,
) -> list[AvailabilityRow]:
    """One availability row per pitcher on each team's roster, used or not.

    ``workload`` holds the :func:`compute_bullpen_workload` rows of the arms that
    pitched in this game. ``roster_by_team`` maps a team id to its staff from
    :func:`_fetch_team_pitchers`. ``timeline`` maps a pitcher id to his
    ``(date, pitches)`` appearances. ``rest_pitches_3d`` is the ``recent_use``
    threshold.

    An arm's rest comes from his workload row when he pitched in the game;
    else from ``timeline`` as of ``game_date`` (:func:`_rest_as_of`); else
    he reads fully rested. An arm who pitched but is missing from the roster
    read still gets a row (``source='workload'``): a gap in the roster read
    must not erase a real arm.
    """
    wl: dict[tuple[int, int], Mapping[str, Any]] = {
        (int(r["team_id"]), int(r["pitcher_id"])): r for r in workload
    }
    rows: list[AvailabilityRow] = []
    emitted: set[tuple[int, int]] = set()

    def _rest_for(team_id: int, pid: int) -> tuple[int | None, int, bool]:
        rec = wl.get((team_id, pid))
        if rec is not None:  # he pitched: his workload row is the truth
            return (
                int_or_none(rec.get("days_rest")),
                int(rec.get("pitches_last_3d") or 0),
                bool(rec.get("back_to_back")),
            )
        if timeline is not None:
            return _rest_as_of(timeline.get(pid, ()), game_date)
        return None, 0, False

    # 1) Every arm on each team's roster.
    for team_id, roster in roster_by_team.items():
        tid = int(team_id)
        for pid, status in roster.items():
            pid = int(pid)
            emitted.add((tid, pid))
            days_rest, pitches_last_3d, back_to_back = _rest_for(tid, pid)
            available, reason = decide(
                status=status,
                pitches_last_3d=pitches_last_3d,
                back_to_back=back_to_back,
                rest_pitches_3d=rest_pitches_3d,
            )
            rows.append(
                AvailabilityRow(
                    game_pk=game_pk,
                    team_id=tid,
                    pitcher_id=pid,
                    available=available,
                    reason=reason,
                    days_rest=days_rest,
                    pitches_last_3d=pitches_last_3d,
                    back_to_back=back_to_back,
                    source="mlb_api",
                )
            )

    # 2) The arms who pitched but are missing from the roster read. They did
    #    pitch, so they count as on the active roster; their rest still applies.
    for (tid, pid), rec in wl.items():
        if (tid, pid) in emitted:
            continue
        days_rest = int_or_none(rec.get("days_rest"))
        pitches_last_3d = int(rec.get("pitches_last_3d") or 0)
        back_to_back = bool(rec.get("back_to_back"))
        status = PitcherStatus(pitcher_id=pid, on_active_roster=True, on_il=False)
        available, reason = decide(
            status=status,
            pitches_last_3d=pitches_last_3d,
            back_to_back=back_to_back,
            rest_pitches_3d=rest_pitches_3d,
        )
        rows.append(
            AvailabilityRow(
                game_pk=game_pk,
                team_id=tid,
                pitcher_id=pid,
                available=available,
                reason=reason,
                days_rest=days_rest,
                pitches_last_3d=pitches_last_3d,
                back_to_back=back_to_back,
                source="workload",
            )
        )
    return rows
