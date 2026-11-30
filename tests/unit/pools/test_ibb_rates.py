"""The measured intentional-walk (IBB) rate table.

Three layers under test, mirroring the seams:

  * the computor build (``_build_ibb_rates``) runs against the REAL DDL text
    from ``db/schemas/02_duckdb_schema.sql`` over stub ``pg.raw`` tables — the
    numerator (play_events intent_walk rows, which carry the pre-play cell),
    the denominator (pitched PAs by their FIRST pitch's state, plus no-pitch
    IBB PAs, which have no raw.pitches rows at all), and the rate<=1 clamp;
  * the window: the build reads the four newest seasons of ``sim.pitch_pool``
    (the seasons the bundle exports), so a new year with no game keeps the
    rates of the window before it;
  * the factory loader (``_load_ibb_rates``) turns the table into the
    {cell: rate} dict and caches per worker;
  * the loop consumer tests live in ``test_manager_decisions.py``
    (``TestIntentionalWalk`` — the once-per-PA draw at the cell rate).
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from profiles.build_profiles import PlayerProfileComputor

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_SQL = (REPO_ROOT / "db" / "schemas" / "02_duckdb_schema.sql").read_text(encoding="utf-8")


def _real_ddl(table: str) -> str:
    start = SCHEMA_SQL.index(f"CREATE TABLE IF NOT EXISTS {table} (")
    end = SCHEMA_SQL.index("\n);", start)
    return SCHEMA_SQL[start : end + 3]


def _conn() -> duckdb.DuckDBPyConnection:
    c = duckdb.connect(":memory:")
    c.execute("ATTACH ':memory:' AS pg")
    c.execute("CREATE SCHEMA pg.raw")
    c.execute(
        "CREATE TABLE pg.raw.pitches ("
        "game_pk INTEGER, at_bat_number INTEGER, pitch_number INTEGER, "
        "season SMALLINT, data_quality_flag BOOLEAN, "
        "on_1b INTEGER, on_2b INTEGER, on_3b INTEGER, "
        "outs SMALLINT, inning SMALLINT, bat_score SMALLINT, fld_score SMALLINT)"
    )
    c.execute(
        "CREATE TABLE pg.raw.play_events ("
        "game_pk INTEGER, at_bat_number INTEGER, season SMALLINT, "
        "event_type VARCHAR, runners_state SMALLINT, outs_before SMALLINT, "
        "inning SMALLINT, bat_score SMALLINT, fld_score SMALLINT)"
    )
    c.execute("CREATE SCHEMA sim")
    c.execute(_real_ddl("sim.ibb_rates"))
    # The window reads only the pool's seasons.
    c.execute("CREATE TABLE sim.pitch_pool (season SMALLINT)")
    _pool_seasons(c, 2025)
    return c


def _pool_seasons(c, *seasons: int) -> None:
    c.executemany("INSERT INTO sim.pitch_pool VALUES (?)", [[s] for s in seasons])


def _pitch(c, pk, ab, n, *, on_2b=None, outs=0, inning=9, bat=3, fld=3, season=2025):
    c.execute(
        "INSERT INTO pg.raw.pitches VALUES (?,?,?,?,FALSE,NULL,?,NULL,?,?,?,?)",
        [pk, ab, n, season, on_2b, outs, inning, bat, fld],
    )


def _ibb(c, pk, ab, *, rs=2, outs=0, inning=9, bat=3, fld=3, season=2025):
    c.execute(
        "INSERT INTO pg.raw.play_events VALUES (?,?,?,'intent_walk',?,?,?,?,?)",
        [pk, ab, season, rs, outs, inning, bat, fld],
    )


def _build(c) -> None:
    comp = PlayerProfileComputor.__new__(PlayerProfileComputor)
    comp._conn = c
    comp._build_ibb_rates()


def _rows(c):
    return c.execute(
        "SELECT runners_state, outs, is_late, is_close, opportunities, issued "
        "FROM sim.ibb_rates ORDER BY 1, 2, 3, 4"
    ).fetchall()


class TestTheBuilder:
    def test_a_pitched_pa_and_its_cell(self):
        # Two pitched PAs enter the (rs=2, 0 out, late, close) cell; one of
        # them is intentionally walked mid-PA (it also has pitch rows).
        c = _conn()
        _pitch(c, 1, 1, 1, on_2b=22)
        _pitch(c, 1, 1, 2, on_2b=22)  # a 2nd pitch — the PA still counts ONCE
        _pitch(c, 1, 2, 1, on_2b=22)
        _ibb(c, 1, 2)
        _build(c)
        assert _rows(c) == [(2, 0, True, True, 2, 1)]

    def test_a_no_pitch_ibb_joins_the_denominator(self):
        # The IBB PA threw no pitches (the modern no-pitch IBB): it must count
        # in BOTH the numerator and the denominator.
        c = _conn()
        _pitch(c, 1, 1, 1, on_2b=22)
        _ibb(c, 1, 2)  # no pitch rows for at-bat 2
        _build(c)
        assert _rows(c) == [(2, 0, True, True, 2, 1)]

    def test_the_first_pitch_names_the_entering_cell(self):
        # The PA's SECOND pitch has a different base state (a steal happened);
        # the cell must come from the first pitch.
        c = _conn()
        _pitch(c, 1, 1, 1, on_2b=None, outs=1, inning=3, bat=0, fld=4)
        _pitch(c, 1, 1, 2, on_2b=22, outs=1, inning=3, bat=0, fld=4)
        _build(c)
        assert _rows(c) == [(0, 1, False, False, 1, 0)]

    def test_the_late_and_close_classes(self):
        c = _conn()
        _pitch(c, 1, 1, 1, on_2b=22, inning=6, bat=0, fld=2)  # early, not close
        _pitch(c, 1, 2, 1, on_2b=22, inning=7, bat=1, fld=2)  # late, close
        _build(c)
        assert _rows(c) == [
            (2, 0, False, False, 1, 0),
            (2, 0, True, True, 1, 0),
        ]

    def test_a_rate_never_exceeds_one(self):
        # An IBB whose pre-play cell mismatches its PA's entering cell (a
        # mid-PA steal) could give issued > opportunities in the play cell;
        # GREATEST clamps opportunities up.
        c = _conn()
        _pitch(c, 1, 1, 1, on_2b=None)  # the pitched PA entered rs=0
        _ibb(c, 1, 1, rs=2)  # the play row says rs=2 at the walk
        _build(c)
        rows = {(r[0], r[1], r[2], r[3]): (r[4], r[5]) for r in _rows(c)}
        opp, issued = rows[(2, 0, True, True)]
        assert issued <= opp

    def test_quality_flagged_pitches_are_excluded(self):
        c = _conn()
        c.execute("INSERT INTO pg.raw.pitches VALUES (1,1,1,2025,TRUE,NULL,22,NULL,0,9,3,3)")
        _build(c)
        assert _rows(c) == []


class TestTheWindow:
    """The rates cover the pool window, whatever seasons the run builds."""

    def test_the_rates_read_the_four_newest_pool_seasons(self):
        c = _conn()
        _pool_seasons(c, 2021, 2022, 2023, 2024, 2026)  # 2025 is already in
        for pk, season in enumerate(range(2021, 2027), start=1):
            _pitch(c, pk, 1, 1, on_2b=22, season=season)
            _ibb(c, pk, 2, season=season)  # a no-pitch walk in every season
        _build(c)
        # 2023-2026: four pitched plate appearances and four walks; 2021-2022 left out.
        assert _rows(c) == [(2, 0, True, True, 8, 4)]

    def test_the_first_nightly_of_a_new_year_keeps_the_window(self):
        # The year turned: the run builds 2027, which has no game and no pool row.
        # The rates still cover 2023-2026, the seasons the bundle exports.
        c = _conn()
        _pool_seasons(c, 2023, 2024, 2026)
        for pk, season in enumerate((2023, 2024, 2025, 2026), start=1):
            _pitch(c, pk, 1, 1, on_2b=22, season=season)
        _ibb(c, 4, 2, season=2026)
        _build(c)
        assert _rows(c) == [(2, 0, True, True, 5, 1)]

    def test_an_empty_pool_keeps_the_table(self, caplog):
        c = _conn()
        c.execute("DELETE FROM sim.pitch_pool")
        c.execute("INSERT INTO sim.ibb_rates VALUES (2, 0, TRUE, TRUE, 200, 30)")
        with caplog.at_level("WARNING"):
            _build(c)
        assert _rows(c) == [(2, 0, True, True, 200, 30)]
        assert "sim.ibb_rates keeps its rows" in caplog.text

    def test_the_nightly_builds_the_rates_after_the_pitch_pool(self, monkeypatch):
        # The window is the pitch pool's newest seasons, so the pitch pool builds first.
        import profiles.build_profiles as bp

        calls: list[str] = []
        for name in dir(PlayerProfileComputor):
            if name.startswith(("_compute_", "_build_", "_aggregate_", "_fill_")) or name in (
                "_connect",
                "_close",
                "_refuse_a_mixed_cutoff",
            ):
                monkeypatch.setattr(
                    PlayerProfileComputor,
                    name,
                    lambda self, *a, _n=name, **k: calls.append(_n),
                )
        monkeypatch.setattr(bp, "build_run_expectancy_matrix", lambda *a, **k: {})
        comp = PlayerProfileComputor.__new__(PlayerProfileComputor)
        comp._conn = None
        comp.run(seasons=[2027])
        assert calls.index("_build_pitch_pool") < calls.index("_build_ibb_rates")

    def test_the_build_takes_no_season_list(self):
        # The window comes from the pool, so the run's seasons have no say.
        import inspect

        params = inspect.signature(PlayerProfileComputor._build_ibb_rates).parameters
        assert list(params) == ["self"]


class TestTheLoader:
    def test_the_loader_builds_the_rate_dict(self, monkeypatch, tmp_path):
        import simulation.production_factory as pf

        c = duckdb.connect(str(tmp_path / "t.duckdb"))
        c.execute("CREATE SCHEMA sim")
        c.execute(_real_ddl("sim.ibb_rates"))
        c.execute("INSERT INTO sim.ibb_rates VALUES (2, 0, TRUE, TRUE, 200, 30)")
        c.execute("INSERT INTO sim.ibb_rates VALUES (4, 2, TRUE, TRUE, 100, 0)")
        c.close()
        monkeypatch.setenv("BASEBALL_DUCKDB_PATH", str(tmp_path / "t.duckdb"))
        pf.reset_caches()
        try:
            rates = pf._load_ibb_rates()
            assert rates == {(2, 0, True, True): 0.15, (4, 2, True, True): 0.0}
        finally:
            pf.reset_caches()

    def test_a_missing_table_loads_none(self, monkeypatch, tmp_path):
        import simulation.production_factory as pf

        c = duckdb.connect(str(tmp_path / "empty.duckdb"))
        c.close()
        monkeypatch.setenv("BASEBALL_DUCKDB_PATH", str(tmp_path / "empty.duckdb"))
        pf.reset_caches()
        try:
            assert pf._load_ibb_rates() is None
        finally:
            pf.reset_caches()
