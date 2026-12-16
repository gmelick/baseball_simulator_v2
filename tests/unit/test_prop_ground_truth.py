"""The one copy of the prop ground-truth readers (SIM-618) and of the strikeout labels.

``validation/props/ground_truth.py`` reads what really happened in a game: the
official box score and the plate appearances. The prop validation and the
accuracy comparison both grade on it, so neither keeps a copy. The strikeout
event labels live once, in the pool's label check.
"""

from __future__ import annotations

import logging

import asyncpg
import pytest

from pools import check_pool_labels
from validation import boxscore_audit
from validation.accuracy import grading
from validation.props import ground_truth, prop_validation, validate_props

GAME_PK = 746437


class _Row(dict):
    """An asyncpg record stand-in: item access and ``dict(row)``."""


class _Pool:
    def __init__(self, rows=None, error: Exception | None = None) -> None:
        self.rows = rows or []
        self.error = error
        self.calls: list[tuple[str, tuple]] = []

    async def fetch(self, sql: str, *args):
        self.calls.append((sql, args))
        if self.error is not None:
            raise self.error
        return [_Row(r) for r in self.rows]


def test_both_callers_use_the_one_reader():
    for module in (grading, validate_props):
        assert module.fetch_official_boxscore is ground_truth.fetch_official_boxscore
        assert module.fetch_pa_events is ground_truth.fetch_pa_events
        for old in (
            "_fetch_official_boxscore",
            "_fetch_pa_events",
            "_OFFICIAL_BOXSCORE_SQL",
            "_OFFICIAL_BOXSCORE_TABLE_MISSING_WARNED",
        ):
            assert not hasattr(module, old), f"{module.__name__} keeps its own {old}"


async def test_the_plate_appearances_are_one_tuple_per_event_row():
    rows = [
        {"batter": 1, "pitcher": 2, "events": "single"},
        {"batter": 3, "pitcher": 2, "events": "strikeout"},
    ]
    pool = _Pool(rows)
    got = await ground_truth.fetch_pa_events(pool, str(GAME_PK))
    assert got == [(1, 2, "single"), (3, 2, "strikeout")]
    ((sql, args),) = pool.calls
    assert "FROM raw.pitches" in sql
    assert "events IS NOT NULL AND events <> ''" in sql
    assert args == (GAME_PK,)  # the id is sent as an int


async def test_the_box_score_rows_come_back_as_dicts():
    rows = [{"game_pk": GAME_PK, "player_id": 1, "k": 2}]
    pool = _Pool(rows)
    got = await ground_truth.fetch_official_boxscore(pool, GAME_PK)
    assert got == rows
    assert all(type(r) is dict for r in got)
    ((sql, args),) = pool.calls
    assert sql is ground_truth._OFFICIAL_BOXSCORE_SQL
    assert args == (GAME_PK,)


async def test_a_missing_box_score_table_reads_empty_and_warns_once(monkeypatch, caplog):
    monkeypatch.setattr(ground_truth, "_OFFICIAL_BOXSCORE_TABLE_MISSING_WARNED", False)
    missing = asyncpg.exceptions.UndefinedTableError("relation does not exist")
    with caplog.at_level(logging.WARNING, logger=ground_truth.log.name):
        assert await ground_truth.fetch_official_boxscore(_Pool(error=missing), 1) == []
        assert await ground_truth.fetch_official_boxscore(_Pool(error=missing), 2) == []
    warnings = [r for r in caplog.records if r.name == ground_truth.log.name]
    assert len(warnings) == 1
    assert "migration 0023 not applied" in warnings[0].getMessage()


async def test_another_database_error_raises():
    with pytest.raises(RuntimeError, match="boom"):
        await ground_truth.fetch_official_boxscore(_Pool(error=RuntimeError("boom")), 1)


async def test_the_prop_validation_pairs_on_the_shared_reader(monkeypatch):
    """``_pair_game_props`` takes the box score when it has rows, else the events."""
    calls: list[str] = []

    async def box(pool, game_pk):
        calls.append("box")
        return []

    async def events(pool, game_pk):
        calls.append("events")
        return []

    monkeypatch.setattr(validate_props, "fetch_official_boxscore", box)
    monkeypatch.setattr(validate_props, "fetch_pa_events", events)
    added, source = await validate_props._pair_game_props(
        object(), GAME_PK, None, {}, official_boxscore=True
    )
    assert (added, source) == (0, validate_props.GROUND_TRUTH_EVENT_LABEL)
    assert calls == ["box", "events"]


def test_the_strikeout_labels_are_one_set():
    assert prop_validation._STRIKEOUT_EVENTS is check_pool_labels._STRIKEOUT_EVENTS
    assert boxscore_audit._STRIKEOUT_EVENTS is check_pool_labels._STRIKEOUT_EVENTS
    assert set(check_pool_labels._STRIKEOUT_EVENTS) == {"strikeout", "strikeout_double_play"}


def test_both_strikeout_labels_count_a_strikeout():
    _batters, pitchers = prop_validation.real_props_from_pa_events(
        [(1, 9, "strikeout"), (2, 9, "strikeout_double_play"), (3, 9, "field_out")]
    )
    assert pitchers[9]["K"] == 2


def test_the_ground_truth_source_names_are_one_pair():
    from validation.accuracy import records, replay

    for module in (grading, replay, validate_props):
        assert module.GROUND_TRUTH_OFFICIAL is ground_truth.GROUND_TRUTH_OFFICIAL
        assert module.GROUND_TRUTH_EVENT_LABEL is ground_truth.GROUND_TRUTH_EVENT_LABEL
    assert not hasattr(records, "GROUND_TRUTH_OFFICIAL")
    assert (ground_truth.GROUND_TRUTH_OFFICIAL, ground_truth.GROUND_TRUTH_EVENT_LABEL) == (
        "official_boxscore",
        "event_label",
    )


def test_the_box_score_audit_reads_the_prop_validation_labels():
    assert boxscore_audit._HIT_EVENTS is prop_validation._HIT_EVENTS
    assert boxscore_audit._WALK_EVENTS is prop_validation._WALK_EVENTS
    assert prop_validation._HIT_EVENTS == {"single": 1, "double": 2, "triple": 3, "home_run": 4}
    assert {"walk", "intent_walk"} == prop_validation._WALK_EVENTS
